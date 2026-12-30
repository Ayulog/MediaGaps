"""Regression tests for MediaGaps v0.5.8:
1. Baseline -> first poll watermark blind-window fix & baseline recheck scheduling with dead TMDB IDs.
2. TV season-system numbering conflict detection (without false positives on completed-season extras).
3. Distinctive TMDB season_name / season_overview extraction, catalog fallback, and episode-groups conflict details.
"""
import copy
import types
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import bootstrap
import test_api as api_fixtures
import test_recovery as fixtures
from mediagaps.api import API
from mediagaps.config import validate_config
from mediagaps.domain.models import DomainError
from mediagaps.services.episode_groups import (
    detect_numbering_conflict,
    is_standalone_season_name,
    normalize_season_label,
)
from mediagaps.services.scanning import ScanService
from mediagaps.services.schedule import ScanScheduler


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


class SeasonLabelAndConflictUnitTests(unittest.TestCase):
    def test_normalize_season_label_filters_generics_and_strips_prefix(self):
        self.assertIsNone(normalize_season_label('第 2 季', 2, '河西走廊'))
        self.assertIsNone(normalize_season_label('Season 2', 2, 'Show'))
        self.assertIsNone(normalize_season_label('本篇', 1, '死神'))
        self.assertIsNone(normalize_season_label('河西走廊', 1, '河西走廊'))
        self.assertEqual(normalize_season_label('河西走廊之嘉峪关', 2, '河西走廊'), '河西走廊之嘉峪关')
        self.assertEqual(normalize_season_label('第22季 蛋头岛篇', 22, '航海王'), '蛋头岛篇')
        self.assertEqual(normalize_season_label('千年血战篇', 2, '死神'), '千年血战篇')

        self.assertTrue(is_standalone_season_name('河西走廊之嘉峪关', '河西走廊'))
        self.assertFalse(is_standalone_season_name('蛋头岛篇', '航海王'))
        self.assertFalse(is_standalone_season_name('千年血战篇', '死神'))

    def test_detect_numbering_conflict_catches_real_mismatches_and_ignores_bonus_extras(self):
        # 1. Bleach-like: extra_seasons S03 & S04 not in TMDB
        bleach = detect_numbering_conflict(
            observed_by_season={1: set(range(1, 367)), 2: set(range(1, 14)), 3: set(range(1, 15)), 4: set(range(1, 11))},
            expected_by_season={1: set(range(1, 367)), 2: set(range(1, 51))},
            gap_seasons={2},
            partial_gap_seasons={2},
        )
        self.assertIsNotNone(bleach)
        self.assertIn('SEASON_NOT_IN_TMDB', bleach['codes'])
        self.assertEqual(bleach['extra_seasons'], [3, 4])

        # 2. Futurama-like: S09 overflows 13 > 10 matching Digital Order while earlier seasons have gaps
        futurama = detect_numbering_conflict(
            observed_by_season={1: set(range(1, 10)), 6: set(range(1, 17)), 9: set(range(1, 14))},
            expected_by_season={1: set(range(1, 10)), 3: set(range(1, 16)), 6: set(range(1, 27)), 9: set(range(1, 11))},
            gap_seasons={3, 6},
            partial_gap_seasons={6},
            eg_list=[{'id': 'eg-dig', 'name': 'Digital Order', 'seasons': {'9': _ep_list(13)}}],
        )
        self.assertIsNotNone(futurama)
        self.assertIn('SEASON_EPISODE_OVERFLOW', futurama['codes'])
        self.assertEqual(futurama['overflow_seasons'][0]['season'], 9)

        # 3. Grey's Anatomy / Family Guy-like: completed old seasons have 1-2 extra eps, only trailing S23 missing -> NO conflict
        greys = detect_numbering_conflict(
            observed_by_season={3: set(range(1, 26)), 22: set(range(1, 19))},
            expected_by_season={3: set(range(1, 25)), 22: set(range(1, 19)), 23: set(range(1, 7))},
            gap_seasons={23},
            partial_gap_seasons=set(),
        )
        self.assertIsNone(greys)

        # 4. Kardashians-like: S02 has 1 bonus ep (E11), S07 missing, no EG matches S02=11 -> NO conflict
        kardashians = detect_numbering_conflict(
            observed_by_season={1: set(range(1, 11)), 2: set(range(1, 12)), 8: set(range(1, 11))},
            expected_by_season={1: set(range(1, 11)), 2: set(range(1, 11)), 7: set(range(1, 11)), 8: set(range(1, 11))},
            gap_seasons={7},
            partial_gap_seasons=set(),
            eg_list=[],
        )
        self.assertIsNone(kardashians)


class WatermarkAndCatalogIntegrationTests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def _finish(self, scanner, task):
        for _ in range(150):
            cur = self.store.get('tasks', task['id'])
            if cur['state'] in ('SUCCEEDED', 'FAILED', 'CANCELLED'):
                return cur
            cur['not_before'] = 0
            with self.store.transaction() as tx:
                tx.put('tasks', task['id'], cur)
            scanner.tick()
        self.fail('task did not finish')

    def test_first_poll_after_slow_baseline_uses_inventory_observed_at_not_publish_time(self):
        """Regression for Chicago Med S05 blind window when baseline takes hours before publishing."""
        emby = Mock()
        emby.server.return_value = {'id': 'emby-1', 'version': '4.10.3.0', 'name': 'Main'}
        emby.access_scope.return_value = {'user_hash': 'h', 'administrator': True, 'all_folders': True, 'disabled': False}
        emby.libraries.return_value = [{'id': 'lib-a', 'name': 'TV', 'type': 'tvshows'}]
        items = [_item('m1', 'Movie', {'Tmdb': '101'}, Name='Film')]
        emby.page.return_value = {'Items': copy.deepcopy(items), 'TotalRecordCount': 1}
        emby.changed_page.return_value = {'Items': [], 'TotalRecordCount': 0}

        meta = Mock()
        meta.title.return_value = {'id': 101, 'title': 'Film', 'release_date': '2020-01-01'}

        with self.store.transaction() as tx:
            tx.put('state', 'context', self.context)
        cfg = validate_config({'enabled': True, 'poll_incremental': True, 'poll_minutes': 15, 'poll_overlap_minutes': 5})
        scanner = ScanService(self.store, lambda: emby, lambda: meta, cfg, self.context)
        scheduler = ScanScheduler(scanner)

        self._finish(scanner, scanner.start('baseline'))
        # Simulate slow baseline: inventory started 3 hours ago, published just now, no watermark yet.
        inv_time = datetime(2026, 12, 28, 13, 28, 0, tzinfo=timezone.utc)
        pub_time = datetime(2026, 12, 28, 16, 12, 47, tzinfo=timezone.utc)
        with self.store.transaction() as tx:
            active = tx.get('state', 'active')
            active['inventory_observed_at'] = inv_time.isoformat()
            active['observed_at'] = pub_time.isoformat()
            tx.put('state', 'active', active)
            tx.put('state', 'reconcile_required', {'required': False})

        poll_task = scheduler._start('poll')
        self.assertIsNotNone(poll_task)
        expected_since = (inv_time - timedelta(minutes=5)).isoformat()
        self.assertEqual(poll_task['since'], expected_since)

    def test_baseline_with_dead_tmdb_error_still_schedules_initial_reconcile_without_looping(self):
        """2 dead TMDB IDs during baseline must not block initial two-pass verification forever."""
        emby = Mock()
        emby.server.return_value = {'id': 'emby-1', 'version': '4.10.3.0', 'name': 'Main'}
        emby.access_scope.return_value = {'user_hash': 'h', 'administrator': True, 'all_folders': True, 'disabled': False}
        emby.libraries.return_value = [{'id': 'lib-a', 'name': 'Movies', 'type': 'movies'}]
        items = [
            _item('m1', 'Movie', {'Tmdb': '101'}, Name='Good'),
            _item('m2', 'Movie', {'Tmdb': '999999'}, Name='Dead'),
        ]
        emby.page.return_value = {'Items': copy.deepcopy(items), 'TotalRecordCount': 2}

        def title(mtype, mid, season=None):
            if str(mid) == '999999':
                raise DomainError('METADATA_PENDING')
            return {'id': 101, 'title': 'Good', 'release_date': '2020-01-01'}

        meta = Mock()
        meta.title.side_effect = title

        with self.store.transaction() as tx:
            tx.put('state', 'context', self.context)
        cfg = validate_config({'enabled': True})
        scanner = ScanService(self.store, lambda: emby, lambda: meta, cfg, self.context)
        scheduler = ScanScheduler(scanner)

        base = self._finish(scanner, scanner.start('baseline'))
        self.assertEqual(base['metadata_errors'], 1)
        self.assertTrue(self.store.get('state', 'reconcile_required')['required'])
        self.assertEqual(scheduler.due(), 'reconcile')

        # Initial two-pass recheck runs ONCE and flips coverage -> complete without looping!
        recheck = self._finish(scanner, scheduler.start_due())
        self.assertEqual(recheck['kind'], 'target_refresh')
        self.assertEqual(self.store.get('state', 'active')['coverage'], 'complete')
        self.assertFalse(self.store.get('state', 'reconcile_required')['required'])
        self.assertIsNone(scheduler.due())

    def test_catalog_exposes_season_name_overview_and_numbering_conflict_and_episode_group_extras(self):
        items = [
            _item('s-hx', 'Series', {'Tmdb': '75095'}, Name='河西走廊'),
            *[_item(f'hx-{n}', 'Episode', {}, SeriesId='s-hx', ParentIndexNumber=1, IndexNumber=n) for n in range(1, 3)],
            _item('s-bl', 'Series', {'Tmdb': '30984'}, Name='死神'),
            _item('bl-1-1', 'Episode', {}, SeriesId='s-bl', ParentIndexNumber=1, IndexNumber=1),
            _item('bl-2-1', 'Episode', {}, SeriesId='s-bl', ParentIndexNumber=2, IndexNumber=1),
            _item('bl-3-1', 'Episode', {}, SeriesId='s-bl', ParentIndexNumber=3, IndexNumber=1),
            _item('bl-4-1', 'Episode', {}, SeriesId='s-bl', ParentIndexNumber=4, IndexNumber=1),
        ]
        emby = Mock()
        emby.server.return_value = {'id': 'emby-1', 'version': '4.10.3.0', 'name': 'Main'}
        emby.access_scope.return_value = {'user_hash': 'h', 'administrator': True, 'all_folders': True, 'disabled': False}
        emby.libraries.return_value = [{'id': 'lib-a', 'name': 'TV', 'type': 'tvshows'}]
        emby.page.return_value = {'Items': copy.deepcopy(items), 'TotalRecordCount': len(items)}

        def title(mtype, mid, season=None):
            if str(mid) == '75095':
                if season is None:
                    return {
                        'id': 75095, 'name': '河西走廊', 'original_name': '河西走廊', 'first_air_date': '2015-03-02',
                        'seasons': [
                            {'season_number': 1, 'episode_count': 2, 'name': '河西走廊'},
                            {'season_number': 2, 'episode_count': 2, 'name': '河西走廊之嘉峪关',
                             'overview': '《河西走廊之嘉峪关》作为纪录片《河西走廊》续篇之一。'},
                        ],
                    }
                return {'id': 75095, 'name': '河西走廊之嘉峪关' if season == 2 else '河西走廊', 'episodes': _ep_list(2)}
            if season is None:
                return {
                    'id': 30984, 'name': '死神', 'original_name': 'BLEACH', 'first_air_date': '2004-10-05',
                    'seasons': [
                        {'season_number': 1, 'episode_count': 1, 'name': '本篇'},
                        {'season_number': 2, 'episode_count': 2, 'name': '千年血战篇'},
                    ],
                }
            return {'id': 30984, 'episodes': _ep_list(1 if season == 1 else 2)}

        meta = Mock()
        meta.title.side_effect = title
        meta.episode_groups.return_value = []

        with self.store.transaction() as tx:
            tx.put('state', 'context', self.context)
        cfg = validate_config({'enabled': True, 'use_episode_groups': True})
        scanner = ScanService(self.store, lambda: emby, lambda: meta, cfg, self.context)
        self._finish(scanner, scanner.start('baseline'))

        plugin = types.SimpleNamespace(
            store=self.store, config=cfg, plugin_version='0.5.8', fingerprint='fixture',
            startup_error=None, get_state=lambda: True, capabilities=lambda: {},
            context=self.context, scanner=scanner,
        )
        admin = types.SimpleNamespace(id=1, name='owner', is_superuser=True)
        api = API(plugin)
        res = api.report_catalog(etag=None, if_none_match=None, user=admin).data['result']
        by_key = {row['key']: row for row in res['items']}

        # 河西走廊 S01 generic -> no season_name; S02 standalone -> season_name + overview + standalone=True
        self.assertNotIn('season_name', by_key['tv:75095:1'])
        self.assertEqual(by_key['tv:75095:2']['season_name'], '河西走廊之嘉峪关')
        self.assertTrue(by_key['tv:75095:2']['season_name_standalone'])
        self.assertIn('续篇之一', by_key['tv:75095:2']['season_overview'])
        self.assertNotIn('numbering_conflict', by_key['tv:75095:2'])

        # 死神 S01 '本篇' filtered; S02 '千年血战篇' non-standalone; whole series flagged numbering_conflict
        self.assertNotIn('season_name', by_key['tv:30984:1'])
        self.assertEqual(by_key['tv:30984:2']['season_name'], '千年血战篇')
        self.assertNotIn('season_name_standalone', by_key['tv:30984:2'])
        conflict = by_key['tv:30984:2']['numbering_conflict']
        self.assertEqual(conflict['extra_seasons'], [3, 4])
        self.assertIn('S03、S04', conflict['summary'])

        # Episode groups endpoint returns extra_seasons & per-season extra counts
        eg_res = api.tv_episode_groups('30984', refresh=False, user=admin).data['result']
        self.assertEqual(eg_res['default']['extra_seasons'], [3, 4])
        self.assertEqual(eg_res['default']['seasons'][0]['extra'], 0)


if __name__ == '__main__':
    unittest.main()
