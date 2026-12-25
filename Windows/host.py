"""Private pipe protocol for the FilmShelf WinForms host. No HTTP endpoint."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit
import json
import os
import sqlite3
import sys
import threading
import traceback
import webbrowser

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT)]
import usb_camera as camera
from companion import Studio
from syncfx.engine import sync, read_library

SETTINGS = camera.BACKUPS.parent / 'preferences.json'
LIBRARY = camera.BACKUPS.parent / 'Library'
CHANGED = dict(ok=False,code='changed',error='相机连接已更改，请重新读取。',errorEN='Camera changed. Please reconnect.')
SYNC_ERROR = dict(phase='error', zh='无法更新本地配方库，请检查网络和磁盘空间。',
                  en='Unable to refresh the library. Check the connection and available disk space.')
_output = threading.Lock()


def send(event, data):
    line = json.dumps({'event':event,'data':data}, ensure_ascii=False, separators=(',',':'))
    with _output:
        sys.stdout.buffer.write(line.encode('utf-8') + b'\n')
        sys.stdout.buffer.flush()


def preferences(data):
    # The sample and personal editions share these preferences. Retain saved
    # IDs even if their library is temporarily unavailable or not installed yet.
    return dict(lang='en' if data.get('lang')=='en' else 'zh',
                layout='list' if data.get('layout')=='list' else 'grid',
                body=str(data.get('body','all')), sort=str(data.get('sort','default')),
                favorites=list(dict.fromkeys(r for r in data.get('favorites',[]) if isinstance(r,str) and r)))


def merge_library(bundled, families, downloaded):
    """Build a complete replacement snapshot without mutating the active library."""
    rows = bundled.copy()
    cameras = {family: list(models) for family, models in families.items()}
    known = {m for group in cameras.values() for m in group}
    updated = ''
    if downloaded is not None:
        updated = downloaded['updated']
        if not isinstance(updated, str) or not isinstance(downloaded['rows'], list):
            raise ValueError('Invalid library')
        for item in downloaded['rows']:
            key = item['id']
            if not isinstance(key, str) or not key or not isinstance(item['settings'], dict):
                raise ValueError('Invalid recipe')
            row = dict(item, localPhoto=True)
            prior = bundled.get(key)
            if prior and prior.get('source') != row.get('source'):
                # A name collision must not reassign favorites to another article.
                continue
            if prior and prior.get('source') and not prior.get('original'):
                # Preserve the manually edited bilingual copy and notes. Only
                # downloaded recipe parameters and successfully saved photos win.
                for field in ('zh', 'zhText', 'enText', 'notesZH', 'notes'):
                    if field in prior:
                        row[field] = prior[field]
                if row.get('missingPhoto') and prior.get('photoID'):
                    row.update(photoID=prior['photoID'], photoURL=prior.get('photoURL',''),
                               localPhoto=False, missingPhoto=False)
            rows[key] = row
        for family, models in downloaded['cameras'].items():
            if not isinstance(models, list) or not all(isinstance(m, str) for m in models):
                raise ValueError('Invalid camera list')
            for model in models:
                if model not in known:
                    cameras.setdefault(family, []).append(model)
                    known.add(model)
    return rows, cameras, updated


class Host:
    def __init__(self, root=ROOT, smoke=False):
        self.smoke=smoke
        self.families={}
        db=sqlite3.connect((root/'recipes.sqlite').as_uri()+'?mode=ro&immutable=1',uri=True)
        try:
            rows=[json.loads(row) for row, in db.execute('SELECT json FROM recipes ORDER BY rowid')]
            for family,model in db.execute('SELECT family,model FROM cameras ORDER BY rowid'):
                self.families.setdefault(family,[]).append(model)
        finally:
            db.close()
        self.bundled={r['id']:r for r in rows}
        if not self.bundled or len(self.bundled)!=len(rows):
            raise ValueError('Invalid catalog')
        self.library_lock=threading.Lock()
        try:
            cache = None if smoke else read_library(LIBRARY)
            self.catalog,self.cameras,self.updated=merge_library(self.bundled,self.families,cache)
        except Exception:
            # A corrupt external snapshot must never block offline startup.
            self.catalog,self.cameras,self.updated=merge_library(self.bundled,self.families,None)
        diagnosis=camera.execute({'action':'diagnose'})
        if not diagnosis.get('ok'):
            raise RuntimeError(diagnosis.get('errorEN','Camera module unavailable'))
        self.profiles=diagnosis['profiles']
        try:
            data={} if smoke else json.loads(SETTINGS.read_bytes())
            self.prefs=preferences(data)
        except (OSError, ValueError, AttributeError, TypeError):
            self.prefs=preferences({})
        self.folder=None
        self.studio=Studio(lambda e:send('photoEvent',e),lambda:[],lambda:self.folder,
                           lambda path:os.startfile(str(path)),lambda:self.prefs['lang'],lambda key:self.catalog.get(key))
        self.serial=ThreadPoolExecutor(max_workers=1,thread_name_prefix='FilmShelf.USB')
        self.downloads=ThreadPoolExecutor(max_workers=1,thread_name_prefix='FilmShelf.Library')
        self.download=None
        self.cancel=threading.Event()
        self.last=self.pending=None
        self.stop=threading.Event()
        self.started=False

    def _progress(self, data):
        # Terminal results are announced after rereading the committed snapshot.
        if not self.stop.is_set() and data.get('phase') not in ('done','cancelled','error'):
            send('libraryProgress',data)

    def _publish(self, snapshot, result):
        # Run on the USB queue after any in-flight write and its verification.
        # Studio snapshots settings for the entire batch inside library_lock.
        if self.stop.is_set():
            return
        with self.library_lock:
            self.catalog,self.cameras,self.updated=snapshot
            self.pending=None
        send('libraryProgress',result)
        send('libraryUpdated',dict(rows=list(self.catalog.values()),cameras=self.cameras,updated=self.updated))

    def _refresh(self, all_photos):
        try:
            result=sync(LIBRARY,self._progress,self.cancel.is_set,all_photos=all_photos)
            if self.stop.is_set():
                return
            if result['phase']=='done':
                cache=read_library(LIBRARY)
                if cache is None or ('updated' in result and cache['updated'] != result['updated']):
                    raise ValueError('No committed library')
                snapshot=merge_library(self.bundled,self.families,cache)
                self.serial.submit(self._publish,snapshot,result).result()
                return
            if result['phase'] not in ('cancelled','error'):
                raise ValueError('Unknown sync result')
        except Exception:
            result=SYNC_ERROR
        if not self.stop.is_set():
            send('libraryProgress',result)

    def scan(self,force=False):
        connection=camera.detect()
        if force or connection!=self.last:
            self.last=connection
            self.pending=None
            send('cameraChanged',{k:v for k,v in connection.items() if k!='id'})
        return connection

    def monitor(self):
        while not self.stop.is_set():
            try:
                self.serial.submit(self.scan).result()
            except Exception:
                if self.stop.is_set(): break
                self.last=self.pending=None
                send('cameraChanged',dict(status='unknown',model='',reason='driver'))
            self.stop.wait(2)

    def usb(self, req, confirmed):
        try:
            action=req['action']
            prior=self.last
            current=self.scan()
            model=current.get('model')
            if prior!=current or current.get('status')!='connected' or model not in self.profiles:
                return send('usbResult',CHANGED)
            profile=self.profiles[model]
            cmd=dict(action=action,model=model)
            if action=='preview':
                recipe=self.catalog.get(req.get('id'))
                slot=req.get('slot')
                if (not recipe or slot not in ['C'+str(i+1) for i in range(profile['count'])]
                    or model not in recipe['models'] or recipe.get('approximate')
                    or set(recipe['groups']) & {'IR','Video'}
                    or (model=='X-T3' and not recipe.get('usbXT3'))):
                    return send('usbResult',dict(ok=False,error='不适用于这台相机或档位。',errorEN='Unsupported recipe or bank.'))
                cmd.update(recipe=recipe,slot=slot,includeSharedWB=req.get('shared') is True and model=='X-T3')
            elif action=='restorePreview':
                cmd['backup']=req.get('backup')
            elif action=='commit':
                if not confirmed:
                    return send('usbResult',dict(ok=False,code='cancel'))
                if not self.pending or self.pending!=(current,req.get('token')):
                    return send('usbResult',CHANGED)
                cmd.update(confirm=True,allowUnverified=True,token=req['token'])
            self.pending=None
            result=camera.execute(cmd)
            if current!=self.scan():
                return send('usbResult',CHANGED)
            if result.get('ok') and result.get('token') and action in ('preview','restorePreview'):
                self.pending=(current,result['token'])
            send('usbResult',result)
        except Exception:
            self.pending=None
            send('usbResult',dict(ok=False,error='无法核对相机状态，请检查机内设置后重新读取。',errorEN='Check the camera settings and read again.'))

    def handle(self,envelope):
        if 'files' in envelope:
            self.studio.add(envelope['files'])
            return
        req=envelope['request']
        action=req.get('action')
        if action=='ready' and not self.started:
            self.started=True
            send('startShelf',dict(rows=list(self.catalog.values()),cameras=self.cameras,
                                   usbProfiles=self.profiles,updated=self.updated,**self.prefs))
            if not self.smoke:
                threading.Thread(target=self.monitor,daemon=True).start()
        elif action=='librarySync' and not self.smoke and not self.stop.is_set():
            if self.download is None or self.download.done():
                self.cancel.clear()
                self.download=self.downloads.submit(self._refresh,req.get('allPhotos') is True)
        elif action=='libraryCancel':
            self.cancel.set()
        elif action=='prefs':
            self.prefs=preferences(req)
            if not self.smoke:
                SETTINGS.parent.mkdir(exist_ok=True,parents=True)
                path=SETTINGS.with_suffix('.'+str(os.getpid())+'.tmp')
                path.write_text(json.dumps(self.prefs),encoding='utf-8')
                os.replace(path,SETTINGS)
        elif action=='article':
            url=self.catalog.get(req.get('id'),{}).get('source','')
            parts=urlsplit(url)
            if parts.scheme=='https' and parts.netloc=='fujixweekly.com':
                webbrowser.open(url)
        elif action=='finder':
            camera.BACKUPS.mkdir(exist_ok=True,parents=True)
            os.startfile(str(camera.BACKUPS))
        elif action.startswith('photo'):
            self.folder=envelope.get('folder')
            with self.library_lock:
                self.studio.receive(req)
        elif not self.smoke and not self.studio.exporting:
            if action=='rescan': self.serial.submit(self.scan,True)
            elif action in ('backups','read','preview','restorePreview','commit'):
                self.serial.submit(self.usb,req,envelope.get('confirmed') is True)

    def close(self):
        self.stop.set()
        self.cancel.set()
        self.studio.close()
        self.downloads.shutdown(wait=True,cancel_futures=True)
        self.serial.shutdown(wait=True,cancel_futures=True)


if __name__=='__main__':
    host=Host(smoke='--smoke' in sys.argv)
    try:
        for data in sys.stdin.buffer:
            try:
                host.handle(json.loads(data))
            except Exception:
                traceback.print_exc()
                send('usbResult',dict(ok=False,error='本地操作失败。',errorEN='Local operation failed.'))
    finally:
        host.close()
