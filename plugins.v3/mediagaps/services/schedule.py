"""Periodic scan selection: incremental poll plus rotation reconcile."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .ledger import utcnow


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
    def __init__(self, scanner):
        self.scanner, self.store, self.config = scanner, scanner.store, scanner.config

    def due(self):
        active = self.store.get('state', 'active')
        if not active:
            return None
        tasks = self.store.list_all('tasks')
        if any(t.get('state') in ('QUEUED', 'RUNNING', 'PAUSED') for t in tasks):
            return None
        if _quiet(self.config):
            return None
        now = datetime.now(timezone.utc)
        poll_state = self.store.get('state', 'poll_state', {}) or {}
        authoritative = self.store.get('state', 'reconcile_required', {}) or {}
        if (authoritative.get('required')):
            return 'reconcile'
        if poll_state.get('server_id') and active.get('server'):
            if poll_state['server_id'] != (active.get('server') or {}).get('id'):
                return 'reconcile'
        if poll_state.get('libraries') and active.get('libraries'):
            if sorted((x.get('id'), x.get('type', 'mixed')) for x in poll_state['libraries']) != \
               sorted((x.get('id'), x.get('type', 'mixed')) for x in active['libraries']):
                return 'reconcile'
        last_reconcile = _parse(poll_state.get('last_reconcile_at'))
        if last_reconcile is None:
            last_reconcile = _parse(poll_state.get('last_reconcile_attempt'))
        if last_reconcile is None:
            last_reconcile = _parse(active.get('observed_at'))
        if last_reconcile is None or now - last_reconcile >= timedelta(days=self.config['reconcile_cycle_days']):
            return 'reconcile'
        if self.store.list('dirty', 1):
            last_dirty = _parse(poll_state.get('last_dirty_recheck_attempt'))
            if last_dirty is None or now - last_dirty >= timedelta(minutes=self.config['poll_minutes']):
                return 'recheck'
        if self.config.get('poll_incremental'):
            last_poll = (_parse(poll_state.get('last_poll_at'))
                         or _parse(poll_state.get('last_poll_attempt'))
                         or _parse(active.get('observed_at')))
            if last_poll is None or now - last_poll >= timedelta(minutes=self.config['poll_minutes']):
                return 'poll'
        return None

    def _mark(self, key):
        with self.store.transaction() as tx:
            state = tx.get('state', 'poll_state', {}) or {}
            state[key] = utcnow()
            tx.put('state', 'poll_state', state)

    def start_due(self):
        kind = self.due()
        if kind in ('reconcile', 'recheck'):
            if kind == 'reconcile':
                self._mark('last_reconcile_attempt')
            else:
                self._mark('last_dirty_recheck_attempt')
            return self.scanner.start('target_refresh')
        if kind == 'poll':
            active = self.store.get('state', 'active')
            poll_state = self.store.get('state', 'poll_state', {}) or {}
            since = _parse(poll_state.get('watermark')) or _parse(active.get('observed_at'))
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
