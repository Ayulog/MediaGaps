"""Offline tests for v0.5.5 cloud storage gap verification and self-healing sync."""
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace

from sqlalchemy import create_engine

import bootstrap  # noqa: F401
from mediagaps.api import API
from mediagaps.config import DEFAULTS, validate_config
from mediagaps.domain.models import DomainError
from mediagaps.services.diagnostics import build_bundle
from mediagaps.services.notify import GapNotifier
from mediagaps.services.scanning import ScanService
from mediagaps.services.schedule import ScanScheduler
from mediagaps.services.storage_sync import (
    CmsNativeReplayer,
    StorageSyncService,
    SYNC_NS,
    map_cloud_path_to_local_strm,
    render_strm_content,
    write_strm_exclusive,
)
from mediagaps.services.storage_verify import (
    CAT_CACHE_NS,
    DIR_CACHE_NS,
    StorageVerifier,
    folder_matches_title,
    parse_episode_pairs,
)
from mediagaps.services.target_refresh import TargetRefresh
from mediagaps.services.validation import validate_report
from mediagaps.storage.store import Store


class FakeTransferReader:
    def __init__(self, by_media_id=None):
        self.by_media_id = by_media_id or {}
        self.calls = 0

    def list_for_title(self, media_source, media_id, media_type=None, dest_storage=None):
        self.calls += 1
        return list(self.by_media_id.get(str(media_id), ()))


class FakeStorageReader:
    def __init__(self, tree=None, roots=None, cooling_down=False, fail_paths=()):
        self.tree = tree or {}  # path -> list of entries
        self.items = {}
        self.roots = roots or []
        self.cooling_down = cooling_down
        self.fail_paths = set(fail_paths)
        self.list_calls = 0
        self.get_calls = 0
        # Auto-index items from tree
        for dpath, entries in self.tree.items():
            norm = '/' + dpath.strip('/') if dpath != '/' else '/'
            self.items.setdefault(norm, {
                'storage': 'u115', 'fileid': str(abs(hash(norm)) % 10**12 + 1000),
                'parent_fileid': None, 'name': norm.rsplit('/', 1)[-1] or '/',
                'path': norm + ('/' if norm != '/' else ''), 'type': 'dir',
                'size': None, 'extension': None, 'pickcode': 'dirpc1234', 'modify_time': 1700000000,
            })
            for e in entries:
                ep = '/' + str(e['path']).strip('/')
                self.items[ep] = dict(e)

    def is_cooling_down(self, storage_type):
        return self.cooling_down

    def media_extensions(self):
        return ('mkv', 'mp4', 'ts', 'm2ts', 'iso')

    def library_roots(self, storage_type):
        return list(self.roots)

    def get_item_strict(self, storage_type, path):
        self.get_calls += 1
        if self.cooling_down:
            raise DomainError('STORAGE_RATE_LIMITED')
        norm = '/' + str(path).strip('/') if path != '/' else '/'
        if norm in self.fail_paths:
            raise DomainError('STORAGE_QUERY_FAILED')
        item = self.items.get(norm)
        return dict(item) if item else None

    def list_dir(self, storage_type, path, fileid=None):
        self.list_calls += 1
        if self.cooling_down:
            raise DomainError('STORAGE_RATE_LIMITED')
        norm = '/' + str(path).strip('/') if path != '/' else '/'
        if norm in self.fail_paths:
            raise DomainError('STORAGE_QUERY_FAILED')
        if norm not in self.tree:
            return []
        return [dict(e) for e in self.tree[norm]]

    def resolve_ancestors(self, storage_type, path, stop_prefix='/'):
        norm = '/' + str(path).strip('/')
        stop = '/' + str(stop_prefix).strip('/') if stop_prefix != '/' else '/'
        parts = [p for p in norm.strip('/').split('/') if p]
        stop_parts = [p for p in stop.strip('/').split('/') if p]
        start_idx = len(stop_parts) if (stop != '/' and parts[:len(stop_parts)] == stop_parts) else 0
        chain = []
        if start_idx > 0:
            root_p = '/' + '/'.join(parts[:start_idx])
            if root_p in self.items:
                chain.append(dict(self.items[root_p]))
        for i in range(start_idx, len(parts)):
            sub_p = '/' + '/'.join(parts[:i + 1])
            if sub_p in self.items:
                node = dict(self.items[sub_p])
                if chain and not node.get('parent_fileid'):
                    node['parent_fileid'] = chain[-1].get('fileid')
                chain.append(node)
        return chain


class FakeCmsHttp:
    def __init__(self, existing_cloud_fids=(), pending_lift_jsons=()):
        self.existing_cloud_fids = set(str(x) for x in existing_cloud_fids)
        self.pending_lift_jsons = list(pending_lift_jsons)
        self.requests = []
        self.inserted_sqls = []
        self.lift_triggered = 0

    def request(self, method, url, *, json_body=None, headers=None, timeout=15):
        self.requests.append((method, url, json_body, headers))
        if url.endswith('/api/auth/login'):
            return 200, {'code': 200, 'data': {'token': 'jwt-fake-token'}}
        if url.endswith('/api/plugin/sql_exec'):
            sql = (json_body or {}).get('sql', '')
            if sql.startswith('SELECT fid FROM cloud_data'):
                rows = [{'fid': f} for f in sorted(self.existing_cloud_fids) if f"'{f}'" in sql]
                return 200, {'code': 200, 'data': rows}
            if sql.startswith('SELECT item_json FROM lift_list'):
                return 200, {'code': 200, 'data': [{'item_json': j} for j in self.pending_lift_jsons]}
            if sql.startswith('INSERT INTO lift_list'):
                self.inserted_sqls.append(sql)
                return 200, {'code': 200, 'data': {'rowcount': 1}}
            return 200, {'code': 200, 'data': []}
        if '/api/sync/lift' in url:
            self.lift_triggered += 1
            return 200, {'code': 200, 'msg': 'ok'}
        return 200, {'ok': True}


class FakeEmbyRefresh:
    def __init__(self, folders=()):
        self.updated_paths = []
        self.refreshed_items = []
        self.root_refreshes = 0
        self._folders = list(folders)

    def notify_media_updated(self, paths):
        self.updated_paths.extend(paths)
        return True

    def refresh_item(self, item_id):
        self.refreshed_items.append(str(item_id))
        return True

    def refresh_root(self):
        self.root_refreshes += 1
        return True

    def virtual_folders(self):
        return list(self._folders)


class FakeEmbyRead:
    def __init__(self, items, target_items_override=None):
        self._items = list(items)
        self._target_override = target_items_override

    def server(self):
        return {'id': 'srv1', 'version': '4.9.1.0', 'name': 'Emby'}

    def access_scope(self):
        return {'user_hash': 'u1', 'administrator': True, 'all_folders': True, 'disabled': False}

    def libraries(self):
        return [{'id': 'lib1', 'name': '电视剧', 'type': 'tvshows'}]

    def page(self, server_id, library_id, offset, count=200, scoped=False):
        sliced = self._items[offset:offset + count]
        return {'Items': sliced, 'TotalRecordCount': len(self._items)}

    def target_items(self, server_id, target, series_ids=()):
        if self._target_override is not None:
            return list(self._target_override)
        return []


class FakeMetadata:
    def title(self, media_type, media_id, season=None):
        if media_type == 'tv' and season is None:
            return {
                'id': int(media_id), 'name': '钢之炼金术师 FA', 'original_name': 'Fullmetal Alchemist',
                'first_air_date': '2009-04-05', 'seasons': [{'season_number': 1, 'episode_count': 3}],
            }
        if media_type == 'tv' and season == 1:
            return {
                'id': int(media_id), 'episodes': [
                    {'episode_number': 1, 'name': 'EP1', 'air_date': '2009-04-05'},
                    {'episode_number': 2, 'name': 'EP2', 'air_date': '2009-04-12'},
                    {'episode_number': 3, 'name': 'EP3', 'air_date': '2009-04-19'},
                ],
            }
        raise DomainError('METADATA_PENDING')

    def episode_groups(self, media_id):
        return []


def _make_store():
    return Store(create_engine('sqlite:///:memory:'))


def _superuser():
    return SimpleNamespace(id=1, name='admin', is_superuser=True)


class StorageConfigTests(unittest.TestCase):
    def test_defaults_and_valid_modes(self):
        cfg = validate_config({})
        self.assertFalse(cfg['storage_verify_enabled'])
        self.assertEqual(cfg['storage_type'], 'u115')
        self.assertEqual(cfg['storage_sync_mode'], 'cms_native')

        cfg2 = validate_config({
            'storage_verify_enabled': True,
            'storage_sync_mode': 'local_strm',
            'strm_cloud_prefix': '/影视/',
            'strm_local_root': 'C:/Data/CMS/media/影视',
            'strm_url_template': 'http://192.168.0.66:9527/d/{pickcode}.{ext}?/{name}',
            'cms_base_url': 'http://192.168.0.66:9527/',
        })
        self.assertEqual(cfg2['strm_cloud_prefix'], '/影视')
        self.assertEqual(cfg2['cms_base_url'], 'http://192.168.0.66:9527')

    def test_rejects_bad_paths_and_urls(self):
        with self.assertRaises(DomainError):
            validate_config({'storage_sync_mode': 'invalid_mode'})
        with self.assertRaises(DomainError):
            validate_config({'cms_base_url': 'ftp://192.168.0.66'})
        with self.assertRaises(DomainError):
            validate_config({'strm_local_root': 'C:\\'})
        with self.assertRaises(DomainError):
            validate_config({'strm_local_root': '/'})
        with self.assertRaises(DomainError):
            validate_config({'strm_local_root': 'C:/Data/../evil'})
        with self.assertRaises(DomainError):
            validate_config({'strm_url_template': 'http://x/d/a\nhttp://y'})


class StorageVerifierTests(unittest.TestCase):
    def test_episode_parser_and_title_matcher(self):
        self.assertEqual(parse_episode_pairs('钢之炼金术师 FA - S01E18 - 1080p.mkv'), {(1, 18)})
        self.assertEqual(parse_episode_pairs('Show.S01E01-E03.mkv'), {(1, 1), (1, 2), (1, 3)})
        self.assertEqual(parse_episode_pairs('第05集.mp4', folder_season=2), {(2, 5)})
        self.assertTrue(folder_matches_title('弥留之国的爱丽丝 (2020) {tmdbid=110316}', '110316', ['其他名'], 2020))
        self.assertFalse(folder_matches_title('弥留之国的爱丽丝 (2020) {tmdbid=999999}', '110316', ['弥留之国的爱丽丝'], 2020))
        self.assertTrue(folder_matches_title('弥留之国的爱丽丝 (2020)', '110316', ['弥留之国的爱丽丝'], 2020))
        self.assertFalse(folder_matches_title('弥留之国的爱丽丝 (1998)', '110316', ['弥留之国的爱丽丝'], 2020))

    def test_tier1_transfer_history_and_cache_strips_pickcode(self):
        store = _make_store()
        tree = {
            '/影视/电视剧/动画剧集/钢之炼金术师 FA (2009)/Season 01': [
                {'storage': 'u115', 'fileid': '9001', 'parent_fileid': '8001',
                 'name': '钢之炼金术师 FA S01E02.mkv',
                 'path': '/影视/电视剧/动画剧集/钢之炼金术师 FA (2009)/Season 01/钢之炼金术师 FA S01E02.mkv',
                 'type': 'file', 'size': 500_000_000, 'extension': 'mkv', 'pickcode': 'secretpc123456', 'modify_time': 1700001000},
                {'storage': 'u115', 'fileid': '9002', 'parent_fileid': '8001',
                 'name': '钢之炼金术师 FA S01E02.chi.ass',
                 'path': '/影视/电视剧/动画剧集/钢之炼金术师 FA (2009)/Season 01/钢之炼金术师 FA S01E02.chi.ass',
                 'type': 'file', 'size': 42000, 'extension': 'ass', 'pickcode': 'subpc123456', 'modify_time': 1700001001},
            ],
        }
        storage_reader = FakeStorageReader(tree=tree)
        transfer_reader = FakeTransferReader({
            '31911': [{'dest': '/影视/电视剧/动画剧集/钢之炼金术师 FA (2009)/Season 01/钢之炼金术师 FA S01E01.mkv', 'dest_storage': 'u115'}],
        })
        cfg = validate_config({'storage_verify_enabled': True})
        verifier = StorageVerifier(store, cfg, transfer_reader=transfer_reader, storage_reader=storage_reader)
        rows = [
            {'key': 'themoviedb:tv:31911:1:2', 'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': '31911', 'season': 1, 'episode': 2},
            {'key': 'themoviedb:tv:31911:1:3', 'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': '31911', 'season': 1, 'episode': 3},
        ]
        meta = {'media_type': 'tv', 'media_id': '31911', 'title': '钢之炼金术师 FA', 'year': 2009}
        res = verifier.verify_missing_units('themoviedb:tv:31911', meta, rows)
        self.assertEqual(res['status'], 'ok')
        self.assertIn('themoviedb:tv:31911:1:2', res['matched_units'])
        self.assertIn('themoviedb:tv:31911:1:3', res['absent_units'])
        # Pickcode is available in memory for immediate sync, but stripped from SQLite cache
        self.assertEqual(res['matched_units']['themoviedb:tv:31911:1:2']['file']['pickcode'], 'secretpc123456')
        self.assertEqual(len(res['matched_units']['themoviedb:tv:31911:1:2']['companions']), 1)
        cached = store.get(DIR_CACHE_NS, 'u115:/影视/电视剧/动画剧集/钢之炼金术师 FA (2009)/Season 01')
        self.assertIsNotNone(cached)
        self.assertNotIn('pickcode', json.dumps(cached))

        # Second call hits cache with zero new cloud API calls
        before_calls = storage_reader.list_calls + storage_reader.get_calls
        res2 = verifier.verify_missing_units('themoviedb:tv:31911', meta, [rows[0]])
        self.assertEqual(res2['network_calls'], 0)
        self.assertEqual(storage_reader.list_calls + storage_reader.get_calls, before_calls)

    def test_tier2_category_index_zero_calls_for_absent_shows_and_finds_present_show(self):
        store = _make_store()
        tree = {
            '/影视/电视剧': [
                {'storage': 'u115', 'fileid': '100', 'parent_fileid': '10', 'name': '日韩剧',
                 'path': '/影视/电视剧/日韩剧/', 'type': 'dir'},
            ],
            '/影视/电视剧/日韩剧': [
                {'storage': 'u115', 'fileid': '200', 'parent_fileid': '100', 'name': '弥留之国的爱丽丝 (2020) {tmdbid=110316}',
                 'path': '/影视/电视剧/日韩剧/弥留之国的爱丽丝 (2020) {tmdbid=110316}/', 'type': 'dir'},
            ],
            '/影视/电视剧/日韩剧/弥留之国的爱丽丝 (2020) {tmdbid=110316}': [
                {'storage': 'u115', 'fileid': '300', 'parent_fileid': '200', 'name': 'Season 01',
                 'path': '/影视/电视剧/日韩剧/弥留之国的爱丽丝 (2020) {tmdbid=110316}/Season 01/', 'type': 'dir'},
            ],
            '/影视/电视剧/日韩剧/弥留之国的爱丽丝 (2020) {tmdbid=110316}/Season 01': [
                {'storage': 'u115', 'fileid': '401', 'parent_fileid': '300', 'name': 'Alice S01E01.mkv',
                 'path': '/影视/电视剧/日韩剧/弥留之国的爱丽丝 (2020) {tmdbid=110316}/Season 01/Alice S01E01.mkv',
                 'type': 'file', 'size': 900_000_000, 'extension': 'mkv', 'pickcode': 'alicepc01'},
            ],
        }
        storage_reader = FakeStorageReader(
            tree=tree,
            roots=[{'path': '/影视/电视剧', 'media_type': 'tv', 'library_category_folder': True}],
        )
        verifier = StorageVerifier(store, validate_config({'storage_verify_enabled': True}),
                                   transfer_reader=FakeTransferReader(), storage_reader=storage_reader)
        # First query builds category cache and finds Alice S01E01
        res_alice = verifier.verify_missing_units(
            'themoviedb:tv:110316',
            {'media_type': 'tv', 'media_id': '110316', 'title': '弥留之国的爱丽丝', 'year': 2020},
            [{'key': 'themoviedb:tv:110316:1:1', 'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': '110316', 'season': 1, 'episode': 1}],
        )
        self.assertEqual(res_alice['status'], 'ok')
        self.assertIn('themoviedb:tv:110316:1:1', res_alice['matched_units'])
        self.assertIsNotNone(store.get(CAT_CACHE_NS, 'u115:tv'))

        # Querying another show NOT in 115 makes 0 network calls thanks to category cache!
        res_absent = verifier.verify_missing_units(
            'themoviedb:tv:77777',
            {'media_type': 'tv', 'media_id': '77777', 'title': '未下载的剧', 'year': 2024},
            [{'key': 'themoviedb:tv:77777:1:1', 'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': '77777', 'season': 1, 'episode': 1}],
        )
        self.assertEqual(res_absent['status'], 'ok')
        self.assertEqual(res_absent['network_calls'], 0)
        self.assertIn('themoviedb:tv:77777:1:1', res_absent['absent_units'])

    def test_cooling_down_returns_rate_limited(self):
        store = _make_store()
        verifier = StorageVerifier(store, validate_config({'storage_verify_enabled': True}),
                                   transfer_reader=FakeTransferReader(),
                                   storage_reader=FakeStorageReader(cooling_down=True))
        res = verifier.verify_missing_units(
            'themoviedb:tv:1', {'media_type': 'tv', 'media_id': '1', 'title': 'X'},
            [{'key': 'themoviedb:tv:1:1:1', 'media_source': 'themoviedb', 'media_type': 'tv', 'media_id': '1', 'season': 1, 'episode': 1}],
        )
        self.assertEqual(res['status'], 'rate_limited')
        self.assertEqual(res['absent_units'], set())


class StorageSyncTests(unittest.TestCase):
    def test_cms_native_replayer_missing_root_folder_uses_copy_folder_and_safe_lid(self):
        tree = {
            '/影视': [{'storage': 'u115', 'fileid': '10', 'parent_fileid': '0', 'name': '电视剧', 'path': '/影视/电视剧/', 'type': 'dir'}],
            '/影视/电视剧': [{'storage': 'u115', 'fileid': '100', 'parent_fileid': '10', 'name': '日韩剧', 'path': '/影视/电视剧/日韩剧/', 'type': 'dir'}],
            '/影视/电视剧/日韩剧': [
                {'storage': 'u115', 'fileid': '200', 'parent_fileid': '100', 'name': '弥留之国的爱丽丝 (2020)',
                 'path': '/影视/电视剧/日韩剧/弥留之国的爱丽丝 (2020)/', 'type': 'dir', 'pickcode': 'dir200pc'},
            ],
            '/影视/电视剧/日韩剧/弥留之国的爱丽丝 (2020)': [
                {'storage': 'u115', 'fileid': '300', 'parent_fileid': '200', 'name': 'Season 01',
                 'path': '/影视/电视剧/日韩剧/弥留之国的爱丽丝 (2020)/Season 01/', 'type': 'dir', 'pickcode': 'dir300pc'},
            ],
        }
        storage_reader = FakeStorageReader(tree=tree)
        # Category dir '100' is in cloud_data, show root '200' and season '300' are missing
        http = FakeCmsHttp(existing_cloud_fids=['10', '100'])
        cfg = validate_config({
            'storage_verify_enabled': True, 'storage_sync_mode': 'cms_native',
            'cms_base_url': 'http://192.168.0.66:9527', 'cms_username': 'admin', 'cms_password': 'secret',
            'strm_cloud_prefix': '/影视',
        })
        replayer = CmsNativeReplayer(cfg, http_client=http, clock=lambda: 1798196500.0)
        res = replayer.replay_items([{
            'unit_key': 'themoviedb:tv:110316:1:1',
            'dir_path': '/影视/电视剧/日韩剧/弥留之国的爱丽丝 (2020)/Season 01',
            'file': {'fileid': '401', 'parent_fileid': '300', 'name': 'Alice S01E01.mkv',
                     'path': '/影视/电视剧/日韩剧/弥留之国的爱丽丝 (2020)/Season 01/Alice S01E01.mkv',
                     'size': 900_000_000, 'extension': 'mkv', 'pickcode': 'alicepc01'},
        }], storage_reader)
        self.assertEqual(res['enqueued'], 1)
        self.assertTrue(res['triggered'])
        self.assertEqual(http.lift_triggered, 1)
        sql = http.inserted_sqls[0]
        self.assertIn("'copy_folder'", sql)
        self.assertIn('"file_id":"200"', sql)
        self.assertIn('"parent_id":"100"', sql)
        self.assertIn("'0000001798196500001'", sql)  # 19-digit zero-prefixed lid (< '35...')

    def test_cms_native_replayer_existing_season_folder_enqueues_parent_copy_folder_deduped(self):
        tree = {
            '/影视/电视剧/动画剧集': [{'storage': 'u115', 'fileid': '200', 'parent_fileid': '100', 'name': 'FMA (2009)', 'path': '/影视/电视剧/动画剧集/FMA (2009)/', 'type': 'dir'}],
            '/影视/电视剧/动画剧集/FMA (2009)': [{'storage': 'u115', 'fileid': '300', 'parent_fileid': '200', 'name': 'Season 01', 'path': '/影视/电视剧/动画剧集/FMA (2009)/Season 01/', 'type': 'dir'}],
        }
        storage_reader = FakeStorageReader(tree=tree)
        # Season folder '300' ALREADY exists in cloud_data; E18 ('418') & subtitle ('419') are missing
        http = FakeCmsHttp(existing_cloud_fids=['100', '200', '300'])
        cfg = validate_config({
            'storage_verify_enabled': True, 'storage_sync_mode': 'cms_native',
            'cms_base_url': 'http://192.168.0.66:9527', 'cms_username': 'admin', 'cms_password': 'secret',
            'cms_api_token': 'cms_tok_123',
        })
        replayer = CmsNativeReplayer(cfg, http_client=http, clock=lambda: 1798196500.0)
        res = replayer.replay_items([{
            'unit_key': 'themoviedb:tv:31911:1:18',
            'dir_path': '/影视/电视剧/动画剧集/FMA (2009)/Season 01',
            'file': {'fileid': '418', 'parent_fileid': '300', 'name': 'FMA S01E18.mkv',
                     'path': '/影视/电视剧/动画剧集/FMA (2009)/Season 01/FMA S01E18.mkv',
                     'size': 800_000_000, 'extension': 'mkv', 'pickcode': 'fmapc18'},
            'companions': [
                {'fileid': '419', 'parent_fileid': '300', 'name': 'FMA S01E18.chi.ass',
                 'path': '/影视/电视剧/动画剧集/FMA (2009)/Season 01/FMA S01E18.chi.ass',
                 'size': 32000, 'extension': 'ass', 'pickcode': 'fmasub18'},
            ],
        }], storage_reader)
        self.assertEqual(res['enqueued'], 1)
        self.assertTrue(res['triggered'])
        sql = http.inserted_sqls[0]
        self.assertIn("'copy_folder'", sql)
        self.assertIn('"file_id":"300"', sql)
        self.assertIn('"parent_id":"200"', sql)
        self.assertTrue(any('lift_by_token' in url for _, url, _, _ in http.requests))

    def test_cms_native_replayer_heals_cloud_data_vs_local_strm_drift_and_skips_when_strm_present(self):
        tree = {
            '/影视/电视剧/欧美剧': [{'storage': 'u115', 'fileid': '200', 'parent_fileid': '100', 'name': '风骚律师 (2015)', 'path': '/影视/电视剧/欧美剧/风骚律师 (2015)/', 'type': 'dir'}],
            '/影视/电视剧/欧美剧/风骚律师 (2015)': [{'storage': 'u115', 'fileid': '300', 'parent_fileid': '200', 'name': 'Season 02', 'path': '/影视/电视剧/欧美剧/风骚律师 (2015)/Season 02/', 'type': 'dir'}],
        }
        storage_reader = FakeStorageReader(tree=tree)
        # Video '410' ALREADY exists in CMS cloud_data, but local .strm file is missing on disk!
        with tempfile.TemporaryDirectory() as tmp:
            strm_root = Path(tmp) / '影视'
            strm_root.mkdir()
            http = FakeCmsHttp(existing_cloud_fids=['100', '200', '300', '410'])
            cfg = validate_config({
                'storage_verify_enabled': True, 'storage_sync_mode': 'cms_native',
                'cms_base_url': 'http://192.168.0.66:9527', 'cms_username': 'admin', 'cms_password': 'secret',
                'strm_cloud_prefix': '/影视', 'strm_local_root': str(strm_root),
            })
            replayer = CmsNativeReplayer(cfg, http_client=http, clock=lambda: 1798196500.0)
            sync_item = {
                'unit_key': 'themoviedb:tv:60059:2:10',
                'dir_path': '/影视/电视剧/欧美剧/风骚律师 (2015)/Season 02',
                'file': {'fileid': '410', 'parent_fileid': '300', 'name': '风骚律师 S02E10.mkv',
                         'path': '/影视/电视剧/欧美剧/风骚律师 (2015)/Season 02/风骚律师 S02E10.mkv',
                         'size': 900_000_000, 'extension': 'mkv', 'pickcode': 'bcs0210pc'},
            }
            res_drift = replayer.replay_items([sync_item], storage_reader)
            self.assertEqual(res_drift['enqueued'], 1)
            self.assertEqual(res_drift['skipped_existing'], 0)
            self.assertTrue(res_drift['triggered'])
            self.assertIn("'copy_folder'", http.inserted_sqls[0])

            # Now create the local .strm file -> replay should skip copy_folder and count skipped_existing=1
            strm_file = strm_root / '电视剧/欧美剧/风骚律师 (2015)/Season 02/风骚律师 S02E10.strm'
            strm_file.parent.mkdir(parents=True, exist_ok=True)
            strm_file.write_text('http://192.168.0.66:9527/d/bcs0210pc.mkv?/风骚律师 S02E10.mkv', encoding='utf-8')
            http2 = FakeCmsHttp(existing_cloud_fids=['100', '200', '300', '410'])
            replayer2 = CmsNativeReplayer(cfg, http_client=http2, clock=lambda: 1798196500.0)
            res_ok = replayer2.replay_items([sync_item], storage_reader)
            self.assertEqual(res_ok['enqueued'], 0)
            self.assertEqual(res_ok['skipped_existing'], 1)
            self.assertFalse(res_ok['triggered'])

    def test_local_strm_exclusive_write_no_overwrite_and_traversal_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / '影视'
            root.mkdir()
            target = map_cloud_path_to_local_strm(
                '/影视/电视剧/动画剧集/FMA (2009)/Season 01/FMA S01E18.mkv', '/影视', str(root),
            )
            content = render_strm_content(
                'http://192.168.0.66:9527/d/{pickcode}.{ext}?/{name}',
                {'pickcode': 'abc12345', 'extension': 'mkv', 'name': 'FMA S01E18.mkv', 'path': '/影视/.../FMA S01E18.mkv'},
            )
            self.assertEqual(content, 'http://192.168.0.66:9527/d/abc12345.mkv?/FMA S01E18.mkv')
            self.assertEqual(write_strm_exclusive(target, content), 'created')
            self.assertEqual(target.read_bytes(), content.encode('utf-8'))  # no trailing newline
            # Never overwrite existing non-empty .strm
            self.assertEqual(write_strm_exclusive(target, 'DIFFERENT'), 'exists')
            self.assertEqual(target.read_text(encoding='utf-8'), content)
            # Reject traversal and out-of-prefix paths
            with self.assertRaises(DomainError):
                map_cloud_path_to_local_strm('/影视/../escape/a.mkv', '/影视', str(root))
            with self.assertRaises(DomainError):
                map_cloud_path_to_local_strm('/其他/a.mkv', '/影视', str(root))


class EndToEndScanAndSyncTests(unittest.TestCase):
    def _run_scan_to_done(self, scanner, kind):
        task = scanner.start(kind)
        for _ in range(100):
            with scanner.store.transaction() as tx:
                cur = tx.get('tasks', task['id'])
                if cur:
                    cur['not_before'] = 0
                    tx.put('tasks', task['id'], cur)
            scanner.tick()
            live = scanner.store.get('tasks', task['id'])
            if live['state'] in ('SUCCEEDED', 'FAILED', 'CANCELLED'):
                return live
        raise AssertionError('scan did not finish')

    def test_full_recheck_splits_storage_present_vs_true_missing_and_heals_on_delayed_recheck(self):
        store = _make_store()
        with tempfile.TemporaryDirectory() as tmp:
            strm_root = Path(tmp) / '影视'
            strm_root.mkdir()
            cfg = validate_config({
                'enabled': True, 'notify_new_gaps': True,
                'storage_verify_enabled': True, 'storage_auto_sync': True,
                'storage_sync_mode': 'local_strm', 'strm_cloud_prefix': '/影视',
                'strm_local_root': str(strm_root),
                'strm_url_template': 'http://192.168.0.66:9527/d/{pickcode}.{ext}?/{name}',
                'sync_emby_refresh': True, 'sync_recheck_delay_seconds': 10,
            })
            ctx = {'instance': 'MediaGaps', 'scope_id': 's1', 'policy_revision': 1, 'scope_revision': 1, 'ignore_revision': 1, 'contract': 'v0.10-dev-1'}
            with store.transaction() as tx:
                tx.put('state', 'context', ctx)

            # Emby only has EP1; EP2 is on 115 (CMS missed); EP3 is genuinely missing everywhere
            emby_items = [
                {'Id': 'ser1', 'Type': 'Series', 'Name': '钢之炼金术师 FA', 'ProductionYear': 2009,
                 'ProviderIds': {'Tmdb': '31911'}, 'IsFolder': True, 'server_id': 'srv1', 'library_ids': ['lib1']},
                {'Id': 'ep1', 'Type': 'Episode', 'Name': 'EP1', 'SeriesId': 'ser1', 'ParentIndexNumber': 1, 'IndexNumber': 1,
                 'IsFolder': False, 'LocationType': 'FileSystem', 'server_id': 'srv1', 'library_ids': ['lib1']},
            ]
            emby_adapter = FakeEmbyRead(emby_items)
            emby_refresh = FakeEmbyRefresh()
            tree = {
                '/影视/电视剧/动画剧集/FMA (2009)/Season 01': [
                    {'storage': 'u115', 'fileid': '9002', 'parent_fileid': '8001',
                     'name': 'FMA S01E02.mkv',
                     'path': '/影视/电视剧/动画剧集/FMA (2009)/Season 01/FMA S01E02.mkv',
                     'type': 'file', 'size': 500_000_000, 'extension': 'mkv', 'pickcode': 'pc0002'},
                ],
            }
            storage_reader = FakeStorageReader(tree=tree)
            transfer_reader = FakeTransferReader({
                '31911': [{'dest': '/影视/电视剧/动画剧集/FMA (2009)/Season 01/FMA S01E01.mkv', 'dest_storage': 'u115'}],
            })
            verifier = StorageVerifier(store, cfg, transfer_reader=transfer_reader, storage_reader=storage_reader)
            sync_svc = StorageSyncService(store, cfg, emby_refresh_factory=lambda: emby_refresh,
                                          storage_reader_factory=lambda: storage_reader)
            sent_notifications = []
            notifier = GapNotifier(store, cfg, send_fn=lambda t, b: sent_notifications.append((t, b)))
            scanner = ScanService(store, lambda: emby_adapter, FakeMetadata, cfg, ctx,
                                  notifier=notifier, storage_verifier=verifier, storage_sync=sync_svc)

            # 1. Baseline then target_refresh (with storage_verify)
            t_base = self._run_scan_to_done(scanner, 'baseline')
            self.assertEqual(t_base['state'], 'SUCCEEDED')
            t_rec = self._run_scan_to_done(scanner, 'target_refresh')
            self.assertEqual(t_rec['state'], 'SUCCEEDED')

            active = store.get('state', 'active')
            grp = store.get('groups:' + active['generation'], 'tv:31911:1')
            by_ep = {r['episode']: r for r in grp['rows']}
            self.assertEqual(by_ep[1]['inventory_state'], 'owned')
            # EP2: present on 115 -> NOT missing, marked STORAGE_PRESENT_PENDING_SYNC, .strm written, Emby refreshed
            self.assertEqual(by_ep[2]['inventory_state'], 'unverified')
            self.assertEqual(by_ep[2]['storage_state'], 'present')
            self.assertEqual(by_ep[2]['diagnostic_codes'], ['STORAGE_PRESENT_PENDING_SYNC'])
            self.assertNotIn('pickcode', json.dumps(by_ep[2]))
            expected_strm = strm_root / '电视剧/动画剧集/FMA (2009)/Season 01/FMA S01E02.strm'
            self.assertTrue(expected_strm.is_file())
            self.assertIn('ser1', emby_refresh.refreshed_items)
            # EP3: absent on both Emby and 115 -> confirmed missing
            self.assertEqual(by_ep[3]['inventory_state'], 'missing')

            # Count invariant remains True
            val = validate_report(store)
            self.assertTrue(val['count_invariant'])
            self.assertEqual(val['summary']['owned'], 1)
            self.assertEqual(val['summary']['missing'], 1)
            self.assertEqual(val['summary']['unverified'], 1)

            # Catalog exposes storage_pending_count/episodes and excludes EP2 from actionable if EP3 were ignored
            plugin = SimpleNamespace(
                store=store, config=cfg, context=ctx, fingerprint='fp1', startup_error=None,
                plugin_version='0.5.5', scanner=scanner, coverage=None, _runtime_token=object(),
                target_refresh=TargetRefresh(store, lambda: emby_adapter, ctx, storage_verifier=verifier, storage_sync=sync_svc, config=cfg),
                capabilities=lambda: {}, invalidate_catalog_cache=lambda: None,
            )
            api = API(plugin)
            cat = api.report_catalog(user=_superuser()).data['result']
            item = cat['items'][0]
            self.assertEqual(item['missing_episodes'], [3])
            self.assertEqual(item['storage_pending_episodes'], [2])
            self.assertEqual(item['storage_pending_count'], 1)
            self.assertEqual(item['storage_sync_state'], 'pending')

            # Diagnostics bundle redacts secrets
            plugin.config = validate_config(dict(cfg, cms_password='super_secret_password', cms_api_token='tok_xyz',
                                                 sync_webhook_url='http://192.168.0.66:9527/api/sync/lift_by_token?token=leakme'))
            bundle_str = json.dumps(build_bundle(plugin), ensure_ascii=False)
            self.assertNotIn('super_secret_password', bundle_str)
            self.assertNotIn('tok_xyz', bundle_str)
            self.assertNotIn('leakme', bundle_str)

            # 2. Simulate Emby now having EP2 after refresh -> delayed recheck heals it to owned!
            ep2_emby = {'Id': 'ep2', 'Type': 'Episode', 'Name': 'EP2', 'SeriesId': 'ser1',
                        'ParentIndexNumber': 1, 'IndexNumber': 2, 'IsFolder': False,
                        'LocationType': 'FileSystem', 'server_id': 'srv1', 'library_ids': ['lib1']}
            emby_adapter._target_override = [emby_items[0], emby_items[1], ep2_emby]
            # Fast-forward ledger due time
            with store.transaction() as tx:
                rec = tx.get(SYNC_NS, 'tv:31911:1')
                rec['next_recheck_at'] = '2020-01-01T00:00:00+00:00'
                tx.put(SYNC_NS, 'tv:31911:1', rec)
            scheduler = ScanScheduler(scanner, storage_sync=sync_svc, target_refresh=plugin.target_refresh)
            self.assertTrue(sync_svc.has_due_recheck())
            res = sync_svc.process_due_rechecks(plugin.target_refresh, notifier=notifier)
            self.assertEqual(res['resolved'], 1)
            self.assertIsNone(store.get(SYNC_NS, 'tv:31911:1'))
            grp_after = store.get('groups:' + active['generation'], 'tv:31911:1')
            by_ep_after = {r['episode']: r for r in grp_after['rows']}
            self.assertEqual(by_ep_after[2]['inventory_state'], 'owned')
            self.assertIsNone(by_ep_after[2].get('storage_state'))

    def test_timeout_after_max_attempts_notifies_once(self):
        store = _make_store()
        cfg = validate_config({
            'enabled': True, 'notify_new_gaps': True,
            'storage_verify_enabled': True, 'storage_sync_mode': 'webhook',
            'sync_webhook_url': 'http://127.0.0.1:9999/hook',
        })
        ctx = {'instance': 'MediaGaps', 'scope_id': 's1', 'policy_revision': 1, 'scope_revision': 1, 'ignore_revision': 1}
        with store.transaction() as tx:
            tx.put('state', 'context', ctx)
            tx.put('state', 'active', {
                'generation': 'g1', 'inventory_generation': 'g1', 'catalog_revision': 0,
                'coverage': 'complete', 'metadata_complete': True,
                'server': {'id': 'srv1', 'version': '4.9.1.0'},
                'libraries': [{'id': 'lib1', 'name': 'TV', 'type': 'tvshows'}],
            })
            tx.put('groups:g1', 'tv:10:1', {
                'key': 'tv:10:1', 'title': '测试剧', 'historical': False, 'season': 1,
                'rows': [{
                    'key': 'themoviedb:tv:10:1:2', 'media_source': 'themoviedb', 'media_type': 'tv',
                    'media_id': '10', 'season': 1, 'episode': 2, 'title': '测试剧',
                    'eligibility': 'eligible', 'inventory_state': 'unverified',
                    'storage_state': 'present', 'diagnostic_codes': ['STORAGE_PRESENT_PENDING_SYNC'],
                    'storage_evidence': {'storage': 'u115', 'path': '/影视/a.mkv', 'sync_status': 'pending'},
                }],
            })
            tx.put(SYNC_NS, 'tv:10:1', {
                'group_key': 'tv:10:1', 'unit_keys': ['themoviedb:tv:10:1:2'], 'unit_count': 1,
                'mode': 'webhook', 'state': 'synced_waiting_emby', 'attempts': 3, 'max_attempts': 3,
                'next_recheck_at': '2020-01-01T00:00:00+00:00',
            })
        emby_adapter = FakeEmbyRead([], target_items_override=[])
        tr = TargetRefresh(store, lambda: emby_adapter, ctx, config=cfg)
        sync_svc = StorageSyncService(store, cfg)
        sent = []
        notifier = GapNotifier(store, cfg, send_fn=lambda t, b: sent.append((t, b)))
        res = sync_svc.process_due_rechecks(tr, notifier=notifier)
        self.assertEqual(res['timed_out'], 1)
        self.assertEqual(len(sent), 1)
        self.assertIn('同步入库超时提醒', sent[0][0])
        grp = store.get('groups:g1', 'tv:10:1')
        self.assertEqual(grp['rows'][0]['diagnostic_codes'], ['STORAGE_SYNC_TIMEOUT'])
        self.assertEqual(store.get(SYNC_NS, 'tv:10:1')['state'], 'timeout')

    def test_partial_coverage_unverified_rows_still_verify_and_sync_without_false_missing(self):
        store = _make_store()
        with tempfile.TemporaryDirectory() as tmp:
            strm_root = Path(tmp) / '影视'
            strm_root.mkdir()
            cfg = validate_config({
                'enabled': True, 'storage_verify_enabled': True, 'storage_auto_sync': True,
                'storage_sync_mode': 'local_strm', 'strm_cloud_prefix': '/影视',
                'strm_local_root': str(strm_root),
                'strm_url_template': 'http://192.168.0.66:9527/d/{pickcode}.{ext}?/{name}',
                'sync_emby_refresh': True,
            })
            ctx = {'instance': 'MediaGaps', 'scope_id': 's1', 'policy_revision': 1, 'scope_revision': 1, 'ignore_revision': 1}
            with store.transaction() as tx:
                tx.put('state', 'context', ctx)
                tx.put('state', 'active', {
                    'generation': 'g_partial', 'inventory_generation': 'g_partial', 'catalog_revision': 0,
                    'coverage': 'partial', 'code': 'TARGET_RECHECK_NOT_VERIFIED', 'negative_evidence': None,
                    'metadata_complete': True, 'server': {'id': 'srv1', 'version': '4.9.1.0'},
                    'libraries': [{'id': 'lib1', 'name': 'TV', 'type': 'tvshows'}],
                })
                tx.put('groups:g_partial', 'tv:1407:8', {
                    'key': 'tv:1407:8', 'title': '国土安全', 'historical': False, 'season': 8,
                    'rows': [
                        {'key': 'themoviedb:tv:1407:8:1', 'media_source': 'themoviedb', 'media_type': 'tv',
                         'media_id': '1407', 'season': 8, 'episode': 1, 'title': '国土安全',
                         'eligibility': 'eligible', 'inventory_state': 'owned', 'diagnostic_codes': []},
                        {'key': 'themoviedb:tv:1407:8:3', 'media_source': 'themoviedb', 'media_type': 'tv',
                         'media_id': '1407', 'season': 8, 'episode': 3, 'title': '国土安全',
                         'eligibility': 'eligible', 'inventory_state': 'unverified',
                         'diagnostic_codes': ['COVERAGE_INCOMPLETE', 'TARGET_RECHECK_REQUIRED']},
                        {'key': 'themoviedb:tv:1407:8:4', 'media_source': 'themoviedb', 'media_type': 'tv',
                         'media_id': '1407', 'season': 8, 'episode': 4, 'title': '国土安全',
                         'eligibility': 'eligible', 'inventory_state': 'unverified',
                         'diagnostic_codes': ['COVERAGE_INCOMPLETE', 'TARGET_RECHECK_REQUIRED']},
                    ],
                })
            tree = {
                '/影视/电视剧/欧美剧/国土安全 (2011)/Season 08': [
                    {'storage': 'u115', 'fileid': '9103', 'parent_fileid': '8108',
                     'name': '国土安全 - S08E03.mkv',
                     'path': '/影视/电视剧/欧美剧/国土安全 (2011)/Season 08/国土安全 - S08E03.mkv',
                     'type': 'file', 'size': 900_000_000, 'extension': 'mkv', 'pickcode': 'pc1407e3'},
                ],
            }
            storage_reader = FakeStorageReader(tree=tree)
            transfer_reader = FakeTransferReader({
                '1407': [{'dest': '/影视/电视剧/欧美剧/国土安全 (2011)/Season 08/国土安全 - S08E03.mkv', 'dest_storage': 'u115'}],
            })
            verifier = StorageVerifier(store, cfg, transfer_reader=transfer_reader, storage_reader=storage_reader)
            emby_refresh = FakeEmbyRefresh()
            sync_svc = StorageSyncService(store, cfg, emby_refresh_factory=lambda: emby_refresh,
                                          storage_reader_factory=lambda: storage_reader)
            emby_adapter = FakeEmbyRead([], target_items_override=[])
            tr = TargetRefresh(store, lambda: emby_adapter, ctx, storage_verifier=verifier,
                               storage_sync=sync_svc, config=cfg)

            res = tr.refresh_group('tv:1407:8', verify_storage=True, force_sync=True)
            self.assertEqual(res['status'], 'STORAGE_SYNCED')
            self.assertEqual(res['storage_found'], 1)
            self.assertEqual(res['storage_synced'], 1)

            grp = store.get('groups:g_partial', 'tv:1407:8')
            by_ep = {r['episode']: r for r in grp['rows']}
            self.assertEqual(by_ep[3]['storage_state'], 'present')
            self.assertEqual(by_ep[3]['diagnostic_codes'], ['STORAGE_PRESENT_PENDING_SYNC'])
            # Absent episode on partial report must keep its original unverified state & diagnostics
            self.assertEqual(by_ep[4]['inventory_state'], 'unverified')
            self.assertIsNone(by_ep[4].get('storage_state'))
            self.assertEqual(by_ep[4]['diagnostic_codes'], ['COVERAGE_INCOMPLETE', 'TARGET_RECHECK_REQUIRED'])

    def test_resolve_storage_aliases_matches_v33_instance_ids(self):
        import sys
        from unittest import mock
        from mediagaps.adapters.host import resolve_storage_aliases

        fake_storages = [
            SimpleNamespace(id='storage-8e3066cec5195687be28fc5f90bb2cbe', type='u115'),
            SimpleNamespace(id='storage-second-u115', type='u115'),
            SimpleNamespace(id='local', type='local'),
        ]

        class FakeStorageHelper:
            def get_storagies(self):
                return fake_storages

            def get_storage(self, ref):
                for s in fake_storages:
                    if s.id == ref:
                        return s
                for s in fake_storages:
                    if s.type == ref:
                        return s
                return None

            def is_same_storage(self, left, right):
                a = self.get_storage(left)
                b = self.get_storage(right)
                return bool(a and b and a.id == b.id)

        fake_mod = SimpleNamespace(StorageHelper=FakeStorageHelper)
        with mock.patch.dict(sys.modules, {'app.application.storage': fake_mod}):
            aliases = resolve_storage_aliases('u115')
            self.assertIn('u115', aliases)
            self.assertIn('storage-8e3066cec5195687be28fc5f90bb2cbe', aliases)
            self.assertNotIn('storage-second-u115', aliases)

            aliases_inst = resolve_storage_aliases('storage-8e3066cec5195687be28fc5f90bb2cbe')
            self.assertEqual(aliases_inst, {'u115', 'storage-8e3066cec5195687be28fc5f90bb2cbe'})


if __name__ == '__main__':
    unittest.main()
