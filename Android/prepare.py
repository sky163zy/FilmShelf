"""Generate separate offline assets. No network access or user state in the build."""
from pathlib import Path
from zipfile import ZipFile
import json
import re
import shutil
import sqlite3
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / 'build/generated'


def stage(edition, dest):
    if edition == 'shared':
        py = OUT / 'python'
        py.mkdir(parents=True, exist_ok=True)
        for name in ('bridge.py', 'legacy.py'):
            shutil.copyfile(ROOT / 'camera' / name, py / name)
        vendor = ROOT / 'camera/vendor'
        (py / 'vendor').mkdir(exist_ok=True)
        shutil.copyfile(vendor / 'xt3.yaml', py / 'vendor/xt3.yaml')
        with ZipFile(vendor / 'modules.zip') as archive:
            archive.extractall(py)
        (py / 'syncfx').mkdir(exist_ok=True)
        for module in (ROOT / 'syncfx').glob('*.py'):
            shutil.copyfile(module, py / 'syncfx' / module.name)
        for name in ('SOURCES.md','DISCLAIMER.md'):
            shutil.copyfile(ROOT / 'docs' / name, dest / name)
        shutil.copytree(ROOT / 'camera/LICENSES', dest / 'licenses')
        ui = dest / 'ui'
        ui.mkdir()
        for name in ('model.js','style.css','cameras.css','ui.js','cameras.js','library.js'):
            shutil.copyfile(ROOT / 'App' / name, ui / name)
        return
    if edition == 'community':
        sys.path.insert(0, str(ROOT / 'tools'))
        from public_library import build
        source = dest.parent / 'examples'
        build(source)
    elif edition == 'full':
        import os
        source = Path(os.environ.get('FILMSHELF_LIBRARY', ROOT / 'Library')).resolve()
    else:
        raise ValueError(edition)
    db = sqlite3.connect((source / 'recipes.sqlite').as_uri() + '?mode=ro&immutable=1', uri=True)
    rows = [json.loads(r) for r, in db.execute('SELECT json FROM recipes ORDER BY rowid')]
    families = {}
    for family, model in db.execute('SELECT family, model FROM cameras ORDER BY rowid'):
        families.setdefault(family, []).append(model)
    db.close()
    if edition == 'community':
        assert len(rows) == 8 and all(r['original'] and r['author']=='FilmShelf' for r in rows)
    elif len(rows) < 459:
        raise ValueError("Full library unavailable")
    photos = dest / 'ui/photos'
    photos.mkdir(parents=True)
    for photo in {r['photoID'] for r in rows}:
        if not re.fullmatch('[a-zA-Z0-9_-]+',photo):
            raise ValueError('Unsafe photo id')
        shutil.copyfile(source / 'photos' / (photo + '.jpg'), photos / (photo + '.jpg'))
    (dest / 'catalog.json').write_text(json.dumps(dict(rows=rows,cameras=families), ensure_ascii=False),encoding='utf8')
    print(edition, len(rows), len(list(photos.glob('*.jpg'))))


if __name__ == '__main__':
    target = OUT / 'shelf' / sys.argv[1]
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        dest = Path(tmp) / 'assets'
        dest.mkdir()
        stage(sys.argv[1], dest)
        if target.exists():
            shutil.rmtree(target)
        dest.rename(target)
