"""Resumable article and image downloads. The app only reads committed snapshots."""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from xml.etree import ElementTree

from . import images, parser
from .network import BASE, MAP, POST, Cancelled, Client, Paused, Unavailable

SCHEMA = 1
KEY = re.compile('[a-z0-9][a-z0-9-]{0,149}')
PHOTO = re.compile('[a-f0-9]{32}')
CANONICAL = re.compile(r"""<link\s+rel=["']canonical["']\s+href=["']([^"']+)""", re.I)


def identifier(text):
    return sha256(text.encode('utf-8')).hexdigest()[:32]


def write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        name = Path(temp.name)
        try:
            temp.write(data)
            temp.close()
            name.replace(path)
        finally:
            temp.close()
            name.unlink(missing_ok=True)


def put(path, value):
    write(path, json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))


def load(path):
    try:
        obj = json.loads(path.read_bytes())
        if isinstance(obj, dict) and obj.get('version') == SCHEMA:
            return obj
    except (OSError, ValueError, RecursionError):
        pass
    return {}


def read_library(folder):
    data = load(Path(folder)/'library.json')
    if not data.get('rows') or not data.get('cameras') or not data.get('updated'):
        return None
    try:
        if all(KEY.fullmatch(row['id']) and POST.fullmatch(row['source']) and
               (row.get('missingPhoto') or PHOTO.fullmatch(row['photoID'])) and
               row['settings']['filmSimulation'] and isinstance(row['models'], list)
               for row in data['rows']):
            return data
    except (KeyError, TypeError):
        pass
    return None


@contextmanager
def exclusive(folder):
    with (folder/'sync.lock').open('a+b') as lock:
        if sys.platform == 'win32':
            import msvcrt
            if lock.tell() == 0:
                lock.write(b'0')
                lock.flush()
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise BlockingIOError() from error
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def modification_dates(client):
    """Only inspect sitemap metadata. Discover recipes from the curated directories."""
    todo, visited, stamps = [BASE+'sitemap.xml'], set(), {}
    while todo and len(visited) < 16:
        url = todo.pop(0)
        if url in visited or not MAP.fullmatch(url):
            continue
        visited.add(url)
        try:
            xml = client.get(url)
            if b'<!DOCTYPE' in xml or b'<!ENTITY' in xml:
                continue
            doc = ElementTree.fromstring(xml)
        except (Unavailable, ElementTree.ParseError, LookupError, ValueError):
            continue
        for item in doc:
            link = item.findtext('{*}loc', '').strip()
            if MAP.fullmatch(link):
                todo.append(link)
            elif POST.fullmatch(link):
                stamp = item.findtext('{*}lastmod', '').strip()
                if stamp:
                    stamps[link] = stamp[:40]
    return stamps


def jpeg(data):
    """Check the JPEG envelope and bound decoded dimensions before local display."""
    if not (len(data) > 1000 and data.startswith(b'\xff\xd8') and data.rstrip().endswith(b'\xff\xd9')):
        return False
    i = 2
    while i + 9 < len(data) and data[i] == 255:
        marker = data[i+1]
        if marker == 255:
            i += 1
            continue
        size = int.from_bytes(data[i+2:i+4], 'big')
        if size < 2 or i+2+size > len(data):
            return False
        if marker in (192, 193, 194):
            height = int.from_bytes(data[i+5:i+7], 'big')
            width = int.from_bytes(data[i+7:i+9], 'big')
            return min(height, width) >= 100 and width*height <= 65_000_000
        i += size + 2
    return False


class Update:
    def __init__(self, folder, emit, client, all_photos):
        self.folder, self.emit, self.client = folder, emit, client
        self.all_photos = all_photos
        self.cache = folder/'articles'
        self.photos = folder/'photos'
        self.cache.mkdir(exist_ok=True)
        self.photos.mkdir(exist_ok=True)
        previous = read_library(folder) or {}
        self.old = {r['id']:r for r in previous.get('rows', [])}
        self.rows = dict(self.old)
        self.stats = dict(added=0, changed=0, downloaded=0, failed=0, skipped=0, missing=0, reused=0)
        self.assets = {}
        self.source_ids = {}
        self.used_ids = {}
        for row in self.old.values():
            self.source_ids.setdefault(row['source'],set()).add(row['id'])
            self.used_ids[row['id']] = row['source']

    def report(self, phase, current=0, total=0, name=''):
        self.client.check()
        self.emit(dict(phase=phase, current=current, total=total, name=name[:130], **self.stats))

    def article(self, item, cover, stamp):
        source = item['source']
        if not POST.fullmatch(source):
            raise ValueError()
        path = self.cache/(identifier(source)+'.json')
        cache = load(path)
        tag = identifier(json.dumps([item,cover], sort_keys=True, ensure_ascii=False))
        # Missing sitemap dates get a periodic refresh. A changed menu entry
        # also causes a reparse even if the source article did not change.
        if (cache.get('source') == source and cache.get('tag') == tag and
                (cache.get('stamp') == stamp if stamp else
                 time.time()-cache.get('checked', 0) < 30*86400) and
                all(k in cache for k in ('rows','primary','gallery'))):
            self.stats['reused'] += 1
            return cache
        html = self.client.page(source)
        canonical = CANONICAL.search(html)
        if not canonical or canonical[1] != source or 'entry-content' not in html:
            raise ValueError()
        rows = parser.recipes(item, html)
        primary, gallery = images.choices(item, html, rows, cover) if rows else ({},[])
        if len(rows)>128 or not all(
                KEY.fullmatch(r['id']) and r['source']==source and not r['id'].startswith('shelf-')
                and r['settings']['filmSimulation'] and isinstance(r['models'],list) for r in rows):
            raise ValueError()
        entry = dict(version=SCHEMA, source=source, stamp=stamp, tag=tag, checked=time.time(),
                     rows=rows, primary=primary, gallery=gallery)
        put(path, entry)
        return entry

    def photo(self, group):
        if not group or not all(images.valid_url(url) for url in group):
            return None
        key = identifier(group[-1])
        if key in self.assets:
            return self.assets[key]
        dest = self.photos/(key+'.jpg')
        self.assets[key] = None
        if dest.is_file() and not dest.is_symlink() and dest.stat().st_size <= 16_000_000 and jpeg(dest.read_bytes()):
            self.assets[key] = key
            return key
        for url in group:
            self.client.check()
            try:
                blob = self.client.get(url)
            except Unavailable:
                continue
            if jpeg(blob):
                write(dest, blob)
                self.assets[key] = key
                self.stats['downloaded'] += 1
                return key
        return None

    def collect(self):
        pages = {}
        for i, (key,url) in enumerate(parser.SECTIONS.items()):
            self.report('directory', i, len(parser.SECTIONS), key)
            html = self.client.page(url)
            canonical = CANONICAL.search(html)
            if not canonical or canonical[1] != url or 'entry-content' not in html:
                raise Unavailable()
            pages[key] = html
        self.report('directory', len(pages), len(pages))
        items = parser.directory(pages)
        if not items or len(items)>3000:
            raise Unavailable()
        covers = images.covers(pages)
        stamps = modification_dates(self.client)
        articles = {}
        pending = {}
        for i,item in enumerate(items):
            self.report('recipes', i, len(items), item['name'])
            source = item['source']
            try:
                entry = self.article(item,covers.get(source),stamps.get(source))
                records = entry['rows']
                if not records:
                    self.stats['skipped'] += 1
                    continue
                ids = {r['id'] for r in records}
                if len(ids)!=len(records) or any(self.used_ids.get(key, source)!=source for key in ids):
                    raise ValueError()
                # Only retire older variants once this source has been parsed.
                for retired in self.source_ids.get(source,set())-ids:
                    self.rows.pop(retired, None)
                for record in records:
                    key = record['id']
                    self.used_ids[key] = source
                    previous = self.old.get(key, {})
                    selected = None
                    for group in entry['primary'].get(key, [])[:4]:
                        photo = self.photo(group)
                        if photo:
                            selected = (photo,group[-1])
                            break
                    if not selected:
                        self.stats['missing'] += 1
                        old_id = previous.get('photoID','')
                        if PHOTO.fullmatch(old_id) and (self.photos/(old_id+'.jpg')).is_file():
                            selected = (old_id,previous.get('photoURL',''))
                    pid, photo_url = selected or ('','')
                    row = dict(record, photoID=pid, photoURL=photo_url, localPhoto=True,
                               missingPhoto=not pid)
                    if previous.get('samples'):
                        row['samples']=previous['samples']
                    if not previous:
                        self.stats['added'] += 1
                    elif any(row.get(k)!=previous.get(k) for k in row if k!='samples'):
                        self.stats['changed'] += 1
                    self.rows[key] = row
                articles[source] = (ids,entry['gallery'])
                if self.all_photos:
                    for group in entry['gallery']:
                        if group:
                            pending[group[-1]] = group
            except (Unavailable, ValueError, TypeError, AttributeError, KeyError, IndexError):
                self.stats['failed'] += 1
        if not articles:
            raise Unavailable()
        for i,group in enumerate(pending.values()):
            self.report('photos', i, len(pending))
            if not self.photo(group):
                self.stats['missing'] += 1
        for ids, gallery in articles.values():
            keys = list(dict.fromkeys(self.assets.get(identifier(g[-1])) for g in gallery if g))
            for key in ids:
                row = self.rows[key]
                pid = row['photoID']
                if self.all_photos:
                    row['samples'] = [k for k in keys if k and k!=pid]
                    if not pid and row['samples']:
                        row['photoID'] = row['samples'].pop(0)
                        row['missingPhoto'] = False
        self.report('saving')
        rows = list(self.rows.values())
        available = {model for row in rows for model in row['models']}
        cameras = {group:[m for m in models if m in available]
                   for group,models in parser.FAMILIES.items() if available.intersection(models)}
        if not cameras:
            raise Unavailable()
        updated = datetime.now(timezone.utc).isoformat(timespec='seconds')
        self.client.check()
        put(self.folder/'library.json', dict(version=SCHEMA,rows=rows,cameras=cameras,updated=updated))
        return dict(phase='done',count=len(rows),updated=updated,**self.stats)


def sync(folder,emit,cancelled,all_photos=False):
    folder = Path(folder)
    try:
        folder.mkdir(mode=0o700,parents=True,exist_ok=True)
        with exclusive(folder):
            return Update(folder,emit,Client(cancelled),all_photos).collect()
    except Cancelled:
        return dict(phase='cancelled')
    except BlockingIOError:
        message = ('另一个窗口正在更新配方库。', 'Another update is already running.')
    except Paused:
        message = ('网站限流或网络中断。进度已保留，请稍后继续。', 'Network interruption or rate limit. Resume later.')
    except OSError:
        message = ('本地保存失败，请检查磁盘空间和写入权限。','Check free space and file permissions.')
    except Exception:
        message = ('无法获取公开目录或解析网页。请检查网络或稍后重试。','Could not load the recipe directory or parse the site. Try again later.')
    return dict(phase='error',zh=message[0],en=message[1])
