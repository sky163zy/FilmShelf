import json
from pathlib import Path
import sys
import tempfile
import unittest

root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root),str(root/'tools')]
from recipeio.exchange import Collection, Invalid, LIMIT, parse
from public_library import recipes, CAMERAS


class Exchange(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.base={r['id']:r for r in recipes()}
        families={}
        for g,m in CAMERAS:
            families.setdefault(g,[]).append(m)
        self.db=Collection(self.folder,self.base,families)
        self.r=dict(name='=SUM(1,2)',zh='海风',source='https://example.org/',models=['X-T3','X-T2'],
                    notes=['Sun, snow'],settings=dict(filmSimulation='Provia',wbRed='+1'))

    def export(self,fmt):
        return self.db.export(dict(ids=list(self.db.rows()),format=fmt))

    def test_roundtrip(self):
        for fmt in ('json','csv'):
            self.assertEqual(self.db.add(self.export(fmt))['skipped'],8)
        self.db.add(json.dumps(self.r).encode())
        self.assertIn(b"'=SUM",self.export('csv'))
        for fmt in ('json','csv'):
            data=self.export(fmt)
            self.assertEqual(self.db.add(data)['skipped'],9)
            new=Collection(self.folder,self.base,self.db.families)
            self.assertEqual(self.db.rows(),new.rows())
            self.assertNotIn(b'photoID',data)
        self.assertEqual(len(self.db.rows()),9)

    def test_collision(self):
        items=[self.r,self.r,dict(self.r,zh='海边',id='shelf-harbor-linen',original=True,photoID='../evil')]
        result=self.db.add(json.dumps(items).encode())
        self.assertEqual((result['count'],result['skipped']),(2,1))
        self.assertEqual(len(self.db.local),2)
        self.assertTrue(all(k.startswith('local-') for k in self.db.local))
        self.assertEqual(self.db.rows()['shelf-harbor-linen']['author'],'FilmShelf')

    def test_atomic(self):
        self.db.add(json.dumps(self.r).encode())
        before=self.db.path.read_bytes()
        for raw in [b'{}',b'[]',b'bad csv',b'x'*(LIMIT+1),b'{"rows":[],"rows":[]}',
                    json.dumps([dict(self.r,name='new'),dict(self.r,models=['???'])]).encode()]:
            with self.assertRaises(Invalid):
                self.db.add(raw)
            self.assertEqual(before,self.db.path.read_bytes())
        self.assertEqual(len(self.db.local),1)

    def test_file_picker_contract(self):
        path=self.folder/'example.csv'
        path.write_bytes('name,filmSimulation,models\n南方,Astia,X-T20\n'.encode())
        self.assertEqual(self.db.transfer(dict(action='recipeImport'),path)['count'],1)
        ident=next(iter(self.db.local))
        result=self.db.transfer(dict(action='recipeExport',ids=[ident],format='json'),path.with_suffix('.json'))
        self.assertEqual(result['count'],1)
        self.assertEqual(next(parse(path.with_suffix('.json').read_bytes()))['name'],'南方')


if __name__=='__main__':
    unittest.main()
