"""Provide identical offline recipes to system and embedded USB test suites."""
import json
from pathlib import Path
import sys
from unittest import SkipTest

ROOT = Path(__file__).resolve().parent.parent


def rows():
    if Path(sys.executable).name == 'FilmUSB':
        return json.loads((ROOT / '.build' / 'usb-recipes.json').read_text(encoding='utf-8'))
    source = ROOT / 'Library' / 'recipes.sqlite'
    if not source.is_file() and __name__ != '__main__':
        # The public source checkout intentionally omits the personal collection.
        # A missing dependency is optional only for tests, never for a private build.
        raise SkipTest('External local recipe library')
    import sqlite3
    db = sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)
    try:
        return [json.loads(row) for row, in db.execute('SELECT json FROM recipes')]
    finally:
        db.close()


if __name__ == '__main__':
    (ROOT / '.build' / 'usb-recipes.json').write_text(json.dumps(rows(), ensure_ascii=False), encoding='utf-8')
