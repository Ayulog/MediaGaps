from datetime import datetime
from zoneinfo import ZoneInfo
import time
import uuid
try:
    from app.sdk.logging import logger
except Exception:  # unit-test/offline imports
    import logging
    logger = logging.getLogger('mediagaps')
from ..domain.models import TitleKey, Unit, build_inventory, DomainError, title_from_provider
from ..domain.gaps import report_units, summary
from .ledger import utcnow, digest
from .polling import validate_page, enqueue_dirty
from .cache import MetadataCache
from .recheck import TargetRecheck, topology, semantic


class ScanService:
    """One upstream request per scheduler slice. Offset checkpoints restart after process reload."""
    def __init__(self, store, emby_factory, metadata_factory, config, context, stopped=lambda: False):
        self.store, self.emby_factory, self.metadata_factory = store, emby_factory, metadata_factory
        self.config, self.context, self.stopped = config, context, stopped
        self.cache = MetadataCache(store, max_bytes=self.config.get('cache_size_mib', 256) * 1024 * 1024)

    def start(self, kind='baseline', since=None):
        if kind in ('target_refresh', 'reconcile'):
            return TargetRecheck(self).start()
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
                task.update(since=since or active.get('observed_at'),
                            inventory_generation=active.get('inventory_generation', active['generation']),
                            poll_started_at=utcnow(), dirty_count=0)
            tx.put('tasks', task['id'], task)
            return task

    def control(self, task_id, control):
        if control == 'retry_metadata': return self.retry_metadata(task_id)
        if control == 'rebuild_report': return self.rebuild_report(task_id)
        with self.store.transaction() as tx:
            task = tx.get('tasks', task_id)
            if not task: raise DomainError('NOT_FOUND')
            if control == 'pause' and task['state'] in ('QUEUED', 'RUNNING'): task['state'] = 'PAUSED'
            elif control == 'resume' and task['state'] == 'PAUSED': task['state'] = 'QUEUED'
            elif control == 'cancel' and task['state'] in ('QUEUED', 'RUNNING', 'PAUSED'): task['state'] = 'CANCELLED'
            else: raise DomainError('INVALID_STATE')
            tx.put('tasks', task_id, task)
            return task

    def rebuild_report(self, task_id):
        with self.store.transaction() as tx:
            old = tx.get('tasks', task_id)
            active = tx.get('state', 'active')
            if not old or not active: raise DomainError('NOT_FOUND')
            if old['state'] != 'SUCCEEDED' or old['generation'] != active['generation']:
                raise DomainError('INVALID_STATE')
            if old['context'] != self.context: raise DomainError('SCOPE_CHANGED')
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
            if not old or not active: raise DomainError('NOT_FOUND')
            if old['state'] != 'SUCCEEDED' or old['generation'] != active['generation']:
                raise DomainError('INVALID_STATE')
            if old['context'] != self.context: raise DomainError('SCOPE_CHANGED')
            if any(t['state'] in ('RUNNING', 'QUEUED', 'PAUSED') for t in tx.list_all('tasks')):
                raise DomainError('SCAN_ALREADY_ACTIVE')
            inventory_generation = old.get('inventory_generation', old['generation'])
            queue, identity_queue = [], []
            for error in old['errors']:
                work = error.get('work')
                # 0.1.0 retained only a numeric target for failed season reads.
                # Resolve only an unambiguous, already-indexed TV identity; never guess by name.
                if not work:
                    key = 'themoviedb:tv:' + str(error.get('target', ''))
                    if not tx.get('title_items:'+inventory_generation, key):
                        raise DomainError('FRESH_SCAN_REQUIRED')
                    work = {'kind': 'title', 'key': key}
                if work.get('kind') == 'identity':
                    if work not in identity_queue: identity_queue.append(work)
                elif work not in queue:
                    queue.append(work)
            if not queue and not identity_queue: raise DomainError('NO_METADATA_ERRORS')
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
                # Re-index after identity repair so the converted Item reaches
                # title_items, diagnostics and a fresh metadata pass.
                task['post_metadata_phase'] = 'publish'
            for group in tx.list('groups:'+old['generation'], 100000):
                tx.put('groups:'+task['generation'], group['key'], group)
            tx.put('diagnostics', task['generation'], tx.get('diagnostics', old['generation'], {'items':[]}))
            tx.put('tasks', task['id'], task)
            return task

    def recover(self):
        with self.store.transaction() as tx:
            for task in tx.list_all('tasks'):
                if task['state'] in ('RUNNING', 'QUEUED') or (task['state']=='PAUSED' and task['kind']=='target_refresh'):
                    task.update(state='CANCELLED', code='RESTART_REQUIRES_FRESH_SCAN')
                    tx.put('tasks', task['id'], task)

    def withdraw_legacy_proof(self):
        """0.1.3 used a user presentation view; retract its negatives atomically."""
        with self.store.transaction() as tx:
            active=tx.get('state','active')
            if not active or (active.get('negative_evidence') or {}).get('method')!='two-pass-all-libraries-v1':
                return
            old=next((t for t in tx.list_all('tasks') if t['generation']==active['generation']),None)
            if not old: raise DomainError('REPORT_TASK_MISSING')
            generation=uuid.uuid4().hex
            for group in tx.list('groups:'+active['generation'],100000):
                for row in group['rows']:
                    if row['inventory_state']=='missing':
                        row.update(inventory_state='unverified',version_count=None,
                                   diagnostic_codes=['RECHECK_REJECTED_USER_VIEW'])
                        row.pop('absence_evidence',None)
                group['summary']=summary(group['rows'],metadata_complete=False,inventory_complete=False)
                tx.put('groups:'+generation,group['key'],group)
            tx.put('diagnostics',generation,tx.get('diagnostics',active['generation'],{'items':[]}))
            task=dict(old,id=uuid.uuid4().hex,generation=generation,kind='proof_withdrawal',
                      source_generation=active['generation'],state='SUCCEEDED',phase='done',requests=0,
                      inventory_generation=active.get('inventory_generation',active['generation']),created_at=utcnow())
            task.pop('negative_evidence',None);task.pop('recheck_completed',None)
            tx.put('tasks',task['id'],task)
            tx.put('state','active',dict(active,generation=generation,negative_evidence=None,
                coverage='partial',code='RECHECK_REJECTED_USER_VIEW',observed_at=utcnow()))

    @staticmethod
    def _work_key(work):
        kind = work.get('kind')
        if kind == 'title':
            return 'title:' + str(work.get('key'))
        if kind == 'season':
            return f"season:{work.get('id')}:{work.get('season')}"
        return str(kind) + ':' + str(work.get('id'))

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

    def _refresh_metadata_queue(self, task, inventory):
        """Refresh expired expected metadata even when Emby has not changed.

        Inventory changes discover new identities, while title/collection/season
        TTLs discover new TMDB members that have never appeared in the library.
        Existing fresh groups are rebuilt locally from their saved expected rows.
        """
        old_groups = self.store.list_all('groups:' + task['source_generation'])
        records = self.cache.records()
        now = self.cache.clock()
        old_units, old_seasons, old_titles, season_info = {}, {}, set(), {}
        for group in old_groups:
            for row in group.get('rows', []):
                key = f"{row['media_source']}:{row['media_type']}:{row['media_id']}"
                old_titles.add(key)
                old_units.setdefault(key, set()).add((row.get('season'), row.get('episode')))
                old_seasons.setdefault(key, set()).add(row.get('season'))
                if row.get('media_type') == 'tv' and row.get('season') is not None:
                    season_info[(key, row['season'])] = {'title': group.get('title', row.get('title', '')),
                        'poster': group.get('poster'), 'historical': group.get('historical', False)}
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

        for key in sorted(set(inventory.titles) | tracked):
            historical = key not in inventory.titles
            units = inventory_units.get(key, set())
            seasons = inventory_seasons.get(key, set())
            new_seasons = seasons - old_seasons.get(key, set())
            unexpected_units = units - old_units.get(key, set())
            if key not in old_titles or key in dirty or new_seasons or not fresh('title:' + key):
                add({'kind': 'title', 'key': key, 'historical': historical,
                     'force_refresh': bool(new_seasons and key in old_titles)})
            source, media_type, media_id = key.split(':')
            if media_type != 'tv':
                continue
            title = (records.get('title:' + key) or {}).get('value') or {}
            known_seasons = set(old_seasons.get(key, set()))
            known_seasons.update(s.get('season_number') for s in title.get('seasons', [])
                                 if isinstance(s, dict))
            known_seasons.update(seasons)
            for season in sorted(s for s in known_seasons if type(s) is int and s >= 0):
                if season == 0 and not self.config['include_specials']:
                    continue
                unexpected = any(s == season for s, _ in unexpected_units)
                info = season_info.get((key, season)) or {
                    'title': title.get('name') or inventory.titles.get(key, {}).get('title', ''),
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
        # Re-evaluate legacy failures once, independently of their old counters.
        # Identity work is already reconstructed by the inventory identity pass.
        for work in task.pop('retry_metadata_work', []):
            if work.get('kind') in ('title', 'collection', 'season'):
                add(dict(work))
        return list(queued.values())

    def tick(self):
        if self.stopped(): return
        tasks = [t for t in self.store.list_all('tasks') if t['state'] in ('QUEUED', 'RUNNING')]
        if not tasks: return
        task = tasks[0]
        if task['not_before'] > time.time(): return
        if task['context'] != self.context: return self.control(task['id'], 'cancel')
        task['state'] = 'RUNNING'
        started = time.perf_counter()
        try:
            self._step(task)
        except Exception as exc:
            task['state'] = 'FAILED'
            code = exc.code if isinstance(exc, DomainError) else 'SCAN_INTERNAL_ERROR'
            task['errors'].append({'code': code})
            logger.warning(f'[MediaGaps] scan task={task["id"][:8]} kind={task.get("kind")} phase={task.get("phase")} failed code={code} error_type={type(exc).__name__} elapsed_ms={int((time.perf_counter()-started)*1000)}')
        else:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            if task.get('phase') != task.get('_logged_phase'):
                task['_logged_phase'] = task.get('phase')
                logger.info(f'[MediaGaps] scan task={task["id"][:8]} kind={task.get("kind")} phase={task.get("phase")} requests={task.get("requests",0)} metadata={task.get("metadata_done",0)} dirty={task.get("dirty_count",0)} elapsed_ms={int((time.perf_counter()-started)*1000)}')
            elif elapsed_ms >= 2000:
                logger.info(f'[MediaGaps] slow scan step task={task["id"][:8]} phase={task.get("phase")} metadata={task.get("metadata_done",0)} elapsed_ms={elapsed_ms}')
        task['updated_at'] = utcnow()
        with self.store.transaction() as tx:
            current = tx.get('tasks', task['id'])
            if self.stopped() or current['state'] not in ('QUEUED', 'RUNNING', 'PAUSED'): return
            # A pause can arrive during an upstream read. Keep its completed page
            # checkpoint but preserve PAUSED so resume does not repeat persisted IDs.
            if current['state']=='PAUSED': task['state']='PAUSED'
            tx.put('tasks', task['id'], task)
        if task['state'] in ('SUCCEEDED', 'FAILED'):
            from .schedule import record_scan_result
            record_scan_result(self.store, self.config, task)
            if task.get('kind') != 'poll':
                try:
                    from .retention import cleanup_generations
                    cleanup_generations(self.store, int(self.config.get('keep_generations', 5)), vacuum=False)
                except Exception:
                    pass

    def _items(self, generation):
        offset = 0
        while True:
            rows = self.store.list('items:'+generation, 1000, offset)
            if not rows: return
            yield from rows
            offset += len(rows)

    def _dirty_target(self, task, item):
        try:
            if item.get('Type') in ('Movie', 'Series'):
                return title_from_provider(item).key
            if item.get('Type') == 'Episode':
                series_id = str(item.get('SeriesId') or '')
                if not series_id:
                    return None
                series = self.store.get('items:' + task['inventory_generation'], series_id)
                if not series:
                    return None
                return title_from_provider(series).key
        except DomainError:
            return None
        return None

    def _step(self, task):
        phase = task['phase']
        task['not_before'] = time.time() + (60/self.config['tmdb_rpm'] if phase in ('metadata', 'identity') else 60/self.config['emby_rpm'])
        if phase.startswith('recheck_'):
            TargetRecheck(self).step(task)
            return
        if phase == 'discover':
            adapter = self.emby_factory()
            task['server'] = adapter.server()
            task['phase'] = 'libraries'
        elif phase == 'libraries':
            task['libraries'] = self.emby_factory().libraries()
            if not task['libraries']: raise DomainError('NO_RELEVANT_LIBRARIES')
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
        elif phase == 'inventory':
            lib = task['libraries'][task['library_index']]
            page = self.emby_factory().page(task['server']['id'], lib['id'], task['offset'], self.config['emby_page_size'])
            total = validate_page(page, task['offset'], task['total'])
            with self.store.transaction() as tx:
                for item in page['Items']:
                    key = str(item['Id'])
                    previous = tx.get('items:'+task['generation'], key)
                    if previous:
                        item['library_ids'] = sorted(set(previous['library_ids']) | set(item['library_ids']))
                        if any(previous.get(k) != item.get(k) for k in ('ProviderIds', 'SeriesId', 'IndexNumber', 'IndexNumberEnd', 'ParentIndexNumber')):
                            raise DomainError('PAGINATION_DRIFT')
                    tx.put('items:'+task['generation'], key, item)
            task['offset'] += len(page['Items'])
            task['total'] = total
            if task['offset'] >= total:
                task['library_index'] += 1
                task['offset'], task['total'] = 0, None
                if task['library_index'] == len(task['libraries']): task['phase'] = 'identity_queue'
        elif phase == 'identity_queue':
            queue = []
            for item in self._items(task['generation']):
                if item.get('Type') not in ('Movie', 'Series'):
                    continue
                providers = item.get('ProviderIds') or {}
                if any(str(k).lower() == 'tmdb' and v for k, v in providers.items()):
                    continue
                candidates = [(str(k).lower(), str(v)) for k, v in providers.items()
                              if str(k).lower() in ('imdb', 'tvdb') and v]
                if len(candidates) == 1:
                    source, media_id = candidates[0]
                    queue.append({'item_id': str(item['Id']), 'source': source, 'media_id': media_id,
                                  'media_type': 'movie' if item.get('Type') == 'Movie' else 'tv'})
            if len(queue) > 500:
                task['errors'].append({'code': 'IDENTITY_QUEUE_LIMIT', 'target': str(len(queue))})
                queue = queue[:500]
            task['identity_queue'] = queue
            task['identity_done'] = 0
            task['phase'] = 'identity' if queue else task.get('post_identity_phase', 'index')
        elif phase == 'identity':
            queue = task.get('identity_queue') or []
            if not queue:
                task['phase'] = task.get('post_identity_phase', 'index')
                return
            work = queue[0]
            adapter = self.metadata_factory()
            cache_key = f"identity:{work['source']}:{work['media_id']}:{work['media_type']}"
            try:
                data = self.cache.get(cache_key)
                if data is None:
                    data = adapter.convert_identity(work['source'], work['media_id'], work['media_type'])
                    self.cache.put(cache_key, data, 30 * 86400)
                with self.store.transaction() as tx:
                    item = tx.get('items:' + task['generation'], work['item_id'])
                    if item:
                        providers = dict(item.get('ProviderIds') or {})
                        providers['Tmdb'] = str(data['id'])
                        item['ProviderIds'] = providers
                        item['identity_conversion'] = {'source': work['source'], 'media_id': work['media_id'],
                                                       'tmdb': str(data['id'])}
                        tx.put('items:' + task['generation'], work['item_id'], item)
            except DomainError as exc:
                task['errors'].append({'code': exc.code, 'target': work['item_id'], 'work': {'kind': 'identity', **work}})
            except Exception:
                task['errors'].append({'code': 'IDENTITY_CONVERSION_FAILED', 'target': work['item_id'],
                                       'work': {'kind': 'identity', **work}})
            queue.pop(0)
            task['identity_done'] = int(task.get('identity_done', 0)) + 1
            if not queue: task['phase'] = task.get('post_identity_phase', 'index')
        elif phase == 'changed':
            lib = task['libraries'][task['library_index']]
            page = self.emby_factory().changed_page(task['server']['id'], lib['id'], task['offset'],
                                                   self.config['emby_page_size'], task.get('since'))
            total = validate_page(page, task['offset'], task['total'])
            with self.store.transaction() as tx:
                for item in page['Items']:
                    item_id = str(item.get('Id') or '')
                    seen_key = lib['id'] + ':' + item_id
                    if not item_id or seen_key in task.get('poll_seen', {}):
                        raise DomainError('POLL_PAGINATION_DRIFT')
                    task.setdefault('poll_seen', {})[seen_key] = 1
                    key = self._dirty_target(task, item)
                    if not key:
                        previous = tx.get('items:' + task['inventory_generation'], item_id)
                        if previous and semantic(previous) == semantic(item):
                            # Already represented by the full inventory and its
                            # identity diagnostics. Poll overlap must not turn an
                            # unchanged unidentified item into endless full scans.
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
            if incomplete:
                raise DomainError('POLL_INCOMPLETE')
            task['state'] = 'SUCCEEDED'
            task['phase'] = 'done'
        elif phase == 'index':
            all_items = list(self._items(task['generation']))
            inventory = build_inventory(all_items, emby_version=task['server'].get('version'))
            series = {}
            by_title = {}
            for item in all_items:
                if item.get('Type') in ('Movie', 'Series'):
                    try:
                        key = title_from_provider(item).key
                        by_title.setdefault(key, []).append(item)
                        if item['Type'] == 'Series': series[item['Id']] = key
                    except DomainError: pass
            for item in all_items:
                if item.get('Type') == 'Episode' and item.get('SeriesId') in series:
                    by_title.setdefault(series[item['SeriesId']], []).append(item)
            task['uncertain_types'] = sorted(inventory.uncertain_types)
            if task['kind'] == 'target_refresh':
                task['metadata_queue'] = self._refresh_metadata_queue(task, inventory)
                task['refreshed_groups'] = []
                task['post_metadata_phase'] = 'rebuild_groups'
                task['phase'] = 'metadata' if task['metadata_queue'] else 'rebuild_groups'
            else:
                task['metadata_queue'] = [{'kind': 'title', 'key': k} for k in sorted(inventory.titles)]
                # Retain historical titles even when their last Item has disappeared.
                for tracked in self.store.list_all('tracked'):
                    if tracked['key'] not in inventory.titles:
                        task['metadata_queue'].append({'kind': 'title', 'key': tracked['key'], 'historical': True})
                task['phase'] = 'metadata'
            with self.store.transaction() as tx:
                for key in inventory.titles: tx.put('tracked', key, {'key': key})
                for key, items in by_title.items(): tx.put('title_items:'+task['generation'], key, {'items':items})
                tx.put('diagnostics', task['generation'], {'items': inventory.diagnostics})
        elif phase == 'rebuild_index':
            inventory = build_inventory(list(self._items(task['inventory_generation'])), emby_version=task['server'].get('version'))
            task['uncertain_types'] = sorted(inventory.uncertain_types)
            with self.store.transaction() as tx:
                tx.put('diagnostics', task['generation'], {'items': inventory.diagnostics})
            task['phase'] = 'rebuild_groups'
        elif phase == 'rebuild_groups':
            current_titles = set(self.store.keys('title_items:' + task.get('inventory_generation', task['generation'])))
            groups = self.store.list('groups:'+task['source_generation'], 100, task['rebuild_offset'])
            for group in groups:
                if self.stopped(): return
                if group['key'] in task.get('refreshed_groups', []):
                    continue
                expected = []
                for row in group['rows']:
                    unit = Unit(TitleKey(row['media_source'], row['media_type'], row['media_id']), row['season'], row['episode'])
                    info = {k: row[k] for k in ('title','date','year','episode_title','id','poster','vote_average','vote_count','series_year') if k in row}
                    expected.append((unit, info))
                title_keys = {unit.title.key for unit, _ in expected}
                historical = not any(key in current_titles for key in title_keys)
                work = {'kind':'season' if group['key'].startswith('tv:') else 'collection',
                        'season':group.get('season'), 'historical':historical,
                        'metadata_stale': group.get('metadata_stale')}
                self._group(task, group['key'], group['title'], group.get('poster'), expected, work)
            task['rebuild_offset'] += len(groups)
            if len(groups) < 100:
                task['phase'] = 'recheck_final_server' if task['kind']=='target_refresh' else 'publish'
        elif phase == 'metadata':
            queue = task['metadata_queue']
            if not queue:
                task['phase'] = task.get('post_metadata_phase', 'publish')
                return
            work = queue[0]
            adapter = self.metadata_factory()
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
            self._maybe_publish_partial(task)
        elif phase == 'publish':
            with self.store.transaction() as tx:
                current = tx.get('tasks', task['id'])
                state = tx.get('state', 'context')
                if self.stopped() or current['state'] not in ('RUNNING', 'QUEUED') or state != task['context']:
                    raise DomainError('SCOPE_CHANGED')
                verified = task['kind']=='target_refresh' and bool(task.get('recheck_completed'))
                if task['kind']=='target_refresh':
                    active=tx.get('state','active')
                    if not verified or not active or active['generation']!=task['source_generation']:
                        raise DomainError('STALE_REPORT')
                old_active = tx.get('state', 'active')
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
                report_rows = [row for group in tx.list_all('groups:' + task['generation'])
                               if not group.get('historical') for row in group.get('rows', [])]
                report_summary = summary(report_rows, not bool(task['errors']), verified)
                # Inventory query coverage is distinct from verified absence capability.
                tx.put('state', 'active', {'generation': task['generation'], 'observed_at': utcnow(),
                    'scope_id': self.context.get('scope_id'),
                    'scope_revision': self.context.get('scope_revision'),
                    'policy_revision': self.context.get('policy_revision'),
                    'coverage': 'complete' if verified else 'partial',
                    'code': 'TARGET_RECHECK_COMPLETED' if verified else 'TARGET_RECHECK_NOT_VERIFIED',
                    'negative_evidence': dict(task['negative_evidence'],completed_at=task['recheck_completed']) if verified else None,
                    'inventory_generation': task.get('inventory_generation', task['generation']),
                    'inventory_observed_at': task.get('inventory_observed_at', task['created_at']),
                    'existence_contract': 'emby-4.10.2.0-virtual-only' if task['server'].get('version') == '4.10.2.0' else 'explicit-location-type',
                    'metadata_complete': not task['errors'],
                    'metadata_pending_count': len(task.get('metadata_warnings', [])),
                    'server': task['server'], 'libraries': task['libraries'],
                    'summary': report_summary})
                if task['kind'] == 'target_refresh':
                    # The inventory pass has reconciled these changes. Metadata
                    # failures retain explicit retry work and retry separately;
                    # they must not re-run both full Emby passes indefinitely.
                    for key, revision in task.get('dirty_snapshot', {}).items():
                        current_dirty = tx.get('dirty', key)
                        if current_dirty and current_dirty.get('revision', 0) <= revision:
                            tx.remove('dirty', key)
                    tx.put('state', 'reconcile_required', {'required': False})
                    # poll_state is a read-only progress snapshot; keeping a
                    # stale reconcile flag here would restart a full recheck
                    # forever even after the authoritative state was cleared.
                    poll_state = tx.get('state', 'poll_state', {}) or {}
                    poll_state['reconcile_required'] = {'required': False}
                    poll_state['last_reconcile_at'] = utcnow()
                    # This full scope covers earlier unknown poll identities.
                    # Advance only to the start, preserving overlap and changes
                    # that arrived while the inventory was being enumerated.
                    poll_state['watermark'] = max(poll_state.get('watermark') or '', task['created_at'])
                    tx.put('state', 'poll_state', poll_state)
            task['state'] = 'SUCCEEDED'
            task['phase'] = 'done'
        task['requests'] += int(phase in ('discover', 'libraries', 'inventory', 'metadata', 'changed', 'identity'))

    def _maybe_publish_partial(self, task):
        """Publish a cold-start partial generation at 25/50/75% metadata.

        Existing full reports are left untouched while they refresh; only a
        first scan (or an already partial report) exposes the partial cards.
        """
        if task['kind'] != 'baseline' or self.stopped():
            return
        active = self.store.get('state', 'active')
        if active and not active.get('partial'):
            return
        total = int(task.get('metadata_done', 0)) + len(task.get('metadata_queue', []))
        if total <= 0:
            return
        ratio = int(task.get('metadata_done', 0)) / total
        stage = int(task.get('partial_stage', 0))
        milestones = (0.25, 0.5, 0.75)
        if stage >= len(milestones) or ratio < milestones[stage]:
            return
        generation = uuid.uuid4().hex
        with self.store.transaction() as tx:
            if task.get('id'):
                current = tx.get('tasks', task['id'])
                if (not current or current.get('state') not in ('QUEUED', 'RUNNING')
                        or self.stopped() or tx.get('state', 'context') != task.get('context')):
                    return
            for group in tx.list('groups:' + task['generation'], 100000):
                tx.put('groups:' + generation, group['key'], group)
            tx.put('diagnostics', generation, tx.get('diagnostics', task['generation'], {'items': []}))
            tx.put('state', 'active', {
                'generation': generation, 'partial': True,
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

    def _metadata(self, task, work, adapter):
        generation = task['generation']
        if work['kind'] == 'title':
            source, media_type, media_id = work['key'].split(':')
            cache_key = 'title:' + work['key']
            def validate_title(data):
                if not isinstance(data, dict):
                    raise DomainError('METADATA_PENDING')
                if media_type == 'tv' and not isinstance(data.get('seasons'), list):
                    raise DomainError('METADATA_PENDING')
            data = self._metadata_value(work, cache_key, self._ttl(work, {}),
                                        lambda: adapter.title(media_type, media_id), validate_title)
            if media_type == 'movie':
                collection = data.get('belongs_to_collection')
                if collection and collection.get('id'):
                    key = 'collection:' + str(collection['id'])
                    if not self.store.get('groups:'+generation, key):
                        self._enqueue_metadata(task, {'kind': 'collection', 'id': str(collection['id']), 'group': key,
                            'title': collection.get('name', ''), 'poster': collection.get('poster_path'),
                            'historical': work.get('historical', False)})
                else:
                    self._group(task, 'movie:'+media_id, data.get('title', ''), data.get('poster_path'),
                                [(Unit(TitleKey(source, 'movie', media_id)), {'title': data.get('title', ''), 'date': data.get('release_date'),
                                 'poster': data.get('poster_path'), 'vote_average': data.get('vote_average'),
                                 'vote_count': data.get('vote_count')})], work)
            else:
                if 'seasons' not in data: raise DomainError('METADATA_PENDING')
                for season in data['seasons']:
                    n = season.get('season_number')
                    if type(n) is not int or n < 0: raise DomainError('NUMBERING_SUSPECT')
                    if n == 0 and not self.config['include_specials']: continue
                    self._enqueue_metadata(task, {'kind': 'season', 'id': media_id, 'season': n,
                        'title': data.get('name', ''), 'poster': data.get('poster_path'),
                        'historical': work.get('historical', False),
                        'force_refresh': work.get('force_refresh', False)})
        elif work['kind'] == 'collection':
            cache_key = 'collection:' + str(work['id'])
            data = self._metadata_value(work, cache_key, 7 * 86400, lambda: adapter.collection(work['id']))
            expected = [(Unit(TitleKey('themoviedb', 'movie', m['id'])), m) for m in data]
            self._group(task, work['group'], work['title'], work['poster'], expected, work)
        elif work['kind'] == 'season':
            cache_key = f"season:{work['id']}:{work['season']}"
            group_key = f"tv:{work['id']}:{work['season']}"
            previous_group = self.store.get('groups:' + task.get('source_generation', ''), group_key) or {}
            title_items = self.store.get('title_items:' + task.get('inventory_generation', generation),
                                        f"themoviedb:tv:{work['id']}", {'items': []})['items']
            known_episodes = bool(previous_group.get('rows')) or any(
                item.get('Type') == 'Episode' and item.get('ParentIndexNumber') == work['season']
                for item in title_items)

            def validate_season(data):
                if not isinstance(data, dict) or not isinstance(data.get('episodes'), list):
                    raise DomainError('METADATA_PENDING')
                if not data['episodes'] and known_episodes:
                    raise DomainError('METADATA_EMPTY_SEASON')

            data = self._metadata_value(work, cache_key, 6 * 3600,
                lambda: adapter.title('tv', work['id'], work['season']), validate_season)
            if not data['episodes']:
                # Announced seasons often have no published episode list yet.
                # Keep them pending; do not fabricate absence or repeatedly
                # restart an otherwise successful full inventory scan.
                self._pending_season(task, work)
                return
            expected = []
            series = (self.cache.get_record(f"title:themoviedb:tv:{work['id']}") or {}).get('value') or {}
            series_info = {'series_year': str(series.get('first_air_date') or '')[:4] or None,
                           'vote_average': series.get('vote_average'), 'vote_count': series.get('vote_count')}
            for episode in data['episodes']:
                unit = Unit(TitleKey('themoviedb', 'tv', work['id']), work['season'], episode.get('episode_number'))
                expected.append((unit, {'title': work['title'], **series_info, 'episode_title': episode.get('name'), 'date': episode.get('air_date')}))
            self._group(task, group_key, work['title'], work['poster'], expected, work)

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
        verified = task['kind']=='target_refresh' and bool(task.get('negative_evidence'))
        title_keys = {unit.title.key for unit, _ in expected}
        items = []
        for title_key in title_keys:
            items.extend(self.store.get('title_items:'+task.get('inventory_generation', task['generation']), title_key, {'items':[]})['items'])
        inventory = build_inventory(items, complete=verified, emby_version=task['server'].get('version'))
        inventory.uncertain_types.update(task.get('uncertain_types', []))
        today = datetime.now(ZoneInfo(self.config['timezone'])).date()
        buffer = self.config['tv_buffer_days'] if work['kind'] == 'season' else self.config['movie_buffer_days']
        rows = report_units(expected, inventory, today, buffer_days=buffer,
                            verified_absent=[unit.key for unit,_ in expected] if verified else ())
        for row in rows:
            if row['inventory_state']=='missing':
                row['absence_evidence']={'generation':task['generation'],
                    'method':task['negative_evidence']['method'],
                    'scope_hash':task['negative_evidence']['scope_hash'],
                    'observed_at':task['negative_evidence']['inventory_finished_at']}
        group = {'key': key, 'title': title, 'poster': poster, 'rows': rows, 'summary': summary(rows, inventory_complete=verified),
                 'historical': work.get('historical', False), 'season': work.get('season'),
                 'metadata_stale': work.get('metadata_stale')}
        with self.store.transaction() as tx: tx.put('groups:'+task['generation'], key, group)
        if task['kind'] == 'target_refresh':
            task.setdefault('refreshed_groups', []).append(key)
