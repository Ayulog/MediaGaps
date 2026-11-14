"""Positive-only single-target refresh.

This is intentionally not a deletion proof. It re-reads all copies of one
target, patches positive evidence into a new report generation, and keeps the
existing global negative evidence for every other target. A missing fresh read
leaves the report unchanged.
"""
import uuid

from ..domain.models import DomainError, TitleKey, Unit, build_inventory
from ..domain.gaps import summary
from .ledger import utcnow, digest


class TargetRefresh:
    def __init__(self, store, emby_factory, context):
        self.store, self.emby_factory, self.context = store, emby_factory, context

    def refresh(self, key):
        active = self.store.get('state', 'active')
        if not active:
            raise DomainError('REPORT_REQUIRED')
        group = row = None
        for candidate in self.store.list('groups:' + active['generation'], 100000):
            for item in candidate.get('rows', []):
                if item.get('key') == key:
                    group, row = candidate, item
                    break
            if row:
                break
        if not row:
            raise DomainError('NOT_FOUND')
        target = {k: row.get(k) for k in ('media_source', 'media_type', 'media_id', 'title', 'year', 'season')}
        series_items = self._series_items(active, target)
        series_ids = sorted({str(item['Id']) for item in series_items if item.get('Id')})
        fresh = self.emby_factory().target_items(active['server']['id'], target, series_ids)
        if not fresh:
            return {'status': 'UNCHANGED', 'reason': 'NO_NEW_COPY',
                    'generation': active['generation'], 'patched': 0}
        inventory = build_inventory(list(fresh) + series_items, complete=True,
                                    emby_version=(active.get('server') or {}).get('version'))
        patched = 0
        new_generation = uuid.uuid4().hex
        with self.store.transaction() as tx:
            current = tx.get('state', 'active')
            if not current or current.get('generation') != active['generation']:
                raise DomainError('STALE_REPORT')
            if (current.get('scope_revision') != self.context.get('scope_revision')
                    or current.get('policy_revision') != self.context.get('policy_revision')):
                raise DomainError('SCOPE_CHANGED')
            stored_context = tx.get('state', 'context')
            if stored_context is not None and stored_context != self.context:
                raise DomainError('SCOPE_CHANGED')
            copied_groups = []
            for item in tx.list_all('groups:' + active['generation']):
                if any(candidate.get('key') == key for candidate in item.get('rows', [])):
                    for candidate in item.get('rows', []):
                        if candidate.get('key') != key:
                            continue
                        unit = self._unit(candidate)
                        refs = inventory.evidence.get(unit)
                        if refs:
                            candidate['inventory_state'] = 'owned'
                            candidate['evidence_refs'] = refs
                            candidate['diagnostic_codes'] = []
                            candidate['absence_evidence'] = None
                            candidate['version_count'] = None
                            patched += 1
                    item['summary'] = summary(item['rows'], active.get('metadata_complete', False),
                                              active.get('coverage') == 'complete')
                copied_groups.append(item)
                tx.put('groups:' + new_generation, item['key'], item)
            tx.put('diagnostics', new_generation, tx.get('diagnostics', active['generation'], {'items': []}))
            report_summary = summary([r for group in copied_groups if not group.get('historical')
                                      for r in group.get('rows', [])],
                                     active.get('metadata_complete', False), active.get('coverage') == 'complete')
            task = {'id': uuid.uuid4().hex, 'kind': 'target_positive_refresh', 'state': 'SUCCEEDED',
                    'phase': 'done', 'context': self.context, 'created_at': utcnow(),
                    'generation': new_generation, 'source_generation': active['generation'],
                    'inventory_generation': active.get('inventory_generation', active['generation']),
                    'inventory_observed_at': active.get('inventory_observed_at', active['generation']),
                    'requests': 1, 'errors': [], 'target_key': key}
            tx.put('tasks', task['id'], task)
            tx.put('state', 'active', dict(active, generation=new_generation,
                observed_at=utcnow(), code='TARGET_POSITIVE_REFRESH', target_key=key,
                scope_id=self.context.get('scope_id'),
                scope_revision=self.context.get('scope_revision'),
                policy_revision=self.context.get('policy_revision'),
                summary=report_summary))
        return {'status': 'OWNED' if patched else 'UNCHANGED', 'reason': 'POSITIVE_EVIDENCE' if patched else 'NO_MATCHING_UNIT',
                'generation': new_generation, 'patched': patched,
                'snapshot_hash': digest({'source': active['generation'], 'target': target,
                                         'fresh': [item.get('Id') for item in fresh]})}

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
