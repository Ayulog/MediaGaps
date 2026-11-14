"""Per-target preflight bound to a completed global two-pass recheck.

The two-pass global recheck remains the only proof of absence.  A bounded
target read is used only for positive evidence (a copy that appeared after the
global observation).  It is deliberately not treated as a fresh absence proof.
This keeps the stronger global guarantee while still catching newly imported
copies before a plan is shown as READY.
"""
from datetime import datetime, timezone

from ..domain.models import DomainError, TitleKey, Unit, build_inventory
from .coverage import covers_target
from .ledger import digest, utcnow
from .recheck import topology

METHOD = 'global-two-pass+target-read-v1'
EVIDENCE_MAX_AGE_MINUTES = 24 * 60


def _age_minutes(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - parsed).total_seconds() / 60


class PreflightService:
    def __init__(self, store, emby_factory, subscriptions, context,
                 max_age_minutes=EVIDENCE_MAX_AGE_MINUTES):
        self.store, self.emby_factory, self.subscriptions = store, emby_factory, subscriptions
        self.context, self.max_age_minutes = context, max_age_minutes

    def check(self, actor, target, intent):
        active = self.store.get('state', 'active')
        if not active:
            raise DomainError('REPORT_REQUIRED')
        if self.store.get('state', 'context') != self.context:
            raise DomainError('SCOPE_CHANGED')
        rows = self._rows(active, target)
        if not rows:
            raise DomainError('INVALID_TARGET')
        if any(row.get('ignored') for row in rows):
            raise DomainError('INVALID_TARGET')
        eligible = [row for row in rows if row.get('eligibility') == 'eligible']
        if not eligible:
            raise DomainError('RECONFIRM_REQUIRED')
        if intent == 'fill_gap':
            if any(row['inventory_state'] == 'unverified' for row in eligible):
                return self._result('BLOCKED_UNVERIFIED', 'UNVERIFIED_TARGET', active, target)
            if all(row['inventory_state'] == 'owned' for row in eligible):
                return self._result('SKIPPED_ALREADY_OWNED', 'EMBY_EVIDENCE_PRESENT', active, target)
            if not any(row['inventory_state'] == 'missing' for row in eligible):
                return self._result('BLOCKED_UNVERIFIED', 'NO_MISSING_ROW', active, target)
            if any(row['inventory_state'] == 'missing' and not row.get('absence_evidence') for row in eligible):
                return self._result('BLOCKED_UNVERIFIED', 'NEGATIVE_EVIDENCE_REQUIRED', active, target)
        elif intent == 'upgrade':
            if any(row['inventory_state'] == 'unverified' for row in eligible):
                return self._result('BLOCKED_UNVERIFIED', 'UNVERIFIED_TARGET', active, target)
            if not any(row['inventory_state'] == 'owned' for row in eligible):
                raise DomainError('RECONFIRM_REQUIRED')
        else:
            raise DomainError('INVALID_TARGET')

        evidence = active.get('negative_evidence') or {}
        if active.get('coverage') != 'complete' or evidence.get('method') != 'two-pass-global-items-v2':
            return self._result('BLOCKED_UNVERIFIED', 'TARGET_RECHECK_REQUIRED', active, target)
        age = _age_minutes(evidence.get('completed_at'))
        if age is None or age > self.max_age_minutes:
            return self._result('BLOCKED_UNVERIFIED', 'STALE_EVIDENCE', active, target)

        adapter = self.emby_factory()
        server = adapter.server()
        expected_server = active.get('server') or {}
        if (server.get('id') != expected_server.get('id')
                or server.get('version') != expected_server.get('version')):
            return self._result('RECONFIRM_REQUIRED', 'SERVER_BASELINE_CHANGED', active, target)
        access = adapter.access_scope()
        if access != evidence.get('access_scope'):
            return self._result('RECONFIRM_REQUIRED', 'EMBY_SCOPE_CHANGED', active, target)
        libraries = adapter.libraries()
        current_topology = topology(libraries)
        if current_topology != topology(active.get('libraries') or []):
            return self._result('RECONFIRM_REQUIRED', 'LIBRARY_TOPOLOGY_CHANGED', active, target)
        if evidence.get('scope_hash') and evidence['scope_hash'] != digest(current_topology):
            return self._result('RECONFIRM_REQUIRED', 'SCOPE_HASH_CHANGED', active, target)

        try:
            fresh = adapter.target_items(server['id'], target, self._series_ids(active, target))
        except DomainError as exc:
            return self._result('BLOCKED_UNVERIFIED', exc.code, active, target)
        fresh_target = bool(fresh) and self._has_target_evidence(active, target, fresh)
        if fresh_target and intent == 'fill_gap':
            if target.get('media_type') == 'movie':
                return self._result('SKIPPED_ALREADY_OWNED', 'TARGET_READ_FOUND_COPY',
                                    active, target, server=server, libraries=libraries, fresh=fresh)
            # A single fresh episode does not satisfy a partially missing
            # season. Only skip when every eligible row is now owned.
            joined = list(fresh) + self._series_items(active, target)
            rebuilt = build_inventory(joined, complete=True, emby_version=(active.get('server') or {}).get('version'))
            target_units = {(u.season, u.episode) for u in rebuilt.evidence
                           if u.title.media_type == 'tv' and u.title.media_id == str(target.get('media_id'))}
            missing = {(r.get('season'), r.get('episode')) for r in eligible if r['inventory_state'] == 'missing'}
            if missing and missing <= target_units:
                return self._result('SKIPPED_ALREADY_OWNED', 'TARGET_READ_FOUND_ALL_COPIES',
                                    active, target, server=server, libraries=libraries, fresh=fresh)
        if intent == 'upgrade' and not fresh_target:
            raise DomainError('RECONFIRM_REQUIRED')

        subscriptions = self.subscriptions.matching(target)
        covering = [sub for sub in subscriptions if covers_target(target, sub)[0]]
        if covering:
            return self._result('SKIPPED_COVERED', 'HOST_SUBSCRIPTION_PRESENT', active, target,
                                server=server, libraries=libraries, subscriptions=covering)
        if subscriptions:
            return self._result('BLOCKED_UNVERIFIED', 'EXISTING_SUBSCRIPTION_CONFLICT', active, target,
                                server=server, libraries=libraries, subscriptions=subscriptions)
        snapshot = digest({
            'method': METHOD, 'context': self.context, 'generation': active['generation'],
            'evidence': evidence.get('completed_at'), 'target': target,
            'rows': sorted(row['key'] for row in eligible), 'subscriptions': subscriptions,
            'server': server, 'libraries': current_topology,
            'fresh': sorted(str(item.get('Id')) for item in fresh),
        })
        return self._result('READY', 'READY', active, target, snapshot=snapshot,
                            evidence=evidence, server=server, libraries=libraries,
                            subscriptions=subscriptions, fresh=fresh)

    def _rows(self, active, target):
        rows, seen = [], set()
        for group in self.store.list('groups:' + active['generation'], 100000):
            for row in group.get('rows', []):
                if row.get('media_type') != target.get('media_type'):
                    continue
                if str(row.get('media_id')) != str(target.get('media_id')):
                    continue
                if target.get('media_type') == 'tv':
                    if row.get('season') != target.get('season'):
                        continue
                elif row.get('season') is not None:
                    continue
                if row.get('key') in seen:
                    continue
                seen.add(row.get('key'))
                rows.append(row)
        return rows

    def _series_items(self, active, target):
        if target.get('media_type') != 'tv':
            return []
        source = {'tmdb': 'themoviedb'}.get(target.get('media_source'), target.get('media_source'))
        key = f'{source}:tv:{target.get("media_id")}'
        generation = active.get('inventory_generation', active['generation'])
        data = self.store.get('title_items:' + generation, key, {'items': []}) or {'items': []}
        return [item for item in data.get('items', []) if item.get('Type') == 'Series']

    def _series_ids(self, active, target):
        return sorted({str(item['Id']) for item in self._series_items(active, target) if item.get('Id')})

    def _has_target_evidence(self, active, target, fresh):
        items = list(fresh)
        if target.get('media_type') == 'tv':
            items += self._series_items(active, target)
        version = (active.get('server') or {}).get('version')
        inventory = build_inventory(items, complete=True, emby_version=version)
        if target.get('media_type') == 'movie':
            unit = Unit(TitleKey('themoviedb', 'movie', str(target['media_id'])))
            return bool(inventory.evidence.get(unit))
        for unit in inventory.evidence:
            if (unit.title.media_type == 'tv'
                    and unit.title.media_id == str(target.get('media_id'))
                    and unit.season == target.get('season')):
                return True
        return False

    def _result(self, status, code, active, target, **extra):
        evidence = extra.pop('evidence', None)
        snapshot = extra.pop('snapshot', None)
        fresh = extra.pop('fresh', None)
        return {
            'status': status, 'code': code, 'method': METHOD,
            'generation': active.get('generation'), 'target': target,
            'observed_at': utcnow(), 'snapshot_hash': snapshot,
            'evidence': evidence,
            'fresh_item_ids': sorted(str(item.get('Id')) for item in (fresh or [])),
            **extra,
        }
