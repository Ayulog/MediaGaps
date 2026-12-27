"""Two-tier cloud storage verification for MediaGaps.

Checks whether units absent in Emby actually exist on the configured MoviePilot
cloud storage (e.g. u115) before reporting them as confirmed gaps:
  Tier 1: Local MoviePilot TransferHistory lookup (0 cloud API calls) -> list parent dir.
  Tier 2: Cached 1-level secondary-category directory index (~14 calls/TTL for entire library)
          -> 0 calls when show/movie folder does not exist; 1 call per existing season/movie dir.
"""
from __future__ import annotations

import re
import time
try:
    from app.sdk.logging import logger
except Exception:  # unit-test/offline imports
    import logging
    logger = logging.getLogger('mediagaps')

from ..domain.models import DomainError
from .ledger import utcnow

DEFAULT_VIDEO_EXTS = frozenset((
    'mkv', 'mp4', 'ts', 'm2ts', 'iso', 'avi', 'mov', 'wmv', 'flv', 'rmvb', 'webm',
))
COMPANION_SUB_EXTS = frozenset(('srt', 'ass', 'ssa', 'sup', 'sub', 'idx', 'vtt'))
COMPANION_IMG_EXTS = frozenset(('jpg', 'jpeg', 'png', 'webp'))
IGNORE_VIDEO_RE = re.compile(r'(?:^|[._\-\s\[\(])(sample|trailer|ncop|nced|pv|cm|menu)(?:[._\-\s\]\)\d]|$)', re.I)
TMDB_TAG_RE = re.compile(r'(?:\{|\[|\b)(?:tmdb(?:id)?)[=:\-_\s]?([1-9][0-9]*)(?:\}|\]|\b)', re.I)
YEAR_PAREN_RE = re.compile(r'[\(\[\.\s]((?:18|19|20|21)\d{2})(?:[\)\]\.\s]|$)')
SEASON_DIR_RE = re.compile(r'^(?:season[\s._-]*|s|第[\s]*)(\d{1,3})(?:[\s]*季)?$', re.I)
SPECIAL_DIR_RE = re.compile(r'^(?:specials?|season[\s._-]*0+|s0+|sp|ova|特典)$', re.I)
SXXEXX_RE = re.compile(
    r'S(\d{1,3})[\s._-]*E(\d{1,4})(?:(?:\s*[-~–]\s*E|[-~–]|E)(\d{1,4})(?![a-zA-Z0-9]))?',
    re.I,
)
NXN_RE = re.compile(r'(?:^|[\s._\-\[\(])(\d{1,2})x(\d{1,4})(?:-(\d{1,4}))?(?:$|[\s._\-\]\)])', re.I)
EP_ONLY_RE = re.compile(
    r'(?:^|[\s._\-\[\(])(?:EP?|第)(\d{1,4})(?:[\s._-]*[-~–][\s._-]*(?:EP?)?(\d{1,4}))?(?:$|[\s._\-\]\)集话話])',
    re.I,
)
NON_ALNUM_RE = re.compile(r'[\W_]+', re.UNICODE)

DIR_CACHE_NS = 'cache:storage_dir'
CAT_CACHE_NS = 'cache:storage_cat'


def norm_posix(path):
    text = str(path or '').strip().replace('\\', '/')
    if not text:
        return ''
    if text == '/':
        return '/'
    text = '/' + text.strip('/')
    return text


def parent_posix(path):
    clean = norm_posix(path)
    if not clean or clean == '/':
        return '/'
    idx = clean.rfind('/')
    return '/' if idx <= 0 else clean[:idx]


def extract_tmdbid_tag(name):
    m = TMDB_TAG_RE.search(str(name or ''))
    return m.group(1) if m else None


def extract_year_from_name(name):
    matches = YEAR_PAREN_RE.findall(str(name or ''))
    if not matches:
        return None
    try:
        return int(matches[-1])
    except ValueError:
        return None


def normalize_title(text):
    raw = str(text or '')
    raw = TMDB_TAG_RE.sub(' ', raw)
    raw = re.sub(r'[\(\[]\s*(?:18|19|20|21)\d{2}\s*[\)\]]', ' ', raw)
    return NON_ALNUM_RE.sub('', raw).lower()


def parse_season_dir_number(name):
    s = str(name or '').strip()
    if not s:
        return None
    if SPECIAL_DIR_RE.fullmatch(s):
        return 0
    m = SEASON_DIR_RE.fullmatch(s)
    if m:
        return int(m.group(1))
    return None


def is_video_entry(entry, video_exts=DEFAULT_VIDEO_EXTS):
    if not isinstance(entry, dict) or entry.get('type') != 'file':
        return False
    name = str(entry.get('name') or '')
    ext = str(entry.get('extension') or '').lstrip('.').lower()
    if not ext and '.' in name:
        ext = name.rsplit('.', 1)[-1].lower()
    if ext not in video_exts or ext == 'strm':
        return False
    size = entry.get('size')
    if size is not None:
        try:
            if int(size) <= 0:
                return False
        except (TypeError, ValueError):
            pass
    stem = name.rsplit('.', 1)[0] if '.' in name else name
    if IGNORE_VIDEO_RE.search(stem):
        return False
    return True


def parse_episode_pairs(filename, folder_season=None, multi_episode_limit=100):
    """Extract {(season, episode)} pairs from a video filename and optional parent season number."""
    name = str(filename or '')
    stem = name.rsplit('.', 1)[0] if '.' in name else name
    pairs = set()

    for m in SXXEXX_RE.finditer(stem):
        s_num = int(m.group(1))
        start = int(m.group(2))
        end = int(m.group(3)) if m.group(3) else start
        if start >= 1 and end >= start and (end - start + 1) <= multi_episode_limit:
            for ep in range(start, end + 1):
                pairs.add((s_num, ep))
    if pairs:
        return pairs

    for m in NXN_RE.finditer(stem):
        s_num = int(m.group(1))
        start = int(m.group(2))
        end = int(m.group(3)) if m.group(3) else start
        if start >= 1 and end >= start and (end - start + 1) <= multi_episode_limit:
            for ep in range(start, end + 1):
                pairs.add((s_num, ep))
    if pairs:
        return pairs

    if folder_season is not None:
        for m in EP_ONLY_RE.finditer(stem):
            start = int(m.group(1))
            end = int(m.group(2)) if m.group(2) else start
            if start >= 1 and end >= start and (end - start + 1) <= multi_episode_limit:
                for ep in range(start, end + 1):
                    pairs.add((int(folder_season), ep))
        if pairs:
            return pairs

    # Optional MoviePilot MetaInfoPath fallback in live host runtime.
    try:
        from pathlib import Path as _Path
        from app.core.metainfo import MetaInfoPath
        pseudo = _Path(f'Season {int(folder_season):02d}') / name if folder_season is not None else _Path(name)
        meta = MetaInfoPath(pseudo)
        season = meta.begin_season if meta.begin_season is not None else folder_season
        eps = list(getattr(meta, 'episode_list', None) or ())
        if season is not None and eps and len(eps) <= multi_episode_limit:
            for ep in eps:
                if isinstance(ep, int) and ep >= 1:
                    pairs.add((int(season), ep))
    except Exception:
        pass
    return pairs


def folder_matches_title(entry_name, media_id, titles, expected_year=None, is_file=False):
    """Strict match for a cloud folder/file name against TMDB ID or normalized title+year."""
    tag = extract_tmdbid_tag(entry_name)
    if tag is not None:
        return tag == str(media_id)
    stem = str(entry_name or '')
    if is_file and '.' in stem:
        stem = stem.rsplit('.', 1)[0]
    norm_entry = normalize_title(stem)
    if not norm_entry:
        return False
    norm_targets = [normalize_title(t) for t in (titles or ()) if normalize_title(t)]
    if not norm_targets:
        return False
    entry_year = extract_year_from_name(stem)
    if expected_year is not None and entry_year is not None:
        try:
            if abs(int(entry_year) - int(expected_year)) > 1:
                return False
        except (TypeError, ValueError):
            pass
    for target in norm_targets:
        if norm_entry == target:
            return True
        if is_file and len(target) >= 2 and norm_entry.startswith(target):
            if expected_year is None or entry_year is not None:
                return True
    return False


def strip_pickcode(entry):
    """Return a sanitized copy of a storage entry safe for SQLite persistence and API responses."""
    if not isinstance(entry, dict):
        return None
    return {k: v for k, v in entry.items() if k != 'pickcode'}


def find_companions(dir_entries, video_entry):
    """Find external subtitle / image files in the same directory matching a video entry."""
    v_name = str(video_entry.get('name') or '')
    v_stem = (v_name.rsplit('.', 1)[0] if '.' in v_name else v_name).lower()
    if not v_stem:
        return []
    companions = []
    for item in dir_entries or ():
        if not isinstance(item, dict) or item.get('type') != 'file':
            continue
        name = str(item.get('name') or '')
        if name == v_name:
            continue
        ext = str(item.get('extension') or (name.rsplit('.', 1)[-1] if '.' in name else '')).lstrip('.').lower()
        stem = (name.rsplit('.', 1)[0] if '.' in name else name).lower()
        if ext in COMPANION_SUB_EXTS and (stem == v_stem or stem.startswith(v_stem + '.')):
            companions.append(item)
        elif ext in COMPANION_IMG_EXTS and (
            stem == v_stem or stem.startswith(v_stem + '-') or stem in ('poster', 'fanart', 'banner', 'clearlogo', 'thumb', 'folder')
        ):
            companions.append(item)
    return companions


class StorageVerifier:
    """Two-tier cached verifier over TransferHistory + MoviePilot StorageChain."""

    def __init__(self, store, config, transfer_reader=None, storage_reader=None, clock=time.time):
        self.store = store
        self.config = config
        self._transfer_reader = transfer_reader
        self._storage_reader = storage_reader
        self.clock = clock
        self._pickcode_mem = {}

    def _get_transfer_reader(self):
        if self._transfer_reader is None:
            from ..adapters.host import TransferHistoryReadAdapter
            self._transfer_reader = TransferHistoryReadAdapter()
        return self._transfer_reader

    def _get_storage_reader(self):
        if self._storage_reader is None:
            from ..adapters.host import CloudStorageReadAdapter
            self._storage_reader = CloudStorageReadAdapter()
        return self._storage_reader

    def _storage_type(self):
        return str(self.config.get('storage_type') or 'u115').strip() or 'u115'

    def _ttl_seconds(self):
        return max(60, int(self.config.get('storage_cache_ttl_minutes', 30)) * 60)

    def _video_exts(self):
        try:
            exts = self._get_storage_reader().media_extensions()
            cleaned = frozenset(str(e).lstrip('.').lower() for e in (exts or ()) if str(e).lstrip('.').lower() != 'strm')
            if cleaned:
                return cleaned
        except Exception:
            pass
        return DEFAULT_VIDEO_EXTS

    def _remember_pickcodes(self, storage_type, entries):
        for entry in entries or ():
            if isinstance(entry, dict) and entry.get('path') and entry.get('pickcode'):
                self._pickcode_mem[(storage_type, norm_posix(entry['path']))] = entry['pickcode']

    def _hydrate_pickcode(self, storage_type, entry):
        out = dict(entry)
        if not out.get('pickcode') and out.get('path'):
            pc = self._pickcode_mem.get((storage_type, norm_posix(out['path'])))
            if pc:
                out['pickcode'] = pc
        return out

    def _list_dir_cached(self, storage_type, dir_path, *, fileid=None, force_refresh=False):
        """List a single cloud directory with TTL cache. Returns (entries_or_None, network_calls)."""
        clean = norm_posix(dir_path)
        if not clean:
            return None, 0
        cache_key = f'{storage_type}:{clean}'
        now = self.clock()
        if not force_refresh and self.store is not None:
            rec = self.store.get(DIR_CACHE_NS, cache_key)
            if isinstance(rec, dict) and rec.get('expires_at', 0) > now:
                if rec.get('exists') is False:
                    return None, 0
                entries = [self._hydrate_pickcode(storage_type, e) for e in (rec.get('entries') or ())]
                return entries, 0

        reader = self._get_storage_reader()
        calls = 0
        resolved_id = fileid
        if not resolved_id:
            item = reader.get_item_strict(storage_type, clean)
            calls += 1
            if item is None or item.get('type') != 'dir':
                if self.store is not None:
                    with self.store.transaction() as tx:
                        tx.put(DIR_CACHE_NS, cache_key, {'exists': False, 'entries': [], 'expires_at': now + self._ttl_seconds()})
                return None, calls
            resolved_id = item.get('fileid')
            self._remember_pickcodes(storage_type, [item])

        entries = reader.list_dir(storage_type, clean, fileid=resolved_id)
        calls += 1
        self._remember_pickcodes(storage_type, entries)
        if self.store is not None:
            with self.store.transaction() as tx:
                tx.put(DIR_CACHE_NS, cache_key, {
                    'exists': True,
                    'fileid': resolved_id,
                    'entries': [strip_pickcode(e) for e in entries],
                    'expires_at': now + self._ttl_seconds(),
                })
        return entries, calls

    def _category_index(self, storage_type, media_type, *, force_refresh=False):
        """Return cached 1-level show/movie entries under all configured library category roots."""
        cache_key = f'{storage_type}:{media_type}'
        now = self.clock()
        if not force_refresh and self.store is not None:
            rec = self.store.get(CAT_CACHE_NS, cache_key)
            if isinstance(rec, dict) and rec.get('expires_at', 0) > now:
                items = [self._hydrate_pickcode(storage_type, e) for e in (rec.get('entries') or ())]
                return items, 0

        reader = self._get_storage_reader()
        roots = reader.library_roots(storage_type) or []
        matching_roots = [r for r in roots if r.get('media_type') in (media_type, 'all')]
        if not matching_roots:
            # Fallback to strm_cloud_prefix if MoviePilot Directories has no matching root
            prefix = norm_posix(self.config.get('strm_cloud_prefix') or '')
            if prefix and prefix != '/':
                sub = '电影' if media_type == 'movie' else '电视剧'
                matching_roots = [{'path': f'{prefix}/{sub}', 'media_type': media_type, 'library_category_folder': True}]

        collected = []
        total_calls = 0
        for root in matching_roots:
            root_path = norm_posix(root.get('path'))
            if not root_path:
                continue
            top_entries, calls = self._list_dir_cached(storage_type, root_path, force_refresh=force_refresh)
            total_calls += calls
            if not top_entries:
                continue
            if root.get('library_category_folder', True):
                for entry in top_entries:
                    if entry.get('type') == 'dir':
                        cat_entries, c_calls = self._list_dir_cached(
                            storage_type, entry['path'], fileid=entry.get('fileid'), force_refresh=force_refresh,
                        )
                        total_calls += c_calls
                        if cat_entries:
                            collected.extend(cat_entries)
                    else:
                        collected.append(entry)
            else:
                collected.extend(top_entries)

        if self.store is not None:
            with self.store.transaction() as tx:
                tx.put(CAT_CACHE_NS, cache_key, {
                    'entries': [strip_pickcode(e) for e in collected],
                    'expires_at': now + self._ttl_seconds(),
                })
        return collected, total_calls

    def _match_tv_dir(self, storage_type, dir_path, entries, wanted_by_se, video_exts, multi_ep_limit,
                      *, series_dir_path=None, source='transfer_history', matched_units=None):
        matched_units = matched_units if matched_units is not None else {}
        folder_season = parse_season_dir_number(norm_posix(dir_path).rsplit('/', 1)[-1])
        for entry in entries or ():
            if not is_video_entry(entry, video_exts):
                continue
            pairs = parse_episode_pairs(entry.get('name'), folder_season=folder_season,
                                        multi_episode_limit=multi_ep_limit)
            for se in pairs:
                row = wanted_by_se.get(se)
                if row and row['key'] not in matched_units:
                    matched_units[row['key']] = {
                        'storage': storage_type,
                        'file': dict(entry),
                        'dir_path': norm_posix(dir_path),
                        'series_dir_path': norm_posix(series_dir_path) if series_dir_path else None,
                        'companions': find_companions(entries, entry),
                        'source': source,
                        'observed_at': utcnow(),
                    }
        return matched_units

    def _match_movie_dir(self, storage_type, dir_path, entries, movie_row, video_exts,
                         *, source='transfer_history', matched_units=None):
        matched_units = matched_units if matched_units is not None else {}
        if movie_row['key'] in matched_units:
            return matched_units
        for entry in entries or ():
            if is_video_entry(entry, video_exts):
                matched_units[movie_row['key']] = {
                    'storage': storage_type,
                    'file': dict(entry),
                    'dir_path': norm_posix(dir_path),
                    'series_dir_path': None,
                    'companions': find_companions(entries, entry),
                    'source': source,
                    'observed_at': utcnow(),
                }
                return matched_units
            # Support BDMV disc folder
            if entry.get('type') == 'dir' and str(entry.get('name') or '').upper() == 'BDMV':
                matched_units[movie_row['key']] = {
                    'storage': storage_type,
                    'file': dict(entry),
                    'dir_path': norm_posix(dir_path),
                    'series_dir_path': None,
                    'companions': [],
                    'source': source,
                    'observed_at': utcnow(),
                }
                return matched_units
        return matched_units

    def verify_missing_units(self, title_key, title_meta, missing_rows, *, force_refresh=False):
        """Verify candidate missing rows against configured cloud storage.

        Returns {'status': 'ok'|'rate_limited'|'error', 'error_code': ...,
                 'matched_units': {unit_key: info}, 'absent_units': set(...), 'network_calls': int}.
        """
        rows = [r for r in (missing_rows or ()) if r and r.get('key')]
        if not rows:
            return {'status': 'ok', 'error_code': None, 'matched_units': {}, 'absent_units': set(), 'network_calls': 0}

        storage_type = self._storage_type()
        media_type = title_meta.get('media_type') or rows[0].get('media_type')
        media_id = str(title_meta.get('media_id') or rows[0].get('media_id') or '')
        media_source = title_meta.get('media_source') or rows[0].get('media_source') or 'themoviedb'
        video_exts = self._video_exts()
        multi_ep_limit = int(self.config.get('multi_episode_limit', 100))
        matched_units = {}
        network_calls = 0

        try:
            if self._get_storage_reader().is_cooling_down(storage_type):
                raise DomainError('STORAGE_RATE_LIMITED', f'存储 {storage_type} 风控冷却中')

            # Tier 1: Query MoviePilot TransferHistory (local SQLite, 0 cloud calls)
            history_rows = []
            try:
                history_rows = self._get_transfer_reader().list_for_title(
                    media_source, media_id, media_type=media_type, dest_storage=storage_type,
                ) or []
            except Exception as exc:
                logger.debug(f'[MediaGaps] transfer history lookup skipped title={title_key} err={type(exc).__name__}')

            candidate_dirs = []
            series_dirs = []
            seen_dirs = set()
            for h in history_rows:
                dest = norm_posix((h.get('dest_fileitem') or {}).get('path') or h.get('dest') or '')
                if not dest or dest == '/':
                    continue
                fi = h.get('dest_fileitem') or {}
                if fi.get('type') == 'dir':
                    dpath = dest
                else:
                    dpath = parent_posix(dest)
                if dpath and dpath != '/' and dpath not in seen_dirs:
                    seen_dirs.add(dpath)
                    candidate_dirs.append(dpath)
                if media_type == 'tv' and dpath:
                    leaf = dpath.rsplit('/', 1)[-1]
                    if parse_season_dir_number(leaf) is not None:
                        sdir = parent_posix(dpath)
                        if sdir and sdir != '/' and sdir not in series_dirs:
                            series_dirs.append(sdir)
                    elif dpath not in series_dirs:
                        series_dirs.append(dpath)

            if media_type == 'tv':
                wanted_by_se = {
                    (int(r['season']), int(r['episode'])): r
                    for r in rows if r.get('season') is not None and r.get('episode') is not None
                }
                wanted_seasons = {s for s, _ in wanted_by_se}
                checked_dirs = set()
                for dpath in candidate_dirs:
                    if len(matched_units) == len(wanted_by_se):
                        break
                    leaf_s = parse_season_dir_number(dpath.rsplit('/', 1)[-1])
                    if leaf_s is not None and leaf_s not in wanted_seasons:
                        continue
                    checked_dirs.add(dpath)
                    entries, calls = self._list_dir_cached(storage_type, dpath, force_refresh=force_refresh)
                    network_calls += calls
                    if entries:
                        s_parent = parent_posix(dpath) if leaf_s is not None else dpath
                        self._match_tv_dir(
                            storage_type, dpath, entries, wanted_by_se, video_exts, multi_ep_limit,
                            series_dir_path=s_parent, source='transfer_history', matched_units=matched_units,
                        )

                # If sibling seasons exist under known series_dir from TransferHistory, inspect missing seasons there
                if len(matched_units) < len(wanted_by_se) and series_dirs:
                    remaining_seasons = {
                        s for (s, e), r in wanted_by_se.items() if r['key'] not in matched_units
                    }
                    for sdir in series_dirs:
                        if not remaining_seasons:
                            break
                        s_entries, calls = self._list_dir_cached(storage_type, sdir, force_refresh=force_refresh)
                        network_calls += calls
                        if not s_entries:
                            continue
                        self._match_tv_dir(
                            storage_type, sdir, s_entries, wanted_by_se, video_exts, multi_ep_limit,
                            series_dir_path=sdir, source='transfer_history', matched_units=matched_units,
                        )
                        for sub in s_entries:
                            if sub.get('type') != 'dir':
                                continue
                            sub_s = parse_season_dir_number(sub.get('name'))
                            sub_path = norm_posix(sub.get('path'))
                            if sub_s in remaining_seasons and sub_path not in checked_dirs:
                                checked_dirs.add(sub_path)
                                ep_entries, c2 = self._list_dir_cached(
                                    storage_type, sub_path, fileid=sub.get('fileid'), force_refresh=force_refresh,
                                )
                                network_calls += c2
                                if ep_entries:
                                    self._match_tv_dir(
                                        storage_type, sub_path, ep_entries, wanted_by_se, video_exts, multi_ep_limit,
                                        series_dir_path=sdir, source='transfer_history', matched_units=matched_units,
                                    )
                        remaining_seasons = {
                            s for (s, e), r in wanted_by_se.items() if r['key'] not in matched_units
                        }

                # Tier 2: Category directory 1-level index fallback (0 extra calls if show folder absent)
                if len(matched_units) < len(wanted_by_se):
                    titles = [title_meta.get('title'), title_meta.get('original_title')]
                    year = title_meta.get('year')
                    cat_entries, c_calls = self._category_index(storage_type, 'tv', force_refresh=force_refresh)
                    network_calls += c_calls
                    remaining_seasons = {
                        s for (s, e), r in wanted_by_se.items() if r['key'] not in matched_units
                    }
                    for entry in cat_entries:
                        if not remaining_seasons:
                            break
                        if entry.get('type') != 'dir':
                            continue
                        epath = norm_posix(entry.get('path'))
                        if epath in series_dirs:
                            continue
                        if not folder_matches_title(entry.get('name'), media_id, titles, expected_year=year, is_file=False):
                            continue
                        s_entries, calls = self._list_dir_cached(
                            storage_type, epath, fileid=entry.get('fileid'), force_refresh=force_refresh,
                        )
                        network_calls += calls
                        if not s_entries:
                            continue
                        self._match_tv_dir(
                            storage_type, epath, s_entries, wanted_by_se, video_exts, multi_ep_limit,
                            series_dir_path=epath, source='category_index', matched_units=matched_units,
                        )
                        for sub in s_entries:
                            if sub.get('type') != 'dir':
                                continue
                            sub_s = parse_season_dir_number(sub.get('name'))
                            sub_path = norm_posix(sub.get('path'))
                            if sub_s in remaining_seasons and sub_path not in checked_dirs:
                                checked_dirs.add(sub_path)
                                ep_entries, c2 = self._list_dir_cached(
                                    storage_type, sub_path, fileid=sub.get('fileid'), force_refresh=force_refresh,
                                )
                                network_calls += c2
                                if ep_entries:
                                    self._match_tv_dir(
                                        storage_type, sub_path, ep_entries, wanted_by_se, video_exts, multi_ep_limit,
                                        series_dir_path=epath, source='category_index', matched_units=matched_units,
                                    )
                        remaining_seasons = {
                            s for (s, e), r in wanted_by_se.items() if r['key'] not in matched_units
                        }
            else:
                movie_row = rows[0]
                for dpath in candidate_dirs:
                    if movie_row['key'] in matched_units:
                        break
                    entries, calls = self._list_dir_cached(storage_type, dpath, force_refresh=force_refresh)
                    network_calls += calls
                    if entries:
                        self._match_movie_dir(
                            storage_type, dpath, entries, movie_row, video_exts,
                            source='transfer_history', matched_units=matched_units,
                        )

                if movie_row['key'] not in matched_units:
                    titles = [title_meta.get('title'), title_meta.get('original_title')]
                    year = title_meta.get('year')
                    cat_entries, c_calls = self._category_index(storage_type, 'movie', force_refresh=force_refresh)
                    network_calls += c_calls
                    for entry in cat_entries:
                        if movie_row['key'] in matched_units:
                            break
                        if entry.get('type') == 'file':
                            if is_video_entry(entry, video_exts) and folder_matches_title(
                                entry.get('name'), media_id, titles, expected_year=year, is_file=True,
                            ):
                                matched_units[movie_row['key']] = {
                                    'storage': storage_type,
                                    'file': dict(entry),
                                    'dir_path': parent_posix(entry.get('path')),
                                    'series_dir_path': None,
                                    'companions': [],
                                    'source': 'category_index',
                                    'observed_at': utcnow(),
                                }
                        elif entry.get('type') == 'dir':
                            epath = norm_posix(entry.get('path'))
                            if epath in seen_dirs:
                                continue
                            if not folder_matches_title(entry.get('name'), media_id, titles, expected_year=year, is_file=False):
                                continue
                            m_entries, calls = self._list_dir_cached(
                                storage_type, epath, fileid=entry.get('fileid'), force_refresh=force_refresh,
                            )
                            network_calls += calls
                            if m_entries:
                                self._match_movie_dir(
                                    storage_type, epath, m_entries, movie_row, video_exts,
                                    source='category_index', matched_units=matched_units,
                                )

        except DomainError as exc:
            if exc.code == 'STORAGE_RATE_LIMITED':
                logger.warning(f'[MediaGaps] storage_verify rate_limited title={title_key}')
                return {
                    'status': 'rate_limited',
                    'error_code': exc.code,
                    'matched_units': matched_units,
                    'absent_units': set(),
                    'network_calls': network_calls,
                }
            logger.warning(f'[MediaGaps] storage_verify failed title={title_key} code={exc.code}')
            return {
                'status': 'error',
                'error_code': exc.code,
                'matched_units': matched_units,
                'absent_units': set(),
                'network_calls': network_calls,
            }
        except Exception as exc:
            logger.warning(f'[MediaGaps] storage_verify unexpected error title={title_key} err={type(exc).__name__}')
            return {
                'status': 'error',
                'error_code': 'STORAGE_VERIFY_ERROR',
                'matched_units': matched_units,
                'absent_units': set(),
                'network_calls': network_calls,
            }

        absent = {r['key'] for r in rows if r['key'] not in matched_units}
        return {
            'status': 'ok',
            'error_code': None,
            'matched_units': matched_units,
            'absent_units': absent,
            'network_calls': network_calls,
        }
