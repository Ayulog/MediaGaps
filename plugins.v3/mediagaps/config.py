from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from .domain.models import DomainError

DEFAULTS = {
    'enabled': False, 'subscription_enabled': True, 'include_specials': False,
    'emby_server': '', 'excluded_libraries': [], 'notify_new_gaps': False,
    'strict_identity_scope': True, 'use_episode_groups': True,
    'timezone': 'Asia/Shanghai', 'movie_buffer_days': 1, 'tv_buffer_days': 1,
    'emby_page_size': 200, 'emby_rpm': 60, 'tmdb_rpm': 30, 'tmdb_concurrency': 2,
    'poll_minutes': 15, 'poll_overlap_minutes': 5, 'reconcile_cycle_days': 7,
    'poll_incremental': True, 'quiet_hours': '',
    'cache_size_mib': 256, 'keep_generations': 5,
    'idempotency_keep_days': 7,
    'multi_episode_limit': 100, 'time_slice_seconds': 30,
    'mp_overlay_ttl_seconds': 60,
}

# Settings retired in 0.5.0; tolerated on upgrade so saved 0.4.x configs load cleanly.
LEGACY_IGNORED_KEYS = frozenset(('plan_ttl_seconds', 'recheck_evidence_minutes'))

BOOL_KEYS = (
    'enabled', 'subscription_enabled', 'include_specials',
    'poll_incremental', 'notify_new_gaps',
    'strict_identity_scope', 'use_episode_groups',
)
LIMITS = {
    'movie_buffer_days': (0, 30), 'tv_buffer_days': (0, 30),
    'emby_page_size': (100, 500), 'emby_rpm': (1, 60),
    'tmdb_rpm': (10, 120), 'tmdb_concurrency': (1, 4),
    'poll_minutes': (5, 1440), 'poll_overlap_minutes': (0, 120),
    'reconcile_cycle_days': (1, 30),
    'cache_size_mib': (16, 1024), 'keep_generations': (2, 10),
    'idempotency_keep_days': (1, 90),
    'multi_episode_limit': (1, 500), 'time_slice_seconds': (5, 300),
    'mp_overlay_ttl_seconds': (0, 600),
}


def _valid_quiet_hours(value):
    if value == '':
        return True
    if not isinstance(value, str) or len(value) != 11 or value[5] != '-':
        return False
    for part in value.split('-'):
        if len(part) != 5 or part[2] != ':':
            return False
        hh, mm = part[:2], part[3:]
        if not (hh.isdigit() and mm.isdigit()) or not 0 <= int(hh) <= 23 or not 0 <= int(mm) <= 59:
            return False
    return True


def validate_config(value):
    if not isinstance(value, dict):
        raise DomainError('INVALID_SETTINGS', '设置格式无效，必须为对象')
    unknown = sorted(set(value) - set(DEFAULTS) - LEGACY_IGNORED_KEYS)
    if unknown:
        raise DomainError('INVALID_SETTINGS', f'包含未知配置项：{", ".join(unknown[:5])}')
    cleaned = {k: v for k, v in value.items() if k in DEFAULTS}
    result = dict(DEFAULTS, **cleaned)
    for key in BOOL_KEYS:
        if type(result[key]) is not bool:
            raise DomainError('INVALID_SETTINGS', f'配置项 {key} 必须为布尔开关')
    for key, (lo, hi) in LIMITS.items():
        if type(result[key]) is not int or not lo <= result[key] <= hi:
            raise DomainError('INVALID_SETTINGS', f'配置项 {key} 须为 {lo}–{hi} 之间的整数')
    if not isinstance(result['emby_server'], str) or len(result['emby_server'].strip()) > 120:
        raise DomainError('INVALID_SETTINGS', '目标 Emby 服务器名称须为不超过 120 字的字符串')
    result['emby_server'] = result['emby_server'].strip()
    excluded = result['excluded_libraries']
    if not isinstance(excluded, list) or len(excluded) > 200 or any(
            not isinstance(x, str) or not x.strip() or len(x.strip()) > 120 for x in excluded):
        raise DomainError('INVALID_SETTINGS', '排除媒体库列表格式无效或数量超过 200 项')
    result['excluded_libraries'] = sorted({x.strip() for x in excluded})
    try:
        ZoneInfo(result['timezone'])
    except (ZoneInfoNotFoundError, TypeError):
        raise DomainError('INVALID_SETTINGS', f'无效的时区：{result.get("timezone")}')
    if not _valid_quiet_hours(result['quiet_hours']):
        raise DomainError('INVALID_SETTINGS', '静默时段格式应为 HH:MM-HH:MM（或留空）')
    return result
