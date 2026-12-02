from dataclasses import dataclass, field
from datetime import date, timedelta
import re


class DomainError(ValueError):
    def __init__(self, code, message=None):
        self.code = code
        super().__init__(message or code)


def parse_emby_version(value):
    """Parse leading semantic/numeric components of an Emby server version."""
    if not isinstance(value, str):
        return None
    match = re.match(r'\s*(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\.(\d+))?', value)
    if not match:
        return None
    parts = [int(group) for group in match.groups() if group is not None]
    return tuple(parts) if len(parts) >= 2 else None


def supports_implicit_nonvirtual(version):
    """Emby 4.8+ omits LocationType/IsVirtualItem for standard non-virtual items."""
    parsed = parse_emby_version(version)
    return parsed is not None and parsed >= (4, 8)


def extract_tmdb_ids(item):
    """Extract normalized, non-empty TMDB provider IDs supporting both tmdb and themoviedb keys."""
    providers = (item or {}).get('ProviderIds')
    if not isinstance(providers, dict):
        return []
    values = set()
    for k, v in providers.items():
        if v is None:
            continue
        if str(k).strip().lower() in ('tmdb', 'themoviedb'):
            text = str(v).strip()
            if text:
                values.add(text)
    return sorted(values)


def _valid_year(value):
    if type(value) is int and 1800 <= value <= 2200:
        return value
    if isinstance(value, str) and len(value) >= 4 and value[:4].isdigit():
        yr = int(value[:4])
        if 1800 <= yr <= 2200:
            return yr
    return None


def tmdb_season_numbers(title_data):
    """Return known TMDB season numbers (int >= 0) from cached title metadata, or None if unavailable."""
    if not isinstance(title_data, dict) or not isinstance(title_data.get('seasons'), list):
        return None
    seasons = set()
    for season in title_data['seasons']:
        if isinstance(season, dict):
            n = season.get('season_number')
            if type(n) is int and n >= 0:
                seasons.add(n)
    return seasons


def is_countable_episode(item, emby_omission=False):
    """Return True for a concrete non-virtual Emby Episode item."""
    if not isinstance(item, dict) or item.get('Type') != 'Episode':
        return False
    if item.get('LocationType') == 'Virtual' or item.get('IsVirtualItem') is True or item.get('IsFolder') is not False:
        return False
    implicit_nonvirtual = emby_omission and 'LocationType' not in item and 'IsVirtualItem' not in item
    return item.get('LocationType') in ('FileSystem', 'Remote', 'Offline') or implicit_nonvirtual


def season_mismatch_diagnostics(items, title_data, emby_version=None, extra_allowed_seasons=None):
    """Find non-virtual Emby regular seasons (>= 1) absent from TMDB title metadata."""
    tmdb_seasons = tmdb_season_numbers(title_data)
    if tmdb_seasons is None:
        return []
    allowed = set(tmdb_seasons) | set(extra_allowed_seasons or ())
    positive_tmdb = sorted(s for s in allowed if s >= 1)
    emby_omission = supports_implicit_nonvirtual(emby_version)
    diags = []
    for item in items or ():
        if not is_countable_episode(item, emby_omission):
            continue
        season = item.get('ParentIndexNumber')
        if type(season) is int and season >= 1 and season not in allowed and item.get('Id') is not None:
            diags.append({
                'code': 'SEASON_NOT_IN_TMDB',
                'item_id': str(item['Id']),
                'tmdb_seasons': positive_tmdb,
                '_item': item,
            })
    return diags


@dataclass(frozen=True, order=True)
class TitleKey:
    media_source: str
    media_type: str
    media_id: str

    def __post_init__(self):
        source = {'tmdb': 'themoviedb'}.get(self.media_source, self.media_source)
        object.__setattr__(self, 'media_source', source)
        if source != 'themoviedb' or self.media_type not in ('movie', 'tv'):
            raise DomainError('INVALID_TARGET')
        if not isinstance(self.media_id, str) or not re.fullmatch(r'[1-9][0-9]*', self.media_id):
            raise DomainError('INVALID_TARGET')

    @property
    def key(self):
        return f'{self.media_source}:{self.media_type}:{self.media_id}'


@dataclass(frozen=True, order=True)
class Unit:
    title: TitleKey
    season: int | None = None
    episode: int | None = None

    def __post_init__(self):
        if self.title.media_type == 'movie':
            if self.season is not None or self.episode is not None:
                raise DomainError('INVALID_RANGE')
        elif type(self.season) is not int or self.season < 0 or type(self.episode) is not int or self.episode < 1:
            raise DomainError('INVALID_RANGE')

    @property
    def key(self):
        return self.title.key if self.season is None else f'{self.title.key}:{self.season}:{self.episode}'


def eligibility(value, today: date, buffer_days=1):
    if type(buffer_days) is not int or not 0 <= buffer_days <= 30:
        raise DomainError('INVALID_RANGE')
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        return 'unknown_date'
    try:
        released = date.fromisoformat(value)
        return 'eligible' if today >= released + timedelta(days=buffer_days) else 'future'
    except (ValueError, OverflowError):
        return 'unknown_date'


@dataclass
class Inventory:
    evidence: dict = field(default_factory=dict)
    titles: dict = field(default_factory=dict)
    diagnostics: list = field(default_factory=list)
    uncertain_types: set = field(default_factory=set)
    uncertain_titles: set = field(default_factory=set)
    uncertain_seasons: set = field(default_factory=set)
    unidentified_years: dict = field(default_factory=dict)
    hard_uncertain_types: set = field(default_factory=set)
    complete: bool = False

    def type_uncertain_for(self, media_type, unit_year=None):
        if media_type not in self.uncertain_types:
            return False
        if media_type in self.hard_uncertain_types:
            return True
        if unit_year is None or not self.unidentified_years:
            return True
        years = self.unidentified_years.get(media_type)
        if not years or None in years:
            return True
        return any(abs(yr - unit_year) <= 1 for yr in years)

    def uncertain(self, unit, unit_year=None):
        return (not self.complete
                or self.type_uncertain_for(unit.title.media_type, unit_year)
                or unit.title.key in self.uncertain_titles
                or (unit.title.key, unit.season) in self.uncertain_seasons)


def title_from_provider(item):
    values = extract_tmdb_ids(item)
    if len(values) != 1 or not re.fullmatch(r'[1-9][0-9]*', values[0]):
        raise DomainError('IDENTITY_UNVERIFIED')
    return TitleKey('themoviedb', 'movie' if item.get('Type') == 'Movie' else 'tv', values[0])


def build_inventory(items, complete=False, multi_episode_limit=100, emby_version=None, strict_identity_scope=True):
    """Items are sanitized records. Series identity, never Episode provider IDs, is authoritative."""
    result = Inventory(complete=complete)
    unique = {}
    conflicts = set()
    for item in items:
        key = (item.get('server_id'), item.get('Id'))
        if not all(key):
            result.complete = False
            continue
        if key in unique:
            old = unique[key]
            fields = ('Type', 'ProviderIds', 'SeriesId', 'ParentIndexNumber', 'IndexNumber', 'IndexNumberEnd', 'LocationType', 'IsFolder')
            if any(old.get(k) != item.get(k) for k in fields):
                conflicts.add(key)
            old['library_ids'] = sorted(set(old.get('library_ids', [])) | set(item.get('library_ids', [])))
        else:
            unique[key] = dict(item)
    series = {}
    for key, item in unique.items():
        if key in conflicts:
            mtype = 'movie' if item.get('Type') == 'Movie' else 'tv'
            result.uncertain_types.add(mtype)
            result.hard_uncertain_types.add(mtype)
            result.diagnostics.append({'code': 'ITEM_CHANGED_DURING_SCAN', 'item_id': item['Id']})
            continue
        if item.get('Type') not in ('Movie', 'Series'):
            continue
        try:
            title = title_from_provider(item)
            existing = result.titles.get(title.key)
            libs = sorted(set((existing or {}).get('library_ids', [])) | set(item.get('library_ids', [])))
            result.titles[title.key] = {
                'title': item.get('Name', '') or (existing or {}).get('title', ''),
                'year': item.get('ProductionYear') or (existing or {}).get('year'),
                'identity': title,
                'library_ids': libs,
            }
            if item['Type'] == 'Series':
                series[key] = title
        except DomainError:
            mtype = 'movie' if item['Type'] == 'Movie' else 'tv'
            if strict_identity_scope:
                result.uncertain_types.add(mtype)
                result.unidentified_years.setdefault(mtype, set()).add(_valid_year(item.get('ProductionYear')))
            result.diagnostics.append({'code': 'IDENTITY_UNVERIFIED', 'item_id': item['Id']})
    emby_omission = supports_implicit_nonvirtual(emby_version)
    for key, item in unique.items():
        kind = item.get('Type')
        if key in conflicts or kind not in ('Movie', 'Episode'):
            continue
        if item.get('LocationType') == 'Virtual' or item.get('IsVirtualItem') is True or item.get('IsFolder') is True:
            result.diagnostics.append({'code': 'VIRTUAL_OR_FOLDER', 'item_id': item['Id']})
            continue
        # Emby 4.8+ documents omitting LocationType/IsVirtualItem for non-virtual items.
        implicit_nonvirtual = (emby_omission and 'LocationType' not in item
                               and 'IsVirtualItem' not in item)
        if item.get('IsFolder') is not False or (item.get('LocationType') not in ('FileSystem', 'Remote', 'Offline') and not implicit_nonvirtual):
            mtype = 'movie' if kind == 'Movie' else 'tv'
            result.uncertain_types.add(mtype)
            result.hard_uncertain_types.add(mtype)
            result.diagnostics.append({'code': 'EXISTENCE_UNVERIFIED', 'item_id': item['Id']})
            continue
        try:
            if kind == 'Movie':
                units = [Unit(title_from_provider(item))]
            else:
                title = series.get((item['server_id'], item.get('SeriesId')))
                if title is None:
                    if strict_identity_scope:
                        result.uncertain_types.add('tv')
                        parent_series = unique.get((item['server_id'], item.get('SeriesId')))
                        parent_yr = _valid_year((parent_series or {}).get('ProductionYear')) or _valid_year(item.get('ProductionYear'))
                        result.unidentified_years.setdefault('tv', set()).add(parent_yr)
                    raise DomainError('SERIES_IDENTITY_UNVERIFIED')
                if title.key in result.titles and item.get('library_ids'):
                    result.titles[title.key]['library_ids'] = sorted(
                        set(result.titles[title.key].get('library_ids', [])) | set(item.get('library_ids', []))
                    )
                season, start = item.get('ParentIndexNumber'), item.get('IndexNumber')
                end = item.get('IndexNumberEnd')
                end = start if end is None else end
                if (any(type(n) is not int for n in (season, start, end)) or season < 0
                        or start < 1 or end < start or end - start + 1 > multi_episode_limit):
                    if type(season) is int and season >= 0:
                        result.uncertain_seasons.add((title.key, season))
                    else:
                        result.uncertain_titles.add(title.key)
                    raise DomainError('NUMBERING_SUSPECT')
                units = [Unit(title, season, n) for n in range(start, end + 1)]
            for unit in units:
                result.evidence.setdefault(unit, []).append({'server_id': item['server_id'], 'item_id': item['Id'],
                    'library_ids': item.get('library_ids', []), 'observed_at': item.get('observed_at'),
                    'existence_basis': 'emby-4.8+-virtual-only' if implicit_nonvirtual else 'explicit-location-type',
                    'version_count': None})
        except DomainError as exc:
            result.diagnostics.append({'code': exc.code, 'item_id': item['Id']})
    return result
