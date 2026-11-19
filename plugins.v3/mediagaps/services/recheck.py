"""Bounded per-library two-pass target recheck with local retry on concurrent imports."""
import uuid
try:
    from app.sdk.logging import logger
except Exception:
    import logging
    logger = logging.getLogger('mediagaps')

from ..domain.models import DomainError
from .ledger import digest, utcnow
from .polling import validate_page


def topology(libraries):
    return sorted((x['id'], x.get('type', 'mixed')) for x in libraries)


def semantic(item):
    return {k: v for k, v in item.items() if k not in ('observed_at', 'library_ids')}


def compatible_recheck_context(old, current):
    """Allow read-only full rechecks across MP host upgrades when scope_revision matches."""
    if old == current:
        return True
    if old.get('instance') != current.get('instance'):
        return False
    if old.get('contract') != current.get('contract'):
        return False
    # If both carry scope_revision, require it to match (excluded_libraries/emby_server change bumps it).
    if (old.get('scope_revision') is not None
            and current.get('scope_revision') is not None
            and old['scope_revision'] != current['scope_revision']):
        return False
    return True


class TargetRecheck:
    MAX_LIBRARY_RETRIES = 3

    def __init__(self, scanner):
        self.scanner = scanner
        self.store = scanner.store

    def start(self):
        with self.store.transaction() as tx:
            active = tx.get('state', 'active')
            if not active:
                raise DomainError('REPORT_REQUIRED')
            if any(t['state'] in ('RUNNING', 'QUEUED', 'PAUSED') for t in tx.list_all('tasks')):
                raise DomainError('SCAN_ALREADY_ACTIVE')
            old = next((t for t in tx.list_all('tasks') if t['generation'] == active['generation']), None)
            if old is None and active.get('partial'):
                old = next((t for t in tx.list_all('tasks')
                            if t.get('generation') == active.get('inventory_generation')), None)
            if not old or not compatible_recheck_context(old['context'], self.scanner.context):
                raise DomainError('SCOPE_CHANGED')
            task = dict(
                id=uuid.uuid4().hex, generation=uuid.uuid4().hex,
                context=dict(self.scanner.context), source_context=dict(old['context']),
                kind='target_refresh', state='QUEUED', phase='recheck_server',
                source_generation=active['generation'], created_at=utcnow(),
                server=dict(old['server']), libraries=list(old['libraries']),
                requests=0, not_before=0, library_index=0, offset=0, total=None,
                pass_number=1, coverage_pages=[], library_retries={},
                metadata_queue=[], rebuild_offset=0,
                metadata_done=0, metadata_errors=0, metadata_warnings=[], errors=[],
                dirty_snapshot={row['target']: row.get('revision', 0)
                                for row in tx.list_all('dirty') if row.get('target')},
                retry_metadata_work=[dict(error['work']) for error in old.get('errors', [])
                                     if isinstance(error.get('work'), dict)],
            )
            task['inventory_generation'] = task['generation']
            task['inventory_observed_at'] = task['created_at']
            tx.put('tasks', task['id'], task)
            return task

    def _server(self, task, adapter):
        server = adapter.server()
        if any(server.get(k) != task['server'].get(k) for k in ('id', 'version')):
            raise DomainError('SERVER_BASELINE_CHANGED')

    def _libraries(self, task, adapter):
        libraries = adapter.libraries()
        if not libraries or topology(libraries) != topology(task['libraries']):
            raise DomainError('LIBRARY_TOPOLOGY_CHANGED')

    def step(self, task):
        adapter = self.scanner.emby_factory()
        phase = task['phase']
        task['requests'] += 1
        if phase == 'recheck_server':
            self._server(task, adapter)
            task['phase'] = 'recheck_access'
        elif phase == 'recheck_access':
            task['access_scope'] = adapter.access_scope()
            task['phase'] = 'recheck_libraries'
        elif phase == 'recheck_libraries':
            self._libraries(task, adapter)
            task['phase'] = 'recheck_inventory'
        elif phase == 'recheck_inventory':
            self.page(task, adapter)
        elif phase == 'recheck_final_server':
            self._server(task, adapter)
            task['phase'] = 'recheck_final_access'
        elif phase == 'recheck_final_access':
            if adapter.access_scope() != task['access_scope']:
                raise DomainError('EMBY_SCOPE_CHANGED')
            task['phase'] = 'recheck_final_libraries'
        elif phase == 'recheck_final_libraries':
            self._libraries(task, adapter)
            task['recheck_completed'] = utcnow()
            task['phase'] = 'publish'
        else:
            raise DomainError('INVALID_STATE')

    def _cleanup_library_temp(self, tx, generation, library):
        for ns in (
            f'recheck_first:{generation}:{library}',
            f'recheck_second:{generation}:{library}',
            f'recheck_seen:{generation}:{library}:1',
            f'recheck_seen:{generation}:{library}:2',
        ):
            tx.delete_namespace(ns)

    def _retry_library_or_fail(self, task, library, exc):
        retries = task.setdefault('library_retries', {})
        attempts = int(retries.get(library, 0))
        if attempts >= self.MAX_LIBRARY_RETRIES:
            raise exc
        retries[library] = attempts + 1
        with self.store.transaction() as tx:
            self._cleanup_library_temp(tx, task['generation'], library)
        task['coverage_pages'] = [c for c in task.get('coverage_pages', []) if c.get('library_id') != library]
        task['pass_number'] = 1
        task['offset'] = 0
        task['total'] = None
        logger.warning(f'[MediaGaps] recheck library={library} retry={attempts + 1}/{self.MAX_LIBRARY_RETRIES} code={exc.code}')

    def page(self, task, adapter):
        """Run Pass 1 then Pass 2 per library; locally retry a library up to 3x if imports occur."""
        library = task['libraries'][task['library_index']]['id']
        generation = task['generation']
        pass_number = task['pass_number']
        first_ns = f'recheck_first:{generation}:{library}'
        second_ns = f'recheck_second:{generation}:{library}'
        seen_ns = f'recheck_seen:{generation}:{library}:{pass_number}'
        try:
            page = adapter.page(task['server']['id'], library, task['offset'],
                                self.scanner.config['emby_page_size'], scoped=True)
            total = validate_page(page, task['offset'], task['total'])
            with self.store.transaction() as tx:
                for item in page['Items']:
                    item_id = str(item['Id'])
                    if tx.get(seen_ns, item_id):
                        raise DomainError('PAGINATION_DRIFT')
                    fingerprint = digest(semantic(item))
                    tx.put(seen_ns, item_id, {'hash': fingerprint})
                    if pass_number == 1:
                        tx.put(first_ns, item_id, {'hash': fingerprint})
                    else:
                        if tx.get(first_ns, item_id) != {'hash': fingerprint}:
                            raise DomainError('INVENTORY_CHANGED_DURING_RECHECK')
                        tx.put(second_ns, item_id, item)
                if task['offset'] + len(page['Items']) == total:
                    coverage = {'library_id': library, 'total': total, 'pass': pass_number}
                    if pass_number == 2:
                        before = next(c for c in task['coverage_pages']
                                      if c['library_id'] == library and c['pass'] == 1)
                        if before['total'] != total:
                            raise DomainError('INVENTORY_CHANGED_DURING_RECHECK')
                        # Commit this library's verified items atomically and drop temp tables immediately.
                        for verified_item in tx.list_all(second_ns):
                            item_id = str(verified_item['Id'])
                            previous = tx.get('items:' + generation, item_id)
                            if previous:
                                if semantic(previous) != semantic(verified_item):
                                    raise DomainError('PAGINATION_DRIFT')
                                verified_item['library_ids'] = sorted(
                                    set(previous['library_ids']) | set(verified_item['library_ids'])
                                )
                            tx.put('items:' + generation, item_id, verified_item)
                        self._cleanup_library_temp(tx, generation, library)
                    task['coverage_pages'].append(coverage)
        except DomainError as exc:
            if exc.code in ('INVENTORY_CHANGED_DURING_RECHECK', 'PAGINATION_DRIFT'):
                self._retry_library_or_fail(task, library, exc)
                return
            raise

        task['offset'] += len(page['Items'])
        task['total'] = total
        if task['offset'] == total:
            task['offset'] = 0
            task['total'] = None
            if pass_number == 1:
                task['pass_number'] = 2
            else:
                task['pass_number'] = 1
                task['library_index'] += 1
                if task['library_index'] == len(task['libraries']):
                    task['negative_evidence'] = {
                        'method': 'two-pass-per-library-v3',
                        'started_at': task['created_at'],
                        'inventory_finished_at': utcnow(),
                        'scope_hash': digest(topology(task['libraries'])),
                        'libraries': task['coverage_pages'],
                        'library_retries': dict(task.get('library_retries') or {}),
                        'access_scope': task['access_scope'],
                        'server_id': task['server']['id'],
                        'metadata_generation': task['source_generation'],
                    }
                    task['phase'] = 'identity_queue'
