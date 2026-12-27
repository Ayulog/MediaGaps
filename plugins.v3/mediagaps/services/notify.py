"""Diff-based MoviePilot notification service for newly discovered confirmed gaps.

Never sends on initial baseline or partial reports. Opt-in via config['notify_new_gaps'].
Respects quiet_hours by staging pending notifications until outside the quiet window.
"""
from collections import OrderedDict
try:
    from app.sdk.logging import logger
except Exception:
    import logging
    logger = logging.getLogger('mediagaps')

from ..domain.gaps import compile_rules
from .ledger import utcnow
from .schedule import _quiet


def _missing_unit_map(groups, rules):
    """Return {unit_key: meta} for all non-ignored, non-historical, eligible missing rows."""
    compiled = compile_rules(rules)
    group_ignored = compiled.collection | compiled.season
    missing = {}
    for group in groups or ():
        if group.get('historical'):
            continue
        g_key = group.get('key', '')
        g_ign = g_key in group_ignored
        for row in group.get('rows') or ():
            if row.get('eligibility') != 'eligible' or row.get('inventory_state') != 'missing':
                continue
            if g_ign or compiled.is_row_ignored(row, g_key):
                continue
            missing[row['key']] = {
                'key': row['key'],
                'group_key': g_key,
                'group_title': group.get('title') or row.get('title') or g_key,
                'title': row.get('title') or group.get('title') or row['key'],
                'year': row.get('year') or (str(row.get('date') or '')[:4] or None),
                'media_type': row.get('media_type'),
                'media_id': str(row.get('media_id') or ''),
                'season': row.get('season'),
                'episode': row.get('episode'),
            }
    return missing


def find_new_gaps(old_groups, new_groups, rules=()):
    """Return newly appearing eligible confirmed missing units between two valid reports."""
    if not old_groups:
        return []
    old_map = _missing_unit_map(old_groups, rules)
    new_map = _missing_unit_map(new_groups, rules)
    return [meta for key, meta in new_map.items() if key not in old_map]


def _format_episode_ranges(episodes):
    nums = sorted({int(e) for e in episodes if e is not None})
    if not nums:
        return ''
    parts = []
    start = prev = nums[0]
    for n in nums[1:]:
        if n == prev + 1:
            prev = n
            continue
        parts.append(f'E{start:02d}' if start == prev else f'E{start:02d}-E{prev:02d}')
        start = prev = n
    parts.append(f'E{start:02d}' if start == prev else f'E{start:02d}-E{prev:02d}')
    return ', '.join(parts)


def format_notification(entries, max_lines=12):
    """Build concise Chinese notification title & body summarizing newly discovered gaps."""
    grouped = OrderedDict()
    for item in entries:
        if item.get('media_type') == 'tv':
            gkey = ('tv', item.get('media_id'), item.get('season'))
            bucket = grouped.setdefault(gkey, {
                'media_type': 'tv',
                'title': item.get('group_title') or item.get('title') or '',
                'season': item.get('season'),
                'episodes': [],
            })
            if item.get('episode') is not None:
                bucket['episodes'].append(item['episode'])
        else:
            gkey = ('movie', item.get('group_key'), item.get('media_id'))
            grouped.setdefault(gkey, {
                'media_type': 'movie',
                'title': item.get('title') or '',
                'group_title': item.get('group_title') or '',
                'year': item.get('year'),
            })
    movie_count = sum(1 for v in grouped.values() if v['media_type'] == 'movie')
    tv_episodes = sum(len(v['episodes']) for v in grouped.values() if v['media_type'] == 'tv')
    tv_seasons = sum(1 for v in grouped.values() if v['media_type'] == 'tv')
    summary_parts = []
    if movie_count:
        summary_parts.append(f'{movie_count} 部电影')
    if tv_seasons:
        summary_parts.append(f'{tv_seasons} 季剧集（共 {tv_episodes} 集）')
    title = f'MediaGaps 发现新增缺口：{"、".join(summary_parts) or f"{len(entries)} 项"}'
    lines = []
    items = list(grouped.values())
    for entry in items[:max_lines]:
        if entry['media_type'] == 'movie':
            yr = f' ({entry["year"]})' if entry.get('year') else ''
            col = f' [{entry["group_title"]}]' if entry.get('group_title') and entry['group_title'] != entry['title'] else ''
            lines.append(f'• 电影《{entry["title"]}》{yr}{col}')
        else:
            season_no = entry.get('season')
            season_tag = f'S{int(season_no):02d}' if season_no is not None else ''
            ep_text = _format_episode_ranges(entry['episodes'])
            lines.append(f'• 剧集《{entry["title"]}》 {season_tag} 缺 {len(entry["episodes"])} 集（{ep_text}）')
    if len(items) > max_lines:
        lines.append(f'… 其余 {len(items) - max_lines} 项请在 MediaGaps 页面查看')
    return title, '\n'.join(lines)


def format_sync_timeout_notification(entries, max_lines=12):
    """Build Chinese notification summarizing items present on cloud storage that timed out syncing to Emby."""
    grouped = OrderedDict()
    for item in entries:
        if item.get('media_type') == 'tv':
            gkey = ('tv', item.get('media_id'), item.get('season'))
            bucket = grouped.setdefault(gkey, {
                'media_type': 'tv',
                'title': item.get('group_title') or item.get('title') or '',
                'season': item.get('season'),
                'episodes': [],
            })
            if item.get('episode') is not None:
                bucket['episodes'].append(item['episode'])
        else:
            gkey = ('movie', item.get('group_key'), item.get('media_id'))
            grouped.setdefault(gkey, {
                'media_type': 'movie',
                'title': item.get('title') or '',
                'year': item.get('year'),
            })
    title = f'MediaGaps 同步入库超时提醒（共 {len(entries)} 项网盘已有但 Emby 未入库）'
    lines = []
    items = list(grouped.values())
    for entry in items[:max_lines]:
        if entry['media_type'] == 'movie':
            yr = f' ({entry["year"]})' if entry.get('year') else ''
            lines.append(f'• 电影《{entry["title"]}》{yr}（网盘已有，Emby 未入库）')
        else:
            season_no = entry.get('season')
            season_tag = f'S{int(season_no):02d}' if season_no is not None else ''
            ep_text = _format_episode_ranges(entry['episodes'])
            lines.append(f'• 剧集《{entry["title"]}》 {season_tag} 共 {len(entry["episodes"])} 集超时未入库（{ep_text}）')
    if len(items) > max_lines:
        lines.append(f'… 其余 {len(items) - max_lines} 项请在 MediaGaps 页面查看')
    return title, '\n'.join(lines)


class GapNotifier:
    STATE_KEY = 'notify_state'
    PENDING_KEY = 'notify_pending'
    TIMEOUT_STATE_KEY = 'notify_sync_timeout_state'

    def __init__(self, store, config, send_fn=None):
        self.store = store
        self.config = config
        self.send_fn = send_fn

    def notify_sync_timeouts(self, entries):
        """Send a deduplicated notification when cloud-present items time out syncing into Emby."""
        if not entries or not self.config.get('notify_new_gaps') or not callable(self.send_fn):
            return False
        if _quiet(self.config):
            return False
        state = self.store.get('state', self.TIMEOUT_STATE_KEY, {}) or {}
        notified = set(state.get('notified_keys') or ())
        fresh = [e for e in entries if e.get('key') and e['key'] not in notified]
        if not fresh:
            return False
        title, text = format_sync_timeout_notification(fresh)
        try:
            self.send_fn(title, text)
        except Exception as exc:
            logger.warning(f'[MediaGaps] sync timeout notification failed error={type(exc).__name__}')
            return False
        with self.store.transaction() as tx:
            cur = tx.get('state', self.TIMEOUT_STATE_KEY, {}) or {}
            keys = list(cur.get('notified_keys') or ())
            seen = set(keys)
            for item in fresh:
                if item['key'] not in seen:
                    keys.append(item['key'])
                    seen.add(item['key'])
            if len(keys) > 2000:
                keys = keys[-2000:]
            cur.update(notified_keys=keys, last_sent_at=utcnow(), last_count=len(fresh))
            tx.put('state', self.TIMEOUT_STATE_KEY, cur)
        return True

    def on_report_updated(self, old_groups, new_groups, kind='target_refresh', old_partial=False):
        """Compare previous and new valid reports and notify or stage newly missing gaps."""
        if not self.config.get('notify_new_gaps'):
            return False
        if kind == 'baseline' or old_partial or not old_groups:
            return False
        rules = self.store.list_all('rules')
        new_gaps = find_new_gaps(old_groups, new_groups, rules)
        if not new_gaps:
            return self.flush_pending()
        with self.store.transaction() as tx:
            state = tx.get('state', self.STATE_KEY, {}) or {}
            notified = set(state.get('notified_keys') or [])
            pending = list((tx.get('state', self.PENDING_KEY, {}) or {}).get('items') or [])
            pending_keys = {item['key'] for item in pending}
            fresh = [item for item in new_gaps if item['key'] not in notified and item['key'] not in pending_keys]
            if fresh:
                pending.extend(fresh)
                tx.put('state', self.PENDING_KEY, {'items': pending, 'updated_at': utcnow()})
        return self.flush_pending()

    def flush_pending(self):
        """Send any staged notifications once outside quiet_hours."""
        if not self.config.get('notify_new_gaps') or not callable(self.send_fn):
            return False
        if _quiet(self.config):
            return False
        pending_doc = self.store.get('state', self.PENDING_KEY, {}) or {}
        items = list(pending_doc.get('items') or [])
        if not items:
            return False
        title, text = format_notification(items)
        try:
            self.send_fn(title, text)
        except Exception as exc:
            logger.warning(f'[MediaGaps] notification send failed error={type(exc).__name__}')
            return False
        with self.store.transaction() as tx:
            state = tx.get('state', self.STATE_KEY, {}) or {}
            notified = list(state.get('notified_keys') or [])
            seen = set(notified)
            for item in items:
                if item['key'] not in seen:
                    notified.append(item['key'])
                    seen.add(item['key'])
            # Bound history size while keeping recent notifications deduplicated.
            if len(notified) > 5000:
                notified = notified[-5000:]
            state.update(notified_keys=notified, last_sent_at=utcnow(), last_title=title, last_count=len(items))
            tx.put('state', self.STATE_KEY, state)
            tx.put('state', self.PENDING_KEY, {'items': [], 'updated_at': utcnow()})
        logger.info(f'[MediaGaps] notification sent count={len(items)} title={title}')
        return True
