"""Synthetic catalog benchmark; no real MoviePilot, Emby, or external network.

Run with the host's Python (SQLAlchemy + FastAPI), or pass --plugin-root to
compare an earlier extracted plugin. Timings include response serialization,
but not network transit, host shell startup, or a real browser paint.
"""
import argparse
import inspect
import json
import logging
from pathlib import Path
import statistics
import sys
import tempfile
import time
import types


def load_plugin(root):
    package = types.ModuleType('mediagaps')
    package.__path__ = [str(root)]
    sys.modules['mediagaps'] = package
    auth = types.ModuleType('app.api.dependencies.auth')
    auth.get_current_active_superuser = lambda: None
    sys.modules['app.api.dependencies.auth'] = auth
    logging.disable(logging.CRITICAL)


def generate(groups=2590, units=17047):
    """Comparable card/unit count to the diagnostic; all content is invented."""
    if groups < 2 or units < groups:
        raise ValueError('units must be >= groups >= 2')
    movie_groups = min(600, groups // 3)
    tv_groups = groups - movie_groups
    movie_units = movie_groups * 3
    base, remainder = divmod(units - movie_units, tv_groups)
    result, subscriptions = [], []
    for index in range(groups):
        is_movie = index < movie_groups
        count = 3 if is_movie else base + int(index - movie_groups < remainder)
        group_key = f'collection:{index + 1}' if is_movie else f'tv:{100000 + index}:1'
        rows = []
        for unit_index in range(count):
            media_id = str(1000 + index * 3 + unit_index) if is_movie else str(100000 + index)
            kind = 'movie' if is_movie else 'tv'
            key = f'themoviedb:{kind}:{media_id}' + ('' if is_movie else f':1:{unit_index + 1}')
            state = 'missing' if (index + unit_index) % 7 == 0 else ('unverified' if (index + unit_index) % 11 == 0 else 'owned')
            rows.append({'key': key, 'media_source': 'themoviedb', 'media_type': kind,
                         'media_id': media_id, 'title': f'示例电影 {index}-{unit_index}' if is_movie else f'示例剧集 {index}',
                         'year': 2000 + index % 27, 'date': '2020-01-01',
                         'season': None if is_movie else 1, 'episode': None if is_movie else unit_index + 1,
                         'inventory_state': state, 'eligibility': 'eligible',
                         'evidence_refs': [{'item_id': key, 'library_ids': ['synthetic']}] if state == 'owned' else [],
                         'ignored': False, 'covered': False})
        result.append({'key': group_key, 'title': f'示例合集 {index}' if is_movie else f'示例剧集 {index}',
                       'season': None if is_movie else 1, 'poster': None, 'historical': False, 'rows': rows})
        if index % 7 == 0:
            subscriptions.append({'id': index + 1, 'media_source': 'themoviedb', 'media_id': rows[0]['media_id'],
                                  'type': '电影' if is_movie else '电视剧', 'season': None if is_movie else 1,
                                  'state': '订阅中', 'start_episode': 1, 'total_episode': count,
                                  'best_version': 0})
    return result, subscriptions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plugin-root', type=Path, default=Path(__file__).resolve().parents[1] / 'plugins.v3/mediagaps')
    parser.add_argument('--emit-fixture', type=Path)
    parser.add_argument('--groups', type=int, default=2590)
    parser.add_argument('--units', type=int, default=17047)
    args = parser.parse_args()
    load_plugin(args.plugin_root.resolve())
    from sqlalchemy import create_engine
    from mediagaps.api import API
    from mediagaps.config import DEFAULTS
    from mediagaps.services.coverage import SubscriptionCoverage
    from mediagaps.storage.store import Store
    rows, subscriptions = generate(args.groups, args.units)

    class Reader:
        calls = 0
        def list_all(self):
            self.calls += 1
            return subscriptions

    reader = Reader()
    actor = types.SimpleNamespace(id=1, name='benchmark', is_superuser=True)
    with tempfile.TemporaryDirectory(prefix='mediagaps-catalog-') as directory:
        engine = create_engine('sqlite:///' + str(Path(directory) / 'benchmark.sqlite'))
        store = Store(engine)
        active = {'generation': 'synthetic', 'inventory_generation': 'synthetic', 'metadata_complete': True,
                  'coverage': 'complete', 'observed_at': '2026-11-16T00:00:00Z', 'libraries': []}
        with store.transaction() as tx:
            tx.put('state', 'active', active)
            for group in rows:
                tx.put('groups:synthetic', group['key'], group)

        modern = 'background_only' in inspect.signature(SubscriptionCoverage).parameters
        def runtime():
            kwargs = {'store': store, 'scope_id': 'benchmark', 'background_only': True} if modern else {}
            coverage = SubscriptionCoverage(reader, **kwargs)
            plugin = types.SimpleNamespace(store=store, config=dict(DEFAULTS),
                context={'scope_id': 'benchmark', 'ignore_revision': 1}, coverage=coverage,
                _catalog_cache=None, _raw_groups_cache=None, _summary_cache=None, _quick_sub_rev=0)
            return plugin, API(plugin)

        plugin, api = runtime()
        if modern:
            # Equivalent to the scheduler having read the subscription snapshot.
            plugin.coverage.accept_snapshot(subscriptions)

        def measure(api):
            started = time.perf_counter()
            envelope = api.report_catalog(user=actor)
            payload = envelope.model_dump_json().encode('utf-8')
            return (time.perf_counter() - started) * 1000, payload, envelope.data['result']

        cold_ms, payload, catalog = measure(api)
        warm = [measure(api)[0] for _ in range(5)]
        reads_before_restart = reader.calls
        plugin, restarted = runtime()
        restart_ms, _, _ = measure(restarted)
        output = {'kind': 'synthetic_offline', 'plugin_root': str(args.plugin_root),
                  'groups': len(rows), 'units': sum(len(row['rows']) for row in rows),
                  'subscriptions': len(subscriptions), 'cold_ms': round(cold_ms, 2),
                  'warm_median_ms': round(statistics.median(warm), 2),
                  'warm_max_ms': round(max(warm), 2), 'restart_ms': round(restart_ms, 2),
                  'payload_bytes': len(payload), 'host_reads_during_restart': reader.calls - reads_before_restart}
        if args.emit_fixture:
            args.emit_fixture.parent.mkdir(parents=True, exist_ok=True)
            args.emit_fixture.write_text(json.dumps(catalog, ensure_ascii=False), encoding='utf-8')
        print(json.dumps(output, ensure_ascii=False, indent=2))
        engine.dispose()


if __name__ == '__main__':
    main()
