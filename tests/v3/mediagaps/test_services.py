import unittest
from unittest.mock import Mock
import bootstrap
import test_recovery as fixtures
from test_domain import item
from mediagaps.services.scanning import ScanService
from mediagaps.services.plans import PlanService, ActionService
from mediagaps.services.validation import validate_report
from mediagaps.domain.models import DomainError
from mediagaps.config import DEFAULTS


class ServiceTests(unittest.TestCase):
    setUp=fixtures.LedgerTests.setUp
    tearDown=fixtures.LedgerTests.tearDown
    plan=fixtures.LedgerTests.plan
    confirm=fixtures.LedgerTests.confirm
    def test_plan_does_not_call_creator(self):
        check=Mock(return_value={'status':'READY','snapshot_hash':'h'})
        caps={k:{'status':'verified'} for k in ('create_movie_gap','authorization','read_subscriptions','target_recheck')}
        service=PlanService(self.ledger,check,caps,self.context)
        target={'media_source':'themoviedb','media_type':'movie','media_id':'101','title':'Test'}
        plan=service.prepare(self.actor,[target],'fill_gap')
        self.assertEqual(plan['items'][0]['status'],'READY')
        self.assertEqual(self.store.list('actions'),[])

    def test_unverified_capabilities_block_before_preflight(self):
        check=Mock()
        caps={k:{'status':'unverified'} for k in ('create_movie_gap','authorization','read_subscriptions','target_recheck')}
        service=PlanService(self.ledger,check,caps,self.context)
        target={'media_source':'themoviedb','media_type':'movie','media_id':'101','title':'Test'}
        plan=service.prepare(self.actor,[target],'fill_gap')
        self.assertEqual(plan['items'][0]['status'],'BLOCKED_UNVERIFIED')
        self.assertEqual(plan['items'][0]['code'],'CAPABILITY_UNAVAILABLE')
        check.assert_not_called()

    def test_plan_records_scope_and_policy_revisions(self):
        context={'instance':'test','scope_id':'scope-1','scope_revision':3,'policy_revision':2}
        check=Mock(return_value={'status':'READY','snapshot_hash':'h'})
        caps={k:{'status':'verified'} for k in ('create_movie_gap','authorization','read_subscriptions','target_recheck')}
        service=PlanService(self.ledger,check,caps,context)
        target={'media_source':'themoviedb','media_type':'movie','media_id':'101','title':'Test'}
        plan=service.prepare(self.actor,[target],'fill_gap')
        self.assertEqual(plan['scope_id'],'scope-1')
        self.assertEqual(plan['scope_revision'],3)
        self.assertEqual(plan['policy_revision'],2)

    def test_large_plan_builds_one_target_per_slice(self):
        check=Mock()
        caps={k:{'status':'unverified'} for k in ('create_movie_gap','authorization','read_subscriptions','target_recheck')}
        service=PlanService(self.ledger,check,caps,self.context)
        targets=[{'media_source':'themoviedb','media_type':'movie','media_id':str(100+i),'title':'T'} for i in range(21)]
        plan=service.prepare(self.actor,targets,'fill_gap')
        self.assertEqual(plan['state'],'BUILDING')
        self.assertEqual(plan['items'],[])
        for _ in range(21):
            self.assertTrue(service.tick())
        current=self.store.get('plans',plan['id'])
        self.assertEqual(current['state'],'READY')
        self.assertIsNone(current['pending'])
        self.assertEqual(len(current['items']),21)
        check.assert_not_called()

    def test_reconcile_does_not_revive_concurrently_cancelled_item(self):
        target={'media_source':'themoviedb','media_type':'movie','media_id':'101','title':'Test'}
        with self.store.transaction() as tx:
            tx.put('actions','a',{'id':'a','actor':self.actor,'revision':1,'context':self.context,
                                  'items':[{'state':'UNKNOWN','target':target,'target_key':'k'}]})
        class Reader:
            def matching(inner, target):
                with self.store.transaction() as tx:
                    action=tx.get('actions','a')
                    action['revision'] += 1
                    action['items'][0]['state']='CANCELLED'
                    tx.put('actions','a',action)
                return [{'id': 9}]
        service=ActionService(self.ledger,Mock(),Mock(),Reader(),self.context,lambda a:True,lambda:True)
        result=service.reconcile(self.actor,'a')
        self.assertEqual(result['items'][0]['state'],'CANCELLED')
        self.assertGreaterEqual(result['revision'],3)

    def test_action_timeout_never_retried(self):
        p=self.plan()
        p['items'][0].update(snapshot_hash='h',intent='fill_gap',target={'media_type':'movie'})
        with self.store.transaction() as tx:tx.put('plans',p['id'],p)
        action=self.confirm(p)
        creator=Mock();creator.create_confirmed.side_effect=TimeoutError()
        reader=Mock();reader.matching.return_value=[]
        service=ActionService(self.ledger,lambda *a:{'status':'READY','snapshot_hash':'h'},creator,reader,self.context,lambda _:True,lambda:True)
        service.execute_one(action['id']);service.execute_one(action['id']);service.reconcile(self.actor,action['id'])
        self.assertEqual(creator.create_confirmed.call_count,1)
        self.assertEqual(self.store.get('actions',action['id'])['state'],'RECONCILING')

    def test_action_existing_subscription_blocks_create(self):
        p=self.plan();p['items'][0].update(snapshot_hash='h',intent='fill_gap')
        with self.store.transaction() as tx:tx.put('plans',p['id'],p)
        action=self.confirm(p);creator=Mock();reader=Mock();reader.matching.return_value=[{'id':1}]
        service=ActionService(self.ledger,lambda *a:{'status':'READY','snapshot_hash':'h'},creator,reader,self.context,lambda _:True,lambda:True)
        service.execute_one(action['id'])
        creator.create_confirmed.assert_not_called()
        self.assertEqual(self.store.get('actions',action['id'])['items'][0]['state'],'CONFLICT')

    def test_action_tick_executes_one_item_per_slice(self):
        p=self.plan(('movie:1','movie:2'))
        for item in p['items']:
            item.update(snapshot_hash='h',intent='fill_gap',target={'media_type':'movie'})
        with self.store.transaction() as tx:tx.put('plans',p['id'],p)
        action=self.confirm(p)
        creator=Mock();creator.create_confirmed.return_value=('host-1',None)
        reader=Mock();reader.matching.return_value=[]
        service=ActionService(self.ledger,lambda *a:{'status':'READY','snapshot_hash':'h'},
            creator,reader,self.context,lambda _:True,lambda:True)
        self.assertTrue(service.tick())
        self.assertEqual(creator.create_confirmed.call_count,1)
        self.assertEqual(self.store.get('actions',action['id'])['items'][0]['state'],'UNKNOWN')
        self.assertTrue(service.tick())
        self.assertEqual(creator.create_confirmed.call_count,2)
        self.assertFalse(service.tick())
        self.assertEqual(creator.create_confirmed.call_count,2)
        self.assertEqual(self.store.get('actions',action['id'])['state'],'RECONCILING')

    def test_disabled_action_tick_never_calls_creator(self):
        p=self.plan();p['items'][0].update(snapshot_hash='h',intent='fill_gap',target={'media_type':'movie'})
        with self.store.transaction() as tx:tx.put('plans',p['id'],p)
        action=self.confirm(p)
        creator=Mock();reader=Mock();reader.matching.return_value=[]
        service=ActionService(self.ledger,lambda *a:{'status':'READY','snapshot_hash':'h'},
            creator,reader,self.context,lambda _:False,lambda:False)
        self.assertTrue(service.tick())
        creator.create_confirmed.assert_not_called()
        self.assertEqual(self.store.get('actions',action['id'])['items'][0]['state'],'CONFLICT')

    def scanner(self,fail=False,stop=lambda:False):
        emby=Mock();emby.server.return_value={'id':'srv','name':'Test','version':'fixture'}
        emby.libraries.return_value=[{'id':'a'},{'id':'b'}]
        def page(server,lib,offset,count):
            if fail and lib=='b': raise DomainError('UPSTREAM_HTTP_403')
            return {'Items':[item('1',library_ids=[lib])], 'TotalRecordCount':1}
        emby.page.side_effect=page
        metadata=Mock();metadata.title.return_value={'id':101,'title':'Fixture','release_date':'2020-01-01'}
        with self.store.transaction() as tx:tx.put('state','context',self.context)
        return ScanService(self.store,lambda:emby,lambda:metadata,dict(DEFAULTS),self.context,stop)

    def run_scan(self,scanner):
        task=scanner.start()
        for _ in range(20):
            current=self.store.get('tasks',task['id'])
            if current['state'] in ('FAILED','SUCCEEDED','CANCELLED'):return current
            current['not_before']=0
            with self.store.transaction() as tx:tx.put('tasks',task['id'],current)
            scanner.tick()
        self.fail('scan did not terminate')

    def test_scan_publishes_consistent_generation(self):
        task=self.run_scan(self.scanner())
        self.assertEqual(task['state'],'SUCCEEDED')
        active=self.store.get('state','active')
        self.assertEqual(active['generation'],task['generation'])
        groups=self.store.list('groups:'+active['generation'])
        self.assertEqual(groups[0]['rows'][0]['inventory_state'],'owned')
        self.assertEqual(groups[0]['rows'][0]['evidence_refs'][0]['library_ids'],['a','b'])

    def test_scan_failure_preserves_old_generation(self):
        with self.store.transaction() as tx:tx.put('state','active',{'generation':'old'})
        task=self.run_scan(self.scanner(fail=True))
        self.assertEqual(task['state'],'FAILED')
        self.assertEqual(self.store.get('state','active'),{'generation':'old'})

    def test_scan_restart_does_not_resume_old_offset(self):
        scanner=self.scanner();task=scanner.start()
        with self.store.transaction() as tx:
            task.update(phase='inventory',offset=400,state='RUNNING');tx.put('tasks',task['id'],task)
        scanner.recover()
        self.assertEqual(self.store.get('tasks',task['id'])['state'],'CANCELLED')

    def test_scan_equivalent_start_returns_existing(self):
        scanner=self.scanner()
        self.assertEqual(scanner.start()['id'],scanner.start()['id'])

    def test_scan_cancel_never_publishes(self):
        scanner=self.scanner();task=scanner.start();scanner.control(task['id'],'cancel');scanner.tick()
        self.assertIsNone(self.store.get('state','active'))

    def test_metadata_retry_preserves_published_report_until_finished(self):
        scanner=self.scanner()
        old=self.run_scan(scanner)
        old['errors']=[{'code':'METADATA_PENDING','work':{'kind':'title','key':'themoviedb:movie:101'}}]
        with self.store.transaction() as tx: tx.put('tasks',old['id'],old)
        retry=scanner.control(old['id'],'retry_metadata')
        self.assertNotEqual(retry['generation'],old['generation'])
        self.assertEqual(self.store.get('state','active')['generation'],old['generation'])
        for _ in range(5):
            current=self.store.get('tasks',retry['id']);current['not_before']=0
            with self.store.transaction() as tx: tx.put('tasks',retry['id'],current)
            scanner.tick()
        self.assertEqual(self.store.get('tasks',retry['id'])['state'],'SUCCEEDED')
        self.assertEqual(self.store.get('state','active')['inventory_generation'],old['generation'])
        group=self.store.list('groups:'+retry['generation'])[0]
        self.assertEqual(group['rows'][0]['inventory_state'],'owned')
        self.assertEqual(self.store.list('actions'),[])

    def test_metadata_retry_rejects_unresolvable_legacy_error(self):
        scanner=self.scanner();old=self.run_scan(scanner)
        old['errors']=[{'code':'METADATA_PENDING','target':'not-an-indexed-title'}]
        with self.store.transaction() as tx:tx.put('tasks',old['id'],old)
        with self.assertRaises(DomainError) as error:scanner.retry_metadata(old['id'])
        self.assertEqual(error.exception.code,'FRESH_SCAN_REQUIRED')
        self.assertEqual(len(self.store.list('tasks')),1)

    def test_validation_counts_unique_items_and_keeps_coverage_separate(self):
        task=self.run_scan(self.scanner())
        audit=validate_report(self.store)
        self.assertEqual(audit['inventory_items'],1)
        self.assertEqual(audit['library_count'],2)
        self.assertTrue(audit['inventory_pages_finished'])
        self.assertTrue(audit['count_invariant'])
        self.assertTrue(audit['metadata_complete'])
        self.assertIsNone(audit['summary']['completion'])
        self.assertFalse(audit['subscription_enabled'])

    def test_report_rebuild_uses_existing_metadata_and_new_inventory_contract(self):
        scanner=self.scanner();old=self.run_scan(scanner)
        with self.store.transaction() as tx:
            old['server']['version']='4.10.2.0';tx.put('tasks',old['id'],old)
            for ns in ('items:'+old['generation'],'title_items:'+old['generation']):
                for row in tx.list(ns):
                    if ns.startswith('items:'):
                        row.pop('LocationType');tx.put(ns,row['Id'],row)
                    else:
                        for entry in row['items']:entry.pop('LocationType',None)
                        tx.put(ns,'themoviedb:movie:101',row)
        task=scanner.rebuild_report(old['id'])
        self.assertEqual(self.store.get('state','active')['generation'],old['generation'])
        for _ in range(5):
            current=self.store.get('tasks',task['id']);current['not_before']=0
            with self.store.transaction() as tx:tx.put('tasks',task['id'],current)
            scanner.tick()
        active=self.store.get('state','active')
        self.assertEqual(active['generation'],task['generation'])
        audit=validate_report(self.store)
        self.assertEqual(audit['summary']['owned'],1)
        self.assertEqual(audit['summary']['missing'],0)
        self.assertEqual(audit['requests'],0)
        self.assertEqual(audit['diagnostic_counts'],{})

if __name__=='__main__':unittest.main()
