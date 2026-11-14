"""Export a completed recheck from a plugin-owned SQLite database, strictly read-only.

Personal media titles stay in the explicitly selected output directory, not in Git.
"""
import argparse
import csv
import json
import sqlite3
from collections import Counter
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',required=True,type=Path)
    parser.add_argument('--output-directory',required=True,type=Path)
    parser.add_argument('--baseline-generation',help='Compare against an earlier retained report generation instead of the immediate source report.')
    args=parser.parse_args()
    with sqlite3.connect(args.database.resolve().as_uri()+'?mode=ro',uri=True) as connection:
        connection.execute('PRAGMA query_only=ON')
        def records(namespace):
            return [json.loads(r[0]) for r in connection.execute(
                'SELECT data FROM mediagaps_record WHERE namespace=? ORDER BY key',(namespace,))]
        active=json.loads(connection.execute(
            "SELECT data FROM mediagaps_record WHERE namespace='state' AND key='active'").fetchone()[0])
        task=next(t for t in records('tasks') if t['generation']==active['generation'])
        if (task['kind']!='target_refresh' or task['state']!='SUCCEEDED'
                or (active.get('negative_evidence') or {}).get('method')!='two-pass-global-items-v2'):
            raise SystemExit('The active report is not a completed target recheck.')
        def units(generation):
            return {r['key']:r for g in records('groups:'+generation) if not g['historical'] for r in g['rows']}
        baseline=args.baseline_generation or task['source_generation']
        before=units(baseline);after=units(task['generation'])
        if not before:
            raise SystemExit('The baseline report is absent or contains no active units.')
        targets={k:r for k,r in before.items() if r['eligibility']=='eligible' and r['inventory_state']=='unverified'}
        eligible={k:r for k,r in after.items() if r['eligibility']=='eligible'}
        counts=Counter(r['inventory_state'] for r in eligible.values())
        if sum(counts.values())!=len(eligible): raise SystemExit('Count invariant failed.')
        if any(not r.get('absence_evidence') for r in eligible.values() if r['inventory_state']=='missing'):
            raise SystemExit('Missing target without negative evidence.')
        summary={'baseline_generation':baseline,'report_generation':task['generation'],
                 'original_targets':len(targets),'target_outcomes':dict(Counter(after[k]['inventory_state'] if k in after else 'not_in_report' for k in targets)),
                 'expected':len(eligible),'states':dict(counts),'requests':task['requests'],
                 'completed_at':task['recheck_completed'],'subscription_actions':len(records('actions'))}
        diagnostic=json.loads(connection.execute(
            'SELECT data FROM mediagaps_record WHERE namespace=? AND key=?',('diagnostics',task['generation'])).fetchone()[0])
        summary['diagnostics']=dict(Counter(d['code'] for d in diagnostic['items']))
        output=args.output_directory.resolve();output.mkdir(parents=True,exist_ok=True)
        with (output/'recheck-targets.csv').open('w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.writer(stream)
            writer.writerow(['target_key','title','media_type','tmdb_id','season','episode','before','after','reasons','negative_evidence_time'])
            for key,old in sorted(targets.items()):
                row=after.get(key,{})
                writer.writerow([key,old.get('title',''),old['media_type'],old['media_id'],old.get('season'),old.get('episode'),
                                 old['inventory_state'],row.get('inventory_state','not_in_report'),
                                 '|'.join(row.get('diagnostic_codes',[])),row.get('absence_evidence',{}).get('observed_at','')])
        (output/'recheck-summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(summary,ensure_ascii=False))


if __name__=='__main__':main()
