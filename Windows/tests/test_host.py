"""Offline tests for the Windows library host. No USB, network or user profile."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import host
from syncfx import engine


def recipe(key, name, **extra):
    return dict(id=key, name=name, zh=name+' 中文', zhText=name+' 简介', enText=name+' copy',
                source='https://fujixweekly.com/' + key + '/', photoID=key, notesZH=[name],
                groups=['IV'], models=['X-T3'], usbXT3=True,
                settings={'filmSimulation': 'Provia'}) | extra


def update(**extra):
    return dict(updated='2026-12-25', cameras={'IV':['X-T3','X-T4','X-T4'], 'III':['X-T2']},
                rows=[recipe('old','replacement',settings={'filmSimulation':'Astia'}),
                      recipe('sample','download'), recipe('added','new')]) | extra


class LibraryHostTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.folder=self.root/'profile'/'Library'
        self.settings=self.folder.parent/'preferences.json'
        self.events=[]
        self.camera={'status':'connected','model':'X-T3','firmware':'5.11','id':'fake'}
        self.cache=None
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
        self.read=self.mock(host,'read_library',side_effect=lambda folder: self.cache)
        self.sync=self.mock(host,'sync',side_effect=AssertionError('Unexpected network access'))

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

    def wait(self):
        self.app.download.result(timeout=6)

    def test_smoke_never_loads_or_downloads_user_content(self):
        self.cache=update()
        state=self.start(smoke=True)
        self.assertEqual(state['updated'],'')
        self.assertEqual(len(state['rows']),3)
        self.request('librarySync')
        self.read.assert_not_called()
        self.sync.assert_not_called()

    def test_startup_reads_committed_engine_snapshot_without_network(self):
        photo='a'*32
        row=recipe('travel','external',source='https://fujixweekly.com/2025/01/01/travel/',photoID=photo)
        snapshot=update(rows=[row],version=engine.SCHEMA)
        self.folder.mkdir(parents=True)
        engine.put(self.folder/'library.json',snapshot)
        self.read.side_effect=engine.read_library
        state=self.start()
        self.assertEqual(state['updated'],snapshot['updated'])
        self.assertEqual(state['rows'][-1],dict(row,localPhoto=True))
        self.sync.assert_not_called()

    def test_startup_merges_by_id_and_source_without_mutating_base(self):
        self.cache=update()
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps(dict(favorites=['added','temporarily-unavailable'])),encoding='utf-8')
        state=self.start()
        self.read.assert_called_once_with(self.folder)
        self.assertEqual(state['updated'],'2026-12-25')
        self.assertEqual(state['cameras'],{'IV':['X-T3','X-T4'],'III':['X-T2']})
        rows={r['id']:r for r in state['rows']}
        self.assertEqual(len(rows),4)
        self.assertEqual(rows['sample']['zh'],'download 中文')
        self.assertEqual(rows['old']['name'],'replacement')
        for field in ('zh','zhText','enText','notesZH'):
            self.assertEqual(rows['old'][field],self.app.bundled['old'][field])
        self.assertEqual(rows['old']['settings']['filmSimulation'],'Astia')
        self.assertTrue(rows['added']['localPhoto'] and rows['old']['localPhoto'])
        self.assertNotIn('localPhoto',rows['keep'])
        self.assertNotIn('localPhoto',self.app.bundled['old'])
        self.assertNotIn('localPhoto',self.cache['rows'][0])
        self.assertEqual(state['favorites'],['added','temporarily-unavailable'])
        self.request('prefs',favorites=state['favorites'],lang='en')
        self.assertEqual(json.loads(self.settings.read_bytes())['favorites'],state['favorites'])

    def test_update_refreshes_raw_and_usb_snapshot(self):
        self.assertEqual(self.start()['updated'],'')
        self.cache=update(rows=[recipe('old','fresh',source='https://fujixweekly.com/new/'),
                                recipe('added','more',missingPhoto=True)])
        def refresh(folder,emit,cancelled,all_photos):
            emit(dict(phase='fetch',count=1))
            emit(dict(phase='done'))
            return dict(phase='done',count=2)
        self.sync.side_effect=refresh
        self.request('librarySync',allPhotos=True)
        self.wait()
        self.assertTrue(self.sync.call_args.kwargs['all_photos'])
        self.assertEqual(self.sync.call_args.args[0],self.folder)
        self.assertEqual([e for e,_ in self.events],['libraryProgress','libraryProgress','libraryUpdated'])
        self.assertEqual(self.events[1][1],{'phase':'done','count':2})
        self.assertEqual(self.events[2][1]['updated'],'2026-12-25')
        # The same ID on a different article must not reuse an existing favorite.
        self.assertEqual(self.app.studio._lookup('old')['zh'],'offline 中文')
        self.assertTrue(self.app.studio._lookup('added')['missingPhoto'])
        self.app.last=self.camera
        self.usb.return_value=dict(ok=True,token='token')
        self.request('preview',slot='C7',id='added')
        self.app.serial.submit(lambda:None).result(timeout=4)
        self.assertEqual(self.usb.call_args.args[0]['recipe']['name'],'more')

    def test_missing_download_keeps_matching_bundled_photo_and_text(self):
        base=recipe('old','curated',photoID='shared-photo',photoURL='https://example.org/curated.jpg',
                    notes=['First exposure only'])
        incoming=recipe('old','generated',photoID='',photoURL='',missingPhoto=True,localPhoto=True,
                        notes=['generated note'],settings={'filmSimulation':'Velvia'},samples=['b'*32])
        rows,_,_=host.merge_library({'old':base},{},update(rows=[incoming]))
        result=rows['old']
        self.assertFalse(result['localPhoto'])
        self.assertFalse(result['missingPhoto'])
        for key in ('photoID','photoURL','zh','zhText','enText','notes','notesZH'):
            self.assertEqual(result[key],base[key])
        self.assertEqual(result['samples'],incoming['samples'])
        self.assertEqual(result['settings'],incoming['settings'])
        self.assertTrue(incoming['missingPhoto'])
        rows,_,_=host.merge_library({'old':dict(base,original=True)},{},update(rows=[incoming]))
        self.assertTrue(rows['old']['missingPhoto'])
        self.assertEqual(rows['old']['zhText'],incoming['zhText'])

    def test_cancel_duplicate_and_retry(self):
        self.start()
        before=self.app.catalog
        started,release=threading.Event(),threading.Event()
        self.addCleanup(release.set)
        def blocked(folder,emit,cancelled,all_photos):
            started.set()
            release.wait(5)
            return dict(phase='cancelled' if cancelled() else 'error')
        self.sync.side_effect=blocked
        self.request('librarySync',allPhotos='true')
        self.assertTrue(started.wait(3))
        self.request('librarySync')
        self.request('libraryCancel')
        release.set()
        self.wait()
        self.assertEqual(self.sync.call_count,1)
        self.assertFalse(self.sync.call_args.kwargs['all_photos'])
        self.assertEqual(self.events,[('libraryProgress',{'phase':'cancelled'})])
        self.assertIs(self.app.catalog,before)
        self.cache=update()
        self.sync.side_effect=lambda folder,emit,cancelled,all_photos: dict(phase='cancelled' if cancelled() else 'done')
        self.request('librarySync')
        self.wait()
        self.assertIn('added',self.app.catalog)

    def test_error_and_invalid_snapshot_preserve_offline_data(self):
        self.read.side_effect=ValueError('corrupt data')
        self.assertEqual(len(self.start()['rows']),3)
        before=self.app.catalog
        self.sync.side_effect=[RuntimeError('private paths'),dict(phase='done'),dict(phase='error',zh='连接失败')]
        for _ in range(3):
            self.request('librarySync')
            self.wait()
            self.assertIs(self.app.catalog,before)
        self.assertEqual(len(self.events),3)
        self.assertTrue(all(e=='libraryProgress' and data['phase']=='error' for e,data in self.events))
        self.assertNotIn('private paths',repr(self.events))

    def test_shutdown_requests_cancellation_without_a_late_publish(self):
        self.start()
        entered=threading.Event()
        def wait_for_close(folder,emit,cancelled,all_photos):
            entered.set()
            self.app.stop.wait(4)
            emit(dict(phase='saving'))
            return dict(phase='cancelled' if cancelled() else 'done')
        self.sync.side_effect=wait_for_close
        self.request('librarySync')
        self.assertTrue(entered.wait(3))
        self.app.close()
        self.assertTrue(self.app.cancel.is_set())
        self.assertTrue(self.app.download.done())
        self.assertFalse(self.events)

    def test_publication_waits_for_usb_write_and_verification(self):
        self.start()
        self.app.last=self.camera
        self.app.pending=(self.camera,'token')
        writing,release,loaded=threading.Event(),threading.Event(),threading.Event()
        self.addCleanup(release.set)
        def write(cmd):
            writing.set()
            release.wait(5)
            return dict(ok=True,verified=True)
        self.usb.side_effect=write
        self.request('commit',confirmed=True,token='token')
        self.assertTrue(writing.wait(3))
        self.sync.side_effect=[dict(phase='done')]
        self.read.side_effect=lambda folder: loaded.set() or update()
        self.request('librarySync')
        self.assertTrue(loaded.wait(3))
        self.assertNotIn('added',self.app.catalog)
        release.set()
        self.wait()
        self.assertEqual([e for e,_ in self.events],['usbResult','libraryProgress','libraryUpdated'])
        self.assertTrue(self.events[0][1]['verified'])
        self.assertIn('added',self.app.catalog)


if __name__=='__main__':
    unittest.main()
