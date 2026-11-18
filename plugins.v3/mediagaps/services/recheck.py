"""Bounded full-scope target recheck: two stable enumerations, never provider-filter absence."""
import uuid
from ..domain.models import DomainError
from .ledger import digest, utcnow
from .polling import validate_page


def topology(libraries):
    return sorted((x['id'], x.get('type', 'mixed')) for x in libraries)


def semantic(item):
    return {k:v for k,v in item.items() if k not in ('observed_at','library_ids')}


# Audited local 3.2.5 -> 3.2.6 sources: inventory, metadata, storage,
# authentication and scheduling interfaces are unchanged. This exception only
# permits a NEW full inventory recheck against retained expected metadata.
# It must never authorize subscription actions or reuse old negative evidence.
READ_ONLY_HOST_TRANSITIONS = {
    ('3c1ac117eb892025f4cb12b91460bb61614ee84619f99abcfa7c5af3c1d9504a',
     'da5e665121075be4f8412d2cb6469a0a18da2876bf01e4a4654627130ed63763'),
}


def compatible_recheck_context(old, current):
    if old == current:
        return True
    if ((old.get('host_fingerprint'), current.get('host_fingerprint')) in READ_ONLY_HOST_TRANSITIONS
            and {k:v for k,v in old.items() if k!='host_fingerprint'} ==
                {k:v for k,v in current.items() if k!='host_fingerprint'}):
        return True
    # Legacy 0.1.x/0.2.x contexts predate scope/policy/ignore revisions.
    # A full read-only recheck may safely upgrade those contexts: it verifies
    # server, access and library topology again and publishes under the current
    # context. Scope identity/revision mismatch is still rejected.
    if old.get('instance') != current.get('instance'):
        return False
    if old.get('contract') != current.get('contract'):
        return False
    if old.get('host_fingerprint') != current.get('host_fingerprint'):
        # A host/package update changes the fingerprint and its derived
        # scope_id. A read-only two-pass recheck is still safe: it verifies
        # server, access and library topology again and publishes under the
        # new context. Require the same known scope revision; capability and
        # action gates are checked separately.
        return (old.get('scope_revision') is not None
                and current.get('scope_revision') is not None
                and old['scope_revision'] == current['scope_revision'])
    if old.get('scope_id') and current.get('scope_id') and old['scope_id'] != current['scope_id']:
        return False
    if old.get('scope_revision') is not None and current.get('scope_revision') is not None \
            and old['scope_revision'] != current['scope_revision']:
        return False
    return True


class TargetRecheck:
    def __init__(self, scanner):
        self.scanner = scanner
        self.store = scanner.store

    def start(self):
        with self.store.transaction() as tx:
            active = tx.get('state','active')
            if not active: raise DomainError('REPORT_REQUIRED')
            if any(t['state'] in ('RUNNING','QUEUED','PAUSED') for t in tx.list_all('tasks')):
                raise DomainError('SCAN_ALREADY_ACTIVE')
            old = next((t for t in tx.list_all('tasks') if t['generation']==active['generation']),None)
            if old is None and active.get('partial'):
                # Cold-start partial generations are snapshots of a still
                # running baseline. After restart, recover its inventory task
                # rather than making the visible partial report unrefreshable.
                old = next((t for t in tx.list_all('tasks')
                            if t.get('generation') == active.get('inventory_generation')), None)
            if not old or not compatible_recheck_context(old['context'], self.scanner.context):
                raise DomainError('SCOPE_CHANGED')
            # A new attempt must not inherit old errors, progress counters,
            # completion markers or metadata retry phases. The source report
            # remains untouched until this attempt publishes atomically.
            task = dict(id=uuid.uuid4().hex, generation=uuid.uuid4().hex,
                        context=dict(self.scanner.context), source_context=dict(old['context']),
                        kind='target_refresh', state='QUEUED', phase='recheck_server',
                        source_generation=active['generation'], created_at=utcnow(),
                        server=dict(old['server']), libraries=list(old['libraries']),
                        requests=0, not_before=0, library_index=0, offset=0, total=None,
                        pass_number=1, coverage_pages=[], metadata_queue=[], rebuild_offset=0,
                        metadata_done=0, metadata_errors=0, metadata_warnings=[], errors=[],
                        dirty_snapshot={row['target']: row.get('revision', 0)
                                        for row in tx.list_all('dirty') if row.get('target')},
                        retry_metadata_work=[dict(error['work']) for error in old.get('errors', [])
                                             if isinstance(error.get('work'), dict)])
            task['inventory_generation']=task['generation']
            task['inventory_observed_at']=task['created_at']
            tx.put('tasks',task['id'],task)
            return task

    def _server(self, task, adapter):
        server=adapter.server()
        if any(server.get(k)!=task['server'].get(k) for k in ('id','version')):
            raise DomainError('SERVER_BASELINE_CHANGED')
        if server['version']!='4.10.2.0': raise DomainError('EMBY_CONTRACT_UNVERIFIED')

    def _libraries(self, task, adapter):
        libraries=adapter.libraries()
        if not libraries or topology(libraries)!=topology(task['libraries']):
            raise DomainError('LIBRARY_TOPOLOGY_CHANGED')

    def step(self, task):
        adapter=self.scanner.emby_factory()
        phase=task['phase']
        task['requests']+=1
        if phase=='recheck_server':
            self._server(task,adapter);task['phase']='recheck_access'
        elif phase=='recheck_access':
            task['access_scope']=adapter.access_scope();task['phase']='recheck_libraries'
        elif phase=='recheck_libraries':
            self._libraries(task,adapter);task['phase']='recheck_inventory'
        elif phase=='recheck_inventory':
            self.page(task,adapter)
        elif phase=='recheck_between':
            self._libraries(task,adapter)
            task.update(pass_number=2,library_index=0,offset=0,total=None,phase='recheck_inventory')
        elif phase=='recheck_final_server':
            self._server(task,adapter);task['phase']='recheck_final_access'
        elif phase=='recheck_final_access':
            if adapter.access_scope()!=task['access_scope']: raise DomainError('EMBY_SCOPE_CHANGED')
            task['phase']='recheck_final_libraries'
        elif phase=='recheck_final_libraries':
            self._libraries(task,adapter)
            task['recheck_completed']=utcnow();task['phase']='publish'
        else:
            raise DomainError('INVALID_STATE')

    def page(self, task, adapter):
        library=task['libraries'][task['library_index']]['id']
        page=adapter.page(task['server']['id'],library,task['offset'],self.scanner.config['emby_page_size'],scoped=True)
        total=validate_page(page,task['offset'],task['total'])
        generation=task['generation'];pass_number=task['pass_number']
        seen_ns=f'recheck_seen:{generation}:{pass_number}'
        first_ns='recheck_first:'+generation
        with self.store.transaction() as tx:
            for item in page['Items']:
                key=library+':'+str(item['Id'])
                if tx.get(seen_ns,key): raise DomainError('PAGINATION_DRIFT')
                fingerprint=digest(semantic(item))
                tx.put(seen_ns,key,{'hash':fingerprint})
                if pass_number==1:
                    tx.put(first_ns,key,{'hash':fingerprint})
                elif tx.get(first_ns,key)!={'hash':fingerprint}:
                    raise DomainError('INVENTORY_CHANGED_DURING_RECHECK')
                else:
                    previous=tx.get('items:'+generation,item['Id'])
                    if previous:
                        if semantic(previous)!=semantic(item): raise DomainError('PAGINATION_DRIFT')
                        item['library_ids']=sorted(set(previous['library_ids'])|set(item['library_ids']))
                    tx.put('items:'+generation,item['Id'],item)
            if task['offset']+len(page['Items'])==total:
                coverage={'library_id':library,'total':total,'pass':pass_number}
                if pass_number==2:
                    before=next(c for c in task['coverage_pages'] if c['library_id']==library and c['pass']==1)
                    if before['total']!=total: raise DomainError('INVENTORY_CHANGED_DURING_RECHECK')
                task['coverage_pages'].append(coverage)
        task['offset']+=len(page['Items']);task['total']=total
        if task['offset']==total:
            task['library_index']+=1;task['offset']=0;task['total']=None
            if task['library_index']==len(task['libraries']):
                if pass_number==1: task['phase']='recheck_between'
                else:
                    task['negative_evidence']={'method':'two-pass-global-items-v2','started_at':task['created_at'],
                        'inventory_finished_at':utcnow(),'scope_hash':digest(topology(task['libraries'])),
                        'libraries':task['coverage_pages'],'access_scope':task['access_scope'],
                        'server_id':task['server']['id'],'metadata_generation':task['source_generation']}
                    task['phase']='identity_queue'
