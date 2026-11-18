"""Offline regressions for scan freshness, bounded retries and cache query cost."""
import copy
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import bootstrap
import test_recovery as fixtures
from test_domain import item
from sqlalchemy import event
from mediagaps.config import DEFAULTS
from mediagaps.domain.models import DomainError
from mediagaps.services.cache import MetadataCache
from mediagaps.services.scanning import ScanService
from mediagaps.services.schedule import ScanScheduler


class ScanRefreshTests(unittest.TestCase):
    setUpStorage = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def setUp(self):
        self.setUpStorage()
        self.inventory = [item('1')]
        self.emby = Mock()
        self.emby.server.return_value = {'id': 'emby-1', 'version': '4.10.2.0'}
        self.emby.access_scope.return_value = {'administrator': True, 'all_folders': True}
        self.emby.libraries.return_value = [{'id': 'a', 'type': 'mixed'}]
        self.emby.page.side_effect = lambda *args, **kwargs: {
            'Items': copy.deepcopy(self.inventory), 'TotalRecordCount': len(self.inventory)}
        self.emby.changed_page.return_value = {'Items': [], 'TotalRecordCount': 0}
        self.metadata = Mock()
        self.metadata.title.return_value = {
            'id': 101, 'title': 'fixture', 'belongs_to_collection': {'id': 1}}
        self.metadata.collection.return_value = [
            {'id': '101', 'title': 'one', 'date': '2020-01-01'},
            {'id': '102', 'title': 'two', 'date': '2020-01-01'}]
        self.scanner = ScanService(self.store, lambda: self.emby, lambda: self.metadata,
                                   dict(DEFAULTS), self.context)
        self.scheduler = ScanScheduler(self.scanner)
        with self.store.transaction() as tx:
            tx.put('state', 'context', self.context)

    def finish(self, task):
        for _ in range(180):
            task = self.store.get('tasks', task['id'])
            if task['state'] in ('SUCCEEDED', 'FAILED', 'CANCELLED'):
                return task
            task['not_before'] = 0
            with self.store.transaction() as tx:
                tx.put('tasks', task['id'], task)
            self.scanner.tick()
        self.fail('task did not finish')

    def expire(self, *keys):
        with self.store.transaction() as tx:
            for key in keys or tx.keys('cache:metadata'):
                value = tx.get('cache:metadata', key)
                value['expires_at'] = 0
                tx.put('cache:metadata', key, value)

    def groups(self, task):
        return self.store.list_all('groups:' + task['generation'])

    def ready_retry(self, family):
        with self.store.transaction() as tx:
            retries = tx.get('state', 'scan_retry', {})
            retries[family]['retry_at'] = '2020-01-01T00:00:00+00:00'
            tx.put('state', 'scan_retry', retries)
            state = tx.get('state', 'poll_state', {})
            state['next_metadata_retry_at'] = '2020-01-01T00:00:00+00:00'
            tx.put('state', 'poll_state', state)

    def seed_tv(self, empty_next_season=False):
        self.inventory = [item('series', 'Series', '201'), item('ep1', 'Episode', '999999',
            SeriesId='series', ParentIndexNumber=1, IndexNumber=1)]
        self.tv_seasons = {
            1: [{'episode_number': 1, 'name': 'one', 'air_date': '2020-01-01'}]}
        if empty_next_season:
            self.tv_seasons[2] = []

        def title(media_type, media_id, season=None):
            if season is None:
                return {'id': 201, 'name': 'fixture TV',
                        'seasons': [{'season_number': n} for n in self.tv_seasons]}
            return {'id': 201, 'episodes': copy.deepcopy(self.tv_seasons[season])}
        self.metadata.title.side_effect = title

    def test_user_baseline_schedules_one_background_absence_check(self):
        baseline = self.finish(self.scanner.start('baseline'))
        self.assertEqual(baseline['state'], 'SUCCEEDED')
        self.assertEqual(self.store.get('state', 'active')['coverage'], 'partial')
        self.assertEqual(self.scheduler.due(), 'reconcile')
        result = self.finish(self.scheduler.start_due())
        self.assertEqual(result['kind'], 'target_refresh')
        self.assertEqual(self.store.get('state', 'active')['coverage'], 'complete')
        self.assertIsNone(self.scheduler.due())
        self.assertEqual(self.store.list_all('actions'), [])

    def test_interrupted_cold_start_partial_report_can_be_rechecked(self):
        task = self.scanner.start('baseline')
        for _ in range(30):
            current = self.store.get('tasks', task['id'])
            current['not_before'] = 0
            with self.store.transaction() as tx:
                tx.put('tasks', task['id'], current)
            self.scanner.tick()
            active = self.store.get('state', 'active')
            if active and active.get('partial'):
                break
        else:
            self.fail('no partial report')
        self.scanner.recover()
        result = self.finish(self.scanner.start('target_refresh'))
        self.assertEqual(result['state'], 'SUCCEEDED')
        self.assertEqual(self.store.get('state', 'active')['coverage'], 'complete')
        self.assertEqual(len(self.groups(result)[0]['rows']), 2)

    def test_expired_collection_discovers_new_member_without_inventory_change(self):
        self.finish(self.scanner.start('baseline'))
        self.metadata.reset_mock()
        self.metadata.collection.return_value.append(
            {'id': '103', 'title': 'new-three', 'date': '2020-01-01'})
        self.expire('collection:1')
        result = self.finish(self.scanner.start('reconcile'))
        rows = self.groups(result)[0]['rows']
        self.assertEqual(result['state'], 'SUCCEEDED')
        self.assertEqual([row['media_id'] for row in rows], ['101', '102', '103'])
        self.assertEqual(rows[-1]['inventory_state'], 'missing')
        self.metadata.collection.assert_called_once()
        self.metadata.title.assert_not_called()

    def test_expired_tv_metadata_discovers_new_episode_and_season(self):
        self.seed_tv()
        self.finish(self.scanner.start('baseline'))
        self.metadata.reset_mock()
        self.tv_seasons[1].append({'episode_number': 2, 'name': 'two', 'air_date': '2020-01-01'})
        self.tv_seasons[2] = [{'episode_number': 1, 'name': 'new season', 'air_date': '2020-01-01'}]
        self.expire()
        result = self.finish(self.scanner.start('target_refresh'))
        groups = {group['key']: group for group in self.groups(result)}
        self.assertEqual(set(groups), {'tv:201:1', 'tv:201:2'})
        self.assertEqual([row['episode'] for row in groups['tv:201:1']['rows']], [1, 2])
        self.assertEqual(groups['tv:201:2']['rows'][0]['inventory_state'], 'missing')
        self.assertEqual(self.metadata.title.call_count, 3)

    def test_successful_recheck_does_not_inherit_old_metadata_failures(self):
        self.inventory.append(item('3', tmdb='103'))

        def title(media_type, media_id, season=None):
            if media_id == '103':
                raise DomainError('METADATA_PENDING')
            return {'id': int(media_id), 'title': 'fixture', 'release_date': '2020-01-01'}
        self.metadata.title.side_effect = title
        initial = self.finish(self.scanner.start('baseline'))
        self.assertEqual(initial['metadata_errors'], 1)
        self.metadata.title.side_effect = lambda media_type, media_id, season=None: {
            'id': int(media_id), 'title': 'recovered', 'release_date': '2020-01-01'}
        for _ in range(2):
            result = self.finish(self.scanner.start('target_refresh'))
            self.assertEqual(result['metadata_errors'], 0)
            self.assertEqual(result['errors'], [])
            self.assertIn('movie:103', {group['key'] for group in self.groups(result)})
            self.assertFalse(self.store.get('state', 'reconcile_required')['required'])
            self.assertIsNone(self.scheduler.due())

    def test_metadata_failure_retries_metadata_only_after_backoff(self):
        self.finish(self.scanner.start('baseline'))
        self.finish(self.scanner.start('target_refresh'))
        self.inventory.append(item('3', tmdb='103'))
        self.metadata.title.side_effect = DomainError('METADATA_PENDING')
        result = self.finish(self.scanner.start('target_refresh'))
        self.assertEqual(result['metadata_errors'], 1)
        self.assertFalse(self.store.get('state', 'reconcile_required')['required'])
        self.assertIsNone(self.scheduler.due())
        self.ready_retry('metadata')
        self.assertEqual(self.scheduler.due(), 'metadata_retry')
        self.emby.reset_mock()
        self.metadata.title.side_effect = lambda media_type, media_id, season=None: {
            'id': int(media_id), 'title': 'recovered', 'release_date': '2020-01-01'}
        repaired = self.finish(self.scheduler.start_due())
        self.assertEqual(repaired['errors'], [])
        self.emby.page.assert_not_called()
        self.assertEqual(self.scheduler.due(), 'reconcile')
        self.finish(self.scheduler.start_due())
        self.assertIsNone(self.scheduler.due())

    def test_announced_empty_season_is_pending_without_reconcile_loop(self):
        self.seed_tv(empty_next_season=True)
        baseline = self.finish(self.scanner.start('baseline'))
        self.assertEqual(baseline['errors'], [])
        self.assertEqual(baseline['metadata_warnings'][0]['code'], 'METADATA_EMPTY_SEASON_PENDING')
        for _ in range(2):
            result = self.finish(self.scanner.start('target_refresh'))
            self.assertEqual(result['errors'], [])
            self.assertEqual(len(result['metadata_warnings']), 1)
            self.assertEqual({group['key'] for group in self.groups(result)}, {'tv:201:1'})
            self.assertTrue(self.store.get('state', 'active')['metadata_complete'])
            self.assertIsNone(self.scheduler.due())

    def test_existing_season_returning_empty_preserves_last_good_episodes(self):
        self.seed_tv()
        self.tv_seasons[1].append({'episode_number': 2, 'name': 'two', 'air_date': '2020-01-01'})
        self.finish(self.scanner.start('baseline'))
        self.finish(self.scanner.start('target_refresh'))
        self.tv_seasons[1] = []
        self.expire('season:201:1')
        result = self.finish(self.scanner.start('target_refresh'))
        group = self.groups(result)[0]
        self.assertEqual([row['episode'] for row in group['rows']], [1, 2])
        self.assertTrue(group['metadata_stale'])
        self.assertEqual(result['errors'][0]['code'], 'METADATA_EMPTY_SEASON')
        self.assertEqual(result['metadata_warnings'], [])
        self.assertFalse(self.store.get('state', 'reconcile_required')['required'])
        self.assertIsNone(self.scheduler.due())

    def test_failed_full_scan_backs_off_and_keeps_old_report(self):
        self.finish(self.scanner.start('baseline'))
        old_generation = self.store.get('state', 'active')['generation']
        self.emby.server.side_effect = DomainError('UPSTREAM_UNAVAILABLE')
        first = self.finish(self.scheduler.start_due())
        self.assertEqual(first['state'], 'FAILED')
        first_retry = self.store.get('state', 'scan_retry')['reconcile']
        self.assertEqual(first_retry['failures'], 1)
        self.assertIsNone(self.scheduler.due())
        self.assertEqual(self.store.get('state', 'active')['generation'], old_generation)
        self.ready_retry('reconcile')
        second = self.finish(self.scheduler.start_due())
        second_retry = self.store.get('state', 'scan_retry')['reconcile']
        self.assertEqual(second['state'], 'FAILED')
        self.assertEqual(second_retry['delay_seconds'], first_retry['delay_seconds'] * 2)
        self.assertIsNone(self.scheduler.due())

    def test_poll_preserves_reconcile_time_and_metadata_retry_schedule(self):
        self.finish(self.scanner.start('baseline'))
        self.finish(self.scanner.start('target_refresh'))
        with self.store.transaction() as tx:
            state = tx.get('state', 'poll_state')
            reconcile_at = state['last_reconcile_at']
            state['metadata_retry_task_id'] = 'keep'
            state['next_metadata_retry_at'] = '2099-01-01T00:00:00+00:00'
            tx.put('state', 'poll_state', state)
        result = self.finish(self.scanner.start('poll'))
        self.assertEqual(result['state'], 'SUCCEEDED')
        state = self.store.get('state', 'poll_state')
        self.assertEqual(state['last_reconcile_at'], reconcile_at)
        self.assertEqual(state['metadata_retry_task_id'], 'keep')
        self.assertEqual(state['next_metadata_retry_at'], '2099-01-01T00:00:00+00:00')

    def test_unchanged_unidentified_overlap_does_not_restart_full_scan(self):
        unknown = item('unknown', tmdb='')
        self.inventory.append(unknown)
        self.finish(self.scanner.start('baseline'))
        self.finish(self.scanner.start('target_refresh'))
        self.emby.changed_page.return_value = {'Items': [copy.deepcopy(unknown)], 'TotalRecordCount': 1}
        result = self.finish(self.scanner.start('poll'))
        self.assertEqual(result['state'], 'SUCCEEDED')
        self.assertEqual(result['unchanged_unidentified'], 1)
        self.assertFalse(self.store.get('state', 'reconcile_required')['required'])
        self.assertIsNone(self.scheduler.due())

    def test_new_unidentified_item_still_requires_full_recheck(self):
        self.finish(self.scanner.start('baseline'))
        self.finish(self.scanner.start('target_refresh'))
        watermark = self.store.get('state', 'poll_state')['watermark']
        self.emby.changed_page.return_value = {'Items': [item('new', tmdb='')], 'TotalRecordCount': 1}
        result = self.finish(self.scanner.start('poll'))
        self.assertEqual(result['state'], 'FAILED')
        self.assertEqual(result['errors'][-1]['code'], 'POLL_INCOMPLETE')
        self.assertEqual(self.store.get('state', 'poll_state')['watermark'], watermark)
        self.assertEqual(self.scheduler.due(), 'reconcile')

    def test_poll_same_item_in_two_libraries_is_not_pagination_drift(self):
        self.emby.libraries.return_value.append({'id': 'b', 'type': 'mixed'})
        self.finish(self.scanner.start('baseline'))
        self.finish(self.scanner.start('target_refresh'))
        self.emby.changed_page.return_value = {'Items': [item('1')], 'TotalRecordCount': 1}
        result = self.finish(self.scanner.start('poll'))
        self.assertEqual(result['state'], 'SUCCEEDED')
        self.assertEqual(len(self.store.list_all('dirty')), 1)

    def test_new_dirty_revision_during_recheck_is_not_lost(self):
        self.finish(self.scanner.start('baseline'))
        with self.store.transaction() as tx:
            tx.put('dirty', 'themoviedb:movie:101', {'target': 'themoviedb:movie:101', 'revision': 1})
        task = self.scanner.start('target_refresh')
        with self.store.transaction() as tx:
            tx.put('dirty', 'themoviedb:movie:101', {'target': 'themoviedb:movie:101', 'revision': 2})
        self.assertEqual(self.finish(task)['state'], 'SUCCEEDED')
        self.assertEqual(self.store.get('dirty', 'themoviedb:movie:101')['revision'], 2)


class CacheQueryBudgetTests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def test_write_query_count_is_bounded_with_large_legacy_cache(self):
        # Legacy rows deliberately have no precomputed size index.
        with self.store.transaction() as tx:
            for n in range(1000):
                tx.put('cache:metadata', str(n), {'value': {'id': n},
                    'expires_at': 4102444800, 'stored_at': '2026-11-16T00:00:00+00:00'})
        selects = []

        def count_select(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().upper().startswith('SELECT'):
                selects.append(statement)
        event.listen(self.engine, 'before_cursor_execute', count_select)
        try:
            cache = MetadataCache(self.store, max_bytes=256 * 1024 * 1024)
            cache.put('new', {'id': 1001}, 3600)
            self.assertLessEqual(len(selects), 6)
            selects.clear()
            # A different instance must reuse persisted usage, not recount rows.
            MetadataCache(self.store, max_bytes=256 * 1024 * 1024).put('newer', {'id': 1002}, 3600)
            self.assertLessEqual(len(selects), 3)
        finally:
            event.remove(self.engine, 'before_cursor_execute', count_select)
        usage = self.store.get('state', MetadataCache.USAGE_KEY)
        self.assertEqual(usage['count'], 1002)
        self.assertEqual(usage['bytes'], sum(cache._size(row) for row in self.store.list_all(cache.NS)))


if __name__ == '__main__':
    unittest.main()
