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
from .domain.models import DomainError, TitleKey
from .domain.gaps import summary, is_ignored, ignored_diagnostics
from .services.coverage import (active as is_active_sub, _int as cov_int, _episode_covered,
    normal_source, subscription_key, subscription_index)
from .services.ledger import digest, utcnow
from .services.quick_actions import QuickActionLog
from .services.retention import cleanup_generations, cleanup_idempotency
from .services.suspects import build_suspects
from .services.validation import validate_report
from .services.diagnostics import build_bundle
from collections import Counter


class Envelope(BaseModel):
    success: bool
    message: str
    data: dict[str, Any]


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
            if exc.code == 'NOT_FOUND': raise HTTPException(404, '未找到记录')
            return response(code=exc.code, message=str(exc), success=False)
        except HTTPException:
            raise
        except Exception:
            logger.exception(f'[MediaGaps] api={fn.__name__} status=internal elapsed_ms={int((time.perf_counter()-started)*1000)}')
            raise
    return wrapper


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)

class ScanInput(Input):
    kind: Literal['baseline', 'reconcile', 'poll', 'target_refresh'] = 'baseline'

class ScanControl(Input):
    control: Literal['pause', 'resume', 'cancel', 'retry_metadata', 'rebuild_report']

class Target(Input):
    key: str = Field(min_length=1, max_length=160)
    selected_episodes: list[int] = Field(default_factory=list, max_length=500)

class PlanInput(Input):
    generation: str = Field(min_length=1, max_length=64)
    scope_id: str | None = Field(default=None, max_length=128)
    scope_revision: int | None = Field(default=None, ge=1)
    policy_revision: int | None = Field(default=None, ge=1)
    intent: Literal['fill_gap', 'upgrade']
    targets: list[Target] = Field(min_length=1, max_length=100)
    selection_mode: Literal['selected_only', 'frozen_current', 'follow_season'] | None = None
    full: bool = False

class ConfirmInput(Input):
    plan_id: str = Field(min_length=1, max_length=64)
    plan_revision: int = Field(ge=1)
    confirmed_risk_ids: list[str] = Field(max_length=10)

class ControlInput(Input):
    control: Literal['cancel_pending', 'reconcile']
    expected_revision: int = Field(ge=1)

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

class QuickSubscribeTarget(BaseModel):
    model_config = ConfigDict(extra='ignore')
    key: str | None = Field(default=None, max_length=180)
    media_source: str = Field(default='themoviedb', min_length=1, max_length=64)
    media_type: Literal['movie', 'tv']
    media_id: str | int
    title: str = Field(min_length=1, max_length=300)
    year: int | str | None = None
    season: int | None = None
    best_version: bool = False

class QuickSubscribeInput(BaseModel):
    model_config = ConfigDict(extra='ignore')
    targets: list[QuickSubscribeTarget] = Field(min_length=1, max_length=200)
    intent: Literal['fill_gap', 'upgrade'] = 'fill_gap'
    force: bool = False

class TodoInput(Input):
    targets: list[Target] = Field(min_length=1, max_length=100)
    intent: Literal['fill_gap', 'upgrade']

class TodoPatch(Input):
    targets: list[Target] | None = None
    intent: Literal['fill_gap', 'upgrade'] | None = None

class SettingsInput(Input):
    config: dict[str, Any]
    expected_revision: str | None = Field(default=None, max_length=64)

class CleanupInput(Input):
    keep_generations: int = Field(default=5, ge=2, le=10)

def actor(user):
    if not user.is_superuser or not user.name: raise HTTPException(403, '仅限已登录的超级用户')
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
        if not self.plugin.store: raise DomainError('STORAGE_UNAVAILABLE')
        return self.plugin.store

    def routes(self):
        declarations = [
            ('GET','health',self.health), ('GET','capabilities',self.capabilities),
            ('GET','settings',self.settings), ('PUT','settings',self.settings_update),
            ('POST','settings',self.settings_update), ('GET','libraries',self.libraries),
            ('GET','reports/summary',self.report_summary), ('GET','reports/catalog',self.report_catalog),
            ('GET','reports/presentation',self.presentation_index),
            ('GET','reports/presentation/{key}',self.presentation_group),
            ('GET','reports/groups',self.groups),
            ('GET','reports/validation',self.report_validation),
            ('GET','reports/groups/{key}',self.group), ('GET','units/{key}/evidence',self.evidence),
            ('GET','units/{key}/versions',self.versions),
            ('POST','units/{key}/refresh',self.refresh_unit),
            ('POST','scans',self.scan), ('GET','scans',self.scans), ('GET','scans/{record_id}',self.scan_get),
            ('POST','scans/{record_id}/controls',self.scan_control),
            ('POST','action-plans',self.prepare), ('GET','action-plans/{record_id}',self.plan_get),
            ('POST','actions',self.confirm), ('GET','actions',self.actions), ('GET','actions/{record_id}',self.action_get),
            ('POST','actions/{record_id}/controls',self.action_control),
            ('POST','quick-subscribe',self.quick_subscribe),
            ('GET','quick-actions',self.quick_actions), ('GET','quick-actions/{record_id}',self.quick_action),
            ('GET','ignore-rules',self.rules), ('POST','ignore-rules',self.rule_add),
            ('POST','ignore-rules/batch',self.rule_add_batch), ('DELETE','ignore-rules/{record_id}',self.rule_delete),
            ('GET','todos',self.todos), ('POST','todos',self.todo_add),
            ('PATCH','todos/{record_id}',self.todo_patch), ('POST','todos/{record_id}',self.todo_patch),
            ('DELETE','todos/{record_id}',self.todo_delete),
            ('GET','subscriptions',self.subscriptions),
            ('GET','diagnostics',self.diagnostics), ('GET','diagnostics/suspects',self.suspects),
            ('POST','cache/cleanup',self.cache_cleanup), ('GET','metadata/progress',self.metadata_progress),
            ('GET','diagnostics/bundle',self.diagnostics_bundle)]
        return [{'path':'/v1/'+p, 'methods':[m], 'endpoint':fn, 'auth':'bear', 'response_model':Envelope, 'summary':'MediaGaps '+p} for m,p,fn in declarations]

    @guarded
    def health(self, user=Depends(get_current_active_superuser)):
        actor(user)
        if hasattr(self.plugin, 'ensure_scheduled'):
            self.plugin.ensure_scheduled()
        cache = getattr(getattr(self.plugin, 'scanner', None), 'cache', None)
        state = self.store.get('state', 'poll_state', {}) or {}
        active = self.store.get('state', 'active')
        return response({'version':self.plugin.plugin_version, 'mode':'轮询/增量更新已配置；未配置 Webhook',
            'enabled':self.plugin.get_state(), 'host_fingerprint':self.plugin.fingerprint,
            'startup_error':self.plugin.startup_error, 'report':active,
            'poll_state':state, 'cache':cache.cached_stats(30) if cache else {'total':0,'expired':0},
            'scope': {'scope_id':self.plugin.context.get('scope_id'),
                      'scope_revision':self.plugin.context.get('scope_revision'),
                      'policy_revision':self.plugin.context.get('policy_revision'),
                      'ignore_revision':self.plugin.context.get('ignore_revision')},
            'release_stage':'个人使用预览版：订阅创建按能力门控'})

    @guarded
    def capabilities(self, user=Depends(get_current_active_superuser)):
        actor(user); return response(self.plugin.capabilities())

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
    def libraries(self, user=Depends(get_current_active_superuser)):
        actor(user); return response((self.store.get('state','active') or {}).get('libraries',[]))

    def _invalidate_ignore_caches(self):
        if hasattr(self.plugin, 'bump_ignore_revision'):
            self.plugin.bump_ignore_revision()
        elif isinstance(getattr(self.plugin, 'context', None), dict):
            self.plugin.context['ignore_revision'] = int(self.plugin.context.get('ignore_revision', 1)) + 1
        self.plugin._summary_cache = None
        self.plugin._catalog_cache = None
        self.plugin._raw_groups_cache = None

    def _prepare_groups(self, groups, active):
        rules = self.store.list_all('rules')
        group_rule_targets = {
            r['target'] for r in rules
            if r.get('active', True) and r.get('kind') in ('collection', 'season')
        }
        for group in groups:
            group_ignored = group['key'] in group_rule_targets
            for row in group['rows']:
                row.setdefault('covered', False)
                row['ignored'] = group_ignored or is_ignored(row,rules,group['key'])
                row['diagnostic_ignored'] = ignored_diagnostics(row,rules)
        coverage = getattr(self.plugin, 'coverage', None)
        coverage_info = coverage.overlay(groups, self.plugin.config.get('mp_overlay_ttl_seconds', 60)) if coverage else None
        for group in groups:
            group['summary'] = summary(group['rows'], active.get('metadata_complete', False), active.get('coverage')=='complete')
        return coverage_info

    def _groups(self):
        active = self.store.get('state','active')
        if not active: return None, [], None
        gen = active['generation']
        cached = getattr(self.plugin, '_raw_groups_cache', None)
        if cached and cached[0] == gen:
            raw_groups = cached[1]
        else:
            raw_groups = self.store.list('groups:'+gen, 100000)
            self.plugin._raw_groups_cache = (gen, raw_groups)
        groups = [dict(g, rows=[dict(r) for r in g.get('rows', [])]) for g in raw_groups]
        coverage_info = self._prepare_groups(groups, active)
        return active, groups, coverage_info

    @guarded
    def report_catalog(self, user=Depends(get_current_active_superuser)):
        actor(user)
        return response(dict(self._catalog_result(), presentation_version=1))

    @guarded
    def presentation_index(self, user=Depends(get_current_active_superuser)):
        actor(user)
        return response(self.plugin.scanner.cache.presentation_index())

    @guarded
    def presentation_group(self, key: str, user=Depends(get_current_active_superuser)):
        actor(user)
        if not re.fullmatch(r'(?:movie|collection):[1-9][0-9]{0,11}|tv:[1-9][0-9]{0,11}:[0-9]{1,5}', key):
            raise DomainError('NOT_FOUND')
        active = self.store.get('state', 'active') or {}
        if not active.get('generation') or not self.store.get('groups:' + active['generation'], key):
            raise DomainError('NOT_FOUND')
        kind, media_id = key.split(':')[:2]
        cache_key = key if kind == 'collection' else f'title:themoviedb:{kind}:{media_id}'
        scanner = self.plugin.scanner
        cache = scanner.cache
        with self._presentation_lock:
            record = cache.get_record(cache_key) or {}
            if cache.current_projection(cache_key, record) and record.get('expires_at', 0) > cache.clock():
                data = record['value']
            else:
                adapter = scanner.metadata_factory()
                data = adapter.collection(media_id) if kind == 'collection' else adapter.title(kind, media_id)
                if kind != 'collection' and (str(data.get('id')) != media_id or
                        (kind == 'tv' and not isinstance(data.get('seasons'), list))):
                    raise DomainError('METADATA_PENDING')
                if self._is_current():
                    cache.put(cache_key, data, 7 * 86400)
        return response(cache.presentation(cache_key, data))

    def warm_catalog(self):
        """Internal scheduler hook; no external reads on the catalog path."""
        if self._is_current():
            return self._catalog_result()
        return None

    def _catalog_result(self):
        started = time.perf_counter()
        active = self.store.get('state', 'active')
        if not active:
            return {'generation': None, 'report': None, 'summary': {}, 'items': [], 'coverage': None}
        coverage = getattr(self.plugin, 'coverage', None)
        ttl = self.plugin.config.get('mp_overlay_ttl_seconds', 60)
        if coverage:
            coverage._load(ttl)  # Production coverage is explicitly cache-only.
        key = ('catalog-v4', self.plugin.context.get('scope_id'), active.get('generation'),
               self.plugin.context.get('ignore_revision'), getattr(coverage, 'revision', None))
        cached = getattr(self.plugin, '_catalog_cache', None)
        source = 'memory'
        if not cached and not self._persisted_catalog_checked:
            self._persisted_catalog_checked = True
            persisted = self.store.get('state', 'catalog_snapshot', {}) or {}
            if persisted.get('key') == list(key) and persisted.get('schema') == 2:
                cached = (key, persisted['result'])
                self.plugin._catalog_cache = cached
                source = 'persisted'
        if cached and cached[0] == key:
            result = dict(cached[1])
            result['coverage'] = coverage.info(ttl) if coverage else result.get('coverage')
            result['cache'] = dict(result.get('cache') or {}, source=source, stale=False)
            logger.info(f'[MediaGaps] catalog source={source} items={len(result.get("items") or [])} elapsed_ms={int((time.perf_counter()-started)*1000)}')
            return result
        build_started = time.perf_counter()
        result = self._build_catalog()
        build_ms = int((time.perf_counter() - build_started) * 1000)
        serialize_started = time.perf_counter()
        payload_bytes = len(json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
        serialize_ms = int((time.perf_counter() - serialize_started) * 1000)
        result['cache'] = {'source': 'rebuilt', 'built_at': utcnow(), 'build_ms': build_ms,
                           'payload_bytes': payload_bytes, 'stale': False}
        # A report publish/reload during the build must not publish an old key.
        latest = self.store.get('state', 'active') or {}
        if self._is_current() and latest.get('generation') == result.get('generation') == key[2]:
            self.plugin._catalog_cache = (key, result)
            with self.store.transaction() as tx:
                if self._is_current():
                    tx.put('state', 'catalog_snapshot', {'schema': 2, 'key': list(key), 'result': result})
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
        active_subs = [s for s in raw_subs if _sub_is_active(s)]
        sub_index = subscription_index(active_subs)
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
            else:
                matched_subs = [sub for row in rows for sub in sub_index.get(subscription_key(row), [])]
            matched_subscription_ids = list(dict.fromkeys(
                sub['id'] for sub in matched_subs if sub.get('id') is not None
            ))

            def _row_covered(r, _matched=matched_subs, _is_tv=is_tv):
                if r.get('covered'):
                    return True
                if r.get('inventory_state') in ('missing', 'unverified'):
                    if not _is_tv or r.get('media_type') == 'movie':
                        return bool(sub_index.get(subscription_key(r), []))
                    return any(_episode_covered(r.get('episode'), sub) for sub in _matched)
                return False

            missing_or_unverified_rows = [
                r for r in rows
                if not r.get('ignored')
                and r.get('eligibility') == 'eligible'
                and r.get('inventory_state') in ('missing', 'unverified')
            ]
            group_covered = bool(
                missing_or_unverified_rows
                and all(_row_covered(r) for r in missing_or_unverified_rows)
            )
            if is_tv:
                actionable_targets = (
                    [{
                        'key': group['key'],
                        'media_source': media_source,
                        'media_type': 'tv',
                        'media_id': group_media_id,
                        'title': group.get('title') or first_row.get('title') or '',
                        'year': first_row.get('year') if first_row.get('year') is not None else group_year,
                        'season': season,
                    }]
                    if missing_or_unverified_rows and not group_covered
                    else []
                )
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
                    and not _row_covered(r)
                ]
            catalog_items.append({
                'key': group['key'],
                'media_source': media_source,
                'media_type': media_type,
                'media_id': group_media_id,
                'title': group.get('title') or group['key'],
                'year': first_row.get('series_year', group_year) if is_tv else group_year,
                'vote_average': first_row.get('vote_average') if is_tv else None,
                'vote_count': first_row.get('vote_count') if is_tv else None,
                'poster': group.get('poster'),
                'season': season,
                'historical': bool(group.get('historical')),
                'ignored': all(r.get('ignored') for r in rows) if rows else False,
                'summary': group['summary'],
                'covered': group_covered,
                'subscription_ids': matched_subscription_ids,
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
                ],
                'owned_episodes': [
                    r['episode'] for r in rows
                    if r.get('episode') is not None
                    and r.get('inventory_state') == 'owned'
                ],
                'movies': [
                    {
                        'key': r['key'],
                        'media_source': r.get('media_source') or 'themoviedb',
                        'media_type': 'movie',
                        'media_id': str(r.get('media_id') or ''),
                        'title': r.get('title') or '',
                        'year': r.get('year') if r.get('year') is not None else _extract_year(r),
                        'vote_average': r.get('vote_average'), 'vote_count': r.get('vote_count'),
                        'poster': r.get('poster') or (group.get('poster') if group['key'].startswith('movie:') else None),
                        'inventory_state': r.get('inventory_state'),
                        'eligibility': r.get('eligibility'),
                        'ignored': bool(r.get('ignored')),
                        'covered': _row_covered(r),
                        'subscription_ids': list(dict.fromkeys(
                            sub['id'] for sub in sub_index.get(subscription_key(r), []) if sub.get('id') is not None
                        )),
                    }
                    for r in rows if r.get('media_type') == 'movie'
                ],
                'actionable_targets': actionable_targets,
            })
        return {
            'generation': active['generation'],
            'report': active,
            'summary': overall_summary,
            'items': catalog_items,
            'coverage': coverage_info,
        }

    @guarded
    def report_summary(self, user=Depends(get_current_active_superuser)):
        actor(user)
        active = self.store.get('state','active')
        coverage = getattr(self.plugin,'coverage',None)
        key = (active.get('generation') if active else None,
               self.plugin.context.get('ignore_revision'),
               getattr(coverage,'revision',None), getattr(coverage,'_error',None))
        cached = getattr(self.plugin,'_summary_cache',None)
        if cached and cached[0] == key:
            return response(cached[1])
        active, groups, coverage_info = self._groups()
        result = {'report':active,
                  'summary':summary([r for g in groups if not g['historical'] for r in g['rows']],
                                    bool(active and active['metadata_complete']),
                                    bool(active and active['coverage']=='complete')),
                  'coverage': coverage_info}
        self.plugin._summary_cache = (key, result)
        return response(result)

    @guarded
    def report_validation(self, user=Depends(get_current_active_superuser)):
        actor(user)
        return response(validate_report(self.store, self.plugin.config.get('subscription_enabled')))

    @guarded
    def groups(self, generation: str | None=None, offset:int=Query(0,ge=0), limit:int=Query(50,ge=1,le=100), user=Depends(get_current_active_superuser)):
        actor(user)
        active = self.store.get('state','active')
        if not active: return response({'generation':None,'items':[],'next_offset':None,'coverage':None})
        if generation and generation != active['generation']: raise DomainError('STALE_CURSOR')
        page = self.store.list('groups:'+active['generation'], limit+1, offset)
        coverage = self._prepare_groups(page, active)
        for group in page: group.pop('rows',None)
        return response({'generation':active['generation'],'items':page[:limit],
                         'next_offset':offset+limit if len(page)>limit else None,'coverage':coverage})

    @guarded
    def group(self, key:str, user=Depends(get_current_active_superuser)):
        actor(user)
        active = self.store.get('state','active')
        group = self.store.get('groups:'+active['generation'],key) if active else None
        if not group: raise DomainError('NOT_FOUND')
        coverage = self._prepare_groups([group], active)
        return response(dict(group, coverage=coverage))

    @guarded
    def evidence(self,key:str,user=Depends(get_current_active_superuser)):
        actor(user)
        _,groups,_=self._groups()
        for group in groups:
            for row in group['rows']:
                if row['key']==key: return response(row)
        raise DomainError('NOT_FOUND')

    @guarded
    def versions(self,key:str,user=Depends(get_current_active_superuser)):
        actor(user)
        _,groups,_=self._groups()
        row=next((r for g in groups for r in g.get('rows',[]) if r.get('key')==key),None)
        if not row: raise DomainError('NOT_FOUND')
        adapter=getattr(getattr(self.plugin,'scanner',None),'emby_factory',None)
        if adapter is None: raise DomainError('STORAGE_UNAVAILABLE')
        client=adapter()
        versions=[]
        for ref in row.get('evidence_refs',[])[:20]:
            item_id=ref.get('item_id')
            if item_id is None: continue
            for source in client.media_sources(item_id):
                source['item_id']=str(item_id)
                versions.append(source)
        return response({'key':key,'count':len(versions),'versions':versions,'version_count_known':bool(versions)})

    @guarded
    def refresh_unit(self,key:str,user=Depends(get_current_active_superuser)):
        actor(user)
        return response(self.plugin.target_refresh.refresh(key), 'ACCEPTED', '仅补充正向库存证据；不据此证明其他目标缺失')

    @guarded
    def scan(self,body:ScanInput,user=Depends(get_current_active_superuser)):
        actor(user)
        if not self.plugin.get_state(): raise DomainError('PLUGIN_DISABLED')
        task=self.plugin.scanner.start(body.kind)
        self.plugin.schedule()
        return response(task,'ACCEPTED','扫描已排队，不会创建订阅')

    @guarded
    def scans(self,user=Depends(get_current_active_superuser)):
        actor(user)
        tasks=self.store.list_all('tasks')
        active=[t for t in tasks if t.get('state') in ('QUEUED','RUNNING','PAUSED')]
        if any(t.get('state') in ('QUEUED', 'RUNNING') for t in active) and hasattr(self.plugin, 'ensure_scheduled'):
            self.plugin.ensure_scheduled()
        recent=sorted((t for t in tasks if t.get('state') not in ('QUEUED','RUNNING','PAUSED')),
                      key=lambda t:t.get('created_at') or '',reverse=True)[:12]
        def brief(task):
            return {k:task.get(k) for k in ('id','kind','state','phase','generation','source_generation',
                'created_at','updated_at','requests','metadata_done','identity_done','dirty_count','code','target_key') } | {
                'error_count':len(task.get('errors') or []),
                'metadata_pending':len(task.get('metadata_queue') or []),
                'library_index':task.get('library_index',0),
                'libraries':task.get('libraries') or [],
                'offset':task.get('offset'),'total':task.get('total'),'pass_number':task.get('pass_number')}
        return response([brief(t) for t in active] + [brief(t) for t in recent])

    @guarded
    def scan_get(self,record_id:str,user=Depends(get_current_active_superuser)):
        actor(user)
        result=self.store.get('tasks',record_id)
        if not result: raise DomainError('NOT_FOUND')
        return response(result)

    @guarded
    def scan_control(self,record_id:str,body:ScanControl,user=Depends(get_current_active_superuser)):
        actor(user)
        if body.control in ('resume','retry_metadata','rebuild_report') and not self.plugin.get_state():
            raise DomainError('PLUGIN_DISABLED')
        return response(self.plugin.scanner.control(record_id,body.control))

    @guarded
    def prepare(self,body:PlanInput,user=Depends(get_current_active_superuser)):
        who=actor(user)
        active,groups,_=self._groups()
        context=self.plugin.context
        if body.scope_id and body.scope_id != context.get('scope_id'): raise DomainError('SCOPE_CHANGED')
        if body.scope_revision is not None and body.scope_revision != context.get('scope_revision'): raise DomainError('SCOPE_CHANGED')
        if body.policy_revision is not None and body.policy_revision != context.get('policy_revision'): raise DomainError('SCOPE_CHANGED')
        if not active or body.generation!=active['generation']: raise DomainError('STALE_PLAN')
        by_key={r['key']:r for g in groups for r in g['rows']}
        targets=[]
        for selection in body.targets:
            row=by_key.get(selection.key)
            if not row or row.get('ignored'): raise DomainError('INVALID_TARGET')
            if row.get('eligibility') != 'eligible': raise DomainError('INVALID_TARGET')
            if row.get('inventory_state') == 'unverified': raise DomainError('BLOCKED_UNVERIFIED')
            if body.intent=='upgrade' and row['inventory_state']!='owned': raise DomainError('RECONFIRM_REQUIRED')
            if any(n<1 for n in selection.selected_episodes): raise DomainError('INVALID_RANGE')
            target={k:row.get(k) for k in ('media_source','media_type','media_id','title','year','season')}
            target['selected_episodes']=sorted(set(selection.selected_episodes))
            targets.append(target)
        return response(self.plugin.plans.prepare(who,targets,body.intent,body.selection_mode,body.full))

    def _owned(self,namespace,record_id,user):
        who=actor(user); record=self.store.get(namespace,record_id)
        if not record or record['actor']!=who: raise DomainError('NOT_FOUND')
        return record

    @guarded
    def plan_get(self,record_id:str,user=Depends(get_current_active_superuser)):
        return response(self._owned('plans',record_id,user))

    @guarded
    def confirm(self,body:ConfirmInput,idempotency_key:str=Header(...,alias='Idempotency-Key',max_length=64),user=Depends(get_current_active_superuser)):
        who=actor(user)
        if not self.plugin.config['subscription_enabled']: raise DomainError('CAPABILITY_UNAVAILABLE')
        plan=self.store.get('plans',body.plan_id)
        if not plan or plan.get('actor')!=who: raise DomainError('NOT_FOUND')
        if plan.get('state')=='BUILDING': raise DomainError('PLAN_BUILDING')
        for item in plan.get('items',[]):
            if item.get('status')!='READY': continue
            if not self.plugin.capability_allows(item['target'],item['intent'],item.get('selection_mode'),
                                                 bool((item.get('options') or {}).get('best_version_full'))):
                raise DomainError('CAPABILITY_REVOKED')
        result=self.plugin.ledger.confirm(who,body.plan_id,body.plan_revision,body.confirmed_risk_ids,idempotency_key,self.plugin.context)
        self.plugin.schedule()
        return response(result,'ACCEPTED','已接受确认')

    @guarded
    def actions(self,user=Depends(get_current_active_superuser)):
        who=actor(user); return response([a for a in self.store.list_all('actions') if a['actor']==who])

    @guarded
    def action_get(self,record_id:str,user=Depends(get_current_active_superuser)):
        return response(self._owned('actions',record_id,user))

    @guarded
    def action_control(self,record_id:str,body:ControlInput,user=Depends(get_current_active_superuser)):
        who=actor(user)
        if body.control=='cancel_pending': return response(self.plugin.ledger.cancel_pending(who,record_id,body.expected_revision))
        return response(self.plugin.action_service.reconcile(who,record_id))

    @guarded
    def quick_actions(self, user=Depends(get_current_active_superuser)):
        who = actor(user)
        rows = QuickActionLog(self.store).recent(50)
        return response([QuickActionLog.result(row) for row in rows if row.get('actor') == who])

    @guarded
    def quick_action(self, record_id: str, user=Depends(get_current_active_superuser)):
        row = self._owned('quick_actions', record_id, user)
        return response(QuickActionLog.result(row))

    def _quick_target_rows(self, target):
        if target['media_type'] != 'tv':
            return []
        active = self.store.get('state', 'active') or {}
        if not active.get('generation'):
            return []
        group = self.store.get('groups:' + active['generation'],
                               f"tv:{target['media_id']}:{target['season']}")
        if not group:
            return []
        self._prepare_groups([group], active)
        return [row for row in group.get('rows', []) if not row.get('ignored')
                and row.get('eligibility') == 'eligible'
                and row.get('inventory_state') in ('missing', 'unverified')]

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
            missing = self._quick_target_rows(target)
            if missing:
                uncovered = [row.get('episode') for row in missing
                             if not any(_episode_covered(row.get('episode'), sub) for sub in active_matches)]
                if uncovered:
                    eps = ', '.join(f'E{int(e):02d}' for e in uncovered[:12] if e is not None)
                    return ('CONFLICT_EXISTING_RANGE', first.get('id'),
                            f'现有订阅未覆盖 {eps or "当前缺口"}；请在 MP 管理订阅中核对范围，本次未修改')
            elif any(any(row.get(k) not in (None, '', 0) for k in ('start_episode', 'total_episode', 'episode_group')) for row in active_matches):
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
            unique.append(dict(target.model_dump(), media_source=source, media_id=str(target.media_id), season=season))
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
                                # MP's public add() returns an existing ID too.
                                # exist_ok controls failure notification, not dedup.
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
                            # After entering the write boundary, a lost response
                            # is not proof of failure and must never be resent.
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
            # An explicit user operation may refresh host state.  UI reads do
            # not wait for this request and never perform this network call.
            try:
                if reader and hasattr(reader, 'list_all'):
                    coverage.accept_snapshot(reader.list_all())
            except Exception:
                pass
            coverage.invalidate()
        self.plugin._summary_cache = None
        self.plugin._catalog_cache = None
        self.plugin._quick_sub_rev = getattr(self.plugin, '_quick_sub_rev', 0) + 1
        if hasattr(self.plugin, 'schedule_catalog'):
            self.plugin.schedule_catalog(delay=1)
        logger.info(f'[MediaGaps] quick batch={batch_id} phase=complete created={result["created"]} skipped={result["skipped"]} failed={result["failed"]} unknown={result["unknown"]} conflicts={result["conflicts"]}')
        return response(result, 'OK', f'已创建 {result["created"]} 项订阅，跳过 {result["skipped"]} 项，待处理 {result["failed"]} 项')

    @guarded
    def rules(self,user=Depends(get_current_active_superuser)):
        actor(user); return response(self.store.list_all('rules'))

    @guarded
    def rule_add(self,body:RuleInput,user=Depends(get_current_active_superuser)):
        actor(user)
        _,groups,_=self._groups()
        valid=set()
        for g in groups:
            valid.add(('collection',g['key']))
            if g['key'].startswith('tv:'):
                valid.add(('season',g['key']))
            for r in g['rows']:
                title=f"{r['media_source']}:{r['media_type']}:{r['media_id']}"
                valid.update((('title',title),('unit',r['key'])))
                if r['season'] is not None: valid.add(('season',f"{title}:{r['season']}"))
        active=self.store.get('state','active')
        diagnostics=self.store.get('diagnostics',active['generation'],{'items':[]})['items'] if active else []
        valid.update(('diagnostic', row['code']) for row in diagnostics)
        if (body.kind,body.target) not in valid: raise DomainError('INVALID_TARGET')
        record=dict(body.model_dump(),id=uuid.uuid4().hex,active=True,created_at=utcnow())
        with self.store.transaction() as tx: tx.put('rules',record['id'],record)
        self._invalidate_ignore_caches()
        return response(record)

    @guarded
    def rule_add_batch(self, body: BatchRuleInput, user=Depends(get_current_active_superuser)):
        actor(user)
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
    def rule_delete(self,record_id:str,user=Depends(get_current_active_superuser)):
        actor(user)
        with self.store.transaction() as tx:
            rule=tx.get('rules',record_id)
            if not rule: raise DomainError('NOT_FOUND')
            rule['active']=False
            tx.put('rules',record_id,rule)
        self._invalidate_ignore_caches()
        return response(rule)

    @guarded
    def todos(self,user=Depends(get_current_active_superuser)):
        actor(user); return response(self.store.list_all('todos'))

    @guarded
    def todo_add(self,body:TodoInput,user=Depends(get_current_active_superuser)):
        who=actor(user)
        _,groups,_=self._groups()
        by_key={r['key']:r for g in groups for r in g['rows']}
        for target in body.targets:
            if target.key not in by_key or by_key[target.key].get('ignored'):
                raise DomainError('INVALID_TARGET')
        record=dict(body.model_dump(),id=uuid.uuid4().hex,actor=who,revision=1,created_at=utcnow())
        with self.store.transaction() as tx: tx.put('todos',record['id'],record)
        return response(record)

    @guarded
    def todo_patch(self,record_id:str,body:TodoPatch,user=Depends(get_current_active_superuser)):
        record=self._owned('todos',record_id,user)
        if body.targets is not None:
            _,groups,_=self._groups()
            by_key={r['key']:r for g in groups for r in g['rows']}
            for target in body.targets:
                if target.key not in by_key or by_key[target.key].get('ignored'):
                    raise DomainError('INVALID_TARGET')
        if body.intent is not None: record['intent']=body.intent
        if body.targets is not None: record['targets']=[t.model_dump() for t in body.targets]
        record['revision']=int(record.get('revision',1))+1
        record['updated_at']=utcnow()
        with self.store.transaction() as tx: tx.put('todos',record_id,record)
        return response(record)

    @guarded
    def subscriptions(self,user=Depends(get_current_active_superuser)):
        actor(user)
        coverage=getattr(self.plugin,'coverage',None)
        if coverage is None: return response({'active':[],'error':'COVERAGE_UNAVAILABLE'})
        return response(coverage.snapshot(self.plugin.config.get('mp_overlay_ttl_seconds',60)))

    @guarded
    def todo_delete(self,record_id:str,user=Depends(get_current_active_superuser)):
        self._owned('todos',record_id,user)
        with self.store.transaction() as tx: tx.remove('todos',record_id)
        return response()

    @guarded
    def diagnostics(self,offset:int=Query(0,ge=0),limit:int=Query(100,ge=1,le=200),user=Depends(get_current_active_superuser)):
        actor(user)
        active=self.store.get('state','active')
        rows = self.store.get('diagnostics',active['generation'],{'items':[]})['items'] if active else []
        return response({'items':rows[offset:offset+limit], 'total':len(rows),
                         'counts':dict(Counter(r['code'] for r in rows)),
                         'next_offset':offset+limit if offset+limit<len(rows) else None})

    @guarded
    def suspects(self,user=Depends(get_current_active_superuser)):
        actor(user)
        return response(build_suspects(self.store))

    @guarded
    def cache_cleanup(self,body:CleanupInput,user=Depends(get_current_active_superuser)):
        actor(user)
        result=cleanup_generations(self.store,body.keep_generations)
        result['expired_idempotency']=cleanup_idempotency(self.store,self.plugin.config['idempotency_keep_days'])
        cache=getattr(getattr(self.plugin,'scanner',None),'cache',None)
        result['expired_metadata_cache']=cache.cleanup_expired() if cache else 0
        return response(result)

    @guarded
    def diagnostics_bundle(self,user=Depends(get_current_active_superuser)):
        actor(user)
        return response(build_bundle(self.plugin))

    @guarded
    def metadata_progress(self,user=Depends(get_current_active_superuser)):
        actor(user)
        tasks=self.store.list_all('tasks')
        active=next((t for t in tasks if t.get('state') in ('QUEUED','RUNNING','PAUSED')),None)
        cache=getattr(getattr(self.plugin,'scanner',None),'cache',None)
        return response({'task':active, 'tasks':active is not None and [active] or [],
                         'cache':cache.cached_stats(30) if cache else {'total':0,'expired':0},
                         'poll_state':self.store.get('state','poll_state',{}) or {}})
