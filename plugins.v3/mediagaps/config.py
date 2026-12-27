import re
from pathlib import PurePosixPath, PureWindowsPath
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from .domain.models import DomainError

STORAGE_SYNC_MODES = ('cms_native', 'local_strm', 'webhook')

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
    # 0.5.5: Cloud storage gap verification & auto-sync self-healing
    'storage_verify_enabled': False,
    'storage_type': 'u115',
    'storage_auto_sync': True,
    'storage_sync_mode': 'cms_native',
    'storage_cache_ttl_minutes': 30,
    'sync_recheck_delay_seconds': 45,
    'sync_emby_refresh': True,
    'cms_base_url': '',
    'cms_username': '',
    'cms_password': '',
    'cms_api_token': '',
    'strm_cloud_prefix': '/影视',
    'strm_local_root': '',
    'strm_url_template': '',
    'sync_webhook_url': '',
}

# Settings retired in 0.5.0; tolerated on upgrade so saved 0.4.x configs load cleanly.
LEGACY_IGNORED_KEYS = frozenset(('plan_ttl_seconds', 'recheck_evidence_minutes'))

BOOL_KEYS = (
    'enabled', 'subscription_enabled', 'include_specials',
    'poll_incremental', 'notify_new_gaps',
    'strict_identity_scope', 'use_episode_groups',
    'storage_verify_enabled', 'storage_auto_sync', 'sync_emby_refresh',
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
    'storage_cache_ttl_minutes': (1, 1440),
    'sync_recheck_delay_seconds': (10, 600),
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


def _valid_http_url(value):
    return bool(re.match(r'^https?://[^\s/$.?#].[^\s]*$', value, re.I))


def _has_traversal_part(path_str):
    parts = re.split(r'[\\/]+', path_str)
    return any(p == '..' for p in parts)


def _is_bare_root(path_str):
    s = path_str.strip()
    if s in ('/', '\\'):
        return True
    if re.fullmatch(r'[A-Za-z]:[\\/]*', s):
        return True
    if s.startswith('//') or s.startswith('\\\\'):
        segs = [p for p in re.split(r'[\\/]+', s) if p]
        return len(segs) <= 2
    try:
        win_p = PureWindowsPath(s)
        if win_p.drive and len(win_p.parts) <= 1:
            return True
    except Exception:
        pass
    try:
        pos_p = PurePosixPath(s)
        if pos_p.is_absolute() and len(pos_p.parts) <= 1:
            return True
    except Exception:
        pass
    return False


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

    # Storage verification & sync settings
    if not isinstance(result['storage_type'], str) or len(result['storage_type'].strip()) > 64:
        raise DomainError('INVALID_SETTINGS', '目标存储标识须为不超过 64 字的字符串')
    result['storage_type'] = result['storage_type'].strip() or 'u115'

    if result['storage_sync_mode'] not in STORAGE_SYNC_MODES:
        raise DomainError('INVALID_SETTINGS', f'同步入库模式须为 {", ".join(STORAGE_SYNC_MODES)} 之一')

    for key, label, max_len in (
        ('cms_base_url', 'CMS 地址', 300),
        ('sync_webhook_url', '同步 Webhook 地址', 1000),
    ):
        val = result[key]
        if not isinstance(val, str) or len(val.strip()) > max_len:
            raise DomainError('INVALID_SETTINGS', f'{label}须为不超过 {max_len} 字的字符串')
        val = val.strip()
        if key == 'cms_base_url':
            val = val.rstrip('/')
        if val and not _valid_http_url(val):
            raise DomainError('INVALID_SETTINGS', f'{label}须为有效的 http:// 或 https:// 地址')
        result[key] = val

    for key, label, strip_val in (
        ('cms_username', 'CMS 用户名', True),
        ('cms_password', 'CMS 密码', False),
        ('cms_api_token', 'CMS API Token', True),
    ):
        val = result[key]
        if not isinstance(val, str) or len(val) > 200:
            raise DomainError('INVALID_SETTINGS', f'{label}须为不超过 200 字的字符串')
        result[key] = val.strip() if strip_val else val

    cloud_prefix = result['strm_cloud_prefix']
    if not isinstance(cloud_prefix, str) or len(cloud_prefix.strip()) > 260:
        raise DomainError('INVALID_SETTINGS', '网盘媒体根前缀须为不超过 260 字的字符串')
    cloud_prefix = cloud_prefix.strip().replace('\\', '/')
    if cloud_prefix:
        if _has_traversal_part(cloud_prefix):
            raise DomainError('INVALID_SETTINGS', '网盘媒体根前缀不允许包含 .. 路径段')
        if not cloud_prefix.startswith('/'):
            cloud_prefix = '/' + cloud_prefix
        cloud_prefix = cloud_prefix.rstrip('/') or '/'
    result['strm_cloud_prefix'] = cloud_prefix

    local_root = result['strm_local_root']
    if not isinstance(local_root, str) or len(local_root.strip()) > 500:
        raise DomainError('INVALID_SETTINGS', '本地 STRM 根目录须为不超过 500 字的字符串')
    local_root = local_root.strip()
    if local_root:
        if _has_traversal_part(local_root) or _is_bare_root(local_root):
            raise DomainError('INVALID_SETTINGS', '本地 STRM 根目录不能为磁盘根目录或包含 .. 路径段')
    result['strm_local_root'] = local_root

    url_tpl = result['strm_url_template']
    if not isinstance(url_tpl, str) or len(url_tpl.strip()) > 500:
        raise DomainError('INVALID_SETTINGS', 'STRM 地址模板须为不超过 500 字的字符串')
    url_tpl = url_tpl.strip()
    if any(ch in url_tpl for ch in ('\r', '\n')):
        raise DomainError('INVALID_SETTINGS', 'STRM 地址模板不能包含换行符')
    result['strm_url_template'] = url_tpl

    return result
