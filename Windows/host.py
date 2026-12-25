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
sys.path.insert(0, str(HERE))
import usb_camera as camera
from companion import Studio

ROOT = HERE.parent
SETTINGS = camera.BACKUPS.parent / 'preferences.json'
CHANGED = dict(ok=False,code='changed',error='相机连接已更改，请重新读取。',errorEN='Camera changed. Please reconnect.')
_output = threading.Lock()


def send(event, data):
    line = json.dumps({'event':event,'data':data}, ensure_ascii=False, separators=(',',':'))
    with _output:
        sys.stdout.buffer.write(line.encode('utf-8') + b'\n')
        sys.stdout.buffer.flush()


def preferences(data, known):
    return dict(lang='en' if data.get('lang')=='en' else 'zh',
                layout='list' if data.get('layout')=='list' else 'grid',
                body=str(data.get('body','all')), sort=str(data.get('sort','default')),
                favorites=[r for r in data.get('favorites',[]) if r in known])


class Host:
    def __init__(self, root=ROOT, smoke=False):
        self.smoke=smoke
        self.cameras={}
        db=sqlite3.connect((root/'recipes.sqlite').as_uri()+'?mode=ro&immutable=1',uri=True)
        try:
            rows=[json.loads(row) for row, in db.execute('SELECT json FROM recipes ORDER BY rowid')]
            for family,model in db.execute('SELECT family,model FROM cameras ORDER BY rowid'):
                self.cameras.setdefault(family,[]).append(model)
        finally:
            db.close()
        self.catalog={r['id']:r for r in rows}
        if not self.catalog or len(self.catalog)!=len(rows):
            raise ValueError('Invalid catalog')
        diagnosis=camera.execute({'action':'diagnose'})
        if not diagnosis.get('ok'):
            raise RuntimeError(diagnosis.get('errorEN','Camera module unavailable'))
        self.profiles=diagnosis['profiles']
        try:
            data={} if smoke else json.loads(SETTINGS.read_bytes())
            self.prefs=preferences(data,self.catalog)
        except (OSError, ValueError, AttributeError, TypeError):
            self.prefs=preferences({},self.catalog)
        self.folder=None
        self.studio=Studio(lambda e:send('photoEvent',e),lambda:[],lambda:self.folder,
                           lambda path:os.startfile(str(path)),lambda:self.prefs['lang'],self.catalog.get)
        self.serial=ThreadPoolExecutor(max_workers=1,thread_name_prefix='FilmShelf.USB')
        self.last=self.pending=None
        self.stop=threading.Event()
        self.scanning=threading.Event()
        self.started=False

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
                                   usbProfiles=self.profiles,**self.prefs))
            if not self.smoke:
                threading.Thread(target=self.monitor,daemon=True).start()
        elif action=='prefs':
            self.prefs=preferences(req,self.catalog)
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
            self.studio.receive(req)
        elif not self.smoke and not self.studio.exporting:
            if action=='rescan': self.serial.submit(self.scan,True)
            elif action in ('backups','read','preview','restorePreview','commit'):
                self.serial.submit(self.usb,req,envelope.get('confirmed') is True)

    def close(self):
        self.stop.set()
        self.studio.close()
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
