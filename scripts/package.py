"""Reproducible repository archive; not a MoviePilot Release installation bundle."""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT=Path(__file__).resolve().parents[1]
version=json.loads((ROOT/'package.v3.json').read_text(encoding='utf-8'))['MediaGaps']['version']
out=ROOT/'dist'
out.mkdir(exist_ok=True)
target=out/f'MediaGaps-{version}-repository.zip'
roots=['plugins.v3','frontend/mediagaps/src','frontend/mediagaps/scripts','tests','scripts','docs','.github']
files=[ROOT/n for n in ['README.md','CHANGELOG.md','package.v3.json','.gitignore','.gitattributes','frontend/mediagaps/package.json','frontend/mediagaps/pnpm-lock.yaml','frontend/mediagaps/pnpm-workspace.yaml','frontend/mediagaps/tsconfig.json','frontend/mediagaps/vite.config.ts','frontend/mediagaps/index.html']]
for root in roots:
    files.extend(p for p in (ROOT/root).rglob('*') if p.is_file()
                 and '__pycache__' not in p.parts and p.suffix not in ('.pyc','.docx')
                 and not (p.parent == ROOT/'docs' and p.name.startswith('MediaGaps_开发交接_')))
with ZipFile(target,'w',compression=ZIP_DEFLATED,compresslevel=9) as z:
    for p in sorted(set(files)):
        if not p.exists():continue
        info=ZipInfo(p.relative_to(ROOT).as_posix(),date_time=(2026,11,11,0,0,0))
        info.compress_type=ZIP_DEFLATED
        info.external_attr=0o644<<16
        z.writestr(info,p.read_bytes())
checksum=hashlib.sha256(target.read_bytes()).hexdigest()
(out/(target.name+'.sha256')).write_text(f'{checksum}  {target.name}\n',encoding='ascii')
print(target)
print('SHA256 '+checksum)
