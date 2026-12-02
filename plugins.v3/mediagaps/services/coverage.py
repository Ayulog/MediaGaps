"""Read-only subscription coverage with a durable, nonblocking UI snapshot.

Production uses ``background_only=True``.  UI reads then use the most recent
successful snapshot; only the host scheduler (or an explicit subscription
operation) contacts MoviePilot.  An unavailable host never erases good data.
"""
from datetime import datetime, timezone
from threading import Lock, RLock
from time import time, perf_counter

from .ledger import digest
try:
    from app.sdk.logging import logger
except Exception:
    import logging
    logger = logging.getLogger('mediagaps')

ACTIVE_STATES = {'订阅中', '下载中', '洗版中', '已订阅', 'active', 'subscribed', 'downloading', 'running', 'n', 'r'}
TYPE_MOVIE = '电影'
TYPE_TV = '电视剧'


def normal_source(value):
    value = getattr(value, 'value', value)
    return 'themoviedb' if value in (None, '', 'tmdb', 'themoviedb') else str(value)


def active(subscription):
    return str((subscription or {}).get('state') or '').lower() in {s.lower() for s in ACTIVE_STATES}


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def subscription_key(row, media_type=None):
    kind = media_type or row.get('media_type') or row.get('type')
    kind = {'电影': 'movie', '电视剧': 'tv'}.get(kind, kind)
    return (normal_source(row.get('media_source')), kind, str(row.get('media_id')),
            _int(row.get('season')) if kind == 'tv' else None)


def subscription_index(rows):
    index = {}
    for row in rows:
        index.setdefault(subscription_key(row), []).append(row)
    return index


def _episode_covered(episode, subscription, expected_group=None):
    # MoviePilot 3.2.6 SubscriptionLibraryMixin._target_episodes uses
    # range(start_episode or 1, total_episode + 1); total is the endpoint,
    # not a count to add to the start. Unknown total has no proven range.
    episode = _int(episode)
    start = _int(subscription.get('start_episode')) or 1
    total = _int(subscription.get('total_episode')) or 0
    group = subscription.get('episode_group')
    sub_group = '' if group in (None, '', 0, '0') else str(group).strip()
    exp_group = '' if expected_group in (None, '', 0, '0') else str(expected_group).strip()
    if episode is None or sub_group != exp_group:
        return False
    return total >= start and start <= episode <= total


def covers_row(row, subscription, expected_group=None):
    if not active(subscription):
        return False, 'PAUSED_OR_UNKNOWN_STATE'
    if normal_source(subscription.get('media_source')) != normal_source(row.get('media_source')):
        return False, 'MEDIA_SOURCE_MISMATCH'
    if str(subscription.get('media_id')) != str(row.get('media_id')):
        return False, 'MEDIA_ID_MISMATCH'
    if row.get('media_type') == 'movie':
        return (True, 'ACTIVE_MOVIE') if subscription.get('type') in (TYPE_MOVIE, 'movie') else (False, 'TYPE_MISMATCH')
    if subscription.get('type') not in (TYPE_TV, 'tv'):
        return False, 'TYPE_MISMATCH'
    if _int(subscription.get('season')) != _int(row.get('season')):
        return False, 'SEASON_MISMATCH'
    if not _episode_covered(row.get('episode'), subscription, expected_group=expected_group):
        return False, 'EPISODE_RANGE_NOT_VERIFIED'
    return True, 'ACTIVE_EPISODE_RANGE'


def covers_target(target, subscription):
    if not active(subscription):
        return False, 'PAUSED_OR_UNKNOWN_STATE'
    if normal_source(subscription.get('media_source')) != normal_source(target.get('media_source')):
        return False, 'MEDIA_SOURCE_MISMATCH'
    if str(subscription.get('media_id')) != str(target.get('media_id')):
        return False, 'MEDIA_ID_MISMATCH'
    if target.get('media_type') == 'movie':
        return (True, 'ACTIVE_MOVIE') if subscription.get('type') in (TYPE_MOVIE, 'movie') else (False, 'TYPE_MISMATCH')
    if subscription.get('type') not in (TYPE_TV, 'tv'):
        return False, 'TYPE_MISMATCH'
    if _int(subscription.get('season')) != _int(target.get('season')):
        return False, 'SEASON_MISMATCH'
    if any(subscription.get(k) not in (None, '', 0) for k in ('start_episode', 'total_episode', 'episode_group')):
        return False, 'PARTIAL_RANGE'
    return True, 'ACTIVE_SEASON_RANGE'


def _iso(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat() if timestamp else None


class SubscriptionCoverage:
    def __init__(self, reader, clock=time, store=None, scope_id=None, background_only=False, is_current=None):
        self.reader, self.clock = reader, clock
        self.store, self.scope_id, self.background_only = store, scope_id, background_only
        self.is_current = is_current or (lambda: True)
        self._at = 0.0
        self._rows = []
        self._error = None
        self._last_success = 0.0
        self._last_attempt = 0.0
        self._revision = 0
        self._loaded = False
        self._refresh_requested = False
        self._refresh_lock = Lock()
        self._snapshot_lock = RLock()
        self._index = {}

    @property
    def revision(self):
        self._restore()
        return self._revision

    def _restore(self):
        if self._loaded:
            return
        with self._snapshot_lock:
            if self._loaded:
                return
            self._restore_locked()
            self._loaded = True

    def _restore_locked(self):
        if not self.store:
            return
        data = self.store.get('state', 'subscription_snapshot', {}) or {}
        if data.get('schema') != 1 or data.get('scope_id') != self.scope_id:
            return
        self._rows = data.get('rows') or []
        self._index = subscription_index(self._rows)
        self._last_success = float(data.get('last_success') or 0)
        self._refresh_requested = bool(data.get('refresh_pending'))
        self._at = 0.0 if self._refresh_requested else self._last_success
        self._revision = int(data.get('revision') or 0)
        self._last_attempt = float(data.get('last_attempt') or self._last_success)

    def accept_snapshot(self, rows, expected_revision=None):
        with self._snapshot_lock:
            return self._accept_snapshot(rows, expected_revision)

    def _accept_snapshot(self, rows, expected_revision=None):
        """Publish a successful host read atomically; never persist inferred rows."""
        self._restore()
        if not self.is_current() or (expected_revision is not None and expected_revision != self._revision):
            return False
        rows = list(rows or [])
        changed = digest(rows) != digest(self._rows) or not self._last_success
        now = self.clock()
        revision = self._revision + int(changed)
        if self.store:
            with self.store.transaction() as tx:
                if not self.is_current():
                    return False
                tx.put('state', 'subscription_snapshot', {
                    'schema': 1, 'scope_id': self.scope_id, 'rows': rows,
                    'last_success': now, 'last_attempt': now, 'revision': revision, 'refresh_pending': False,
                })
        self._rows = rows
        self._index = subscription_index(rows)
        self._last_success = self._last_attempt = self._at = now
        self._revision = revision
        self._error = None
        self._refresh_requested = False
        return changed

    def invalidate(self):
        self._at = 0.0
        self._last_attempt = 0.0
        self._refresh_requested = True
        if self.store and self.is_current():
            with self.store.transaction() as tx:
                saved = tx.get('state', 'subscription_snapshot')
                if saved and saved.get('scope_id') == self.scope_id and self.is_current():
                    saved['refresh_pending'] = True
                    tx.put('state', 'subscription_snapshot', saved)

    def refresh_if_due(self, ttl=60):
        """Scheduler hook. Returns True only when successful content changed."""
        if not self.is_current():
            return False
        self._restore()
        now = self.clock()
        minimum_retry = max(5, min(ttl or 5, 60))
        due = self._refresh_requested or not self._last_success or not self._at or now - self._at >= ttl
        if not due or (self._error and self._last_attempt and now - self._last_attempt < minimum_retry):
            return False
        if not self._refresh_lock.acquire(blocking=False):
            return False
        started = perf_counter()
        try:
            self._last_attempt = now
            try:
                previous_revision = self._revision
                rows = self.reader.list_all()
                changed = self.accept_snapshot(rows, expected_revision=previous_revision)
                logger.info(f'[MediaGaps] subscription_snapshot status=ok changed={changed} rows={len(self._rows)} elapsed_ms={int((perf_counter()-started)*1000)}')
                return changed
            except Exception as exc:
                self._error = getattr(exc, 'code', 'SUBSCRIPTION_READ_FAILED')
                self._refresh_requested = True
                logger.warning(f'[MediaGaps] subscription_snapshot status=error code={self._error} retained_rows={len(self._rows)} elapsed_ms={int((perf_counter()-started)*1000)}')
                return False
        finally:
            self._refresh_lock.release()

    def _load(self, ttl):
        self._restore()
        if not self.background_only:
            self.refresh_if_due(ttl)
        else:
            self._refresh_requested = self._refresh_requested or not self._last_success or not self._at or self.clock() - self._at >= ttl
        return self._rows

    def info(self, ttl=60):
        self._restore()
        age = max(0, int(self.clock() - self._last_success)) if self._last_success else None
        pending = self._refresh_requested or not self._last_success or not self._at or (age is not None and age >= ttl)
        status = 'error' if self._error else ('pending' if not self._last_success else ('stale' if pending else 'fresh'))
        return {'error': self._error, 'subscriptions': len(self._rows), 'status': status,
                'last_success_at': _iso(self._last_success), 'last_attempt_at': _iso(self._last_attempt),
                'age_seconds': age, 'refresh_pending': pending, 'revision': self._revision}

    def overlay(self, groups, ttl=60):
        self._load(ttl)
        for group in groups:
            eg_id = (group.get('episode_group') or {}).get('id') if isinstance(group.get('episode_group'), dict) else None
            for row in group.get('rows', []):
                if row.get('inventory_state') != 'missing':
                    row['covered'] = False
                    row.pop('coverage_reason', None)
                    continue
                covered, reason = False, 'NO_MATCHING_SUBSCRIPTION'
                for sub in self._index.get(subscription_key(row), []):
                    hit, why = covers_row(row, sub, expected_group=eg_id)
                    if hit:
                        covered, reason = True, why
                        break
                    reason = why
                row['covered'] = covered
                row['coverage_reason'] = reason
        return self.info(ttl)

    def snapshot(self, ttl=60):
        rows = self._load(ttl)
        return {'active': rows, **self.info(ttl)}
