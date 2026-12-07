"""Regression tests for MediaGaps upcoming catalog targets and TMDB multi-version episode group resolution."""
import copy
import sys
import types
import unittest
from datetime import date, timedelta
from unittest.mock import Mock, patch

import bootstrap
import test_api as api_fixtures
import test_recovery as fixtures
from mediagaps.adapters.host import MetadataReadAdapter
from mediagaps.config import DEFAULTS, validate_config
from mediagaps.services.episode_groups import select_episode_group
from mediagaps.services.scanning import ScanService
from mediagaps.services.suspects import build_suspects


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


def _ep_list(count, air_date='2020-01-01'):
    return [{'episode_number': n, 'name': f'Ep {n}', 'air_date': air_date} for n in range(1, count + 1)]


def _money_heist_title():
    return {
        'id': 71446,
        'name': '纸房子',
        'original_name': 'La casa de papel',
        'first_air_date': '2017-05-02',
        'seasons': [
            {'season_number': 1, 'episode_count': 15},
            {'season_number': 2, 'episode_count': 16},
            {'season_number': 3, 'episode_count': 10},
        ],
        'episode_groups': [
            {'id': 'eg-netflix', 'name': 'Netflix (Parts)', 'type': 4},
            {'id': 'eg-extended', 'name': 'International Extended', 'type': 7},
        ],
    }


def _money_heist_groups():
    return [
        {
            'id': 'eg-netflix',
            'name': 'Netflix (Parts)',
            'type': 4,
            'seasons': {
                1: _ep_list(13, '2017-12-20'),
                2: _ep_list(9, '2018-04-06'),
                3: _ep_list(8, '2019-07-19'),
                4: _ep_list(8, '2020-04-03'),
                5: _ep_list(10, '2021-09-03'),
            },
        },
        {
            'id': 'eg-extended',
            'name': 'International Extended',
            'type': 7,
            'seasons': {
                1: _ep_list(13, '2017-12-20'),
                2: _ep_list(9, '2018-04-06'),
                3: _ep_list(8, '2019-07-19'),
                4: _ep_list(8, '2020-04-03'),
                5: _ep_list(12, '2021-09-03'),
            },
        },
    ]


class EpisodeGroupMatchingTests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def _run_task(self, scanner, task):
        for _ in range(120):
            cur = self.store.get('tasks', task['id'])
            if cur['state'] in ('SUCCEEDED', 'FAILED', 'CANCELLED'):
                return cur
            cur['not_before'] = 0
            with self.store.transaction() as tx:
                tx.put('tasks', task['id'], cur)
            scanner.tick()
        self.fail('task did not finish')

    def test_money_heist_multiple_fitting_groups_picks_fully_satisfied_netflix_version(self):
        """Even when 2+ episode groups accommodate local episodes, the 0-gap exact version wins cleanly."""
        items = [_item('s-mh', 'Series', {'Tmdb': '71446'}, Name='纸房子')]
        for s_num, cnt in ((1, 13), (2, 9), (3, 8), (4, 8), (5, 10)):
            for ep in range(1, cnt + 1):
                items.append(_item(f'e-{s_num}-{ep}', 'Episode', {}, SeriesId='s-mh', ParentIndexNumber=s_num, IndexNumber=ep))

        emby = Mock()
        emby.server.return_value = {'id': 'emby-1', 'version': '4.9.0.0', 'name': 'Main'}
        emby.access_scope.return_value = {'user_hash': 'h', 'administrator': True, 'all_folders': True, 'disabled': False}
        emby.libraries.return_value = [{'id': 'lib-a', 'name': 'TV', 'type': 'tvshows'}]
        emby.page.return_value = {'Items': copy.deepcopy(items), 'TotalRecordCount': len(items)}

        meta = Mock()
        meta.title.side_effect = lambda mtype, mid, season=None: (
            _money_heist_title() if season is None else {'id': 71446, 'episodes': _ep_list(15)}
        )
        meta.episode_groups.return_value = _money_heist_groups()

        with self.store.transaction() as tx:
            tx.put('state', 'context', self.context)
        cfg = validate_config({'enabled': True, 'use_episode_groups': True})
        scanner = ScanService(self.store, lambda: emby, lambda: meta, cfg, self.context)

        for kind in ('baseline', 'target_refresh'):
            done = self._run_task(scanner, scanner.start(kind))
            self.assertEqual(done['state'], 'SUCCEEDED')
            self.assertEqual(done['errors'], [])

        active = self.store.get('state', 'active')
        self.assertEqual(active['coverage'], 'complete')
        self.assertEqual(active['summary']['missing'], 0)
        self.assertEqual(active['summary']['unverified'], 0)
        self.assertEqual(active['summary']['owned'], 48)
        for s_num, cnt in ((1, 13), (2, 9), (3, 8), (4, 8), (5, 10)):
            grp = self.store.get('groups:' + active['generation'], f'tv:71446:{s_num}')
            self.assertIsNotNone(grp)
            self.assertEqual(grp['episode_group']['id'], 'eg-netflix')
            self.assertEqual(grp['summary']['owned'], cnt)
            self.assertEqual(grp['summary']['missing'], 0)

        suspects = build_suspects(self.store)
        self.assertEqual(suspects['diagnostics_total'], 0)

    def test_subset_of_default_exact_season_alignment_auto_switches_to_netflix(self):
        """User has only S01(13), S02(9), S03(8) — fits inside Default (15/16/10) with no conflict, yet aligns cleanly to Netflix."""
        items = [_item('s-mh', 'Series', {'Tmdb': '71446'}, Name='纸房子')]
        for s_num, cnt in ((1, 13), (2, 9), (3, 8)):
            for ep in range(1, cnt + 1):
                items.append(_item(f'e-{s_num}-{ep}', 'Episode', {}, SeriesId='s-mh', ParentIndexNumber=s_num, IndexNumber=ep))

        emby = Mock()
        emby.server.return_value = {'id': 'emby-1', 'version': '4.9.0.0', 'name': 'Main'}
        emby.access_scope.return_value = {'user_hash': 'h', 'administrator': True, 'all_folders': True, 'disabled': False}
        emby.libraries.return_value = [{'id': 'lib-a', 'name': 'TV', 'type': 'tvshows'}]
        emby.page.return_value = {'Items': copy.deepcopy(items), 'TotalRecordCount': len(items)}

        meta = Mock()
        meta.title.side_effect = lambda mtype, mid, season=None: (
            _money_heist_title() if season is None else {'id': 71446, 'episodes': _ep_list(15)}
        )
        meta.episode_groups.return_value = _money_heist_groups()

        with self.store.transaction() as tx:
            tx.put('state', 'context', self.context)
        scanner = ScanService(self.store, lambda: emby, lambda: meta, validate_config({'enabled': True}), self.context)
        self._run_task(scanner, scanner.start('baseline'))
        self._run_task(scanner, scanner.start('target_refresh'))

        active = self.store.get('state', 'active')
        for s_num, cnt in ((1, 13), (2, 9), (3, 8)):
            grp = self.store.get('groups:' + active['generation'], f'tv:71446:{s_num}')
            self.assertEqual(grp['episode_group']['id'], 'eg-netflix')
            self.assertEqual(grp['summary']['owned'], cnt)
            self.assertEqual(grp['summary']['missing'], 0)
        # S04 (8) and S05 (10) accurately show as missing under Netflix version
        self.assertEqual(self.store.get('groups:' + active['generation'], 'tv:71446:4')['summary']['missing'], 8)
        self.assertEqual(self.store.get('groups:' + active['generation'], 'tv:71446:5')['summary']['missing'], 10)

    def test_conservative_guard_keeps_default_for_partial_normal_show(self):
        """An incomplete normal show (5 of 12 eps) must NOT switch to an obscure 6-ep promo group."""
        title = {
            'id': 900, 'name': 'Normal Show', 'seasons': [{'season_number': 1, 'episode_count': 12}],
            'episode_groups': [{'id': 'eg-promo', 'name': 'Promo Cut', 'type': 5}],
        }
        groups = [{'id': 'eg-promo', 'name': 'Promo Cut', 'type': 5, 'seasons': {1: _ep_list(6, '2024-01-01')}}]
        observed = {(1, n) for n in range(1, 6)}
        chosen = select_episode_group(groups, observed, title, date(2026, 12, 6), buffer_days=1)
        self.assertIsNone(chosen)

        # However, if user has all 6 eps (100% satisfied under Digital Cut), auto-switch succeeds.
        observed_full = {(1, n) for n in range(1, 7)}
        chosen_full = select_episode_group(groups, observed_full, title, date(2026, 12, 6), buffer_days=1)
        self.assertIsNotNone(chosen_full)
        self.assertEqual(chosen_full['id'], 'eg-promo')

    def test_host_adapter_episode_groups_normalizes_order_and_non_one_based_episode_numbers(self):
        """MoviePilot native tmdb_episodes returning original ep numbers (e.g. 14..22) or 0-based order normalizes cleanly."""
        adapter = MetadataReadAdapter.__new__(MetadataReadAdapter)
        adapter._episode_group_stubs = {'71446': [{'id': 'eg-netflix', 'name': 'Netflix', 'type': 4}]}
        chain = Mock()
        chain.tmdb_episode_groups = None
        chain.episode_groups = None
        chain.tmdb_group_seasons.return_value = [
            types.SimpleNamespace(season_number=1, episode_count=3),
            types.SimpleNamespace(season_number=2, episode_count=2),
        ]
        chain.tmdb_episodes.side_effect = lambda tmdbid, season, episode_group=None: (
            [types.SimpleNamespace(episode_number=n, order=n - 1, name=f'S1E{n}', air_date='2017-12-20') for n in range(1, 4)]
            if season == 1 else
            # Original TMDB aired episode numbers starting at 14 instead of 1, without order field
            [types.SimpleNamespace(episode_number=14, name='S2E1', air_date='2018-04-06'),
             types.SimpleNamespace(episode_number=15, name='S2E2', air_date='2018-04-06')]
        )
        adapter.chain = chain

        result = adapter.episode_groups('71446')
        self.assertEqual(len(result), 1)
        self.assertEqual([e['episode_number'] for e in result[0]['seasons'][1]], [1, 2, 3])
        self.assertEqual([e['episode_number'] for e in result[0]['seasons'][2]], [1, 2])


class ApiEpisodeGroupsAndUpcomingTests(unittest.TestCase):
    setUpStorage = api_fixtures.APITests.setUpStorage
    setUp = api_fixtures.APITests.setUp
    tearDown = api_fixtures.APITests.tearDown

    def _setup_scanner(self, items, meta):
        emby = Mock()
        emby.server.return_value = {'id': 'emby-1', 'version': '4.9.0.0', 'name': 'Main'}
        emby.access_scope.return_value = {'user_hash': 'h', 'administrator': True, 'all_folders': True, 'disabled': False}
        emby.libraries.return_value = [{'id': 'lib-a', 'name': 'TV', 'type': 'tvshows'}]
        emby.page.return_value = {'Items': copy.deepcopy(items), 'TotalRecordCount': len(items)}
        cfg = validate_config({'enabled': True, 'use_episode_groups': True})
        self.plugin.config = cfg
        scanner = ScanService(self.store, lambda: emby, lambda: meta, cfg, self.context)
        self.plugin.scanner = scanner
        with self.store.transaction() as tx:
            tx.put('state', 'context', self.context)
        for kind in ('baseline', 'target_refresh'):
            task = scanner.start(kind)
            for _ in range(120):
                cur = self.store.get('tasks', task['id'])
                if cur['state'] in ('SUCCEEDED', 'FAILED', 'CANCELLED'):
                    break
                cur['not_before'] = 0
                with self.store.transaction() as tx:
                    tx.put('tasks', task['id'], cur)
                scanner.tick()
            self.assertEqual(self.store.get('tasks', task['id'])['state'], 'SUCCEEDED')
        return scanner

    def test_episode_group_list_lock_default_lock_group_and_delete_override_api(self):
        items = [_item('s-mh', 'Series', {'Tmdb': '71446'}, Name='纸房子')]
        for s_num, cnt in ((1, 13), (2, 9), (3, 8), (4, 8), (5, 10)):
            for ep in range(1, cnt + 1):
                items.append(_item(f'e-{s_num}-{ep}', 'Episode', {}, SeriesId='s-mh', ParentIndexNumber=s_num, IndexNumber=ep))

        meta = Mock()
        def fake_title(mtype, mid, season=None):
            if season is None:
                return _money_heist_title()
            counts = {1: 15, 2: 16, 3: 10}
            return {'id': 71446, 'episodes': _ep_list(counts.get(season, 10), '2020-01-01')}
        meta.title.side_effect = fake_title
        meta.episode_groups.return_value = _money_heist_groups()

        self._setup_scanner(items, meta)

        # 1. Inspect available versions via GET /v1/tv/71446/episode-groups
        res = self.client.get('/v1/tv/71446/episode-groups', headers=self.headers)
        self.assertEqual(res.status_code, 200)
        info = res.json()['data']['result']
        self.assertEqual(info['auto_selected_id'], 'eg-netflix')
        self.assertEqual(info['effective_mode'], 'group')
        self.assertEqual(info['effective_id'], 'eg-netflix')
        self.assertEqual(len(info['groups']), 2)
        self.assertTrue(info['groups'][0]['fully_satisfied'])
        self.assertEqual(info['groups'][0]['id'], 'eg-netflix')
        self.assertEqual(len(info['observed_seasons']), 5)

        # 2. Manually lock to TMDB default via PUT /v1/tv/71446/episode-group
        lock_def = self.client.put('/v1/tv/71446/episode-group', headers=self.headers, json={'mode': 'default'})
        self.assertEqual(lock_def.status_code, 200)
        self.assertTrue(lock_def.json()['success'])
        self.assertIsNone(lock_def.json()['data']['result']['effective_episode_group'])

        # Catalog immediately reflects TMDB default (3 seasons, override mode='default') without full rescan
        cat = self.client.get('/v1/reports/catalog', headers=self.headers).json()['data']['result']
        tv_keys = sorted(i['key'] for i in cat['items'])
        self.assertEqual(tv_keys, ['tv:71446:1', 'tv:71446:2', 'tv:71446:3'])
        self.assertEqual(cat['items'][0]['episode_group_override']['mode'], 'default')

        # Override summary endpoint lists the locked series
        ovr = self.client.get('/v1/episode-group-overrides', headers=self.headers).json()['data']['result']
        self.assertEqual(len(ovr), 1)
        self.assertEqual(ovr[0]['media_id'], '71446')
        self.assertEqual(ovr[0]['mode'], 'default')

        # 3. Lock back to Netflix episode group via POST alias
        lock_eg = self.client.post('/v1/tv/71446/episode-group', headers=self.headers,
                                   json={'mode': 'group', 'episode_group_id': 'eg-netflix'})
        self.assertEqual(lock_eg.status_code, 200)
        self.assertEqual(lock_eg.json()['data']['result']['effective_episode_group']['id'], 'eg-netflix')
        self.assertTrue(lock_eg.json()['data']['result']['effective_episode_group']['locked'])
        cat2 = self.client.get('/v1/reports/catalog', headers=self.headers).json()['data']['result']
        self.assertEqual(sorted(i['key'] for i in cat2['items']),
                         ['tv:71446:1', 'tv:71446:2', 'tv:71446:3', 'tv:71446:4', 'tv:71446:5'])
        self.assertEqual(cat2['summary']['missing'], 0)

        # 4. Delete override -> restores auto mode and empties overrides list
        del_res = self.client.delete('/v1/episode-group-overrides/71446', headers=self.headers)
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(self.client.get('/v1/episode-group-overrides', headers=self.headers).json()['data']['result'], [])

    def test_catalog_exposes_future_actionable_targets_separately_and_excludes_unknown_date(self):
        future_date = (date.today() + timedelta(days=90)).isoformat()
        with self.store.transaction() as tx:
            tx.put('state', 'active', {
                'generation': 'g-up', 'inventory_generation': 'g-up', 'catalog_revision': 0,
                'coverage': 'complete', 'metadata_complete': True, 'libraries': [],
            })
            tx.put('groups:g-up', 'collection:50', {
                'key': 'collection:50', 'title': '系列电影', 'historical': False,
                'rows': [
                    {'key': 'themoviedb:movie:1', 'media_source': 'themoviedb', 'media_type': 'movie',
                     'media_id': '1', 'title': '第一部', 'year': 2020, 'date': '2020-01-01',
                     'season': None, 'episode': None, 'eligibility': 'eligible', 'inventory_state': 'owned'},
                    {'key': 'themoviedb:movie:2', 'media_source': 'themoviedb', 'media_type': 'movie',
                     'media_id': '2', 'title': '第二部', 'year': 2022, 'date': '2022-01-01',
                     'season': None, 'episode': None, 'eligibility': 'eligible', 'inventory_state': 'missing'},
                    {'key': 'themoviedb:movie:3', 'media_source': 'themoviedb', 'media_type': 'movie',
                     'media_id': '3', 'title': '第三部(即将上映)', 'year': 2027, 'date': future_date,
                     'season': None, 'episode': None, 'eligibility': 'future', 'inventory_state': 'unverified'},
                    {'key': 'themoviedb:movie:4', 'media_source': 'themoviedb', 'media_type': 'movie',
                     'media_id': '4', 'title': '第四部(未定档)', 'year': None, 'date': None,
                     'season': None, 'episode': None, 'eligibility': 'unknown_date', 'inventory_state': 'unverified'},
                ],
            })
            tx.put('groups:g-up', 'tv:800:2', {
                'key': 'tv:800:2', 'title': '连载剧', 'season': 2, 'historical': False,
                'rows': [
                    {'key': 'themoviedb:tv:800:2:1', 'media_source': 'themoviedb', 'media_type': 'tv',
                     'media_id': '800', 'title': '连载剧', 'season': 2, 'episode': 1, 'date': future_date,
                     'eligibility': 'future', 'inventory_state': 'unverified'},
                ],
            })

        cat = self.client.get('/v1/reports/catalog', headers=self.headers).json()['data']['result']
        by_key = {item['key']: item for item in cat['items']}

        col = by_key['collection:50']
        self.assertEqual([t['media_id'] for t in col['actionable_targets']], ['2'])
        self.assertEqual([t['media_id'] for t in col['future_actionable_targets']], ['3'])

        tv = by_key['tv:800:2']
        self.assertEqual(tv['actionable_targets'], [])
        self.assertEqual(len(tv['future_actionable_targets']), 1)
        self.assertEqual(tv['future_actionable_targets'][0]['season'], 2)


if __name__ == '__main__':
    unittest.main()
