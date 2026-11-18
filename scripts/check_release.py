"""Offline release checks; never connects to a live MoviePilot service."""
import ast
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[1]
entry=ROOT/'plugins.v3/mediagaps'
index=json.loads((ROOT/'package.v3.json').read_text(encoding='utf-8'))['MediaGaps']
tree=ast.parse((entry/'__init__.py').read_text(encoding='utf-8'))
plugin=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='MediaGaps')
version=next(ast.literal_eval(n.value) for n in plugin.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='plugin_version' for t in n.targets))
assert index['version']==version
assert json.loads((ROOT/'frontend/mediagaps/package.json').read_text())['version']==version
assert 'v'+version in index['history']
assert index['release'] is False
assets=entry/'dist/assets'
assert (assets/'remoteEntry.js').is_file()
visited = set()
def check_asset(name):
    if name in visited:
        return
    visited.add(name)
    path = assets / name
    assert path.is_file(), f'Missing frontend import: {name}'
    if path.suffix == '.js':
        for dependency in re.findall(r'''["']\./([^"']+\.(?:js|css))["']''', path.read_text(encoding='utf-8')):
            check_asset(dependency)
check_asset('remoteEntry.js')
for path in entry.rglob('*.py'): ast.parse(path.read_text(encoding='utf-8'))
for path in assets.glob('*.css'):
    css=path.read_text(encoding='utf-8')
    assert '[data-v-' in css
    assert not re.search(r'(?:^|})\s*(?:html|body|:root|\*|\.v-|\.mdi-)[^{]*\{',css,re.M)
print(f'Release structure, Python syntax, versions, frontend import graph ({len(visited)} assets) and CSS: PASS ({version})')
