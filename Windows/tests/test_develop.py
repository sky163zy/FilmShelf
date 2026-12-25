"""Run with python -m unittest discover -s Windows/tests -p test_develop.py."""
from base64 import b64decode
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'Windows'))
import develop as d

MONO = {'filmSimulation': 'Acros+R'}
COLOR = dict(filmSimulation='Classic Chrome', whiteBalance='Daylight', wbRed='+2',
             wbBlue='-5', shadow='+2', grain='Weak', colorChrome='Weak')
RAF = [ROOT / '示例/X-T3-compressed.RAF', ROOT / '.build/samples/X-T3-uncompressed.RAF']


def decoded(data):
    if isinstance(data, str):
        data = b64decode(data, validate=True)
    with Image.open(BytesIO(data)) as image:
        assert image.format == 'JPEG' and image.mode == 'RGB' and image.info.get('icc_profile')
        return image.copy()


class DevelopTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(d.clear)
        self.path = Path(tmp.name) / '冬日 测试.jpg'
        h, w = np.indices((320, 480))
        rgb = np.stack((54+w//5, 35+h//3, 204+(h+w)%47), axis=-1)
        image = Image.fromarray(rgb.astype('uint8'))
        exif = Image.Exif()
        exif[274] = 6
        image.save(self.path, quality=98, exif=exif)

    def test_orientation_and_limits(self):
        self.assertEqual(decoded(d.thumbnail(self.path, 120)).size, (80, 120))
        for kw, expected in (({}, (320, 480)), (dict(edge=800), (320, 480)),
                             (dict(edge=100), (67, 100)), (dict(maxWidth=159, maxHeight=180), (120, 180)),
                             (dict(maxWidth=99), (99, 148)), (dict(maxHeight=1), (1, 1))):
            self.assertEqual(decoded(d.jpeg(self.path, MONO, **kw)).size, expected)
        self.assertLess(len(d.jpeg(self.path, COLOR, quality=15)), len(d.jpeg(self.path, COLOR, quality=98)))

    def test_cache_color_and_grain(self):
        source = self.path.read_bytes()
        before = d.preview(self.path, MONO, edge=270)
        self.assertEqual((before['width'], before['height']), (320, 480))
        gray = np.asarray(decoded(before['processed']))
        self.assertLess(np.ptp(gray, axis=-1).max(), 3)
        with patch.object(d, '_load', side_effect=AssertionError('redundant decode')):
            after = d.preview(str(self.path), COLOR, edge=270)
        self.assertEqual(after['original'], before['original'])
        self.assertNotEqual(after['processed'], before['processed'])
        self.assertEqual(b64decode(after['processed']), d.jpeg(self.path, COLOR, edge=270, quality=94))
        self.assertEqual(source, self.path.read_bytes())
        Image.new('RGB', (30, 20), 'red').save(self.path)
        self.assertEqual(d.preview(self.path, COLOR, edge=270)['width'], 30)

    def test_profiles_and_effects(self):
        def render(**changes):
            return d.jpeg(self.path, dict(filmSimulation='Provia') | changes, edge=220)
        basic = render()
        for effect in (dict(dynamicRangePriority='Strong'), dict(areaOptimalDR='On'),
                       dict(areaOptimalDRNight='On'), dict(clarity='-3'), dict(clarity='+3'),
                       dict(sharpness='2'), dict(noiseReduction='-4'), dict(whiteBalance='2900K')):
            self.assertNotEqual(basic, render(**effect), effect)
        self.assertLess(np.asarray(decoded(render(colorChromeBlue='Strong')))[..., 2].mean(),
                        np.asarray(decoded(basic))[..., 2].mean() - 5)
        self.assertNotEqual(render(grain='Strong'), render(grain='Strong', grainSize='Large'))
        tinted = decoded(render(filmSimulation='Acros', monochromaticMG='+5'))
        self.assertGreater(np.ptp(np.asarray(tinted).mean(axis=(0, 1))), 5)

    def test_bad_input(self):
        for invalid in (dict(quality=0), dict(quality=101), dict(edge=65536),
                        dict(maxWidth=-1), dict(maxHeight=True), dict(edge=0.5)):
            with self.assertRaises(d.DevelopError):
                d.jpeg(self.path, MONO, **invalid)
        with self.assertRaises(d.DevelopError):
            d.preview(self.path, {'filmSimulation':'Unknown'})
        for suffix in ('.raf', '.png', '.bin'):
            bad = self.path.with_suffix(suffix)
            bad.write_bytes(self.path.read_bytes() if suffix == '.raf' else b'bad')
            with self.assertRaises(d.DevelopError) as error:
                d.preview(bad, MONO)
            self.assertTrue(error.exception.en and error.exception.zh)

    @unittest.skipUnless((ROOT/'Library/recipes.sqlite').is_file(), 'External local recipe library')
    def test_all_local_recipes(self):
        db = sqlite3.connect((ROOT/'Library/recipes.sqlite').as_uri()+'?mode=ro', uri=True)
        self.addCleanup(db.close)
        for row, in db.execute('SELECT json FROM recipes'):
            recipe = json.loads(row)
            with self.subTest(recipe=recipe['id']):
                pair = d.preview(self.path, recipe['settings'], edge=110)
                self.assertNotEqual(pair['processed'], pair['original'])

    @unittest.skipUnless(all(path.is_file() for path in RAF), 'External X-T3 samples')
    def test_compressed_and_uncompressed_raf(self):
        for path in RAF:
            with self.subTest(path=path.name):
                self.assertEqual(decoded(d.thumbnail(path, edge=180)).size, (180, 120))
                part = self.path.with_suffix('.raf')
                with path.open('rb') as src:
                    part.write_bytes(src.read(path.stat().st_size // 2))
                with self.assertRaises(d.DevelopError):
                    d.preview(part, COLOR)
                pair = d.preview(path, COLOR, edge=750)
                self.assertEqual((pair['width'], pair['height']), (6240, 4160))
                self.assertEqual(decoded(pair['original']).size, (750, 500))
                self.assertEqual(b64decode(pair['processed']), d.jpeg(path, COLOR, quality=94, maxWidth=750, maxHeight=600))
                self.assertNotEqual(pair['original'], pair['processed'])


if __name__ == '__main__':
    unittest.main()
