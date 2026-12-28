"""Offline tests for the Windows library host. No USB, network or user profile."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import host
def recipe(key, name, **extra):
    return dict(id=key, name=name, zh=name+' 中文', zhText=name+' 简介', enText=name+' copy',
                source='https://example.org/' + key + '/', photoID=key, notesZH=[name],
                groups=['IV'], models=['X-T3'], usbXT3=True,
                settings={'filmSimulation': 'Provia'}) | extra


class LibraryHostTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.folder=self.root/'profile'/'Library'
        self.settings=self.folder.parent/'preferences.json'
        self.events=[]
        self.camera={'status':'connected','model':'X-T3','firmware':'5.11','id':'fake'}
        with sqlite3.connect(self.root/'recipes.sqlite') as db:
            db.execute('CREATE TABLE recipes(json TEXT)')
            db.execute('CREATE TABLE cameras(family TEXT, model TEXT)')
            db.execute("INSERT INTO cameras VALUES ('IV','X-T3')")
            for row in (recipe('sample','builtin',original=True), recipe('old','offline'), recipe('keep','other')):
                db.execute('INSERT INTO recipes VALUES (?)',(json.dumps(row),))
        db.close()
        self.mock(host,'LIBRARY',self.folder)
        self.mock(host,'SETTINGS',self.settings)
        self.mock(host,'send',lambda event,data: self.events.append((event,data)))
        self.mock(host.Host,'monitor',lambda self:None)
        self.mock(host.camera,'detect',lambda: self.camera.copy())
        self.usb=self.mock(host.camera,'execute',return_value={'ok':True,'profiles':{'X-T3':{'count':7}}})

    def mock(self,*args,**kwargs):
        p=patch.object(*args,**kwargs)
        value=p.start()
        self.addCleanup(p.stop)
        return value

    def start(self,smoke=False):
        self.app=host.Host(self.root,smoke=smoke)
        self.addCleanup(self.app.close)
        self.request('ready')
        self.assertEqual(self.events[0][0],'startShelf')
        return self.events.pop(0)[1]

    def request(self,action,confirmed=False,**kwargs):
        self.app.handle(dict(request=dict(action=action,**kwargs),confirmed=confirmed))

    def test_local_file_events(self):
        self.start()
        file=self.root/'test.csv'
        file.write_bytes(b'name,filmSimulation,models\r\nPark,Astia,X-T3\r\n')
        self.app.handle({'request':{'action':'recipeImport'}, 'recipePath':str(file)})
        self.app.serial.submit(lambda:None).result()
        self.assertEqual(self.events[-1][1]['count'],1)
        self.assertEqual(self.events[-2][0],'libraryUpdated')
        row=self.events[-2][1]['rows'][-1]
        self.assertEqual(row['name'],'Park')
        dest=self.root/'saved.json'
        self.app.handle({'request':{'action':'recipeExport','format':'json','ids':[row['id']]},'recipePath':str(dest)})
        self.app.serial.submit(lambda:None).result()
        self.assertEqual(json.loads(dest.read_bytes())['rows'][0]['name'],'Park')
        self.assertEqual(self.usb.call_count,1)

    def test_cancel_no_path_from_webview(self):
        self.start()
        self.request('recipeImport',recipePath='unused')
        self.app.serial.submit(lambda:None).result()
        self.assertEqual(self.events[-1][1]['phase'],'cancel')


if __name__=='__main__':
    unittest.main()
