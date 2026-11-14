from functools import wraps
from typing import Any, Literal
import time
import uuid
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
from .services.ledger import digest, utcnow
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
    keep_generations: int = Field(default=2, ge=2, le=10)

def actor(user):
    if not user.is_superuser or not user.name: raise HTTPException(403, '仅限已登录的超级用户')
    return {'id': str(user.id), 'name': user.name}


class API:
    def __init__(self, plugin): self.plugin = plugin

    @property
    def store(self):
        if not self.plugin.store: raise DomainError('STORAGE_UNAVAILABLE')
        return self.plugin.store

    def routes(self):
        declarations = [
            ('GET','health',self.health), ('GET','capabilities',self.capabilities),
            ('GET','settings',self.settings), ('PUT','settings',self.settings_update),
            ('POST','settings',self.settings_update), ('GET','libraries',self.libraries),
            ('GET','reports/summary',self.report_summary), ('GET','reports/groups',self.groups),
            ('GET','reports/validation',self.report_validation),
            ('GET','reports/groups/{key}',self.group), ('GET','units/{key}/evidence',self.evidence),
            ('GET','units/{key}/versions',self.versions),
            ('POST','units/{key}/refresh',self.refresh_unit),
            ('POST','scans',self.scan), ('GET','scans',self.scans), ('GET','scans/{record_id}',self.scan_get),
            ('POST','scans/{record_id}/controls',self.scan_control),
            ('POST','action-plans',self.prepare), ('GET','action-plans/{record_id}',self.plan_get),
            ('POST','actions',self.confirm), ('GET','actions',self.actions), ('GET','actions/{record_id}',self.action_get),
            ('POST','actions/{record_id}/controls',self.action_control),
            ('GET','ignore-rules',self.rules), ('POST','ignore-rules',self.rule_add), ('DELETE','ignore-rules/{record_id}',self.rule_delete),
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

    def _prepare_groups(self, groups, active):
        rules = self.store.list_all('rules')
        for group in groups:
            for row in group['rows']:
                row['ignored'] = is_ignored(row,rules,group['key'])
                row['diagnostic_ignored'] = ignored_diagnostics(row,rules)
        coverage = getattr(self.plugin, 'coverage', None)
        coverage_info = coverage.overlay(groups, self.plugin.config.get('mp_overlay_ttl_seconds', 60)) if coverage else None
        for group in groups:
            group['summary'] = summary(group['rows'], active['metadata_complete'], active['coverage']=='complete')
        return coverage_info

    def _groups(self):
        active = self.store.get('state','active')
        if not active: return None, [], None
        groups = self.store.list('groups:'+active['generation'],100000)
        coverage_info = self._prepare_groups(groups, active)
        return active, groups, coverage_info

    @guarded
    def report_summary(self, user=Depends(get_current_active_superuser)):
        actor(user)
        active = self.store.get('state','active')
        coverage = getattr(self.plugin,'coverage',None)
        key = (active.get('generation') if active else None,
               self.plugin.context.get('ignore_revision'),
               getattr(coverage,'_error',None))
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
        recent=sorted((t for t in tasks if t.get('state') not in ('QUEUED','RUNNING','PAUSED')),
                      key=lambda t:t.get('created_at') or '',reverse=True)[:12]
        def brief(task):
            return {k:task.get(k) for k in ('id','kind','state','phase','generation','source_generation',
                'created_at','updated_at','requests','metadata_done','dirty_count','code','target_key') } | {
                'error_count':len(task.get('errors') or []),
                'metadata_pending':len(task.get('metadata_queue') or []),
                'library_index':task.get('library_index',0),
                'libraries':task.get('libraries') or [],
                'offset':task.get('offset'),'total':task.get('total'),'pass_number':task.get('pass_number')}
        return response(active + [brief(t) for t in recent])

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
    def rules(self,user=Depends(get_current_active_superuser)):
        actor(user); return response(self.store.list_all('rules'))

    @guarded
    def rule_add(self,body:RuleInput,user=Depends(get_current_active_superuser)):
        actor(user)
        _,groups,_=self._groups()
        valid=set()
        for g in groups:
            valid.add(('collection',g['key']))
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
        if hasattr(self.plugin, 'bump_ignore_revision'): self.plugin.bump_ignore_revision()
        return response(record)

    @guarded
    def rule_delete(self,record_id:str,user=Depends(get_current_active_superuser)):
        actor(user)
        with self.store.transaction() as tx:
            rule=tx.get('rules',record_id)
            if not rule: raise DomainError('NOT_FOUND')
            rule['active']=False
            tx.put('rules',record_id,rule)
        if hasattr(self.plugin, 'bump_ignore_revision'): self.plugin.bump_ignore_revision()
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
