"""Fast in-place positive-only refresh for a single unit or card group.

Never fabricates absence/deletion and never duplicates the whole report generation.
Queries Emby for newly imported copies of the selected title/group, patches only
affected groups in-place, and bumps active['catalog_revision'] for cache invalidation.
"""
from ..domain.models import DomainError, TitleKey, Unit, build_inventory
from ..domain.gaps import summary
from .ledger import utcnow, digest


class TargetRefresh:
    def __init__(self, store, emby_factory, context, multi_episode_limit=100, strict_identity_scope=True):
        self.store, self.emby_factory, self.context = store, emby_factory, context
        self.multi_episode_limit = int(multi_episode_limit or 100)
        self.strict_identity_scope = bool(strict_identity_scope)

    def _find_unit_group(self, gen, key):
        ns = 'groups:' + gen
        parts = str(key or '').split(':')
        candidates = []
        if len(parts) == 5 and parts[1] == 'tv':
            grp = self.store.get(ns, f'tv:{parts[2]}:{parts[3]}')
            if grp:
                candidates.append(grp)
        elif len(parts) == 3 and parts[1] == 'movie':
            grp = self.store.get(ns, f'movie:{parts[2]}')
            if grp:
                candidates.append(grp)
            if hasattr(self.store, 'records_with_prefixes'):
                candidates.extend(g for _, g in self.store.records_with_prefixes(ns, ('collection:',)))
        for candidate in candidates:
            for item in candidate.get('rows', []):
                if item.get('key') == key:
                    return candidate, item
        for candidate in self.store.list_all(ns):
            for item in candidate.get('rows', []):
                if item.get('key') == key:
                    return candidate, item
        return None, None

    def refresh(self, key):
        """Positive-only refresh for one unit key (e.g. themoviedb:movie:1 or themoviedb:tv:2:1:3)."""
        active = self.store.get('state', 'active')
        if not active:
            raise DomainError('REPORT_REQUIRED')
        target_group, row = self._find_unit_group(active['generation'], key)
        if not row:
            raise DomainError('NOT_FOUND')
        target = {k: row.get(k) for k in ('media_source', 'media_type', 'media_id', 'title', 'year', 'season')}
        return self._apply_targets(active, [target], [target_group['key']], unit_key=key)

    def refresh_group(self, group_key):
        """Positive-only refresh for a card group (movie:id, collection:id, tv:id:s, or tvgroup:src:id)."""
        active = self.store.get('state', 'active')
        if not active:
            raise DomainError('REPORT_REQUIRED')
        gen = active['generation']
        groups = []
        if group_key.startswith('tvgroup:'):
            parts = group_key.split(':')
            if len(parts) < 3:
                raise DomainError('NOT_FOUND')
            media_id = parts[-1]
            prefix = f'tv:{media_id}:'
            groups = [g for g in self.store.list_all('groups:' + gen) if g.get('key', '').startswith(prefix)]
        else:
            single = self.store.get('groups:' + gen, group_key)
            if single:
                groups = [single]
        if not groups:
            raise DomainError('NOT_FOUND')
        targets, seen = [], set()
        for group in groups:
            for row in group.get('rows') or ():
                if row.get('inventory_state') == 'owned':
                    continue
                tkey = (row.get('media_source') or 'themoviedb', row.get('media_type'), str(row.get('media_id') or ''))
                if not tkey[2] or tkey in seen:
                    continue
                seen.add(tkey)
                targets.append({
                    'media_source': tkey[0], 'media_type': tkey[1], 'media_id': tkey[2],
                    'title': row.get('title') or group.get('title') or '',
                    'year': row.get('year'), 'season': row.get('season'),
                })
        if not targets:
            for group in groups:
                for row in group.get('rows') or ():
                    tkey = (row.get('media_source') or 'themoviedb', row.get('media_type'), str(row.get('media_id') or ''))
                    if not tkey[2] or tkey in seen:
                        continue
                    seen.add(tkey)
                    targets.append({
                        'media_source': tkey[0], 'media_type': tkey[1], 'media_id': tkey[2],
                        'title': row.get('title') or group.get('title') or '',
                        'year': row.get('year'), 'season': row.get('season'),
                    })
        return self._apply_targets(active, targets, [g['key'] for g in groups], group_key=group_key)

    def _apply_targets(self, active, targets, group_keys, unit_key=None, group_key=None):
        server_id = (active.get('server') or {}).get('id') or ''
        emby_version = (active.get('server') or {}).get('version')
        adapter = self.emby_factory()
        all_fresh, all_series = [], []
        for target in targets:
            series_items = self._series_items(active, target)
            series_ids = sorted({str(item['Id']) for item in series_items if item.get('Id')})
            fresh = adapter.target_items(server_id, target, series_ids)
            if fresh:
                all_fresh.extend(fresh)
                all_series.extend(series_items)
        if not all_fresh:
            return {
                'status': 'UNCHANGED', 'reason': 'NO_NEW_COPY',
                'generation': active['generation'],
                'catalog_revision': int(active.get('catalog_revision', 0)),
                'patched': 0,
            }
        inventory = build_inventory(all_fresh + all_series, complete=True,
                                    multi_episode_limit=self.multi_episode_limit,
                                    emby_version=emby_version,
                                    strict_identity_scope=self.strict_identity_scope)
        patched = 0
        with self.store.transaction() as tx:
            current = tx.get('state', 'active')
            if not current or current.get('generation') != active['generation']:
                raise DomainError('STALE_REPORT')
            if (current.get('scope_revision') is not None
                    and self.context.get('scope_revision') is not None
                    and current.get('scope_revision') != self.context.get('scope_revision')):
                raise DomainError('SCOPE_CHANGED')
            if (current.get('policy_revision') is not None
                    and self.context.get('policy_revision') is not None
                    and current.get('policy_revision') != self.context.get('policy_revision')):
                raise DomainError('SCOPE_CHANGED')
            stored_context = tx.get('state', 'context')
            if stored_context is not None and stored_context != self.context:
                raise DomainError('SCOPE_CHANGED')
            gen = active['generation']
            inv_gen = active.get('inventory_generation', gen)
            for fresh_item in all_fresh:
                iid = str(fresh_item.get('Id') or '')
                if iid:
                    prev_item = tx.get('items:' + inv_gen, iid)
                    if prev_item:
                        fresh_item['library_ids'] = sorted(
                            set(prev_item.get('library_ids') or []) | set(fresh_item.get('library_ids') or [])
                        )
                    tx.put('items:' + inv_gen, iid, fresh_item)
            for gkey in group_keys:
                grp = tx.get('groups:' + gen, gkey)
                if not grp:
                    continue
                group_changed = False
                libs = set(grp.get('library_ids') or [])
                for candidate in grp.get('rows') or ():
                    if unit_key and candidate.get('key') != unit_key:
                        continue
                    unit = self._unit(candidate)
                    refs = inventory.evidence.get(unit)
                    if refs and candidate.get('inventory_state') != 'owned':
                        candidate['inventory_state'] = 'owned'
                        candidate['evidence_refs'] = refs
                        candidate['diagnostic_codes'] = []
                        candidate['absence_evidence'] = None
                        candidate['version_count'] = None
                        for ref in refs:
                            libs.update(ref.get('library_ids') or [])
                        patched += 1
                        group_changed = True
                if group_changed:
                    grp['library_ids'] = sorted(libs)
                    grp['historical'] = False
                    grp['summary'] = summary(
                        grp['rows'],
                        not bool(active.get('partial')) and not bool(grp.get('metadata_stale')),
                        active.get('coverage') == 'complete',
                    )
                    tx.put('groups:' + gen, gkey, grp)
            if patched:
                all_groups = tx.list_all('groups:' + gen)
                report_summary = summary(
                    [r for g in all_groups if not g.get('historical') for r in g.get('rows', [])],
                    active.get('metadata_complete', False),
                    active.get('coverage') == 'complete',
                )
                new_rev = int(current.get('catalog_revision', 0)) + 1
                tx.put('state', 'active', dict(
                    current,
                    observed_at=utcnow(),
                    catalog_revision=new_rev,
                    code='TARGET_POSITIVE_REFRESH',
                    target_key=unit_key or group_key,
                    summary=report_summary,
                ))
            else:
                new_rev = int(current.get('catalog_revision', 0))
        return {
            'status': 'OWNED' if patched else 'UNCHANGED',
            'reason': 'POSITIVE_EVIDENCE' if patched else 'NO_MATCHING_UNIT',
            'generation': active['generation'],
            'catalog_revision': new_rev,
            'patched': patched,
            'snapshot_hash': digest({'source': active['generation'], 'targets': targets,
                                     'fresh': [item.get('Id') for item in all_fresh]}),
        }

    def _series_items(self, active, target):
        if target.get('media_type') != 'tv':
            return []
        source = {'tmdb': 'themoviedb'}.get(target.get('media_source'), target.get('media_source'))
        generation = active.get('inventory_generation', active['generation'])
        data = self.store.get('title_items:' + generation, f'{source}:tv:{target.get("media_id")}', {'items': []}) or {'items': []}
        return [item for item in data.get('items', []) if item.get('Type') == 'Series']

    @staticmethod
    def _unit(row):
        return Unit(TitleKey(row['media_source'], row['media_type'], row['media_id']),
                    row.get('season'), row.get('episode'))
