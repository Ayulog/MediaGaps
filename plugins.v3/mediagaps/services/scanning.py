from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo
import time
import uuid
try:
    from app.sdk.logging import logger
except Exception:  # unit-test/offline imports
    import logging
    logger = logging.getLogger('mediagaps')
from ..domain.models import (TitleKey, Unit, build_inventory, DomainError, title_from_provider,
    extract_tmdb_ids, is_countable_episode,
    supports_implicit_nonvirtual, tmdb_season_numbers, season_mismatch_diagnostics)
from ..domain.gaps import report_units, summary, compile_rules
from .ledger import utcnow
from .polling import validate_page, enqueue_dirty, advance_watermark
from .cache import MetadataCache
from .episode_groups import (
    OVERRIDE_NS, get_override, observed_tv_units,
    default_conflict_and_baseline, select_episode_group,
    normalize_season_label, trim_season_overview,
)
from .recheck import TargetRecheck, topology, semantic


class ScanService:
    """Time-sliced scanner: zero-throttle local/cache steps, RPM-bounded upstream steps."""
    MAX_LOCAL_STEPS_PER_TICK = 500

    def __init__(self, store, emby_factory, metadata_factory, config, context,
                 stopped=lambda: False, notifier=None, storage_verifier=None, storage_sync=None):
        self.store, self.emby_factory, self.metadata_factory = store, emby_factory, metadata_factory
        self.config, self.context, self.stopped = config, context, stopped
        self.notifier = notifier
        self.storage_verifier = storage_verifier
        self.storage_sync = storage_sync
        self.cache = MetadataCache(store, max_bytes=self.config.get('cache_size_mib', 256) * 1024 * 1024)

    def _multi_ep_limit(self):
        return int(self.config.get('multi_episode_limit', 100))

    def _strict_identity(self):
        return bool(self.config.get('strict_identity_scope', True))

    def start(self, kind='baseline', since=None):
        if kind in ('target_refresh', 'reconcile'):
            return TargetRecheck(self).start()
        if kind == 'dirty_refresh':
            return self._start_dirty_refresh()
        active = self.store.get('state', 'active') if kind == 'poll' else None
        if kind == 'poll' and not active:
            raise DomainError('REPORT_REQUIRED')
        with self.store.transaction() as tx:
            for task in tx.list_all('tasks'):
                if task['state'] in ('QUEUED', 'RUNNING', 'PAUSED') and task['context'] == self.context:
                    return task
            task = {'id': uuid.uuid4().hex, 'kind': kind, 'state': 'QUEUED', 'phase': 'discover',
                    'context': self.context, 'created_at': utcnow(), 'generation': uuid.uuid4().hex,
                    'library_index': 0, 'offset': 0, 'total': None, 'requests': 0, 'not_before': 0,
                    'metadata_queue': [], 'metadata_done': 0, 'metadata_errors': 0,
                    'metadata_warnings': [], 'errors': []}
            if kind == 'poll':
                task.update(since=since or active.get('inventory_observed_at') or active.get('observed_at'),
                            inventory_generation=active.get('inventory_generation', active['generation']),
                            poll_started_at=utcnow(), dirty_count=0)
            tx.put('tasks', task['id'], task)
            return task

    def _start_dirty_refresh(self):
        with self.store.transaction() as tx:
            active = tx.get('state', 'active')
            if not active:
                raise DomainError('REPORT_REQUIRED')
            if any(t['state'] in ('RUNNING', 'QUEUED', 'PAUSED') for t in tx.list_all('tasks')):
                raise DomainError('SCAN_ALREADY_ACTIVE')
            dirty_rows = [r for r in tx.list_all('dirty') if r.get('target')]
            if not dirty_rows:
                raise DomainError('NO_DIRTY_TARGETS')
            snapshot = {r['target']: int(r.get('revision', 0)) for r in dirty_rows}
            task = {
                'id': uuid.uuid4().hex, 'kind': 'dirty_refresh', 'state': 'QUEUED',
                'phase': 'dirty_step', 'context': dict(self.context), 'created_at': utcnow(),
                'generation': active['generation'], 'source_generation': active['generation'],
                'inventory_generation': active.get('inventory_generation', active['generation']),
                'server': dict(active.get('server') or {}),
                'libraries': list(active.get('libraries') or []),
                'uncertain_types': list(active.get('uncertain_types') or []),
                'hard_uncertain_types': list(active.get('hard_uncertain_types') or []),
                'unidentified_years': {k: list(v) for k, v in (active.get('unidentified_years') or {}).items()},
                'dirty_snapshot': snapshot, 'dirty_queue': sorted(snapshot.keys()),
                'dirty_done': 0, 'dirty_count': len(snapshot), 'dirty_old_groups': {},
                'dirty_new_groups': {}, 'needs_full_recheck': False,
                'requests': 0, 'not_before': 0, 'metadata_queue': [], 'metadata_done': 0,
                'metadata_errors': 0, 'metadata_warnings': [], 'errors': [],
            }
            tx.put('tasks', task['id'], task)
            return task

    def control(self, task_id, control):
        if control == 'retry_metadata':
            return self.retry_metadata(task_id)
        if control == 'rebuild_report':
            return self.rebuild_report(task_id)
        with self.store.transaction() as tx:
            task = tx.get('tasks', task_id)
            if not task:
                raise DomainError('NOT_FOUND')
            if control == 'pause' and task['state'] in ('QUEUED', 'RUNNING'):
                task['state'] = 'PAUSED'
            elif control == 'resume' and task['state'] == 'PAUSED':
                task['state'] = 'QUEUED'
            elif control == 'cancel' and task['state'] in ('QUEUED', 'RUNNING', 'PAUSED'):
                task['state'] = 'CANCELLED'
            else:
                raise DomainError('INVALID_STATE')
            tx.put('tasks', task_id, task)
            return task

    def rebuild_report(self, task_id):
        with self.store.transaction() as tx:
            old = tx.get('tasks', task_id)
            active = tx.get('state', 'active')
            if not old or not active:
                raise DomainError('NOT_FOUND')
            if old['state'] != 'SUCCEEDED' or old['generation'] != active['generation']:
                raise DomainError('INVALID_STATE')
            if old['context'] != self.context:
                raise DomainError('SCOPE_CHANGED')
            if any(t['state'] in ('RUNNING', 'QUEUED', 'PAUSED') for t in tx.list_all('tasks')):
                raise DomainError('SCAN_ALREADY_ACTIVE')
            task = dict(old, id=uuid.uuid4().hex, generation=uuid.uuid4().hex,
                        inventory_generation=old.get('inventory_generation', old['generation']),
                        source_generation=old['generation'], kind='report_rebuild', state='QUEUED',
                        phase='rebuild_index', rebuild_offset=0, requests=0, not_before=0,
                        inventory_observed_at=old.get('inventory_observed_at', old['created_at']), created_at=utcnow())
            tx.put('tasks', task['id'], task)
            return task

    def retry_metadata(self, task_id):
        """Reuse the frozen inventory; stage repaired metadata in a new report generation."""
        with self.store.transaction() as tx:
            old = tx.get('tasks', task_id)
            active = tx.get('state', 'active')
            if not old or not active:
                raise DomainError('NOT_FOUND')
            if old['state'] != 'SUCCEEDED' or old['generation'] != active['generation']:
                raise DomainError('INVALID_STATE')
            if old['context'] != self.context:
                raise DomainError('SCOPE_CHANGED')
            if any(t['state'] in ('RUNNING', 'QUEUED', 'PAUSED') for t in tx.list_all('tasks')):
                raise DomainError('SCAN_ALREADY_ACTIVE')
            inventory_generation = old.get('inventory_generation', old['generation'])
            queue, identity_queue = [], []
            for error in old['errors']:
                work = error.get('work')
                if not work:
                    raw_target = str(error.get('target', '')).strip()
                    if raw_target.startswith('themoviedb:'):
                        candidates_keys = [raw_target]
                    else:
                        candidates_keys = ['themoviedb:tv:' + raw_target, 'themoviedb:movie:' + raw_target]
                    matched_keys = [k for k in candidates_keys if tx.get('title_items:' + inventory_generation, k)]
                    if len(matched_keys) != 1:
                        raise DomainError('FRESH_SCAN_REQUIRED')
                    work = {'kind': 'title', 'key': matched_keys[0]}
                if work.get('kind') == 'identity':
                    if work not in identity_queue:
                        identity_queue.append(work)
                elif work not in queue:
                    queue.append(work)
            if not queue and not identity_queue:
                raise DomainError('NO_METADATA_ERRORS')
            task = dict(old, id=uuid.uuid4().hex, generation=uuid.uuid4().hex,
                        inventory_generation=inventory_generation, source_generation=old['generation'],
                        kind='metadata_retry',
                        inventory_observed_at=old.get('inventory_observed_at', old['created_at']),
                        state='QUEUED', metadata_queue=[] if identity_queue else queue,
                        identity_queue=identity_queue, identity_done=0,
                        post_identity_phase='index', post_metadata_phase='publish',
                        phase='identity' if identity_queue else 'metadata',
                        requests=0, not_before=0, errors=[], metadata_errors=0, metadata_done=0,
                        metadata_warnings=[], metadata_enqueued=None, created_at=utcnow())
            task.pop('_logged_phase', None)
            task.pop('retry_metadata_work', None)
            if identity_queue:
                task['post_metadata_phase'] = 'publish'
            if hasattr(tx, 'copy_namespace'):
                tx.copy_namespace('groups:' + old['generation'], 'groups:' + task['generation'])
            else:
                for group in tx.list('groups:' + old['generation'], 100000):
                    tx.put('groups:' + task['generation'], group['key'], group)
            tx.put('diagnostics', task['generation'], tx.get('diagnostics', old['generation'], {'items': []}))
            tx.put('tasks', task['id'], task)
            return task

    def recover(self):
        with self.store.transaction() as tx:
            for task in tx.list_all('tasks'):
                if task['state'] in ('RUNNING', 'QUEUED') or (task['state'] == 'PAUSED' and task['kind'] in ('target_refresh', 'dirty_refresh')):
                    task.update(state='CANCELLED', code='RESTART_REQUIRES_FRESH_SCAN')
                    tx.put('tasks', task['id'], task)

    def withdraw_legacy_proof(self):
        """0.1.3 used a user presentation view; retract its negatives atomically."""
        with self.store.transaction() as tx:
            active = tx.get('state', 'active')
            if not active or (active.get('negative_evidence') or {}).get('method') != 'two-pass-all-libraries-v1':
                return
            old = next((t for t in tx.list_all('tasks') if t['generation'] == active['generation']), None)
            if not old:
                raise DomainError('REPORT_TASK_MISSING')
            generation = uuid.uuid4().hex
            for group in tx.list('groups:' + active['generation'], 100000):
                for row in group['rows']:
                    if row['inventory_state'] == 'missing':
                        row.update(inventory_state='unverified', version_count=None,
                                   diagnostic_codes=['RECHECK_REJECTED_USER_VIEW'])
                        row.pop('absence_evidence', None)
                group['summary'] = summary(group['rows'], metadata_complete=False, inventory_complete=False)
                tx.put('groups:' + generation, group['key'], group)
            tx.put('diagnostics', generation, tx.get('diagnostics', active['generation'], {'items': []}))
            task = dict(old, id=uuid.uuid4().hex, generation=generation, kind='proof_withdrawal',
                        source_generation=active['generation'], state='SUCCEEDED', phase='done', requests=0,
                        inventory_generation=active.get('inventory_generation', active['generation']), created_at=utcnow())
            task.pop('negative_evidence', None)
            task.pop('recheck_completed', None)
            tx.put('tasks', task['id'], task)
            tx.put('state', 'active', dict(active, generation=generation, negative_evidence=None,
                coverage='partial', code='RECHECK_REJECTED_USER_VIEW', observed_at=utcnow()))

    @staticmethod
    def _work_key(work):
        kind = work.get('kind')
        if kind == 'title':
            return 'title:' + str(work.get('key'))
        if kind == 'season':
            return f"season:{work.get('id')}:{work.get('season')}"
        return str(kind) + ':' + str(work.get('id'))

    @staticmethod
    def _work_cache_key(work):
        kind = work.get('kind')
        if kind == 'title':
            return 'title:' + str(work['key'])
        if kind == 'collection':
            return 'collection:' + str(work['id'])
        if kind == 'season':
            return f"season:{work['id']}:{work['season']}"
        return None

    def _work_is_cached(self, work):
        if work.get('force_refresh'):
            return False
        cache_key = self._work_cache_key(work)
        if not cache_key:
            return False
        record = self.cache.get_record(cache_key)
        if not record or record.get('value') is None:
            return False
        return (self.cache.current_projection(cache_key, record)
                and record.get('expires_at', 0) > self.cache.clock())

    def _enqueue_metadata(self, task, work):
        queued = task.get('metadata_enqueued')
        if queued is None:
            queued = {self._work_key(row): True for row in task.get('metadata_queue', [])}
            task['metadata_enqueued'] = queued
        key = self._work_key(work)
        if key not in queued:
            task.setdefault('metadata_queue', []).append(work)
            queued[key] = True

    def _pending_season(self, task, work):
        warnings = task.setdefault('metadata_warnings', [])
        if not any(self._work_key(row.get('work', {})) == self._work_key(work) for row in warnings):
            warnings.append({'code': 'METADATA_EMPTY_SEASON_PENDING',
                             'target': str(work['id']), 'work': dict(work)})

    @staticmethod
    def _merge_diagnostics(base_items, extra_items):
        merged = []
        seen = set()
        for row in list(base_items or ()) + list(extra_items or ()):
            if not isinstance(row, dict) or row.get('item_id') is None:
                continue
            key = (str(row.get('code') or 'UNKNOWN'), str(row['item_id']))
            if key in seen:
                continue
            seen.add(key)
            merged.append(row)
        return merged

    def _observed_tv_units(self, items, emby_version=None):
        return observed_tv_units(items, emby_version=emby_version, multi_episode_limit=self._multi_ep_limit())

    def _today(self):
        return datetime.now(ZoneInfo(self.config['timezone'])).date()

    def _load_episode_groups(self, media_id, title_data=None, adapter=None, force_refresh=False):
        cache_key = f'episode_groups:{media_id}'
        groups = None if force_refresh else self.cache.get(cache_key)
        if groups is None and adapter is not None and hasattr(adapter, 'episode_groups'):
            # If title_data explicitly reported empty episode_groups and not forcing refresh, avoid redundant upstream call.
            if (not force_refresh and isinstance(title_data, dict)
                    and 'episode_groups' in title_data and not title_data.get('episode_groups')):
                return []
            try:
                raw = adapter.episode_groups(media_id)
                if isinstance(raw, list):
                    groups = raw
                    self.cache.put(cache_key, groups, 7 * 86400 if groups else 6 * 3600)
                else:
                    groups = []
            except Exception:
                groups = []
        return groups if isinstance(groups, list) else []

    def _match_episode_group(self, media_id, title_data, items, emby_version=None, adapter=None):
        """Return the effective TMDB episode group (manual lock or best auto-match), or None for TMDB default."""
        override = get_override(self.store, media_id)
        if override and override.get('mode') == 'default':
            return None
        use_eg = bool(self.config.get('use_episode_groups', True))
        if not override and not use_eg:
            return None
        observed = self._observed_tv_units(items, emby_version)
        if not override and not observed:
            return None
        if override and override.get('mode') == 'group':
            groups = self._load_episode_groups(media_id, title_data=title_data, adapter=adapter)
            return select_episode_group(
                groups, observed, title_data, self._today(),
                buffer_days=self.config.get('tv_buffer_days', 1),
                override=override, use_episode_groups=True,
            )
        default_conflict, default_has_gaps, _, _ = default_conflict_and_baseline(observed, title_data)
        if not default_conflict and not default_has_gaps:
            return None
        groups = self._load_episode_groups(media_id, title_data=title_data, adapter=adapter)
        if not groups:
            return None
        return select_episode_group(
            groups, observed, title_data, self._today(),
            buffer_days=self.config.get('tv_buffer_days', 1),
            override=None, use_episode_groups=use_eg,
        )

    def apply_episode_group_override(self, media_id, mode, episode_group_id=None, title_hint=''):
        """Persist or clear a manual TMDB version lock and rebuild only that TV series' groups in-place."""
        media_id = str(media_id).strip()
        if mode not in ('auto', 'default', 'group'):
            raise DomainError('INVALID_TARGET', '无效的版本模式')
        if mode == 'group' and not str(episode_group_id or '').strip():
            raise DomainError('INVALID_TARGET', '请选择要锁定的 TMDB 剧集组')
        active = self.store.get('state', 'active')
        if not active or not active.get('generation'):
            raise DomainError('REPORT_REQUIRED')
        gen = active['generation']
        inv_gen = active.get('inventory_generation', gen)
        title_key = f'themoviedb:tv:{media_id}'
        adapter = self.metadata_factory()

        # Ensure series title metadata is available
        title_rec = self.cache.get_record('title:' + title_key) or {}
        title_data = title_rec.get('value') if isinstance(title_rec, dict) else None
        if not isinstance(title_data, dict) or not isinstance(title_data.get('seasons'), list):
            title_data = adapter.title('tv', media_id)
            self.cache.put('title:' + title_key, title_data, 24 * 3600)

        eg_list = self._load_episode_groups(media_id, title_data=title_data, adapter=adapter, force_refresh=(mode == 'group'))
        chosen_name = ''
        if mode == 'group':
            target_eg_id = str(episode_group_id).strip()
            matched_grp = next((g for g in eg_list if str(g.get('id')) == target_eg_id), None)
            if not matched_grp:
                raise DomainError('NOT_FOUND', '未在 TMDB 中找到指定的剧集组')
            chosen_name = str(matched_grp.get('name') or '')
            override_doc = {
                'media_id': media_id,
                'mode': 'group',
                'episode_group_id': target_eg_id,
                'episode_group_name': chosen_name,
                'title': str(title_data.get('name') or title_hint or ''),
                'updated_at': utcnow(),
            }
            with self.store.transaction() as tx:
                tx.put(OVERRIDE_NS, media_id, override_doc)
        elif mode == 'default':
            override_doc = {
                'media_id': media_id,
                'mode': 'default',
                'episode_group_id': None,
                'episode_group_name': '',
                'title': str(title_data.get('name') or title_hint or ''),
                'updated_at': utcnow(),
            }
            with self.store.transaction() as tx:
                tx.put(OVERRIDE_NS, media_id, override_doc)
        else:
            override_doc = None
            with self.store.transaction() as tx:
                tx.remove(OVERRIDE_NS, media_id)

        # Rebuild only this TV series' groups in the active generation.
        verified = active.get('coverage') == 'complete' and bool(active.get('negative_evidence'))
        sub_task = {
            'id': 'eg-override-' + media_id,
            'kind': 'target_refresh' if verified else 'baseline',
            'generation': gen,
            'inventory_generation': inv_gen,
            'server': dict(active.get('server') or {}),
            'libraries': list(active.get('libraries') or []),
            'uncertain_types': list(active.get('uncertain_types') or []),
            'hard_uncertain_types': list(active.get('hard_uncertain_types') or []),
            'unidentified_years': {k: list(v) for k, v in (active.get('unidentified_years') or {}).items()},
            'negative_evidence': active.get('negative_evidence'),
            'metadata_queue': [],
            'metadata_enqueued': {},
            'metadata_warnings': [],
            'errors': [],
        }
        existing_groups = self._groups_for_title(gen, title_key)
        historical = all(g.get('historical') for g in existing_groups.values()) if existing_groups else (
            self.store.get('title_items:' + inv_gen, title_key) is None
        )
        work_title = {'kind': 'title', 'key': title_key, 'historical': historical, 'force_refresh': False}
        self._metadata(sub_task, work_title, adapter, allow_collection_enqueue=False)
        for sub_work in list(sub_task.get('metadata_queue') or ()):
            self._metadata(sub_task, sub_work, adapter, allow_collection_enqueue=False)

        # Remove any stale season keys for this series that were NOT produced by the new version
        title_items = (self.store.get('title_items:' + inv_gen, title_key, {'items': []}) or {}).get('items') or ()
        server_ver = (active.get('server') or {}).get('version')
        effective_eg = self._match_episode_group(media_id, title_data, title_items, server_ver, adapter=adapter)
        if effective_eg:
            keep_seasons = set(effective_eg['seasons'].keys())
        else:
            keep_seasons = {
                s['season_number'] for s in (title_data.get('seasons') or [])
                if isinstance(s, dict) and type(s.get('season_number')) is int and s['season_number'] >= 1
            }
        if self.config.get('include_specials'):
            keep_seasons.add(0)
        keep_keys = {f'tv:{media_id}:{s}' for s in keep_seasons}
        prefix = f'tv:{media_id}:'
        if hasattr(self.store, 'records_with_prefixes'):
            cur_keys = [gk for gk, _ in self.store.records_with_prefixes('groups:' + gen, (prefix,))]
        else:
            cur_keys = [gk for gk in self.store.keys('groups:' + gen) if gk.startswith(prefix)]
        stale_keys = [gk for gk in cur_keys if gk not in keep_keys]

        mismatch_diags = self._season_mismatch_diagnostics(inv_gen, server_ver)
        with self.store.transaction() as tx:
            current = tx.get('state', 'active')
            if not current or current.get('generation') != gen:
                raise DomainError('STALE_REPORT')
            for gk in stale_keys:
                tx.remove('groups:' + gen, gk)
            all_groups = tx.list_all('groups:' + gen)
            report_rows = [row for g in all_groups if not g.get('historical') for row in g.get('rows', [])]
            report_summary = summary(report_rows, bool(current.get('metadata_complete')),
                                     current.get('coverage') == 'complete')
            new_rev = int(current.get('catalog_revision', 0)) + 1
            tx.put('state', 'active', dict(
                current,
                observed_at=utcnow(),
                catalog_revision=new_rev,
                summary=report_summary,
            ))
            existing_diags = (tx.get('diagnostics', gen, {'items': []}) or {}).get('items', [])
            cleaned_diags = [d for d in existing_diags if not (isinstance(d, dict) and d.get('code') == 'SEASON_NOT_IN_TMDB')]
            tx.put('diagnostics', gen, {'items': self._merge_diagnostics(cleaned_diags, mismatch_diags)})

        return {
            'media_id': media_id,
            'mode': mode,
            'override': override_doc,
            'effective_episode_group': (
                {'id': effective_eg['id'], 'name': effective_eg['name'], 'type': effective_eg.get('type'),
                 'locked': bool(effective_eg.get('locked'))}
                if effective_eg else None
            ),
            'catalog_revision': new_rev,
        }

    def _season_mismatch_diagnostics(self, inv_gen, emby_version=None):
        if not inv_gen:
            return []
        ns = 'title_items:' + inv_gen
        if hasattr(self.store, 'records_with_prefixes'):
            entries = self.store.records_with_prefixes(ns, ('themoviedb:tv:',))
        else:
            entries = ((k, self.store.get(ns, k)) for k in self.store.keys(ns) if k.startswith('themoviedb:tv:'))
        diags = []
        for tkey, doc in entries:
            items = (doc or {}).get('items') or ()
            if not items:
                continue
            title_rec = self.cache.get_record('title:' + tkey)
            title_data = (title_rec or {}).get('value') if isinstance(title_rec, dict) else None
            media_id = tkey.split(':')[-1]
            matched_eg = self._match_episode_group(media_id, title_data, items, emby_version)
            extra_seasons = set(matched_eg['seasons'].keys()) if matched_eg else None
            for diag in season_mismatch_diagnostics(items, title_data, emby_version, extra_allowed_seasons=extra_seasons):
                diags.append({k: v for k, v in diag.items() if k != '_item'})
        return diags

    def _rebuild_group_from_existing(self, task, group, current_titles):
        expected = []
        for row in group.get('rows') or ():
            unit = Unit(TitleKey(row['media_source'], row['media_type'], row['media_id']), row['season'], row['episode'])
            info = {k: row[k] for k in ('title', 'original_title', 'date', 'year', 'episode_title', 'id',
                                        'poster', 'vote_average', 'vote_count', 'series_year') if k in row}
            expected.append((unit, info))
        title_keys = {unit.title.key for unit, _ in expected}
        historical = not any(key in current_titles for key in title_keys)
        work = {'kind': 'season' if group['key'].startswith('tv:') else 'collection',
                'season': group.get('season'), 'historical': historical,
                'original_title': group.get('original_title'),
                'season_name': group.get('season_name'),
                'season_overview': group.get('season_overview'),
                'metadata_stale': group.get('metadata_stale')}
        if group.get('episode_group'):
            work['episode_group'] = group['episode_group']
            if group['key'].startswith('tv:'):
                work['id'] = group['key'].split(':')[1]
        self._group(task, group['key'], group['title'], group.get('poster'), expected, work)

    def _rebuild_series_groups_for_mismatch(self, task, media_id):
        inv_gen = task.get('inventory_generation', task['generation'])
        gen = task['generation']
        current_titles = set(self.store.keys('title_items:' + inv_gen))
        ns = 'groups:' + gen
        prefix = f'tv:{media_id}:'
        if hasattr(self.store, 'records_with_prefixes'):
            matched = [g for _, g in self.store.records_with_prefixes(ns, (prefix,))]
        else:
            matched = [g for g in self.store.list_all(ns) if g.get('key', '').startswith(prefix)]
        for group in matched:
            self._rebuild_group_from_existing(task, group, current_titles)

    def _refresh_metadata_queue(self, task, inventory):
        old_groups = self.store.list_all('groups:' + task['source_generation'])
        records = self.cache.records()
        now = self.cache.clock()
        source_task = next((t for t in self.store.list_all('tasks')
                            if t.get('generation') == task.get('source_generation')), None)
        prev_inv_gen = (source_task or {}).get('inventory_generation') or task.get('source_generation')
        old_units, old_seasons, old_titles, season_info, old_eg_titles = {}, {}, set(), {}, set()
        for group in old_groups:
            has_eg = bool(group.get('episode_group'))
            for row in group.get('rows', []):
                key = f"{row['media_source']}:{row['media_type']}:{row['media_id']}"
                old_titles.add(key)
                if has_eg and row.get('media_type') == 'tv':
                    old_eg_titles.add(key)
                old_units.setdefault(key, set()).add((row.get('season'), row.get('episode')))
                old_seasons.setdefault(key, set()).add(row.get('season'))
                if row.get('media_type') == 'tv' and row.get('season') is not None:
                    season_info[(key, row['season'])] = {
                        'title': group.get('title', row.get('title', '')),
                        'original_title': group.get('original_title') or row.get('original_title'),
                        'poster': group.get('poster'),
                        'historical': group.get('historical', False),
                    }
        inventory_units, inventory_seasons = {}, {}
        for unit in inventory.evidence:
            key = unit.title.key
            inventory_units.setdefault(key, set()).add((unit.season, unit.episode))
            inventory_seasons.setdefault(key, set()).add(unit.season)
        dirty = {str(record.get('target')) for record in self.store.list_all('dirty')}
        tracked = {record['key'] for record in self.store.list_all('tracked') if record.get('key')}
        queued = {}

        def fresh(cache_key):
            record = records.get(cache_key) or {}
            return (record.get('value') is not None and record.get('expires_at', 0) > now
                    and self.cache.current_projection(cache_key, record))

        def add(work):
            key = self._work_key(work)
            if key not in queued:
                queued[key] = work
            elif work.get('force_refresh'):
                queued[key]['force_refresh'] = True

        use_eg = bool(self.config.get('use_episode_groups', True))
        for key in sorted(set(inventory.titles) | tracked):
            historical = key not in inventory.titles
            units = inventory_units.get(key, set())
            seasons = inventory_seasons.get(key, set())
            old_set = old_seasons.get(key, set())
            new_seasons = seasons - old_set
            unexpected_units = units - old_units.get(key, set())
            source, media_type, media_id = key.split(':')
            title = (records.get('title:' + key) or {}).get('value') or {}
            tmdb_seasons = tmdb_season_numbers(title) if media_type == 'tv' else None
            default_conflict = False
            if media_type == 'tv' and tmdb_seasons is not None:
                season_counts = {
                    s['season_number']: s.get('episode_count')
                    for s in (title.get('seasons') or [])
                    if isinstance(s, dict) and type(s.get('season_number')) is int
                }
                for s_num, ep_num in units:
                    if type(s_num) is not int or s_num < 1 or type(ep_num) is not int:
                        continue
                    if s_num not in tmdb_seasons or (type(season_counts.get(s_num)) is int and season_counts[s_num] > 0 and ep_num > season_counts[s_num]):
                        default_conflict = True
                        break
            if media_type == 'tv' and tmdb_seasons is not None:
                valid_new_seasons = (seasons & tmdb_seasons) - old_set
                unmatched_regular = {s for s in seasons if type(s) is int and s >= 1 and s not in tmdb_seasons}
                newly_unmatched = set()
                if unmatched_regular and prev_inv_gen:
                    prev_items = (self.store.get('title_items:' + prev_inv_gen, key, {'items': []}) or {}).get('items') or []
                    prev_seasons = {it.get('ParentIndexNumber') for it in prev_items if it.get('Type') == 'Episode'}
                    newly_unmatched = unmatched_regular - prev_seasons
                elif unmatched_regular:
                    newly_unmatched = unmatched_regular
                need_title = (key not in old_titles or key in dirty or bool(valid_new_seasons)
                              or bool(newly_unmatched) or not fresh('title:' + key))
                force_title = bool((valid_new_seasons or newly_unmatched) and key in old_titles)
            else:
                need_title = key not in old_titles or key in dirty or bool(new_seasons) or not fresh('title:' + key)
                force_title = bool(new_seasons and key in old_titles)
            override = get_override(self.store, media_id) if media_type == 'tv' else None
            override_group_active = bool(override and override.get('mode') == 'group')
            override_default_active = bool(override and override.get('mode') == 'default')
            if media_type == 'tv' and key in old_eg_titles:
                if (not use_eg and not override_group_active) or override_default_active:
                    need_title = True
                    for old_s in old_set:
                        if type(old_s) is int and old_s >= 1 and (tmdb_seasons is None or old_s not in tmdb_seasons):
                            task.setdefault('superseded_groups', []).append(f'tv:{media_id}:{old_s}')
                elif need_title or bool(unexpected_units) or not fresh(f'episode_groups:{media_id}'):
                    need_title = True
            elif media_type == 'tv' and (override_group_active or (use_eg and not override_default_active and (
                    (default_conflict and (bool(unexpected_units) or not fresh(f'episode_groups:{media_id}')))
                    or (bool(title.get('episode_groups')) and not fresh(f'episode_groups:{media_id}'))
            ))):
                need_title = True
            if need_title:
                add({'kind': 'title', 'key': key, 'historical': historical, 'force_refresh': force_title})
            if media_type != 'tv':
                continue
            if (use_eg or override_group_active) and not override_default_active and key in old_eg_titles:
                if self.config['include_specials'] and (0 in old_set or (tmdb_seasons is not None and 0 in tmdb_seasons)):
                    info0 = season_info.get((key, 0)) or {
                        'title': title.get('name') or inventory.titles.get(key, {}).get('title', ''),
                        'original_title': title.get('original_name') or title.get('original_title'),
                        'poster': title.get('poster_path'), 'historical': historical}
                    unexpected0 = any(s == 0 for s, _ in unexpected_units)
                    if not (fresh(f'season:{media_id}:0') and not unexpected0):
                        add({'kind': 'season', 'id': media_id, 'season': 0, **info0, 'force_refresh': unexpected0})
                continue
            known_seasons = set(old_set)
            if tmdb_seasons is not None:
                known_seasons.update(tmdb_seasons)
            else:
                known_seasons.update(s.get('season_number') for s in title.get('seasons', [])
                                     if isinstance(s, dict))
                known_seasons.update(seasons)
            for season in sorted(s for s in known_seasons if type(s) is int and s >= 0):
                if season == 0 and not self.config['include_specials']:
                    continue
                unexpected = any(s == season for s, _ in unexpected_units)
                info = season_info.get((key, season)) or {
                    'title': title.get('name') or inventory.titles.get(key, {}).get('title', ''),
                    'original_title': title.get('original_name') or title.get('original_title'),
                    'poster': title.get('poster_path'), 'historical': historical}
                work = {'kind': 'season', 'id': media_id, 'season': season, **info,
                        'force_refresh': unexpected}
                if fresh(f'season:{media_id}:{season}') and not unexpected:
                    if (records[f'season:{media_id}:{season}']['value'].get('episodes') == []
                            and (key, season) not in season_info):
                        self._pending_season(task, work)
                    continue
                add(work)

        for group in old_groups:
            key = group.get('key', '')
            if key.startswith('collection:') and not fresh(key):
                add({'kind': 'collection', 'id': key.split(':', 1)[1], 'group': key,
                     'title': group.get('title', ''), 'poster': group.get('poster'),
                     'historical': group.get('historical', False)})
        for work in task.pop('retry_metadata_work', []):
            if work.get('kind') in ('title', 'collection', 'season'):
                if work.get('kind') == 'season' and type(work.get('season')) is int and work['season'] >= 1:
                    tkey = f"themoviedb:tv:{work.get('id')}"
                    ts = tmdb_season_numbers((records.get('title:' + tkey) or {}).get('value'))
                    if fresh('title:' + tkey) and ts is not None and work['season'] not in ts:
                        continue
                add(dict(work))
        return list(queued.values())

    def tick(self):
        if self.stopped():
            return
        tasks = [t for t in self.store.list_all('tasks') if t['state'] in ('QUEUED', 'RUNNING')]
        if not tasks:
            return
        task = tasks[0]
        if task['not_before'] > time.time():
            return
        if task['context'] != self.context:
            return self.control(task['id'], 'cancel')
        task['state'] = 'RUNNING'
        deadline = time.monotonic() + max(1, int(self.config.get('time_slice_seconds', 30)))
        local_steps = 0
        while not self.stopped():
            step_started = time.perf_counter()
            try:
                made_network = bool(self._step(task))
            except Exception as exc:
                task['state'] = 'FAILED'
                code = exc.code if isinstance(exc, DomainError) else 'SCAN_INTERNAL_ERROR'
                task['errors'].append({'code': code})
                logger.warning(f'[MediaGaps] scan task={task["id"][:8]} kind={task.get("kind")} phase={task.get("phase")} failed code={code} error_type={type(exc).__name__} elapsed_ms={int((time.perf_counter()-step_started)*1000)}')
                break
            else:
                elapsed_ms = int((time.perf_counter() - step_started) * 1000)
                if task.get('phase') != task.get('_logged_phase'):
                    task['_logged_phase'] = task.get('phase')
                    logger.info(f'[MediaGaps] scan task={task["id"][:8]} kind={task.get("kind")} phase={task.get("phase")} requests={task.get("requests",0)} metadata={task.get("metadata_done",0)} dirty={task.get("dirty_count",0)} elapsed_ms={elapsed_ms}')
                elif elapsed_ms >= 2000:
                    logger.info(f'[MediaGaps] slow scan step task={task["id"][:8]} phase={task.get("phase")} metadata={task.get("metadata_done",0)} elapsed_ms={elapsed_ms}')
            if task['state'] != 'RUNNING' or task.get('phase') == 'done':
                break
            if made_network or time.monotonic() >= deadline or local_steps >= self.MAX_LOCAL_STEPS_PER_TICK:
                break
            live = self.store.get('tasks', task['id'])
            if not live or live.get('state') not in ('QUEUED', 'RUNNING'):
                break
            local_steps += 1
        task['updated_at'] = utcnow()
        if task.get('state') in ('SUCCEEDED', 'FAILED', 'CANCELLED'):
            for transient_key in ('poll_seen', 'poll_series', 'dirty_old_groups', 'dirty_new_groups',
                                  'metadata_enqueued', 'episode_group_titles', 'superseded_groups',
                                  'storage_queue'):
                task.pop(transient_key, None)
        with self.store.transaction() as tx:
            current = tx.get('tasks', task['id'])
            if self.stopped() or not current or current['state'] not in ('QUEUED', 'RUNNING', 'PAUSED'):
                return
            if current['state'] == 'PAUSED':
                task['state'] = 'PAUSED'
            tx.put('tasks', task['id'], task)
        if task['state'] in ('SUCCEEDED', 'FAILED'):
            from .schedule import record_scan_result
            record_scan_result(self.store, self.config, task)
            if task.get('kind') not in ('poll', 'dirty_refresh'):
                try:
                    from .retention import cleanup_generations
                    cleanup_generations(self.store, int(self.config.get('keep_generations', 5)), vacuum=False)
                except Exception:
                    pass

    def _items(self, generation):
        offset = 0
        while True:
            rows = self.store.list('items:' + generation, 1000, offset)
            if not rows:
                return
            yield from rows
            offset += len(rows)

    def _title_key_with_cached_identity(self, item):
        try:
            return title_from_provider(item).key
        except DomainError:
            pass
        if item.get('Type') not in ('Movie', 'Series'):
            return None
        mtype = 'movie' if item.get('Type') == 'Movie' else 'tv'
        providers = item.get('ProviderIds') or {}
        resolved_ids = set()
        for k, v in providers.items():
            src = str(k).strip().lower()
            if src in ('imdb', 'tvdb') and v is not None and str(v).strip():
                cached = self.cache.get(f"identity:{src}:{str(v).strip()}:{mtype}")
                if isinstance(cached, dict) and cached.get('id'):
                    resolved_ids.add(str(cached['id']))
        if len(resolved_ids) == 1:
            try:
                return TitleKey('themoviedb', mtype, next(iter(resolved_ids))).key
            except DomainError:
                return None
        return None

    def _dirty_target(self, task, item, emby_adapter=None, library_id=None):
        if item.get('Type') in ('Movie', 'Series'):
            return self._title_key_with_cached_identity(item)
        if item.get('Type') == 'Episode':
            series_id = str(item.get('SeriesId') or '')
            if not series_id:
                return None
            poll_series = task.setdefault('poll_series', {})
            if series_id in poll_series:
                series = poll_series[series_id]
            else:
                series = self.store.get('items:' + task['inventory_generation'], series_id)
                if not series and emby_adapter is not None and hasattr(emby_adapter, 'items_by_ids'):
                    try:
                        fetched = emby_adapter.items_by_ids(task['server']['id'], [series_id], library_id=library_id)
                        series = next((it for it in (fetched or ()) if str(it.get('Id')) == series_id and it.get('Type') == 'Series'), None)
                    except DomainError:
                        series = None
                poll_series[series_id] = series
            if not series:
                return None
            return self._title_key_with_cached_identity(series)
        return None

    def _prefetch_work(self, work, adapter):
        """Fetch raw TMDB data for one work item (safe to run inside ThreadPoolExecutor)."""
        kind = work['kind']
        if kind == 'title':
            _, media_type, media_id = work['key'].split(':')
            return adapter.title(media_type, media_id)
        if kind == 'collection':
            return adapter.collection(work['id'])
        if kind == 'season':
            return adapter.title('tv', work['id'], work['season'])
        raise DomainError('INVALID_STATE')

    def _step_metadata(self, task):
        """Run zero-throttle cache hits or concurrent TMDB cache-miss batch."""
        queue = task['metadata_queue']
        if not queue:
            task['phase'] = task.get('post_metadata_phase', 'publish')
            return False
        adapter = self.metadata_factory()
        # Fast path: local cache hit incurs zero network delay.
        if self._work_is_cached(queue[0]):
            work = queue[0]
            try:
                self._metadata(task, work, adapter)
                if work.get('metadata_stale'):
                    task['errors'].append({'code': work.get('metadata_stale_reason', 'METADATA_REFRESH_FAILED'),
                        'target': work.get('key', str(work.get('id'))), 'work': dict(work), 'stale': True})
                    task['metadata_errors'] = int(task.get('metadata_errors', 0)) + 1
            except Exception as exc:
                code = exc.code if isinstance(exc, DomainError) else 'METADATA_REFRESH_FAILED'
                task['errors'].append({'code': code, 'target': work.get('key', str(work.get('id'))), 'work': dict(work)})
                task['metadata_errors'] = int(task.get('metadata_errors', 0)) + 1
                logger.warning(f'[MediaGaps] metadata kind={work.get("kind")} code={code} error_type={type(exc).__name__}')
            queue.pop(0)
            task['metadata_done'] += 1
            published_partial = self._maybe_publish_partial(task)
            task['not_before'] = 0
            return published_partial

        # Network path: batch up to tmdb_concurrency consecutive uncached items.
        concurrency = max(1, min(4, int(self.config.get('tmdb_concurrency', 2))))
        batch = []
        for candidate in queue[:concurrency]:
            if batch and self._work_is_cached(candidate):
                break
            batch.append(candidate)

        prefetched = {}
        if len(batch) > 1:
            def fetch_one(idx_work):
                idx, item_work = idx_work
                try:
                    return idx, self._prefetch_work(item_work, adapter), None
                except Exception as exc:
                    return idx, None, exc
            with ThreadPoolExecutor(max_workers=len(batch)) as pool:
                for idx, val, exc in pool.map(fetch_one, enumerate(batch)):
                    prefetched[idx] = (val, exc)

        for idx, work in enumerate(batch):
            try:
                pf = prefetched.get(idx)
                self._metadata(task, work, adapter, prefetched=pf)
                if work.get('metadata_stale'):
                    task['errors'].append({'code': work.get('metadata_stale_reason', 'METADATA_REFRESH_FAILED'),
                        'target': work.get('key', str(work.get('id'))), 'work': dict(work), 'stale': True})
                    task['metadata_errors'] = int(task.get('metadata_errors', 0)) + 1
            except Exception as exc:
                code = exc.code if isinstance(exc, DomainError) else 'METADATA_REFRESH_FAILED'
                task['errors'].append({'code': code, 'target': work.get('key', str(work.get('id'))), 'work': dict(work)})
                task['metadata_errors'] = int(task.get('metadata_errors', 0)) + 1
                logger.warning(f'[MediaGaps] metadata kind={work.get("kind")} code={code} error_type={type(exc).__name__}')
            queue.pop(0)
            task['metadata_done'] += 1
            self._maybe_publish_partial(task)
        task['requests'] += len(batch)
        task['not_before'] = time.time() + (len(batch) * 60.0 / self.config['tmdb_rpm'])
        return True

    def _groups_for_title(self, gen, title_key):
        parts = title_key.split(':')
        if len(parts) != 3:
            return {}
        _, media_type, media_id = parts
        ns = 'groups:' + gen
        if media_type == 'tv':
            return dict(self.store.records_with_prefixes(ns, (f'tv:{media_id}:',)))
        matched = {}
        movie_key = f'movie:{media_id}'
        movie_group = self.store.get(ns, movie_key)
        if movie_group is not None:
            matched[movie_key] = movie_group
        title_record = self.cache.get_record('title:' + title_key) or {}
        collection = (title_record.get('value') or {}).get('belongs_to_collection')
        if isinstance(collection, dict) and collection.get('id'):
            col_key = f"collection:{collection['id']}"
            col_group = self.store.get(ns, col_key)
            if col_group is not None:
                matched[col_key] = col_group
        if not matched:
            for gkey, gval in self.store.records_with_prefixes(ns, ('collection:',)):
                if any(f"{r.get('media_source')}:{r.get('media_type')}:{r.get('media_id')}" == title_key
                       for r in (gval.get('rows') or ())):
                    matched[gkey] = gval
        return matched

    def _step_dirty(self, task):
        """Fast localized incremental refresh for one dirty TitleKey."""
        queue = task.get('dirty_queue') or []
        if not queue:
            task['phase'] = 'dirty_finish'
            return False
        title_key = queue[0]
        active = self.store.get('state', 'active')
        if not active or active.get('generation') != task.get('source_generation'):
            raise DomainError('STALE_REPORT')
        parts = title_key.split(':')
        if len(parts) != 3:
            queue.pop(0)
            task['dirty_done'] = int(task.get('dirty_done', 0)) + 1
            return False
        source, media_type, media_id = parts
        inv_gen = task['inventory_generation']
        gen = task['generation']
        existing_title_doc = self.store.get('title_items:' + inv_gen, title_key, {'items': []}) or {'items': []}
        existing_items = list(existing_title_doc.get('items') or [])
        series_ids = sorted({str(it['Id']) for it in existing_items if it.get('Type') == 'Series' and it.get('Id')})
        server_id = (active.get('server') or {}).get('id') or task.get('server', {}).get('id') or ''
        emby = self.emby_factory()
        target = {'media_source': source, 'media_type': media_type, 'media_id': media_id}
        fresh = emby.target_items(server_id, target, series_ids)
        task['requests'] += 1
        if not fresh:
            if existing_items:
                task['needs_full_recheck'] = True
        else:
            by_id = {str(it['Id']): dict(it) for it in existing_items if it.get('Id')}
            for it in fresh:
                iid = str(it.get('Id') or '')
                if not iid:
                    continue
                prev = by_id.get(iid)
                if prev:
                    libs = sorted(set(prev.get('library_ids') or []) | set(it.get('library_ids') or []))
                    merged = dict(it, library_ids=libs)
                else:
                    merged = dict(it)
                by_id[iid] = merged
            merged_items = list(by_id.values())
            with self.store.transaction() as tx:
                tx.put('title_items:' + inv_gen, title_key, {'items': merged_items})
                for iid, it in by_id.items():
                    tx.put('items:' + inv_gen, iid, it)
            adapter = self.metadata_factory()
            verified = active.get('coverage') == 'complete' and bool(active.get('negative_evidence'))
            if verified:
                task['negative_evidence'] = active['negative_evidence']
            sub_task = dict(task, kind='target_refresh' if verified else 'baseline',
                            metadata_queue=[], metadata_enqueued={})
            existing_groups = self._groups_for_title(gen, title_key)
            for gkey, gval in existing_groups.items():
                task.setdefault('dirty_old_groups', {}).setdefault(gkey, gval)
            try:
                work_title = {'kind': 'title', 'key': title_key, 'historical': False, 'force_refresh': not bool(existing_groups)}
                self._metadata(sub_task, work_title, adapter, allow_collection_enqueue=True)
                enqueued_works = list(sub_task.get('metadata_queue') or [])
                for sub_work in enqueued_works:
                    self._metadata(sub_task, sub_work, adapter, allow_collection_enqueue=True)
                target_keys = set(existing_groups)
                if media_type == 'movie':
                    collection_keys = [w['group'] for w in enqueued_works if w.get('kind') == 'collection' and w.get('group')]
                    if collection_keys:
                        orphan_key = f'movie:{media_id}'
                        if self.store.get('groups:' + gen, orphan_key) is not None:
                            with self.store.transaction() as tx:
                                tx.remove('groups:' + gen, orphan_key)
                        target_keys.discard(orphan_key)
                        target_keys.update(collection_keys)
                    else:
                        target_keys.add(f'movie:{media_id}')
                new_groups = (
                    dict(self.store.records_with_prefixes('groups:' + gen, (f'tv:{media_id}:',)))
                    if media_type == 'tv' else {}
                )
                for gkey in target_keys:
                    if gkey not in new_groups:
                        gval = self.store.get('groups:' + gen, gkey)
                        if gval is not None:
                            new_groups[gkey] = gval
                if self.config.get('storage_verify_enabled') and self.storage_verifier is not None and new_groups:
                    self._apply_storage_verify_to_groups(sub_task, title_key, list(new_groups.keys()))
                    for gkey in list(new_groups.keys()):
                        refreshed = self.store.get('groups:' + gen, gkey)
                        if refreshed is not None:
                            new_groups[gkey] = refreshed
                for gkey, gval in new_groups.items():
                    task.setdefault('dirty_new_groups', {})[gkey] = gval
            except Exception as exc:
                code = exc.code if isinstance(exc, DomainError) else 'METADATA_REFRESH_FAILED'
                task['errors'].append({'code': code, 'target': title_key})
                logger.warning(f'[MediaGaps] dirty_refresh metadata target={title_key} code={code}')
        queue.pop(0)
        task['dirty_done'] = int(task.get('dirty_done', 0)) + 1
        if not queue:
            task['phase'] = 'dirty_finish'
        task['not_before'] = time.time() + (60.0 / self.config['emby_rpm'])
        return True

    def _finish_dirty(self, task):
        old_partial = False
        pre_active = self.store.get('state', 'active') or {}
        pre_inv = pre_active.get('inventory_generation', pre_active.get('generation'))
        pre_ver = (pre_active.get('server') or {}).get('version')
        mismatch_diags = self._season_mismatch_diagnostics(pre_inv, pre_ver) if pre_inv else []
        with self.store.transaction() as tx:
            current = tx.get('tasks', task['id'])
            if self.stopped() or not current or current['state'] not in ('RUNNING', 'QUEUED'):
                raise DomainError('SCOPE_CHANGED')
            active = tx.get('state', 'active')
            if not active or active.get('generation') != task.get('source_generation'):
                raise DomainError('STALE_REPORT')
            old_partial = bool(active.get('partial'))
            all_groups = tx.list_all('groups:' + active['generation'])
            report_rows = [row for g in all_groups if not g.get('historical') for row in g.get('rows', [])]
            report_summary = summary(report_rows, bool(active.get('metadata_complete')),
                                     active.get('coverage') == 'complete')
            active = dict(active,
                          observed_at=utcnow(),
                          catalog_revision=int(active.get('catalog_revision', 0)) + 1,
                          summary=report_summary)
            tx.put('state', 'active', active)
            existing_diags = (tx.get('diagnostics', active['generation'], {'items': []}) or {}).get('items', [])
            cleaned_diags = [d for d in existing_diags if not (isinstance(d, dict) and d.get('code') == 'SEASON_NOT_IN_TMDB')]
            tx.put('diagnostics', active['generation'], {'items': self._merge_diagnostics(cleaned_diags, mismatch_diags)})
            for key, revision in (task.get('dirty_snapshot') or {}).items():
                cur = tx.get('dirty', key)
                if cur and cur.get('revision', 0) <= revision:
                    tx.remove('dirty', key)
            if task.get('needs_full_recheck'):
                tx.put('state', 'reconcile_required', {'required': True, 'reason': 'DIRTY_POSSIBLE_DELETION'})
        if self.notifier is not None:
            try:
                old_groups = list((task.get('dirty_old_groups') or {}).values())
                new_groups = list((task.get('dirty_new_groups') or {}).values())
                if old_groups and new_groups:
                    self.notifier.on_report_updated(old_groups, new_groups, kind='dirty_refresh', old_partial=old_partial)
            except Exception:
                logger.warning('[MediaGaps] dirty_refresh notify failed')
        for transient_key in ('dirty_old_groups', 'dirty_new_groups', 'metadata_enqueued'):
            task.pop(transient_key, None)
        task['state'] = 'SUCCEEDED'
        task['phase'] = 'done'
        task['not_before'] = 0
        return False

    def _build_storage_verify_queue(self, task):
        gen = task['generation']
        compiled = compile_rules(self.store.list_all('rules'))
        group_ignored = compiled.collection | compiled.season
        by_title = {}
        for grp in self.store.list_all('groups:' + gen):
            if grp.get('historical'):
                continue
            gkey = grp.get('key', '')
            if gkey in group_ignored:
                continue
            for row in grp.get('rows') or ():
                if row.get('eligibility') != 'eligible' or row.get('inventory_state') not in ('missing', 'unverified'):
                    continue
                if compiled.is_row_ignored(row, gkey):
                    continue
                src = row.get('media_source') or 'themoviedb'
                mtype = row.get('media_type')
                mid = str(row.get('media_id') or '')
                if mtype and mid:
                    tkey = f'{src}:{mtype}:{mid}'
                    by_title.setdefault(tkey, set()).add(gkey)
        return [{'title_key': tk, 'group_keys': sorted(gkeys)} for tk, gkeys in sorted(by_title.items())]

    def _apply_storage_verify_to_groups(self, task, title_key, group_keys):
        if not self.storage_verifier or not group_keys:
            return {'network_calls': 0, 'matched': 0}
        gen = task['generation']
        inv_gen = task.get('inventory_generation', gen)
        compiled = compile_rules(self.store.list_all('rules'))
        group_ignored = compiled.collection | compiled.season
        candidate_rows = []
        title_meta = None
        for gkey in group_keys:
            if gkey in group_ignored:
                continue
            grp = self.store.get('groups:' + gen, gkey)
            if not grp or grp.get('historical'):
                continue
            for row in grp.get('rows') or ():
                if row.get('eligibility') != 'eligible' or row.get('inventory_state') not in ('missing', 'unverified'):
                    continue
                if compiled.is_row_ignored(row, gkey):
                    continue
                row_tkey = f"{row.get('media_source') or 'themoviedb'}:{row.get('media_type')}:{row.get('media_id')}"
                if row_tkey != title_key:
                    continue
                candidate_rows.append(row)
                if title_meta is None:
                    mtype = row.get('media_type')
                    title_meta = {
                        'media_source': row.get('media_source') or 'themoviedb',
                        'media_type': mtype,
                        'media_id': str(row.get('media_id') or ''),
                        'title': grp.get('title') or row.get('title') or '',
                        'original_title': grp.get('original_title') or row.get('original_title'),
                        'year': row.get('series_year') if mtype == 'tv' else row.get('year'),
                    }
        if not candidate_rows or title_meta is None:
            return {'network_calls': 0, 'matched': 0}

        res = self.storage_verifier.verify_missing_units(title_key, title_meta, candidate_rows, force_refresh=False)
        matched = res.get('matched_units') or {}
        errored = res.get('status') in ('rate_limited', 'error')
        candidate_keys = {r['key'] for r in candidate_rows}
        verified = task['kind'] == 'target_refresh' and bool(task.get('negative_evidence'))
        sync_by_group = {}
        with self.store.transaction() as tx:
            for gkey in group_keys:
                grp = tx.get('groups:' + gen, gkey)
                if not grp:
                    continue
                ledger = tx.get('storage_sync', gkey) or {}
                timed_out_keys = set(ledger.get('unit_keys') or ()) if ledger.get('state') == 'timeout' else set()
                changed = False
                for row in grp.get('rows') or ():
                    rk = row.get('key')
                    if rk not in candidate_keys:
                        continue
                    if rk in matched:
                        info = matched[rk]
                        f = info['file']
                        is_timeout = rk in timed_out_keys
                        row['inventory_state'] = 'unverified'
                        row['storage_state'] = 'present'
                        row['diagnostic_codes'] = ['STORAGE_SYNC_TIMEOUT'] if is_timeout else ['STORAGE_PRESENT_PENDING_SYNC']
                        row['absence_evidence'] = None
                        row['version_count'] = None
                        row['storage_evidence'] = {
                            'storage': info['storage'],
                            'path': f.get('path'),
                            'name': f.get('name'),
                            'size': f.get('size'),
                            'source': info.get('source'),
                            'observed_at': info.get('observed_at'),
                            'sync_status': 'timeout' if is_timeout else 'pending',
                        }
                        changed = True
                        if not is_timeout:
                            sync_by_group.setdefault(gkey, []).append(dict(info, unit_key=rk, group_key=gkey))
                    elif errored and row.get('inventory_state') == 'missing':
                        row['inventory_state'] = 'unverified'
                        row['diagnostic_codes'] = ['STORAGE_VERIFY_PENDING']
                        row['absence_evidence'] = None
                        row['version_count'] = None
                        changed = True
                if changed:
                    grp['summary'] = summary(
                        grp['rows'],
                        metadata_complete=not bool(grp.get('metadata_stale')),
                        inventory_complete=verified,
                    )
                    tx.put('groups:' + gen, gkey, grp)

        if self.storage_sync is not None and self.config.get('storage_auto_sync', True) and sync_by_group:
            series_ids = []
            if title_meta['media_type'] == 'tv':
                tdoc = self.store.get('title_items:' + inv_gen, title_key, {'items': []}) or {'items': []}
                series_ids = sorted({str(it['Id']) for it in (tdoc.get('items') or ()) if it.get('Type') == 'Series' and it.get('Id')})
            for gkey, items in sync_by_group.items():
                try:
                    self.storage_sync.sync_group_items(gkey, items, series_ids=series_ids, manual=False)
                except Exception as exc:
                    logger.warning(f'[MediaGaps] auto storage_sync failed group={gkey} err={type(exc).__name__}')

        return {'network_calls': int(res.get('network_calls', 0)), 'matched': len(matched)}

    def _step_storage_verify(self, task):
        queue = task.get('storage_queue') or []
        if not queue:
            task['phase'] = 'recheck_final_server'
            task['not_before'] = 0
            return False
        work = queue.pop(0)
        res = self._apply_storage_verify_to_groups(task, work['title_key'], work.get('group_keys') or ())
        task['storage_done'] = int(task.get('storage_done', 0)) + 1
        if not queue:
            task['phase'] = 'recheck_final_server'
        calls = int(res.get('network_calls', 0))
        if calls > 0:
            task['requests'] += calls
            task['not_before'] = time.time() + 0.5
            return True
        task['not_before'] = 0
        return False

    def _step(self, task):
        phase = task['phase']
        if phase == 'dirty_step':
            return self._step_dirty(task)
        if phase == 'dirty_finish':
            return self._finish_dirty(task)
        if phase == 'storage_verify':
            return self._step_storage_verify(task)
        if phase.startswith('recheck_'):
            TargetRecheck(self).step(task)
            task['not_before'] = time.time() + (60.0 / self.config['emby_rpm'])
            return True
        if phase == 'discover':
            adapter = self.emby_factory()
            task['server'] = adapter.server()
            task['phase'] = 'libraries'
            task['requests'] += 1
            task['not_before'] = time.time() + (60.0 / self.config['emby_rpm'])
            return True
        elif phase == 'libraries':
            task['libraries'] = self.emby_factory().libraries()
            if not task['libraries']:
                raise DomainError('NO_RELEVANT_LIBRARIES')
            if task['kind'] == 'poll':
                poll_state = self.store.get('state', 'poll_state', {}) or {}
                if poll_state.get('query_contract') and poll_state.get('query_contract') != 'min-date-last-saved-v1':
                    raise DomainError('POLL_CONTRACT_CHANGED')
                if poll_state.get('server_id') and poll_state['server_id'] != task['server'].get('id'):
                    raise DomainError('POLL_SCOPE_CHANGED')
                if poll_state.get('libraries') and topology(poll_state['libraries']) != topology(task['libraries']):
                    raise DomainError('POLL_SCOPE_CHANGED')
                task['phase'] = 'changed'
                task['poll_started_at'] = utcnow()
                task['dirty_count'] = int(task.get('dirty_count', 0))
                task['poll_seen'] = {}
                task['poll_complete'] = True
            else:
                task['phase'] = 'inventory'
            task['requests'] += 1
            task['not_before'] = time.time() + (60.0 / self.config['emby_rpm'])
            return True
        elif phase == 'inventory':
            lib = task['libraries'][task['library_index']]
            page = self.emby_factory().page(task['server']['id'], lib['id'], task['offset'], self.config['emby_page_size'])
            total = validate_page(page, task['offset'], task['total'])
            with self.store.transaction() as tx:
                for item in page['Items']:
                    key = str(item['Id'])
                    previous = tx.get('items:' + task['generation'], key)
                    if previous:
                        item['library_ids'] = sorted(set(previous['library_ids']) | set(item['library_ids']))
                        if any(previous.get(k) != item.get(k) for k in ('ProviderIds', 'SeriesId', 'IndexNumber', 'IndexNumberEnd', 'ParentIndexNumber')):
                            raise DomainError('PAGINATION_DRIFT')
                    tx.put('items:' + task['generation'], key, item)
            task['offset'] += len(page['Items'])
            task['total'] = total
            if task['offset'] >= total:
                task['library_index'] += 1
                task['offset'], task['total'] = 0, None
                if task['library_index'] == len(task['libraries']):
                    task['phase'] = 'identity_queue'
            task['requests'] += 1
            task['not_before'] = time.time() + (60.0 / self.config['emby_rpm'])
            return True
        elif phase == 'identity_queue':
            queue = []
            for item in self._items(task['generation']):
                if item.get('Type') not in ('Movie', 'Series'):
                    continue
                if extract_tmdb_ids(item):
                    continue
                providers = item.get('ProviderIds') or {}
                by_src = {}
                for k, v in providers.items():
                    src = str(k).strip().lower()
                    if src in ('imdb', 'tvdb') and v is not None and str(v).strip():
                        by_src.setdefault(src, set()).add(str(v).strip())
                if any(len(vals) > 1 for vals in by_src.values()):
                    continue
                ordered = [(src, next(iter(by_src[src]))) for src in ('imdb', 'tvdb') if src in by_src]
                if len(ordered) == 1:
                    source, media_id = ordered[0]
                    queue.append({'item_id': str(item['Id']), 'source': source, 'media_id': media_id,
                                  'media_type': 'movie' if item.get('Type') == 'Movie' else 'tv'})
                elif len(ordered) > 1:
                    source, media_id = ordered[0]
                    queue.append({'item_id': str(item['Id']), 'source': source, 'media_id': media_id,
                                  'candidates': [{'source': s, 'media_id': m} for s, m in ordered],
                                  'media_type': 'movie' if item.get('Type') == 'Movie' else 'tv'})
            if len(queue) > 500:
                task['errors'].append({'code': 'IDENTITY_QUEUE_LIMIT', 'target': str(len(queue))})
                queue = queue[:500]
            task['identity_queue'] = queue
            task['identity_done'] = 0
            task['phase'] = 'identity' if queue else task.get('post_identity_phase', 'index')
            task['not_before'] = 0
            return False
        elif phase == 'identity':
            queue = task.get('identity_queue') or []
            if not queue:
                task['phase'] = task.get('post_identity_phase', 'index')
                task['not_before'] = 0
                return False
            work = queue[0]
            candidates = work.get('candidates') or [{'source': work['source'], 'media_id': work['media_id']}]
            network_calls = 0
            adapter = None
            try:
                resolved = []
                last_err = None
                for cand in candidates:
                    c_src, c_mid = cand['source'], cand['media_id']
                    cache_key = f"identity:{c_src}:{c_mid}:{work['media_type']}"
                    data = self.cache.get(cache_key)
                    if data is None:
                        if adapter is None:
                            adapter = self.metadata_factory()
                        try:
                            data = adapter.convert_identity(c_src, c_mid, work['media_type'])
                            self.cache.put(cache_key, data, 30 * 86400)
                            network_calls += 1
                        except DomainError as sub_exc:
                            network_calls += 1
                            last_err = sub_exc
                            continue
                    if isinstance(data, dict) and data.get('id'):
                        resolved.append((c_src, c_mid, data))
                unique_ids = {str(r[2]['id']) for r in resolved}
                if len(unique_ids) > 1:
                    raise DomainError('IDENTITY_CONFLICT')
                if not unique_ids:
                    raise (last_err or DomainError('IDENTITY_CONVERSION_FAILED'))
                chosen_src, chosen_mid, chosen_data = resolved[0]
                with self.store.transaction() as tx:
                    item = tx.get('items:' + task['generation'], work['item_id'])
                    if item:
                        providers = dict(item.get('ProviderIds') or {})
                        providers['Tmdb'] = str(chosen_data['id'])
                        item['ProviderIds'] = providers
                        item['identity_conversion'] = {'source': chosen_src, 'media_id': chosen_mid,
                                                       'tmdb': str(chosen_data['id'])}
                        tx.put('items:' + task['generation'], work['item_id'], item)
            except DomainError as exc:
                network_calls = max(1, network_calls)
                task['errors'].append({'code': exc.code, 'target': work['item_id'], 'work': {'kind': 'identity', **work}})
            except Exception:
                network_calls = max(1, network_calls)
                task['errors'].append({'code': 'IDENTITY_CONVERSION_FAILED', 'target': work['item_id'],
                                       'work': {'kind': 'identity', **work}})
            queue.pop(0)
            task['identity_done'] = int(task.get('identity_done', 0)) + 1
            if not queue:
                task['phase'] = task.get('post_identity_phase', 'index')
            if network_calls > 0:
                task['requests'] += network_calls
                task['not_before'] = time.time() + (network_calls * 60.0 / self.config['tmdb_rpm'])
                return True
            task['not_before'] = 0
            return False
        elif phase == 'changed':
            lib = task['libraries'][task['library_index']]
            emby = self.emby_factory()
            page = emby.changed_page(task['server']['id'], lib['id'], task['offset'],
                                     self.config['emby_page_size'], task.get('since'))
            total = validate_page(page, task['offset'], task['total'])
            poll_series = task.setdefault('poll_series', {})
            for row_item in page['Items']:
                if row_item.get('Type') == 'Series' and row_item.get('Id'):
                    poll_series[str(row_item['Id'])] = row_item
            with self.store.transaction() as tx:
                for item in page['Items']:
                    item_id = str(item.get('Id') or '')
                    seen_key = lib['id'] + ':' + item_id
                    if not item_id or seen_key in task.get('poll_seen', {}):
                        raise DomainError('POLL_PAGINATION_DRIFT')
                    task.setdefault('poll_seen', {})[seen_key] = 1
                    key = self._dirty_target(task, item, emby_adapter=emby, library_id=lib['id'])
                    if not key:
                        previous = tx.get('items:' + task['inventory_generation'], item_id)
                        if previous and semantic(previous) == semantic(item):
                            task['unchanged_unidentified'] = int(task.get('unchanged_unidentified', 0)) + 1
                            continue
                        task['poll_complete'] = False
                        tx.put('state', 'reconcile_required', {'required': True, 'reason': 'POLL_UNKNOWN_IDENTITY'})
                        continue
                    if enqueue_dirty(tx, key):
                        task['dirty_count'] = int(task.get('dirty_count', 0)) + 1
                    else:
                        task['poll_complete'] = False
            task['offset'] += len(page['Items'])
            task['total'] = total
            if task['offset'] >= total:
                task['library_index'] += 1
                task['offset'], task['total'] = 0, None
                if task['library_index'] == len(task['libraries']):
                    task['phase'] = 'poll_done'
            task['requests'] += 1
            task['not_before'] = time.time() + (60.0 / self.config['emby_rpm'])
            return True
        elif phase == 'poll_done':
            incomplete = not task.get('poll_complete', True)
            with self.store.transaction() as tx:
                current = tx.get('tasks', task['id'])
                if self.stopped() or current['state'] not in ('RUNNING', 'QUEUED'):
                    raise DomainError('SCOPE_CHANGED')
                state = tx.get('state', 'poll_state', {}) or {}
                if incomplete:
                    state.update(last_poll_attempt=utcnow(), reconcile_required={'required': True,
                                 'reason': 'POLL_INCOMPLETE'})
                    tx.put('state', 'poll_state', state)
                    tx.put('state', 'reconcile_required', {'required': True, 'reason': 'POLL_INCOMPLETE'})
                else:
                    state.update({
                        'last_poll_at': task.get('poll_started_at') or utcnow(),
                        'watermark': task.get('poll_started_at') or utcnow(),
                        'completed_at': utcnow(), 'since': task.get('since'),
                        'dirty_pending': task.get('dirty_count', 0),
                        'server_id': task.get('server', {}).get('id'),
                        'libraries': task.get('libraries') or [],
                        'query_contract': 'min-date-last-saved-v1',
                        'reconcile_required': state.get('reconcile_required', False),
                    })
                    tx.put('state', 'poll_state', state)
            task.pop('poll_seen', None)
            task.pop('poll_series', None)
            if incomplete:
                raise DomainError('POLL_INCOMPLETE')
            task['state'] = 'SUCCEEDED'
            task['phase'] = 'done'
            task['not_before'] = 0
            return False
        elif phase == 'index':
            all_items = list(self._items(task['generation']))
            inventory = build_inventory(all_items, multi_episode_limit=self._multi_ep_limit(),
                                        emby_version=task['server'].get('version'),
                                        strict_identity_scope=self._strict_identity())
            series = {}
            by_title = {}
            for item in all_items:
                if item.get('Type') in ('Movie', 'Series'):
                    try:
                        key = title_from_provider(item).key
                        by_title.setdefault(key, []).append(item)
                        if item['Type'] == 'Series':
                            series[item['Id']] = key
                    except DomainError:
                        pass
            for item in all_items:
                if item.get('Type') == 'Episode' and item.get('SeriesId') in series:
                    by_title.setdefault(series[item['SeriesId']], []).append(item)
            task['uncertain_types'] = sorted(inventory.uncertain_types)
            task['hard_uncertain_types'] = sorted(inventory.hard_uncertain_types)
            task['unidentified_years'] = {k: sorted((y for y in v if y is not None)) + ([None] if None in v else [])
                                          for k, v in inventory.unidentified_years.items()}
            if task['kind'] == 'target_refresh':
                task['metadata_queue'] = self._refresh_metadata_queue(task, inventory)
                task['refreshed_groups'] = list(task.pop('superseded_groups', []))
                task['post_metadata_phase'] = 'rebuild_groups'
                task['phase'] = 'metadata' if task['metadata_queue'] else 'rebuild_groups'
            else:
                task['metadata_queue'] = [{'kind': 'title', 'key': k} for k in sorted(inventory.titles)]
                for tracked in self.store.list_all('tracked'):
                    if tracked['key'] not in inventory.titles:
                        task['metadata_queue'].append({'kind': 'title', 'key': tracked['key'], 'historical': True})
                task['phase'] = 'metadata'
            with self.store.transaction() as tx:
                if hasattr(tx, 'put_many'):
                    tx.put_many('tracked', {key: {'key': key} for key in inventory.titles})
                    tx.put_many('title_items:' + task['generation'], {key: {'items': items} for key, items in by_title.items()})
                else:
                    for key in inventory.titles:
                        tx.put('tracked', key, {'key': key})
                    for key, items in by_title.items():
                        tx.put('title_items:' + task['generation'], key, {'items': items})
                tx.put('diagnostics', task['generation'], {'items': inventory.diagnostics})
            task['not_before'] = 0
            return False
        elif phase == 'rebuild_index':
            inventory = build_inventory(list(self._items(task['inventory_generation'])),
                                        multi_episode_limit=self._multi_ep_limit(),
                                        emby_version=task['server'].get('version'),
                                        strict_identity_scope=self._strict_identity())
            task['uncertain_types'] = sorted(inventory.uncertain_types)
            task['hard_uncertain_types'] = sorted(inventory.hard_uncertain_types)
            task['unidentified_years'] = {k: sorted((y for y in v if y is not None)) + ([None] if None in v else [])
                                          for k, v in inventory.unidentified_years.items()}
            mismatch_diags = self._season_mismatch_diagnostics(
                task['inventory_generation'], (task.get('server') or {}).get('version'))
            with self.store.transaction() as tx:
                tx.put('diagnostics', task['generation'], {
                    'items': self._merge_diagnostics(inventory.diagnostics, mismatch_diags)})
            task['phase'] = 'rebuild_groups'
            task['not_before'] = 0
            return False
        elif phase == 'rebuild_groups':
            current_titles = set(self.store.keys('title_items:' + task.get('inventory_generation', task['generation'])))
            groups = self.store.list('groups:' + task['source_generation'], 100, task['rebuild_offset'])
            for group in groups:
                if self.stopped():
                    return False
                if group['key'] in task.get('refreshed_groups', []):
                    continue
                self._rebuild_group_from_existing(task, group, current_titles)
            task['rebuild_offset'] += len(groups)
            if len(groups) < 100:
                if (task['kind'] == 'target_refresh'
                        and self.config.get('storage_verify_enabled')
                        and self.storage_verifier is not None):
                    queue = self._build_storage_verify_queue(task)
                    task['storage_queue'] = queue
                    task['storage_done'] = 0
                    task['storage_total'] = len(queue)
                    task['phase'] = 'storage_verify' if queue else 'recheck_final_server'
                else:
                    task['phase'] = 'recheck_final_server' if task['kind'] == 'target_refresh' else 'publish'
            task['not_before'] = 0
            return False
        elif phase == 'metadata':
            return self._step_metadata(task)
        elif phase == 'publish':
            old_groups_for_notify = None
            old_partial = False
            new_groups_for_notify = None
            inv_gen_for_diag = task.get('inventory_generation', task['generation'])
            server_ver_for_diag = (task.get('server') or {}).get('version')
            mismatch_diags = self._season_mismatch_diagnostics(inv_gen_for_diag, server_ver_for_diag)
            with self.store.transaction() as tx:
                current = tx.get('tasks', task['id'])
                state = tx.get('state', 'context')
                if self.stopped() or current['state'] not in ('RUNNING', 'QUEUED') or state != task['context']:
                    raise DomainError('SCOPE_CHANGED')
                verified = task['kind'] == 'target_refresh' and bool(task.get('recheck_completed'))
                if task['kind'] == 'target_refresh':
                    active = tx.get('state', 'active')
                    if not verified or not active or active['generation'] != task['source_generation']:
                        raise DomainError('STALE_REPORT')
                old_active = tx.get('state', 'active')
                old_partial = bool(old_active and old_active.get('partial'))
                if (self.notifier is not None and self.config.get('notify_new_gaps')
                        and task['kind'] == 'target_refresh' and old_active and not old_partial):
                    old_groups_for_notify = tx.list_all('groups:' + old_active['generation'])
                revisions = tx.get('state', 'revisions', {}) or {}
                if old_active and topology(old_active.get('libraries') or []) != topology(task['libraries']):
                    revisions['scope'] = int(revisions.get('scope', 1)) + 1
                    context = tx.get('state', 'context', {}) or {}
                    context['scope_revision'] = revisions['scope']
                    tx.put('state', 'context', context)
                    self.context['scope_revision'] = revisions['scope']
                tx.put('state', 'revisions', {'policy': int(revisions.get('policy', 1)),
                                              'scope': int(revisions.get('scope', 1)),
                                              'ignore': int(revisions.get('ignore', 1))})
                all_new_groups = tx.list_all('groups:' + task['generation'])
                if old_groups_for_notify is not None:
                    new_groups_for_notify = all_new_groups
                report_rows = [row for group in all_new_groups
                               if not group.get('historical') for row in group.get('rows', [])]
                report_summary = summary(report_rows, not bool(task['errors']), verified)
                ver = task['server'].get('version')
                existence_contract = 'emby-4.8+-virtual-only' if supports_implicit_nonvirtual(ver) else 'explicit-location-type'
                existing_diags = (tx.get('diagnostics', task['generation'], {'items': []}) or {}).get('items', [])
                cleaned_diags = [d for d in existing_diags if not (isinstance(d, dict) and d.get('code') == 'SEASON_NOT_IN_TMDB')]
                tx.put('diagnostics', task['generation'], {'items': self._merge_diagnostics(cleaned_diags, mismatch_diags)})
                tx.put('state', 'active', {
                    'generation': task['generation'], 'observed_at': utcnow(),
                    'catalog_revision': 0,
                    'scope_id': self.context.get('scope_id'),
                    'scope_revision': self.context.get('scope_revision'),
                    'policy_revision': self.context.get('policy_revision'),
                    'coverage': 'complete' if verified else 'partial',
                    'code': 'TARGET_RECHECK_COMPLETED' if verified else 'TARGET_RECHECK_NOT_VERIFIED',
                    'negative_evidence': dict(task['negative_evidence'], completed_at=task['recheck_completed']) if verified else None,
                    'inventory_generation': task.get('inventory_generation', task['generation']),
                    'inventory_observed_at': task.get('inventory_observed_at', task['created_at']),
                    'existence_contract': existence_contract,
                    'metadata_complete': not task['errors'],
                    'metadata_pending_count': len(task.get('metadata_warnings', [])),
                    'uncertain_types': task.get('uncertain_types', []),
                    'hard_uncertain_types': task.get('hard_uncertain_types', []),
                    'unidentified_years': task.get('unidentified_years', {}),
                    'server': task['server'], 'libraries': task['libraries'],
                    'summary': report_summary,
                })
                if task['kind'] == 'target_refresh':
                    for key, revision in task.get('dirty_snapshot', {}).items():
                        current_dirty = tx.get('dirty', key)
                        if current_dirty and current_dirty.get('revision', 0) <= revision:
                            tx.remove('dirty', key)
                    tx.put('state', 'reconcile_required', {'required': False})
                    poll_state = tx.get('state', 'poll_state', {}) or {}
                    poll_state['reconcile_required'] = {'required': False}
                    poll_state['last_reconcile_at'] = utcnow()
                    poll_state['watermark'] = advance_watermark(
                        poll_state.get('watermark') or '',
                        start=task['created_at'],
                        complete=True, enqueued=True, persisted=True, contract_matches=True,
                    )
                    tx.put('state', 'poll_state', poll_state)
            if self.notifier is not None and old_groups_for_notify is not None and new_groups_for_notify is not None:
                try:
                    self.notifier.on_report_updated(old_groups_for_notify, new_groups_for_notify,
                                                    kind=task['kind'], old_partial=old_partial)
                except Exception:
                    logger.warning('[MediaGaps] publish notify failed')
            task['state'] = 'SUCCEEDED'
            task['phase'] = 'done'
            task['not_before'] = 0
            return False
        raise DomainError('INVALID_STATE')

    def _maybe_publish_partial(self, task):
        if task['kind'] != 'baseline' or self.stopped():
            return False
        active = self.store.get('state', 'active')
        if active and not active.get('partial'):
            return False
        total = int(task.get('metadata_done', 0)) + len(task.get('metadata_queue', []))
        if total <= 0:
            return False
        ratio = int(task.get('metadata_done', 0)) / total
        stage = int(task.get('partial_stage', 0))
        milestones = (0.25, 0.5, 0.75)
        if stage >= len(milestones) or ratio < milestones[stage]:
            return False
        generation = uuid.uuid4().hex
        with self.store.transaction() as tx:
            if task.get('id'):
                current = tx.get('tasks', task['id'])
                if (not current or current.get('state') not in ('QUEUED', 'RUNNING')
                        or self.stopped() or tx.get('state', 'context') != task.get('context')):
                    return False
            if hasattr(tx, 'copy_namespace'):
                tx.copy_namespace('groups:' + task['generation'], 'groups:' + generation)
            else:
                for group in tx.list('groups:' + task['generation'], 100000):
                    tx.put('groups:' + generation, group['key'], group)
            tx.put('diagnostics', generation, tx.get('diagnostics', task['generation'], {'items': []}))
            tx.put('state', 'active', {
                'generation': generation, 'partial': True, 'catalog_revision': 0,
                'observed_at': utcnow(), 'inventory_generation': task['generation'],
                'scope_id': self.context.get('scope_id'),
                'scope_revision': self.context.get('scope_revision'),
                'policy_revision': self.context.get('policy_revision'),
                'inventory_observed_at': task.get('inventory_observed_at', task['created_at']),
                'coverage': 'partial', 'code': 'PARTIAL_REPORT',
                'negative_evidence': None, 'metadata_complete': False,
                'server': task.get('server'), 'libraries': task.get('libraries'),
                'progress': {'done': task.get('metadata_done', 0), 'total': total},
            })
        task['partial_stage'] = stage + 1
        return True

    def _metadata_value(self, work, cache_key, ttl, fetch, validate=lambda value: None):
        record = self.cache.get_record(cache_key)
        work.pop('metadata_stale', None)
        work.pop('metadata_stale_reason', None)
        previous = record.get('value') if record else None
        previous_valid = previous is not None
        if previous_valid:
            try:
                validate(previous)
            except (DomainError, TypeError, ValueError):
                previous_valid = False
        if (previous_valid and self.cache.current_projection(cache_key, record) and not work.get('force_refresh')
                and record.get('expires_at', 0) > self.cache.clock()):
            return previous
        try:
            data = fetch()
            validate(data)
            self.cache.put(cache_key, data, ttl)
            return data
        except Exception as exc:
            if previous_valid:
                work['metadata_stale'] = record.get('first_stored_at') or record.get('stored_at')
                work['metadata_stale_reason'] = getattr(exc, 'code', 'METADATA_REFRESH_FAILED')
                return previous
            raise

    def _metadata(self, task, work, adapter, prefetched=None, allow_collection_enqueue=False):
        generation = task['generation']

        def fetch_using(fn):
            if prefetched is not None:
                val, exc = prefetched
                if exc is not None:
                    raise exc
                return val
            return fn()

        if work['kind'] == 'title':
            source, media_type, media_id = work['key'].split(':')
            cache_key = 'title:' + work['key']

            def validate_title(data):
                if not isinstance(data, dict):
                    raise DomainError('METADATA_PENDING')
                if media_type == 'tv' and not isinstance(data.get('seasons'), list):
                    raise DomainError('METADATA_PENDING')

            data = self._metadata_value(work, cache_key, self._ttl(work, {}),
                                        lambda: fetch_using(lambda: adapter.title(media_type, media_id)),
                                        validate_title)
            if media_type == 'movie':
                collection = data.get('belongs_to_collection')
                if collection and collection.get('id'):
                    key = 'collection:' + str(collection['id'])
                    if allow_collection_enqueue or not self.store.get('groups:' + generation, key):
                        self._enqueue_metadata(task, {'kind': 'collection', 'id': str(collection['id']), 'group': key,
                            'title': collection.get('name', ''), 'poster': collection.get('poster_path'),
                            'historical': work.get('historical', False),
                            'force_refresh': allow_collection_enqueue})
                else:
                    orig = data.get('original_title') or data.get('original_name')
                    work_with_orig = dict(work, original_title=orig)
                    self._group(task, 'movie:' + media_id, data.get('title', ''), data.get('poster_path'),
                                [(Unit(TitleKey(source, 'movie', media_id)), {
                                    'title': data.get('title', ''), 'original_title': orig,
                                    'date': data.get('release_date'),
                                    'poster': data.get('poster_path'), 'vote_average': data.get('vote_average'),
                                    'vote_count': data.get('vote_count')})], work_with_orig)
            else:
                if 'seasons' not in data:
                    raise DomainError('METADATA_PENDING')
                inv_gen = task.get('inventory_generation', generation)
                title_items = (self.store.get('title_items:' + inv_gen, work['key'], {'items': []}) or {}).get('items') or ()
                server_ver = (task.get('server') or {}).get('version')
                matched_eg = self._match_episode_group(media_id, data, title_items, server_ver, adapter=adapter)
                if matched_eg:
                    eg_seasons_sorted = sorted(matched_eg['seasons'])
                    task.setdefault('episode_group_titles', {})[str(media_id)] = eg_seasons_sorted
                    orig = data.get('original_name') or data.get('original_title')
                    series_info = {'series_year': str(data.get('first_air_date') or '')[:4] or None,
                                   'original_title': orig,
                                   'vote_average': data.get('vote_average'), 'vote_count': data.get('vote_count')}
                    for s_num in eg_seasons_sorted:
                        expected = []
                        for ep in matched_eg['seasons'][s_num]:
                            unit = Unit(TitleKey('themoviedb', 'tv', media_id), s_num, ep['episode_number'])
                            expected.append((unit, {'title': data.get('name', ''), **series_info,
                                                    'episode_title': ep.get('name'), 'date': ep.get('air_date')}))
                        season_work = {
                            'kind': 'season', 'id': media_id, 'season': s_num,
                            'title': data.get('name', ''), 'original_title': orig,
                            'poster': data.get('poster_path'), 'historical': work.get('historical', False),
                            'episode_group': {
                                'id': matched_eg['id'],
                                'name': matched_eg['name'],
                                'type': matched_eg.get('type'),
                                'locked': bool(matched_eg.get('locked')),
                            },
                        }
                        self._group(task, f'tv:{media_id}:{s_num}', data.get('name', ''), data.get('poster_path'),
                                    expected, season_work)
                    # Purge or suppress stale regular seasons from source/current generation when aligned to an episode group
                    prefix = f'tv:{media_id}:'
                    keep_keys = {f'tv:{media_id}:{s}' for s in eg_seasons_sorted}
                    if self.config['include_specials']:
                        keep_keys.add(f'tv:{media_id}:0')
                    if hasattr(self.store, 'records_with_prefixes'):
                        cur_keys = [gk for gk, _ in self.store.records_with_prefixes('groups:' + generation, (prefix,))]
                        src_keys = ([gk for gk, _ in self.store.records_with_prefixes('groups:' + task['source_generation'], (prefix,))]
                                    if task.get('source_generation') else [])
                    else:
                        cur_keys = [gk for gk in self.store.keys('groups:' + generation) if gk.startswith(prefix)]
                        src_keys = ([gk for gk in self.store.keys('groups:' + task['source_generation']) if gk.startswith(prefix)]
                                    if task.get('source_generation') else [])
                    stale_cur = [gk for gk in cur_keys if gk not in keep_keys]
                    if stale_cur:
                        with self.store.transaction() as tx:
                            for gk in stale_cur:
                                tx.remove('groups:' + generation, gk)
                    if task['kind'] == 'target_refresh':
                        for gk in src_keys:
                            if gk not in keep_keys and gk not in task.get('refreshed_groups', ()):
                                task.setdefault('refreshed_groups', []).append(gk)
                    if self.config['include_specials'] and any(s.get('season_number') == 0 for s in data['seasons'] if isinstance(s, dict)):
                        self._enqueue_metadata(task, {'kind': 'season', 'id': media_id, 'season': 0,
                            'title': data.get('name', ''), 'original_title': orig,
                            'poster': data.get('poster_path'), 'historical': work.get('historical', False),
                            'force_refresh': work.get('force_refresh', False)})
                else:
                    default_seasons = set()
                    series_title = data.get('name', '')
                    series_orig = data.get('original_name') or data.get('original_title')
                    for season in data['seasons']:
                        n = season.get('season_number')
                        if type(n) is not int or n < 0:
                            raise DomainError('NUMBERING_SUSPECT')
                        if n == 0 and not self.config['include_specials']:
                            continue
                        default_seasons.add(n)
                        s_name = normalize_season_label(season.get('name'), n, series_title, series_orig)
                        s_overview = trim_season_overview(season.get('overview'))
                        self._enqueue_metadata(task, {'kind': 'season', 'id': media_id, 'season': n,
                            'title': series_title,
                            'original_title': series_orig,
                            'season_name': s_name,
                            'season_overview': s_overview,
                            'poster': data.get('poster_path'),
                            'historical': work.get('historical', False),
                            'force_refresh': work.get('force_refresh', False)})
                    # Purge stale non-default seasons if series switched back from an episode group
                    prefix = f'tv:{media_id}:'
                    keep_keys = {f'tv:{media_id}:{s}' for s in default_seasons}
                    if hasattr(self.store, 'records_with_prefixes'):
                        cur_keys = [gk for gk, _ in self.store.records_with_prefixes('groups:' + generation, (prefix,))]
                        src_keys = ([gk for gk, _ in self.store.records_with_prefixes('groups:' + task['source_generation'], (prefix,))]
                                    if task.get('source_generation') else [])
                    else:
                        cur_keys = [gk for gk in self.store.keys('groups:' + generation) if gk.startswith(prefix)]
                        src_keys = ([gk for gk in self.store.keys('groups:' + task['source_generation']) if gk.startswith(prefix)]
                                    if task.get('source_generation') else [])
                    stale_cur = [gk for gk in cur_keys if gk not in keep_keys]
                    if stale_cur:
                        with self.store.transaction() as tx:
                            for gk in stale_cur:
                                tx.remove('groups:' + generation, gk)
                    if task['kind'] == 'target_refresh':
                        for gk in src_keys:
                            if gk not in keep_keys and gk not in task.get('refreshed_groups', ()):
                                task.setdefault('refreshed_groups', []).append(gk)
        elif work['kind'] == 'collection':
            cache_key = 'collection:' + str(work['id'])
            data = self._metadata_value(work, cache_key, 7 * 86400,
                                        lambda: fetch_using(lambda: adapter.collection(work['id'])))
            expected = [(Unit(TitleKey('themoviedb', 'movie', m['id'])), m) for m in data]
            self._group(task, work['group'], work['title'], work['poster'], expected, work)
        elif work['kind'] == 'season':
            cache_key = f"season:{work['id']}:{work['season']}"
            group_key = f"tv:{work['id']}:{work['season']}"
            series_title_key = f"themoviedb:tv:{work['id']}"
            series_cache_key = 'title:' + series_title_key
            series_rec = self.cache.get_record(series_cache_key) or {}
            tmdb_seasons = tmdb_season_numbers(series_rec.get('value'))
            is_regular = type(work.get('season')) is int and work['season'] >= 1
            if is_regular and str(work.get('id')) in (task.get('episode_group_titles') or {}):
                return
            if is_regular and tmdb_seasons is not None and work['season'] not in tmdb_seasons and not work.get('force_refresh'):
                if task.get('kind') == 'metadata_retry':
                    self._rebuild_series_groups_for_mismatch(task, str(work['id']))
                return
            previous_group = self.store.get('groups:' + task.get('source_generation', ''), group_key) or {}
            title_items = self.store.get('title_items:' + task.get('inventory_generation', generation),
                                         series_title_key, {'items': []})['items']
            known_episodes = bool(previous_group.get('rows')) or any(
                item.get('Type') == 'Episode' and item.get('ParentIndexNumber') == work['season']
                for item in title_items)

            def validate_season(data):
                if not isinstance(data, dict) or not isinstance(data.get('episodes'), list):
                    raise DomainError('METADATA_PENDING')
                if not data['episodes'] and known_episodes:
                    raise DomainError('METADATA_EMPTY_SEASON')

            try:
                data = self._metadata_value(work, cache_key, 6 * 3600,
                    lambda: fetch_using(lambda: adapter.title('tv', work['id'], work['season'])),
                    validate_season)
            except DomainError as exc:
                if exc.code == 'METADATA_PENDING' and is_regular:
                    if tmdb_seasons is None:
                        def validate_series(series_doc):
                            if not isinstance(series_doc, dict) or not isinstance(series_doc.get('seasons'), list):
                                raise DomainError('METADATA_PENDING')
                        try:
                            series_data = self._metadata_value(
                                {'kind': 'title', 'key': series_title_key},
                                series_cache_key, 24 * 3600,
                                lambda: adapter.title('tv', work['id']),
                                validate_series)
                            tmdb_seasons = tmdb_season_numbers(series_data)
                        except Exception:
                            tmdb_seasons = None
                    if tmdb_seasons is not None and work['season'] not in tmdb_seasons:
                        if task.get('kind') == 'metadata_retry':
                            self._rebuild_series_groups_for_mismatch(task, str(work['id']))
                        return
                raise
            if not data['episodes']:
                self._pending_season(task, work)
                return
            expected = []
            series = (self.cache.get_record(series_cache_key) or {}).get('value') or {}
            orig = work.get('original_title') or series.get('original_name') or series.get('original_title')
            s_name = work.get('season_name') or normalize_season_label(
                data.get('name'), work.get('season'), work.get('title') or series.get('name', ''), orig
            )
            s_overview = work.get('season_overview') or trim_season_overview(data.get('overview'))
            if not s_name or not s_overview:
                for sea in (series.get('seasons') or ()):
                    if isinstance(sea, dict) and sea.get('season_number') == work.get('season'):
                        if not s_name:
                            s_name = normalize_season_label(
                                sea.get('name'), work.get('season'), work.get('title') or series.get('name', ''), orig
                            )
                        if not s_overview:
                            s_overview = trim_season_overview(sea.get('overview'))
                        break
            series_info = {'series_year': str(series.get('first_air_date') or '')[:4] or None,
                           'original_title': orig,
                           'vote_average': series.get('vote_average'), 'vote_count': series.get('vote_count')}
            for episode in data['episodes']:
                unit = Unit(TitleKey('themoviedb', 'tv', work['id']), work['season'], episode.get('episode_number'))
                expected.append((unit, {'title': work['title'], **series_info, 'episode_title': episode.get('name'), 'date': episode.get('air_date')}))
            self._group(task, group_key, work['title'], work['poster'], expected,
                        dict(work, original_title=orig, season_name=s_name, season_overview=s_overview))

    def _ttl(self, work, data):
        if work['kind'] == 'season':
            return 6 * 3600
        if work.get('season') is not None:
            return 6 * 3600
        if data.get('belongs_to_collection'):
            return 7 * 86400
        if work.get('key', '').split(':')[1:2] == ['movie']:
            return 30 * 86400
        return 24 * 3600

    def _group(self, task, key, title, poster, expected, work):
        verified = task['kind'] == 'target_refresh' and bool(task.get('negative_evidence'))
        title_keys = {unit.title.key for unit, _ in expected}
        items = []
        for title_key in title_keys:
            items.extend(self.store.get('title_items:' + task.get('inventory_generation', task['generation']), title_key, {'items': []})['items'])
        inventory = build_inventory(items, complete=verified,
                                    multi_episode_limit=self._multi_ep_limit(),
                                    emby_version=task['server'].get('version'),
                                    strict_identity_scope=self._strict_identity())
        inventory.uncertain_types.update(task.get('uncertain_types', []))
        inventory.hard_uncertain_types.update(task.get('hard_uncertain_types', []))
        for mtype, yrs in (task.get('unidentified_years') or {}).items():
            inventory.unidentified_years.setdefault(mtype, set()).update(yrs)
        mismatch_titles = set()
        eg_seasons = None
        if work.get('episode_group'):
            eg_rec = (self.cache.get_record(f"episode_groups:{work.get('id')}") or {}).get('value') or []
            eg_match = next((g for g in eg_rec if str(g.get('id')) == str(work['episode_group'].get('id'))), None)
            if eg_match:
                eg_seasons = {int(k) for k in (eg_match.get('seasons') or {}).keys()}
        for tkey in title_keys:
            if ':tv:' not in tkey:
                continue
            t_rec = self.cache.get_record('title:' + tkey)
            tmdb_seasons = tmdb_season_numbers((t_rec or {}).get('value'))
            allowed_seasons = (set(tmdb_seasons) | eg_seasons) if (tmdb_seasons is not None and eg_seasons) else tmdb_seasons
            if allowed_seasons is not None and any(
                u.title.key == tkey and type(u.season) is int and u.season >= 1 and u.season not in allowed_seasons
                for u in inventory.evidence
            ):
                mismatch_titles.add(tkey)
        today = datetime.now(ZoneInfo(self.config['timezone'])).date()
        buffer = self.config['tv_buffer_days'] if work['kind'] == 'season' else self.config['movie_buffer_days']
        rows = report_units(expected, inventory, today, buffer_days=buffer,
                            verified_absent=[unit.key for unit, _ in expected] if verified else (),
                            season_mismatch_titles=mismatch_titles)
        library_ids = set()
        for tkey in title_keys:
            library_ids.update((inventory.titles.get(tkey) or {}).get('library_ids') or [])
        for row in rows:
            for ref in row.get('evidence_refs') or ():
                library_ids.update(ref.get('library_ids') or [])
            if row['inventory_state'] == 'missing':
                row['absence_evidence'] = {
                    'generation': task['generation'],
                    'method': task['negative_evidence']['method'],
                    'scope_hash': task['negative_evidence']['scope_hash'],
                    'observed_at': task['negative_evidence']['inventory_finished_at'],
                }
        group = {
            'key': key, 'title': title,
            'original_title': work.get('original_title'),
            'poster': poster, 'rows': rows,
            'library_ids': sorted(library_ids),
            'summary': summary(rows, metadata_complete=not bool(work.get('metadata_stale')), inventory_complete=verified),
            'historical': work.get('historical', False),
            'season': work.get('season'),
            'metadata_stale': work.get('metadata_stale'),
            **({'season_name': work['season_name']} if work.get('season_name') else {}),
            **({'season_overview': work['season_overview']} if work.get('season_overview') else {}),
            **({'episode_group': work['episode_group']} if work.get('episode_group') else {}),
        }
        with self.store.transaction() as tx:
            tx.put('groups:' + task['generation'], key, group)
        if task['kind'] == 'target_refresh':
            task.setdefault('refreshed_groups', []).append(key)
