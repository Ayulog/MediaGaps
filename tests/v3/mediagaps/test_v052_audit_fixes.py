import unittest
from datetime import date
from unittest.mock import Mock

import bootstrap
import test_recovery as fixtures
from mediagaps.adapters.host import EmbyReadAdapter
from mediagaps.config import DEFAULTS, validate_config
from mediagaps.domain.gaps import report_units, summary
from mediagaps.domain.models import DomainError, TitleKey, Unit, build_inventory, title_from_provider
from mediagaps.services.coverage import SubscriptionCoverage
from mediagaps.services.polling import advance_watermark
from mediagaps.services.scanning import ScanService
from mediagaps.services.suspects import build_suspects
from mediagaps.services.target_refresh import TargetRefresh

TODAY = date(2026, 11, 11)


def _item(iid, kind='Movie', providers=None, **extra):
    return {
        'Id': str(iid),
        'Type': kind,
        'ProviderIds': {'Tmdb': '101'} if providers is None else providers,
        'server_id': 'emby-1',
        'library_ids': ['lib-a'],
        'IsFolder': kind == 'Series',
        'LocationType': 'FileSystem',
        **extra,
    }


class AuditFixesV052Tests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def test_store_stages_cache_until_commit_and_clears_on_commit_error(self):
        with self.store.transaction() as tx:
            tx.put('rules', 'r1', {'id': 'r1', 'active': True})
        # Warm _ns_cache['rules']
        self.assertEqual(len(self.store.list_all('rules')), 1)

        observed_inside_tx = []
        with self.store.transaction() as tx:
            tx.put('rules', 'r2', {'id': 'r2', 'active': True})
            # Shared _ns_cache must NOT expose uncommitted r2 before transaction commits
            observed_inside_tx.append(set(self.store._ns_cache['rules'].keys()))
        self.assertEqual(observed_inside_tx[0], {'r1'})
        self.assertEqual({r['id'] for r in self.store.list_all('rules')}, {'r1', 'r2'})

        # Simulate commit-phase failure on engine.begin().__exit__
        orig_begin = self.engine.begin
        from contextlib import contextmanager

        @contextmanager
        def failing_commit_begin():
            with orig_begin() as conn:
                yield conn
                raise RuntimeError('disk full on commit')

        self.engine.begin = failing_commit_begin
        try:
            with self.assertRaises(RuntimeError):
                with self.store.transaction() as tx:
                    tx.put('rules', 'r3', {'id': 'r3', 'active': True})
            self.assertEqual(self.store._ns_cache, {})
        finally:
            self.engine.begin = orig_begin

    def test_themoviedb_provider_key_and_empty_string_handling(self):
        tk = title_from_provider(_item('1', 'Movie', {'TheMovieDb': ' 555 '}))
        self.assertEqual(tk.key, 'themoviedb:movie:555')
        for bad in ({'Tmdb': ''}, {'Tmdb': '   '}, {'TheMovieDb': '0'}, {'Tmdb': '1', 'TheMovieDb': '2'}):
            with self.assertRaises(DomainError) as ctx:
                title_from_provider(_item('2', 'Movie', bad))
            self.assertEqual(ctx.exception.code, 'IDENTITY_UNVERIFIED')

        # Suspects view also recognizes themoviedb key
        with self.store.transaction() as tx:
            tx.put('state', 'active', {
                'generation': 'g1', 'inventory_generation': 'g1',
                'libraries': [{'id': 'lib-a', 'name': 'Movies'}],
            })
            tx.put('items:g1', 's1', _item('s1', 'Series', {'themoviedb': '777'}, Name='Show'))
            tx.put('items:g1', 'e1', _item('e1', 'Episode', {}, SeriesId='s1', ParentIndexNumber=1, IndexNumber=0))
            tx.put('diagnostics', 'g1', {'items': [{'code': 'NUMBERING_SUSPECT', 'item_id': 'e1'}]})
        view = build_suspects(self.store)
        self.assertEqual(view['groups'][0]['tmdb'], '777')

    def test_report_units_does_not_mutate_inventory_in_place(self):
        series = _item('s', 'Series', {'Tmdb': '201'})
        extra_ep = _item('e99', 'Episode', {}, SeriesId='s', ParentIndexNumber=1, IndexNumber=99)
        inv = build_inventory([series, extra_ep], complete=True)
        self.assertEqual(inv.uncertain_titles, set())
        self.assertEqual(inv.uncertain_seasons, set())

        u1 = Unit(TitleKey('tmdb', 'tv', '201'), 1, 1)
        rows = report_units(
            [(u1, {'date': '2020-01-01'})],
            inv,
            TODAY,
            verified_absent=[u1.key],
            season_mismatch_titles={'themoviedb:tv:201'},
        )
        self.assertEqual(rows[0]['inventory_state'], 'unverified')
        self.assertIn('SEASON_NOT_IN_TMDB', rows[0]['diagnostic_codes'])
        self.assertIn('NUMBERING_SUSPECT', rows[0]['diagnostic_codes'])
        # Input inventory must remain completely untouched
        self.assertEqual(inv.uncertain_titles, set())
        self.assertEqual(inv.uncertain_seasons, set())

    def test_proven_disjoint_year_and_non_strict_identity_isolation(self):
        unscraped_2012 = _item('u1', 'Movie', {'Tmdb': ''}, ProductionYear=2012)
        owned_2020 = _item('m1', 'Movie', {'Tmdb': '101'}, ProductionYear=2020)
        inv_strict = build_inventory([owned_2020, unscraped_2012], complete=True, strict_identity_scope=True)
        m101 = Unit(TitleKey('tmdb', 'movie', '101'))
        m102_2024 = Unit(TitleKey('tmdb', 'movie', '102'))
        m103_2012 = Unit(TitleKey('tmdb', 'movie', '103'))
        rows = report_units(
            [
                (m101, {'date': '2020-05-01', 'year': 2020}),
                (m102_2024, {'date': '2024-05-01', 'year': 2024}),
                (m103_2012, {'date': '2012-05-01', 'year': 2012}),
            ],
            inv_strict,
            TODAY,
            verified_absent=[m101.key, m102_2024.key, m103_2012.key],
        )
        by_key = {r['key']: r for r in rows}
        # 2024 film is provably disjoint from a 2012 unscraped item; 2012 film stays unverified in strict mode
        self.assertEqual(by_key[m102_2024.key]['inventory_state'], 'missing')
        self.assertEqual(by_key[m103_2012.key]['inventory_state'], 'unverified')

        # When strict_identity_scope=False, even unknown-year unscraped items stay isolated to diagnostics
        unscraped_noyear = _item('u2', 'Movie', {'Tmdb': ''})
        inv_isolated = build_inventory([owned_2020, unscraped_noyear], complete=True, strict_identity_scope=False)
        self.assertEqual(inv_isolated.uncertain_types, set())
        self.assertEqual(inv_isolated.diagnostics[0]['code'], 'IDENTITY_UNVERIFIED')
        rows_iso = report_units(
            [(m103_2012, {'date': '2012-05-01'})],
            inv_isolated,
            TODAY,
            verified_absent=[m103_2012.key],
        )
        self.assertEqual(rows_iso[0]['inventory_state'], 'missing')

    def test_provider_target_items_includes_untyped_libraries_when_excluded_configured(self):
        adapter = EmbyReadAdapter.__new__(EmbyReadAdapter)
        adapter.excluded_library_ids = {'lib-excluded'}
        adapter.libraries = Mock(return_value=[
            {'id': 'lib-untyped', 'name': 'MixedRaw', 'type': ''},
            {'id': 'lib-none', 'name': 'NoneType', 'type': None},
        ])
        adapter._get = Mock(return_value={
            'Items': [{'Id': 'm9', 'Type': 'Movie', 'ProviderIds': {'TheMovieDb': '909'}}],
            'TotalRecordCount': 1,
        })
        found = adapter._provider_target_items('srv-1', 'Movie', '909')
        self.assertEqual(len(found), 1)
        self.assertEqual(sorted(found[0]['library_ids']), ['lib-none', 'lib-untyped'])

    def test_two_stage_incremental_poll_resolves_new_series_and_episodes(self):
        with self.store.transaction() as tx:
            tx.put('state', 'active', {
                'generation': 'g0', 'inventory_generation': 'g0',
                'observed_at': '2026-11-10T00:00:00Z',
            })
        emby = Mock()
        emby.server.return_value = {'id': 'srv-1', 'version': '4.9.0.0', 'name': 'Main'}
        emby.libraries.return_value = [{'id': 'tv-lib', 'name': 'TV', 'type': 'tvshows'}]
        # Episode appears BEFORE its brand-new Series in changed_page, plus another Episode whose Series is fetched via items_by_ids
        new_ep1 = _item('ep-new-1', 'Episode', {}, SeriesId='ser-new-1', ParentIndexNumber=1, IndexNumber=1)
        new_ser1 = _item('ser-new-1', 'Series', {'Tmdb': '888'})
        new_ep2 = _item('ep-new-2', 'Episode', {}, SeriesId='ser-new-2', ParentIndexNumber=1, IndexNumber=1)
        emby.changed_page.return_value = {
            'Items': [new_ep1, new_ser1, new_ep2],
            'TotalRecordCount': 3,
        }
        emby.items_by_ids.return_value = [_item('ser-new-2', 'Series', {'TheMovieDb': '999'})]

        cfg = validate_config({'enabled': True})
        scanner = ScanService(self.store, lambda: emby, Mock, cfg, self.context)
        task = scanner.start('poll', since='2026-11-10T00:00:00Z')
        while self.store.get('tasks', task['id'])['state'] in ('QUEUED', 'RUNNING'):
            t = self.store.get('tasks', task['id'])
            t['not_before'] = 0
            with self.store.transaction() as tx:
                tx.put('tasks', task['id'], t)
            scanner.tick()

        finished = self.store.get('tasks', task['id'])
        self.assertEqual(finished['state'], 'SUCCEEDED')
        self.assertFalse((self.store.get('state', 'reconcile_required') or {}).get('required', False))
        dirty_keys = set(self.store.keys('dirty'))
        self.assertEqual(dirty_keys, {'themoviedb:tv:888', 'themoviedb:tv:999'})

    def test_dual_imdb_tvdb_conversion_and_movie_retry_metadata_and_episode_groups(self):
        emby = Mock()
        emby.server.return_value = {'id': 'srv-1', 'version': '4.9.0.0', 'name': 'Main'}
        emby.access_scope.return_value = {'user_hash': 'h1', 'administrator': True, 'all_folders': True, 'disabled': False}
        emby.libraries.return_value = [{'id': 'lib-1', 'name': 'All', 'type': 'mixed'}]
        # Series has BOTH Imdb & Tvdb (no Tmdb) AND uses 1-season 24-ep absolute numbering vs TMDB 2x12 Aired seasons!
        ser = _item('s-anime', 'Series', {'Imdb': 'tt1111111', 'Tvdb': '22222'}, Name='Anime')
        ep1 = _item('e1', 'Episode', {}, SeriesId='s-anime', ParentIndexNumber=1, IndexNumber=1)
        ep13 = _item('e13', 'Episode', {}, SeriesId='s-anime', ParentIndexNumber=1, IndexNumber=13)
        mov = _item('m-fail', 'Movie', {'Tmdb': '303'}, Name='BrokenMovie')
        emby.page.return_value = {'Items': [ser, ep1, ep13, mov], 'TotalRecordCount': 4}

        meta = Mock()
        meta.convert_identity.side_effect = lambda src, mid, mtype: {'id': '707', 'title': 'Anime', 'year': '2024'}
        fail_movie_once = {'fail': True}

        def fake_title(mtype, mid, season=None):
            if mtype == 'movie' and str(mid) == '303':
                if fail_movie_once['fail']:
                    raise DomainError('METADATA_PENDING')
                return {'id': 303, 'title': 'FixedMovie', 'release_date': '2020-01-01'}
            if mtype == 'tv' and str(mid) == '707' and season is None:
                return {
                    'id': 707, 'name': 'Anime', 'first_air_date': '2024-01-01',
                    'seasons': [
                        {'season_number': 1, 'episode_count': 12},
                        {'season_number': 2, 'episode_count': 12},
                    ],
                }
            raise AssertionError(f'Unexpected call: {mtype} {mid} {season}')

        meta.title.side_effect = fake_title
        meta.episode_groups.return_value = [{
            'id': 'eg-abs-1',
            'name': 'Absolute Order',
            'type': 2,
            'seasons': {
                1: [{'episode_number': n, 'name': f'Ep {n}', 'air_date': '2024-01-01'} for n in range(1, 15)],
            },
        }]

        with self.store.transaction() as tx:
            tx.put('state', 'context', self.context)
        cfg = validate_config({'enabled': True, 'use_episode_groups': True})
        scanner = ScanService(self.store, lambda: emby, lambda: meta, cfg, self.context)
        t1 = scanner.start('baseline')
        while self.store.get('tasks', t1['id'])['state'] in ('QUEUED', 'RUNNING'):
            cur = self.store.get('tasks', t1['id'])
            cur['not_before'] = 0
            with self.store.transaction() as tx:
                tx.put('tasks', t1['id'], cur)
            scanner.tick()

        done1 = self.store.get('tasks', t1['id'])
        self.assertEqual(done1['state'], 'SUCCEEDED')
        # Episode group aligned S01E01..E14 without NUMBERING_SUSPECT!
        anime_grp = self.store.get('groups:' + done1['generation'], 'tv:707:1')
        self.assertIsNotNone(anime_grp)
        self.assertEqual(anime_grp['episode_group']['id'], 'eg-abs-1')
        self.assertEqual(anime_grp['summary']['expected'], 14)
        self.assertEqual(anime_grp['summary']['owned'], 2)

        # Simulate legacy error record without 'work' for movie '303' and verify retry_metadata resolves movie!
        done1['errors'] = [{'code': 'METADATA_PENDING', 'target': '303'}]
        with self.store.transaction() as tx:
            tx.put('tasks', done1['id'], done1)
        fail_movie_once['fail'] = False
        retry_task = scanner.retry_metadata(done1['id'])
        self.assertEqual(retry_task['metadata_queue'], [{'kind': 'title', 'key': 'themoviedb:movie:303'}])

    def test_watermark_iso_comparison_and_coverage_invalidate_and_fast_unit_refresh(self):
        # .9Z is later than .1234567Z chronologically despite '1' < '9' or offset differences
        w = advance_watermark(
            '2026-11-11T10:00:00.9Z',
            start='2026-11-11T10:00:00.123456Z',
            complete=True, enqueued=True, persisted=True, contract_matches=True,
        )
        self.assertEqual(w, '2026-11-11T10:00:00.9Z')
        w2 = advance_watermark(
            '2026-11-11T10:00:00+00:00',
            start='2026-11-11T18:05:00+08:00',
            complete=True, enqueued=True, persisted=True, contract_matches=True,
        )
        self.assertEqual(w2, '2026-11-11T18:05:00+08:00')

        # Coverage explicit invalidate clears retry cooldown after transient failure
        now = [100.0]
        reader = Mock()
        reader.list_all.side_effect = [DomainError('SUBSCRIPTION_READ_FAILED'), [{'id': 1, 'media_source': 'themoviedb', 'media_id': '101', 'type': '电影', 'state': 'R'}]]
        cov = SubscriptionCoverage(reader, clock=lambda: now[0], store=self.store, scope_id='s1', background_only=True)
        self.assertFalse(cov.refresh_if_due(60))
        now[0] = 101.0  # Only 1s later (< 5s minimum_retry)
        cov.invalidate()
        self.assertTrue(cov.refresh_if_due(60))
        self.assertEqual(len(cov.snapshot()['active']), 1)

        # TargetRefresh O(1) lookup for TV unit without calling list_all first
        with self.store.transaction() as tx:
            tx.put('state', 'active', {
                'generation': 'g-fast', 'inventory_generation': 'g-fast',
                'coverage': 'complete', 'metadata_complete': True,
                'server': {'id': 'emby-1', 'version': '4.9.0.0'},
            })
            tx.put('title_items:g-fast', 'themoviedb:tv:201', {'items': [_item('s1', 'Series', {'Tmdb': '201'})]})
            tx.put('groups:g-fast', 'tv:201:1', {
                'key': 'tv:201:1', 'title': 'FastTV', 'season': 1, 'historical': False,
                'rows': [{
                    'key': 'themoviedb:tv:201:1:2', 'media_source': 'themoviedb', 'media_type': 'tv',
                    'media_id': '201', 'season': 1, 'episode': 2, 'date': '2020-01-01',
                    'eligibility': 'eligible', 'inventory_state': 'missing', 'evidence_refs': [],
                }],
            })
        emby = Mock()
        emby.target_items.return_value = [_item('ep2', 'Episode', {}, SeriesId='s1', ParentIndexNumber=1, IndexNumber=2)]
        refresher = TargetRefresh(self.store, lambda: emby, self.context)
        res = refresher.refresh('themoviedb:tv:201:1:2')
        self.assertEqual(res['status'], 'OWNED')
        self.assertEqual(res['patched'], 1)

    def test_mp_native_tmdb_chain_episode_groups_and_recheck_suspects_coverage_lifecycle(self):
        import sys
        import types
        from unittest.mock import patch
        from mediagaps.adapters.host import MetadataReadAdapter
        from types import SimpleNamespace

        # Stub app.schemas.types when running in offline CI without MoviePilot host runtime installed
        app_mod = types.ModuleType('app')
        app_mod.__path__ = []
        schemas_mod = types.ModuleType('app.schemas')
        schemas_mod.__path__ = []
        types_mod = types.ModuleType('app.schemas.types')
        types_mod.MediaType = SimpleNamespace(MOVIE='movie', TV='tv')
        schemas_mod.types = types_mod
        app_mod.schemas = schemas_mod
        host_stubs = {}
        if 'app.schemas.types' not in sys.modules:
            host_stubs = {'app': app_mod, 'app.schemas': schemas_mod, 'app.schemas.types': types_mod}

        with patch.dict(sys.modules, host_stubs):
            self._run_mp_native_tmdb_chain_episode_groups_lifecycle(MetadataReadAdapter, SimpleNamespace)

    def _run_mp_native_tmdb_chain_episode_groups_lifecycle(self, MetadataReadAdapter, SimpleNamespace):
        # 1. Verify real MoviePilot V3 TmdbChain contract (tmdb_info['episode_groups'] + tmdb_group_seasons + tmdb_episodes)
        adapter = MetadataReadAdapter.__new__(MetadataReadAdapter)
        adapter._episode_group_stubs = {}
        chain = Mock()
        chain.tmdb_episode_groups = None
        chain.episode_groups = None
        chain.tmdb_info.return_value = {
            'id': 707, 'name': 'AnimeMP', 'first_air_date': '2024-01-01',
            'seasons': [
                {'season_number': 1, 'episode_count': 12},
                {'season_number': 2, 'episode_count': 12},
            ],
            'episode_groups': {
                'results': [{'id': '5adf0001', 'name': 'Absolute', 'type': 2}],
            },
        }
        chain.tmdb_group_seasons.return_value = [
            SimpleNamespace(season_number=1, episode_count=14, name='Part 1', air_date='2024-01-01'),
            SimpleNamespace(season_number=3, episode_count=2, name='OVA Arc', air_date='2024-06-01'),
        ]
        chain.tmdb_episodes.side_effect = lambda tmdbid, season, episode_group=None: (
            [SimpleNamespace(episode_number=n, name=f'Ep {n}', air_date='2024-01-01') for n in range(1, 15)]
            if season == 1 else
            [SimpleNamespace(episode_number=n, name=f'Arc {n}', air_date='2024-06-01') for n in range(1, 3)]
        )
        adapter.chain = chain

        t_doc = adapter.title('tv', '707')
        self.assertEqual(t_doc['episode_groups'], [{'id': '5adf0001', 'name': 'Absolute', 'type': 2}])
        eg_list = adapter.episode_groups('707')
        self.assertEqual(len(eg_list), 1)
        self.assertEqual(eg_list[0]['id'], '5adf0001')
        self.assertEqual(sorted(eg_list[0]['seasons'].keys()), [1, 3])
        self.assertEqual(len(eg_list[0]['seasons'][1]), 14)

        # 2. Verify baseline -> target_refresh (2-pass recheck) -> build_suspects -> SubscriptionCoverage keeps episode_group intact!
        emby = Mock()
        emby.server.return_value = {'id': 'srv-1', 'version': '4.9.0.0', 'name': 'Main'}
        emby.access_scope.return_value = {'user_hash': 'h1', 'administrator': True, 'all_folders': True, 'disabled': False}
        emby.libraries.return_value = [{'id': 'lib-1', 'name': 'All', 'type': 'mixed'}]
        ser = _item('s-anime', 'Series', {'Tmdb': '707'}, Name='AnimeMP')
        ep1 = _item('e1', 'Episode', {}, SeriesId='s-anime', ParentIndexNumber=1, IndexNumber=1)
        ep13 = _item('e13', 'Episode', {}, SeriesId='s-anime', ParentIndexNumber=1, IndexNumber=13)
        ep_s3 = _item('e301', 'Episode', {}, SeriesId='s-anime', ParentIndexNumber=3, IndexNumber=1)
        emby.page.return_value = {'Items': [ser, ep1, ep13, ep_s3], 'TotalRecordCount': 4}

        with self.store.transaction() as tx:
            tx.put('state', 'context', self.context)
        cfg = validate_config({'enabled': True, 'use_episode_groups': True})
        scanner = ScanService(self.store, lambda: emby, lambda: adapter, cfg, self.context)

        for kind in ('baseline', 'target_refresh'):
            tk = scanner.start(kind)
            while self.store.get('tasks', tk['id'])['state'] in ('QUEUED', 'RUNNING'):
                cur = self.store.get('tasks', tk['id'])
                cur['not_before'] = 0
                with self.store.transaction() as tx:
                    tx.put('tasks', tk['id'], cur)
                scanner.tick()
            self.assertEqual(self.store.get('tasks', tk['id'])['state'], 'SUCCEEDED')

        active = self.store.get('state', 'active')
        self.assertEqual(active['coverage'], 'complete')
        g_s1 = self.store.get('groups:' + active['generation'], 'tv:707:1')
        g_s2 = self.store.get('groups:' + active['generation'], 'tv:707:2')
        g_s3 = self.store.get('groups:' + active['generation'], 'tv:707:3')
        self.assertIsNotNone(g_s1)
        self.assertIsNone(g_s2)  # TMDB Aired Season 2 must NOT be resurrected during target_refresh!
        self.assertIsNotNone(g_s3)
        self.assertEqual(g_s1['episode_group']['id'], '5adf0001')
        self.assertEqual(g_s1['summary']['missing'], 12)
        self.assertEqual(g_s1['summary']['unverified'], 0)
        self.assertEqual(g_s3['summary']['missing'], 1)

        # build_suspects must NOT flag Season 3 as SEASON_NOT_IN_TMDB when aligned via episode_group!
        suspects = build_suspects(self.store)
        self.assertEqual(suspects['diagnostics_total'], 0)
        self.assertEqual(suspects['groups'], [])

        # SubscriptionCoverage matches episode_group='5adf0001' and rejects non-episode-group subscriptions
        sub_reader = Mock()
        sub_reader.list_all.return_value = [
            {'id': 11, 'media_source': 'themoviedb', 'media_id': '707', 'type': '电视剧',
             'season': 1, 'start_episode': 1, 'total_episode': 14, 'episode_group': None, 'state': 'R'},
        ]
        cov = SubscriptionCoverage(sub_reader, store=self.store, scope_id='s-eg')
        groups_copy = [dict(g_s1, rows=[dict(r) for r in g_s1['rows']])]
        cov.overlay(groups_copy, 60)
        self.assertTrue(all(not r['covered'] for r in groups_copy[0]['rows']))

        sub_reader.list_all.return_value = [
            {'id': 12, 'media_source': 'themoviedb', 'media_id': '707', 'type': '电视剧',
             'season': 1, 'start_episode': 1, 'total_episode': 14, 'episode_group': '5adf0001', 'state': 'R'},
        ]
        cov.invalidate()
        cov.refresh_if_due(60)
        groups_copy2 = [dict(g_s1, rows=[dict(r) for r in g_s1['rows']])]
        cov.overlay(groups_copy2, 60)
        self.assertTrue(all(r['covered'] for r in groups_copy2[0]['rows'] if r['inventory_state'] == 'missing'))


if __name__ == '__main__':
    unittest.main()
