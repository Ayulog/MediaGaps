"""Periodic scan selection: incremental poll, fast dirty refresh, plus rotation reconcile."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .ledger import utcnow


def _retry_family(kind):
    if kind == 'poll':
        return 'poll'
    if kind == 'metadata_retry':
        return 'metadata'
    if kind == 'dirty_refresh':
        return 'dirty'
    return 'reconcile'


def _set_retry(retries, family, config, code, task_id=None):
    previous = retries.get(family) or {}
    failures = min(int(previous.get('failures', 0)) + 1, 12)
    base_seconds = max(60, int(config.get('poll_minutes', 15)) * 60)
    delay = min(6 * 3600, base_seconds * (2 ** min(failures - 1, 8)))
    row = {'failures': failures, 'code': code, 'task_id': task_id,
           'retry_at': (datetime.now(timezone.utc) + timedelta(seconds=delay)).isoformat(),
           'delay_seconds': delay, 'updated_at': utcnow()}
    retries[family] = row
    return row


def record_scan_result(store, config, task):
    """Persist bounded retry timing separately from immutable task history."""
    family = _retry_family(task.get('kind'))
    with store.transaction() as tx:
        retries = tx.get('state', 'scan_retry', {}) or {}
        poll_state = tx.get('state', 'poll_state', {}) or {}
        if task.get('state') == 'FAILED':
            errors = task.get('errors') or []
            code = (errors[-1].get('code') if errors else None) or 'SCAN_FAILED'
            row = _set_retry(retries, family, config, code, task.get('id'))
            if family == 'metadata':
                poll_state['next_metadata_retry_at'] = row['retry_at']
        elif task.get('state') == 'SUCCEEDED':
            if family != 'metadata':
                retries.pop(family, None)
            if task.get('kind') not in ('poll', 'dirty_refresh'):
                work_errors = [error for error in task.get('errors', [])
                               if isinstance(error.get('work'), dict)]
                if work_errors:
                    row = _set_retry(retries, 'metadata', config, work_errors[-1].get('code'), task.get('id'))
                    poll_state['metadata_retry_task_id'] = task['id']
                    poll_state['next_metadata_retry_at'] = row['retry_at']
                else:
                    retries.pop('metadata', None)
                    poll_state.pop('metadata_retry_task_id', None)
                    poll_state.pop('next_metadata_retry_at', None)
                if task.get('kind') == 'baseline' or (task.get('kind') == 'metadata_retry' and not work_errors):
                    tx.put('state', 'reconcile_required', {'required': True,
                        'reason': 'BASELINE_RECHECK_REQUIRED' if task['kind'] == 'baseline'
                                  else 'METADATA_RECOVERED_RECHECK'})
        tx.put('state', 'scan_retry', retries)
        tx.put('state', 'poll_state', poll_state)


def _parse(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _quiet(config):
    value = config.get('quiet_hours') or ''
    if not value or '-' not in value:
        return False
    try:
        start, end = value.split('-', 1)
        sh, sm = (int(x) for x in start.split(':'))
        eh, em = (int(x) for x in end.split(':'))
    except (TypeError, ValueError):
        return False
    now = datetime.now(ZoneInfo(config['timezone'])).time()
    current, begin, finish = now.hour * 60 + now.minute, sh * 60 + sm, eh * 60 + em
    return begin <= current < finish if begin <= finish else (current >= begin or current < finish)


class ScanScheduler:
    def __init__(self, scanner, storage_sync=None, target_refresh=None, on_catalog_changed=None):
        self.scanner, self.store, self.config = scanner, scanner.store, scanner.config
        self.storage_sync = storage_sync
        self.target_refresh = target_refresh
        self.on_catalog_changed = on_catalog_changed

    def due(self):
        active = self.store.get('state', 'active')
        if not active:
            return None
        if hasattr(self.store, 'has_active_task'):
            if self.store.has_active_task(('QUEUED', 'RUNNING', 'PAUSED')):
                return None
        else:
            if any(t.get('state') in ('QUEUED', 'RUNNING', 'PAUSED') for t in self.store.list_all('tasks')):
                return None
        if _quiet(self.config):
            return None
        now = datetime.now(timezone.utc)
        retries = self.store.get('state', 'scan_retry', {}) or {}

        def ready(family):
            retry_at = _parse((retries.get(family) or {}).get('retry_at'))
            return retry_at is None or now >= retry_at

        poll_state = self.store.get('state', 'poll_state', {}) or {}
        authoritative = self.store.get('state', 'reconcile_required', {}) or {}
        if authoritative.get('required'):
            if authoritative.get('reason') == 'TARGET_REFRESH_METADATA_PENDING':
                tasks = self.store.list_all('tasks')
                active_task = next((task for task in tasks
                                    if task.get('generation') == active['generation']), None)
                if active_task and any(error.get('work') for error in active_task.get('errors', [])):
                    return 'metadata_retry' if ready('metadata') else None
            return 'reconcile' if ready('reconcile') else None
        if poll_state.get('server_id') and active.get('server'):
            if poll_state['server_id'] != (active.get('server') or {}).get('id'):
                return 'reconcile' if ready('reconcile') else None
        if poll_state.get('libraries') and active.get('libraries'):
            if sorted((x.get('id'), x.get('type', 'mixed')) for x in poll_state['libraries']) != \
               sorted((x.get('id'), x.get('type', 'mixed')) for x in active['libraries']):
                return 'reconcile' if ready('reconcile') else None
        last_reconcile = _parse(poll_state.get('last_reconcile_at'))
        if last_reconcile is None:
            last_reconcile = _parse(poll_state.get('last_reconcile_attempt'))
        if last_reconcile is None:
            last_reconcile = _parse(active.get('observed_at'))
        if last_reconcile is None or now - last_reconcile >= timedelta(days=self.config['reconcile_cycle_days']):
            return 'reconcile' if ready('reconcile') else None
        if poll_state.get('metadata_retry_task_id'):
            next_metadata = _parse(poll_state.get('next_metadata_retry_at'))
            if ready('metadata') and (next_metadata is None or now >= next_metadata):
                return 'metadata_retry'
        if self.store.list('dirty', 1):
            # Incremental dirty targets run fast localized refresh instead of full two-pass scan.
            last_dirty = _parse(poll_state.get('last_dirty_refresh_attempt'))
            if ready('dirty') and (last_dirty is None or now - last_dirty >= timedelta(seconds=30)):
                return 'dirty_refresh'
        if self.config.get('poll_incremental'):
            poll_times = [value for value in (_parse(poll_state.get('last_poll_at')),
                          _parse(poll_state.get('last_poll_attempt'))) if value is not None]
            last_poll = max(poll_times) if poll_times else _parse(active.get('observed_at'))
            if ready('poll') and (last_poll is None or now - last_poll >= timedelta(minutes=self.config['poll_minutes'])):
                return 'poll'
        return None

    def _mark(self, key):
        with self.store.transaction() as tx:
            state = tx.get('state', 'poll_state', {}) or {}
            state[key] = utcnow()
            tx.put('state', 'poll_state', state)

    def start_due(self):
        notifier = getattr(self.scanner, 'notifier', None)
        if notifier is not None:
            try:
                notifier.flush_pending()
            except Exception:
                pass
        if self.storage_sync is not None and self.target_refresh is not None and self.storage_sync.has_due_recheck():
            has_active = (
                self.store.has_active_task(('QUEUED', 'RUNNING', 'PAUSED'))
                if hasattr(self.store, 'has_active_task')
                else any(t.get('state') in ('QUEUED', 'RUNNING', 'PAUSED') for t in self.store.list_all('tasks'))
            )
            if not has_active:
                try:
                    res = self.storage_sync.process_due_rechecks(self.target_refresh, notifier=notifier)
                    if (res.get('resolved') or res.get('timed_out')) and callable(self.on_catalog_changed):
                        self.on_catalog_changed()
                except Exception:
                    pass
        kind = self.due()
        try:
            return self._start(kind)
        except Exception as exc:
            if kind:
                with self.store.transaction() as tx:
                    retries = tx.get('state', 'scan_retry', {}) or {}
                    _set_retry(retries, _retry_family(kind), self.config,
                               getattr(exc, 'code', 'SCHEDULE_START_FAILED'))
                    tx.put('state', 'scan_retry', retries)
            raise

    def _start(self, kind):
        if kind == 'metadata_retry':
            active = self.store.get('state', 'active')
            task = next((task for task in self.store.list_all('tasks')
                         if task.get('generation') == active['generation']), None)
            if not task:
                return None
            return self.scanner.retry_metadata(task['id'])
        if kind == 'dirty_refresh':
            self._mark('last_dirty_refresh_attempt')
            return self.scanner.start('dirty_refresh')
        if kind == 'reconcile':
            self._mark('last_reconcile_attempt')
            return self.scanner.start('target_refresh')
        if kind == 'poll':
            active = self.store.get('state', 'active')
            poll_state = self.store.get('state', 'poll_state', {}) or {}
            wm = _parse(poll_state.get('watermark'))
            inv_at = _parse(active.get('inventory_observed_at'))
            candidates = [dt for dt in (wm, inv_at) if dt is not None]
            since = max(candidates) if candidates else _parse(active.get('observed_at'))
            if since is None:
                return None
            since = since - timedelta(minutes=self.config['poll_overlap_minutes'])
            self._mark('last_poll_attempt')
            return self.scanner.start('poll', since=since.isoformat())
        return None

    def mark_reconcile(self):
        with self.store.transaction() as tx:
            state = tx.get('state', 'poll_state', {}) or {}
            state['last_reconcile_at'] = utcnow()
            tx.put('state', 'poll_state', state)
