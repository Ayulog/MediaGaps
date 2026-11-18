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
    """Hash implementation files, not a displayed version string or user configuration."""
    import app
    root = Path(app.__file__).parent
    names = ['sdk/plugin/base.py', 'api/dependencies/auth.py', 'sdk/queries.py',
             'chain/subscribe/create.py', 'application/subscription/write.py',
             'modules/emby/emby.py', 'sdk/database.py']
    result = hashlib.sha256()
    for name in names:
        path = root / name
        if not path.is_file(): raise DomainError('HOST_CONTRACT_MISMATCH')
        result.update(name.encode())
        result.update(path.read_bytes())
    return result.hexdigest()


class EmbyReadAdapter:
    def __init__(self):
        from app.sdk.services import MediaServerHelper
        services = MediaServerHelper().get_services()
        if len(services) != 1: raise DomainError('SERVER_BASELINE_CHANGED')
        service = next(iter(services.values()))
        if service.type != 'emby': raise DomainError('EMBY_REQUIRED')
        self.client = service.instance
        self.name = service.name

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
        users = self._get('Users')
        if not isinstance(users, list): raise DomainError('EMBY_SCOPE_UNVERIFIED')
        user = next((u for u in users if str(u.get('Id')) == str(self.client.user)), None)
        policy = user.get('Policy', {}) if user else {}
        if (policy.get('IsAdministrator') is not True or policy.get('EnableAllFolders') is not True
                or policy.get('IsDisabled') is not False or policy.get('BlockedTags')
                or policy.get('AllowedTags') or policy.get('ExcludedSubFolders')
                or policy.get('MaxParentalRating') is not None):
            raise DomainError('EMBY_SCOPE_UNVERIFIED')
        return {'user_hash': hashlib.sha256(str(user['Id']).encode()).hexdigest(),
                'administrator': True, 'all_folders': True, 'disabled': False}

    def libraries(self):
        data = self._get('Library/VirtualFolders')
        if not isinstance(data, list): raise DomainError('LIBRARY_LIST_UNVERIFIED')
        rows = []
        for entry in data:
            if entry.get('CollectionType') in (None, '', 'movies', 'tvshows', 'mixed'):
                if not entry.get('ItemId'): raise DomainError('LIBRARY_ID_UNVERIFIED')
                rows.append({'id': str(entry['ItemId']), 'name': str(entry.get('Name', '')), 'type': entry.get('CollectionType') or 'mixed'})
        return sorted(rows, key=lambda r: r['id'])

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
        # Keep the global Item namespace. Supplying UserId can collapse versions
        # and Series presentation groups even when that user can read every library.
        # Target rechecks verify the host query user's policy separately.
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
        """Fresh read for one target; positive evidence only, never absence proof.

        The global two-pass recheck remains the negative-evidence source. This
        bounded read exists to catch a copy that appeared after that generation.
        """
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
        if not series_ids:
            raise DomainError('TARGET_IDENTITY_UNVERIFIED')
        rows, seen = [], set()
        for series_id in series_ids:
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
        fields = ('id', 'title', 'name', 'release_date', 'first_air_date', 'poster_path', 'belongs_to_collection', 'seasons', 'episodes', 'vote_average', 'vote_count')
        return {k: raw[k] for k in fields if k in raw}

    def collection(self, collection_id):
        rows = self.chain.tmdb_collection(int(collection_id))
        if not rows: raise DomainError('METADATA_PENDING')
        result = []
        for row in rows:
            # Collection members use the host's media projection, never filename matching.
            media_id = getattr(row, 'media_id', None) or getattr(row, 'tmdb_id', None)
            if not media_id: raise DomainError('METADATA_PENDING')
            result.append({'id': str(media_id), 'title': getattr(row, 'title', '') or '',
                           'vote_average': (getattr(row, 'tmdb_info', None) or {}).get('vote_average', getattr(row, 'vote_average', None)),
                           'vote_count': (getattr(row, 'tmdb_info', None) or {}).get('vote_count', getattr(row, 'vote_count', None)),
                           'date': getattr(row, 'release_date', None), 'year': getattr(row, 'year', None),
                           'poster': (getattr(row, 'tmdb_info', None) or {}).get('poster_path') or getattr(row, 'poster_path', None)})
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
        """Read-only active/history snapshot used for the C overlay."""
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

    def history(self, target):
        """Read completion/archive history without inferring cancellation or creation."""
        from app.sdk import queries
        filters = {'media_source': target['media_source'], 'media_id': target['media_id']}
        rows, page = [], 1
        keys = ('id', 'media_source', 'media_id', 'type', 'season', 'username', 'state', 'date', 'date_completed')
        while True:
            result = queries.list_subscription_history(filters=filters, page={'page': page, 'count': 200})
            for row in result.items:
                expected = '电影' if target['media_type'] == 'movie' else '电视剧'
                if getattr(row, 'type', None) != expected:
                    continue
                if target['media_type'] == 'tv' and getattr(row, 'season', None) not in (None, target['season']):
                    continue
                rows.append(self._row_dict(row, keys))
            if not result.has_next: return rows
            page += 1
            if page > 100: raise DomainError('SUBSCRIPTION_HISTORY_INCOMPLETE')


class SubscriptionCreateAdapter:
    """No update/delete/search/download interface exists on this adapter."""
    ALLOWED = {'title', 'year', 'media_source', 'media_id', 'season', 'best_version', 'best_version_full'}

    def create_confirmed(self, action, item):
        if (not action.get('confirmed_at') or not action.get('approved_request_hash')
                or item.get('state') != 'RUNNING' or not action.get('actor')):
            raise DomainError('CONFIRMATION_REQUIRED')
        options = item['options']
        if set(options) - self.ALLOWED or options.get('best_version') not in (0, 1) or options.get('best_version_full') not in (0, 1):
            raise DomainError('HOST_CONTRACT_MISMATCH')
        from app.chain.subscribe import SubscribeChain
        from app.schemas.types import MediaType
        return SubscribeChain().add(**options, username=action['actor']['name'],
            mtype=MediaType.MOVIE if item['target']['media_type'] == 'movie' else MediaType.TV)

    def create_quick(self, options, media_type, username):
        if set(options) - self.ALLOWED or options.get('best_version') not in (0, 1) or options.get('best_version_full') not in (0, 1):
            raise DomainError('HOST_CONTRACT_MISMATCH')
        from app.chain.subscribe import SubscribeChain
        from app.schemas.types import MediaType
        return SubscribeChain().add(**options, username=username, exist_ok=True,
            mtype=MediaType.MOVIE if media_type == 'movie' else MediaType.TV)
