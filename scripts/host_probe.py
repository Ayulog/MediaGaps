"""Read source fingerprints only; no host imports or credential/config reads."""
import argparse
import hashlib
import json
import platform
from pathlib import Path

parser=argparse.ArgumentParser()
parser.add_argument('--host-source',required=True)
parser.add_argument('--output',required=True)
args=parser.parse_args()
root=Path(args.host_source)
names=['version.py','app/sdk/plugin/base.py','app/sdk/database.py','app/sdk/scheduler.py',
       'app/api/dependencies/auth.py','app/sdk/queries.py','app/chain/subscribe/create.py',
       'app/modules/emby/emby.py','app/chain/tmdb.py']
data={'evidence_level':'local_source_only','python_used_for_probe':platform.python_version(),
      'runtime_poc':'not_executed','files':{}}
for name in names:
    p=root/name
    data['files'][name]={'exists':p.is_file(),'sha256':hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None}
Path(args.output).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print('Source probe saved; no live service access performed.')
