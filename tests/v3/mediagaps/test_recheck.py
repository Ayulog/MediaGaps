import unittest
from unittest.mock import Mock
import bootstrap
import test_recovery as fixtures
from test_domain import item
from mediagaps.config import DEFAULTS
from mediagaps.services.scanning import ScanService
from mediagaps.services.validation import validate_report
from mediagaps.domain.models import DomainError
from mediagaps.adapters.host import EmbyReadAdapter
from mediagaps.services.recheck import compatible_recheck_context


class RecheckTests(unittest.TestCase):
    setUpStorage = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def setUp(self):
        self.setUpStorage()
        self.emby = Mock()
        self.emby.server.return_value = {'id': 'server', 'version': '4.9.1.0', 'name': 'fixture'}
        self.emby.access_scope.return_value = {'administrator': True, 'all_folders': True, 'user_hash': 'fixture'}
        self.emby.libraries.return_value = [{'id': 'a', 'type': 'movies'}, {'id': 'b', 'type': 'movies'}]
        self.emby.page.side_effect = lambda server, lib, offset, count, scoped=False: {
            'Items': [item('1', library_ids=[lib])], 'TotalRecordCount': 1}
        self.metadata = Mock()
        self.metadata.title.return_value = {'id': 101, 'title': 'fixture', 'belongs_to_collection': {'id': 1}}
        self.metadata.collection.return_value = [
            {'id': '101', 'title': 'one', 'date': '2020-01-01'},
            {'id': '102', 'title': 'two', 'date': '2020-01-01'}]
        self.scanner = ScanService(self.store, lambda: self.emby, lambda: self.metadata, dict(DEFAULTS), self.context)
        with self.store.transaction() as tx:
            tx.put('state', 'context', self.context)
        self.old = self.finish(self.scanner.start())
        self.emby.reset_mock()
        self.metadata.reset_mock()

    def finish(self, task):
        for _ in range(80):
            task = self.store.get('tasks', task['id'])
            if task['state'] in ('SUCCEEDED', 'FAILED', 'CANCELLED'):
                return task
            task['not_before'] = 0
            with self.store.transaction() as tx:
                tx.put('tasks', task['id'], task)
            self.scanner.tick()
        self.fail('task did not finish')

    def test_stable_full_scope_confirms_absence_and_preserves_positives(self):
        task = self.scanner.start('target_refresh')
        self.assertEqual(self.store.get('state', 'active')['generation'], self.old['generation'])
        result = self.finish(task)
        self.assertEqual(result['state'], 'SUCCEEDED')
        self.assertEqual(self.emby.page.call_count, 4)
        self.assertEqual(self.emby.access_scope.call_count, 2)
        self.metadata.title.assert_not_called()
        self.metadata.collection.assert_not_called()
        audit = validate_report(self.store)
        self.assertEqual(audit['summary']['owned'], 1)
        self.assertEqual(audit['summary']['missing'], 1)
        group = self.store.list('groups:' + task['generation'])[0]
        missing = next(r for r in group['rows'] if r['inventory_state'] == 'missing')
        self.assertEqual(missing['absence_evidence']['method'], 'two-pass-per-library-v3')

    def test_refresh_backfills_votes_from_unexpired_legacy_collection_cache(self):
        key = 'collection:1'
        record = self.scanner.cache.get_record(key)
        record.pop('rating_fields')
        with self.store.transaction() as tx:
            tx.put(self.scanner.cache.NS, key, record)
        self.metadata.collection.return_value = [
            {'id': '101', 'title': 'rated', 'date': '2020-01-01', 'vote_average': 8.6, 'vote_count': 123}]
        task = self.finish(self.scanner.start('target_refresh'))
        self.assertEqual(task['state'], 'SUCCEEDED')
        self.metadata.collection.assert_called_once()
        row = self.store.get('groups:' + task['generation'], key)['rows'][0]
        self.assertEqual((row['vote_average'], row['vote_count']), (8.6, 123))
        second = self.finish(self.scanner.start('target_refresh'))
        rebuilt = self.store.get('groups:' + second['generation'], key)['rows'][0]
        self.assertEqual(rebuilt['vote_average'], 8.6)
        self.metadata.collection.assert_called_once()

    def test_full_recheck_queues_new_title_metadata(self):
        def page(server, lib, offset, count, scoped=False):
            return {'Items': [item('1', library_ids=[lib]), item('3', tmdb='103', library_ids=[lib])],
                    'TotalRecordCount': 2}
        self.emby.page.side_effect = page
        self.metadata.title.side_effect = lambda media_type, media_id, season=None: {
            'id': int(media_id), 'title': f'new-{media_id}', 'belongs_to_collection': None}
        result = self.finish(self.scanner.start('target_refresh'))
        self.assertEqual(result['state'], 'SUCCEEDED')
        self.metadata.title.assert_called()
        keys = {g['key'] for g in self.store.list('groups:' + result['generation'])}
        self.assertIn('movie:103', keys)
        self.assertEqual(self.metadata.collection.call_count, 0)

    def test_baseline_identity_conversion_runs_before_index(self):
        self.emby.page.side_effect = lambda server, lib, offset, count, scoped=False: {
            'Items': [item('1', tmdb='', ProviderIds={'Imdb': 'tt1'}, library_ids=[lib])],
            'TotalRecordCount': 1}
        self.metadata.convert_identity = Mock(return_value={'id': '101', 'title': 'converted'})
        self.metadata.title.side_effect = lambda media_type, media_id, season=None: {
            'id': int(media_id), 'title': 'converted', 'belongs_to_collection': None}
        result = self.finish(self.scanner.start('baseline'))
        self.assertEqual(result['state'], 'SUCCEEDED', result.get('errors'))
        self.metadata.convert_identity.assert_called_once()
        group = self.store.list('groups:' + result['generation'])[0]
        self.assertEqual(group['rows'][0]['media_id'], '101')

    def test_last_copy_disappearance_marks_historical_and_reappearance_restores(self):
        self.emby.page.side_effect = lambda server, lib, offset, count, scoped=False: {
            'Items': [], 'TotalRecordCount': 0}
        result = self.finish(self.scanner.start('target_refresh'))
        self.assertEqual(result['state'], 'SUCCEEDED')
        group = self.store.list('groups:' + result['generation'])[0]
        self.assertTrue(group['historical'])
        self.assertEqual(self.store.get('state', 'active')['summary']['expected'], 0)
        self.emby.page.side_effect = lambda server, lib, offset, count, scoped=False: {
            'Items': [item('1', library_ids=[lib])], 'TotalRecordCount': 1}
        result = self.finish(self.scanner.start('target_refresh'))
        group = self.store.list('groups:' + result['generation'])[0]
        self.assertFalse(group['historical'])
        self.assertEqual(self.store.get('state', 'active')['summary']['owned'], 1)

    def test_host_package_update_can_run_read_only_recheck(self):
        old = dict(self.context, host_fingerprint='old-host', scope_id='scope-old', scope_revision=1)
        current = dict(self.context, host_fingerprint='new-host', scope_id='scope-new', scope_revision=1)
        self.assertTrue(compatible_recheck_context(old, current))
        self.assertFalse(compatible_recheck_context(old, dict(current, scope_revision=2)))
        self.assertFalse(compatible_recheck_context(old, dict(current, instance='other')))

    def test_transient_library_drift_retries_locally_and_succeeds(self):
        # Library 'b' changes once between pass 1 and pass 2, then stabilizes.
        # Library 'a' must NOT be re-scanned!
        calls = {'a': 0, 'b': 0}

        def page(server, lib, offset, count, scoped=False):
            calls[lib] += 1
            if lib == 'b' and calls['b'] == 2:
                return {'Items': [item('changed', library_ids=[lib])], 'TotalRecordCount': 1}
            return {'Items': [item('1', library_ids=[lib])], 'TotalRecordCount': 1}

        self.emby.page.side_effect = page
        result = self.finish(self.scanner.start('target_refresh'))
        self.assertEqual(result['state'], 'SUCCEEDED')
        self.assertEqual(calls['a'], 2)  # Library 'a' verified once, never repeated
        self.assertEqual(calls['b'], 4)  # Pass 1, failed Pass 2, then retried Pass 1 + Pass 2
        self.assertEqual(result['library_retries'], {'b': 1})

    def test_persistent_drift_fails_after_max_retries_preserving_old_report(self):
        counter = [0]

        def page(server, lib, offset, count, scoped=False):
            counter[0] += 1
            return {'Items': [item(str(counter[0]), library_ids=[lib])], 'TotalRecordCount': 1}

        self.emby.page.side_effect = page
        result = self.finish(self.scanner.start('target_refresh'))
        self.assertEqual(result['state'], 'FAILED')
        self.assertEqual(result['errors'][-1]['code'], 'INVENTORY_CHANGED_DURING_RECHECK')
        self.assertEqual(result['library_retries']['a'], 3)
        self.assertEqual(self.store.get('state', 'active')['generation'], self.old['generation'])

    def test_library_disappears_preserves_old_report(self):
        self.emby.libraries.return_value = [{'id': 'a', 'type': 'movies'}]
        result = self.finish(self.scanner.start('target_refresh'))
        self.assertEqual(result['errors'][-1]['code'], 'LIBRARY_TOPOLOGY_CHANGED')
        self.emby.page.assert_not_called()
        self.assertEqual(self.store.get('state', 'active')['generation'], self.old['generation'])

    def test_permission_failure_cannot_publish_absence(self):
        self.emby.access_scope.side_effect = DomainError('EMBY_SCOPE_UNVERIFIED')
        result = self.finish(self.scanner.start('target_refresh'))
        self.assertEqual(result['state'], 'FAILED')
        self.assertEqual(self.store.get('state', 'active')['generation'], self.old['generation'])

    def test_unknown_movie_identity_blocks_movie_absence(self):
        self.emby.page.side_effect = lambda server, lib, offset, count, scoped=False: {
            'Items': [item('1', library_ids=[lib]), item('unknown', tmdb='', library_ids=[lib])],
            'TotalRecordCount': 2}
        result = self.finish(self.scanner.start('target_refresh'))
        self.assertEqual(result['state'], 'SUCCEEDED')
        rows = self.store.list('groups:' + result['generation'])[0]['rows']
        self.assertEqual(rows[1]['inventory_state'], 'unverified')
        self.assertIn('IDENTITY_SCOPE_UNVERIFIED', rows[1]['diagnostic_codes'])

    def test_final_scope_change_rejects_staged_report(self):
        self.emby.access_scope.side_effect = [{'user_hash': 'before'}, {'user_hash': 'after'}]
        result = self.finish(self.scanner.start('target_refresh'))
        self.assertEqual(result['state'], 'FAILED')
        self.assertEqual(result['errors'][-1]['code'], 'EMBY_SCOPE_CHANGED')
        self.assertEqual(self.store.get('state', 'active')['generation'], self.old['generation'])

    def test_adapter_requires_explicit_unrestricted_administrator_scope(self):
        adapter = EmbyReadAdapter.__new__(EmbyReadAdapter)
        adapter.client = Mock(user='u')
        good = {'IsAdministrator': True, 'EnableAllFolders': True, 'IsDisabled': False}
        adapter._get = Mock(return_value=[{'Id': 'u', 'Policy': good}])
        self.assertTrue(adapter.access_scope()['all_folders'])
        for override in ({'IsAdministrator': False}, {'EnableAllFolders': False}, {'IsDisabled': True},
                         {'BlockedTags': ['restricted']}, {'MaxParentalRating': 10}):
            adapter._get.return_value = [{'Id': 'u', 'Policy': dict(good, **override)}]
            with self.assertRaises(DomainError):
                adapter.access_scope()

    def test_target_page_does_not_use_user_presentation_grouping(self):
        adapter = EmbyReadAdapter.__new__(EmbyReadAdapter)
        adapter.client = Mock(user='u')
        adapter._get = Mock(return_value={'Items': [item('1')], 'TotalRecordCount': 1})
        adapter.page('s', 'a', 0, 200, scoped=True)
        params = adapter._get.call_args.args[1]
        self.assertNotIn('UserId', params)
        self.assertEqual(params['GroupItemsIntoCollections'], 'false')

    def test_late_pause_cannot_publish_recheck(self):
        task = self.scanner.start('target_refresh')
        self.scanner.control(task['id'], 'pause')
        self.scanner.tick()
        self.assertEqual(self.store.get('state', 'active')['generation'], self.old['generation'])
        self.emby.page.assert_not_called()

    def test_pause_during_page_keeps_checkpoint_without_repeating_page(self):
        task = self.scanner.start('target_refresh')
        paused = []

        def page(server, lib, offset, count, scoped=False):
            if not paused:
                self.scanner.control(task['id'], 'pause')
                paused.append(True)
            return {'Items': [item('1', library_ids=[lib])], 'TotalRecordCount': 1}
        self.emby.page.side_effect = page
        for _ in range(4):
            current = self.store.get('tasks', task['id'])
            current['not_before'] = 0
            with self.store.transaction() as tx:
                tx.put('tasks', task['id'], current)
            self.scanner.tick()
        current = self.store.get('tasks', task['id'])
        self.assertEqual(current['state'], 'PAUSED')
        self.assertEqual(current['library_index'], 0)
        self.assertEqual(current['pass_number'], 2)
        self.scanner.control(task['id'], 'resume')
        self.assertEqual(self.finish(task)['state'], 'SUCCEEDED')

    def test_legacy_user_view_negatives_are_withdrawn_without_deleting_history(self):
        task = self.finish(self.scanner.start('target_refresh'))
        with self.store.transaction() as tx:
            active = tx.get('state', 'active')
            active['negative_evidence']['method'] = 'two-pass-all-libraries-v1'
            tx.put('state', 'active', active)
        self.scanner.withdraw_legacy_proof()
        report = self.store.get('state', 'active')
        self.assertNotEqual(report['generation'], task['generation'])
        self.assertIsNone(report['negative_evidence'])
        self.assertEqual(validate_report(self.store)['summary']['missing'], 0)
        self.assertEqual(validate_report(self.store)['summary']['unverified'], 1)
        self.assertTrue(self.store.list('groups:' + task['generation']))
        self.scanner.withdraw_legacy_proof()
        self.assertEqual(self.store.get('state', 'active')['generation'], report['generation'])


if __name__ == '__main__':
    unittest.main()
