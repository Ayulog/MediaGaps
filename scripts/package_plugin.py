"""Build a manual MoviePilot plugin bundle.

The zip contains a top-level ``mediagaps/`` directory plus the plugin
``package.v3.json`` metadata. Extract it under MoviePilot's
``app/plugins/`` directory (or use the repository as a plugin source) and
reload MoviePilot. It is not a Git release artifact.
"""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'plugins.v3' / 'mediagaps'
VERSION = json.loads((ROOT / 'package.v3.json').read_text(encoding='utf-8'))['MediaGaps']['version']
OUT = ROOT / 'dist'
OUT.mkdir(exist_ok=True)
TARGET = OUT / f'MediaGaps-{VERSION}-plugin.zip'

files = []
for path in SOURCE.rglob('*'):
    if not path.is_file():
        continue
    if '__pycache__' in path.parts or path.suffix == '.pyc':
        continue
    files.append((path, f'mediagaps/{path.relative_to(SOURCE).as_posix()}'))
files.append((ROOT / 'package.v3.json', 'package.v3.json'))

with ZipFile(TARGET, 'w', compression=ZIP_DEFLATED, compresslevel=9) as archive:
    for path, name in sorted(files, key=lambda item: item[1]):
        info = ZipInfo(name, date_time=(2026, 11, 14, 0, 0, 0))
        info.compress_type = ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        archive.writestr(info, path.read_bytes())

checksum = hashlib.sha256(TARGET.read_bytes()).hexdigest()
(TARGET.with_name(TARGET.name + '.sha256')).write_text(f'{checksum}  {TARGET.name}\n', encoding='ascii')
print(TARGET)
print('SHA256 ' + checksum)
