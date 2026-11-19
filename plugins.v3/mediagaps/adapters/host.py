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
            'StartIndex': offset, 'Limit': count, 'SortBy': 'SortName', 'SortOrder': 'Ascending',
            'EnableTotalRecordCount': 'true', 'EnableImages': 'false', 'EnableUserData': 'false',
            'GroupItemsIntoCollections': 'false'}
        data = self._get('Items', params)
        return {'Items': self._sanitize(data, server_id, library_id), 'TotalRecordCount': data.get('TotalRecordCount')}

    def changed_page(self, server_id, library_id, offset, count=200, since=None):
        if not since:
            raise DomainError('POLL_WATERMARK_REQUIRED')
        params = {'ParentId': library_id, 'Recursive': 'true',
            'IncludeItemTypes': 'Movie,Series,Episode', 'Fields': 'ProviderIds',
            'StartIndex': offset, 'Limit': count, 'SortBy': 'DateLastSaved', 'SortOrder': 'Ascending',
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

    def target_items(self, server_id, target, series_ids=()):
        """Fresh read for one target; positive evidence only, never absence proof."""
        media_type = target.get('media_type')
        media_id = str(target.get('media_id') or '')
        if media_type == 'movie':
            data = self._get('Items', {
                'Recursive': 'true', 'IncludeItemTypes': 'Movie', 'Fields': 'ProviderIds',
                'AnyProviderIdEquals': 'tmdb.' + media_id, 'Limit': 500,
                'EnableImages': 'false', 'EnableUserData': 'false', 'GroupItemsIntoCollections': 'false',
            })
            if not isinstance(data, dict):
                raise DomainError('UPSTREAM_INVALID_PAGE')
            if data.get('TotalRecordCount', 0) > len(data.get('Items', [])):
                raise DomainError('TARGET_READ_INCOMPLETE')
            return self._sanitize(data, server_id)
        if media_type != 'tv':
            raise DomainError('INVALID_TARGET')
        resolved_series = list(series_ids or ())
        if not resolved_series:
            # Allow discovering a newly added TV series by TMDB ID during incremental/card refresh.
            data = self._get('Items', {
                'Recursive': 'true', 'IncludeItemTypes': 'Series', 'Fields': 'ProviderIds',
                'AnyProviderIdEquals': 'tmdb.' + media_id, 'Limit': 100,
                'EnableImages': 'false', 'EnableUserData': 'false', 'GroupItemsIntoCollections': 'false',
            })
            if not isinstance(data, dict):
                raise DomainError('UPSTREAM_INVALID_PAGE')
            found_series = self._sanitize(data, server_id)
            if not found_series:
                return []
            resolved_series = sorted({str(row['Id']) for row in found_series if row.get('Id')})
            rows = list(found_series)
            seen = set(resolved_series)
        else:
            rows, seen = [], set()
        for series_id in resolved_series:
            data = self._get('Items', {
                'SeriesId': series_id, 'Recursive': 'true', 'IncludeItemTypes': 'Episode',
                'Fields': 'ProviderIds', 'Limit': 5000, 'EnableImages': 'false',
                'EnableUserData': 'false', 'GroupItemsIntoCollections': 'false',
            })
            if not isinstance(data, dict):
                raise DomainError('UPSTREAM_INVALID_PAGE')
            if data.get('TotalRecordCount', 0) > len(data.get('Items', [])):
                raise DomainError('TARGET_READ_INCOMPLETE')
            for item in self._sanitize(data, server_id):
                if item['Id'] not in seen:
                    seen.add(item['Id'])
                    rows.append(item)
        return rows


class MetadataReadAdapter:
    def __init__(self):
        from app.chain.tmdb import TmdbChain
        self.chain = TmdbChain()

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
        return {k: raw[k] for k in fields if k in raw}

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
    ALLOWED = {'title', 'year', 'media_source', 'media_id', 'season', 'best_version', 'best_version_full'}

    def create_quick(self, options, media_type, username):
        if set(options) - self.ALLOWED or options.get('best_version') not in (0, 1) or options.get('best_version_full') not in (0, 1):
            raise DomainError('HOST_CONTRACT_MISMATCH')
        from app.chain.subscribe import SubscribeChain
        from app.schemas.types import MediaType
        return SubscribeChain().add(**options, username=username, exist_ok=True,
            mtype=MediaType.MOVIE if media_type == 'movie' else MediaType.TV)
