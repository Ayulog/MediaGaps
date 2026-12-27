"""Comprehensive offline regression suite for MediaGaps 0.5.0 features."""
import sys
import types
import unittest
from unittest.mock import Mock, patch

import bootstrap
import test_api as api_fixtures
import test_recovery as fixtures
from test_domain import item
from mediagaps.adapters.host import EmbyReadAdapter, list_emby_servers, runtime_contract_check
from mediagaps.config import DEFAULTS, validate_config
from mediagaps.domain.models import DomainError, build_inventory
from mediagaps.services.cache import MetadataCache
from mediagaps.services.notify import GapNotifier, find_new_gaps, format_notification
from mediagaps.services.scanning import ScanService
from mediagaps.services.target_refresh import TargetRefresh


class ConfigAndHostV050Tests(unittest.TestCase):
    def test_legacy_04x_config_keys_migrate_gracefully(self):
        cfg = validate_config({
            'enabled': True, 'plan_ttl_seconds': 120, 'recheck_evidence_minutes': 4320,
            'emby_server': '  MyEmby  ', 'excluded_libraries': ['lib2', 'lib1', 'lib2'],
            'notify_new_gaps': True,
        })
        self.assertEqual(cfg['emby_server'], 'MyEmby')
        self.assertEqual(cfg['excluded_libraries'], ['lib1', 'lib2'])
        self.assertTrue(cfg['notify_new_gaps'])
        self.assertNotIn('plan_ttl_seconds', cfg)
        self.assertNotIn('recheck_evidence_minutes', cfg)
        with self.assertRaises(DomainError):
            validate_config({'unknown_setting': 1})

    def test_multi_server_selection_and_excluded_libraries(self):
        emby_a = types.SimpleNamespace(name='Emby-Main', type='emby', instance=Mock(user='u1'))
        emby_b = types.SimpleNamespace(name='Emby-Backup', type='emby', instance=Mock(user='u2'))
        plex = types.SimpleNamespace(name='Plex-Home', type='plex', instance=Mock())

        def with_services(svc_map):
            mod = types.ModuleType('app.sdk.services')
            mod.MediaServerHelper = lambda: types.SimpleNamespace(get_services=lambda: svc_map)
            return patch.dict(sys.modules, {'app.sdk.services': mod})

        # Single Emby alongside Plex auto-selects Emby cleanly.
        with with_services({'a': emby_a, 'p': plex}):
            self.assertEqual(list_emby_servers(), [{'name': 'Emby-Main', 'type': 'emby'}])
            adapter = EmbyReadAdapter()
            self.assertEqual(adapter.name, 'Emby-Main')

        # Multiple Emby without server_name raises MULTIPLE_EMBY_SERVERS; with server_name succeeds.
        with with_services({'a': emby_a, 'b': emby_b, 'p': plex}):
            with self.assertRaises(DomainError) as err:
                EmbyReadAdapter()
            self.assertEqual(err.exception.code, 'MULTIPLE_EMBY_SERVERS')
            adapter = EmbyReadAdapter(server_name='Emby-Backup', excluded_library_ids=['2'])
            self.assertEqual(adapter.name, 'Emby-Backup')
            adapter._get = Mock(return_value=[
                {'ItemId': '1', 'Name': '电影', 'CollectionType': 'movies'},
                {'ItemId': '2', 'Name': '杂项', 'CollectionType': 'mixed'},
                {'ItemId': '3', 'Name': '剧集', 'CollectionType': 'tvshows'},
            ])
            self.assertEqual([r['id'] for r in adapter.all_libraries()], ['1', '2', '3'])
            self.assertEqual([r['id'] for r in adapter.libraries()], ['1', '3'])

    def test_runtime_contract_check_reports_live_capabilities(self):
        caps = runtime_contract_check()
        self.assertEqual(caps['selected_only']['status'], 'unavailable')
        self.assertEqual(caps['frozen_current']['status'], 'unavailable')
        self.assertIn('read_inventory', caps)
        self.assertIn('notify', caps)


class ScanPerformanceV050Tests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def test_cached_metadata_finishes_in_single_tick_without_rpm_sleep(self):
        # Seed 40 cached movies and verify a single tick processes ALL 40 without sleeping!
        inv = [item(str(i), tmdb=str(1000 + i)) for i in range(1, 41)]
        emby = Mock()
        emby.server.return_value = {'id': 'srv', 'version': '4.9.0.0', 'name': 'emby'}
        emby.libraries.return_value = [{'id': 'a', 'type': 'movies'}]
        emby.page.return_value = {'Items': inv, 'TotalRecordCount': len(inv)}
        metadata = Mock()
        metadata.title.side_effect = AssertionError('Cache hits must never hit TMDB network')
        scanner = ScanService(self.store, lambda: emby, lambda: metadata, dict(DEFAULTS), self.context)
        for i in range(1, 41):
            scanner.cache.put(f'title:themoviedb:movie:{1000 + i}', {
                'id': 1000 + i, 'title': f'Cached {i}', 'original_title': f'Orig {i}',
                'release_date': '2020-01-01', 'vote_average': 7.5, 'vote_count': 100,
            }, 86400)
        with self.store.transaction() as tx:
            tx.put('state', 'context', self.context)
        task = scanner.start('baseline')
        # Run discover -> libraries -> inventory (3 network ticks), then cache hits should race through!
        ticks = 0
        for _ in range(12):
            cur = self.store.get('tasks', task['id'])
            if cur['state'] == 'SUCCEEDED':
                break
            cur['not_before'] = 0
            with self.store.transaction() as tx:
                tx.put('tasks', task['id'], cur)
            scanner.tick()
            ticks += 1
        final = self.store.get('tasks', task['id'])
        self.assertEqual(final['state'], 'SUCCEEDED')
        self.assertEqual(final['metadata_done'], 40)
        # 3 Emby ticks + 3 partial-milestone yields + 1 final = <= 8 ticks total (instead of 44+ ticks!)
        self.assertLessEqual(ticks, 9)
        metadata.title.assert_not_called()

    def test_tmdb_concurrency_batches_uncached_requests(self):
        inv = [item(str(i), tmdb=str(2000 + i)) for i in range(1, 5)]
        emby = Mock()
        emby.server.return_value = {'id': 'srv', 'version': '4.9.0.0', 'name': 'emby'}
        emby.libraries.return_value = [{'id': 'a', 'type': 'movies'}]
        emby.page.return_value = {'Items': inv, 'TotalRecordCount': len(inv)}
        metadata = Mock()
        metadata.title.side_effect = lambda kind, mid, season=None: {
            'id': int(mid), 'title': f'M{mid}', 'original_title': f'Orig{mid}',
            'release_date': '2020-01-01', 'vote_average': 8.0, 'vote_count': 50,
        }
        cfg = dict(DEFAULTS, tmdb_concurrency=4)
        scanner = ScanService(self.store, lambda: emby, lambda: metadata, cfg, self.context)
        with self.store.transaction() as tx:
            tx.put('state', 'context', self.context)
        task = scanner.start('baseline')
        # Drive to metadata phase
        for _ in range(4):
            cur = self.store.get('tasks', task['id'])
            cur['not_before'] = 0
            with self.store.transaction() as tx:
                tx.put('tasks', task['id'], cur)
            scanner.tick()
        cur = self.store.get('tasks', task['id'])
        # After discover(1) + libraries(1) + inventory+index(1) + 1 metadata tick with concurrency=4:
        self.assertEqual(cur['metadata_done'], 4)
        self.assertEqual(metadata.title.call_count, 4)

    def test_multi_episode_limit_config_is_honored(self):
        series = item('s1', kind='Series', tmdb='301')
        ep_span = item('e1', kind='Episode', tmdb='999', SeriesId='s1', ParentIndexNumber=1, IndexNumber=1, IndexNumberEnd=5)
        inv_strict = build_inventory([series, ep_span], complete=True, multi_episode_limit=3)
        self.assertEqual(inv_strict.evidence, {})
        inv_ok = build_inventory([series, ep_span], complete=True, multi_episode_limit=5)
        self.assertEqual(len(inv_ok.evidence), 5)

    def test_dirty_refresh_updates_single_group_in_place_and_notifies(self):
        emby = Mock()
        emby.server.return_value = {'id': 'srv', 'version': '4.9.0.0', 'name': 'emby'}
        emby.libraries.return_value = [{'id': 'a', 'type': 'movies'}]
        emby.target_items.return_value = [item('1', tmdb='101', library_ids=['a'])]
        metadata = Mock()
        metadata.title.return_value = {'id': 101, 'title': '电影1', 'belongs_to_collection': {'id': 10, 'name': '合集10'}}
        metadata.collection.return_value = [
            {'id': '101', 'title': '电影1', 'date': '2020-01-01'},
            {'id': '102', 'title': '电影2', 'date': '2020-01-01'},
            {'id': '103', 'title': '电影3', 'date': '2020-01-01'},
        ]
        sent = []
        cfg = dict(DEFAULTS, notify_new_gaps=True)
        notifier = GapNotifier(self.store, cfg, send_fn=lambda title, text: sent.append((title, text)))
        scanner = ScanService(self.store, lambda: emby, lambda: metadata, cfg, self.context, notifier=notifier)
        with self.store.transaction() as tx:
            tx.put('state', 'context', self.context)
            tx.put('state', 'active', {
                'generation': 'g1', 'inventory_generation': 'g1', 'catalog_revision': 0,
                'coverage': 'complete', 'metadata_complete': True,
                'negative_evidence': {'method': 'two-pass-per-library-v3', 'scope_hash': 'h', 'inventory_finished_at': '2026-11-19T00:00:00Z'},
                'server': {'id': 'srv', 'version': '4.9.0.0'}, 'libraries': [{'id': 'a', 'type': 'movies'}],
            })
            tx.put('groups:g1', 'collection:10', {
                'key': 'collection:10', 'title': '合集10', 'historical': False,
                'rows': [
                    {'key': 'themoviedb:movie:101', 'media_source': 'themoviedb', 'media_type': 'movie',
                     'media_id': '101', 'title': '电影1', 'season': None, 'episode': None,
                     'inventory_state': 'owned', 'eligibility': 'eligible', 'evidence_refs': [{'item_id': '1', 'library_ids': ['a']}]},
                    {'key': 'themoviedb:movie:102', 'media_source': 'themoviedb', 'media_type': 'movie',
                     'media_id': '102', 'title': '电影2', 'season': None, 'episode': None,
                     'inventory_state': 'missing', 'eligibility': 'eligible'},
                ],
            })
            tx.put('dirty', 'themoviedb:movie:101', {'target': 'themoviedb:movie:101', 'revision': 1})
        task = scanner.start('dirty_refresh')
        for _ in range(10):
            cur = self.store.get('tasks', task['id'])
            if cur['state'] in ('SUCCEEDED', 'FAILED'):
                break
            cur['not_before'] = 0
            with self.store.transaction() as tx:
                tx.put('tasks', task['id'], cur)
            scanner.tick()
        final = self.store.get('tasks', task['id'])
        self.assertEqual(final['state'], 'SUCCEEDED')
        active = self.store.get('state', 'active')
        self.assertEqual(active['generation'], 'g1')
        self.assertEqual(active['catalog_revision'], 1)
        self.assertEqual(self.store.list_all('dirty'), [])
        group = self.store.get('groups:g1', 'collection:10')
        self.assertEqual(len(group['rows']), 3)
        # Newly discovered movie 103 triggered exactly one notification!
        self.assertEqual(len(sent), 1)
        self.assertIn('电影3', sent[0][1])
        self.assertNotIn('电影2', sent[0][1])


class NotifierV050Tests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def test_notifier_skips_baseline_respects_quiet_hours_and_deduplicates(self):
        sent = []
        old_g = [{'key': 'tv:10:1', 'title': '测试剧', 'historical': False, 'rows': [
            {'key': 'themoviedb:tv:10:1:1', 'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': '10',
             'season': 1, 'episode': 1, 'title': '测试剧', 'eligibility': 'eligible', 'inventory_state': 'missing'},
        ]}]
        new_g = [{'key': 'tv:10:1', 'title': '测试剧', 'historical': False, 'rows': [
            {'key': 'themoviedb:tv:10:1:1', 'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': '10',
             'season': 1, 'episode': 1, 'title': '测试剧', 'eligibility': 'eligible', 'inventory_state': 'missing'},
            {'key': 'themoviedb:tv:10:1:2', 'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': '10',
             'season': 1, 'episode': 2, 'title': '测试剧', 'eligibility': 'eligible', 'inventory_state': 'missing'},
        ]}]
        self.assertEqual([x['episode'] for x in find_new_gaps(old_g, new_g)], [2])
        title, body = format_notification(find_new_gaps(old_g, new_g))
        self.assertIn('1 季剧集', title)
        self.assertIn('E02', body)

        # Opt-in disabled -> never sends
        cfg = dict(DEFAULTS, notify_new_gaps=False)
        notifier = GapNotifier(self.store, cfg, send_fn=lambda t, b: sent.append((t, b)))
        self.assertFalse(notifier.on_report_updated(old_g, new_g))
        self.assertEqual(sent, [])

        # Enabled but baseline -> never sends
        cfg['notify_new_gaps'] = True
        self.assertFalse(notifier.on_report_updated(old_g, new_g, kind='baseline'))
        self.assertEqual(sent, [])

        # Quiet hours -> stages pending, does not send yet
        with patch('mediagaps.services.notify._quiet', return_value=True):
            self.assertFalse(notifier.on_report_updated(old_g, new_g, kind='target_refresh'))
            self.assertEqual(sent, [])
            self.assertEqual(len(self.store.get('state', 'notify_pending')['items']), 1)

        # Outside quiet hours -> flushes staged notification once, then deduplicates
        with patch('mediagaps.services.notify._quiet', return_value=False):
            self.assertTrue(notifier.flush_pending())
            self.assertEqual(len(sent), 1)
            self.assertFalse(notifier.on_report_updated(old_g, new_g, kind='target_refresh'))
            self.assertEqual(len(sent), 1)


class APIV050Tests(unittest.TestCase):
    setUpStorage = api_fixtures.APITests.setUpStorage
    setUp = api_fixtures.APITests.setUp
    tearDown = api_fixtures.APITests.tearDown

    def test_etag_unchanged_batch_presentation_group_refresh_and_ignore_enrichment(self):
        with self.store.transaction() as tx:
            tx.put('state', 'active', {
                'generation': 'g1', 'inventory_generation': 'g1', 'catalog_revision': 0,
                'coverage': 'complete', 'metadata_complete': True,
                'server': {'id': 'srv', 'version': '4.9.0.0'},
                'libraries': [{'id': 'lib1', 'name': '影视库', 'type': 'mixed'}],
            })
            tx.put('groups:g1', 'movie:10', {
                'key': 'movie:10', 'title': '流浪地球', 'original_title': 'The Wandering Earth',
                'poster': '/earth.jpg', 'historical': False, 'library_ids': ['lib1'],
                'rows': [{
                    'key': 'themoviedb:movie:10', 'media_source': 'themoviedb', 'media_type': 'movie',
                    'media_id': '10', 'title': '流浪地球', 'original_title': 'The Wandering Earth',
                    'year': 2019, 'poster': '/earth.jpg', 'season': None, 'episode': None,
                    'inventory_state': 'missing', 'eligibility': 'eligible', 'evidence_refs': [],
                }],
            })
        # 1. ETag unchanged check
        self.plugin.context['scope_id'] = 'scope-test'
        first = self.client.get('/v1/reports/catalog', headers=self.headers).json()['data']['result']
        etag = first['etag']
        self.assertTrue(etag)
        second = self.client.get(f'/v1/reports/catalog?etag={etag}', headers=self.headers).json()['data']['result']
        self.assertEqual(first['scope_id'], 'scope-test')
        self.assertEqual(second['scope_id'], 'scope-test')
        self.assertTrue(second['unchanged'])
        self.assertNotIn('items', second)

        # 2. Batch presentation endpoint
        adapter = Mock()
        adapter.title.return_value = {
            'id': 10, 'title': '流浪地球', 'original_title': 'The Wandering Earth',
            'poster_path': '/earth.jpg', 'vote_average': 7.8, 'vote_count': 500,
        }
        self.plugin.scanner = types.SimpleNamespace(cache=MetadataCache(self.store), metadata_factory=lambda: adapter)
        pres = self.client.post('/v1/reports/presentation/batch', headers=self.headers,
                                json={'keys': ['movie:10', 'movie:10', 'movie:999']}).json()['data']['result']
        self.assertEqual(pres['movie:10']['vote_average'], 7.8)
        self.assertEqual(pres['movie:10']['original_title'], 'The Wandering Earth')

        # 3. Enriched ignore rules + batch-delete
        added = self.client.post('/v1/ignore-rules/batch', headers=self.headers, json={
            'items': [{'kind': 'collection', 'target': 'movie:10', 'reason': '不想看'}]}).json()['data']['result']
        self.assertEqual(added['added'], 1)
        rules = self.client.get('/v1/ignore-rules', headers=self.headers).json()['data']['result']
        self.assertEqual(rules[0]['display_title'], '流浪地球')
        self.assertEqual(rules[0]['poster'], '/earth.jpg')
        self.assertEqual(rules[0]['kind_label'], '合集/电影')
        restored = self.client.post('/v1/ignore-rules/batch-delete', headers=self.headers,
                                    json={'ids': [rules[0]['id']]}).json()['data']['result']
        self.assertEqual(restored['restored'], 1)

        # 4. Single-card group refresh updates in-place and invalidates ETag
        emby = Mock()
        emby.target_items.return_value = [item('9', tmdb='10', library_ids=['lib1'])]
        self.plugin.target_refresh = TargetRefresh(self.store, lambda: emby, self.context)
        refreshed = self.client.post('/v1/groups/movie:10/refresh', headers=self.headers).json()['data']['result']
        self.assertEqual(refreshed['status'], 'OWNED')
        self.assertEqual(refreshed['patched'], 1)
        after = self.client.get(f'/v1/reports/catalog?etag={etag}', headers=self.headers).json()['data']['result']
        self.assertFalse(after.get('unchanged', False))
        self.assertEqual(after['items'][0]['summary']['owned'], 1)

    def test_report_catalog_triggers_ensure_scheduled_and_cleanup_vacuums(self):
        with self.store.transaction() as tx:
            tx.put('state', 'active', {
                'generation': 'g1', 'inventory_generation': 'g1', 'catalog_revision': 0,
                'coverage': 'complete', 'metadata_complete': True,
                'server': {'id': 'srv', 'version': '4.9.0.0'}, 'libraries': [],
            })
        called = []
        self.plugin.ensure_scheduled = lambda: called.append(True)
        resp = self.client.get('/v1/reports/catalog', headers=self.headers)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(called), 1)
        clean = self.client.post('/v1/cache/cleanup', headers=self.headers,
                                 json={'keep_generations': 2}).json()['data']['result']
        self.assertTrue(clean['vacuumed'])



if __name__ == '__main__':
    unittest.main()
