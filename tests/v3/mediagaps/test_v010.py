import unittest

import bootstrap
import test_recovery as fixtures
from mediagaps.config import DEFAULTS
from mediagaps.services.cache import MetadataCache
from mediagaps.services.coverage import SubscriptionCoverage
from mediagaps.services.retention import cleanup_idempotency
from mediagaps.services.scanning import ScanService
from mediagaps.services.schedule import ScanScheduler
from mediagaps.services.target_refresh import TargetRefresh
from mediagaps.storage.store import Store
from mediagaps.services.ledger import utcnow
from sqlalchemy import select, update


class SchemaTests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def test_v1_migrates_to_v2_and_keeps_data(self):
        with self.store.transaction() as tx:
            tx.put('rules', 'keep', {'active': True})
        with self.engine.begin() as conn:
            conn.execute(update(self.store.guard).values(version=1))
        migrated = Store(self.engine)
        with self.engine.connect() as conn:
            version = conn.execute(select(migrated.guard.c.version)).scalar_one()
        self.assertEqual(version, 2)
        self.assertTrue(self.store.get('rules', 'keep')['active'])
        migrated.put_capability('read_inventory', 'verified', 'fixture', {'at': utcnow()}, 'fp')
        self.assertEqual(migrated.capability_rows()['read_inventory']['status'], 'verified')


class CacheTests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def test_ttl_hit_expiry_and_cleanup(self):
        clock = [1000]
        cache = MetadataCache(self.store, lambda: clock[0])
        cache.put('title:themoviedb:movie:1', {'id': 1}, 10)
        self.assertEqual(cache.get('title:themoviedb:movie:1'), {'id': 1})
        clock[0] = 1011
        self.assertIsNone(cache.get('title:themoviedb:movie:1'))
        self.assertEqual(cache.get_record('title:themoviedb:movie:1')['value'], {'id': 1})
        self.assertEqual(cache.stats()['total'], 1)
        self.assertEqual(cache.stats()['expired'], 1)
        self.assertEqual(cache.cleanup_expired(), 1)
        self.assertEqual(cache.stats()['total'], 0)

    def test_refresh_preserves_first_stored_at(self):
        clock = [1000]
        cache = MetadataCache(self.store, lambda: clock[0])
        cache.put('x', {'id': 1}, 10)
        first = cache.get_record('x')['first_stored_at']
        clock[0] = 1001
        cache.put('x', {'id': 2}, 10)
        self.assertEqual(cache.get_record('x')['first_stored_at'], first)
        self.assertEqual(cache.get('x'), {'id': 2})

    def test_expired_cleanup_removes_only_expired(self):
        clock = [1000]
        cache = MetadataCache(self.store, lambda: clock[0])
        cache.put('a', {'id': 1}, 10)
        cache.put('b', {'id': 2}, 100)
        clock[0] = 1011
        self.assertEqual(cache.cleanup_expired(), 1)
        self.assertEqual(cache.get('b'), {'id': 2})

    def test_stale_metadata_is_used_only_with_marker(self):
        scanner = ScanService(self.store, lambda: None, lambda: None, dict(DEFAULTS), self.context)
        scanner.cache.put('title:themoviedb:movie:1', {'id': 1, 'title': 'old'}, 10)
        with self.store.transaction() as tx:
            record = tx.get(scanner.cache.NS, 'title:themoviedb:movie:1')
            record['expires_at'] = 0
            tx.put(scanner.cache.NS, 'title:themoviedb:movie:1', record)

        class Broken:
            def title(self, *a, **k):
                raise Exception('upstream down')
        work = {'kind': 'title', 'key': 'themoviedb:movie:1'}
        data = scanner._metadata_value(work, 'title:themoviedb:movie:1', 10,
                                       lambda: Broken().title())
        self.assertEqual(data['title'], 'old')
        self.assertIn('metadata_stale', work)

    def test_cache_size_limit_evicts(self):
        cache = MetadataCache(self.store, max_bytes=1)
        cache.put('large', {'id': 1, 'payload': 'x' * 200}, 100)
        self.assertIsNone(cache.get('large'))
        self.assertEqual(cache.stats()['total'], 0)


class PollTests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def test_poll_enqueues_dirty_target_and_advances_state(self):
        class Emby:
            def server(self): return {'id': 'srv', 'version': '4.10.2.0', 'name': 'emby'}
            def libraries(self): return [{'id': 'a', 'name': 'library', 'type': 'movies'}]
            def changed_page(self, server_id, library_id, offset, count, since):
                return {'Items': [{'Id': '1', 'Type': 'Movie', 'ProviderIds': {'Tmdb': '101'},
                                   'server_id': 'srv', 'library_ids': ['a']}],
                        'TotalRecordCount': 1}
        with self.store.transaction() as tx:
            tx.put('state', 'active', {'generation': 'g', 'inventory_generation': 'g',
                                       'observed_at': utcnow(), 'libraries': [], 'server': {'id': 'srv'}})
        scanner = ScanService(self.store, lambda: Emby(), lambda: None, dict(DEFAULTS), self.context)
        task = scanner.start('poll', since='2026-11-12T00:00:00+00:00')
        for _ in range(20):
            current = self.store.get('tasks', task['id'])
            if current['state'] in ('SUCCEEDED', 'FAILED', 'CANCELLED'):
                break
            current['not_before'] = 0
            with self.store.transaction() as tx:
                tx.put('tasks', task['id'], current)
            scanner.tick()
        result = self.store.get('tasks', task['id'])
        self.assertEqual(result['state'], 'SUCCEEDED')
        self.assertEqual(len(self.store.list('dirty')), 1)
        self.assertEqual(self.store.get('state', 'poll_state')['dirty_pending'], 1)

    def test_poll_duplicate_item_does_not_advance_watermark(self):
        class Emby:
            def server(self): return {'id': 'srv', 'version': '4.10.2.0', 'name': 'emby'}
            def libraries(self): return [{'id': 'a', 'name': 'library', 'type': 'movies'}]
            def changed_page(self, server_id, library_id, offset, count, since):
                return {'Items': [{'Id': '1', 'Type': 'Movie', 'ProviderIds': {'Tmdb': '101'},
                                   'server_id': 'srv', 'library_ids': ['a']}],
                        'TotalRecordCount': 2}
        with self.store.transaction() as tx:
            tx.put('state', 'active', {'generation': 'g', 'inventory_generation': 'g',
                                       'observed_at': utcnow(), 'libraries': [], 'server': {'id': 'srv'}})
        scanner = ScanService(self.store, lambda: Emby(), lambda: None,
                              dict(DEFAULTS, emby_page_size=1), self.context)
        task = scanner.start('poll', since='2026-11-12T00:00:00+00:00')
        for _ in range(20):
            current = self.store.get('tasks', task['id'])
            if current['state'] in ('SUCCEEDED', 'FAILED', 'CANCELLED'):
                break
            current['not_before'] = 0
            with self.store.transaction() as tx:
                tx.put('tasks', task['id'], current)
            scanner.tick()
        result = self.store.get('tasks', task['id'])
        self.assertEqual(result['state'], 'FAILED')
        self.assertEqual(result['errors'][-1]['code'], 'POLL_PAGINATION_DRIFT')
        self.assertIsNone((self.store.get('state', 'poll_state', {}) or {}).get('watermark'))


class CoverageTests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def test_only_active_subscription_counts(self):
        class Reader:
            rows = [{'media_source': 'themoviedb', 'media_id': '1', 'type': '电影',
                     'season': None, 'state': '订阅中'}]
            def list_all(self): return list(self.rows)
        service = SubscriptionCoverage(Reader())
        groups = [{'rows': [{'media_source': 'themoviedb', 'media_type': 'movie', 'media_id': '1',
                             'season': None, 'inventory_state': 'missing'}]}]
        service.overlay(groups, ttl=60)
        self.assertTrue(groups[0]['rows'][0]['covered'])
        Reader.rows = [{'media_source': 'themoviedb', 'media_id': '1', 'type': '电影',
                        'season': None, 'state': '已暂停'}]
        service = SubscriptionCoverage(Reader())
        groups = [{'rows': [{'media_source': 'themoviedb', 'media_type': 'movie', 'media_id': '1',
                             'season': None, 'inventory_state': 'missing'}]}]
        service.overlay(groups, ttl=60)
        self.assertFalse(groups[0]['rows'][0]['covered'])

    def test_tv_range_and_paused_subscriptions_do_not_cover(self):
        class Reader:
            rows = [{'media_source': 'themoviedb', 'media_id': '2', 'type': '电视剧',
                     'season': 1, 'state': '订阅中', 'start_episode': 2, 'total_episode': 2}]
            def list_all(self): return list(self.rows)
        service = SubscriptionCoverage(Reader())
        rows = [
            {'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': '2', 'season': 1,
             'episode': 1, 'inventory_state': 'missing'},
            {'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': '2', 'season': 1,
             'episode': 2, 'inventory_state': 'missing'},
            {'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': '2', 'season': 1,
             'episode': 3, 'inventory_state': 'missing'},
        ]
        groups = [{'rows': rows}]
        service.overlay(groups, ttl=60)
        self.assertEqual([r['covered'] for r in rows], [False, True, False])
        Reader.rows = [{'media_source': 'themoviedb', 'media_id': '2', 'type': '电视剧',
                        'season': 1, 'state': '已暂停'}]
        service = SubscriptionCoverage(Reader())
        groups = [{'rows': rows}]
        service.overlay(groups, ttl=60)
        self.assertFalse(any(r['covered'] for r in rows))

    def test_idempotency_cleanup_preserves_unknown_and_new(self):
        with self.store.transaction() as tx:
            tx.put('quick_actions', 'done', {'state': 'FINISHED', 'items': []})
            tx.put('quick_actions', 'unknown', {'state': 'UNKNOWN', 'items': []})
            tx.put('quick_idempotency', 'old', {'batch_id': 'done', 'created_epoch': 100})
            tx.put('quick_idempotency', 'unknown', {'batch_id': 'unknown', 'created_epoch': 100})
            tx.put('quick_idempotency', 'new', {'batch_id': 'done', 'created_epoch': 9999999999})
        self.assertEqual(cleanup_idempotency(self.store, 7), 1)
        self.assertIsNone(self.store.get('quick_idempotency', 'old'))
        self.assertIsNotNone(self.store.get('quick_idempotency', 'unknown'))
        self.assertIsNotNone(self.store.get('quick_idempotency', 'new'))


class SchedulerTests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def test_partial_report_published_only_for_cold_start(self):
        with self.store.transaction() as tx:
            tx.put('groups:g', 'group', {'key': 'group', 'rows': []})
            tx.put('diagnostics', 'g', {'items': []})
        scanner = ScanService(self.store, lambda: None, lambda: None, dict(DEFAULTS), self.context)
        task = {'kind': 'baseline', 'generation': 'g', 'metadata_done': 25,
                'metadata_queue': [{}] * 75, 'partial_stage': 0, 'created_at': utcnow(),
                'server': {'id': 'srv', 'version': '4.10.2.0'}, 'libraries': []}
        scanner._maybe_publish_partial(task)
        active = self.store.get('state', 'active')
        self.assertTrue(active['partial'])
        self.assertEqual(active['progress'], {'done': 25, 'total': 100})
        self.assertEqual(task['partial_stage'], 1)
        generation = active['generation']
        self.assertEqual(len(self.store.list('groups:' + generation)), 1)
        with self.store.transaction() as tx:
            tx.put('state', 'active', {'generation': 'full', 'metadata_complete': True})
        task2 = dict(task, metadata_done=50, partial_stage=1, metadata_queue=[{}] * 50)
        scanner._maybe_publish_partial(task2)
        self.assertEqual(self.store.get('state', 'active')['generation'], 'full')

    def test_dirty_queue_triggers_fast_dirty_refresh(self):
        class Scanner:
            def __init__(self, store):
                self.store, self.started, self.config = store, [], dict(DEFAULTS)
            def start(self, kind, since=None):
                self.started.append(kind)
                return {'kind': kind}
        with self.store.transaction() as tx:
            tx.put('state', 'active', {'generation': 'g', 'inventory_generation': 'g',
                                       'observed_at': utcnow()})
            tx.put('dirty', 'themoviedb:movie:1', {'target': 'themoviedb:movie:1', 'revision': 1})
        scanner = Scanner(self.store)
        scheduler = ScanScheduler(scanner)
        self.assertEqual(scheduler.due(), 'dirty_refresh')
        self.assertEqual(scheduler.start_due()['kind'], 'dirty_refresh')
        self.assertEqual(scanner.started, ['dirty_refresh'])


class DiagnosticBundleTests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def test_bundle_redacts_sensitive_values_and_includes_tasks(self):
        from types import SimpleNamespace
        from mediagaps.services.diagnostics import build_bundle
        with self.store.transaction() as tx:
            tx.put('state', 'active', {'generation': 'g'})
            tx.put('tasks', 't', {'id': 't', 'state': 'FAILED', 'kind': 'baseline',
                                  'generation': 'g', 'errors': [{'code': 'X'}]})
        plugin = SimpleNamespace(store=self.store, plugin_version='0.5.0', fingerprint='f',
                                 startup_error=None, context={'scope_id': 's'},
                                 config={'subscription_enabled': False, 'password': 'secret'},
                                 capabilities=lambda: {'read_inventory': {'status': 'verified'}})
        bundle = build_bundle(plugin)
        self.assertEqual(bundle['config']['password'], '<redacted>')
        self.assertEqual(bundle['tasks'][0]['error_count'], 1)
        self.assertEqual(bundle['plugin_version'], '0.5.0')


class IdentityConversionTests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def test_imdb_identity_is_converted_before_index(self):
        class Emby:
            def server(self): return {'id': 'srv', 'version': '4.10.2.0', 'name': 'emby'}
            def libraries(self): return [{'id': 'a', 'type': 'movies'}]
            def page(self, server_id, library_id, offset, count):
                return {'Items': [{'Id': '1', 'Type': 'Movie', 'ProviderIds': {'Imdb': 'tt1'},
                                   'server_id': 'srv', 'library_ids': ['a'], 'IsFolder': False,
                                   'LocationType': 'FileSystem'}], 'TotalRecordCount': 1}
        class Metadata:
            def convert_identity(self, source, media_id, media_type):
                return {'id': '101', 'title': 'Fixture', 'year': '2020'}
            def title(self, media_type, media_id, season=None):
                return {'id': 101, 'title': 'Fixture', 'release_date': '2020-01-01'}
        scanner = ScanService(self.store, lambda: Emby(), lambda: Metadata(), dict(DEFAULTS), self.context)
        with self.store.transaction() as tx:
            tx.put('state', 'context', self.context)
        task = scanner.start()
        for _ in range(30):
            current = self.store.get('tasks', task['id'])
            if current['state'] in ('SUCCEEDED', 'FAILED', 'CANCELLED'):
                break
            current['not_before'] = 0
            with self.store.transaction() as tx:
                tx.put('tasks', task['id'], current)
            scanner.tick()
        result = self.store.get('tasks', task['id'])
        self.assertEqual(result['state'], 'SUCCEEDED')
        item = self.store.get('items:' + result['generation'], '1')
        self.assertEqual(item['ProviderIds']['Tmdb'], '101')
        self.assertEqual(result['errors'], [])


class TargetRefreshTests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def seed(self):
        with self.store.transaction() as tx:
            tx.put('state', 'active', {'generation': 'g', 'inventory_generation': 'g',
                'catalog_revision': 0, 'coverage': 'complete', 'metadata_complete': False,
                'server': {'id': 'srv', 'version': '4.10.2.0'}, 'libraries': []})
            tx.put('groups:g', 'movie:1', {'key': 'movie:1', 'title': 'Movie 1', 'rows': [{
                'key': 'themoviedb:movie:1', 'media_source': 'themoviedb', 'media_type': 'movie',
                'media_id': '1', 'season': None, 'episode': None, 'inventory_state': 'missing',
                'eligibility': 'eligible', 'diagnostic_codes': [],
                'absence_evidence': {'observed_at': utcnow()}}]})
            tx.put('diagnostics', 'g', {'items': []})

    def test_positive_refresh_patches_in_place_without_copying_generation(self):
        self.seed()
        class Emby:
            def target_items(self, server_id, target, series_ids=()):
                return [{'Id': '9', 'Type': 'Movie', 'ProviderIds': {'Tmdb': '1'},
                         'server_id': 'srv', 'library_ids': ['lib1'], 'IsFolder': False,
                         'LocationType': 'FileSystem'}]
        service = TargetRefresh(self.store, lambda: Emby(), self.context)
        result = service.refresh('themoviedb:movie:1')
        self.assertEqual(result['status'], 'OWNED')
        self.assertEqual(result['patched'], 1)
        active = self.store.get('state', 'active')
        self.assertEqual(active['generation'], 'g')
        self.assertEqual(active['catalog_revision'], 1)
        group = self.store.get('groups:g', 'movie:1')
        self.assertEqual(group['rows'][0]['inventory_state'], 'owned')
        self.assertEqual(group['library_ids'], ['lib1'])

    def test_no_fresh_copy_leaves_report_unchanged(self):
        self.seed()
        class Emby:
            def target_items(self, server_id, target, series_ids=()): return []
        service = TargetRefresh(self.store, lambda: Emby(), self.context)
        result = service.refresh('themoviedb:movie:1')
        self.assertEqual(result['status'], 'UNCHANGED')
        self.assertEqual(self.store.get('state', 'active')['generation'], 'g')
        self.assertEqual(self.store.get('state', 'active')['catalog_revision'], 0)


if __name__ == '__main__':
    unittest.main()
