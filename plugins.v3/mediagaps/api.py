from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import wraps
from typing import Any, Literal
import time
import json
import uuid
import re
from threading import Lock
from fastapi import Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from app.api.dependencies.auth import get_current_active_superuser
try:
    from app.sdk.logging import logger
except Exception:  # unit-test/offline imports
    import logging
    logger = logging.getLogger('mediagaps')
from .config import validate_config
from .domain.models import DomainError
from .domain.gaps import summary, compile_rules
from .services.coverage import (active as is_active_sub, _int as cov_int, _episode_covered,
    normal_source, subscription_key, subscription_index)
from .services.ledger import digest, utcnow
from .services.quick_actions import QuickActionLog
from .services.retention import cleanup_generations, cleanup_idempotency
from .services.suspects import build_suspects
from .services.validation import validate_report
from .services.diagnostics import build_bundle
from .services.episode_groups import (
    OVERRIDE_NS, get_override, group_type_label, observed_tv_units,
    normalize_seasons_map, evaluate_seasons_map, select_episode_group,
    normalize_season_label, is_standalone_season_name, trim_season_overview,
    detect_numbering_conflict,
)


class Envelope(BaseModel):
    success: bool
    message: str
    data: dict[str, Any]


ERROR_MESSAGES = {
    'TARGET_READ_INCOMPLETE': 'Emby 目标读取不完整，请稍后重试或执行全库复查',
    'REPORT_REQUIRED': '请先执行一次全库扫描生成缺口报告',
    'STALE_REPORT': '报告已更新，请刷新页面后重试',
    'SCOPE_CHANGED': '插件设置或扫描范围已变更，请刷新报告或重新扫描',
    'UPSTREAM_UNAVAILABLE': '无法连接 Emby 服务器，请检查网络与服务状态',
    'RATE_LIMITED': 'Emby 或上游接口触发限流，请稍后再试',
    'UPSTREAM_INVALID_PAGE': 'Emby 返回的数据格式异常，请稍后重试',
    'UPSTREAM_INVALID_JSON': 'Emby 返回了无效的 JSON 响应',
    'PLUGIN_DISABLED': '插件当前已禁用，请先在设置中启用',
    'INVALID_TARGET': '目标媒体标识无效',
    'STORAGE_UNAVAILABLE': 'Emby 适配器当前不可用',
    'IDENTITY_CONFLICT': '条目的外部身份（IMDb / TVDB）映射到不同 TMDB ID，请在 Emby 中核对修正',
    'IDENTITY_CONVERSION_FAILED': '外部身份转换 TMDB 失败，请稍后重试或在 Emby 中补全 TMDB ID',
    'STORAGE_RATE_LIMITED': '网盘存储当前处于风控冷却期，请稍后重试',
    'STORAGE_QUERY_FAILED': '查询网盘存储失败，请检查 MoviePilot 存储配置与网络',
    'SYNC_CONFIG_INCOMPLETE': '存储同步配置不完整，请在设置中补全 CMS 地址账号或 STRM 映射模板',
    'CMS_AUTH_FAILED': 'CMS 登录认证失败，请检查 CMS 地址、用户名和密码',
    'CMS_SQL_FAILED': 'CMS 接口执行失败，请检查 CMS 版本与运行状态',
    'CMS_SYNC_TRIGGER_FAILED': '触发 CMS 增量消费失败，请检查 CMS 连接与 Token',
}


def _is_storage_present(row):
    if not isinstance(row, dict):
        return False
    if row.get('storage_state') == 'present':
        return True
    codes = row.get('diagnostic_codes') or ()
    return 'STORAGE_PRESENT_PENDING_SYNC' in codes or 'STORAGE_SYNC_TIMEOUT' in codes


def _storage_sync_state_for_row(row):
    if not _is_storage_present(row):
        return None
    codes = row.get('diagnostic_codes') or ()
    ev = row.get('storage_evidence') or {}
    if 'STORAGE_SYNC_TIMEOUT' in codes or ev.get('sync_status') == 'timeout':
        return 'timeout'
    return 'pending'


def _format_refresh_message(result, *, manual_sync=False):
    patched = int(result.get('patched') or 0)
    found = int(result.get('storage_found') or 0)
    synced = int(result.get('storage_synced') or 0)
    details = result.get('sync_details') or []
    first_err = next((d.get('error') for d in details if isinstance(d, dict) and d.get('error')), None)
    if patched and not found:
        return f'已复核入库并更新 {patched} 项为已拥有'
    if found:
        if first_err:
            return f'已在网盘核实 {found} 项，但触发同步失败：{first_err}'
        if synced:
            mode = details[0].get('mode') if details and isinstance(details[0], dict) else ''
            mode_label = 'CMS 原生补投递' if mode == 'cms_native' else ('本地 STRM 补写' if mode == 'local_strm' else '同步通知')
            prefix = f'Emby 已入库 {patched} 项；另' if patched else ''
            return f'{prefix}已在网盘核实 {found} 项，已通过{mode_label}触发同步入库，稍后将自动复核'
        return f'已在网盘核实 {found} 项存在，已标记为存储已有·待同步入库'
    if manual_sync:
        return 'Emby 与网盘存储均未发现可同步的缺失文件'
    return '暂未在 Emby 中发现新入库副本'


def response(result=None, code='OK', message='', success=True):
    return Envelope(success=success, message=message, data={'code': code, 'request_id': uuid.uuid4().hex,
        'api_version': 1, 'result': result, 'retryable': False, 'details': None})


def guarded(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        started = time.perf_counter()
        try:
            result = fn(*args, **kwargs)
            logger.info(f'[MediaGaps] api={fn.__name__} status=ok elapsed_ms={int((time.perf_counter()-started)*1000)}')
            return result
        except DomainError as exc:
            logger.warning(f'[MediaGaps] api={fn.__name__} status=error code={exc.code} elapsed_ms={int((time.perf_counter()-started)*1000)}')
            if exc.code == 'NOT_FOUND':
                raise HTTPException(404, '未找到记录')
            raw_msg = str(exc)
            msg = ERROR_MESSAGES.get(exc.code, raw_msg) if (not raw_msg or raw_msg == exc.code) else raw_msg
            return response(code=exc.code, message=msg, success=False)
        except HTTPException:
            raise
        except Exception:
            logger.exception(f'[MediaGaps] api={fn.__name__} status=internal elapsed_ms={int((time.perf_counter()-started)*1000)}')
            raise
    return wrapper


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class ScanInput(Input):
    kind: Literal['baseline', 'reconcile', 'poll', 'target_refresh', 'dirty_refresh'] = 'baseline'


class ScanControl(Input):
    control: Literal['pause', 'resume', 'cancel', 'retry_metadata', 'rebuild_report']


class RuleInput(Input):
    kind: Literal['title', 'season', 'unit', 'collection', 'diagnostic']
    target: str = Field(min_length=1, max_length=180)
    reason: str = Field(default='', max_length=500)


class BatchRuleItem(BaseModel):
    model_config = ConfigDict(extra='ignore')
    kind: Literal['title', 'season', 'unit', 'collection', 'diagnostic']
    target: str = Field(min_length=1, max_length=180)
    reason: str = Field(default='', max_length=500)


class BatchRuleInput(BaseModel):
    model_config = ConfigDict(extra='ignore')
    items: list[BatchRuleItem] = Field(min_length=1, max_length=200)


class BatchRuleDeleteInput(BaseModel):
    model_config = ConfigDict(extra='ignore')
    ids: list[str] = Field(min_length=1, max_length=500)


class PresentationBatchInput(BaseModel):
    model_config = ConfigDict(extra='ignore')
    keys: list[str] = Field(min_length=1, max_length=20)


class QuickSubscribeTarget(BaseModel):
    model_config = ConfigDict(extra='ignore')
    key: str | None = Field(default=None, max_length=180)
    media_source: str = Field(default='themoviedb', min_length=1, max_length=64)
    media_type: Literal['movie', 'tv']
    media_id: str | int
    title: str = Field(min_length=1, max_length=300)
    year: int | str | None = None
    season: int | None = None
    episode_group: str | None = Field(default=None, max_length=64)
    best_version: bool = False


class QuickSubscribeInput(BaseModel):
    model_config = ConfigDict(extra='ignore')
    targets: list[QuickSubscribeTarget] = Field(min_length=1, max_length=200)
    intent: Literal['fill_gap', 'upgrade'] = 'fill_gap'
    force: bool = False


class SettingsInput(Input):
    config: dict[str, Any]
    expected_revision: str | None = Field(default=None, max_length=64)


class CleanupInput(Input):
    keep_generations: int = Field(default=5, ge=2, le=10)


class EpisodeGroupOverrideInput(BaseModel):
    model_config = ConfigDict(extra='ignore')
    mode: Literal['auto', 'default', 'group']
    episode_group_id: str | None = Field(default=None, max_length=64)


def actor(user):
    if not user.is_superuser or not user.name:
        raise HTTPException(403, '仅限已登录的超级用户')
    return {'id': str(user.id), 'name': user.name}


def _extract_year(row_or_group):
    if not isinstance(row_or_group, dict):
        return None
    y = row_or_group.get('year')
    if y is None or y == '':
        d = str(row_or_group.get('date') or '')
        if len(d) >= 4 and d[:4].isdigit():
            y = d[:4]
    if y is None or y == '':
        return None
    try:
        return int(str(y)[:4])
    except (TypeError, ValueError):
        return None


def _sub_is_active(sub):
    if not isinstance(sub, dict):
        return False
    state = str(sub.get('state') or '').strip().lower()
    if not state:
        return False
    return is_active_sub(sub) or state in ('n', 'r')


def _compact_sub(sub):
    return {
        'id': sub.get('id'),
        'state': sub.get('state'),
        'best_version': cov_int(sub.get('best_version')) or 0,
        'season': cov_int(sub.get('season')),
        'start_episode': cov_int(sub.get('start_episode')),
        'total_episode': cov_int(sub.get('total_episode')),
        'episode_group': sub.get('episode_group'),
        'type': sub.get('type'),
        'media_id': str(sub.get('media_id') or ''),
    }


RULE_KIND_LABELS = {
    'collection': '合集/电影',
    'season': '整季',
    'unit': '单项/单集',
    'title': '整部作品',
    'diagnostic': '诊断类型',
}


class API:
    def __init__(self, plugin):
        self.plugin = plugin
        self._runtime_token = getattr(plugin, '_runtime_token', None)
        self._persisted_catalog_checked = False
        self._presentation_lock = Lock()

    def _is_current(self):
        return self._runtime_token is getattr(self.plugin, '_runtime_token', None)

    @property
    def store(self):
        if not self.plugin.store:
            raise DomainError('STORAGE_UNAVAILABLE')
        return self.plugin.store

    def routes(self):
        declarations = [
            ('GET', 'health', self.health),
            ('GET', 'capabilities', self.capabilities),
            ('GET', 'settings', self.settings),
            ('PUT', 'settings', self.settings_update),
            ('POST', 'settings', self.settings_update),
            ('GET', 'servers', self.servers),
            ('GET', 'libraries', self.libraries),
            ('GET', 'libraries/available', self.available_libraries),
            ('GET', 'reports/summary', self.report_summary),
            ('GET', 'reports/catalog', self.report_catalog),
            ('GET', 'reports/presentation', self.presentation_index),
            ('GET', 'reports/presentation/{key}', self.presentation_group),
            ('POST', 'reports/presentation/batch', self.presentation_batch),
            ('GET', 'reports/groups', self.groups),
            ('GET', 'reports/validation', self.report_validation),
            ('GET', 'reports/groups/{key}', self.group),
            ('POST', 'groups/{key}/refresh', self.refresh_group),
            ('POST', 'groups/{key}/storage-sync', self.storage_sync_group),
            ('GET', 'units/{key}/evidence', self.evidence),
            ('GET', 'units/{key}/versions', self.versions),
            ('POST', 'units/{key}/refresh', self.refresh_unit),
            ('POST', 'units/{key}/storage-sync', self.storage_sync_unit),
            ('POST', 'scans', self.scan),
            ('GET', 'scans', self.scans),
            ('GET', 'scans/{record_id}', self.scan_get),
            ('POST', 'scans/{record_id}/controls', self.scan_control),
            ('POST', 'quick-subscribe', self.quick_subscribe),
            ('GET', 'quick-actions', self.quick_actions),
            ('GET', 'quick-actions/{record_id}', self.quick_action),
            ('GET', 'ignore-rules', self.rules),
            ('POST', 'ignore-rules', self.rule_add),
            ('POST', 'ignore-rules/batch', self.rule_add_batch),
            ('POST', 'ignore-rules/batch-delete', self.rule_delete_batch),
            ('DELETE', 'ignore-rules/{record_id}', self.rule_delete),
            ('GET', 'tv/{media_id}/episode-groups', self.tv_episode_groups),
            ('PUT', 'tv/{media_id}/episode-group', self.tv_episode_group_set),
            ('POST', 'tv/{media_id}/episode-group', self.tv_episode_group_set),
            ('GET', 'episode-group-overrides', self.episode_group_overrides),
            ('DELETE', 'episode-group-overrides/{media_id}', self.episode_group_override_delete),
            ('GET', 'subscriptions', self.subscriptions),
            ('GET', 'diagnostics', self.diagnostics),
            ('GET', 'diagnostics/suspects', self.suspects),
            ('POST', 'cache/cleanup', self.cache_cleanup),
            ('GET', 'metadata/progress', self.metadata_progress),
            ('GET', 'diagnostics/bundle', self.diagnostics_bundle),
        ]
        return [{'path': '/v1/' + p, 'methods': [m], 'endpoint': fn, 'auth': 'bear',
                 'response_model': Envelope, 'summary': 'MediaGaps ' + p} for m, p, fn in declarations]

    @guarded
    def health(self, user=Depends(get_current_active_superuser)):
        actor(user)
        if hasattr(self.plugin, 'ensure_scheduled'):
            self.plugin.ensure_scheduled()
        cache = getattr(getattr(self.plugin, 'scanner', None), 'cache', None)
        state = self.store.get('state', 'poll_state', {}) or {}
        active = self.store.get('state', 'active')
        return response({
            'version': self.plugin.plugin_version,
            'mode': '轮询与增量更新已配置',
            'enabled': self.plugin.get_state(),
            'host_fingerprint': self.plugin.fingerprint,
            'startup_error': self.plugin.startup_error,
            'report': active,
            'poll_state': state,
            'cache': cache.cached_stats(30) if cache else {'total': 0, 'expired': 0},
            'scope': {
                'scope_id': self.plugin.context.get('scope_id'),
                'scope_revision': self.plugin.context.get('scope_revision'),
                'policy_revision': self.plugin.context.get('policy_revision'),
                'ignore_revision': self.plugin.context.get('ignore_revision'),
            },
            'release_stage': 'MoviePilot V3 插件市场版',
        })

    @guarded
    def capabilities(self, user=Depends(get_current_active_superuser)):
        actor(user)
        return response(self.plugin.capabilities())

    @guarded
    def settings(self, user=Depends(get_current_active_superuser)):
        actor(user)
        return response({'config': self.plugin.config, 'revision': digest(self.plugin.config)})

    @guarded
    def settings_update(self, body: SettingsInput, user=Depends(get_current_active_superuser)):
        actor(user)
        current = digest(self.plugin.config)
        if body.expected_revision and body.expected_revision != current:
            raise DomainError('STALE_SETTINGS')
        config = validate_config(body.config)
        if not self.plugin.update_config(config):
            raise DomainError('SETTINGS_SAVE_FAILED')
        self.plugin.init_plugin(config)
        if self.plugin.startup_error:
            raise DomainError('SETTINGS_RELOAD_FAILED', str(self.plugin.startup_error))
        return response({'config': self.plugin.config, 'revision': digest(self.plugin.config)},
                        'OK', '设置已保存并重新加载')

    @guarded
    def servers(self, user=Depends(get_current_active_superuser)):
        actor(user)
        items = []
        error_code = None
        try:
            if hasattr(self.plugin, 'list_emby_servers'):
                items = list(self.plugin.list_emby_servers() or [])
            else:
                from .adapters.host import list_emby_servers
                items = list_emby_servers()
        except Exception as exc:
            error_code = getattr(exc, 'code', type(exc).__name__)
        return response({
            'servers': items,
            'selected': self.plugin.config.get('emby_server', ''),
            'error': error_code,
        })

    @guarded
    def libraries(self, user=Depends(get_current_active_superuser)):
        actor(user)
        return response((self.store.get('state', 'active') or {}).get('libraries', []))

    @guarded
    def available_libraries(self, user=Depends(get_current_active_superuser)):
        actor(user)
        excluded = set(self.plugin.config.get('excluded_libraries') or [])
        factory = getattr(getattr(self.plugin, 'scanner', None), 'emby_factory', None)
        if factory is None:
            from .adapters.host import EmbyReadAdapter
            factory = lambda: EmbyReadAdapter(
                server_name=self.plugin.config.get('emby_server', ''),
                excluded_library_ids=excluded,
            )
        client = factory()
        rows = client.all_libraries() if hasattr(client, 'all_libraries') else client.libraries()
        return response([dict(row, excluded=row['id'] in excluded) for row in rows])

    def _invalidate_catalog(self):
        if hasattr(self.plugin, 'invalidate_catalog_cache'):
            self.plugin.invalidate_catalog_cache()
        else:
            self.plugin._summary_cache = None
            self.plugin._catalog_cache = None
            self.plugin._raw_groups_cache = None

    def _invalidate_ignore_caches(self):
        if hasattr(self.plugin, 'bump_ignore_revision'):
            self.plugin.bump_ignore_revision()
        elif isinstance(getattr(self.plugin, 'context', None), dict):
            self.plugin.context['ignore_revision'] = int(self.plugin.context.get('ignore_revision', 1)) + 1
        self._invalidate_catalog()

    def _prepare_groups(self, groups, active):
        compiled = compile_rules(self.store.list_all('rules'))
        group_rule_targets = compiled.collection | compiled.season
        for group in groups:
            group_ignored = group['key'] in group_rule_targets
            for row in group['rows']:
                row.setdefault('covered', False)
                row['ignored'] = group_ignored or compiled.is_row_ignored(row, group['key'])
                row['diagnostic_ignored'] = compiled.ignored_diagnostics(row)
        coverage = getattr(self.plugin, 'coverage', None)
        coverage_info = coverage.overlay(groups, self.plugin.config.get('mp_overlay_ttl_seconds', 60)) if coverage else None
        inventory_ok = bool(active.get('coverage') == 'complete')
        partial_report = bool(active.get('partial'))
        for group in groups:
            group_meta_ok = not partial_report and not bool(group.get('metadata_stale'))
            group['summary'] = summary(group['rows'], group_meta_ok, inventory_ok)
        return coverage_info

    def _groups(self):
        active = self.store.get('state', 'active')
        if not active:
            return None, [], None
        gen = active['generation']
        rev = int(active.get('catalog_revision', 0))
        cached = getattr(self.plugin, '_raw_groups_cache', None)
        if cached and cached[0] == (gen, rev):
            raw_groups = cached[1]
        else:
            raw_groups = self.store.list_all('groups:' + gen)
            self.plugin._raw_groups_cache = ((gen, rev), raw_groups)
        groups = [dict(g, rows=[dict(r) for r in g.get('rows', [])]) for g in raw_groups]
        coverage_info = self._prepare_groups(groups, active)
        return active, groups, coverage_info

    @guarded
    def report_catalog(self, etag: str | None = Query(default=None),
                       if_none_match: str | None = Header(default=None, alias='If-None-Match'),
                       user=Depends(get_current_active_superuser)):
        actor(user)
        if hasattr(self.plugin, 'ensure_scheduled'):
            self.plugin.ensure_scheduled()
        # Support both direct calls (in tests/benchmarks) and FastAPI Query/Header injection.
        client_etag = etag if isinstance(etag, str) and etag else (
            if_none_match if isinstance(if_none_match, str) and if_none_match else None
        )
        if client_etag:
            client_etag = client_etag.strip().strip('"')
        result = self._catalog_result(client_etag=client_etag)
        if result.get('unchanged'):
            return response(result)
        return response(dict(result, presentation_version=2))

    @guarded
    def presentation_index(self, user=Depends(get_current_active_superuser)):
        actor(user)
        return response(self.plugin.scanner.cache.presentation_index())

    def _prepare_presentation_lookup(self, key, active):
        if not re.fullmatch(r'(?:movie|collection):[1-9][0-9]{0,11}|tv:[1-9][0-9]{0,11}:[0-9]{1,5}', key):
            return None
        if not active.get('generation') or not self.store.get('groups:' + active['generation'], key):
            return None
        kind, media_id = key.split(':')[:2]
        cache_key = key if kind == 'collection' else f'title:themoviedb:{kind}:{media_id}'
        return kind, media_id, cache_key

    @staticmethod
    def _presentation_from_cache(cache, cache_key):
        record = cache.get_record(cache_key) or {}
        if cache.current_projection(cache_key, record) and record.get('expires_at', 0) > cache.clock():
            return cache.presentation(cache_key, record['value'])
        return None

    @staticmethod
    def _fetch_presentation_upstream(scanner, kind, media_id):
        adapter = scanner.metadata_factory()
        data = adapter.collection(media_id) if kind == 'collection' else adapter.title(kind, media_id)
        if kind != 'collection' and (str(data.get('id')) != media_id or
                (kind == 'tv' and not isinstance(data.get('seasons'), list))):
            raise DomainError('METADATA_PENDING')
        return data

    def _resolve_presentation_key(self, key, active):
        spec = self._prepare_presentation_lookup(key, active)
        if spec is None:
            return None
        kind, media_id, cache_key = spec
        scanner = self.plugin.scanner
        cache = scanner.cache
        with self._presentation_lock:
            cached = self._presentation_from_cache(cache, cache_key)
            if cached is not None:
                return cached
        data = self._fetch_presentation_upstream(scanner, kind, media_id)
        with self._presentation_lock:
            cached = self._presentation_from_cache(cache, cache_key)
            if cached is not None:
                return cached
            if self._is_current():
                cache.put(cache_key, data, 7 * 86400)
            return cache.presentation(cache_key, data)

    @guarded
    def presentation_group(self, key: str, user=Depends(get_current_active_superuser)):
        actor(user)
        active = self.store.get('state', 'active') or {}
        result = self._resolve_presentation_key(key, active)
        if result is None:
            raise DomainError('NOT_FOUND')
        return response(result)

    @guarded
    def presentation_batch(self, body: PresentationBatchInput, user=Depends(get_current_active_superuser)):
        """Resolve up to 20 group presentation entries in one call to prevent per-card UI churn."""
        actor(user)
        active = self.store.get('state', 'active') or {}
        if not active.get('generation'):
            return response({})
        scanner = self.plugin.scanner
        cache = scanner.cache
        merged = {}
        miss_by_cache_key = {}
        for key in dict.fromkeys(body.keys):
            spec = self._prepare_presentation_lookup(key, active)
            if spec is None:
                continue
            kind, media_id, cache_key = spec
            with self._presentation_lock:
                cached = self._presentation_from_cache(cache, cache_key)
            if cached is not None:
                merged.update(cached)
            elif cache_key not in miss_by_cache_key:
                miss_by_cache_key[cache_key] = (kind, media_id)

        if not miss_by_cache_key:
            return response(merged)

        fetched = []
        if len(miss_by_cache_key) == 1:
            cache_key, (kind, media_id) = next(iter(miss_by_cache_key.items()))
            try:
                fetched.append((cache_key, self._fetch_presentation_upstream(scanner, kind, media_id)))
            except Exception:
                pass
        else:
            concurrency = max(1, min(4, int((getattr(self.plugin, 'config', None) or {}).get('tmdb_concurrency', 2))))
            workers = min(len(miss_by_cache_key), concurrency)

            def _fetch_one(item):
                c_key, (k, mid) = item
                try:
                    return c_key, self._fetch_presentation_upstream(scanner, k, mid)
                except Exception:
                    return c_key, None

            with ThreadPoolExecutor(max_workers=workers) as pool:
                for c_key, data in pool.map(_fetch_one, miss_by_cache_key.items()):
                    if data is not None:
                        fetched.append((c_key, data))

        if fetched:
            with self._presentation_lock:
                for cache_key, data in fetched:
                    cached = self._presentation_from_cache(cache, cache_key)
                    if cached is not None:
                        merged.update(cached)
                    else:
                        if self._is_current():
                            cache.put(cache_key, data, 7 * 86400)
                        merged.update(cache.presentation(cache_key, data))
        return response(merged)

    def warm_catalog(self):
        """Internal scheduler hook; no external reads on the catalog path."""
        if self._is_current():
            return self._catalog_result()
        return None

    def _catalog_result(self, client_etag=None):
        started = time.perf_counter()
        scope_id = self.plugin.context.get('scope_id')
        active = self.store.get('state', 'active')
        if not active:
            return {'scope_id': scope_id, 'generation': None, 'report': None, 'summary': {}, 'items': [], 'libraries': [], 'coverage': None, 'etag': None}
        coverage = getattr(self.plugin, 'coverage', None)
        ttl = self.plugin.config.get('mp_overlay_ttl_seconds', 60)
        if coverage:
            coverage._load(ttl)
        catalog_rev = int(active.get('catalog_revision', 0))
        key = ('catalog-v10', scope_id, active.get('generation'),
               catalog_rev, self.plugin.context.get('ignore_revision'), getattr(coverage, 'revision', None))
        etag = digest(list(key))[:24]
        if client_etag and client_etag == etag:
            return {
                'unchanged': True, 'scope_id': scope_id, 'etag': etag, 'generation': active.get('generation'),
                'coverage': coverage.info(ttl) if coverage else None,
            }
        cached = getattr(self.plugin, '_catalog_cache', None)
        source = 'memory'
        if not cached and not self._persisted_catalog_checked:
            self._persisted_catalog_checked = True
            persisted = self.store.get('state', 'catalog_snapshot', {}) or {}
            if persisted.get('key') == list(key) and persisted.get('schema') == 3:
                cached = (key, persisted['result'])
                self.plugin._catalog_cache = cached
                source = 'persisted'
        if cached and cached[0] == key:
            result = dict(cached[1], scope_id=scope_id)
            result['etag'] = etag
            result['coverage'] = coverage.info(ttl) if coverage else result.get('coverage')
            result['cache'] = dict(result.get('cache') or {}, source=source, stale=False)
            logger.info(f'[MediaGaps] catalog source={source} items={len(result.get("items") or [])} elapsed_ms={int((time.perf_counter()-started)*1000)}')
            return result
        build_started = time.perf_counter()
        result = self._build_catalog()
        result['etag'] = etag
        build_ms = int((time.perf_counter() - build_started) * 1000)
        serialize_started = time.perf_counter()
        payload_bytes = len(json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
        serialize_ms = int((time.perf_counter() - serialize_started) * 1000)
        result['cache'] = {'source': 'rebuilt', 'built_at': utcnow(), 'build_ms': build_ms,
                           'payload_bytes': payload_bytes, 'stale': False}
        latest = self.store.get('state', 'active') or {}
        if (self._is_current() and latest.get('generation') == result.get('generation') == key[2]
                and int(latest.get('catalog_revision', 0)) == catalog_rev):
            self.plugin._catalog_cache = (key, result)
            with self.store.transaction() as tx:
                if self._is_current():
                    tx.put('state', 'catalog_snapshot', {'schema': 3, 'key': list(key), 'result': result})
        logger.info(f'[MediaGaps] catalog source=rebuilt items={len(result.get("items") or [])} build_ms={build_ms} serialize_ms={serialize_ms} payload_bytes={payload_bytes} elapsed_ms={int((time.perf_counter()-started)*1000)}')
        return result

    def _build_catalog(self):
        coverage = getattr(self.plugin, 'coverage', None)
        active, groups, coverage_info = self._groups()
        overall_summary = summary(
            [r for g in groups if not g.get('historical') for r in g.get('rows', [])],
            bool(active and active.get('metadata_complete')),
            bool(active and active.get('coverage') == 'complete'),
        )
        raw_subs = getattr(coverage, '_rows', None) or []
        all_sub_index = subscription_index(raw_subs)
        active_subs = [s for s in raw_subs if _sub_is_active(s)]
        sub_index = subscription_index(active_subs)
        eg_overrides = {
            str(rec.get('media_id')): rec
            for rec in self.store.list_all(OVERRIDE_NS)
            if isinstance(rec, dict) and rec.get('media_id') and rec.get('mode') in ('default', 'group')
        }
        # Pre-compute TV season-system numbering conflicts & cached season metadata without upstream I/O.
        inv_gen = active.get('inventory_generation') or active.get('generation')
        server_ver = (active.get('server') or {}).get('version')
        multi_ep_limit = self.plugin.config.get('multi_episode_limit', 100)
        tv_expected_by_mid = {}
        tv_gaps_by_mid = {}
        tv_partial_gaps_by_mid = {}
        tv_active_eg_by_mid = {}
        for grp in groups:
            if grp.get('historical') or not grp['key'].startswith('tv:'):
                continue
            rows_g = grp.get('rows') or []
            mid_g = str((rows_g[0].get('media_id') if rows_g else None) or grp['key'].split(':')[1])
            s_num = grp.get('season')
            if type(s_num) is int and s_num >= 1:
                tv_expected_by_mid.setdefault(mid_g, {})[s_num] = {
                    r['episode'] for r in rows_g if type(r.get('episode')) is int and r['episode'] >= 1
                }
                gs = grp.get('summary') or {}
                if (gs.get('missing') or 0) + (gs.get('unverified') or 0) > 0:
                    tv_gaps_by_mid.setdefault(mid_g, set()).add(s_num)
                    if (gs.get('owned') or 0) > 0:
                        tv_partial_gaps_by_mid.setdefault(mid_g, set()).add(s_num)
            if isinstance(grp.get('episode_group'), dict) and grp['episode_group'].get('id'):
                tv_active_eg_by_mid.setdefault(mid_g, str(grp['episode_group']['id']))

        tv_conflicts = {}
        if inv_gen and tv_expected_by_mid:
            title_items_by_mid = {}
            if hasattr(self.store, 'records_with_prefixes'):
                for tk, doc in self.store.records_with_prefixes('title_items:' + inv_gen, ('themoviedb:tv:',)):
                    parts_tk = str(tk).split(':')
                    if len(parts_tk) >= 3:
                        title_items_by_mid[parts_tk[-1]] = (doc or {}).get('items') or ()
            for mid_g, exp_map in tv_expected_by_mid.items():
                if mid_g in title_items_by_mid:
                    t_items = title_items_by_mid[mid_g]
                elif not hasattr(self.store, 'records_with_prefixes'):
                    doc = self.store.get('title_items:' + inv_gen, f'themoviedb:tv:{mid_g}', {'items': []}) or {}
                    t_items = doc.get('items') or ()
                else:
                    t_items = ()
                if not t_items:
                    continue
                obs_units = observed_tv_units(t_items, emby_version=server_ver, multi_episode_limit=multi_ep_limit)
                if not obs_units:
                    continue
                obs_by_s = {}
                for s_n, ep_n in obs_units:
                    obs_by_s.setdefault(s_n, set()).add(ep_n)
                eg_rec = self.store.get('cache:metadata', f'episode_groups:{mid_g}')
                eg_list = (eg_rec or {}).get('value') if isinstance(eg_rec, dict) else None
                conflict = detect_numbering_conflict(
                    obs_by_s, exp_map,
                    tv_gaps_by_mid.get(mid_g, set()),
                    tv_partial_gaps_by_mid.get(mid_g, set()),
                    eg_list=eg_list if isinstance(eg_list, list) else None,
                    active_eg_id=tv_active_eg_by_mid.get(mid_g),
                )
                if conflict:
                    tv_conflicts[mid_g] = conflict

        title_meta_cache = {}

        def _cached_season_meta(mid_s, s_num, series_title, orig_title):
            if mid_s not in title_meta_cache:
                rec = self.store.get('cache:metadata', f'title:themoviedb:tv:{mid_s}')
                val = (rec or {}).get('value') if isinstance(rec, dict) else None
                s_map = {}
                if isinstance(val, dict) and isinstance(val.get('seasons'), list):
                    for sea in val['seasons']:
                        if isinstance(sea, dict) and type(sea.get('season_number')) is int:
                            s_map[sea['season_number']] = sea
                title_meta_cache[mid_s] = s_map
            sea = title_meta_cache[mid_s].get(s_num) if type(s_num) is int else None
            raw_name = sea.get('name') if isinstance(sea, dict) else None
            raw_overview = sea.get('overview') if isinstance(sea, dict) else None
            if not raw_name and not raw_overview and type(s_num) is int:
                s_rec = self.store.get('cache:metadata', f'season:{mid_s}:{s_num}')
                s_val = (s_rec or {}).get('value') if isinstance(s_rec, dict) else None
                if isinstance(s_val, dict):
                    raw_name = s_val.get('name')
                    raw_overview = s_val.get('overview')
            return (
                normalize_season_label(raw_name, s_num, series_title, orig_title),
                trim_season_overview(raw_overview),
            )

        catalog_items = []
        for group in groups:
            rows = group.get('rows') or []
            first_row = rows[0] if rows else {}
            is_tv = group['key'].startswith('tv:') or first_row.get('media_type') == 'tv'
            media_type = 'tv' if is_tv else 'movie'
            media_source = first_row.get('media_source') or 'themoviedb'
            if is_tv:
                group_media_id = str(first_row.get('media_id') or (group['key'].split(':')[1] if ':' in group['key'] else ''))
            else:
                group_media_id = str(first_row.get('media_id') or (group['key'].split(':', 1)[1] if ':' in group['key'] else ''))
            group_year = _extract_year(group)
            if group_year is None:
                group_year = _extract_year(first_row)
            season = group.get('season') if group.get('season') is not None else (first_row.get('season') if is_tv else None)
            if is_tv:
                matched_subs = sub_index.get((normal_source(media_source), 'tv', group_media_id, cov_int(season)), [])
                detail_subs = all_sub_index.get((normal_source(media_source), 'tv', group_media_id, cov_int(season)), [])
            else:
                matched_subs = [sub for row in rows for sub in sub_index.get(subscription_key(row), [])]
                detail_subs = [sub for row in rows for sub in all_sub_index.get(subscription_key(row), [])]
            matched_subscription_ids = list(dict.fromkeys(
                sub['id'] for sub in matched_subs if sub.get('id') is not None
            ))
            seen_sub_ids = set()
            compact_subs = []
            for sub in detail_subs:
                sid = sub.get('id')
                key_sub = sid if sid is not None else id(sub)
                if key_sub in seen_sub_ids:
                    continue
                seen_sub_ids.add(key_sub)
                compact_subs.append(_compact_sub(sub))

            group_eg = group.get('episode_group') if isinstance(group.get('episode_group'), dict) else None
            group_eg_id = str(group_eg['id']) if group_eg and group_eg.get('id') else None
            series_override = eg_overrides.get(group_media_id) if is_tv else None

            def _row_covered(r, _matched=matched_subs, _is_tv=is_tv, _eg_id=group_eg_id):
                if r.get('covered'):
                    return True
                if r.get('inventory_state') in ('missing', 'unverified'):
                    if not _is_tv or r.get('media_type') == 'movie':
                        return bool(sub_index.get(subscription_key(r), []))
                    return any(_episode_covered(r.get('episode'), sub, expected_group=_eg_id) for sub in _matched)
                return False

            missing_or_unverified_rows = [
                r for r in rows
                if not r.get('ignored')
                and r.get('eligibility') == 'eligible'
                and r.get('inventory_state') in ('missing', 'unverified')
                and not _is_storage_present(r)
            ]
            storage_pending_rows = [
                r for r in rows
                if not r.get('ignored')
                and r.get('eligibility') == 'eligible'
                and _is_storage_present(r)
            ]
            storage_sync_state = (
                'timeout' if any(_storage_sync_state_for_row(r) == 'timeout' for r in storage_pending_rows)
                else ('pending' if storage_pending_rows else None)
            )
            future_uncovered_rows = [
                r for r in rows
                if not r.get('ignored')
                and r.get('eligibility') == 'future'
                and r.get('inventory_state') != 'owned'
                and not _row_covered(r)
            ]
            group_covered = bool(
                missing_or_unverified_rows
                and all(_row_covered(r) for r in missing_or_unverified_rows)
            )
            if is_tv:
                tv_target = {
                    'key': group['key'],
                    'media_source': media_source,
                    'media_type': 'tv',
                    'media_id': group_media_id,
                    'title': group.get('title') or first_row.get('title') or '',
                    'year': first_row.get('year') if first_row.get('year') is not None else group_year,
                    'season': season,
                    **({'episode_group': group_eg_id} if group_eg_id else {}),
                }
                actionable_targets = [tv_target] if missing_or_unverified_rows and not group_covered else []
                future_actionable_targets = [tv_target] if future_uncovered_rows else []
            else:
                actionable_targets = [
                    {
                        'key': r['key'],
                        'media_source': r.get('media_source') or 'themoviedb',
                        'media_type': 'movie',
                        'media_id': str(r.get('media_id') or ''),
                        'title': r.get('title') or group.get('title') or '',
                        'year': r.get('year') if r.get('year') is not None else _extract_year(r),
                        'season': None,
                    }
                    for r in rows
                    if not r.get('ignored')
                    and r.get('eligibility') == 'eligible'
                    and r.get('inventory_state') in ('missing', 'unverified')
                    and not _is_storage_present(r)
                    and not _row_covered(r)
                ]
                future_actionable_targets = [
                    {
                        'key': r['key'],
                        'media_source': r.get('media_source') or 'themoviedb',
                        'media_type': 'movie',
                        'media_id': str(r.get('media_id') or ''),
                        'title': r.get('title') or group.get('title') or '',
                        'year': r.get('year') if r.get('year') is not None else _extract_year(r),
                        'season': None,
                    }
                    for r in future_uncovered_rows
                ]
            # Collect Emby library IDs from group metadata and row evidence refs.
            lib_ids = set(group.get('library_ids') or [])
            for r in rows:
                for ref in r.get('evidence_refs') or ():
                    lib_ids.update(ref.get('library_ids') or [])
            item_title = group.get('title') or group['key']
            item_orig = group.get('original_title') or first_row.get('original_title')
            season_name = None
            season_overview = None
            season_name_standalone = False
            if is_tv and type(season) is int and season >= 1:
                season_name = normalize_season_label(group.get('season_name'), season, item_title, item_orig)
                season_overview = trim_season_overview(group.get('season_overview'))
                if not season_name or not season_overview:
                    fb_name, fb_overview = _cached_season_meta(group_media_id, season, item_title, item_orig)
                    season_name = season_name or fb_name
                    season_overview = season_overview or fb_overview
                if season_name:
                    season_name_standalone = is_standalone_season_name(season_name, item_title, item_orig)
            numbering_conflict = tv_conflicts.get(group_media_id) if is_tv else None
            catalog_items.append({
                'key': group['key'],
                'media_source': media_source,
                'media_type': media_type,
                'media_id': group_media_id,
                'title': item_title,
                'original_title': item_orig,
                'year': first_row.get('series_year', group_year) if is_tv else group_year,
                'vote_average': first_row.get('vote_average') if is_tv else None,
                'vote_count': first_row.get('vote_count') if is_tv else None,
                'poster': group.get('poster'),
                'season': season,
                **({'season_name': season_name} if season_name else {}),
                **({'season_overview': season_overview} if season_overview else {}),
                **({'season_name_standalone': True} if season_name_standalone else {}),
                **({'numbering_conflict': numbering_conflict} if numbering_conflict else {}),
                **({'episode_group': group_eg} if group_eg else {}),
                **({'episode_group_override': {
                    'mode': series_override['mode'],
                    'episode_group_id': series_override.get('episode_group_id'),
                    'episode_group_name': series_override.get('episode_group_name', ''),
                }} if series_override else {}),
                'library_ids': sorted(lib_ids),
                'historical': bool(group.get('historical')),
                'ignored': all(r.get('ignored') for r in rows) if rows else False,
                'metadata_stale': bool(group.get('metadata_stale')),
                'summary': group['summary'],
                'covered': group_covered,
                'subscription_ids': matched_subscription_ids,
                'subscriptions': compact_subs,
                'missing_episodes': [
                    r['episode'] for r in rows
                    if r.get('episode') is not None
                    and not r.get('ignored')
                    and r.get('eligibility') == 'eligible'
                    and r.get('inventory_state') == 'missing'
                ],
                'unverified_episodes': [
                    r['episode'] for r in rows
                    if r.get('episode') is not None
                    and not r.get('ignored')
                    and r.get('eligibility') == 'eligible'
                    and r.get('inventory_state') == 'unverified'
                    and not _is_storage_present(r)
                ],
                'storage_pending_count': len(storage_pending_rows),
                'storage_pending_episodes': [
                    r['episode'] for r in storage_pending_rows
                    if r.get('episode') is not None
                ],
                'storage_sync_state': storage_sync_state,
                'future_episodes': [
                    r['episode'] for r in rows
                    if r.get('episode') is not None
                    and not r.get('ignored')
                    and r.get('eligibility') == 'future'
                ],
                'movies': [
                    {
                        'key': r['key'],
                        'media_source': r.get('media_source') or 'themoviedb',
                        'media_type': 'movie',
                        'media_id': str(r.get('media_id') or ''),
                        'title': r.get('title') or '',
                        'original_title': r.get('original_title'),
                        'year': r.get('year') if r.get('year') is not None else _extract_year(r),
                        'date': r.get('date'),
                        'vote_average': r.get('vote_average'), 'vote_count': r.get('vote_count'),
                        'poster': r.get('poster') or (group.get('poster') if group['key'].startswith('movie:') else None),
                        'library_ids': sorted({lid for ref in (r.get('evidence_refs') or ()) for lid in (ref.get('library_ids') or ())}),
                        'inventory_state': r.get('inventory_state'),
                        'storage_state': 'present' if _is_storage_present(r) else None,
                        'storage_sync_state': _storage_sync_state_for_row(r),
                        'storage_evidence': (
                            {k: v for k, v in (r.get('storage_evidence') or {}).items()
                             if k in ('storage', 'path', 'name', 'size', 'sync_status', 'observed_at')}
                            if _is_storage_present(r) and isinstance(r.get('storage_evidence'), dict) else None
                        ),
                        'eligibility': r.get('eligibility'),
                        'ignored': bool(r.get('ignored')),
                        'covered': _row_covered(r),
                        'subscription_ids': list(dict.fromkeys(
                            sub['id'] for sub in sub_index.get(subscription_key(r), []) if sub.get('id') is not None
                        )),
                        'subscriptions': [_compact_sub(sub) for sub in all_sub_index.get(subscription_key(r), [])],
                    }
                    for r in rows if r.get('media_type') == 'movie'
                ],
                'actionable_targets': actionable_targets,
                'future_actionable_targets': future_actionable_targets,
            })
        return {
            'scope_id': self.plugin.context.get('scope_id'),
            'generation': active['generation'],
            'report': active,
            'libraries': active.get('libraries') or [],
            'summary': overall_summary,
            'items': catalog_items,
            'coverage': coverage_info,
        }

    @guarded
    def report_summary(self, user=Depends(get_current_active_superuser)):
        actor(user)
        active = self.store.get('state', 'active')
        coverage = getattr(self.plugin, 'coverage', None)
        key = (active.get('generation') if active else None,
               int(active.get('catalog_revision', 0)) if active else 0,
               self.plugin.context.get('ignore_revision'),
               getattr(coverage, 'revision', None), getattr(coverage, '_error', None))
        cached = getattr(self.plugin, '_summary_cache', None)
        if cached and cached[0] == key:
            return response(cached[1])
        active, groups, coverage_info = self._groups()
        result = {'report': active,
                  'summary': summary([r for g in groups if not g['historical'] for r in g['rows']],
                                     bool(active and active['metadata_complete']),
                                     bool(active and active['coverage'] == 'complete')),
                  'coverage': coverage_info}
        self.plugin._summary_cache = (key, result)
        return response(result)

    @guarded
    def report_validation(self, user=Depends(get_current_active_superuser)):
        actor(user)
        return response(validate_report(self.store, self.plugin.config.get('subscription_enabled')))

    @guarded
    def groups(self, generation: str | None = None, offset: int = Query(0, ge=0),
               limit: int = Query(50, ge=1, le=100), user=Depends(get_current_active_superuser)):
        actor(user)
        active = self.store.get('state', 'active')
        if not active:
            return response({'generation': None, 'items': [], 'next_offset': None, 'coverage': None})
        if generation and generation != active['generation']:
            raise DomainError('STALE_CURSOR')
        page = self.store.list('groups:' + active['generation'], limit + 1, offset)
        coverage = self._prepare_groups(page, active)
        for group in page:
            group.pop('rows', None)
        return response({'generation': active['generation'], 'items': page[:limit],
                         'next_offset': offset + limit if len(page) > limit else None, 'coverage': coverage})

    @guarded
    def group(self, key: str, user=Depends(get_current_active_superuser)):
        actor(user)
        active = self.store.get('state', 'active')
        group = self.store.get('groups:' + active['generation'], key) if active else None
        if not group:
            raise DomainError('NOT_FOUND')
        coverage = self._prepare_groups([group], active)
        return response(dict(group, coverage=coverage))

    @guarded
    def refresh_group(self, key: str, user=Depends(get_current_active_superuser)):
        actor(user)
        result = self.plugin.target_refresh.refresh_group(key)
        if result.get('patched') or result.get('storage_changed'):
            self._invalidate_catalog()
        return response(result, 'OK', _format_refresh_message(result))

    @guarded
    def storage_sync_group(self, key: str, user=Depends(get_current_active_superuser)):
        actor(user)
        result = self.plugin.target_refresh.refresh_group(key, verify_storage=True, force_sync=True)
        if result.get('patched') or result.get('storage_changed'):
            self._invalidate_catalog()
        return response(result, 'OK', _format_refresh_message(result, manual_sync=True))

    def _find_unit_row(self, key: str):
        active = self.store.get('state', 'active')
        if not active or not active.get('generation'):
            raise DomainError('NOT_FOUND')
        gen = active['generation']
        ns = 'groups:' + gen
        tv_match = re.fullmatch(r'[^:]+:tv:([1-9][0-9]*):([0-9]+):[1-9][0-9]*', key)
        if tv_match:
            group = self.store.get(ns, f'tv:{tv_match.group(1)}:{tv_match.group(2)}')
            if group:
                self._prepare_groups([group], active)
                row = next((r for r in group.get('rows', []) if r.get('key') == key), None)
                if row:
                    return row
        movie_match = re.fullmatch(r'[^:]+:movie:([1-9][0-9]*)', key)
        if movie_match:
            single = self.store.get(ns, f'movie:{movie_match.group(1)}')
            candidates = [single] if single else []
            if not candidates and hasattr(self.store, 'records_with_prefixes'):
                for _, grp in self.store.records_with_prefixes(ns, ('collection:',)):
                    if any(r.get('key') == key for r in (grp.get('rows') or ())):
                        candidates.append(grp)
                        break
            for group in candidates:
                self._prepare_groups([group], active)
                row = next((r for r in group.get('rows', []) if r.get('key') == key), None)
                if row:
                    return row
        _, groups, _ = self._groups()
        for group in groups:
            for row in group.get('rows', []):
                if row.get('key') == key:
                    return row
        raise DomainError('NOT_FOUND')

    @guarded
    def evidence(self, key: str, user=Depends(get_current_active_superuser)):
        actor(user)
        return response(self._find_unit_row(key))

    @guarded
    def versions(self, key: str, user=Depends(get_current_active_superuser)):
        actor(user)
        row = self._find_unit_row(key)
        adapter = getattr(getattr(self.plugin, 'scanner', None), 'emby_factory', None)
        if adapter is None:
            raise DomainError('STORAGE_UNAVAILABLE')
        client = adapter()
        versions = []
        for ref in row.get('evidence_refs', [])[:20]:
            item_id = ref.get('item_id')
            if item_id is None:
                continue
            for source in client.media_sources(item_id):
                source['item_id'] = str(item_id)
                versions.append(source)
        return response({'key': key, 'count': len(versions), 'versions': versions, 'version_count_known': bool(versions)})

    @guarded
    def refresh_unit(self, key: str, user=Depends(get_current_active_superuser)):
        actor(user)
        result = self.plugin.target_refresh.refresh(key)
        if result.get('patched') or result.get('storage_changed'):
            self._invalidate_catalog()
        msg = _format_refresh_message(result) if (result.get('storage_found') or result.get('patched')) else '仅补充正向库存证据；不据此证明其他目标缺失'
        return response(result, 'ACCEPTED', msg)

    @guarded
    def storage_sync_unit(self, key: str, user=Depends(get_current_active_superuser)):
        actor(user)
        result = self.plugin.target_refresh.refresh(key, verify_storage=True, force_sync=True)
        if result.get('patched') or result.get('storage_changed'):
            self._invalidate_catalog()
        return response(result, 'OK', _format_refresh_message(result, manual_sync=True))

    @guarded
    def scan(self, body: ScanInput, user=Depends(get_current_active_superuser)):
        actor(user)
        if not self.plugin.get_state():
            raise DomainError('PLUGIN_DISABLED')
        task = self.plugin.scanner.start(body.kind)
        self.plugin.schedule()
        return response(task, 'ACCEPTED', '扫描已排队，不会创建订阅')

    @guarded
    def scans(self, user=Depends(get_current_active_superuser)):
        actor(user)
        tasks = self.store.list_all('tasks')
        active = [t for t in tasks if t.get('state') in ('QUEUED', 'RUNNING', 'PAUSED')]
        if any(t.get('state') in ('QUEUED', 'RUNNING') for t in active) and hasattr(self.plugin, 'ensure_scheduled'):
            self.plugin.ensure_scheduled()
        recent = sorted((t for t in tasks if t.get('state') not in ('QUEUED', 'RUNNING', 'PAUSED')),
                        key=lambda t: t.get('created_at') or '', reverse=True)[:12]

        def brief(task):
            return {k: task.get(k) for k in ('id', 'kind', 'state', 'phase', 'generation', 'source_generation',
                'created_at', 'updated_at', 'requests', 'metadata_done', 'identity_done', 'dirty_count',
                'dirty_done', 'storage_done', 'storage_total', 'code', 'target_key', 'library_retries')} | {
                'error_count': len(task.get('errors') or []),
                'metadata_pending': len(task.get('metadata_queue') or []),
                'library_index': task.get('library_index', 0),
                'libraries': task.get('libraries') or [],
                'offset': task.get('offset'), 'total': task.get('total'), 'pass_number': task.get('pass_number')}
        return response([brief(t) for t in active] + [brief(t) for t in recent])

    @guarded
    def scan_get(self, record_id: str, user=Depends(get_current_active_superuser)):
        actor(user)
        result = self.store.get('tasks', record_id)
        if not result:
            raise DomainError('NOT_FOUND')
        return response(result)

    @guarded
    def scan_control(self, record_id: str, body: ScanControl, user=Depends(get_current_active_superuser)):
        actor(user)
        if body.control in ('resume', 'retry_metadata', 'rebuild_report') and not self.plugin.get_state():
            raise DomainError('PLUGIN_DISABLED')
        return response(self.plugin.scanner.control(record_id, body.control))

    def _owned(self, namespace, record_id, user):
        who = actor(user)
        record = self.store.get(namespace, record_id)
        if not record or record['actor'] != who:
            raise DomainError('NOT_FOUND')
        return record

    @guarded
    def quick_actions(self, user=Depends(get_current_active_superuser)):
        who = actor(user)
        rows = QuickActionLog(self.store).recent(50)
        return response([QuickActionLog.result(row) for row in rows if row.get('actor') == who])

    @guarded
    def quick_action(self, record_id: str, user=Depends(get_current_active_superuser)):
        row = self._owned('quick_actions', record_id, user)
        return response(QuickActionLog.result(row))

    def _quick_target_group_info(self, target):
        if target['media_type'] != 'tv':
            return [], None
        active = self.store.get('state', 'active') or {}
        if not active.get('generation'):
            return [], target.get('episode_group')
        group = self.store.get('groups:' + active['generation'],
                               f"tv:{target['media_id']}:{target['season']}")
        if not group:
            return [], target.get('episode_group')
        self._prepare_groups([group], active)
        eg = group.get('episode_group')
        eg_id = str(eg['id']) if isinstance(eg, dict) and eg.get('id') else target.get('episode_group')
        rows = [row for row in group.get('rows', []) if not row.get('ignored')
                and row.get('eligibility') == 'eligible'
                and row.get('inventory_state') in ('missing', 'unverified')
                and not _is_storage_present(row)]
        if not rows:
            rows = [row for row in group.get('rows', []) if not row.get('ignored')
                    and row.get('eligibility') == 'future'
                    and row.get('inventory_state') != 'owned']
        return rows, eg_id

    def _quick_existing_result(self, target, matches, intent):
        if not matches:
            return None
        active_matches = [row for row in matches if _sub_is_active(row)]
        first = matches[0]
        if not active_matches:
            return ('CONFLICT_EXISTING_MODE', first.get('id'),
                    '已有暂停或状态不明的订阅；请在 MP 管理订阅中核对，本次未修改')
        if intent == 'upgrade' or target.get('best_version'):
            upgraded = [row for row in active_matches if cov_int(row.get('best_version')) == 1]
            if not upgraded:
                return ('CONFLICT_EXISTING_MODE', first.get('id'),
                        '已有普通订阅，不能自动转换为洗版；请在 MP 管理订阅中处理')
            active_matches = upgraded
        if target['media_type'] == 'tv':
            missing, expected_eg = self._quick_target_group_info(target)
            if missing:
                uncovered = [row.get('episode') for row in missing
                             if not any(_episode_covered(row.get('episode'), sub, expected_group=expected_eg) for sub in active_matches)]
                if uncovered:
                    eps = ', '.join(f'E{int(e):02d}' for e in uncovered[:12] if e is not None)
                    return ('CONFLICT_EXISTING_RANGE', first.get('id'),
                            f'现有订阅未覆盖 {eps or "当前缺口"}；请在 MP 管理订阅中核对范围，本次未修改')
            elif any(any(row.get(k) not in (None, '', 0) for k in ('start_episode', 'total_episode'))
                     or ('' if row.get('episode_group') in (None, '', 0, '0') else str(row.get('episode_group')).strip()) != ('' if expected_eg in (None, '', 0, '0') else str(expected_eg).strip())
                     for row in active_matches):
                return ('CONFLICT_EXISTING_RANGE', first.get('id'),
                        '已有带范围限制的订阅，当前没有可核对的缺集报告；请在 MP 管理订阅中核对')
        return ('SKIPPED_EXISTING', active_matches[0].get('id'), '已在订阅中，未重复创建或修改')

    @guarded
    def quick_subscribe(self, body: QuickSubscribeInput,
                        idempotency_key: str | None = Header(default=None, alias='Idempotency-Key', max_length=64),
                        user=Depends(get_current_active_superuser)):
        who = actor(user)
        if not self.plugin.config.get('subscription_enabled'):
            raise DomainError('CAPABILITY_UNAVAILABLE', '请先在设置中启用允许创建订阅')
        if not isinstance(idempotency_key, str):
            idempotency_key = None
        unique, seen = [], set()
        for target in body.targets:
            source = normal_source(target.media_source)
            season = cov_int(target.season) if target.media_type == 'tv' else None
            if not str(target.media_id).strip() or (target.media_type == 'tv' and (season is None or season < 0)):
                raise DomainError('INVALID_TARGET', '电视剧订阅必须包含有效季号')
            identity = (source, target.media_type, str(target.media_id), season)
            if identity in seen:
                continue
            seen.add(identity)
            dumped = target.model_dump()
            if not dumped.get('episode_group'):
                dumped.pop('episode_group', None)
            unique.append(dict(dumped, media_source=source, media_id=str(target.media_id), season=season))
        log = QuickActionLog(self.store)
        batch, execute = log.begin(who, body.intent, unique, idempotency_key)
        if not execute:
            return response(log.result(batch), message='返回此前请求的执行结果，未重复提交')
        batch_id = batch['id']
        coverage = getattr(self.plugin, 'coverage', None)
        reader = getattr(coverage, 'reader', None)
        all_subs, read_error = [], None
        try:
            if reader and hasattr(reader, 'list_all'):
                all_subs = list(reader.list_all() or [])
            elif not reader:
                from .adapters.host import SubscriptionReadAdapter
                reader = SubscriptionReadAdapter()
                all_subs = list(reader.list_all() or [])
        except Exception as exc:
            read_error = getattr(exc, 'code', type(exc).__name__)
        index = subscription_index(all_subs)
        known_ids = {str(row.get('id')) for row in all_subs if row.get('id') is not None}
        logger.info(f'[MediaGaps] quick batch={batch_id} phase=start actor={who["name"]} intent={body.intent} targets={len(unique)}')
        for target in unique:
            started = time.perf_counter()
            options = {key: target.get(key) for key in ('title', 'media_source', 'media_id', 'season')}
            if target.get('episode_group'):
                options['episode_group'] = str(target['episode_group'])
            options['year'] = str(target['year']) if target.get('year') not in (None, '') else None
            options['best_version'] = 1 if body.intent == 'upgrade' or target.get('best_version') else 0
            options['best_version_full'] = 0
            result_target = dict(options, media_type=target['media_type'], key=target.get('key'))
            target_key = f"{target['media_source']}:{target['media_type']}:{target['media_id']}:{target['season']}"
            result = {'target': result_target, 'status': 'FAILED', 'subscription_id': None, 'message': ''}
            claimed, retain_lock = False, False
            if read_error:
                result.update(code='SUBSCRIPTION_READ_FAILED', message=f'读取现有订阅失败，本次未提交（{read_error}）')
            else:
                try:
                    matches = index.get(subscription_key(target), [])
                    if reader and not hasattr(reader, 'list_all') and hasattr(reader, 'matching'):
                        matches = list(reader.matching(target) or [])
                    existing = self._quick_existing_result(target, matches, body.intent)
                    if existing:
                        result.update(status=existing[0], code=existing[0], subscription_id=existing[1], message=existing[2])
                        if existing[0] == 'SKIPPED_EXISTING':
                            log.resolve_observed(target_key)
                    elif not self._is_current():
                        result.update(code='PLUGIN_RELOADED', message='插件已重载，本次尚未提交的目标已停止')
                    elif (log.clear_lock(target_key) if body.force else None) or not log.claim(batch_id, target_key):
                        result.update(status='UNKNOWN', code='ACTION_UNRESOLVED',
                                      message='此目标已有执行中或结果未确认的请求，请核对已有结果；不会重复提交')
                    else:
                        claimed = True
                        try:
                            if hasattr(self.plugin, 'quick_subscribe_add'):
                                host_result = self.plugin.quick_subscribe_add(options, target['media_type'], who['name'])
                            else:
                                from .adapters.host import SubscriptionCreateAdapter
                                host_result = SubscriptionCreateAdapter().create_quick(options, target['media_type'], who['name'])
                            sid, message = (host_result[0], host_result[1] if len(host_result) > 1 else '') if isinstance(host_result, tuple) else (host_result, '')
                            if sid and '订阅已存在' in str(message):
                                observed = []
                                try:
                                    if reader and hasattr(reader, 'matching'):
                                        observed = list(reader.matching(target) or [])
                                    elif reader and hasattr(reader, 'list_all'):
                                        observed = [row for row in reader.list_all() or [] if subscription_key(row) == subscription_key(target)]
                                except Exception:
                                    pass
                                existing_result = self._quick_existing_result(target, observed, body.intent) if observed else None
                                if existing_result:
                                    result.update(status=existing_result[0], code=existing_result[0],
                                                  subscription_id=sid, message=existing_result[2])
                                else:
                                    retain_lock = True
                                    result.update(status='UNKNOWN', code='EXISTING_ID_RETURNED', subscription_id=sid,
                                                  message='宿主返回已有订阅，未新建；现有模式或范围尚未确认，请在 MP 中核对')
                            elif sid and str(sid) not in known_ids:
                                result.update(status='CREATED', code='CREATED', subscription_id=sid,
                                              message=message or '订阅创建成功')
                                known_ids.add(str(sid))
                            elif sid:
                                retain_lock = True
                                result.update(status='UNKNOWN', code='EXISTING_ID_RETURNED', subscription_id=sid,
                                              message='宿主返回已有订阅 ID，未将其计为新建；请核对实际订阅模式')
                            else:
                                result.update(code='HOST_REJECTED', message=message or '宿主未创建订阅')
                        except Exception as exc:
                            retain_lock = True
                            observed = []
                            try:
                                if reader and hasattr(reader, 'matching'):
                                    observed = list(reader.matching(target) or [])
                                elif reader and hasattr(reader, 'list_all'):
                                    observed = [row for row in reader.list_all() or [] if subscription_key(row) == subscription_key(target)]
                            except Exception:
                                pass
                            result.update(status='UNKNOWN', code='CREATE_RESULT_UNKNOWN',
                                          subscription_id=observed[0].get('id') if observed else None,
                                          observed_subscription_ids=[row.get('id') for row in observed],
                                          message=f'创建回执未确认，已停止重复提交；请核对 MP 订阅（{str(exc)[:300]}）')
                except Exception as exc:
                    if claimed:
                        retain_lock = True
                        result.update(status='UNKNOWN', code='CREATE_RESULT_UNKNOWN', message='执行结果未确认，请核对订阅后再处理')
                    else:
                        result.update(code='SUBSCRIPTION_CHECK_FAILED', message=f'检查失败，本次未提交（{type(exc).__name__}）')
            result['elapsed_ms'] = int((time.perf_counter() - started) * 1000)
            batch = log.record(batch_id, result, target_key if claimed else None, retain_lock)
            method = logger.info if result['status'] in ('CREATED', 'SKIPPED_EXISTING') else logger.warning
            method(f'[MediaGaps] quick batch={batch_id} target={target_key} intent={body.intent} status={result["status"]} code={result.get("code")} host_id={result.get("subscription_id")} elapsed_ms={result["elapsed_ms"]} message={result["message"]}')
        batch = log.complete(batch_id)
        result = log.result(batch)
        try:
            log.trim(idempotency_days=self.plugin.config.get('idempotency_keep_days', 7))
        except Exception:
            logger.warning(f'[MediaGaps] quick batch={batch_id} receipt_cleanup_failed; execution results retained')
        if coverage:
            # Refresh snapshot once after explicit mutation; only mark stale if host read failed.
            snapshot_refreshed = False
            try:
                if reader and hasattr(reader, 'list_all'):
                    coverage.accept_snapshot(reader.list_all())
                    snapshot_refreshed = True
            except Exception:
                pass
            if not snapshot_refreshed:
                coverage.invalidate()
        self.plugin._summary_cache = None
        self.plugin._catalog_cache = None
        self.plugin._quick_sub_rev = getattr(self.plugin, '_quick_sub_rev', 0) + 1
        if hasattr(self.plugin, 'schedule_catalog'):
            self.plugin.schedule_catalog(delay=1)
        logger.info(f'[MediaGaps] quick batch={batch_id} phase=complete created={result["created"]} skipped={result["skipped"]} failed={result["failed"]} unknown={result["unknown"]} conflicts={result["conflicts"]}')
        return response(result, 'OK', f'已创建 {result["created"]} 项订阅，跳过 {result["skipped"]} 项，待处理 {result["failed"]} 项')

    def _valid_rule_targets(self):
        _, groups, _ = self._groups()
        valid = set()
        for g in groups:
            valid.add(('collection', g['key']))
            if g['key'].startswith('tv:'):
                valid.add(('season', g['key']))
            for r in g['rows']:
                title = f"{r['media_source']}:{r['media_type']}:{r['media_id']}"
                valid.update((('title', title), ('unit', r['key'])))
                if r.get('season') is not None:
                    valid.add(('season', f"{title}:{r['season']}"))
        active = self.store.get('state', 'active')
        diagnostics = self.store.get('diagnostics', active['generation'], {'items': []})['items'] if active else []
        valid.update(('diagnostic', row['code']) for row in diagnostics)
        return valid

    def _enrich_rules(self, rules):
        """Attach readable title/year/poster/season/episode metadata for IgnoreTab display."""
        active = self.store.get('state', 'active')
        by_group, by_unit, by_title, by_season = {}, {}, {}, {}
        if active and active.get('generation'):
            gen = active['generation']
            rev = int(active.get('catalog_revision', 0))
            cached = getattr(self.plugin, '_raw_groups_cache', None)
            raw_groups = cached[1] if (cached and cached[0] == (gen, rev)) else self.store.list_all('groups:' + gen)
            for g in raw_groups:
                g_year = _extract_year(g)
                first = (g.get('rows') or [{}])[0]
                if g_year is None:
                    g_year = _extract_year(first)
                g_info = {
                    'display_title': g.get('title') or g['key'],
                    'year': first.get('series_year', g_year) if g['key'].startswith('tv:') else g_year,
                    'poster': g.get('poster'),
                    'season': g.get('season'),
                    'episode': None,
                }
                by_group[g['key']] = g_info
                if g['key'].startswith('tv:'):
                    by_season[g['key']] = g_info
                for r in g.get('rows') or ():
                    tkey = f"{r.get('media_source')}:{r.get('media_type')}:{r.get('media_id')}"
                    r_info = {
                        'display_title': r.get('title') or g.get('title') or r['key'],
                        'year': r.get('year') if r.get('year') is not None else _extract_year(r),
                        'poster': r.get('poster') or g.get('poster'),
                        'season': r.get('season'),
                        'episode': r.get('episode'),
                        'episode_title': r.get('episode_title'),
                    }
                    by_unit[r['key']] = r_info
                    by_title.setdefault(tkey, {
                        'display_title': r.get('title') or g.get('title') or tkey,
                        'year': r.get('series_year') or r_info['year'],
                        'poster': r_info['poster'],
                        'season': None, 'episode': None,
                    })
                    if r.get('season') is not None:
                        by_season.setdefault(f"{tkey}:{r['season']}", g_info)
        cache = getattr(getattr(self.plugin, 'scanner', None), 'cache', None)
        pres = cache.presentation_index() if cache else {}
        enriched = []
        for rule in rules:
            item = dict(rule)
            kind = item.get('kind')
            target = item.get('target', '')
            meta = None
            if kind == 'collection':
                meta = by_group.get(target)
            elif kind == 'season':
                meta = by_season.get(target) or by_group.get(target)
            elif kind == 'unit':
                meta = by_unit.get(target)
            elif kind == 'title':
                meta = by_title.get(target)
            if meta:
                item.update(meta)
                if not item.get('poster'):
                    # Fallback poster lookup from presentation cache if available.
                    m = re.match(r'(?:themoviedb:)?(movie|tv):(\d+)', target)
                    if m:
                        item['poster'] = (pres.get(f'{m.group(1)}:{m.group(2)}') or {}).get('poster')
            else:
                item.setdefault('display_title', target)
                item.setdefault('year', None)
                item.setdefault('poster', None)
                item.setdefault('season', None)
                item.setdefault('episode', None)
            item['kind_label'] = RULE_KIND_LABELS.get(kind, kind)
            enriched.append(item)
        return enriched

    @guarded
    def rules(self, user=Depends(get_current_active_superuser)):
        actor(user)
        return response(self._enrich_rules(self.store.list_all('rules')))

    @guarded
    def rule_add(self, body: RuleInput, user=Depends(get_current_active_superuser)):
        actor(user)
        valid = self._valid_rule_targets()
        if (body.kind, body.target) not in valid:
            raise DomainError('INVALID_TARGET')
        record = dict(body.model_dump(), id=uuid.uuid4().hex, active=True, created_at=utcnow())
        with self.store.transaction() as tx:
            tx.put('rules', record['id'], record)
        self._invalidate_ignore_caches()
        return response(record)

    @guarded
    def rule_add_batch(self, body: BatchRuleInput, user=Depends(get_current_active_superuser)):
        actor(user)
        active = self.store.get('state', 'active')
        valid = self._valid_rule_targets() if active else None
        if valid is not None:
            for item in body.items:
                if (item.kind, item.target) not in valid:
                    raise DomainError('INVALID_TARGET')
        added = []
        now = utcnow()
        with self.store.transaction() as tx:
            existing = {
                (r.get('kind'), r.get('target'))
                for r in tx.list_all('rules')
                if r.get('active', True)
            }
            for item in body.items:
                pair = (item.kind, item.target)
                if pair in existing:
                    continue
                existing.add(pair)
                record = dict(item.model_dump(), id=uuid.uuid4().hex, active=True, created_at=now)
                tx.put('rules', record['id'], record)
                added.append(record)
        self._invalidate_ignore_caches()
        return response({'added': len(added), 'items': added})

    @guarded
    def rule_delete(self, record_id: str, user=Depends(get_current_active_superuser)):
        actor(user)
        with self.store.transaction() as tx:
            rule = tx.get('rules', record_id)
            if not rule:
                raise DomainError('NOT_FOUND')
            rule['active'] = False
            tx.put('rules', record_id, rule)
        self._invalidate_ignore_caches()
        return response(rule)

    @guarded
    def rule_delete_batch(self, body: BatchRuleDeleteInput, user=Depends(get_current_active_superuser)):
        actor(user)
        restored = 0
        with self.store.transaction() as tx:
            for record_id in dict.fromkeys(body.ids):
                rule = tx.get('rules', record_id)
                if rule and rule.get('active', True):
                    rule['active'] = False
                    tx.put('rules', record_id, rule)
                    restored += 1
        if restored:
            self._invalidate_ignore_caches()
        return response({'restored': restored})

    @staticmethod
    def _validate_tv_media_id(media_id):
        mid = str(media_id or '').strip()
        if not re.fullmatch(r'[1-9][0-9]*', mid):
            raise DomainError('INVALID_TARGET', '无效的剧集 TMDB ID')
        return mid

    @staticmethod
    def _season_summary_list(seasons_map, observed_by_season, today, buffer_days):
        from .domain.models import eligibility
        rows = []
        for s_num in sorted(seasons_map):
            eps = seasons_map[s_num]
            obs = observed_by_season.get(s_num, set())
            ep_nos = {ep['episode_number'] for ep in eps if type(ep.get('episode_number')) is int}
            elig_nos = {
                ep['episode_number'] for ep in eps
                if type(ep.get('episode_number')) is int
                and eligibility(ep.get('air_date'), today, buffer_days) == 'eligible'
            }
            future_nos = {
                ep['episode_number'] for ep in eps
                if type(ep.get('episode_number')) is int
                and eligibility(ep.get('air_date'), today, buffer_days) == 'future'
            }
            rows.append({
                'season': s_num,
                'episodes': len(ep_nos),
                'owned': len(obs & ep_nos),
                'eligible': len(elig_nos),
                'missing': len(elig_nos - obs),
                'future': len(future_nos),
                'extra': len(obs - ep_nos),
            })
        return rows

    @guarded
    def tv_episode_groups(self, media_id: str, refresh: bool = Query(default=False),
                          user=Depends(get_current_active_superuser)):
        actor(user)
        mid = self._validate_tv_media_id(media_id)
        scanner = getattr(self.plugin, 'scanner', None)
        if scanner is None:
            raise DomainError('STORAGE_UNAVAILABLE')
        active = self.store.get('state', 'active') or {}
        inv_gen = active.get('inventory_generation') or active.get('generation')
        server_ver = (active.get('server') or {}).get('version')
        title_key = f'themoviedb:tv:{mid}'
        items = (self.store.get('title_items:' + inv_gen, title_key, {'items': []}) or {}).get('items') or () if inv_gen else ()
        observed = observed_tv_units(
            items, emby_version=server_ver,
            multi_episode_limit=self.plugin.config.get('multi_episode_limit', 100),
        )
        obs_by_season = {}
        for s_num, ep_no in observed:
            obs_by_season.setdefault(s_num, set()).add(ep_no)

        adapter = scanner.metadata_factory()
        title_rec = scanner.cache.get_record('title:' + title_key) or {}
        title_data = title_rec.get('value') if isinstance(title_rec, dict) else None
        if not isinstance(title_data, dict) or not isinstance(title_data.get('seasons'), list):
            title_data = adapter.title('tv', mid)
            scanner.cache.put('title:' + title_key, title_data, 24 * 3600)

        eg_list = scanner._load_episode_groups(mid, title_data=title_data, adapter=adapter, force_refresh=bool(refresh))
        today = scanner._today()
        buffer_days = self.plugin.config.get('tv_buffer_days', 1)

        # Build default aired seasons_map using cached season details where available, falling back to title season counts.
        default_seasons_map = {}
        first_air = title_data.get('first_air_date') or '2000-01-01'
        for sea in title_data.get('seasons') or ():
            if not isinstance(sea, dict):
                continue
            s_num = sea.get('season_number')
            if type(s_num) is not int or s_num < 1:
                continue
            cached_season = (scanner.cache.get_record(f'season:{mid}:{s_num}') or {}).get('value')
            if isinstance(cached_season, dict) and isinstance(cached_season.get('episodes'), list) and cached_season['episodes']:
                default_seasons_map[s_num] = [
                    {
                        'episode_number': ep.get('episode_number') or idx,
                        'name': str(ep.get('name') or ''),
                        'air_date': ep.get('air_date'),
                    }
                    for idx, ep in enumerate(cached_season['episodes'], start=1)
                    if isinstance(ep, dict)
                ]
            else:
                cnt = sea.get('episode_count')
                if type(cnt) is int and cnt > 0:
                    s_air = sea.get('air_date') or first_air
                    default_seasons_map[s_num] = [
                        {'episode_number': n, 'name': '', 'air_date': s_air}
                        for n in range(1, cnt + 1)
                    ]

        default_metrics = evaluate_seasons_map(default_seasons_map, observed, today, buffer_days)
        default_option = {
            'id': None,
            'mode': 'default',
            'name': 'TMDB 默认版（播出顺序）',
            'type': None,
            'type_label': '默认播出顺序',
            'season_count': len(default_seasons_map),
            'total_episodes': default_metrics['total_episodes'],
            'eligible_total': default_metrics['eligible_total'],
            'eligible_owned': default_metrics['eligible_owned'],
            'eligible_missing': default_metrics['eligible_missing'],
            'future_count': default_metrics['future_count'],
            'fits': default_metrics['fits'],
            'extra_count': default_metrics['extra_count'],
            'extra_seasons': sorted(s for s, eps in obs_by_season.items() if type(s) is int and s >= 1 and eps and s not in default_seasons_map),
            'fully_satisfied': default_metrics['fully_satisfied'],
            'all_observed_seasons_exact': default_metrics['all_observed_seasons_exact'],
            'seasons': self._season_summary_list(default_seasons_map, obs_by_season, today, buffer_days),
        }

        group_options = []
        for grp in eg_list:
            if not isinstance(grp, dict) or not grp.get('id'):
                continue
            s_map = normalize_seasons_map(grp.get('seasons'))
            if not s_map:
                continue
            m = evaluate_seasons_map(s_map, observed, today, buffer_days)
            group_options.append({
                'id': str(grp['id']),
                'mode': 'group',
                'name': str(grp.get('name') or grp['id']),
                'type': grp.get('type'),
                'type_label': group_type_label(grp.get('type')),
                'season_count': len(s_map),
                'total_episodes': m['total_episodes'],
                'eligible_total': m['eligible_total'],
                'eligible_owned': m['eligible_owned'],
                'eligible_missing': m['eligible_missing'],
                'future_count': m['future_count'],
                'fits': m['fits'],
                'extra_count': m['extra_count'],
                'extra_seasons': sorted(s for s, eps in obs_by_season.items() if type(s) is int and s >= 1 and eps and s not in s_map),
                'fully_satisfied': m['fully_satisfied'],
                'all_observed_seasons_exact': m['all_observed_seasons_exact'],
                'seasons': self._season_summary_list(s_map, obs_by_season, today, buffer_days),
            })

        # Sort group options: fully satisfied first, then fits, then fewest missing
        group_options.sort(key=lambda o: (
            0 if o['fully_satisfied'] else 1,
            0 if o['fits'] else 1,
            o['eligible_missing'],
            o['name'],
        ))

        override = get_override(self.store, mid)
        auto_selected = select_episode_group(
            eg_list, observed, title_data, today, buffer_days,
            override=None, use_episode_groups=bool(self.plugin.config.get('use_episode_groups', True)),
            default_metrics=default_metrics,
        )
        effective_eg = select_episode_group(
            eg_list, observed, title_data, today, buffer_days,
            override=override, use_episode_groups=bool(self.plugin.config.get('use_episode_groups', True)),
            default_metrics=default_metrics,
        )
        # Also inspect active report groups in case active report differs before a rescan
        current_report_eg = None
        if active.get('generation'):
            prefix = f'tv:{mid}:'
            if hasattr(self.store, 'records_with_prefixes'):
                rep_groups = [g for _, g in self.store.records_with_prefixes('groups:' + active['generation'], (prefix,))]
            else:
                rep_groups = [g for g in self.store.list_all('groups:' + active['generation']) if g.get('key', '').startswith(prefix)]
            for rg in rep_groups:
                if isinstance(rg, dict) and isinstance(rg.get('episode_group'), dict) and rg['episode_group'].get('id'):
                    current_report_eg = rg['episode_group']
                    break

        return response({
            'media_id': mid,
            'title': str(title_data.get('name') or ''),
            'observed_total': len(observed),
            'observed_seasons': [{'season': s, 'count': len(eps)} for s, eps in sorted(obs_by_season.items())],
            'override': override,
            'auto_selected_id': auto_selected['id'] if auto_selected else None,
            'effective_mode': 'group' if (current_report_eg or effective_eg) else 'default',
            'effective_id': (current_report_eg or {}).get('id') if current_report_eg else (effective_eg['id'] if effective_eg else None),
            'default': default_option,
            'groups': group_options,
        })

    @guarded
    def tv_episode_group_set(self, media_id: str, body: EpisodeGroupOverrideInput,
                             user=Depends(get_current_active_superuser)):
        actor(user)
        mid = self._validate_tv_media_id(media_id)
        scanner = getattr(self.plugin, 'scanner', None)
        if scanner is None:
            raise DomainError('STORAGE_UNAVAILABLE')
        result = scanner.apply_episode_group_override(mid, body.mode, body.episode_group_id)
        self._invalidate_catalog()
        if body.mode == 'auto':
            msg = '已恢复自动版本匹配并重算该剧缺口'
        elif body.mode == 'default':
            msg = '已锁定为 TMDB 默认版并重算该剧缺口'
        else:
            eg_name = (result.get('effective_episode_group') or {}).get('name') or body.episode_group_id
            msg = f'已锁定剧集组「{eg_name}」并重算该剧缺口'
        return response(result, 'OK', msg)

    @guarded
    def episode_group_overrides(self, user=Depends(get_current_active_superuser)):
        actor(user)
        active = self.store.get('state', 'active') or {}
        cache = getattr(getattr(self.plugin, 'scanner', None), 'cache', None)
        pres = cache.presentation_index() if cache else {}
        by_media = {}
        if active.get('generation'):
            gen = active['generation']
            if hasattr(self.store, 'records_with_prefixes'):
                tv_groups = self.store.records_with_prefixes('groups:' + gen, ('tv:',))
            else:
                tv_groups = ((g.get('key', ''), g) for g in self.store.list_all('groups:' + gen) if g.get('key', '').startswith('tv:'))
            for _, g in tv_groups:
                parts = str(g.get('key') or '').split(':')
                if len(parts) < 3:
                    continue
                mid = parts[1]
                if mid not in by_media:
                    first = (g.get('rows') or [{}])[0]
                    by_media[mid] = {
                        'title': g.get('title') or first.get('title') or '',
                        'year': first.get('series_year') or _extract_year(g),
                        'poster': g.get('poster'),
                    }
        items = []
        for rec in self.store.list_all(OVERRIDE_NS):
            if not isinstance(rec, dict) or not rec.get('media_id') or rec.get('mode') not in ('default', 'group'):
                continue
            mid = str(rec['media_id'])
            meta = by_media.get(mid) or {}
            p = pres.get(f'tv:{mid}') or {}
            items.append({
                'media_id': mid,
                'mode': rec['mode'],
                'episode_group_id': rec.get('episode_group_id'),
                'episode_group_name': rec.get('episode_group_name') or '',
                'title': meta.get('title') or rec.get('title') or f'TMDB {mid}',
                'year': meta.get('year'),
                'poster': meta.get('poster') or p.get('poster'),
                'updated_at': rec.get('updated_at'),
            })
        items.sort(key=lambda x: x.get('updated_at') or '', reverse=True)
        return response(items)

    @guarded
    def episode_group_override_delete(self, media_id: str, user=Depends(get_current_active_superuser)):
        actor(user)
        mid = self._validate_tv_media_id(media_id)
        active = self.store.get('state', 'active')
        scanner = getattr(self.plugin, 'scanner', None)
        if active and active.get('generation') and scanner is not None:
            result = scanner.apply_episode_group_override(mid, 'auto')
            self._invalidate_catalog()
            return response(result, 'OK', '已解除版本锁定并恢复自动匹配')
        with self.store.transaction() as tx:
            tx.remove(OVERRIDE_NS, mid)
        self._invalidate_catalog()
        return response({'media_id': mid, 'mode': 'auto', 'override': None}, 'OK', '已解除版本锁定')

    @guarded
    def subscriptions(self, user=Depends(get_current_active_superuser)):
        actor(user)
        coverage = getattr(self.plugin, 'coverage', None)
        if coverage is None:
            return response({'active': [], 'error': 'COVERAGE_UNAVAILABLE'})
        return response(coverage.snapshot(self.plugin.config.get('mp_overlay_ttl_seconds', 60)))

    @guarded
    def diagnostics(self, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=200),
                    user=Depends(get_current_active_superuser)):
        actor(user)
        active = self.store.get('state', 'active')
        rows = self.store.get('diagnostics', active['generation'], {'items': []})['items'] if active else []
        return response({'items': rows[offset:offset + limit], 'total': len(rows),
                         'counts': dict(Counter(r['code'] for r in rows)),
                         'next_offset': offset + limit if offset + limit < len(rows) else None})

    @guarded
    def suspects(self, user=Depends(get_current_active_superuser)):
        actor(user)
        return response(build_suspects(self.store))

    @guarded
    def cache_cleanup(self, body: CleanupInput, user=Depends(get_current_active_superuser)):
        actor(user)
        result = cleanup_generations(self.store, body.keep_generations)
        result['expired_idempotency'] = cleanup_idempotency(self.store, self.plugin.config['idempotency_keep_days'])
        cache = getattr(getattr(self.plugin, 'scanner', None), 'cache', None)
        result['expired_metadata_cache'] = cache.cleanup_expired() if cache else 0
        try:
            result['vacuumed'] = bool(self.store.vacuum()) if hasattr(self.store, 'vacuum') else False
        except Exception as exc:
            logger.warning(f'[MediaGaps] sqlite vacuum skipped: {exc}')
            result['vacuumed'] = False
        return response(result)

    @guarded
    def diagnostics_bundle(self, user=Depends(get_current_active_superuser)):
        actor(user)
        return response(build_bundle(self.plugin))

    @guarded
    def metadata_progress(self, user=Depends(get_current_active_superuser)):
        actor(user)
        tasks = self.store.list_all('tasks')
        active = next((t for t in tasks if t.get('state') in ('QUEUED', 'RUNNING', 'PAUSED')), None)
        cache = getattr(getattr(self.plugin, 'scanner', None), 'cache', None)
        return response({'task': active, 'tasks': active is not None and [active] or [],
                         'cache': cache.cached_stats(30) if cache else {'total': 0, 'expired': 0},
                         'poll_state': self.store.get('state', 'poll_state', {}) or {}})
