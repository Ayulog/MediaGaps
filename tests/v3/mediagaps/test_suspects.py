import unittest
import bootstrap
import test_recovery as fixtures
from mediagaps.domain.models import DomainError
from mediagaps.services.retention import cleanup_generations
from mediagaps.services.suspects import build_suspects


class SuspectTests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def seed(self):
        with self.store.transaction() as tx:
            tx.put('state', 'active', {
                'generation': 'g3', 'inventory_generation': 'g3',
                'observed_at': '2026-11-12T10:31:29Z',
                'libraries': [{'id': '767', 'name': '剧集'}, {'id': '11484', 'name': '电影'}],
            })
            tx.put('items:g3', 's1', {
                'Id': 's1', 'Type': 'Series', 'Name': '身份不明剧', 'ProviderIds': {},
                'library_ids': ['767'], 'IsFolder': True,
            })
            tx.put('items:g3', 'e1', {
                'Id': 'e1', 'Type': 'Episode', 'Name': 'S02E01', 'ProviderIds': {},
                'SeriesId': 's1', 'ParentIndexNumber': 2, 'IndexNumber': 1, 'library_ids': ['767'],
            })
            tx.put('items:g3', 'e2', {
                'Id': 'e2', 'Type': 'Episode', 'Name': 'S02E02', 'ProviderIds': {},
                'SeriesId': 's1', 'ParentIndexNumber': 2, 'IndexNumber': 2, 'library_ids': ['767'],
            })
            tx.put('items:g3', 's2', {
                'Id': 's2', 'Type': 'Series', 'Name': '编号异常剧', 'ProviderIds': {'Tmdb': '222'},
                'library_ids': ['767'], 'IsFolder': True,
            })
            tx.put('items:g3', 'n1', {
                'Id': 'n1', 'Type': 'Episode', 'Name': 'S03E00', 'ProviderIds': {},
                'SeriesId': 's2', 'ParentIndexNumber': 3, 'IndexNumber': 0, 'library_ids': ['767'],
            })
            tx.put('items:g3', 'm1', {
                'Id': 'm1', 'Type': 'Movie', 'Name': '身份不明电影', 'ProviderIds': {},
                'library_ids': ['11484'],
            })
            tx.put('diagnostics', 'g3', {'items': [
                {'code': 'IDENTITY_UNVERIFIED', 'item_id': 's1'},
                {'code': 'SERIES_IDENTITY_UNVERIFIED', 'item_id': 'e1'},
                {'code': 'SERIES_IDENTITY_UNVERIFIED', 'item_id': 'e2'},
                {'code': 'NUMBERING_SUSPECT', 'item_id': 'n1'},
                {'code': 'IDENTITY_UNVERIFIED', 'item_id': 'm1'},
            ]})

    def test_groups_identity_root_and_numbering(self):
        self.seed()
        view = build_suspects(self.store)
        self.assertEqual(view['diagnostics_total'], 5)
        self.assertEqual(view['counts']['SERIES_IDENTITY_UNVERIFIED'], 2)
        groups = {g['id']: g for g in view['groups']}
        series = groups['identity:series:s1']
        self.assertEqual(series['title'], '身份不明剧')
        self.assertEqual(series['affected_items'], 3)
        self.assertEqual(series['affected_episodes'], 2)
        self.assertEqual(series['affected_seasons'], [2])
        self.assertEqual(series['libraries'], ['剧集'])
        self.assertIn('TMDB', series['suggestion'])
        movie = groups['identity:movie:m1']
        self.assertEqual(movie['media_type'], 'movie')
        self.assertEqual(movie['libraries'], ['电影'])
        numbering = groups['numbering:s2:3']
        self.assertEqual(numbering['title'], '编号异常剧')
        self.assertIn('E00', numbering['reason'])
        self.assertIn('特典', numbering['suggestion'])
        self.assertEqual(view['summary']['identity_roots'], 2)
        self.assertEqual(view['summary']['numbering_roots'], 1)
        # Raw provider payloads are not exposed.
        self.assertNotIn('ProviderIds', series['members'][0])

    def test_missing_series_and_missing_item_are_explicit(self):
        with self.store.transaction() as tx:
            tx.put('state', 'active', {'generation': 'g', 'inventory_generation': 'g', 'libraries': []})
            tx.put('items:g', 'e1', {'Id': 'e1', 'Type': 'Episode', 'Name': 'orphan', 'ProviderIds': {},
                                     'SeriesId': 'gone', 'ParentIndexNumber': 1, 'IndexNumber': 1})
            tx.put('diagnostics', 'g', {'items': [
                {'code': 'SERIES_IDENTITY_UNVERIFIED', 'item_id': 'e1'},
                {'code': 'IDENTITY_UNVERIFIED', 'item_id': 'missing'},
            ]})
        view = build_suspects(self.store)
        groups = {g['id']: g for g in view['groups']}
        self.assertIsNone(groups['identity:series:gone']['series'])
        self.assertIn('SeriesId', groups['identity:series:gone']['reason'])
        missing = groups['identity:item:missing']
        self.assertTrue(missing['members'][0]['missing_item'])
        self.assertEqual(view['summary']['missing_items'], 1)

    def test_no_report_returns_none(self):
        self.assertIsNone(build_suspects(self.store))


class RetentionTests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def seed(self):
        with self.store.transaction() as tx:
            tx.put('state', 'active', {'generation': 'g3', 'inventory_generation': 'g3'})
            for index, generation in enumerate(('g1', 'g2', 'g3'), start=1):
                tx.put('tasks', generation, {
                    'id': generation, 'generation': generation, 'inventory_generation': generation,
                    'state': 'SUCCEEDED', 'kind': 'baseline',
                    'created_at': f'2026-11-{index:02d}T00:00:00Z',
                })
                tx.put('groups:' + generation, 'a', {'key': 'a'})
                tx.put('items:' + generation, '1', {'Id': '1'})
                tx.put('diagnostics', generation, {'items': []})
                tx.put('title_items:' + generation, 'themoviedb:movie:1', {'items': []})
                tx.put('recheck_seen:' + generation + ':1', 'x', {'hash': 'h'})
                tx.put('recheck_first:' + generation, 'x', {'hash': 'h'})
            for namespace, key in (('rules', 'r'), ('actions', 'a'), ('plans', 'p'), ('todos', 't'),
                                   ('idempotency', 'i'), ('target_locks', 'l'), ('tracked', 'tr')):
                tx.put(namespace, key, {'id': key})

    def test_keep_two_newest_and_preserve_user_state(self):
        self.seed()
        result = cleanup_generations(self.store, keep=2)
        self.assertEqual(result['keep_generations'], ['g3', 'g2'])
        self.assertEqual(result['deleted_generations'], ['g1'])
        self.assertEqual(result['deleted_records'], 6)
        self.assertEqual(self.store.list('groups:g1'), [])
        self.assertEqual(len(self.store.list('groups:g2')), 1)
        self.assertEqual(len(self.store.list('groups:g3')), 1)
        for namespace in ('rules', 'actions', 'plans', 'todos', 'idempotency', 'target_locks', 'tracked'):
            self.assertEqual(len(self.store.list(namespace)), 1, namespace)

    def test_poll_generation_does_not_displace_report(self):
        self.seed()
        with self.store.transaction() as tx:
            tx.put('tasks', 'poll', {'id': 'poll', 'generation': 'pollgen', 'kind': 'poll',
                                     'state': 'SUCCEEDED', 'created_at': '2026-11-09T00:00:00Z'})
        result = cleanup_generations(self.store, keep=2)
        self.assertEqual(result['keep_generations'], ['g3', 'g2'])
        self.assertNotIn('pollgen', result['keep_generations'])

    def test_keep_three_deletes_nothing(self):
        self.seed()
        result = cleanup_generations(self.store, keep=3)
        self.assertEqual(result['keep_generations'], ['g3', 'g2', 'g1'])
        self.assertEqual(result['deleted_records'], 0)
        self.assertEqual(len(self.store.list('groups:g1')), 1)

    def test_refuses_invalid_keep_active_scan_and_missing_report(self):
        self.seed()
        with self.assertRaises(DomainError) as error:
            cleanup_generations(self.store, keep=1)
        self.assertEqual(error.exception.code, 'INVALID_RANGE')
        with self.store.transaction() as tx:
            tx.put('tasks', 'running', {'id': 'running', 'generation': 'g4', 'state': 'RUNNING'})
        with self.assertRaises(DomainError) as error:
            cleanup_generations(self.store, keep=2)
        self.assertEqual(error.exception.code, 'SCAN_ALREADY_ACTIVE')
        with self.store.transaction() as tx:
            tx.remove('state', 'active')
        with self.assertRaises(DomainError) as error:
            cleanup_generations(self.store, keep=2)
        self.assertEqual(error.exception.code, 'REPORT_REQUIRED')


if __name__ == '__main__':
    unittest.main()
