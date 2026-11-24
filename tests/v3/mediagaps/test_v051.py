"""Offline regression suite for MediaGaps 0.5.1 optimizations and bug fixes."""
import copy
import threading
import types
import unittest
from datetime import date
from unittest.mock import Mock, patch

import bootstrap
import test_api as api_fixtures
import test_recovery as fixtures
from test_domain import item
from mediagaps.adapters.host import EmbyReadAdapter
from mediagaps.config import DEFAULTS, validate_config
from mediagaps.domain.gaps import compile_rules, is_ignored, ignored_diagnostics, report_units
from mediagaps.domain.models import DomainError, TitleKey, Unit, build_inventory
from mediagaps.services.cache import MetadataCache
from mediagaps.services.notify import GapNotifier
from mediagaps.services.scanning import ScanService
from mediagaps.services.suspects import build_suspects


class StoreAndConfigV051Tests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def test_sqlite_wal_upsert_put_many_copy_namespace_and_has_active_task(self):
        with self.engine.connect() as conn:
            mode = conn.exec_driver_sql('PRAGMA journal_mode').scalar_one()
        self.assertEqual(str(mode).lower(), 'wal')

        with self.store.transaction() as tx:
            tx.put('items:g1', 'k1', {'v': 1})
            tx.put('items:g1', 'k1', {'v': 2})
            batch = {f'b{i}': {'idx': i} for i in range(600)}
            tx.put_many('items:g1', batch)
            tx.put_many('items:g1', {'b0': {'idx': 999}})

        with self.engine.connect() as conn:
            rev_k1 = conn.execute(
                self.store.records.select().where(
                    self.store.records.c.namespace == 'items:g1',
                    self.store.records.c.key == 'k1',
                )
            ).mappings().one()['revision']
            rev_b0 = conn.execute(
                self.store.records.select().where(
                    self.store.records.c.namespace == 'items:g1',
                    self.store.records.c.key == 'b0',
                )
            ).mappings().one()['revision']
        self.assertEqual(rev_k1, 2)
        self.assertEqual(rev_b0, 2)
        self.assertEqual(self.store.get('items:g1', 'b0')['idx'], 999)
        self.assertEqual(len(self.store.list_all('items:g1')), 601)

        with self.store.transaction() as tx:
            tx.put('items:g2', 'stale', {'old': True})
            copied = tx.copy_namespace('items:g1', 'items:g2')
        self.assertEqual(copied, 601)
        self.assertIsNone(self.store.get('items:g2', 'stale'))
        self.assertEqual(self.store.get('items:g2', 'b599')['idx'], 599)

        self.assertFalse(self.store.has_active_task())
        with self.store.transaction() as tx:
            tx.put('tasks', 't1', {'id': 't1', 'state': 'QUEUED'})
        self.assertTrue(self.store.has_active_task(('QUEUED', 'RUNNING')))
        with self.store.transaction() as tx:
            tx.put('tasks', 't1', {'id': 't1', 'state': 'SUCCEEDED'})
        self.assertFalse(self.store.has_active_task(('QUEUED', 'RUNNING')))

    def test_validate_config_reports_specific_field_errors(self):
        cases = [
            ({'unknown_foo': 1}, 'unknown_foo'),
            ({'enabled': 'yes'}, 'enabled'),
            ({'tmdb_rpm': 9999}, 'tmdb_rpm'),
            ({'timezone': 'Mars/Olympus'}, '时区'),
            ({'quiet_hours': '25:00-07:00'}, 'HH:MM-HH:MM'),
        ]
        for payload, hint in cases:
            with self.assertRaises(DomainError) as err:
                validate_config(payload)
            self.assertEqual(err.exception.code, 'INVALID_SETTINGS')
            self.assertIn(hint, str(err.exception))


class RulesAndScannerV051Tests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def test_compiled_rules_match_legacy_helpers_and_out_of_range_taint(self):
        rules = [
            {'kind': 'collection', 'target': 'collection:1', 'active': True},
            {'kind': 'title', 'target': 'themoviedb:tv:200', 'active': True},
            {'kind': 'season', 'target': 'themoviedb:tv:300:2', 'active': True},
            {'kind': 'unit', 'target': 'themoviedb:movie:50', 'active': True},
            {'kind': 'unit', 'target': 'themoviedb:movie:51', 'active': False},
            {'kind': 'diagnostic', 'target': 'NUMBERING_SUSPECT', 'active': True},
        ]
        compiled = compile_rules(rules)
        rows = [
            ('collection:1', {'key': 'themoviedb:movie:1', 'media_source': 'themoviedb', 'media_type': 'movie', 'media_id': '1', 'season': None, 'diagnostic_codes': []}),
            ('tv:200:1', {'key': 'themoviedb:tv:200:1:1', 'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': '200', 'season': 1, 'diagnostic_codes': ['NUMBERING_SUSPECT']}),
            ('tv:300:2', {'key': 'themoviedb:tv:300:2:1', 'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': '300', 'season': 2, 'diagnostic_codes': []}),
            ('movie:50', {'key': 'themoviedb:movie:50', 'media_source': 'themoviedb', 'media_type': 'movie', 'media_id': '50', 'season': None, 'diagnostic_codes': []}),
            ('movie:51', {'key': 'themoviedb:movie:51', 'media_source': 'themoviedb', 'media_type': 'movie', 'media_id': '51', 'season': None, 'diagnostic_codes': ['OTHER']}),
        ]
        for gkey, row in rows:
            self.assertEqual(compiled.is_row_ignored(row, gkey), is_ignored(row, rules, gkey))
            self.assertEqual(compiled.ignored_diagnostics(row), ignored_diagnostics(row, rules))

        ep1 = Unit(TitleKey('tmdb', 'tv', '201'), 1, 1)
        inv = build_inventory([
            item('s', 'Series', '201'),
            item('e100', 'Episode', '999', SeriesId='s', ParentIndexNumber=1, IndexNumber=100),
        ], complete=True)
        report = report_units([(ep1, {'date': '2020-01-01'})], inv, date(2026, 11, 11), verified_absent=[ep1.key])
        self.assertEqual(report[0]['inventory_state'], 'unverified')
        self.assertIn('NUMBERING_SUSPECT', report[0]['diagnostic_codes'])

    def test_dirty_refresh_avoids_full_group_scan_cleans_orphan_movie_and_trims_task(self):
        emby = Mock()
        emby.server.return_value = {'id': 'srv', 'version': '4.9.0.0', 'name': 'emby'}
        emby.libraries.return_value = [{'id': 'a', 'type': 'movies'}]
        emby.target_items.return_value = [item('1', tmdb='101', library_ids=['a'])]
        emby.changed_page.return_value = {'Items': [item('1', tmdb='101', library_ids=['a'])], 'TotalRecordCount': 1}
        metadata = Mock()
        metadata.title.return_value = {
            'id': 101, 'title': '电影1', 'belongs_to_collection': {'id': 10, 'name': '合集10'},
        }
        metadata.collection.return_value = [
            {'id': '101', 'title': '电影1', 'date': '2020-01-01'},
            {'id': '102', 'title': '电影2', 'date': '2020-01-01'},
        ]
        sent = []
        cfg = dict(DEFAULTS, notify_new_gaps=True)
        notifier = GapNotifier(self.store, cfg, send_fn=lambda t, b: sent.append((t, b)))
        scanner = ScanService(self.store, lambda: emby, lambda: metadata, cfg, self.context, notifier=notifier)
        with self.store.transaction() as tx:
            tx.put('state', 'context', self.context)
            tx.put('state', 'active', {
                'generation': 'g1', 'inventory_generation': 'g1', 'catalog_revision': 0,
                'coverage': 'complete', 'metadata_complete': True,
                'negative_evidence': {'method': 'two-pass-per-library-v3', 'scope_hash': 'h', 'inventory_finished_at': '2026-11-19T00:00:00Z'},
                'server': {'id': 'srv', 'version': '4.9.0.0'}, 'libraries': [{'id': 'a', 'type': 'movies'}],
            })
            tx.put('groups:g1', 'movie:101', {
                'key': 'movie:101', 'title': '电影1', 'historical': False,
                'rows': [{'key': 'themoviedb:movie:101', 'media_source': 'themoviedb', 'media_type': 'movie',
                          'media_id': '101', 'title': '电影1', 'season': None, 'episode': None,
                          'inventory_state': 'missing', 'eligibility': 'eligible'}],
            })
            tx.put('groups:g1', 'movie:999', {
                'key': 'movie:999', 'title': '无关电影', 'historical': False,
                'rows': [{'key': 'themoviedb:movie:999', 'media_source': 'themoviedb', 'media_type': 'movie',
                          'media_id': '999', 'title': '无关电影', 'season': None, 'episode': None,
                          'inventory_state': 'owned', 'eligibility': 'eligible'}],
            })
            tx.put('dirty', 'themoviedb:movie:101', {'target': 'themoviedb:movie:101', 'revision': 1})

        orig_list_all = self.store.list_all

        def guard_list_all(ns, *args, **kwargs):
            if ns == 'groups:g1':
                raise AssertionError('_step_dirty must not scan all groups via list_all')
            return orig_list_all(ns, *args, **kwargs)

        task = scanner.start('dirty_refresh')
        # Run _step_dirty directly under list_all guard (before _finish_dirty computes overall summary).
        with patch.object(self.store, 'list_all', side_effect=guard_list_all):
            cur = self.store.get('tasks', task['id'])
            cur['state'] = 'RUNNING'
            scanner._step(cur)
            with self.store.transaction() as tx:
                tx.put('tasks', task['id'], cur)

        # Finish remaining dirty_finish phase and verify orphan cleanup + transient field stripping.
        for _ in range(5):
            cur = self.store.get('tasks', task['id'])
            if cur['state'] in ('SUCCEEDED', 'FAILED'):
                break
            cur['not_before'] = 0
            with self.store.transaction() as tx:
                tx.put('tasks', task['id'], cur)
            scanner.tick()

        final = self.store.get('tasks', task['id'])
        self.assertEqual(final['state'], 'SUCCEEDED')
        self.assertNotIn('dirty_old_groups', final)
        self.assertNotIn('dirty_new_groups', final)
        self.assertNotIn('metadata_enqueued', final)
        self.assertIsNone(self.store.get('groups:g1', 'movie:101'))
        self.assertIsNotNone(self.store.get('groups:g1', 'collection:10'))
        self.assertIsNotNone(self.store.get('groups:g1', 'movie:999'))
        self.assertEqual(len(sent), 1)
        self.assertIn('电影2', sent[0][1])

        # Also verify poll tasks strip poll_seen on completion.
        poll = scanner.start('poll', since='2026-11-18T00:00:00Z')
        for _ in range(10):
            cur = self.store.get('tasks', poll['id'])
            if cur['state'] in ('SUCCEEDED', 'FAILED'):
                break
            cur['not_before'] = 0
            with self.store.transaction() as tx:
                tx.put('tasks', poll['id'], cur)
            scanner.tick()
        poll_final = self.store.get('tasks', poll['id'])
        self.assertEqual(poll_final['state'], 'SUCCEEDED')
        self.assertNotIn('poll_seen', poll_final)

    def _run_task(self, scanner, task):
        for _ in range(120):
            current = self.store.get('tasks', task['id'])
            if current['state'] in ('SUCCEEDED', 'FAILED', 'CANCELLED'):
                return current
            current['not_before'] = 0
            with self.store.transaction() as tx:
                tx.put('tasks', task['id'], current)
            scanner.tick()
        self.fail(f"task {task['id']} did not finish")

    def test_non_tmdb_emby_season_becomes_numbering_suspect_without_poisoning_global_metadata(self):
        inventory_items = [
            item('m1', 'Movie', '101', Name='电影1', library_ids=['a']),
            item('s1', 'Series', '201', Name='分季不一致剧', library_ids=['b']),
            item('ep1', 'Episode', '991', SeriesId='s1', ParentIndexNumber=1, IndexNumber=1, Name='S01E01', library_ids=['b']),
            item('ep0', 'Episode', '990', SeriesId='s1', ParentIndexNumber=0, IndexNumber=1, Name='S00E01', library_ids=['b']),
            item('ep4', 'Episode', '994', SeriesId='s1', ParentIndexNumber=4, IndexNumber=1, Name='S04E01', library_ids=['b']),
            item('s2', 'Series', '202', Name='正常剧集', library_ids=['b']),
            item('ep21', 'Episode', '992', SeriesId='s2', ParentIndexNumber=1, IndexNumber=1, Name='S01E01', library_ids=['b']),
        ]
        emby = Mock()
        emby.server.return_value = {'id': 'emby-1', 'version': '4.10.2.0', 'name': 'emby'}
        emby.access_scope.return_value = {'administrator': True, 'all_folders': True}
        emby.libraries.return_value = [
            {'id': 'a', 'name': '电影', 'type': 'movies'},
            {'id': 'b', 'name': '外语剧集', 'type': 'tvshows'},
        ]
        emby.page.side_effect = lambda srv, lib_id, offset, count, scoped=False: {
            'Items': [copy.deepcopy(x) for x in inventory_items if lib_id in x['library_ids']],
            'TotalRecordCount': sum(1 for x in inventory_items if lib_id in x['library_ids']),
        }

        def tmdb_title(media_type, media_id, season=None):
            if media_type == 'movie' and str(media_id) == '101':
                return {'id': 101, 'title': '电影1', 'belongs_to_collection': {'id': 1, 'name': '合集1'}}
            if media_type == 'tv' and str(media_id) == '201':
                if season is None:
                    return {'id': 201, 'name': '分季不一致剧', 'seasons': [{'season_number': 1}]}
                if season == 1:
                    return {'id': 201, 'episodes': [
                        {'episode_number': 1, 'name': 'E1', 'air_date': '2020-01-01'},
                        {'episode_number': 2, 'name': 'E2', 'air_date': '2020-01-08'},
                    ]}
                raise AssertionError(f'Unexpected TMDB query for non-existent season {season}')
            if media_type == 'tv' and str(media_id) == '202':
                if season is None:
                    return {'id': 202, 'name': '正常剧集', 'seasons': [{'season_number': 1}]}
                return {'id': 202, 'episodes': [
                    {'episode_number': 1, 'name': 'E1', 'air_date': '2020-01-01'},
                    {'episode_number': 2, 'name': 'E2', 'air_date': '2020-01-08'},
                ]}
            raise AssertionError(f'Unexpected title lookup {(media_type, media_id, season)}')

        metadata = Mock()
        metadata.title.side_effect = tmdb_title
        metadata.collection.return_value = [
            {'id': '101', 'title': '电影1', 'date': '2020-01-01'},
            {'id': '102', 'title': '电影2', 'date': '2021-01-01'},
        ]
        scanner = ScanService(self.store, lambda: emby, lambda: metadata, dict(DEFAULTS), self.context)
        with self.store.transaction() as tx:
            tx.put('state', 'context', self.context)

        base = self._run_task(scanner, scanner.start('baseline'))
        self.assertEqual(base['state'], 'SUCCEEDED')
        self.assertEqual(base['errors'], [])

        recheck = self._run_task(scanner, scanner.start('target_refresh'))
        self.assertEqual(recheck['state'], 'SUCCEEDED')
        self.assertEqual(recheck['errors'], [])
        active = self.store.get('state', 'active')
        self.assertTrue(active['metadata_complete'])
        self.assertEqual(active['coverage'], 'complete')

        groups = {g['key']: g for g in self.store.list_all('groups:' + active['generation'])}
        mismatched_rows = {r['episode']: r for r in groups['tv:201:1']['rows']}
        self.assertEqual(mismatched_rows[1]['inventory_state'], 'owned')
        self.assertEqual(mismatched_rows[2]['inventory_state'], 'unverified')
        self.assertIn('SEASON_NOT_IN_TMDB', mismatched_rows[2]['diagnostic_codes'])
        self.assertIsNone(groups['tv:201:1']['summary']['completion'])

        self.assertEqual(groups['tv:202:1']['rows'][1]['inventory_state'], 'missing')
        self.assertEqual(groups['tv:202:1']['summary']['completion'], 0.5)
        self.assertEqual(groups['collection:1']['summary']['completion'], 0.5)

        suspects = build_suspects(self.store)
        self.assertEqual(suspects['summary']['numbering_roots'], 1)
        smap = {g['id']: g for g in suspects['groups']}
        self.assertIn('numbering:s1:4', smap)
        sgrp = smap['numbering:s1:4']
        self.assertEqual(sgrp['codes'], ['SEASON_NOT_IN_TMDB'])
        self.assertEqual(sgrp['label'], '编号疑点')
        self.assertEqual(sgrp['libraries'], ['外语剧集'])
        self.assertEqual(sgrp['tmdb_seasons'], [1])
        self.assertEqual(sgrp['affected_seasons'], [4])
        self.assertEqual([m['item_id'] for m in sgrp['members']], ['ep4'])
        self.assertEqual(suspects['code_labels']['SEASON_NOT_IN_TMDB'], 'TMDB 无此季号')

        # Second target_refresh still finishes cleanly without errors.
        recheck2 = self._run_task(scanner, scanner.start('target_refresh'))
        self.assertEqual(recheck2['errors'], [])

        # Live supplement in build_suspects also surfaces non-TMDB seasons on pre-upgrade diagnostics.
        with self.store.transaction() as tx:
            tx.put('diagnostics', active['generation'], {'items': []})
        live_suspects = build_suspects(self.store)
        self.assertIn('numbering:s1:4', {g['id'] for g in live_suspects['groups']})

    def test_metadata_retry_clears_legacy_non_tmdb_season_pending_error(self):
        inventory_items = [
            item('s1', 'Series', '201', Name='分季不一致剧', library_ids=['b']),
            item('ep1', 'Episode', '991', SeriesId='s1', ParentIndexNumber=1, IndexNumber=1, Name='S01E01', library_ids=['b']),
            item('ep4', 'Episode', '994', SeriesId='s1', ParentIndexNumber=4, IndexNumber=1, Name='S04E01', library_ids=['b']),
        ]
        emby = Mock()
        emby.server.return_value = {'id': 'emby-1', 'version': '4.10.2.0', 'name': 'emby'}
        emby.libraries.return_value = [{'id': 'b', 'name': '外语剧集', 'type': 'tvshows'}]
        emby.page.return_value = {'Items': copy.deepcopy(inventory_items), 'TotalRecordCount': len(inventory_items)}

        def tmdb_title(media_type, media_id, season=None):
            if season is None:
                return {'id': 201, 'name': '分季不一致剧', 'seasons': [{'season_number': 1}]}
            if season == 1:
                return {'id': 201, 'episodes': [
                    {'episode_number': 1, 'name': 'E1', 'air_date': '2020-01-01'},
                    {'episode_number': 2, 'name': 'E2', 'air_date': '2020-01-08'},
                ]}
            raise DomainError('METADATA_PENDING')

        metadata = Mock()
        metadata.title.side_effect = tmdb_title
        scanner = ScanService(self.store, lambda: emby, lambda: metadata, dict(DEFAULTS), self.context)
        with self.store.transaction() as tx:
            tx.put('state', 'context', self.context)

        old = self._run_task(scanner, scanner.start('baseline'))
        old['errors'] = [{'code': 'METADATA_PENDING', 'target': '201',
                          'work': {'kind': 'season', 'id': '201', 'season': 4, 'title': '分季不一致剧'}}]
        with self.store.transaction() as tx:
            tx.put('tasks', old['id'], old)

        retry = self._run_task(scanner, scanner.control(old['id'], 'retry_metadata'))
        self.assertEqual(retry['state'], 'SUCCEEDED')
        self.assertEqual(retry['errors'], [])
        active = self.store.get('state', 'active')
        self.assertTrue(active['metadata_complete'])
        grp = self.store.get('groups:' + active['generation'], 'tv:201:1')
        rows = {r['episode']: r for r in grp['rows']}
        self.assertIn('SEASON_NOT_IN_TMDB', rows[2]['diagnostic_codes'])
        suspects = build_suspects(self.store)
        self.assertIn('numbering:s1:4', {g['id'] for g in suspects['groups']})


class ApiV051Tests(unittest.TestCase):
    setUpStorage = api_fixtures.APITests.setUpStorage
    setUp = api_fixtures.APITests.setUp
    tearDown = api_fixtures.APITests.tearDown

    def test_evidence_and_versions_locate_single_group_without_full_scan(self):
        with self.store.transaction() as tx:
            tx.put('state', 'active', {
                'generation': 'g1', 'inventory_generation': 'g1',
                'metadata_complete': True, 'coverage': 'complete', 'libraries': [],
            })
            tx.put('groups:g1', 'tv:200:1', {
                'key': 'tv:200:1', 'title': '测试剧', 'season': 1, 'historical': False,
                'rows': [{
                    'key': 'themoviedb:tv:200:1:2', 'media_source': 'themoviedb', 'media_type': 'tv',
                    'media_id': '200', 'season': 1, 'episode': 2,
                    'inventory_state': 'owned', 'eligibility': 'eligible',
                    'evidence_refs': [{'item_id': 'ep-item-2', 'library_ids': ['lib1']}],
                }],
            })
            tx.put('groups:g1', 'movie:101', {
                'key': 'movie:101', 'title': '单部电影', 'historical': False,
                'rows': [{
                    'key': 'themoviedb:movie:101', 'media_source': 'themoviedb', 'media_type': 'movie',
                    'media_id': '101', 'season': None, 'episode': None,
                    'inventory_state': 'missing', 'eligibility': 'eligible', 'evidence_refs': [],
                }],
            })
        emby = Mock()
        emby.media_sources.return_value = [{'Id': 'src1', 'Name': '4K REMUX', 'VideoCodec': 'hevc'}]
        self.plugin.scanner = types.SimpleNamespace(emby_factory=lambda: emby, cache=MetadataCache(self.store))

        orig_list_all = self.store.list_all

        def fail_if_all_groups(ns, *args, **kwargs):
            if ns.startswith('groups:'):
                raise AssertionError('evidence/versions must not deserialize all groups')
            return orig_list_all(ns, *args, **kwargs)

        with patch.object(self.store, 'list_all', side_effect=fail_if_all_groups):
            tv_ev = self.client.get('/v1/units/themoviedb:tv:200:1:2/evidence', headers=self.headers)
            self.assertEqual(tv_ev.status_code, 200)
            self.assertEqual(tv_ev.json()['data']['result']['episode'], 2)

            mv_ev = self.client.get('/v1/units/themoviedb:movie:101/evidence', headers=self.headers)
            self.assertEqual(mv_ev.status_code, 200)
            self.assertEqual(mv_ev.json()['data']['result']['media_id'], '101')

            vers = self.client.get('/v1/units/themoviedb:tv:200:1:2/versions', headers=self.headers)
            self.assertEqual(vers.status_code, 200)
            self.assertEqual(vers.json()['data']['result']['count'], 1)

    def test_presentation_batch_fetches_concurrently_outside_lock_and_dedupes_tv_seasons(self):
        with self.store.transaction() as tx:
            tx.put('state', 'active', {'generation': 'g1', 'inventory_generation': 'g1'})
            for key in ('tv:200:1', 'tv:200:2', 'movie:10'):
                tx.put('groups:g1', key, {'key': key, 'rows': []})

        self.plugin.config['tmdb_concurrency'] = 2
        barrier = threading.Barrier(2, timeout=2.0)
        calls = []

        class ConcurrentAdapter:
            def title(self, kind, mid, season=None):
                calls.append((kind, mid))
                # Both misses must run in parallel to clear the 2-party barrier.
                barrier.wait()
                payload = {'id': int(mid), 'poster_path': f'/{mid}.jpg', 'vote_average': 8.5, 'vote_count': 100}
                if kind == 'tv':
                    payload['seasons'] = [{'season_number': 1}, {'season_number': 2}]
                return payload

        self.plugin.scanner = types.SimpleNamespace(
            cache=MetadataCache(self.store),
            metadata_factory=lambda: ConcurrentAdapter(),
        )
        res = self.client.post(
            '/v1/reports/presentation/batch',
            headers=self.headers,
            json={'keys': ['tv:200:1', 'tv:200:2', 'movie:10']},
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()['data']['result']
        self.assertEqual(data['tv:200']['vote_average'], 8.5)
        self.assertEqual(data['movie:10']['vote_average'], 8.5)
        # tv:200:1 and tv:200:2 deduplicated to a single tv:200 upstream call.
        self.assertEqual(sorted(calls), [('movie', '10'), ('tv', '200')])

    def test_per_card_completion_decoupled_from_global_metadata_complete(self):
        with self.store.transaction() as tx:
            tx.put('state', 'active', {
                'generation': 'g1', 'inventory_generation': 'g1', 'catalog_revision': 0,
                'metadata_complete': False, 'coverage': 'complete', 'libraries': [],
            })
            tx.put('state', 'catalog_snapshot', {
                'schema': 3,
                'key': ['catalog-v5', self.plugin.context.get('scope_id'), 'g1', 0,
                        self.plugin.context.get('ignore_revision'), None],
                'result': {'generation': 'g1', 'summary': {}, 'items': [{'key': 'stale'}]},
            })
            tx.put('groups:g1', 'collection:10', {
                'key': 'collection:10', 'title': '正常合集', 'historical': False, 'metadata_stale': None,
                'rows': [
                    {'key': 'themoviedb:movie:1', 'media_source': 'themoviedb', 'media_type': 'movie',
                     'media_id': '1', 'season': None, 'episode': None, 'inventory_state': 'owned', 'eligibility': 'eligible'},
                    {'key': 'themoviedb:movie:2', 'media_source': 'themoviedb', 'media_type': 'movie',
                     'media_id': '2', 'season': None, 'episode': None, 'inventory_state': 'missing', 'eligibility': 'eligible'},
                ],
            })
            tx.put('groups:g1', 'movie:3', {
                'key': 'movie:3', 'title': '陈旧电影', 'historical': False,
                'metadata_stale': '2026-11-20T00:00:00Z',
                'rows': [
                    {'key': 'themoviedb:movie:3', 'media_source': 'themoviedb', 'media_type': 'movie',
                     'media_id': '3', 'season': None, 'episode': None, 'inventory_state': 'owned', 'eligibility': 'eligible'},
                ],
            })
            tx.put('groups:g1', 'movie:4', {
                'key': 'movie:4', 'title': '未上映电影', 'historical': False, 'metadata_stale': None,
                'rows': [
                    {'key': 'themoviedb:movie:4', 'media_source': 'themoviedb', 'media_type': 'movie',
                     'media_id': '4', 'season': None, 'episode': None, 'inventory_state': 'unverified', 'eligibility': 'future'},
                ],
            })

        res = self.client.get('/v1/reports/catalog', headers=self.headers)
        self.assertEqual(res.status_code, 200)
        catalog = res.json()['data']['result']
        self.assertIsNone(catalog['summary']['completion'])
        by_key = {item['key']: item for item in catalog['items']}
        self.assertNotIn('stale', by_key)
        self.assertEqual(by_key['collection:10']['summary']['completion'], 0.5)
        self.assertFalse(by_key['collection:10']['metadata_stale'])
        self.assertIsNone(by_key['movie:3']['summary']['completion'])
        self.assertTrue(by_key['movie:3']['metadata_stale'])
        self.assertIsNone(by_key['movie:4']['summary']['completion'])

    def test_guarded_maps_domain_error_to_chinese_message_keeping_code(self):
        self.plugin.target_refresh = Mock()
        self.plugin.target_refresh.refresh_group.side_effect = DomainError('TARGET_READ_INCOMPLETE')
        res = self.client.post('/v1/groups/tv:1398:1/refresh', headers=self.headers, json={})
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertFalse(body['success'])
        self.assertEqual(body['data']['code'], 'TARGET_READ_INCOMPLETE')
        self.assertIn('Emby', body['message'])
        self.assertNotEqual(body['message'], 'TARGET_READ_INCOMPLETE')


class TargetItemsAdapterTests(unittest.TestCase):
    @staticmethod
    def _adapter(excluded=()):
        adapter = EmbyReadAdapter.__new__(EmbyReadAdapter)
        adapter.client = Mock(user='u')
        adapter.name = 'emby'
        adapter.excluded_library_ids = set(excluded)
        return adapter

    def test_tv_target_items_uses_parent_id_pagination_discovery_and_skips_404_stale(self):
        adapter = self._adapter()
        calls = []
        ep_page1 = [
            dict(item(f'ep-{i}', 'Episode', '999', SeriesId='937', ParentIndexNumber=1, IndexNumber=i),
                 SeriesId='937')
            for i in range(1, 501)
        ]
        # Inject one mismatched SeriesId episode on page 1; must be filtered out while paging finishes.
        ep_page1[0]['SeriesId'] = 'other-series'
        ep_page2 = [
            {'Id': 'ep-501', 'Type': 'Episode', 'Name': 'E501', 'ParentIndexNumber': 2, 'IndexNumber': 1},
        ]

        def fake_get(endpoint, params=None):
            calls.append((endpoint, dict(params or {})))
            self.assertEqual(endpoint, 'Items')
            self.assertNotIn('SeriesId', params)
            if params.get('IncludeItemTypes') == 'Series':
                self.assertEqual(params.get('AnyProviderIdEquals'), 'Tmdb.1398,tmdb.1398')
                return {
                    'Items': [
                        item('937', 'Series', '1398'),
                        item('938-new', 'Series', '1398'),
                    ],
                    'TotalRecordCount': 2,
                }
            pid = params.get('ParentId')
            if pid == 'stale-series':
                raise DomainError('UPSTREAM_HTTP_404')
            if pid == '937':
                if params.get('StartIndex') == 0:
                    return {'Items': ep_page1, 'TotalRecordCount': 501}
                return {'Items': ep_page2, 'TotalRecordCount': 501}
            if pid == '938-new':
                return {'Items': [], 'TotalRecordCount': 0}
            raise AssertionError(f'unexpected ParentId: {pid}')

        adapter._get = fake_get
        rows = adapter.target_items('srv', {'media_type': 'tv', 'media_id': '1398'}, series_ids=['937', 'stale-series'])

        ep_calls = [p for _, p in calls if p.get('IncludeItemTypes') == 'Episode']
        self.assertTrue(all('ParentId' in p and 'SeriesId' not in p for p in ep_calls))
        starts_937 = [p['StartIndex'] for p in ep_calls if p['ParentId'] == '937']
        self.assertEqual(starts_937, [0, 500])

        by_id = {r['Id']: r for r in rows}
        self.assertIn('937', by_id)
        self.assertIn('938-new', by_id)
        self.assertNotIn('ep-1', by_id)
        self.assertIn('ep-2', by_id)
        self.assertEqual(by_id['ep-501']['SeriesId'], '937')
        self.assertEqual(len([r for r in rows if r.get('Type') == 'Episode']), 500)

    def test_movie_target_items_filters_tmdb_scopes_libraries_and_rejects_unfiltered_truncation(self):
        # Case 1: without exclusions, single-page response filters out mismatched TMDB IDs.
        adapter = self._adapter()
        captured = []

        def fake_unexcluded(endpoint, params=None):
            captured.append(dict(params or {}))
            return {
                'Items': [
                    item('m1', 'Movie', '101'),
                    item('m-wrong', 'Movie', '999'),
                ],
                'TotalRecordCount': 2,
            }

        adapter._get = fake_unexcluded
        movies = adapter.target_items('srv', {'media_type': 'movie', 'media_id': '101'})
        self.assertEqual(captured[0]['AnyProviderIdEquals'], 'Tmdb.101,tmdb.101')
        self.assertEqual([m['Id'] for m in movies], ['m1'])

        # Case 2: with excluded_library_ids, only non-excluded movie/mixed libraries are queried and merged.
        scoped = self._adapter(excluded=('lib-ex',))
        lib_queries = []
        scoped.libraries = Mock(return_value=[
            {'id': 'lib-mov', 'type': 'movies'},
            {'id': 'lib-tv', 'type': 'tvshows'},
            {'id': 'lib-mix', 'type': 'mixed'},
        ])

        def fake_scoped(endpoint, params=None):
            lib_queries.append(params.get('ParentId'))
            return {'Items': [item('m1', 'Movie', '101')], 'TotalRecordCount': 1}

        scoped._get = fake_scoped
        scoped_movies = scoped.target_items('srv', {'media_type': 'movie', 'media_id': '101'})
        self.assertEqual(lib_queries, ['lib-mov', 'lib-mix'])
        self.assertEqual(scoped_movies[0]['library_ids'], ['lib-mix', 'lib-mov'])

        # Case 3: server ignores AnyProviderIdEquals on huge library -> raises TARGET_READ_INCOMPLETE in Chinese.
        broken = self._adapter()
        broken._get = Mock(return_value={
            'Items': [item('m-wrong', 'Movie', '999')],
            'TotalRecordCount': 14000,
        })
        with self.assertRaises(DomainError) as err:
            broken.target_items('srv', {'media_type': 'movie', 'media_id': '101'})
        self.assertEqual(err.exception.code, 'TARGET_READ_INCOMPLETE')
        self.assertIn('TMDB', str(err.exception))


if __name__ == '__main__':
    unittest.main()
