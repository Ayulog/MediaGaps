import hashlib
import inspect
import re
from pathlib import Path
from urllib.parse import urlencode
from ..domain.models import DomainError
from ..services.ledger import utcnow


ITEM_FIELDS = ('Id', 'Type', 'Name', 'ProductionYear', 'ProviderIds', 'SeriesId',
               'ParentIndexNumber', 'IndexNumber', 'IndexNumberEnd', 'IsFolder', 'LocationType', 'IsVirtualItem')


def host_fingerprint():
    """Informational hash of key host modules; never blocks newer MP V3 versions."""
    try:
        import app
        root = Path(app.__file__).parent
    except Exception:
        return 'runtime-contract'
    names = ['sdk/plugin/base.py', 'api/dependencies/auth.py', 'sdk/queries.py',
             'chain/subscribe/create.py', 'modules/emby/emby.py', 'sdk/database.py']
    result = hashlib.sha256()
    found = 0
    for name in names:
        path = root / name
        if path.is_file():
            found += 1
            result.update(name.encode())
            result.update(path.read_bytes())
    return result.hexdigest() if found else 'runtime-contract'


def _accepts_kwargs(fn, required):
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    params = sig.parameters
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return True
    return all(name in params for name in required)


def runtime_contract_check():
    """Verify MoviePilot V3 capabilities via live runtime contracts instead of file hashes."""
    caps = {}

    def ok(name, reason='运行时接口合同校验通过'):
        caps[name] = {'status': 'verified', 'reason': reason}

    def fail(name, reason):
        caps[name] = {'status': 'unverified', 'reason': reason}

    # Emby media server services
    try:
        from app.sdk.services import MediaServerHelper
        if callable(getattr(MediaServerHelper, 'get_services', None)):
            for name in ('read_inventory', 'poll_changes', 'target_recheck'):
                ok(name)
        else:
            for name in ('read_inventory', 'poll_changes', 'target_recheck'):
                fail(name, 'MediaServerHelper.get_services 不可用')
    except Exception as exc:
        for name in ('read_inventory', 'poll_changes', 'target_recheck'):
            fail(name, f'媒体服务器接口不可用（{type(exc).__name__}）')

    # TMDB metadata chain
    try:
        from app.chain.tmdb import TmdbChain
        if callable(getattr(TmdbChain, 'tmdb_info', None)) and callable(getattr(TmdbChain, 'tmdb_collection', None)):
            ok('metadata_collection')
            ok('metadata_season')
        else:
            fail('metadata_collection', 'TmdbChain 元数据方法缺失')
            fail('metadata_season', 'TmdbChain 元数据方法缺失')
    except Exception as exc:
        fail('metadata_collection', f'TmdbChain 不可用（{type(exc).__name__}）')
        fail('metadata_season', f'TmdbChain 不可用（{type(exc).__name__}）')

    # Subscriptions read SDK
    try:
        from app.sdk import queries
        if callable(getattr(queries, 'list_subscriptions', None)):
            ok('read_subscriptions')
        else:
            fail('read_subscriptions', 'app.sdk.queries.list_subscriptions 不可用')
    except Exception as exc:
        fail('read_subscriptions', f'订阅查询 SDK 不可用（{type(exc).__name__}）')

    # Superuser authorization dependency
    try:
        from app.api.dependencies.auth import get_current_active_superuser
        if callable(get_current_active_superuser):
            ok('authorization')
        else:
            fail('authorization', '超级用户鉴权依赖不可用')
    except Exception as exc:
        fail('authorization', f'鉴权依赖不可用（{type(exc).__name__}）')

    # Plugin isolated database
    try:
        from app.sdk.plugin import _PluginBase
        if callable(getattr(_PluginBase, 'get_database', None)):
            ok('plugin_storage')
        else:
            ok('plugin_storage', '插件基类已加载')
    except Exception as exc:
        fail('plugin_storage', f'插件存储接口不可用（{type(exc).__name__}）')

    # Subscription creation contract
    create_caps = ('create_movie_gap', 'create_season_gap', 'follow_season',
                   'upgrade_movie', 'upgrade_season', 'upgrade_follow_season', 'best_version_full')
    try:
        from app.chain.subscribe import SubscribeChain
        add_fn = getattr(SubscribeChain, 'add', None)
        if callable(add_fn) and _accepts_kwargs(add_fn, ('title', 'year', 'mtype', 'season', 'best_version', 'username')):
            for name in create_caps:
                ok(name, 'SubscribeChain.add 合同匹配')
        else:
            for name in create_caps:
                fail(name, 'SubscribeChain.add 参数签名不匹配')
    except Exception as exc:
        for name in create_caps:
            fail(name, f'SubscribeChain 不可用（{type(exc).__name__}）')

    # Notification capability
    try:
        from app.schemas.types import NotificationType
        if hasattr(NotificationType, 'Plugin'):
            ok('notify', 'MoviePilot 插件消息通知可用')
        else:
            fail('notify', 'NotificationType.Plugin 不可用')
    except Exception as exc:
        fail('notify', f'消息通知类型不可用（{type(exc).__name__}）')

    # Storage verification capability (TransferHistory + StorageChain)
    try:
        from app.sdk import queries as _q
        from app.chain.storage import StorageChain
        if callable(getattr(_q, 'list_transfer_history', None)) and callable(getattr(StorageChain, 'list_files', None)):
            ok('storage_verify', 'TransferHistory 与 StorageChain 存储核验接口可用')
        else:
            fail('storage_verify', 'TransferHistory 或 StorageChain 接口缺失')
    except Exception as exc:
        fail('storage_verify', f'存储核验接口不可用（{type(exc).__name__}）')

    # Emby targeted refresh capability
    try:
        from app.sdk.services import MediaServerHelper
        if callable(getattr(MediaServerHelper, 'get_services', None)):
            ok('emby_refresh', 'Emby 媒体库局部刷新接口可用')
        else:
            fail('emby_refresh', 'MediaServerHelper.get_services 不可用')
    except Exception as exc:
        fail('emby_refresh', f'Emby 刷新接口不可用（{type(exc).__name__}）')

    caps['selected_only'] = {'status': 'unavailable', 'reason': '当前未发现范围与进度语义均正确的宿主选集合同'}
    caps['frozen_current'] = {'status': 'unavailable', 'reason': '冻结当前已播范围尚未实现'}
    return caps


def list_emby_servers():
    """Return all configured Emby media server descriptors from MoviePilot."""
    from app.sdk.services import MediaServerHelper
    services = MediaServerHelper().get_services() or {}
    rows = []
    for name, service in services.items():
        if getattr(service, 'type', None) == 'emby':
            rows.append({'name': getattr(service, 'name', None) or str(name), 'type': 'emby'})
    return sorted(rows, key=lambda row: row['name'])


class EmbyReadAdapter:
    def __init__(self, server_name='', excluded_library_ids=()):
        from app.sdk.services import MediaServerHelper
        services = MediaServerHelper().get_services() or {}
        emby_services = [service for service in services.values() if getattr(service, 'type', None) == 'emby']
        if not emby_services:
            raise DomainError('EMBY_REQUIRED', '未在 MoviePilot 中找到已启用的 Emby 媒体服务器')
        selected = None
        wanted = str(server_name or '').strip()
        if wanted:
            selected = next((s for s in emby_services if str(getattr(s, 'name', '')).strip() == wanted), None)
            if selected is None:
                raise DomainError('EMBY_SERVER_NOT_FOUND', f'未找到名为“{wanted}”的 Emby 服务器，请在设置中重新选择')
        elif len(emby_services) == 1:
            selected = emby_services[0]
        else:
            names = '、'.join(sorted(str(getattr(s, 'name', '')) for s in emby_services))
            raise DomainError('MULTIPLE_EMBY_SERVERS', f'检测到多台 Emby 服务器（{names}），请在设置中选择目标 Emby')
        self.client = selected.instance
        self.name = selected.name
        self.excluded_library_ids = {str(x) for x in (excluded_library_ids or ()) if str(x).strip()}

    def _get(self, endpoint, params=None):
        # Only internal callers choose from these read-only endpoint shapes.
        allowed = ('System/Info', 'Library/VirtualFolders', 'Items', 'Users')
        if endpoint not in allowed and not re.fullmatch(r'Items/[A-Za-z0-9_-]+/MediaSources', endpoint):
            raise DomainError('INVALID_READ_ENDPOINT')
        url = '[HOST]emby/' + endpoint + '?api_key=[APIKEY]'
        if params: url += '&' + urlencode(params)
        response = self.client.get_data(url)
        if response is None: raise DomainError('UPSTREAM_UNAVAILABLE')
        try:
            if response.status_code == 429: raise DomainError('RATE_LIMITED')
            if response.status_code != 200: raise DomainError('UPSTREAM_HTTP_' + str(response.status_code))
            return response.json()
        except ValueError: raise DomainError('UPSTREAM_INVALID_JSON')
        finally: response.close()

    def server(self):
        data = self._get('System/Info')
        if not isinstance(data, dict) or not data.get('Id'): raise DomainError('SERVER_ID_UNVERIFIED')
        return {'id': str(data['Id']), 'version': str(data.get('Version', 'unknown')), 'name': self.name}

    def access_scope(self):
        """Strict Emby owner/administrator verification; non-admin scopes are rejected."""
        users = self._get('Users')
        if not isinstance(users, list): raise DomainError('EMBY_SCOPE_UNVERIFIED')
        user = next((u for u in users if str(u.get('Id')) == str(self.client.user)), None)
        policy = user.get('Policy', {}) if user else {}
        if (policy.get('IsAdministrator') is not True or policy.get('EnableAllFolders') is not True
                or policy.get('IsDisabled') is not False or policy.get('BlockedTags')
                or policy.get('AllowedTags') or policy.get('ExcludedSubFolders')
                or policy.get('MaxParentalRating') is not None):
            raise DomainError('EMBY_SCOPE_UNVERIFIED', '仅支持 Emby 管理员/所有者账号扫描全库')
        return {'user_hash': hashlib.sha256(str(user['Id']).encode()).hexdigest(),
                'administrator': True, 'all_folders': True, 'disabled': False}

    def all_libraries(self):
        data = self._get('Library/VirtualFolders')
        if not isinstance(data, list): raise DomainError('LIBRARY_LIST_UNVERIFIED')
        rows = []
        for entry in data:
            if entry.get('CollectionType') in (None, '', 'movies', 'tvshows', 'mixed'):
                if not entry.get('ItemId'): raise DomainError('LIBRARY_ID_UNVERIFIED')
                rows.append({'id': str(entry['ItemId']), 'name': str(entry.get('Name', '')), 'type': entry.get('CollectionType') or 'mixed'})
        return sorted(rows, key=lambda r: r['id'])

    def libraries(self):
        excluded = getattr(self, 'excluded_library_ids', set()) or set()
        return [row for row in self.all_libraries() if row['id'] not in excluded]

    def _sanitize(self, data, server_id, library_id=None):
        if not isinstance(data, dict) or not isinstance(data.get('Items'), list):
            raise DomainError('UPSTREAM_INVALID_PAGE')
        sanitized = []
        for item in data['Items']:
            value = {k: item[k] for k in ITEM_FIELDS if k in item}
            value.update(server_id=server_id, library_ids=[library_id] if library_id else [], observed_at=utcnow())
            sanitized.append(value)
        return sanitized

    def page(self, server_id, library_id, offset, count=200, scoped=False):
        params = {'ParentId': library_id, 'Recursive': 'true',
            'IncludeItemTypes': 'Movie,Series,Episode', 'Fields': 'ProviderIds',
            'StartIndex': offset, 'Limit': count, 'SortBy': 'SortName,Id', 'SortOrder': 'Ascending',
            'EnableTotalRecordCount': 'true', 'EnableImages': 'false', 'EnableUserData': 'false',
            'GroupItemsIntoCollections': 'false'}
        data = self._get('Items', params)
        return {'Items': self._sanitize(data, server_id, library_id), 'TotalRecordCount': data.get('TotalRecordCount')}

    def changed_page(self, server_id, library_id, offset, count=200, since=None):
        if not since:
            raise DomainError('POLL_WATERMARK_REQUIRED')
        params = {'ParentId': library_id, 'Recursive': 'true',
            'IncludeItemTypes': 'Movie,Series,Episode', 'Fields': 'ProviderIds',
            'StartIndex': offset, 'Limit': count, 'SortBy': 'DateLastSaved,Id', 'SortOrder': 'Ascending',
            'MinDateLastSaved': since, 'EnableTotalRecordCount': 'true',
            'EnableImages': 'false', 'EnableUserData': 'false', 'GroupItemsIntoCollections': 'false'}
        data = self._get('Items', params)
        return {'Items': self._sanitize(data, server_id, library_id), 'TotalRecordCount': data.get('TotalRecordCount')}

    def media_sources(self, item_id):
        """Read versions only on explicit user expansion; never return paths."""
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', str(item_id)):
            raise DomainError('INVALID_TARGET')
        data = self._get(f'Items/{item_id}/MediaSources')
        if not isinstance(data, list):
            raise DomainError('UPSTREAM_INVALID_PAGE')
        result = []
        for source in data:
            if not isinstance(source, dict):
                continue
            result.append({key: source.get(key) for key in
                           ('Id', 'Name', 'Container', 'VideoCodec', 'AudioCodec', 'Width', 'Height', 'Bitrate', 'Size')
                           if source.get(key) is not None})
        return result

    @staticmethod
    def _matches_tmdb(item, media_id):
        """Return True if sanitized item's ProviderIds carries matching TMDB ID."""
        pids = item.get('ProviderIds')
        if not isinstance(pids, dict):
            return False
        wanted = str(media_id)
        for key, value in pids.items():
            if value is not None and str(key).strip().lower() in ('tmdb', 'themoviedb') and str(value).strip() == wanted:
                return True
        return False

    def _paged_items(self, server_id, params, *, library_id=None, page_size=500, max_pages=20, expect_tmdb=None):
        """Read all pages from Emby Items under a bounded page limit, failing if truncated or unfiltered."""
        rows = []
        offset = 0
        total = 0
        for _ in range(max_pages):
            query = dict(params, StartIndex=offset, Limit=page_size, EnableTotalRecordCount='true')
            data = self._get('Items', query)
            if not isinstance(data, dict) or not isinstance(data.get('Items'), list):
                raise DomainError('UPSTREAM_INVALID_PAGE')
            batch = self._sanitize(data, server_id, library_id)
            total = int(data.get('TotalRecordCount') or 0)
            if expect_tmdb is not None and total > len(batch) and any(not self._matches_tmdb(it, expect_tmdb) for it in batch):
                raise DomainError('TARGET_READ_INCOMPLETE', 'Emby 未按 TMDB 标识过滤目标条目，请执行全库复查')
            rows.extend(batch)
            offset += len(batch)
            if not batch or offset >= total or len(batch) < page_size:
                break
        if offset < total:
            raise DomainError('TARGET_READ_INCOMPLETE', 'Emby 目标条目数量超出单次复核上限，请执行全库复查')
        return rows

    def _provider_target_items(self, server_id, item_type, media_id):
        """Query Movie or Series items by TMDB provider ID, respecting excluded_library_ids when configured."""
        params = {
            'Recursive': 'true', 'IncludeItemTypes': item_type, 'Fields': 'ProviderIds',
            'AnyProviderIdEquals': f'Tmdb.{media_id},tmdb.{media_id}',
            'EnableImages': 'false', 'EnableUserData': 'false', 'GroupItemsIntoCollections': 'false',
        }
        excluded = getattr(self, 'excluded_library_ids', None) or ()
        if not excluded:
            items = self._paged_items(server_id, params, page_size=500, max_pages=10, expect_tmdb=media_id)
            return [it for it in items if self._matches_tmdb(it, media_id)]
        allowed_types = (None, '', 'movies', 'mixed') if item_type == 'Movie' else (None, '', 'tvshows', 'mixed')
        by_id = {}
        for lib in self.libraries():
            if lib.get('type') not in allowed_types:
                continue
            for item in self._paged_items(
                server_id,
                dict(params, ParentId=lib['id']),
                library_id=lib['id'],
                page_size=500,
                max_pages=10,
                expect_tmdb=media_id,
            ):
                iid = str(item.get('Id') or '')
                if not iid:
                    continue
                prev = by_id.get(iid)
                if prev:
                    item = dict(
                        item,
                        library_ids=sorted(set(prev.get('library_ids') or []) | set(item.get('library_ids') or [])),
                    )
                by_id[iid] = item
        return [it for it in by_id.values() if self._matches_tmdb(it, media_id)]

    def items_by_ids(self, server_id, item_ids, library_id=None):
        """Read specific Emby items by ID using the whitelisted Items endpoint."""
        clean_ids = [str(i).strip() for i in (item_ids or ()) if re.fullmatch(r'[A-Za-z0-9_-]{1,64}', str(i or '').strip())]
        if not clean_ids:
            return []
        params = {
            'Ids': ','.join(clean_ids[:50]), 'Fields': 'ProviderIds',
            'EnableImages': 'false', 'EnableUserData': 'false', 'GroupItemsIntoCollections': 'false',
        }
        data = self._get('Items', params)
        return self._sanitize(data, server_id, library_id)

    def target_items(self, server_id, target, series_ids=()):
        """Fresh read for one target; positive evidence only, never absence proof."""
        media_type = target.get('media_type')
        media_id = str(target.get('media_id') or '').strip()
        if not media_id:
            raise DomainError('INVALID_TARGET')
        if media_type == 'movie':
            return self._provider_target_items(server_id, 'Movie', media_id)
        if media_type != 'tv':
            raise DomainError('INVALID_TARGET')
        known_series = sorted({str(sid).strip() for sid in (series_ids or ()) if str(sid or '').strip()})
        try:
            # Always also check for newly added Series copies by TMDB ID, falling back if known series exist.
            found_series = self._provider_target_items(server_id, 'Series', media_id)
        except DomainError:
            if not known_series:
                raise
            try:
                found_series = [it for it in self.items_by_ids(server_id, known_series)
                                if it.get('Type') == 'Series']
            except DomainError:
                found_series = []
        found_ids = {str(row['Id']) for row in found_series if row.get('Id')}
        resolved_series = sorted(set(known_series) | found_ids)
        if not resolved_series:
            return []
        rows = list(found_series)
        seen = set(found_ids)
        ep_base_params = {
            'Recursive': 'true', 'IncludeItemTypes': 'Episode', 'Fields': 'ProviderIds',
            'EnableImages': 'false', 'EnableUserData': 'false', 'GroupItemsIntoCollections': 'false',
        }
        for series_id in resolved_series:
            try:
                episodes = self._paged_items(
                    server_id,
                    dict(ep_base_params, ParentId=series_id),
                    page_size=500,
                    max_pages=20,
                )
            except DomainError as exc:
                if exc.code == 'UPSTREAM_HTTP_404' and series_id not in found_ids:
                    continue
                raise
            for item in episodes:
                if item.get('SeriesId') is not None and str(item['SeriesId']) != str(series_id):
                    continue
                if not item.get('SeriesId'):
                    item['SeriesId'] = str(series_id)
                if item['Id'] not in seen:
                    seen.add(item['Id'])
                    rows.append(item)
        return rows


class MetadataReadAdapter:
    def __init__(self):
        from app.chain.tmdb import TmdbChain
        self.chain = TmdbChain()
        self._episode_group_stubs = {}

    @staticmethod
    def _normalize_group_stubs(raw_eg):
        items = raw_eg.get('results') if isinstance(raw_eg, dict) else raw_eg
        if not isinstance(items, list):
            return []
        stubs = []
        for grp in items:
            gid = grp.get('id') if isinstance(grp, dict) else getattr(grp, 'id', None)
            if not gid:
                continue
            name = grp.get('name') if isinstance(grp, dict) else getattr(grp, 'name', '')
            gtype = grp.get('type') if isinstance(grp, dict) else getattr(grp, 'type', None)
            stubs.append({'id': str(gid), 'name': str(name or ''), 'type': gtype})
        return stubs

    def convert_identity(self, source, media_id, media_type):
        """Use the host's audited identity projection; never guess by title."""
        from app.chain.media import MediaChain
        from app.schemas.types import MediaSource, MediaType
        sources = {'imdb': MediaSource.IMDb, 'tvdb': MediaSource.TVDB}
        if source not in sources:
            raise DomainError('IDENTITY_CONVERSION_UNSUPPORTED')
        mtype = MediaType.MOVIE if media_type == 'movie' else MediaType.TV
        data = MediaChain().convert_media_identity(
            target_source=MediaSource.TMDB, media_source=sources[source],
            media_id=str(media_id), mtype=mtype)
        if not isinstance(data, dict) or not data.get('id'):
            raise DomainError('IDENTITY_CONVERSION_FAILED')
        return {'id': str(data['id']), 'title': data.get('title') or data.get('name') or '',
                'year': data.get('year') or (str(data.get('release_date') or '')[:4] or None),
                'release_date': data.get('release_date') or data.get('first_air_date')}

    def title(self, media_type, media_id, season=None):
        from app.schemas.types import MediaType
        raw = self.chain.tmdb_info(tmdbid=int(media_id), mtype=MediaType.MOVIE if media_type == 'movie' else MediaType.TV, season=season)
        if not isinstance(raw, dict) or not raw.get('id'): raise DomainError('METADATA_PENDING')
        # Drop all unrelated upstream payloads immediately.
        fields = ('id', 'title', 'name', 'original_title', 'original_name', 'release_date',
                  'first_air_date', 'poster_path', 'belongs_to_collection', 'seasons',
                  'episodes', 'vote_average', 'vote_count')
        out = {k: raw[k] for k in fields if k in raw}
        if media_type == 'tv' and season is None and 'episode_groups' in raw:
            stubs = self._normalize_group_stubs(raw.get('episode_groups'))
            self._episode_group_stubs[str(media_id)] = stubs
            if stubs:
                out['episode_groups'] = stubs
        return out

    def episode_groups(self, media_id):
        """Read TMDB TV episode groups via TmdbChain (tmdb_group_seasons + tmdb_episodes or direct groups)."""
        groups_fn = getattr(self.chain, 'tmdb_episode_groups', None) or getattr(self.chain, 'episode_groups', None)
        if callable(groups_fn):
            raw_groups = groups_fn(int(media_id))
            if not isinstance(raw_groups, list):
                return []
            normalized = []
            for grp in raw_groups:
                if not isinstance(grp, dict) or not grp.get('id'):
                    continue
                groups_list = grp.get('groups')
                if not isinstance(groups_list, list):
                    detail_fn = getattr(self.chain, 'tmdb_episode_group_detail', None) or getattr(self.chain, 'episode_group_detail', None)
                    if callable(detail_fn):
                        detail = detail_fn(str(grp['id']))
                        if isinstance(detail, dict):
                            groups_list = detail.get('groups')
                if not isinstance(groups_list, list):
                    continue
                seasons_map = {}
                for order_idx, bucket in enumerate(groups_list, start=1):
                    if not isinstance(bucket, dict):
                        continue
                    s_num = bucket.get('order')
                    if type(s_num) is not int or s_num < 1:
                        s_num = order_idx
                    eps = []
                    for ep_idx, ep in enumerate(bucket.get('episodes') or (), start=1):
                        if not isinstance(ep, dict):
                            continue
                        ep_no = ep.get('order')
                        if type(ep_no) is int and ep_no >= 0:
                            ep_num = ep_no + 1 if any(e.get('order') == 0 for e in (bucket.get('episodes') or ()) if isinstance(e, dict)) else ep_no
                        else:
                            ep_num = ep.get('episode_number') if type(ep.get('episode_number')) is int and ep.get('episode_number') >= 1 else ep_idx
                        eps.append({
                            'episode_number': ep_num,
                            'name': ep.get('name') or '',
                            'air_date': ep.get('air_date'),
                        })
                    if eps:
                        seasons_map[s_num] = eps
                if seasons_map:
                    normalized.append({
                        'id': str(grp['id']),
                        'name': str(grp.get('name') or ''),
                        'type': grp.get('type'),
                        'seasons': seasons_map,
                    })
            return normalized

        # Native MoviePilot V3 TmdbChain contract: tmdb_info['episode_groups'] + tmdb_group_seasons + tmdb_episodes
        group_seasons_fn = getattr(self.chain, 'tmdb_group_seasons', None)
        episodes_fn = getattr(self.chain, 'tmdb_episodes', None)
        if not callable(group_seasons_fn) or not callable(episodes_fn):
            return []
        mid_str = str(media_id)
        stubs = self._episode_group_stubs.get(mid_str)
        if stubs is None:
            from app.schemas.types import MediaType
            raw_info = self.chain.tmdb_info(tmdbid=int(media_id), mtype=MediaType.TV, season=None)
            stubs = self._normalize_group_stubs((raw_info or {}).get('episode_groups')) if isinstance(raw_info, dict) else []
            self._episode_group_stubs[mid_str] = stubs
        if not stubs:
            return []
        normalized = []
        for stub in stubs[:20]:
            gid = stub['id']
            raw_seasons = group_seasons_fn(group_id=gid) or []
            if not raw_seasons or len(raw_seasons) > 50:
                continue
            seasons_map = {}
            for s_idx, sea in enumerate(raw_seasons, start=1):
                s_num = sea.get('season_number') if isinstance(sea, dict) else getattr(sea, 'season_number', None)
                ep_count = sea.get('episode_count') if isinstance(sea, dict) else getattr(sea, 'episode_count', None)
                if type(s_num) is not int or s_num < 1:
                    s_num = s_idx
                if ep_count is not None and ep_count <= 0:
                    continue
                raw_eps = episodes_fn(tmdbid=int(media_id), season=s_num, episode_group=gid) or []
                parsed_eps = []
                for ep in raw_eps:
                    ep_no = ep.get('episode_number') if isinstance(ep, dict) else getattr(ep, 'episode_number', None)
                    ep_order = ep.get('order') if isinstance(ep, dict) else getattr(ep, 'order', None)
                    ep_name = ep.get('name') if isinstance(ep, dict) else getattr(ep, 'name', '')
                    ep_air = ep.get('air_date') if isinstance(ep, dict) else getattr(ep, 'air_date', None)
                    parsed_eps.append((ep_no, ep_order, str(ep_name or ''), ep_air))
                if not parsed_eps:
                    continue
                orders = [o for _, o, _, _ in parsed_eps if type(o) is int and o >= 0]
                ep_nos = [n for n, _, _, _ in parsed_eps if type(n) is int and n >= 1]
                use_order = len(orders) == len(parsed_eps) and len(set(orders)) == len(parsed_eps)
                zero_based_order = use_order and any(o == 0 for o in orders)
                use_ep_no = (
                    not use_order
                    and len(ep_nos) == len(parsed_eps)
                    and len(set(ep_nos)) == len(parsed_eps)
                    and min(ep_nos) == 1
                )
                eps = []
                for ep_idx, (ep_no, ep_order, ep_name, ep_air) in enumerate(parsed_eps, start=1):
                    if use_order:
                        final_no = ep_order + 1 if zero_based_order else ep_order
                    elif use_ep_no:
                        final_no = ep_no
                    else:
                        final_no = ep_idx
                    eps.append({
                        'episode_number': final_no,
                        'name': ep_name,
                        'air_date': ep_air,
                    })
                if eps:
                    seasons_map[s_num] = eps
            if seasons_map:
                normalized.append({
                    'id': gid,
                    'name': stub['name'],
                    'type': stub.get('type'),
                    'seasons': seasons_map,
                })
        return normalized

    def collection(self, collection_id):
        rows = self.chain.tmdb_collection(int(collection_id))
        if not rows: raise DomainError('METADATA_PENDING')
        result = []
        for row in rows:
            media_id = getattr(row, 'media_id', None) or getattr(row, 'tmdb_id', None)
            if not media_id: raise DomainError('METADATA_PENDING')
            tmdb_info = getattr(row, 'tmdb_info', None) or {}
            result.append({
                'id': str(media_id),
                'title': getattr(row, 'title', '') or '',
                'original_title': tmdb_info.get('original_title') or getattr(row, 'original_title', None) or getattr(row, 'en_title', None),
                'vote_average': tmdb_info.get('vote_average', getattr(row, 'vote_average', None)),
                'vote_count': tmdb_info.get('vote_count', getattr(row, 'vote_count', None)),
                'date': getattr(row, 'release_date', None),
                'year': getattr(row, 'year', None),
                'poster': tmdb_info.get('poster_path') or getattr(row, 'poster_path', None),
            })
        return result


class SubscriptionReadAdapter:
    @staticmethod
    def _row_dict(row, keys):
        d = {k: getattr(row, k, None) for k in keys}
        ms = d.get('media_source')
        if ms is not None and hasattr(ms, 'value'):
            d['media_source'] = ms.value
        st = d.get('state')
        if st in ('N', 'R'):
            d['state'] = '订阅中'
        elif st == 'S':
            d['state'] = '已暂停'
        return d

    def matching(self, target):
        from app.sdk import queries
        filters = {'media_source': target['media_source'], 'media_id': target['media_id']}
        rows, page = [], 1
        keys = ('id', 'media_source', 'media_id', 'type', 'season', 'username', 'best_version', 'best_version_full', 'state', 'start_episode', 'total_episode', 'episode_group', 'date')
        while True:
            result = queries.list_subscriptions(filters=filters, page={'page': page, 'count': 200})
            for row in result.items:
                expected_type = '电影' if target['media_type'] == 'movie' else '电视剧'
                if row.type == expected_type and (target['media_type'] == 'movie' or row.season == target['season']):
                    rows.append(self._row_dict(row, keys))
            if not result.has_next: return rows
            page += 1
            if page > 100: raise DomainError('SUBSCRIPTION_READ_INCOMPLETE')

    def list_all(self):
        """Read-only active snapshot used for subscription coverage."""
        from app.sdk import queries
        rows, page = [], 1
        keys = ('id', 'media_source', 'media_id', 'type', 'season', 'username', 'best_version', 'best_version_full', 'state', 'start_episode', 'total_episode', 'episode_group', 'date')
        while True:
            result = queries.list_subscriptions(page={'page': page, 'count': 200})
            for row in result.items:
                rows.append(self._row_dict(row, keys))
            if not result.has_next: return rows
            page += 1
            if page > 100: raise DomainError('SUBSCRIPTION_READ_INCOMPLETE')


class SubscriptionCreateAdapter:
    """No update/delete/search/download interface exists on this adapter."""
    ALLOWED = {'title', 'year', 'media_source', 'media_id', 'season', 'episode_group', 'best_version', 'best_version_full'}

    def create_quick(self, options, media_type, username):
        if set(options) - self.ALLOWED or options.get('best_version') not in (0, 1) or options.get('best_version_full') not in (0, 1):
            raise DomainError('HOST_CONTRACT_MISMATCH')
        from app.chain.subscribe import SubscribeChain
        from app.schemas.types import MediaType
        return SubscribeChain().add(**options, username=username, exist_ok=True,
            mtype=MediaType.MOVIE if media_type == 'movie' else MediaType.TV)


def _normalize_storage_item(item, default_storage=''):
    """Convert a MoviePilot FileItem or dict into a plain dict with safe primitive fields."""
    if item is None:
        return None
    if isinstance(item, dict):
        get = item.get
    else:
        get = lambda k, d=None: getattr(item, k, d)
    path_val = str(get('path') or '').replace('\\', '/')
    name_val = str(get('name') or '')
    if not name_val and path_val:
        name_val = path_val.rstrip('/').rsplit('/', 1)[-1]
    ext_val = get('extension')
    if ext_val is None and '.' in name_val and get('type') != 'dir':
        ext_val = name_val.rsplit('.', 1)[-1]
    return {
        'storage': str(get('storage') or default_storage or ''),
        'fileid': str(get('fileid') or '') or None,
        'parent_fileid': str(get('parent_fileid') or '') or None,
        'name': name_val,
        'path': path_val,
        'type': str(get('type') or ('dir' if path_val.endswith('/') else 'file')),
        'size': get('size'),
        'extension': str(ext_val).lstrip('.').lower() if ext_val else None,
        'pickcode': str(get('pickcode') or '') or None,
        'modify_time': get('modify_time'),
    }


def resolve_storage_aliases(storage_type):
    """Return all MoviePilot storage identifiers matching storage_type (provider type + instance IDs)."""
    wanted = str(storage_type or '').strip()
    if not wanted:
        return set()
    aliases = {wanted}
    try:
        from app.application.storage import StorageHelper
        helper = StorageHelper()
        conf = helper.get_storage(wanted)
        if conf is not None:
            if getattr(conf, 'id', None):
                aliases.add(str(conf.id))
            if getattr(conf, 'type', None) and (wanted == conf.type or helper.is_same_storage(conf.type, conf.id)):
                aliases.add(str(conf.type))
        for s in (helper.get_storagies() or ()):
            sid = getattr(s, 'id', None)
            if sid and helper.is_same_storage(wanted, sid):
                aliases.add(str(sid))
    except Exception:
        pass
    return aliases


class TransferHistoryReadAdapter:
    """Read-only adapter over MoviePilot V3 TransferHistory snapshots."""

    def list_for_title(self, media_source, media_id, media_type=None, dest_storage=None, max_pages=20):
        from app.sdk import queries
        source = 'themoviedb' if str(media_source or '').lower() in ('tmdb', 'themoviedb') else str(media_source or 'themoviedb')
        filters = {'media_source': source, 'media_id': str(media_id), 'status': True}
        rows, page = [], 1
        expected_type = '电影' if media_type == 'movie' else ('电视剧' if media_type == 'tv' else None)
        allowed_storages = resolve_storage_aliases(dest_storage) if dest_storage else set()
        while page <= max_pages:
            result = queries.list_transfer_history(filters=filters, page={'page': page, 'count': 200})
            for row in result.items:
                if expected_type and getattr(row, 'type', None) and row.type != expected_type:
                    continue
                row_storage = str(getattr(row, 'dest_storage', None) or '')
                if allowed_storages and row_storage and row_storage not in allowed_storages:
                    continue
                dest_fi = getattr(row, 'dest_fileitem', None)
                rows.append({
                    'id': getattr(row, 'id', None),
                    'dest': str(getattr(row, 'dest', None) or '').replace('\\', '/'),
                    'dest_storage': row_storage,
                    'dest_fileitem': _normalize_storage_item(dest_fi, row_storage) if dest_fi else None,
                    'type': getattr(row, 'type', None),
                    'seasons': getattr(row, 'seasons', None),
                    'episodes': getattr(row, 'episodes', None),
                    'files': list(getattr(row, 'files', None) or ()),
                    'title': getattr(row, 'title', None),
                    'year': getattr(row, 'year', None),
                    'episode_group': getattr(row, 'episode_group', None),
                    'date': getattr(row, 'date', None),
                })
            if not result.has_next:
                break
            page += 1
        return rows


class CloudStorageReadAdapter:
    """Read-only adapter over MoviePilot StorageChain and DirectoryHelper."""

    def __init__(self):
        from app.chain.storage import StorageChain
        self.chain = StorageChain()

    def is_cooling_down(self, storage_type):
        """Best-effort check whether the target storage (e.g. u115) is in risk-control cooldown."""
        aliases = resolve_storage_aliases(storage_type)
        try:
            from app.core.module import ModuleManager
            for mod in (ModuleManager().get_running_modules('list_files') or ()):
                enum_fn = getattr(mod, '_existing_storage_instances', None)
                if callable(enum_fn):
                    for _, inst in enum_fn():
                        inst_storage = str(getattr(inst, 'storage', None) or '')
                        if inst_storage and aliases and inst_storage not in aliases:
                            continue
                        fn = getattr(inst, '_risk_cooldown_active', None)
                        if callable(fn) and fn():
                            return True
                storages = getattr(mod, '_storages', None) or getattr(mod, 'storages', None) or {}
                if isinstance(storages, dict):
                    for alias in aliases:
                        inst = storages.get(alias)
                        if inst is not None:
                            fn = getattr(inst, '_risk_cooldown_active', None)
                            if callable(fn) and fn():
                                return True
        except Exception:
            pass
        return False

    def media_extensions(self):
        try:
            exts = getattr(getattr(self.chain, 'runtime_config', None), 'media_extensions', None)
            if exts:
                return tuple(str(e).lower().lstrip('.') for e in exts if str(e).strip())
        except Exception:
            pass
        return ('mkv', 'mp4', 'ts', 'm2ts', 'iso', 'avi', 'mov', 'wmv', 'flv', 'rmvb', 'webm', 'strm')

    def library_roots(self, storage_type):
        """Return configured MoviePilot library root directories on target storage."""
        roots = []
        allowed_storages = resolve_storage_aliases(storage_type)
        try:
            from app.application.directory import DirectoryHelper
            dirs = DirectoryHelper().get_dirs() or []
            seen = set()
            for d in dirs:
                lib_storage = str(getattr(d, 'library_storage', None) or '')
                lib_path = str(getattr(d, 'library_path', None) or '').strip().replace('\\', '/')
                if not lib_path or (allowed_storages and lib_storage not in allowed_storages):
                    continue
                norm = '/' + lib_path.strip('/') if not lib_path.startswith('/') else (lib_path.rstrip('/') or '/')
                mtype = str(getattr(d, 'media_type', None) or '')
                key = (norm, mtype)
                if key in seen:
                    continue
                seen.add(key)
                roots.append({
                    'path': norm,
                    'media_type': 'movie' if mtype in ('电影', 'movie') else ('tv' if mtype in ('电视剧', 'tv') else 'all'),
                    'library_category_folder': bool(getattr(d, 'library_category_folder', True)),
                    'library_type_folder': bool(getattr(d, 'library_type_folder', False)),
                })
        except Exception:
            pass
        return roots

    def get_item_strict(self, storage_type, path):
        if self.is_cooling_down(storage_type):
            raise DomainError('STORAGE_RATE_LIMITED', f'存储 {storage_type} 当前处于风控冷却期')
        from pathlib import PurePosixPath
        clean = '/' + str(path).replace('\\', '/').strip('/') if str(path).strip() != '/' else '/'
        try:
            item = self.chain.get_file_item_strict(storage=storage_type, path=Path(PurePosixPath(clean).as_posix()))
        except Exception as exc:
            if type(exc).__name__ == 'StorageQueryError':
                raise DomainError('STORAGE_QUERY_FAILED', str(exc)) from exc
            raise DomainError('STORAGE_QUERY_FAILED', f'查询存储路径失败（{type(exc).__name__}）') from exc
        return _normalize_storage_item(item, storage_type) if item is not None else None

    def list_dir(self, storage_type, path, fileid=None):
        if self.is_cooling_down(storage_type):
            raise DomainError('STORAGE_RATE_LIMITED', f'存储 {storage_type} 当前处于风控冷却期')
        from app.schemas.file import FileItem
        clean = '/' + str(path).replace('\\', '/').strip('/') + '/' if str(path).strip() != '/' else '/'
        fi = FileItem(storage=storage_type, path=clean, type='dir', fileid=str(fileid) if fileid else None)
        try:
            entries = self.chain.list_files(fi, recursion=False)
        except Exception as exc:
            raise DomainError('STORAGE_QUERY_FAILED', f'列出存储目录失败（{type(exc).__name__}）') from exc
        if entries is None:
            raise DomainError('STORAGE_QUERY_FAILED', f'存储目录列表返回空回执：{clean}')
        return [_normalize_storage_item(e, storage_type) for e in entries if e is not None]

    def resolve_ancestors(self, storage_type, path, stop_prefix='/'):
        """Resolve directory chain from stop_prefix down to path with fid/pid/pickcode."""
        clean = '/' + str(path).replace('\\', '/').strip('/') if str(path).strip() != '/' else '/'
        stop = '/' + str(stop_prefix).replace('\\', '/').strip('/') if str(stop_prefix).strip() not in ('', '/') else '/'
        parts = [p for p in clean.strip('/').split('/') if p]
        stop_parts = [p for p in stop.strip('/').split('/') if p]
        if stop != '/' and parts[:len(stop_parts)] == stop_parts:
            start_idx = len(stop_parts)
        else:
            start_idx = 0
        chain = []
        parent_id = None
        if start_idx > 0:
            root_item = self.get_item_strict(storage_type, '/' + '/'.join(parts[:start_idx]))
            if root_item:
                parent_id = root_item.get('fileid')
                chain.append(root_item)
        for idx in range(start_idx, len(parts)):
            sub_path = '/' + '/'.join(parts[:idx + 1])
            item = self.get_item_strict(storage_type, sub_path)
            if not item:
                break
            if parent_id and not item.get('parent_fileid'):
                item['parent_fileid'] = parent_id
            parent_id = item.get('fileid') or parent_id
            chain.append(item)
        return chain


class EmbyRefreshAdapter:
    """Explicit write-side Emby refresh adapter kept strictly separate from EmbyReadAdapter."""

    def __init__(self, server_name=''):
        from app.sdk.services import MediaServerHelper
        services = MediaServerHelper().get_services() or {}
        emby_services = [service for service in services.values() if getattr(service, 'type', None) == 'emby']
        if not emby_services:
            raise DomainError('EMBY_REQUIRED', '未在 MoviePilot 中找到已启用的 Emby 媒体服务器')
        wanted = str(server_name or '').strip()
        if wanted:
            selected = next((s for s in emby_services if str(getattr(s, 'name', '')).strip() == wanted), None)
            if selected is None:
                raise DomainError('EMBY_SERVER_NOT_FOUND', f'未找到名为“{wanted}”的 Emby 服务器')
        elif len(emby_services) == 1:
            selected = emby_services[0]
        else:
            raise DomainError('MULTIPLE_EMBY_SERVERS', '检测到多台 Emby 服务器，请在设置中选择目标 Emby')
        self.client = selected.instance
        self.name = selected.name

    def _post(self, endpoint, params=None, payload=None):
        import json
        url = '[HOST]emby/' + endpoint + '?api_key=[APIKEY]'
        if params:
            url += '&' + urlencode(params)
        data = json.dumps(payload, ensure_ascii=False) if payload is not None else None
        headers = {'Content-Type': 'application/json'} if payload is not None else None
        response = self.client.post_data(url, data=data, headers=headers)
        if response is None:
            return False
        try:
            return 200 <= int(getattr(response, 'status_code', 0)) < 300
        finally:
            try:
                response.close()
            except Exception:
                pass

    def notify_media_updated(self, paths):
        updates = [{'Path': str(p), 'UpdateType': 'Created'} for p in (paths or ()) if str(p or '').strip()]
        if not updates:
            return False
        return self._post('Library/Media/Updated', payload={'Updates': updates})

    def refresh_item(self, item_id):
        clean = str(item_id or '').strip()
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', clean):
            return False
        return self._post(f'Items/{clean}/Refresh', params={'Recursive': 'true'})

    def refresh_root(self):
        return self._post('Library/Refresh')

    def virtual_folders(self):
        url = '[HOST]emby/Library/VirtualFolders?api_key=[APIKEY]'
        response = self.client.get_data(url)
        if response is None:
            return []
        try:
            if response.status_code != 200:
                return []
            data = response.json()
            if not isinstance(data, list):
                return []
            out = []
            for entry in data:
                if not isinstance(entry, dict) or not entry.get('ItemId'):
                    continue
                out.append({
                    'id': str(entry['ItemId']),
                    'name': str(entry.get('Name') or ''),
                    'type': entry.get('CollectionType') or 'mixed',
                    'locations': list(entry.get('Locations') or ()),
                })
            return out
        except Exception:
            return []
        finally:
            try:
                response.close()
            except Exception:
                pass
