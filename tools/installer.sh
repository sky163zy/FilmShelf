#!/bin/bash
# Build and audit the installer without modifying /Applications.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $# -gt 1 || ($# -eq 1 && "$1" != --public) ]]; then
    echo "Usage: ./tools/installer.sh [--public]" >&2
    exit 2
fi
if [[ ${1:-} == --public ]]; then
    app='FilmShelf.app'
    identifier='io.github.sky163zy.FilmShelf'
    output="$PWD/.build/public"
else
    app='富士胶片库.app'
    identifier='local.filmshelf.xt3'
    output="$PWD"
fi
source_app="$output/$app"
version=$(plutil -extract CFBundleShortVersionString raw -o - "$source_app/Contents/Info.plist")
test "$(plutil -extract CFBundleIdentifier raw -o - "$source_app/Contents/Info.plist")" = "$identifier"
codesign --verify --deep --strict "$source_app"
mkdir -p .build
work=$(mktemp -d "$PWD/.build/installer-XXXXXX")
base="富士胶片库-$version-Mac"
if [[ ${1:-} == --public ]]; then
    base="FilmShelf-$version-macOS-arm64"
fi
mkdir -m 755 "$work/root"
ditto --noextattr --noqtn "$source_app" "$work/root/$app"
pkgbuild --analyze --root "$work/root" "$work/components.plist"
python3 -I -S -B - "$work/components.plist" "$app" <<'PY'
from pathlib import Path
import plistlib, sys, unicodedata
path = Path(sys.argv[1])
items = plistlib.loads(path.read_bytes())
assert len(items) == 1 and unicodedata.normalize('NFC',items[0]['RootRelativeBundlePath']) == sys.argv[2]
items[0].update(BundleIsRelocatable=False, BundleOverwriteAction='upgrade', BundleIsVersionChecked=True)
path.write_bytes(plistlib.dumps(items))
PY
pkgbuild --root "$work/root" --install-location /Applications \
    --identifier "$identifier.installer" --version "$version" \
    --component-plist "$work/components.plist" --ownership recommended "$work/$base.pkg"
pkgutil --expand-full "$work/$base.pkg" "$work/unpacked"
copy="$work/unpacked/Payload/$app"
codesign --verify --deep --strict --verbose "$copy"
diff -qr "$source_app" "$copy"
python3 -I -S -B - "$copy" "$version" "$identifier" <<'PY'
from pathlib import Path
from subprocess import check_output
from xml.etree import ElementTree
import json, sqlite3, sys
app = Path(sys.argv[1])
manifest = ElementTree.parse(app.parents[1]/'PackageInfo').getroot()
assert manifest.get('install-location') == '/Applications' and manifest.get('version') == sys.argv[2]
assert manifest.get('identifier') == sys.argv[3]+'.installer'
res = app / 'Contents/Resources'
env = dict(PATH='/nonexistent', PYTHONPATH='/missing', PYTHONHOME='/missing', LC_ALL='C')
info = json.loads(check_output([app/'Contents/MacOS/FilmUSB','-I','-S','-B',res/'camera/bridge.py'],
                   env=env, cwd='/', text=True, input='{"action":"diagnose"}'))
sync = json.loads(check_output([app/'Contents/MacOS/FilmUSB','-I','-S','-B',res/'syncfx/cli.py','--check'],env=env,cwd='/'))
assert sync['sections'] >= 11 and not list(app.rglob('library.json'))
profiles = json.loads((res/'camera/profiles.json').read_bytes())
assert info['ok'] and info['profiles']==profiles and len(profiles)>=27
assert all(profiles[m]['count']==7 for m in ['X-T2','X-T20','X-T3'])
db = sqlite3.connect((res/'recipes.sqlite').as_uri()+'?mode=ro&immutable=1', uri=True)
assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
catalog = [json.loads(r) for r, in db.execute('SELECT json FROM recipes')]
models = {m for m, in db.execute('SELECT model FROM cameras')}
db.close()
photos = {p.stem for p in (res/'UI/photos').glob('*.jpg') if p.stat().st_size}
if sys.argv[3]=='io.github.sky163zy.FilmShelf':
    assert len(catalog)==len(photos)==8 and len(models)==60
    assert all(r.get('original') is True and r['author']=='FilmShelf' and r['id'].startswith('shelf-') for r in catalog)
    assert {r['id'] for r in catalog} == photos
    assert not any(r['photoURL'] for r in catalog)
else:
    assert len(catalog)>=459 and len(photos)>=425 and len(models)>=62
assert all(r['photoID'] in photos and r['name'] and r['zh'] for r in catalog)
assert set(profiles)<=models
assert all((res/'docs'/p).is_file() for p in ('SOURCES.md','DISCLAIMER.md'))
assert (res/'camera/vendor/libusb-1.0.dylib').is_file() and not list(app.rglob('*.dll'))
assert not list(app.rglob('*.RAF')) and not list(app.rglob('test_*.py'))
print(f"PASS unpacked {manifest.get('version')}: {len(catalog)} recipes, {len(photos)} photos, {len(models)} camera filters, {len(profiles)} USB profiles, CPython {info['python']}")
PY
ditto -c -k --keepParent --noqtn --noextattr "$work/root/$app" "$work/$base.zip"
unzip -tq "$work/$base.zip"
mv "$work/$base.pkg" "$work/$base.zip" "$output/"
shasum -a 256 "$output/$base.pkg" "$output/$base.zip"
