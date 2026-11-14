import sys
import types
import unittest
from unittest.mock import Mock
from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
import bootstrap

# Frozen authentication fixture. Real host dependency import is checked separately.
auth=types.ModuleType('app.api.dependencies.auth')
def principal(authorization:str|None=Header(None)):
    if authorization not in ('Bearer fixture-admin','Bearer fixture-user'):raise HTTPException(401)
    return types.SimpleNamespace(id=1,name='owner',is_superuser=authorization=='Bearer fixture-admin')
auth.get_current_active_superuser=principal
sys.modules['app.api.dependencies.auth']=auth
from mediagaps.api import API
from mediagaps.config import DEFAULTS
import test_recovery as fixtures
from mediagaps.services.plans import PlanService


class APITests(unittest.TestCase):
    setUpStorage=fixtures.LedgerTests.setUp
    tearDown=fixtures.LedgerTests.tearDown

    def setUp(self):
        self.setUpStorage()
        self.plugin=types.SimpleNamespace(store=self.store,config=dict(DEFAULTS),plugin_version='0.1.0',fingerprint='fixture',startup_error=None,
            get_state=lambda:False,capabilities=lambda:{},context=self.context,ledger=self.ledger)
        api=API(self.plugin);app=FastAPI()
        self.routes=api.routes()
        for r in self.routes:app.add_api_route(r['path'],r['endpoint'],methods=r['methods'],response_model=r['response_model'])
        self.client=TestClient(app)
        self.headers={'Authorization':'Bearer fixture-admin'}

    def test_every_route_requires_login(self):
        for r in self.routes:
            path=r['path'].replace('{record_id}','missing').replace('{key}','missing')
            result=self.client.request(r['methods'][0],path)
            self.assertEqual(result.status_code,401,path)

    def test_api_key_not_confirmation(self):
        self.assertEqual(self.client.get('/v1/health',headers={'X-API-Key':'fixture-admin'}).status_code,401)

    def test_non_superuser_refused(self):
        headers={'Authorization':'Bearer fixture-user'}
        self.assertEqual(self.client.get('/v1/health',headers=headers).status_code,403)
        self.assertEqual(self.client.post('/v1/scans',headers=headers,json={'kind':'baseline'}).status_code,403)

    def test_health_envelope(self):
        result=self.client.get('/v1/health',headers=self.headers)
        self.assertEqual(result.status_code,200)
        self.assertEqual(set(result.json()),{'success','message','data'})
        self.assertEqual(result.json()['data']['api_version'],1)

    def test_confirm_requires_existing_plan(self):
        import uuid
        result=self.client.post('/v1/actions',headers=dict(self.headers,**{'Idempotency-Key':str(uuid.uuid4())}),json={'plan_id':'any','plan_revision':1,'confirmed_risk_ids':[]})
        self.assertEqual(result.status_code,404)
        self.assertEqual(self.store.list('actions'),[])

    def test_injected_host_parameters_rejected(self):
        result=self.client.post('/v1/action-plans',headers=self.headers,json={'generation':'x','intent':'fill_gap','targets':[{'key':'x'}],'note':[1,2],'username':'other'})
        self.assertEqual(result.status_code,422)

    def test_invalid_batch_rejected(self):
        result=self.client.post('/v1/action-plans',headers=self.headers,json={'generation':'x','intent':'fill_gap','targets':[{'key':str(i)} for i in range(101)]})
        self.assertEqual(result.status_code,422)

    def test_empty_report_not_fabricated_complete(self):
        data=self.client.get('/v1/reports/summary',headers=self.headers).json()['data']['result']
        self.assertIsNone(data['report']);self.assertIsNone(data['summary']['completion'])

    def test_scan_disabled_refused(self):
        data=self.client.post('/v1/scans',headers=self.headers,json={'kind':'baseline'}).json()
        self.assertFalse(data['success']);self.assertEqual(data['data']['code'],'PLUGIN_DISABLED')

    def test_diagnostics_are_bounded_and_aggregated(self):
        with self.store.transaction() as tx:
            tx.put('state','active',{'generation':'g'})
            tx.put('diagnostics','g',{'items':[{'code':'EXISTENCE_UNVERIFIED','item_id':str(i)} for i in range(250)]})
        data=self.client.get('/v1/diagnostics?offset=100&limit=100',headers=self.headers).json()['data']['result']
        self.assertEqual(len(data['items']),100)
        self.assertEqual(data['items'][0]['item_id'],'100')
        self.assertEqual(data['counts'],{'EXISTENCE_UNVERIFIED':250})
        self.assertEqual(data['next_offset'],200)

    def test_suspects_route_returns_grouped_root_cause(self):
        with self.store.transaction() as tx:
            tx.put('state','active',{'generation':'g','inventory_generation':'g',
                'libraries':[{'id':'a','name':'剧集'}]})
            tx.put('items:g','series',{'Id':'series','Type':'Series','Name':'某剧','ProviderIds':{},
                'library_ids':['a']})
            tx.put('items:g','ep',{'Id':'ep','Type':'Episode','Name':'S01E01','ProviderIds':{},
                'SeriesId':'series','ParentIndexNumber':1,'IndexNumber':1,'library_ids':['a']})
            tx.put('diagnostics','g',{'items':[
                {'code':'IDENTITY_UNVERIFIED','item_id':'series'},
                {'code':'SERIES_IDENTITY_UNVERIFIED','item_id':'ep'}]})
        data=self.client.get('/v1/diagnostics/suspects',headers=self.headers).json()['data']['result']
        self.assertEqual(data['summary']['identity_roots'],1)
        self.assertEqual(data['groups'][0]['id'],'identity:series:series')
        self.assertEqual(data['groups'][0]['affected_episodes'],1)
        self.assertEqual(data['groups'][0]['libraries'],['剧集'])

    def test_cache_cleanup_keeps_current_generation_and_user_state(self):
        with self.store.transaction() as tx:
            tx.put('state','active',{'generation':'g3','inventory_generation':'g3'})
            for index,generation in enumerate(('g1','g2','g3'),start=1):
                tx.put('tasks',generation,{'id':generation,'generation':generation,
                    'inventory_generation':generation,'state':'SUCCEEDED',
                    'created_at':f'2026-11-{index:02d}T00:00:00Z'})
                tx.put('groups:'+generation,'a',{'key':'a'})
                tx.put('diagnostics',generation,{'items':[]})
            tx.put('rules','r',{'id':'r'})
        result=self.client.post('/v1/cache/cleanup',headers=self.headers,json={'keep_generations':2})
        self.assertEqual(result.status_code,200)
        data=result.json()['data']['result']
        self.assertEqual(data['keep_generations'],['g3','g2'])
        self.assertEqual(data['deleted_generations'],['g1'])
        self.assertEqual(len(self.store.list('groups:g3')),1)
        self.assertEqual(len(self.store.list('rules')),1)
        self.assertEqual(self.store.list('groups:g1'),[])

    def test_settings_roundtrip_and_stale_revision(self):
        self.plugin.update_config=lambda config: True
        self.plugin.init_plugin=lambda config: setattr(self.plugin,'config',config)
        current=self.client.get('/v1/settings',headers=self.headers).json()['data']['result']
        self.assertIn('config',current); self.assertTrue(current['revision'])
        body={'config':dict(current['config'],poll_minutes=30),'expected_revision':current['revision']}
        saved=self.client.put('/v1/settings',headers=self.headers,json=body).json()
        self.assertTrue(saved['success'],saved)
        self.assertEqual(saved['data']['result']['config']['poll_minutes'],30)
        stale=self.client.put('/v1/settings',headers=self.headers,
            json={'config':dict(current['config'],poll_minutes=15),'expected_revision':current['revision']}).json()
        self.assertEqual(stale['data']['code'],'STALE_SETTINGS')

    def test_todo_patch_updates_intent(self):
        with self.store.transaction() as tx:
            tx.put('todos','t1',{'id':'t1','actor':{'id':'1','name':'owner'},'intent':'fill_gap',
                'targets':[{'key':'themoviedb:movie:1'}],'revision':1})
        result=self.client.patch('/v1/todos/t1',headers=self.headers,json={'intent':'upgrade'}).json()
        self.assertTrue(result['success'])
        self.assertEqual(self.store.get('todos','t1')['intent'],'upgrade')
        self.assertEqual(self.store.get('todos','t1')['revision'],2)

    def test_diagnostic_ignore_does_not_hide_inventory_gap(self):
        with self.store.transaction() as tx:
            tx.put('state','active',{'generation':'g','inventory_generation':'g','metadata_complete':True,
                'coverage':'complete','libraries':[]})
            tx.put('groups:g','group',{'key':'group','title':'x','rows':[{
                'key':'themoviedb:movie:1','media_source':'themoviedb','media_type':'movie','media_id':'1',
                'season':None,'episode':None,'inventory_state':'missing','eligibility':'eligible',
                'ignored':False,'covered':False,'diagnostic_codes':['NUMBERING_SUSPECT']}]})
            tx.put('diagnostics','g',{'items':[{'code':'NUMBERING_SUSPECT','item_id':'1'}]})
        result=self.client.post('/v1/ignore-rules',headers=self.headers,
            json={'kind':'diagnostic','target':'NUMBERING_SUSPECT','reason':'x'}).json()
        self.assertTrue(result['success'])
        group=self.client.get('/v1/reports/groups/group',headers=self.headers).json()['data']['result']
        self.assertEqual(group['rows'][0]['diagnostic_ignored'],['NUMBERING_SUSPECT'])
        self.assertFalse(group['rows'][0]['ignored'])
        self.assertEqual(group['summary']['missing'],1)
        self.assertEqual(group['summary']['actionable'],1)

if __name__=='__main__':unittest.main()
