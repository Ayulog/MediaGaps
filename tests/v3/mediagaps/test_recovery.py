import tempfile
import unittest
import uuid
import shutil
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import create_engine, update
import bootstrap
from mediagaps.storage.store import Store
from mediagaps.services.ledger import Ledger
from mediagaps.services.polling import advance_watermark, enqueue_dirty, complete_dirty, validate_page
from mediagaps.domain.models import DomainError


class _TempDir:
    """Temporary directory with inherited Windows ACLs.

    tempfile.TemporaryDirectory creates a protected 0700 DACL on this host;
    the confined test process cannot open SQLite files inside it. A plain
    mkdir inherits the workspace ACL. Cleanup errors are ignored because the
    sandbox may also deny chmod/rmtree.
    """
    def __init__(self):
        self.name = str(Path(tempfile.gettempdir()) / ('mediagaps-' + uuid.uuid4().hex))
        Path(self.name).mkdir(parents=True, exist_ok=True)

    def cleanup(self):
        shutil.rmtree(self.name, ignore_errors=True)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp=_TempDir()
        self.engine=create_engine('sqlite:///'+str(Path(self.temp.name)/'ledger.sqlite'))
        self.store=Store(self.engine);self.clock=[100]
        self.ledger=Ledger(self.store,lambda:self.clock[0]);self.actor={'id':'1','name':'owner'}
        self.context={'instance':'test','scope':1}

    def tearDown(self): self.engine.dispose();self.temp.cleanup()

    def plan(self,targets=('movie:1',)):
        return self.ledger.prepare(self.actor,self.context,[{'target_key':t,'target':{},'status':'READY','options':{}} for t in targets],['host_followup'])

    def confirm(self,plan,key=None,risks=None,context=None):
        return self.ledger.confirm(self.actor,plan['id'],1,risks if risks is not None else ['host_followup'],key or str(uuid.uuid4()),context or self.context)

    def test_unconfirmed_zero_actions(self):
        self.plan();self.ledger.recover()
        self.assertEqual(self.store.list('actions'),[])

    def test_double_click_returns_same_action(self):
        p=self.plan();key=str(uuid.uuid4())
        with ThreadPoolExecutor(2) as pool: results=list(pool.map(lambda _:self.confirm(p,key),range(2)))
        self.assertEqual(results[0]['id'],results[1]['id'])
        self.assertEqual(len(self.store.list('actions')),1)

    def test_same_key_different_request_rejected(self):
        key=str(uuid.uuid4());p=self.plan();self.confirm(p,key)
        with self.assertRaisesRegex(DomainError,'IDEMPOTENCY_MISMATCH'):self.confirm(self.plan(('movie:2',)),key)

    def test_plan_consumed_once_across_keys(self):
        p=self.plan();self.confirm(p)
        with self.assertRaisesRegex(DomainError,'STALE_PLAN'):self.confirm(p)

    def test_plan_expiry_and_context(self):
        p=self.plan();self.clock[0]=221
        with self.assertRaisesRegex(DomainError,'STALE_PLAN'):self.confirm(p)
        p=self.plan()
        with self.assertRaisesRegex(DomainError,'SCOPE_CHANGED'):self.confirm(p,context={'scope':2})

    def test_risks_must_match(self):
        with self.assertRaisesRegex(DomainError,'RISK_CONFIRMATION_REQUIRED'):self.confirm(self.plan(),risks=[])

    def test_plan_bound_to_authenticated_actor(self):
        p=self.plan()
        with self.assertRaisesRegex(DomainError,'NOT_FOUND'):
            self.ledger.confirm({'id':'2','name':'other'},p['id'],1,['host_followup'],str(uuid.uuid4()),self.context)
        self.assertEqual(self.store.list('actions'),[])

    def test_atomic_rollback(self):
        with self.assertRaises(RuntimeError):
            with self.store.transaction() as tx:
                tx.put('test','one',{'x':1});raise RuntimeError()
        self.assertIsNone(self.store.get('test','one'))

    def test_unknown_survives_restart_and_blocks_new_plan(self):
        a=self.confirm(self.plan());self.ledger.claim(a['id'],0)
        self.ledger=Ledger(Store(self.engine),lambda:10000);self.ledger.recover()
        self.assertEqual(self.store.get('actions',a['id'])['items'][0]['state'],'UNKNOWN')
        with self.assertRaisesRegex(DomainError,'ACTION_UNRESOLVED'):self.confirm(self.plan())
        self.assertIsNone(self.ledger.claim(a['id'],0))

    def test_authorized_queue_not_expired(self):
        a=self.confirm(self.plan());self.clock[0]=10000
        self.assertEqual(self.ledger.claim(a['id'],0)['items'][0]['state'],'RUNNING')

    def test_cancel_only_unsent(self):
        a=self.confirm(self.plan(('a','b')));a=self.ledger.claim(a['id'],0)
        a=self.ledger.cancel_pending(self.actor,a['id'],a['revision'])
        self.assertEqual([i['state'] for i in a['items']],['RUNNING','CANCELLED'])
        a=self.ledger.finish(a['id'],0,'CREATED','OK','12')
        self.assertEqual(a['state'],'COMPLETED_WITH_ERRORS')

    def test_schema_unknown_does_not_erase(self):
        with self.store.transaction() as tx:tx.put('rules','keep',{'active':True})
        with self.engine.begin() as conn:conn.execute(update(self.store.guard).values(version=999))
        with self.assertRaises(DomainError) as raised:Store(self.engine)
        self.assertEqual(raised.exception.code,'SCHEMA_UNSUPPORTED')
        self.assertTrue(self.store.get('rules','keep')['active'])

    def test_cleanup_protects_rules_and_actions(self):
        with self.assertRaises(DomainError):
            with self.store.transaction() as tx:tx.clear_namespace('actions')

    def test_new_dirty_revision_not_cleared(self):
        with self.store.transaction() as tx:
            enqueue_dirty(tx,'a');enqueue_dirty(tx,'a');complete_dirty(tx,'a',1)
        self.assertEqual(self.store.get('dirty','a')['revision'],2)

    def test_queue_overflow_durable_reconcile_flag(self):
        with self.store.transaction() as tx:
            enqueue_dirty(tx,'a',1);self.assertFalse(enqueue_dirty(tx,'b',1))
        self.assertTrue(self.store.get('state','reconcile_required')['required'])

    def test_poll_watermark_no_end_or_max_item_time(self):
        kwargs=dict(start=100,complete=True,enqueued=True,persisted=True,contract_matches=True)
        self.assertEqual(advance_watermark(90,**kwargs),100)
        for flag in ('complete','enqueued','persisted','contract_matches'):
            self.assertEqual(advance_watermark(90,**dict(kwargs,**{flag:False})),90)

    def test_page_failures_not_empty_success(self):
        for payload,offset,total in [({},0,None),({'Items':[],'TotalRecordCount':5},2,5),({'Items':[{}],'TotalRecordCount':7},2,5)]:
            with self.assertRaises(DomainError):validate_page(payload,offset,total)

if __name__=='__main__':unittest.main()
