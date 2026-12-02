"""Read-only, desensitized view of the published diagnostics.

The raw diagnostic list is intentionally small and machine-oriented.  This view
groups entries by their root cause so the user can repair source metadata in
Emby, without MediaGaps writing to Emby or guessing identities from names.
No media path, stream URL or credential is read or returned here.
"""
from collections import Counter, OrderedDict
from ..domain.models import season_mismatch_diagnostics, extract_tmdb_ids

IDENTITY_CODES = {'IDENTITY_UNVERIFIED', 'SERIES_IDENTITY_UNVERIFIED'}
NUMBERING_CODES = {'NUMBERING_SUSPECT', 'SEASON_NOT_IN_TMDB'}
CODE_LABELS = {
    'IDENTITY_UNVERIFIED': '身份不明',
    'SERIES_IDENTITY_UNVERIFIED': '整剧身份无法关联',
    'NUMBERING_SUSPECT': '季集编号异常',
    'SEASON_NOT_IN_TMDB': 'TMDB 无此季号',
}


def _tmdb_values(item):
    return extract_tmdb_ids(item)


def _item_view(item_id, code, item, libraries):
    item = item or {}
    library_ids = sorted({str(x) for x in item.get('library_ids', [])})
    tmdb = _tmdb_values(item)
    return {
        'item_id': str(item_id),
        'diagnostic_code': code,
        'missing_item': not bool(item),
        'type': item.get('Type'),
        'title': item.get('Name') or '',
        'year': item.get('ProductionYear'),
        'tmdb': tmdb[0] if len(tmdb) == 1 else (','.join(tmdb) if len(tmdb) > 1 else None),
        'tmdb_values': tmdb,
        'series_id': str(item['SeriesId']) if item.get('SeriesId') is not None else None,
        'season': item.get('ParentIndexNumber'),
        'episode': item.get('IndexNumber'),
        'index_number_end': item.get('IndexNumberEnd'),
        'library_ids': library_ids,
        'libraries': [libraries.get(x, x) for x in library_ids],
    }


def _series_view(series_id, item, libraries):
    if not item:
        return None
    view = _item_view(series_id, 'SERIES_IDENTITY_UNVERIFIED', item, libraries)
    view.pop('diagnostic_code', None)
    view.pop('series_id', None)
    return view


def _identity_reason(series, members):
    if series and series.get('missing_item'):
        return '该单集引用的 SeriesId 未出现在本次库存中，无法确认真实所属剧集。'
    if series:
        values = series.get('tmdb_values') or []
        if not values:
            return '该剧条目没有可用的 TMDB ID，不能确定它对应哪部作品。'
        if len(values) > 1:
            return '该剧条目包含多个 TMDB ID，无法唯一确定整剧身份。'
        return '该剧身份存在疑点，当前不能把它当作可靠整剧。'
    return '该条目没有唯一可用的 TMDB 身份，无法确定它对应哪部作品。'


def _identity_suggestion(series):
    if series and series.get('missing_item'):
        return '核对单集的 SeriesId 或重新识别所属剧集；不要用单集 TMDB ID 代替整剧身份。修正后重新执行全库目标复查。'
    if series:
        return '在 Emby 中为该剧补全唯一正确的 TMDB ID，或删除重复身份；不要按片名或年份猜测。修正后重新执行全库目标复查。'
    return '在 Emby 中补全唯一正确的 TMDB ID 或重新识别该条目；插件只读展示，不写回。修正后重新执行全库目标复查。'


def _numbering_reason(members, tmdb_seasons=None):
    if any(m.get('diagnostic_code') == 'SEASON_NOT_IN_TMDB' for m in members):
        hint = (f"（TMDB 仅有第 {'、'.join(str(s) for s in tmdb_seasons)} 季）"
                if tmdb_seasons else '（TMDB 无对应正片季）')
        return f'Emby 中存在该季条目，但 TMDB 上不存在对应季号{hint}；常见于 Netflix/TVDB 分部季号与 TMDB 不一致，已阻断该剧缺集推断以避免误报。'
    episodes = [m for m in members if m.get('type') == 'Episode']
    if any(m.get('episode') == 0 for m in episodes):
        return '存在 SxxE00 条目（常见于特典、花絮或错误编号）；当前规则会阻断该季的否定推断。'
    if any(m.get('episode') is None for m in episodes):
        return '存在缺少集号的单集，无法判断它对应哪一集。'
    if any(m.get('index_number_end') is not None and not isinstance(m.get('index_number_end'), int) for m in episodes):
        return '存在异常的跨集末号，不能安全展开为连续集。'
    return '季集编号不符合当前规则（倒序、超大区间、跨季或非整数），该季的否定推断被阻断。'


def _numbering_suggestion(members):
    if any(m.get('diagnostic_code') == 'SEASON_NOT_IN_TMDB' for m in members):
        return '请在 Emby 中按 TMDB 的季集划分整理或重新识别季号（也可配合影视库整理工具处理），修正后重新执行全库目标复查。'
    episodes = [m for m in members if m.get('type') == 'Episode']
    if any(m.get('episode') == 0 for m in episodes):
        return '确认这些 SxxE00 是否为特典/花絮；如是，请在 Emby 中改到 Season 0 或标记为特典。修正后重新执行全库目标复查。'
    return '核对 Emby 中的季集编号；必要时修正为可靠的整数区间。插件不会按片名或猜测编号生成缺口。'


def build_suspects(store):
    active = store.get('state', 'active')
    if not active:
        return None
    generation = active['generation']
    inventory_generation = active.get('inventory_generation', generation)
    diagnostics = list((store.get('diagnostics', generation, {'items': []}) or {}).get('items', []))
    libraries = {str(x.get('id')): x.get('name', '') for x in active.get('libraries', [])}
    cache = {}
    if hasattr(store, 'records_with_prefixes'):
        existing_mismatch_ids = {
            str(d.get('item_id')) for d in diagnostics
            if isinstance(d, dict) and d.get('code') == 'SEASON_NOT_IN_TMDB'
        }
        server_version = (active.get('server') or {}).get('version')
        for tkey, doc in store.records_with_prefixes('title_items:' + inventory_generation, ('themoviedb:tv:',)):
            items = (doc or {}).get('items') or ()
            if not items:
                continue
            cache_rec = store.get('cache:metadata', 'title:' + tkey)
            title_data = (cache_rec or {}).get('value') if isinstance(cache_rec, dict) else None
            media_id = tkey.split(':')[-1]
            extra_seasons = set()
            for _, grp in store.records_with_prefixes('groups:' + generation, (f'tv:{media_id}:',)):
                if isinstance(grp, dict) and grp.get('episode_group'):
                    if type(grp.get('season')) is int and grp['season'] >= 1:
                        extra_seasons.add(grp['season'])
                    eg_id = str(grp['episode_group'].get('id') or '')
                    if eg_id:
                        eg_rec = store.get('cache:metadata', f'episode_groups:{media_id}')
                        eg_list = (eg_rec or {}).get('value') if isinstance(eg_rec, dict) else None
                        for eg in (eg_list or ()):
                            if isinstance(eg, dict) and str(eg.get('id')) == eg_id:
                                extra_seasons.update(int(k) for k in (eg.get('seasons') or {}).keys())
            for diag in season_mismatch_diagnostics(items, title_data, server_version, extra_allowed_seasons=extra_seasons or None):
                iid = diag['item_id']
                cache.setdefault(iid, diag['_item'])
                if iid not in existing_mismatch_ids:
                    existing_mismatch_ids.add(iid)
                    diagnostics.append({k: v for k, v in diag.items() if k != '_item'})

    def get_item(item_id):
        if item_id not in cache:
            cache[item_id] = store.get('items:' + inventory_generation, item_id)
        return cache[item_id]

    groups = OrderedDict()
    counts = Counter()
    seen_members = set()
    for diag in diagnostics:
        if not isinstance(diag, dict) or diag.get('item_id') is None:
            continue
        item_id = str(diag['item_id'])
        code = str(diag.get('code') or 'UNKNOWN')
        counts[code] += 1
        if (code, item_id) in seen_members:
            continue
        seen_members.add((code, item_id))
        item = get_item(item_id)
        if code in IDENTITY_CODES:
            if code == 'SERIES_IDENTITY_UNVERIFIED':
                root = str((item or {}).get('SeriesId') or item_id)
                root_kind = 'series'
            else:
                root_kind = 'series' if (item or {}).get('Type') == 'Series' else ('movie' if (item or {}).get('Type') == 'Movie' else 'item')
                root = item_id
            group_kind = 'identity'
            group_key = f'identity:{root_kind}:{root}'
        elif code in NUMBERING_CODES:
            root = str((item or {}).get('SeriesId') or item_id)
            season = (item or {}).get('ParentIndexNumber')
            group_key = f'numbering:{root}:{season if season is not None else "-"}'
            group_kind, root_kind = 'numbering', 'series'
        else:
            root = item_id
            group_kind = 'other'
            root_kind = 'series' if (item or {}).get('Type') in ('Series', 'Episode') else 'movie'
            group_key = f'{code}:{item_id}'
        group = groups.setdefault(group_key, {
            'id': group_key, 'kind': group_kind, 'root_item_id': root, 'codes': [],
            'members': [], 'series': None, 'title': '', 'year': None,
            'media_type': 'tv' if root_kind == 'series' else 'movie',
            'tmdb': None, 'tmdb_values': [], 'tmdb_seasons': None, 'library_ids': [], 'libraries': [],
            'affected_episodes': 0, 'affected_seasons': [],
        })
        if diag.get('tmdb_seasons') is not None and group.get('tmdb_seasons') is None:
            group['tmdb_seasons'] = list(diag['tmdb_seasons'])
        if code not in group['codes']:
            group['codes'].append(code)
        member = _item_view(item_id, code, item, libraries)
        group['members'].append(member)
        if root_kind == 'series':
            series_id = member.get('series_id') or root
            if series_id:
                group['series'] = _series_view(series_id, get_item(series_id), libraries)
            if group['series']:
                group['title'] = group['series'].get('title') or ''
                group['year'] = group['series'].get('year')
                group['tmdb'] = group['series'].get('tmdb')
                group['tmdb_values'] = group['series'].get('tmdb_values') or []
                group['library_ids'] = sorted(set(group['library_ids']) | set(group['series'].get('library_ids') or []))
        if not group['title']:
            group['title'] = member.get('title') or ''
            group['year'] = member.get('year')
            group['tmdb'] = member.get('tmdb')
            group['tmdb_values'] = member.get('tmdb_values') or []
        group['library_ids'] = sorted(set(group['library_ids']) | set(member.get('library_ids') or []))
        if member.get('type') == 'Episode':
            group['affected_episodes'] += 1
            season = member.get('season')
            if isinstance(season, int) and season not in group['affected_seasons']:
                group['affected_seasons'].append(season)

    result = []
    for group in groups.values():
        group['affected_items'] = len(group['members'])
        group['affected_seasons'] = sorted(group['affected_seasons'])
        group['libraries'] = [libraries.get(x, x) for x in group['library_ids']]
        if group['kind'] == 'identity':
            orphan = group['series'] is None and any(m.get('series_id') for m in group['members'])
            if orphan:
                group['reason'] = '该单集引用的 SeriesId 未出现在本次库存中，无法确认真实所属剧集。'
                group['suggestion'] = '核对单集的 SeriesId 或重新识别所属剧集；不要用单集 TMDB ID 代替整剧身份。修正后重新执行全库目标复查。'
            else:
                group['reason'] = _identity_reason(group['series'], group['members'])
                group['suggestion'] = _identity_suggestion(group['series'])
            group['label'] = '身份疑点'
        elif group['kind'] == 'numbering':
            group['reason'] = _numbering_reason(group['members'], group.get('tmdb_seasons'))
            group['suggestion'] = _numbering_suggestion(group['members'])
            group['label'] = '编号疑点'
        else:
            group['reason'] = '该条目存在库存或存在性诊断，需核对源端元数据。'
            group['suggestion'] = '在 Emby 中核对条目类型、身份和字段；插件只读展示，不写回。'
            group['label'] = '其他疑点'
        group['code_labels'] = [CODE_LABELS.get(c, c) for c in group['codes']]
        result.append(group)

    result.sort(key=lambda g: (0 if g['kind'] == 'identity' else 1 if g['kind'] == 'numbering' else 2,
                               -g['affected_items'], g['title']))
    return {
        'generation': generation,
        'inventory_generation': inventory_generation,
        'observed_at': active.get('observed_at'),
        'diagnostics_total': len(diagnostics),
        'counts': dict(counts),
        'code_labels': CODE_LABELS,
        'summary': {
            'identity_roots': sum(g['kind'] == 'identity' for g in result),
            'numbering_roots': sum(g['kind'] == 'numbering' for g in result),
            'other_roots': sum(g['kind'] == 'other' for g in result),
            'affected_items': sum(g['affected_items'] for g in result),
            'affected_episodes': sum(g['affected_episodes'] for g in result),
            'affected_seasons': len({(g['root_item_id'], s) for g in result for s in g['affected_seasons']}),
            'missing_items': sum(m.get('missing_item') for g in result for m in g['members']),
        },
        'groups': result,
    }
