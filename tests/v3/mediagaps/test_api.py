import sys
import types
import unittest
from unittest.mock import Mock
from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
import bootstrap

# Frozen authentication fixture. Real host dependency import is checked separately.
auth = types.ModuleType('app.api.dependencies.auth')


def principal(authorization: str | None = Header(None)):
    if authorization not in ('Bearer fixture-admin', 'Bearer fixture-user'):
        raise HTTPException(401)
    return types.SimpleNamespace(id=1, name='owner', is_superuser=authorization == 'Bearer fixture-admin')


auth.get_current_active_superuser = principal
sys.modules['app.api.dependencies.auth'] = auth
from mediagaps.api import API
from mediagaps.config import DEFAULTS
import test_recovery as fixtures


class APITests(unittest.TestCase):
    setUpStorage = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def setUp(self):
        self.setUpStorage()
        self.plugin = types.SimpleNamespace(
            store=self.store, config=dict(DEFAULTS), plugin_version='0.5.0', fingerprint='fixture',
            startup_error=None, get_state=lambda: False, capabilities=lambda: {}, context=self.context,
        )
        api = API(self.plugin)
        app = FastAPI()
        self.routes = api.routes()
        for r in self.routes:
            app.add_api_route(r['path'], r['endpoint'], methods=r['methods'], response_model=r['response_model'])
        self.client = TestClient(app)
        self.headers = {'Authorization': 'Bearer fixture-admin'}

    def test_every_route_requires_login(self):
        for r in self.routes:
            path = r['path'].replace('{record_id}', 'missing').replace('{key}', 'missing')
            result = self.client.request(r['methods'][0], path)
            self.assertEqual(result.status_code, 401, path)

    def test_api_key_not_confirmation(self):
        self.assertEqual(self.client.get('/v1/health', headers={'X-API-Key': 'fixture-admin'}).status_code, 401)

    def test_non_superuser_refused(self):
        headers = {'Authorization': 'Bearer fixture-user'}
        self.assertEqual(self.client.get('/v1/health', headers=headers).status_code, 403)
        self.assertEqual(self.client.post('/v1/scans', headers=headers, json={'kind': 'baseline'}).status_code, 403)

    def test_health_envelope(self):
        result = self.client.get('/v1/health', headers=self.headers)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(set(result.json()), {'success', 'message', 'data'})
        self.assertEqual(result.json()['data']['api_version'], 1)

    def test_legacy_plan_action_todo_routes_retired(self):
        paths = {r['path'] for r in self.routes}
        self.assertNotIn('/v1/action-plans', paths)
        self.assertNotIn('/v1/actions', paths)
        self.assertNotIn('/v1/todos', paths)

    def test_invalid_inputs_rejected(self):
        bad_scan = self.client.post('/v1/scans', headers=self.headers, json={'kind': 'baseline', 'extra': 1})
        self.assertEqual(bad_scan.status_code, 422)
        too_many = self.client.post('/v1/quick-subscribe', headers=self.headers, json={
            'intent': 'fill_gap',
            'targets': [{'media_type': 'movie', 'media_id': str(i + 1), 'title': f'M{i}'} for i in range(201)],
        })
        self.assertEqual(too_many.status_code, 422)

    def test_empty_report_not_fabricated_complete(self):
        data = self.client.get('/v1/reports/summary', headers=self.headers).json()['data']['result']
        self.assertIsNone(data['report'])
        self.assertIsNone(data['summary']['completion'])

    def test_scan_disabled_refused(self):
        data = self.client.post('/v1/scans', headers=self.headers, json={'kind': 'baseline'}).json()
        self.assertFalse(data['success'])
        self.assertEqual(data['data']['code'], 'PLUGIN_DISABLED')

    def test_diagnostics_are_bounded_and_aggregated(self):
        with self.store.transaction() as tx:
            tx.put('state', 'active', {'generation': 'g'})
            tx.put('diagnostics', 'g', {'items': [{'code': 'EXISTENCE_UNVERIFIED', 'item_id': str(i)} for i in range(250)]})
        data = self.client.get('/v1/diagnostics?offset=100&limit=100', headers=self.headers).json()['data']['result']
        self.assertEqual(len(data['items']), 100)
        self.assertEqual(data['items'][0]['item_id'], '100')
        self.assertEqual(data['counts'], {'EXISTENCE_UNVERIFIED': 250})
        self.assertEqual(data['next_offset'], 200)

    def test_suspects_route_returns_grouped_root_cause(self):
        with self.store.transaction() as tx:
            tx.put('state', 'active', {'generation': 'g', 'inventory_generation': 'g',
                'libraries': [{'id': 'a', 'name': '剧集'}]})
            tx.put('items:g', 'series', {'Id': 'series', 'Type': 'Series', 'Name': '某剧', 'ProviderIds': {},
                'library_ids': ['a']})
            tx.put('items:g', 'ep', {'Id': 'ep', 'Type': 'Episode', 'Name': 'S01E01', 'ProviderIds': {},
                'SeriesId': 'series', 'ParentIndexNumber': 1, 'IndexNumber': 1, 'library_ids': ['a']})
            tx.put('diagnostics', 'g', {'items': [
                {'code': 'IDENTITY_UNVERIFIED', 'item_id': 'series'},
                {'code': 'SERIES_IDENTITY_UNVERIFIED', 'item_id': 'ep'}]})
        data = self.client.get('/v1/diagnostics/suspects', headers=self.headers).json()['data']['result']
        self.assertEqual(data['summary']['identity_roots'], 1)
        self.assertEqual(data['groups'][0]['id'], 'identity:series:series')
        self.assertEqual(data['groups'][0]['affected_episodes'], 1)
        self.assertEqual(data['groups'][0]['libraries'], ['剧集'])

    def test_cache_cleanup_keeps_current_generation_and_user_state(self):
        with self.store.transaction() as tx:
            tx.put('state', 'active', {'generation': 'g3', 'inventory_generation': 'g3'})
            for index, generation in enumerate(('g1', 'g2', 'g3'), start=1):
                tx.put('tasks', generation, {'id': generation, 'generation': generation,
                    'inventory_generation': generation, 'state': 'SUCCEEDED',
                    'created_at': f'2026-11-{index:02d}T00:00:00Z'})
                tx.put('groups:' + generation, 'a', {'key': 'a'})
                tx.put('diagnostics', generation, {'items': []})
            tx.put('rules', 'r', {'id': 'r'})
        result = self.client.post('/v1/cache/cleanup', headers=self.headers, json={'keep_generations': 2})
        self.assertEqual(result.status_code, 200)
        data = result.json()['data']['result']
        self.assertEqual(data['keep_generations'], ['g3', 'g2'])
        self.assertEqual(data['deleted_generations'], ['g1'])
        self.assertEqual(len(self.store.list('groups:g3')), 1)
        self.assertEqual(len(self.store.list('rules')), 1)
        self.assertEqual(self.store.list('groups:g1'), [])

    def test_settings_roundtrip_and_stale_revision(self):
        self.plugin.update_config = lambda config: True
        self.plugin.init_plugin = lambda config: setattr(self.plugin, 'config', config)
        current = self.client.get('/v1/settings', headers=self.headers).json()['data']['result']
        self.assertIn('config', current)
        self.assertTrue(current['revision'])
        body = {'config': dict(current['config'], poll_minutes=30), 'expected_revision': current['revision']}
        saved = self.client.put('/v1/settings', headers=self.headers, json=body).json()
        self.assertTrue(saved['success'], saved)
        self.assertEqual(saved['data']['result']['config']['poll_minutes'], 30)
        stale = self.client.put('/v1/settings', headers=self.headers,
            json={'config': dict(current['config'], poll_minutes=15), 'expected_revision': current['revision']}).json()
        self.assertEqual(stale['data']['code'], 'STALE_SETTINGS')

    def test_diagnostic_ignore_does_not_hide_inventory_gap(self):
        with self.store.transaction() as tx:
            tx.put('state', 'active', {'generation': 'g', 'inventory_generation': 'g', 'metadata_complete': True,
                'coverage': 'complete', 'libraries': []})
            tx.put('groups:g', 'group', {'key': 'group', 'title': 'x', 'rows': [{
                'key': 'themoviedb:movie:1', 'media_source': 'themoviedb', 'media_type': 'movie', 'media_id': '1',
                'season': None, 'episode': None, 'inventory_state': 'missing', 'eligibility': 'eligible',
                'ignored': False, 'covered': False, 'diagnostic_codes': ['NUMBERING_SUSPECT']}]})
            tx.put('diagnostics', 'g', {'items': [{'code': 'NUMBERING_SUSPECT', 'item_id': '1'}]})
        result = self.client.post('/v1/ignore-rules', headers=self.headers,
            json={'kind': 'diagnostic', 'target': 'NUMBERING_SUSPECT', 'reason': 'x'}).json()
        self.assertTrue(result['success'])
        group = self.client.get('/v1/reports/groups/group', headers=self.headers).json()['data']['result']
        self.assertEqual(group['rows'][0]['diagnostic_ignored'], ['NUMBERING_SUSPECT'])
        self.assertFalse(group['rows'][0]['ignored'])
        self.assertEqual(group['summary']['missing'], 1)
        self.assertEqual(group['summary']['actionable'], 1)

    def test_report_catalog_empty_and_populated_with_cache(self):
        from mediagaps.services.coverage import SubscriptionCoverage
        empty = self.client.get('/v1/reports/catalog', headers=self.headers).json()['data']['result']
        self.assertIsNone(empty['generation'])
        self.assertEqual(empty['items'], [])

        class Reader:
            rows = [{'id': 42, 'media_source': 'themoviedb', 'media_id': '102', 'type': '电影', 'season': None, 'state': '订阅中'},
                    {'id': 99, 'media_source': 'themoviedb', 'media_id': '200', 'type': '电视剧', 'season': 1, 'state': '订阅中', 'total_episode': 2}]
            def list_all(self): return list(self.rows)

        self.plugin.coverage = SubscriptionCoverage(Reader())
        with self.store.transaction() as tx:
            tx.put('state', 'active', {'generation': 'g1', 'inventory_generation': 'g1', 'metadata_complete': True,
                'coverage': 'complete', 'libraries': [{'id': 'lib1', 'name': '电影库', 'type': 'movies'}]})
            tx.put('groups:g1', 'collection:10', {'key': 'collection:10', 'title': '测试合集', 'poster': '/col.jpg', 'historical': False,
                'rows': [
                    {'key': 'themoviedb:movie:101', 'media_source': 'themoviedb', 'media_type': 'movie', 'media_id': '101',
                     'title': '第一部', 'original_title': 'Part One', 'year': 2020, 'poster': '/m1.jpg', 'season': None, 'episode': None,
                     'inventory_state': 'owned', 'eligibility': 'eligible', 'evidence_refs': [{'item_id': '1', 'library_ids': ['lib1']}]},
                    {'key': 'themoviedb:movie:102', 'media_source': 'themoviedb', 'media_type': 'movie', 'media_id': '102',
                     'title': '第二部', 'year': 2022, 'poster': '/m2.jpg', 'season': None, 'episode': None,
                     'inventory_state': 'missing', 'eligibility': 'eligible', 'absence_evidence': {'method': 'two_pass'}},
                    {'key': 'themoviedb:movie:103', 'media_source': 'themoviedb', 'media_type': 'movie', 'media_id': '103',
                     'title': '第三部', 'year': 2024, 'poster': '/m3.jpg', 'season': None, 'episode': None,
                     'inventory_state': 'unverified', 'eligibility': 'eligible'},
                ]})
            tx.put('groups:g1', 'tv:200:1', {'key': 'tv:200:1', 'title': '测试剧集', 'poster': '/tv.jpg', 'season': 1, 'historical': False,
                'rows': [
                    {'key': 'themoviedb:tv:200:1:1', 'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': '200',
                     'title': '测试剧集', 'date': '2023-01-01', 'season': 1, 'episode': 1,
                     'inventory_state': 'owned', 'eligibility': 'eligible'},
                    {'key': 'themoviedb:tv:200:1:2', 'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': '200',
                     'title': '测试剧集', 'date': '2023-01-08', 'season': 1, 'episode': 2,
                     'inventory_state': 'missing', 'eligibility': 'eligible'},
                ]})
        res = self.client.get('/v1/reports/catalog', headers=self.headers).json()['data']['result']
        self.assertEqual(res['generation'], 'g1')
        self.assertTrue(res['etag'])
        self.assertEqual(len(res['items']), 2)
        by_key = {item['key']: item for item in res['items']}
        col = by_key['collection:10']
        self.assertEqual(col['media_type'], 'movie')
        self.assertFalse(col['covered'])
        self.assertEqual(col['subscription_ids'], [42])
        self.assertEqual(col['library_ids'], ['lib1'])
        self.assertEqual(len(col['subscriptions']), 1)
        self.assertEqual(len(col['movies']), 3)
        self.assertEqual([t['media_id'] for t in col['actionable_targets']], ['103'])
        tv = by_key['tv:200:1']
        self.assertEqual(tv['media_type'], 'tv')
        self.assertEqual(tv['year'], 2023)
        self.assertTrue(tv['covered'])
        self.assertEqual(tv['subscription_ids'], [99])
        self.assertNotIn('owned_episodes', tv)
        self.assertEqual(tv['missing_episodes'], [2])
        self.assertEqual(tv['actionable_targets'], [])
        self.assertIsNotNone(getattr(self.plugin, '_catalog_cache', None))
        self.assertIsNotNone(getattr(self.plugin, '_raw_groups_cache', None))

    def test_quick_subscribe_dedup_skip_create_and_partial_failure(self):
        from mediagaps.services.coverage import SubscriptionCoverage
        self.plugin.config['subscription_enabled'] = False
        disabled = self.client.post('/v1/quick-subscribe', headers=self.headers, json={
            'intent': 'fill_gap', 'targets': [{'media_type': 'movie', 'media_id': '101', 'title': '第一部'}]}).json()
        self.assertFalse(disabled['success'])
        self.assertEqual(disabled['data']['code'], 'CAPABILITY_UNAVAILABLE')
        self.plugin.config['subscription_enabled'] = True

        class Reader:
            def list_all(self):
                return [{'id': 11, 'media_source': 'themoviedb', 'media_id': '101', 'type': '电影', 'season': None, 'state': '订阅中'}]
        self.plugin.coverage = SubscriptionCoverage(Reader())
        self.plugin.coverage._at = 999.0
        self.plugin._catalog_cache = ('k', {})
        self.plugin._summary_cache = ('k', {})
        calls = []

        def fake_add(options, media_type, username):
            calls.append((options, media_type, username))
            if options['media_id'] == '500':
                raise RuntimeError('upstream timeout')
            if options['media_id'] == '400':
                return (None, '未识别到媒体信息')
            return (88, '成功')

        self.plugin.quick_subscribe_add = fake_add
        payload = {
            'intent': 'fill_gap',
            'targets': [
                {'media_source': 'tmdb', 'media_type': 'movie', 'media_id': 101, 'title': '已存在电影', 'year': 2020},
                {'media_source': 'themoviedb', 'media_type': 'movie', 'media_id': '101', 'title': '重复电影', 'year': '2020'},
                {'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': 202, 'title': '新剧集', 'year': 2024, 'season': 2, 'extra_field': 'ignored'},
                {'media_source': 'themoviedb', 'media_type': 'movie', 'media_id': '400', 'title': '失败电影1'},
                {'media_source': 'themoviedb', 'media_type': 'movie', 'media_id': '500', 'title': '异常电影2'},
            ],
        }
        resp = self.client.post('/v1/quick-subscribe', headers=self.headers, json=payload).json()
        self.assertTrue(resp['success'], resp)
        result = resp['data']['result']
        self.assertEqual(result['created'], 1)
        self.assertEqual(result['skipped'], 1)
        self.assertEqual(result['failed'], 2)
        self.assertEqual(len(result['items']), 4)
        self.assertEqual(result['items'][0]['status'], 'SKIPPED_EXISTING')
        self.assertEqual(result['items'][0]['subscription_id'], 11)
        self.assertEqual(result['items'][1]['status'], 'CREATED')
        self.assertEqual(result['items'][1]['subscription_id'], 88)
        self.assertEqual(result['items'][1]['target']['season'], 2)
        self.assertEqual(result['items'][1]['target']['best_version'], 0)
        self.assertEqual(len(calls), 3)
        # Snapshot succeeded immediately after mutation; must NOT redundantly invalidate to 0.0.
        self.assertGreater(self.plugin.coverage._at, 0.0)
        self.assertFalse(self.plugin.coverage._refresh_requested)
        self.assertIsNone(self.plugin._catalog_cache)
        self.assertIsNone(self.plugin._summary_cache)
        self.assertEqual(self.plugin._quick_sub_rev, 1)

    def test_ignore_rules_batch_deduplicates_and_updates_catalog(self):
        with self.store.transaction() as tx:
            tx.put('state', 'active', {'generation': 'g', 'inventory_generation': 'g', 'metadata_complete': True,
                'coverage': 'complete', 'libraries': []})
            tx.put('groups:g', 'collection:1', {'key': 'collection:1', 'title': '合集1', 'rows': [{
                'key': 'themoviedb:movie:1', 'media_source': 'themoviedb', 'media_type': 'movie', 'media_id': '1',
                'season': None, 'episode': None, 'inventory_state': 'missing', 'eligibility': 'eligible'}]})
            tx.put('groups:g', 'tv:2:1', {'key': 'tv:2:1', 'title': '剧集2', 'season': 1, 'rows': [{
                'key': 'themoviedb:tv:2:1:1', 'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': '2',
                'season': 1, 'episode': 1, 'inventory_state': 'missing', 'eligibility': 'eligible'}]})
        first = self.client.post('/v1/ignore-rules/batch', headers=self.headers, json={
            'items': [
                {'kind': 'collection', 'target': 'collection:1', 'reason': 'batch'},
                {'kind': 'collection', 'target': 'collection:1', 'reason': 'dup'},
                {'kind': 'season', 'target': 'tv:2:1', 'reason': 'season group key'},
            ]}).json()['data']['result']
        self.assertEqual(first['added'], 2)
        second = self.client.post('/v1/ignore-rules/batch', headers=self.headers, json={
            'items': [{'kind': 'collection', 'target': 'collection:1'}]}).json()['data']['result']
        self.assertEqual(second['added'], 0)
        cat = self.client.get('/v1/reports/catalog', headers=self.headers).json()['data']['result']
        self.assertTrue(all(item['ignored'] for item in cat['items']))
        self.assertTrue(all(item['actionable_targets'] == [] for item in cat['items']))

    def test_next_delay_busy_when_task_is_queued(self):
        import importlib.util
        sys.modules.setdefault('app', types.ModuleType('app'))
        sys.modules.setdefault('app.sdk', types.ModuleType('app.sdk'))
        sys.modules.setdefault('app.sdk.plugin', types.SimpleNamespace(_PluginBase=object))
        sys.modules.setdefault('app.sdk.logging', types.SimpleNamespace(logger=Mock()))
        spec = importlib.util.spec_from_file_location(
            'mediagaps',
            str(bootstrap.ROOT / 'plugins.v3' / 'mediagaps' / '__init__.py'),
            submodule_search_locations=[str(bootstrap.ROOT / 'plugins.v3' / 'mediagaps')],
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        plugin = mod.MediaGaps()
        plugin.store = self.store
        plugin.config = dict(DEFAULTS, subscription_enabled=True)
        plugin.context = dict(self.context)
        self.assertEqual(plugin._next_delay(), 30)
        with self.store.transaction() as tx:
            tx.put('tasks', 't1', {'id': 't1', 'state': 'QUEUED'})
        self.assertEqual(plugin._next_delay(), 1)
        plugin._catalog_cache = ('k', {})
        plugin._raw_groups_cache = ('g', [])
        plugin.bump_ignore_revision()
        self.assertIsNone(plugin._catalog_cache)
        self.assertIsNone(plugin._raw_groups_cache)


if __name__ == '__main__':
    unittest.main()
