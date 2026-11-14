"""Record local POC capability evidence in the plugin-owned database.

This is an offline operator tool, not a plugin API. It only writes the
mediagaps_capability table; it never touches Emby or MP subscriptions.
Use it after a POC has actually produced evidence, never to bypass one.
"""
import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--database', required=True, help='MediaGaps plugin.db absolute path')
    parser.add_argument('--name', required=True)
    parser.add_argument('--status', choices=('verified', 'unverified', 'unavailable'), default='verified')
    parser.add_argument('--reason', default='')
    parser.add_argument('--fingerprint', default='')
    parser.add_argument('--evidence', default='{}', help='JSON object with POC id, date and evidence path')
    args = parser.parse_args()
    try:
        evidence = json.loads(args.evidence)
    except json.JSONDecodeError as exc:
        raise SystemExit(f'invalid --evidence JSON: {exc}')
    path = Path(args.database)
    if not path.is_file():
        raise SystemExit(f'database not found: {path}')
    now = datetime.now(timezone.utc).isoformat()
    con = sqlite3.connect(str(path))
    try:
        con.execute('''CREATE TABLE IF NOT EXISTS mediagaps_capability (
            name VARCHAR(160) PRIMARY KEY, status VARCHAR(32) NOT NULL,
            reason TEXT, evidence TEXT, fingerprint VARCHAR(128), updated_at VARCHAR(40))''')
        con.execute('''INSERT INTO mediagaps_capability(name,status,reason,evidence,fingerprint,updated_at)
            VALUES(?,?,?,?,?,?)
            ON CONFLICT(name) DO UPDATE SET status=excluded.status,reason=excluded.reason,
            evidence=excluded.evidence,fingerprint=excluded.fingerprint,updated_at=excluded.updated_at''',
                    (args.name, args.status, args.reason, json.dumps(evidence, ensure_ascii=False), args.fingerprint, now))
        con.commit()
    finally:
        con.close()
    print(f'{args.name}: {args.status} recorded in {path}')


if __name__ == '__main__':
    main()
