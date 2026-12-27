"""Fast in-place positive-only refresh for a single unit or card group.

Never fabricates absence/deletion and never duplicates the whole report generation.
Queries Emby for newly imported copies of the selected title/group, patches only
affected groups in-place, and bumps active['catalog_revision'] for cache invalidation.
When storage_verify_enabled (or explicit force_sync) is active, also verifies remaining
Emby-absent items against cloud storage (e.g. u115) and triggers sync self-healing.
"""
from ..domain.models import DomainError, TitleKey, Unit, build_inventory
from ..domain.gaps import summary
from .ledger import utcnow, digest


class TargetRefresh:
    def __init__(self, store, emby_factory, context, multi_episode_limit=100, strict_identity_scope=True,
                 storage_verifier=None, storage_sync=None, config=None):
        self.store, self.emby_factory, self.context = store, emby_factory, context
        self.multi_episode_limit = int(multi_episode_limit or 100)
        self.strict_identity_scope = bool(strict_identity_scope)
        self.storage_verifier = storage_verifier
        self.storage_sync = storage_sync
        self.config = config or {}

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

    def refresh(self, key, *, verify_storage=True, force_sync=False):
        """Positive-only refresh for one unit key (e.g. themoviedb:movie:1 or themoviedb:tv:2:1:3)."""
        active = self.store.get('state', 'active')
        if not active:
            raise DomainError('REPORT_REQUIRED')
        target_group, row = self._find_unit_group(active['generation'], key)
        if not row:
            raise DomainError('NOT_FOUND')
        target = {k: row.get(k) for k in ('media_source', 'media_type', 'media_id', 'title', 'year', 'season')}
        return self._apply_targets(
            active, [target], [target_group['key']],
            unit_key=key, verify_storage=verify_storage, force_sync=force_sync,
        )

    def refresh_group(self, group_key, *, verify_storage=True, force_sync=False):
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
        return self._apply_targets(
            active, targets, [g['key'] for g in groups],
            group_key=group_key, verify_storage=verify_storage, force_sync=force_sync,
        )

    def _verify_and_sync_storage(self, active, group_keys, *, unit_key=None, force_sync=False):
        """Check remaining Emby-absent eligible rows against cloud storage and trigger sync if present."""
        if self.storage_verifier is None:
            return {'storage_found': 0, 'storage_synced': 0, 'storage_changed': False, 'sync_details': []}
        gen = active['generation']
        by_title = {}
        series_ids_by_title = {}
        for gkey in group_keys:
            grp = self.store.get('groups:' + gen, gkey)
            if not grp:
                continue
            for row in grp.get('rows') or ():
                if unit_key and row.get('key') != unit_key:
                    continue
                if row.get('eligibility') != 'eligible' or row.get('inventory_state') == 'owned':
                    continue
                if row.get('inventory_state') not in ('missing', 'unverified') and row.get('storage_state') != 'present':
                    continue
                src = row.get('media_source') or 'themoviedb'
                mtype = row.get('media_type')
                mid = str(row.get('media_id') or '')
                if not mtype or not mid:
                    continue
                tkey = f'{src}:{mtype}:{mid}'
                bucket = by_title.setdefault(tkey, {
                    'meta': {
                        'media_source': src, 'media_type': mtype, 'media_id': mid,
                        'title': grp.get('title') or row.get('title') or '',
                        'original_title': grp.get('original_title') or row.get('original_title'),
                        'year': row.get('series_year') if mtype == 'tv' else row.get('year'),
                    },
                    'rows': [],
                    'group_keys': set(),
                })
                bucket['rows'].append(row)
                bucket['group_keys'].add(gkey)
                if mtype == 'tv' and tkey not in series_ids_by_title:
                    s_items = self._series_items(active, {'media_source': src, 'media_type': 'tv', 'media_id': mid})
                    series_ids_by_title[tkey] = sorted({str(it['Id']) for it in s_items if it.get('Id')})

        if not by_title:
            return {'storage_found': 0, 'storage_synced': 0, 'storage_changed': False, 'sync_details': []}

        all_matched = {}
        all_absent = set()
        errored_keys = set()
        for tkey, bucket in by_title.items():
            res = self.storage_verifier.verify_missing_units(
                tkey, bucket['meta'], bucket['rows'], force_refresh=True,
            )
            if res['status'] == 'ok':
                all_matched.update(res['matched_units'])
                all_absent.update(res['absent_units'])
            else:
                all_matched.update(res['matched_units'])
                errored_keys.update(r['key'] for r in bucket['rows'] if r['key'] not in res['matched_units'])

        storage_changed = False
        sync_by_group = {}
        series_by_group = {}
        verified_complete = active.get('coverage') == 'complete' and bool(active.get('negative_evidence'))
        with self.store.transaction() as tx:
            current = tx.get('state', 'active')
            if not current or current.get('generation') != gen:
                raise DomainError('STALE_REPORT')
            for gkey in group_keys:
                grp = tx.get('groups:' + gen, gkey)
                if not grp:
                    continue
                grp_changed = False
                for row in grp.get('rows') or ():
                    rk = row.get('key')
                    if unit_key and rk != unit_key:
                        continue
                    if rk in all_matched:
                        info = all_matched[rk]
                        f = info['file']
                        new_ev = {
                            'storage': info['storage'],
                            'path': f.get('path'),
                            'name': f.get('name'),
                            'size': f.get('size'),
                            'source': info.get('source'),
                            'observed_at': info.get('observed_at'),
                            'sync_status': 'pending',
                        }
                        if (row.get('inventory_state') != 'unverified'
                                or row.get('storage_state') != 'present'
                                or row.get('diagnostic_codes') != ['STORAGE_PRESENT_PENDING_SYNC']
                                or row.get('storage_evidence') != new_ev):
                            row['inventory_state'] = 'unverified'
                            row['storage_state'] = 'present'
                            row['diagnostic_codes'] = ['STORAGE_PRESENT_PENDING_SYNC']
                            row['absence_evidence'] = None
                            row['version_count'] = None
                            row['storage_evidence'] = new_ev
                            grp_changed = True
                        sync_by_group.setdefault(gkey, []).append(dict(info, unit_key=rk, group_key=gkey))
                        tkey = f"{row.get('media_source') or 'themoviedb'}:{row.get('media_type')}:{row.get('media_id')}"
                        series_by_group.setdefault(gkey, set()).update(series_ids_by_title.get(tkey) or ())
                    elif rk in all_absent and row.get('storage_state') == 'present':
                        row.pop('storage_state', None)
                        row.pop('storage_evidence', None)
                        if verified_complete:
                            row['inventory_state'] = 'missing'
                            row['diagnostic_codes'] = []
                            row['version_count'] = 0
                            row['absence_evidence'] = {
                                'generation': gen,
                                'method': active['negative_evidence']['method'],
                                'scope_hash': active['negative_evidence']['scope_hash'],
                                'observed_at': active['negative_evidence']['inventory_finished_at'],
                            }
                        else:
                            row['diagnostic_codes'] = ['TARGET_RECHECK_REQUIRED']
                        grp_changed = True
                    elif rk in errored_keys and row.get('inventory_state') == 'missing':
                        row['inventory_state'] = 'unverified'
                        row['diagnostic_codes'] = ['STORAGE_VERIFY_PENDING']
                        row['absence_evidence'] = None
                        row['version_count'] = None
                        grp_changed = True
                if grp_changed:
                    grp['summary'] = summary(
                        grp['rows'],
                        not bool(active.get('partial')) and not bool(grp.get('metadata_stale')),
                        active.get('coverage') == 'complete',
                    )
                    tx.put('groups:' + gen, gkey, grp)
                    storage_changed = True
            if storage_changed:
                all_groups = tx.list_all('groups:' + gen)
                report_summary = summary(
                    [r for g in all_groups if not g.get('historical') for r in g.get('rows', [])],
                    current.get('metadata_complete', False),
                    current.get('coverage') == 'complete',
                )
                tx.put('state', 'active', dict(
                    current,
                    observed_at=utcnow(),
                    catalog_revision=int(current.get('catalog_revision', 0)) + 1,
                    summary=report_summary,
                ))

        storage_synced = 0
        sync_details = []
        should_sync = force_sync or bool((self.config or {}).get('storage_auto_sync', True))
        if self.storage_sync is not None and should_sync and sync_by_group:
            for gkey, items in sync_by_group.items():
                res = self.storage_sync.sync_group_items(
                    gkey, items, series_ids=sorted(series_by_group.get(gkey) or ()), manual=bool(force_sync),
                )
                storage_synced += int(res.get('synced') or 0)
                sync_details.append(dict(res, group_key=gkey))

        return {
            'storage_found': len(all_matched),
            'storage_synced': storage_synced,
            'storage_changed': storage_changed,
            'sync_details': sync_details,
        }

    def _apply_targets(self, active, targets, group_keys, unit_key=None, group_key=None,
                       *, verify_storage=True, force_sync=False):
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

        patched = 0
        newly_owned_by_group = {}
        new_rev = int(active.get('catalog_revision', 0))

        if all_fresh:
            inventory = build_inventory(all_fresh + all_series, complete=True,
                                        multi_episode_limit=self.multi_episode_limit,
                                        emby_version=emby_version,
                                        strict_identity_scope=self.strict_identity_scope)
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
                            candidate.pop('storage_state', None)
                            candidate.pop('storage_evidence', None)
                            for ref in refs:
                                libs.update(ref.get('library_ids') or [])
                            patched += 1
                            group_changed = True
                            newly_owned_by_group.setdefault(gkey, []).append(candidate['key'])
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
            if self.storage_sync is not None:
                for gkey, owned_keys in newly_owned_by_group.items():
                    self.storage_sync.clear_owned_units(gkey, owned_keys)

        storage_info = {'storage_found': 0, 'storage_synced': 0, 'storage_changed': False, 'sync_details': []}
        want_storage = verify_storage and (force_sync or bool((self.config or {}).get('storage_verify_enabled')))
        if want_storage and self.storage_verifier is not None:
            latest_active = self.store.get('state', 'active') or active
            storage_info = self._verify_and_sync_storage(
                latest_active, group_keys, unit_key=unit_key, force_sync=force_sync,
            )
            if storage_info.get('storage_changed'):
                new_rev = int((self.store.get('state', 'active') or {}).get('catalog_revision', new_rev))

        if patched:
            status, reason = 'OWNED', 'POSITIVE_EVIDENCE'
        elif storage_info['storage_found']:
            status = 'STORAGE_SYNCED' if storage_info['storage_synced'] else 'STORAGE_PRESENT'
            reason = 'STORAGE_PRESENT_PENDING_SYNC'
        else:
            status = 'UNCHANGED'
            reason = 'NO_NEW_COPY' if not all_fresh else 'NO_MATCHING_UNIT'

        result = {
            'status': status,
            'reason': reason,
            'generation': active['generation'],
            'catalog_revision': new_rev,
            'patched': patched,
            'storage_found': storage_info['storage_found'],
            'storage_synced': storage_info['storage_synced'],
            'storage_changed': storage_info['storage_changed'],
            'sync_details': storage_info['sync_details'],
        }
        if all_fresh:
            result['snapshot_hash'] = digest({'source': active['generation'], 'targets': targets,
                                              'fresh': [item.get('Id') for item in all_fresh]})
        return result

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
