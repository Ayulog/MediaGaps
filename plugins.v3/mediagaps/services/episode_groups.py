"""TMDB TV episode-group matching, scoring, and manual override helpers.

Provides a single source of truth shared between ScanService (auto-matching
during scans/refreshes) and API (version listing + instant in-place switching).
"""
from datetime import date
from ..domain.models import eligibility, tmdb_season_numbers, is_countable_episode, supports_implicit_nonvirtual

OVERRIDE_NS = 'episode_group_overrides'

GROUP_TYPE_LABELS = {
    1: '首播顺序',
    2: '绝对集号',
    3: 'DVD',
    4: '流媒体 / 数字版',
    5: '剧情篇',
    6: '制作顺序',
    7: '电视播出',
}

# Prefer streaming/TV/original groupings over obscure promo/story-arc groupings on exact ties.
_TYPE_PRIORITY = {
    4: 7,  # Digital (e.g. Netflix Parts)
    7: 6,  # TV
    1: 5,  # Original air date
    6: 4,  # Production
    3: 3,  # DVD
    2: 2,  # Absolute
    5: 1,  # Story arc
}


def group_type_label(gtype):
    return GROUP_TYPE_LABELS.get(gtype, '剧集组')


def observed_tv_units(items, emby_version=None, multi_episode_limit=100):
    """Extract countable regular TV (season >= 1, episode >= 1) pairs from sanitized Emby items."""
    emby_omission = supports_implicit_nonvirtual(emby_version)
    limit = int(multi_episode_limit or 100)
    observed = set()
    for it in items or ():
        if not is_countable_episode(it, emby_omission):
            continue
        s, start = it.get('ParentIndexNumber'), it.get('IndexNumber')
        end = it.get('IndexNumberEnd')
        end = start if end is None else end
        if (any(type(n) is not int for n in (s, start, end))
                or s < 1 or start < 1 or end < start or end - start + 1 > limit):
            continue
        for ep_no in range(start, end + 1):
            observed.add((s, ep_no))
    return observed


def get_override(store, media_id):
    if store is None or media_id in (None, ''):
        return None
    rec = store.get(OVERRIDE_NS, str(media_id))
    return rec if isinstance(rec, dict) and rec.get('mode') in ('default', 'group') else None


def normalize_seasons_map(raw_seasons):
    seasons_map = {}
    for k, eps in (raw_seasons or {}).items():
        try:
            s_num = int(k)
        except (TypeError, ValueError):
            continue
        if s_num < 1 or not isinstance(eps, list):
            continue
        clean_eps = []
        for idx, ep in enumerate(eps, start=1):
            if not isinstance(ep, dict):
                continue
            ep_no = ep.get('episode_number')
            if type(ep_no) is not int or ep_no < 1:
                ep_no = idx
            clean_eps.append({
                'episode_number': ep_no,
                'name': str(ep.get('name') or ''),
                'air_date': ep.get('air_date'),
            })
        if clean_eps:
            seasons_map[s_num] = clean_eps
    return seasons_map


def default_conflict_and_baseline(observed, title_data):
    """Inspect default TMDB aired metadata against observed local TV units.

    Returns (default_conflict, default_has_gaps, default_exact_seasons, season_counts).
    """
    tmdb_seasons = tmdb_season_numbers(title_data)
    if tmdb_seasons is None:
        return False, True, 0, {}
    season_counts = {
        s['season_number']: s.get('episode_count')
        for s in (title_data or {}).get('seasons', [])
        if isinstance(s, dict) and type(s.get('season_number')) is int and s['season_number'] >= 1
    }
    regular_tmdb = {s for s in tmdb_seasons if s >= 1}
    obs_by_season = {}
    default_conflict = False
    for s_num, ep_num in observed:
        obs_by_season.setdefault(s_num, set()).add(ep_num)
        if s_num not in regular_tmdb:
            default_conflict = True
        else:
            ep_cnt = season_counts.get(s_num)
            if type(ep_cnt) is int and ep_cnt > 0 and ep_num > ep_cnt:
                default_conflict = True
    default_exact_seasons = 0
    for s_num, eps in obs_by_season.items():
        ep_cnt = season_counts.get(s_num)
        if s_num in regular_tmdb and type(ep_cnt) is int and ep_cnt > 0 and len(eps) == ep_cnt and max(eps) == ep_cnt:
            default_exact_seasons += 1
    # Check if every regular TMDB season with known count is completely satisfied locally.
    default_has_gaps = default_conflict
    if not default_has_gaps:
        for s_num in regular_tmdb:
            ep_cnt = season_counts.get(s_num)
            if type(ep_cnt) is not int or ep_cnt <= 0:
                continue
            if len(obs_by_season.get(s_num, ())) < ep_cnt:
                default_has_gaps = True
                break
    return default_conflict, default_has_gaps, default_exact_seasons, season_counts


def evaluate_seasons_map(seasons_map, observed, today: date, buffer_days=1):
    """Compute fit, completion, and season-alignment metrics for a version's seasons_map."""
    obs_by_season = {}
    for s_num, ep_num in observed:
        obs_by_season.setdefault(s_num, set()).add(ep_num)

    valid_pairs = set()
    eligible_pairs = set()
    future_pairs = set()
    eligible_by_season = {}
    valid_by_season = {}

    for s_num, eps in seasons_map.items():
        if s_num < 1:
            continue
        v_set = valid_by_season.setdefault(s_num, set())
        e_set = eligible_by_season.setdefault(s_num, set())
        for ep in eps:
            ep_no = ep.get('episode_number')
            if type(ep_no) is not int or ep_no < 1:
                continue
            pair = (s_num, ep_no)
            valid_pairs.add(pair)
            v_set.add(ep_no)
            qual = eligibility(ep.get('air_date'), today, buffer_days)
            if qual == 'eligible':
                eligible_pairs.add(pair)
                e_set.add(ep_no)
            elif qual == 'future':
                future_pairs.add(pair)

    fits = observed.issubset(valid_pairs)
    extra_count = len(observed - valid_pairs)
    eligible_total = len(eligible_pairs)
    eligible_owned = len(observed & eligible_pairs)
    eligible_missing = len(eligible_pairs - observed)
    total_episodes = len(valid_pairs)

    observed_seasons = set(obs_by_season.keys())
    eligible_seasons = {s for s, eps in eligible_by_season.items() if eps}
    exact_seasons = 0
    for s_num, obs_eps in obs_by_season.items():
        v_set = valid_by_season.get(s_num)
        e_set = eligible_by_season.get(s_num)
        if not v_set or not obs_eps.issubset(v_set):
            continue
        # Season is exact if all eligible episodes in this season are owned (or if dates are unknown, all episodes in season are owned).
        if e_set:
            if e_set.issubset(obs_eps):
                exact_seasons += 1
        elif obs_eps == v_set:
            exact_seasons += 1

    all_observed_seasons_exact = bool(observed_seasons) and exact_seasons == len(observed_seasons)
    season_count_exact = bool(eligible_seasons) and observed_seasons == eligible_seasons
    fully_satisfied = eligible_total > 0 and fits and eligible_missing == 0

    return {
        'fits': fits,
        'extra_count': extra_count,
        'total_episodes': total_episodes,
        'eligible_total': eligible_total,
        'eligible_owned': eligible_owned,
        'eligible_missing': eligible_missing,
        'future_count': len(future_pairs),
        'exact_seasons': exact_seasons,
        'all_observed_seasons_exact': all_observed_seasons_exact,
        'season_count_exact': season_count_exact,
        'fully_satisfied': fully_satisfied,
        'season_counts': {s: len(eps) for s, eps in sorted(seasons_map.items())},
    }


def _candidate_rank(grp, metrics, observed_count):
    """Higher tuple wins."""
    return (
        1 if metrics['fully_satisfied'] else 0,
        1 if metrics['all_observed_seasons_exact'] else 0,
        metrics['exact_seasons'],
        -metrics['eligible_missing'],
        1 if metrics['season_count_exact'] else 0,
        _TYPE_PRIORITY.get(grp.get('type'), 0),
        -abs(metrics['eligible_total'] - observed_count),
        -metrics['total_episodes'],
        str(grp.get('id') or ''),
    )


def select_episode_group(groups, observed, title_data, today: date, buffer_days=1,
                         override=None, use_episode_groups=True, default_metrics=None):
    """Select the effective TMDB episode group (or None for TMDB default aired order).

    Returns None for default aired order, or a dict:
      {'id': str, 'name': str, 'type': int|None, 'seasons': dict, 'locked': bool}
    """
    normalized_groups = []
    for grp in groups or ():
        if not isinstance(grp, dict) or not grp.get('id'):
            continue
        seasons_map = normalize_seasons_map(grp.get('seasons'))
        if seasons_map:
            normalized_groups.append({
                'id': str(grp['id']),
                'name': str(grp.get('name') or ''),
                'type': grp.get('type'),
                'seasons': seasons_map,
            })

    # 1. Explicit manual lock always takes precedence.
    if isinstance(override, dict):
        mode = override.get('mode')
        if mode == 'default':
            return None
        if mode == 'group':
            target_id = str(override.get('episode_group_id') or '')
            matched = next((g for g in normalized_groups if g['id'] == target_id), None)
            if matched:
                return dict(matched, locked=True)
            return None

    if not use_episode_groups or not observed or not normalized_groups:
        return None

    default_conflict, default_has_gaps, default_exact_seasons, _ = default_conflict_and_baseline(observed, title_data)
    if default_metrics is not None:
        default_exact_seasons = max(default_exact_seasons, int(default_metrics.get('exact_seasons') or 0))
        if default_metrics.get('fully_satisfied'):
            default_has_gaps = False

    if not default_conflict and not default_has_gaps:
        return None

    evaluated = []
    for grp in normalized_groups:
        metrics = evaluate_seasons_map(grp['seasons'], observed, today, buffer_days)
        if not metrics['fits']:
            continue
        evaluated.append((grp, metrics))

    if not evaluated:
        return None

    if default_conflict:
        candidates = evaluated
    else:
        # Conservative rule when local episodes already fit inside TMDB default:
        # only auto-switch if an episode group is 100% satisfied (0 eligible gaps)
        # OR every locally observed season aligns cleanly to that group and beats default.
        candidates = [
            (grp, m) for grp, m in evaluated
            if m['fully_satisfied'] or (
                m['all_observed_seasons_exact']
                and m['eligible_total'] > 0
                and m['exact_seasons'] > default_exact_seasons
            )
        ]
        if not candidates:
            return None

    obs_count = len(observed)
    best_grp, _ = max(candidates, key=lambda pair: _candidate_rank(pair[0], pair[1], obs_count))
    return dict(best_grp, locked=False)
