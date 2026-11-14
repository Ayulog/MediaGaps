import unittest
import bootstrap
import test_recovery as fixtures
from mediagaps.domain.models import DomainError
from mediagaps.services.ledger import digest, utcnow
from mediagaps.services.preflight import PreflightService
from mediagaps.services.recheck import topology


class FakeEmby:
    def __init__(self, items=None):
        self.items = list(items or [])
        self.server_data = {'id': 'srv', 'version': '4.10.2.0', 'name': 'emby'}
        self.access_data = {'user_hash': 'user', 'administrator': True, 'all_folders': True, 'disabled': False}
        self.library_data = [{'id': 'a', 'name': 'library', 'type': 'movies'}]

    def server(self): return dict(self.server_data)
    def access_scope(self): return dict(self.access_data)
    def libraries(self): return list(self.library_data)
    def target_items(self, server_id, target, series_ids=()): return list(self.items)


class FakeSubscriptions:
    def __init__(self, rows=None): self.rows = list(rows or [])
    def matching(self, target): return list(self.rows)


class PreflightTests(unittest.TestCase):
    setUp = fixtures.LedgerTests.setUp
    tearDown = fixtures.LedgerTests.tearDown

    def seed(self, media_type='movie', evidence=True, old_evidence=False,
             libraries=None, context=None):
        self.emby = FakeEmby()
        if libraries is not None:
            self.emby.library_data = libraries
        self.subs = FakeSubscriptions()
        server = {'id': 'srv', 'version': '4.10.2.0', 'name': 'emby'}
        libs = [{'id': 'a', 'name': 'library', 'type': 'movies'}]
        access = dict(self.emby.access_data)
        neg = None
        if evidence:
            neg = {'method': 'two-pass-global-items-v2',
                   'completed_at': '2020-01-01T00:00:00+00:00' if old_evidence else utcnow(),
                   'access_scope': access, 'scope_hash': digest(topology(libs)),
                   'inventory_finished_at': utcnow(), 'server_id': 'srv'}
        rows = []
        if media_type == 'movie':
            rows = [{
                'key': 'themoviedb:movie:101', 'media_source': 'themoviedb', 'media_type': 'movie',
                'media_id': '101', 'season': None, 'episode': None, 'title': 'Movie',
                'year': '2020', 'inventory_state': 'missing', 'eligibility': 'eligible',
                'ignored': False, 'absence_evidence': {'observed_at': utcnow()},
            }]
        else:
            rows = [{
                'key': f'themoviedb:tv:201:1:{episode}', 'media_source': 'themoviedb',
                'media_type': 'tv', 'media_id': '201', 'season': 1, 'episode': episode,
                'title': 'Show', 'year': '2020', 'inventory_state': 'missing',
                'eligibility': 'eligible', 'ignored': False,
                'absence_evidence': {'observed_at': utcnow()},
            } for episode in (1, 2)]
        with self.store.transaction() as tx:
            tx.put('state', 'context', context or self.context)
            tx.put('state', 'active', {
                'generation': 'g', 'inventory_generation': 'g', 'coverage': 'complete',
                'observed_at': utcnow(), 'server': server, 'libraries': libs,
                'negative_evidence': neg,
            })
            tx.put('groups:g', 'group', {'key': 'group', 'rows': rows})
            if media_type == 'tv':
                series = {'Id': 's1', 'Type': 'Series', 'ProviderIds': {'Tmdb': '201'},
                          'server_id': 'srv', 'library_ids': ['a'], 'IsFolder': True}
                tx.put('title_items:g', 'themoviedb:tv:201', {'items': [series]})
        return PreflightService(self.store, lambda: self.emby, self.subs, context or self.context)

    def movie_target(self):
        return {'media_source': 'themoviedb', 'media_type': 'movie', 'media_id': '101',
                'title': 'Movie', 'year': '2020', 'season': None}

    def tv_target(self):
        return {'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': '201',
                'title': 'Show', 'year': '2020', 'season': 1}

    def test_movie_missing_ready_with_bound_evidence(self):
        service = self.seed()
        result = service.check(self.actor, self.movie_target(), 'fill_gap')
        self.assertEqual(result['status'], 'READY')
        self.assertEqual(result['method'], 'global-two-pass+target-read-v1')
        self.assertTrue(result['snapshot_hash'])
        self.assertEqual(result['evidence']['method'], 'two-pass-global-items-v2')

    def test_target_read_finds_new_copy(self):
        service = self.seed()
        self.emby.items = [{'Id': '9', 'Type': 'Movie', 'ProviderIds': {'Tmdb': '101'},
                            'server_id': 'srv', 'library_ids': ['a'], 'IsFolder': False,
                            'LocationType': 'FileSystem'}]
        result = service.check(self.actor, self.movie_target(), 'fill_gap')
        self.assertEqual(result['status'], 'SKIPPED_ALREADY_OWNED')
        self.assertEqual(result['fresh_item_ids'], ['9'])

    def test_missing_negative_evidence_blocks(self):
        service = self.seed(evidence=False)
        result = service.check(self.actor, self.movie_target(), 'fill_gap')
        self.assertEqual(result['status'], 'BLOCKED_UNVERIFIED')
        self.assertEqual(result['code'], 'TARGET_RECHECK_REQUIRED')

    def test_stale_evidence_blocks(self):
        service = self.seed(old_evidence=True)
        result = service.check(self.actor, self.movie_target(), 'fill_gap')
        self.assertEqual(result['status'], 'BLOCKED_UNVERIFIED')
        self.assertEqual(result['code'], 'STALE_EVIDENCE')

    def test_library_topology_change_requires_reconfirm(self):
        service = self.seed(libraries=[{'id': 'b', 'name': 'other', 'type': 'movies'}])
        result = service.check(self.actor, self.movie_target(), 'fill_gap')
        self.assertEqual(result['status'], 'RECONFIRM_REQUIRED')
        self.assertEqual(result['code'], 'LIBRARY_TOPOLOGY_CHANGED')

    def test_existing_subscription_skips(self):
        service = self.seed()
        self.subs.rows = [{'id': 1, 'media_source': 'themoviedb', 'media_id': '101',
                           'type': '电影', 'season': None, 'username': 'owner', 'state': '订阅中'}]
        result = service.check(self.actor, self.movie_target(), 'fill_gap')
        self.assertEqual(result['status'], 'SKIPPED_COVERED')
        self.assertEqual(result['subscriptions'][0]['id'], 1)

    def test_context_change_blocks(self):
        self.seed()
        service = PreflightService(self.store, lambda: self.emby, self.subs,
                                   {'instance': 'other', 'scope': 2})
        with self.assertRaises(DomainError) as error:
            service.check(self.actor, self.movie_target(), 'fill_gap')
        self.assertEqual(error.exception.code, 'SCOPE_CHANGED')

    def test_tv_season_ready_and_fresh_copy(self):
        service = self.seed(media_type='tv')
        result = service.check(self.actor, self.tv_target(), 'fill_gap')
        self.assertEqual(result['status'], 'READY')
        self.emby.items = [{
            'Id': 'e1', 'Type': 'Episode', 'ProviderIds': {}, 'SeriesId': 's1',
            'ParentIndexNumber': 1, 'IndexNumber': 1, 'server_id': 'srv',
            'library_ids': ['a'], 'IsFolder': False, 'LocationType': 'FileSystem',
        }]
        result = service.check(self.actor, self.tv_target(), 'fill_gap')
        self.assertEqual(result['status'], 'READY')
        self.emby.items = [{
            'Id': 'e1', 'Type': 'Episode', 'ProviderIds': {}, 'SeriesId': 's1',
            'ParentIndexNumber': 1, 'IndexNumber': 1, 'server_id': 'srv',
            'library_ids': ['a'], 'IsFolder': False, 'LocationType': 'FileSystem',
        }, {
            'Id': 'e2', 'Type': 'Episode', 'ProviderIds': {}, 'SeriesId': 's1',
            'ParentIndexNumber': 1, 'IndexNumber': 2, 'server_id': 'srv',
            'library_ids': ['a'], 'IsFolder': False, 'LocationType': 'FileSystem',
        }]
        result = service.check(self.actor, self.tv_target(), 'fill_gap')
        self.assertEqual(result['status'], 'SKIPPED_ALREADY_OWNED')

    def test_upgrade_requires_owned_target(self):
        service = self.seed()
        with self.assertRaises(DomainError) as error:
            service.check(self.actor, self.movie_target(), 'upgrade')
        self.assertEqual(error.exception.code, 'RECONFIRM_REQUIRED')


if __name__ == '__main__':
    unittest.main()
