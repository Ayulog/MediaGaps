"""Regression checks for cached first paint and one-click receipts."""
import types
import unittest
import uuid
from unittest.mock import patch

import test_api as fixtures
from mediagaps.api import API
from mediagaps.services.coverage import SubscriptionCoverage, _episode_covered
from mediagaps.services.diagnostics import build_bundle
from mediagaps.services.quick_actions import QuickActionLog


class Reader:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.calls = 0
        self.error = None

    def list_all(self):
        self.calls += 1
        if self.error:
            raise self.error
        return list(self.rows)


class CatalogQuickTests(unittest.TestCase):
    setUpStorage = fixtures.APITests.setUpStorage
    setUp = fixtures.APITests.setUp
    tearDown = fixtures.APITests.tearDown

    def seed_movie(self, generation='g', media_id='200'):
        with self.store.transaction() as tx:
            tx.put('state', 'active', {'generation': generation, 'coverage': 'complete', 'metadata_complete': True})
            tx.put('groups:' + generation, 'collection:7', {
                'key': 'collection:7', 'title': 'TMDB movie', 'historical': False, 'rows': [{
                    'key': f'themoviedb:movie:{media_id}', 'media_source': 'themoviedb', 'media_type': 'movie',
                    'media_id': media_id, 'season': None, 'episode': None, 'inventory_state': 'missing',
                    'eligibility': 'eligible', 'title': 'TMDB movie',
                }]})

    def coverage(self, reader, clock=None):
        value = SubscriptionCoverage(reader, store=self.store, scope_id='test',
                                     background_only=True, **({'clock': clock} if clock else {}))
        self.plugin.coverage = value
        return value

    def test_presentation_upgrades_legacy_collection_once_without_changing_report(self):
        from mediagaps.services.cache import MetadataCache
        from unittest.mock import Mock
        self.seed_movie()
        group = self.store.get('groups:g', 'collection:7')
        with self.store.transaction() as tx:
            tx.put('cache:metadata', 'collection:7', {'value': [{'id': '200'}], 'expires_at': 9999999999})
        adapter = Mock()
        adapter.collection.return_value = [{'id': '200', 'vote_average': 6.45, 'vote_count': 17, 'poster': '/film.jpg'}]
        self.plugin.scanner = types.SimpleNamespace(cache=MetadataCache(self.store), metadata_factory=lambda: adapter)
        def read(path):
            return self.client.get('/v1/reports/presentation' + path, headers=self.headers).json()['data']['result']
        self.assertEqual(read(''), {})
        received = read('/collection:7')
        self.assertEqual(received['movie:200'], {'vote_average': 6.45, 'vote_count': 17, 'poster': '/film.jpg'})
        self.assertEqual(read('/collection:7'), received)
        self.assertEqual(read(''), received)
        adapter.collection.assert_called_once_with('7')
        self.assertEqual(self.store.get('groups:g', 'collection:7'), group)
        self.assertEqual(self.client.get('/v1/reports/presentation/movie:999', headers=self.headers).status_code, 404)

    def catalog(self):
        return self.client.get('/v1/reports/catalog', headers=self.headers).json()['data']['result']

    def quick(self, media_id='200', intent='fill_gap', key=None, **extra):
        headers = dict(self.headers)
        if key:
            headers['Idempotency-Key'] = key
        body = {'intent': intent, 'targets': [dict(media_type='movie', media_id=media_id,
                                                   title='test', **extra)]}
        return self.client.post('/v1/quick-subscribe', headers=headers, json=body).json()

    def test_restart_reuses_catalog_without_group_reads_or_host_reads(self):
        self.seed_movie()
        reader = Reader()
        self.coverage(reader).accept_snapshot([])
        first = self.catalog()
        self.assertEqual(first['cache']['source'], 'rebuilt')
        self.assertEqual(reader.calls, 0)
        self.plugin._catalog_cache = None
        self.plugin._raw_groups_cache = None
        self.coverage(reader)
        api = API(self.plugin)
        old_list = self.store.list
        def reject_groups(namespace, *args):
            if namespace.startswith('groups:'):
                raise AssertionError('Persisted catalog must not deserialize raw groups')
            return old_list(namespace, *args)
        with patch.object(self.store, 'list', side_effect=reject_groups):
            value = api.warm_catalog()
        self.assertEqual(value['cache']['source'], 'persisted')
        self.assertEqual(value['items'], first['items'])
        self.assertEqual(reader.calls, 0)

    def test_catalog_without_subscription_snapshot_is_pending_and_nonblocking(self):
        self.seed_movie()
        reader = Reader()
        reader.error = RuntimeError('host unavailable')
        self.coverage(reader)
        result = self.catalog()
        self.assertEqual(result['coverage']['status'], 'pending')
        self.assertEqual(reader.calls, 0)
        self.assertEqual(len(result['items']), 1)

    def test_unchanged_coverage_does_not_rebuild_catalog(self):
        self.seed_movie()
        clock = [1000.0]
        reader = Reader()
        coverage = self.coverage(reader, lambda: clock[0])
        coverage.refresh_if_due(60)
        first = self.catalog()
        before = self.store.get('state', 'catalog_snapshot')
        clock[0] += 61
        self.assertFalse(coverage.refresh_if_due(60))
        again = self.catalog()
        self.assertEqual(again['cache']['source'], 'memory')
        self.assertEqual(again['cache']['built_at'], first['cache']['built_at'])
        self.assertEqual(self.store.get('state', 'catalog_snapshot'), before)

    def test_generation_and_ignore_revision_invalidate_catalog(self):
        self.seed_movie()
        self.coverage(Reader()).accept_snapshot([])
        first = self.catalog()
        self.seed_movie('g2', '300')
        second = self.catalog()
        self.assertEqual(second['generation'], 'g2')
        self.assertEqual(second['items'][0]['movies'][0]['media_id'], '300')
        response = self.client.post('/v1/ignore-rules/batch', headers=self.headers,
                                    json={'items': [{'kind': 'collection', 'target': 'collection:7'}]}).json()
        self.assertTrue(response['success'])
        third = self.catalog()
        self.assertTrue(third['items'][0]['ignored'])
        self.assertEqual(third['items'][0]['actionable_targets'], [])

    def test_failed_background_refresh_keeps_last_good_rows(self):
        self.seed_movie()
        clock = [1000.0]
        reader = Reader([{'id': 55, 'media_source': 'themoviedb', 'media_id': '200', 'type': '电影', 'state': '订阅中'}])
        coverage = self.coverage(reader, lambda: clock[0])
        self.assertTrue(coverage.refresh_if_due(60))
        self.assertTrue(self.catalog()['items'][0]['covered'])
        clock[0] += 61
        reader.error = RuntimeError('offline')
        self.assertFalse(coverage.refresh_if_due(60))
        value = self.catalog()
        self.assertEqual(value['coverage']['status'], 'error')
        self.assertTrue(value['items'][0]['covered'])
        self.assertEqual(value['coverage']['subscriptions'], 1)
        self.assertEqual(self.store.get('state', 'subscription_snapshot')['rows'][0]['id'], 55)

    def test_stopped_snapshot_worker_does_not_query_the_host(self):
        reader = Reader([{'id': 1}])
        coverage = SubscriptionCoverage(reader, store=self.store, scope_id='test',
                                        background_only=True, is_current=lambda: False)
        self.assertFalse(coverage.refresh_if_due(0))
        self.assertEqual(reader.calls, 0)
        self.assertIsNone(self.store.get('state', 'subscription_snapshot'))

    def test_reload_during_background_read_cannot_publish_old_snapshot(self):
        current = [True]
        reader = Reader()
        coverage = SubscriptionCoverage(reader, store=self.store, scope_id='test', background_only=True,
                                        is_current=lambda: current[0])
        coverage.accept_snapshot([{'id': 1}])
        def interrupted():
            current[0] = False
            return [{'id': 2}]
        reader.list_all = interrupted
        coverage.invalidate()
        old = self.store.get('state', 'subscription_snapshot')
        self.assertFalse(coverage.refresh_if_due(0))
        self.assertEqual(self.store.get('state', 'subscription_snapshot'), old)
        self.assertEqual(coverage._rows, [{'id': 1}])

    def test_slow_background_read_cannot_overwrite_newer_user_snapshot(self):
        reader = Reader()
        coverage = self.coverage(reader)
        coverage.accept_snapshot([{'id': 1}])
        def delayed_old_snapshot():
            coverage.accept_snapshot([{'id': 2}])
            return [{'id': 1}]
        reader.list_all = delayed_old_snapshot
        coverage.invalidate()
        self.assertFalse(coverage.refresh_if_due(0))
        self.assertEqual(coverage._rows, [{'id': 2}])
        self.assertEqual(self.store.get('state', 'subscription_snapshot')['rows'], [{'id': 2}])

    def test_catalog_does_not_match_equal_ids_from_different_sources(self):
        self.seed_movie()
        self.coverage(Reader()).accept_snapshot([
            {'id': 55, 'media_source': 'douban', 'media_id': '200', 'type': '电影', 'state': '订阅中'}])
        item = self.catalog()['items'][0]
        self.assertFalse(item['covered'])
        self.assertEqual(item['subscription_ids'], [])
        self.assertEqual(len(item['actionable_targets']), 1)

    def test_unknown_subscription_state_does_not_hide_a_gap(self):
        self.seed_movie()
        self.coverage(Reader()).accept_snapshot([
            {'id': 55, 'media_source': 'themoviedb', 'media_id': '200', 'type': '电影', 'state': None}])
        item = self.catalog()['items'][0]
        self.assertFalse(item['covered'])
        self.assertEqual(item['subscription_ids'], [])
        self.assertEqual(len(item['actionable_targets']), 1)

    def test_partial_season_conflict_is_explicit_without_existing_subscription_mutation(self):
        self.plugin.config['subscription_enabled'] = True
        with self.store.transaction() as tx:
            tx.put('state', 'active', {'generation': 'g', 'coverage': 'complete', 'metadata_complete': True})
            tx.put('groups:g', 'tv:200:1', {'key': 'tv:200:1', 'title': 'Partial season', 'season': 1,
                'rows': [{'key': f'themoviedb:tv:200:1:{episode}', 'media_source': 'themoviedb', 'media_type': 'tv',
                          'media_id': '200', 'season': 1, 'episode': episode, 'inventory_state': 'missing',
                          'eligibility': 'eligible'} for episode in [1, 2, 3]]})
        reader = Reader([{'id': 99, 'media_source': 'themoviedb', 'media_id': '200', 'type': '电视剧',
                          'season': 1, 'state': '订阅中', 'start_episode': 1, 'total_episode': 2}])
        self.coverage(reader).accept_snapshot(reader.rows)
        calls = []
        self.plugin.quick_subscribe_add = lambda *args: calls.append(args) or (100, '')
        target = self.catalog()['items'][0]['actionable_targets'][0]
        result = self.client.post('/v1/quick-subscribe', headers=self.headers, json={'targets': [target]}).json()['data']['result']
        self.assertEqual(result['items'][0]['status'], 'CONFLICT_EXISTING_RANGE')
        self.assertIn('E03', result['items'][0]['message'])
        self.assertEqual(calls, [])
        self.assertEqual(result['conflicts'], 1)

    def test_upgrade_does_not_convert_existing_normal_or_paused_subscription(self):
        self.plugin.config['subscription_enabled'] = True
        reader = Reader([{'id': 55, 'media_source': 'themoviedb', 'media_id': '200', 'type': '电影',
                          'state': '订阅中', 'best_version': 0}])
        self.coverage(reader)
        calls = []
        self.plugin.quick_subscribe_add = lambda *args: calls.append(args) or (100, '')
        result = self.quick(intent='upgrade')['data']['result']
        self.assertEqual(result['items'][0]['status'], 'CONFLICT_EXISTING_MODE')
        self.assertEqual(calls, [])
        reader.rows[0]['state'] = '已暂停'
        result = self.quick()['data']['result']
        self.assertEqual(result['items'][0]['status'], 'CONFLICT_EXISTING_MODE')
        self.assertEqual(calls, [])

    def test_idempotent_request_replay_is_durable_and_rejects_changed_payload(self):
        self.plugin.config['subscription_enabled'] = True
        self.coverage(Reader())
        calls = []
        self.plugin.quick_subscribe_add = lambda *args: calls.append(args) or (100, '')
        key = str(uuid.uuid4())
        first = self.quick(key=key)['data']['result']
        second = self.quick(key=key)['data']['result']
        self.assertEqual(len(calls), 1)
        self.assertEqual(second['batch_id'], first['batch_id'])
        third = self.quick(media_id='201', key=key)
        self.assertFalse(third['success'])
        self.assertEqual(third['data']['code'], 'IDEMPOTENCY_MISMATCH')
        self.assertEqual(len(calls), 1)

    def test_lost_creation_response_retains_lock_and_blocks_new_click(self):
        self.plugin.config['subscription_enabled'] = True
        self.coverage(Reader())
        calls = []
        def lost(*args):
            calls.append(args)
            raise TimeoutError('response lost')
        self.plugin.quick_subscribe_add = lost
        first = self.quick()['data']['result']
        second = self.quick()['data']['result']
        self.assertEqual(first['items'][0]['status'], 'UNKNOWN')
        self.assertEqual(second['items'][0]['code'], 'ACTION_UNRESOLVED')
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(self.store.list_all('quick_target_locks')), 1)
        batches = self.client.get('/v1/quick-actions', headers=self.headers).json()['data']['result']
        self.assertEqual(len(batches), 2)
        self.assertEqual(self.store.get('quick_actions', first['batch_id'])['state'], 'UNKNOWN')
        self.plugin.quick_subscribe_add = lambda *args: calls.append(args) or (101, '订阅创建成功')
        forced = self.client.post('/v1/quick-subscribe', headers=self.headers,
                                  json={'intent': 'fill_gap', 'force': True,
                                        'targets': [{'media_type': 'movie', 'media_id': '200', 'title': 'test'}]}).json()['data']['result']
        self.assertEqual(forced['items'][0]['status'], 'CREATED')
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(self.store.list_all('quick_target_locks')), 0)

    def test_failed_receipt_is_logged_and_available_in_diagnostics(self):
        self.plugin.config['subscription_enabled'] = True
        self.coverage(Reader())
        self.plugin.quick_subscribe_add = lambda *args: (None, '未识别媒体')
        with self.assertLogs('mediagaps', level='INFO') as logged:
            value = self.quick()['data']['result']
        self.assertTrue(any('status=FAILED' in line and '未识别媒体' in line and value['batch_id'] in line for line in logged.output))
        bundle = build_bundle(self.plugin)
        self.assertEqual(bundle['quick_actions'][0]['items'][0]['message'], '未识别媒体')
        self.assertEqual(bundle['quick_actions'][0]['failed'], 1)

    def test_host_episode_range_uses_endpoint_and_requires_total(self):
        self.assertEqual([episode for episode in range(1, 16) if _episode_covered(
            episode, {'start_episode': 5, 'total_episode': 10})], list(range(5, 11)))
        self.assertFalse(_episode_covered(1, {}))
        self.assertFalse(_episode_covered(1, {'total_episode': 0}))
        self.assertFalse(_episode_covered(4, {'start_episode': 5, 'total_episode': 4}))
        self.assertTrue(_episode_covered(1, {'total_episode': 10}))
        self.assertFalse(_episode_covered(11, {'total_episode': 10}))

    def test_host_existing_receipt_is_never_counted_as_new_creation(self):
        self.plugin.config['subscription_enabled'] = True
        reader = Reader()
        self.coverage(reader)
        def concurrent_creation(options, media_type, username):
            reader.rows = [dict(options, id=100, type='电影', state='订阅中', best_version=0)]
            return 100, '订阅已存在'
        self.plugin.quick_subscribe_add = concurrent_creation
        fill = self.quick()['data']['result']
        self.assertEqual(fill['created'], 0)
        self.assertEqual(fill['items'][0]['status'], 'SKIPPED_EXISTING')
        reader.rows = []
        upgrade = self.quick(intent='upgrade')['data']['result']
        self.assertEqual(upgrade['created'], 0)
        self.assertEqual(upgrade['items'][0]['status'], 'CONFLICT_EXISTING_MODE')

    def test_durable_target_lock_serializes_parallel_clicks(self):
        from concurrent.futures import ThreadPoolExecutor
        log = QuickActionLog(self.store)
        actor = {'id': '1', 'name': 'owner'}
        one, _ = log.begin(actor, 'fill_gap', [{'media_id': '200'}])
        two, _ = log.begin(actor, 'fill_gap', [{'media_id': '200'}])
        with ThreadPoolExecutor(2) as pool:
            claims = list(pool.map(lambda batch: log.claim(batch['id'], 'themoviedb:movie:200:None'), [one, two]))
        self.assertEqual(sorted(claims), [False, True])
        self.assertEqual(len(self.store.list_all('quick_target_locks')), 1)

    def test_subscription_read_error_prevents_blind_write(self):
        self.plugin.config['subscription_enabled'] = True
        reader = Reader()
        reader.error = TimeoutError('query timeout')
        self.coverage(reader)
        calls = []
        self.plugin.quick_subscribe_add = lambda *args: calls.append(args) or (100, '')
        result = self.quick()['data']['result']
        self.assertEqual(result['items'][0]['code'], 'SUBSCRIPTION_READ_FAILED')
        self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()
