"""Synthetic 100k-item storage/domain benchmark (offline, ignored output)."""
import argparse
import json
import sys
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests' / 'v3' / 'mediagaps'))
import bootstrap  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from mediagaps.storage.store import Store  # noqa: E402
from mediagaps.domain.models import build_inventory  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--count', type=int, default=100000)
    parser.add_argument('--database', default=str(ROOT / '.test-data' / 'benchmark-100k.db'))
    args = parser.parse_args()
    path = Path(args.database)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    store = Store(create_engine('sqlite:///' + str(path).replace('\\', '/')))
    tracemalloc.start()
    started = time.perf_counter()
    with store.transaction() as tx:
        for index in range(args.count):
            tx.put('items:bench', str(index), {
                'Id': str(index), 'Type': 'Movie', 'ProviderIds': {'Tmdb': str(100000 + index)},
                'server_id': 'bench', 'library_ids': ['a'], 'IsFolder': False,
                'LocationType': 'FileSystem', 'observed_at': '2026-11-13T00:00:00+00:00',
            })
    write_seconds = time.perf_counter() - started
    read_started = time.perf_counter()
    items, offset = [], 0
    while True:
        page = store.list('items:bench', 1000, offset)
        if not page:
            break
        items.extend(page)
        offset += len(page)
    read_seconds = time.perf_counter() - read_started
    build_started = time.perf_counter()
    inventory = build_inventory(items, complete=True, emby_version='4.10.2.0')
    build_seconds = time.perf_counter() - build_started
    current, peak = tracemalloc.get_traced_memory()
    print(json.dumps({
        'count': args.count, 'write_seconds': round(write_seconds, 3),
        'read_seconds': round(read_seconds, 3), 'build_seconds': round(build_seconds, 3),
        'owned_units': len(inventory.evidence), 'peak_mib': round(peak / 1048576, 1),
        'database_mib': round(path.stat().st_size / 1048576, 1),
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
