"""Headless checks for the Windows photo bridge. No USB devices or GUI."""
from pathlib import Path
from queue import Queue
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import companion as c


class StudioTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.one, self.two = self.root/'风.景.jpg', self.root/'2.png'
        Image.new('RGB', (96, 48), 'coral').save(self.one)
        Image.new('RGB', (70, 140), 'blue').save(self.two)
        self.out = self.root/'输出'
        self.out.mkdir()
        self.events, self.revealed = Queue(), []
        self.folder = str(self.out)
        self.files = [str(self.one), str(self.two), str(self.one), str(self.root/'unrelated.txt')]
        self.recipes = {'mono': {'settings': {'filmSimulation':'Acros'}},
                        'vivid': {'settings': {'filmSimulation':'Velvia'}}}
        self.app = c.Studio(self.events.put, lambda:self.files, lambda:self.folder,
                            self.revealed.append, lambda:'zh', self.recipes.get)
        self.addCleanup(self.app.close)

    def next(self, name):
        event = self.events.get(timeout=8)
        self.assertEqual(event['type'], name, event['type'])
        return event

    def select(self):
        self.app.receive({'action':'photoOpen'})
        photos = self.next('add')['photos']
        self.assertEqual([p['name'] for p in photos], ['风.景.jpg', '2.png'])
        self.assertTrue(all(set(p)=={'id','name'} for p in photos))
        ids = [p['id'] for p in photos]
        for key in ids:
            thumb = self.next('thumb')
            self.assertEqual(thumb['id'], key)
            self.assertTrue(thumb['src'])
        return ids

    def export(self, ids, **kw):
        items = [{'id':key, 'recipe':recipe} for key, recipe in zip(ids, ['mono','vivid'])]
        self.app.receive(dict(action='photoExport', items=items, quality=83,
                              edge=0, maxWidth=50, maxHeight=45) | kw)

    def test_import_preview_and_removal(self):
        first, second = self.select()
        self.app.add([str(self.one)])
        self.assertEqual(self.next('add')['photos'][0]['id'], first)
        self.next('thumb')
        self.app.receive(dict(action='photoPreview', id=second, serial=7, recipe='mono'))
        result = self.next('preview')
        self.assertEqual((result['id'], result['serial'], result['width'], result['height']), (second,7,70,140))
        self.assertNotEqual(result['original'], result['processed'])
        self.app.receive(dict(action='photoRemove', ids=[second]))
        self.export([second])
        self.next('invalid')
        self.assertTrue(self.two.exists())
        self.app.add([str(self.two)])
        self.assertNotEqual(self.next('add')['photos'][0]['id'], second)
        self.next('thumb')

    def test_batch_and_existing_files(self):
        ids = self.select()
        existing = self.out/'风.景-mono.jpg'
        existing.write_bytes(b'keep')
        original = self.one.read_bytes()
        self.export(ids)
        self.assertEqual(self.next('start')['total'], 2)
        self.assertEqual([self.next('progress')['completed'] for _ in ids], [1,2])
        done = self.next('done')
        self.assertFalse(done['cancelled'])
        self.assertEqual((done['folder'], done['saved'], done['errors']), ('输出',2,[]))
        self.assertFalse(self.app.exporting)
        self.assertEqual(existing.read_bytes(), b'keep')
        self.assertEqual(original, self.one.read_bytes())
        with Image.open(self.out/'风.景-mono-2.jpg') as photo:
            self.assertEqual(photo.size, (50,25))
        with Image.open(self.out/'2-vivid.jpg') as photo:
            self.assertEqual(photo.size, (23,45))
        self.app.receive(dict(action='photoReveal',path='ignored'))
        self.assertEqual(self.revealed, [self.out])
        self.assertEqual(len(list(self.out.iterdir())), 3)

    def test_validation_and_partial_failure(self):
        ids = self.select()
        for params in [dict(quality=101), dict(edge=True), dict(items=[]), dict(maxWidth=-1),
                       dict(items=[dict(id=str(self.one), recipe='mono')]),
                       dict(items=[dict(id=ids[0], recipe='unknown')])]:
            self.export(ids, **params)
            self.next('invalid')
        self.folder = None
        self.export(ids)
        self.next('dismissFolder')
        self.folder = str(self.out)
        self.one.write_bytes(b'corrupt')
        self.export(ids)
        for event in ['start','progress','progress']:
            self.next(event)
        done = self.next('done')
        self.assertEqual(done['saved'], 1)
        self.assertEqual(done['errors'][0]['name'], self.one.name)
        self.assertTrue(done['errors'][0]['error'])
        self.assertNotIn(str(self.root), str(done))

    def test_cancel_during_render(self):
        ids = self.select()
        entered, resume = threading.Event(), threading.Event()
        def slow(*args, **kwargs):
            self.assertIsNot(threading.current_thread(), threading.main_thread())
            entered.set()
            resume.wait(6)
            return b'dummy'
        with patch.object(c.develop, 'jpeg', slow):
            self.export(ids)
            self.next('start')
            self.assertTrue(entered.wait(3))
            self.assertTrue(self.app.exporting)
            self.export(ids)
            self.app.receive({'action':'photoCancel'})
            resume.set()
            done = self.next('done')
        self.assertTrue(done['cancelled'])
        self.assertEqual(done['saved'], 0)
        self.assertFalse(self.app.exporting)
        self.assertFalse(list(self.out.iterdir()))

    def test_drop_superseded_preview(self):
        ids = self.select()
        entered, resume = threading.Event(), threading.Event()
        def slow(*args, **kwargs):
            entered.set()
            resume.wait(6)
            return dict(original='x',processed='y',width=90,height=60)
        with patch.object(c.develop, 'preview', slow):
            self.app.receive(dict(action='photoPreview',id=ids[0],recipe='mono',serial=1))
            self.assertTrue(entered.wait(3))
            self.app.receive(dict(action='photoPreview',id=ids[1],recipe='vivid',serial=2))
            resume.set()
            self.assertEqual(self.next('preview')['serial'], 2)

    def test_output_parts_cannot_escape_folder(self):
        ids = self.select()
        odd = '../bad:key*</w>' + '海'*130
        self.recipes[odd] = self.recipes['vivid']
        self.export(ids, items=[dict(id=ids[0],recipe=odd)])
        self.next('start')
        self.next('progress')
        self.assertEqual(self.next('done')['saved'],1)
        name, = [p.name for p in self.out.iterdir()]
        self.assertLess(len(name.encode('utf-8')), 255)
        self.assertNotRegex(name, r'[<>:*?/\\]')


if __name__ == '__main__':
    unittest.main()
