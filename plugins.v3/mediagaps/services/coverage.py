"""Read-only MP subscription overlay for report C status.

A subscription only counts as covered when the host exposes a clearly active
state and its range does not contradict the target. Paused, pending and
unknown states stay uncovered; a range that cannot be verified is not used to
claim full-season coverage.
"""
from time import time

ACTIVE_STATES = {'订阅中', '下载中', '洗版中', '已订阅', 'active', 'subscribed', 'downloading', 'running'}
TYPE_MOVIE = '电影'
TYPE_TV = '电视剧'


def active(subscription):
    return str((subscription or {}).get('state') or '').lower() in {s.lower() for s in ACTIVE_STATES}


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _episode_covered(episode, subscription):
    if episode is None:
        return False
    start = _int(subscription.get('start_episode'))
    total = _int(subscription.get('total_episode'))
    group = subscription.get('episode_group')
    if group not in (None, '', 0, '0'):
        # A non-default numbering group cannot be compared with the frozen
        # report rows without a verified mapping; never claim coverage.
        return False
    if start is not None and int(episode) < start:
        return False
    if start is not None and total is not None and int(episode) > start + total - 1:
        return False
    return True


def covers_row(row, subscription):
    state = str(subscription.get('state') or '').lower()
    if state not in {s.lower() for s in ACTIVE_STATES}:
        return False, 'PAUSED_OR_UNKNOWN_STATE'
    if str(subscription.get('media_source')) != str(row.get('media_source')):
        return False, 'MEDIA_SOURCE_MISMATCH'
    if str(subscription.get('media_id')) != str(row.get('media_id')):
        return False, 'MEDIA_ID_MISMATCH'
    if row.get('media_type') == 'movie':
        return (True, 'ACTIVE_MOVIE') if str(subscription.get('type')) == TYPE_MOVIE else (False, 'TYPE_MISMATCH')
    if str(subscription.get('type')) != TYPE_TV:
        return False, 'TYPE_MISMATCH'
    if _int(subscription.get('season')) != _int(row.get('season')):
        return False, 'SEASON_MISMATCH'
    if not _episode_covered(row.get('episode'), subscription):
        return False, 'EPISODE_RANGE_NOT_VERIFIED'
    return True, 'ACTIVE_EPISODE_RANGE'


def covers_target(target, subscription):
    """Season/movie target coverage; returns (covered, reason)."""
    if not active(subscription):
        return False, 'PAUSED_OR_UNKNOWN_STATE'
    if str(subscription.get('media_source')) != str(target.get('media_source')):
        return False, 'MEDIA_SOURCE_MISMATCH'
    if str(subscription.get('media_id')) != str(target.get('media_id')):
        return False, 'MEDIA_ID_MISMATCH'
    if target.get('media_type') == 'movie':
        return (True, 'ACTIVE_MOVIE') if str(subscription.get('type')) == TYPE_MOVIE else (False, 'TYPE_MISMATCH')
    if str(subscription.get('type')) != TYPE_TV:
        return False, 'TYPE_MISMATCH'
    if _int(subscription.get('season')) != _int(target.get('season')):
        return False, 'SEASON_MISMATCH'
    if any(subscription.get(k) not in (None, '', 0) for k in ('start_episode', 'total_episode', 'episode_group')):
        return False, 'PARTIAL_RANGE'
    return True, 'ACTIVE_SEASON_RANGE'


class SubscriptionCoverage:
    def __init__(self, reader, clock=time):
        self.reader, self.clock = reader, clock
        self._at = 0.0
        self._rows = []
        self._error = None

    def _load(self, ttl):
        if self._at and self.clock() - self._at < ttl:
            return self._rows
        try:
            self._rows = self.reader.list_all()
            self._error = None
        except Exception as exc:
            self._rows = []
            self._error = getattr(exc, 'code', 'SUBSCRIPTION_READ_FAILED')
        self._at = self.clock()
        return self._rows

    def overlay(self, groups, ttl=60):
        rows = self._load(ttl)
        for group in groups:
            for row in group.get('rows', []):
                if row.get('inventory_state') != 'missing':
                    row['covered'] = False
                    row.pop('coverage_reason', None)
                    continue
                covered, reason = False, 'NO_MATCHING_SUBSCRIPTION'
                for sub in rows:
                    hit, why = covers_row(row, sub)
                    if hit:
                        covered, reason = True, why
                        break
                    if why not in ('MEDIA_SOURCE_MISMATCH', 'MEDIA_ID_MISMATCH', 'TYPE_MISMATCH'):
                        reason = why
                row['covered'] = covered
                row['coverage_reason'] = reason
        return {'error': self._error, 'subscriptions': len(rows)}

    def snapshot(self, ttl=60):
        rows = self._load(ttl)
        return {'active': rows, 'error': self._error}
