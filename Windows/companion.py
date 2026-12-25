"""GUI-independent host for App/studio.js. Only native dialogs introduce paths."""
from __future__ import annotations

from collections import deque
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import threading
from uuid import uuid4

if __package__:
    from . import develop
else:
    import develop


_EXTENSIONS = {'.raf', '.jpg', '.jpeg', '.png', '.tif', '.tiff', '.heic', '.heif'}


def _part(value, limit):
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '-', value).strip(' .')
    clean = clean.encode('utf-8', 'replace')[:limit].decode('utf-8', 'ignore').rstrip(' .')
    if re.fullmatch(r'(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?', clean):
        clean = '_' + clean
    return clean or 'photo'


def _publish(folder, source, recipe, payload, stop):
    """Publish a complete JPEG without replacing a file created during export."""
    if not payload:
        raise OSError('Empty JPEG')
    stem = _part(source.stem, 155) + '-' + _part(recipe, 70)
    temp = NamedTemporaryFile(prefix='.filmshelf-', suffix='.tmp', dir=folder, delete=False)
    path = Path(temp.name)
    try:
        with temp:
            temp.write(payload)
        number = 1
        while not stop.is_set():
            suffix = '' if number == 1 else f'-{number}'
            target = folder / f'{stem}{suffix}.jpg'
            try:
                if os.name == 'nt':
                    # Windows rename raises FileExistsError on collision.
                    os.rename(path, target)
                else:
                    os.link(path, target)
                return True
            except FileExistsError:
                number += 1
        return False
    finally:
        path.unlink(missing_ok=True)


class Studio:
    """Serialize full-size decodes. Native dialogs always run on the caller's thread."""

    def __init__(self, send, choose_files, choose_folder, reveal, lang, lookup):
        self._send = send
        self._choose_files, self._choose_folder = choose_files, choose_folder
        self._reveal, self._lang, self._lookup = reveal, lang, lookup
        self._paths, self._ids = {}, {}
        self._imports, self._thumbs = deque(), deque()
        self._last_folder = None
        self._pending = self._current = self._batch = None
        self._clear = self._closed = False
        self._stop = threading.Event()
        self._work = threading.Condition()
        self._worker = threading.Thread(target=self._run, name='FilmShelf.Photos', daemon=True)
        self._worker.start()

    @property
    def exporting(self):
        with self._work:
            return self._batch is not None

    def close(self):
        with self._work:
            self._closed = True
            self._stop.set()
            self._work.notify()
        if threading.current_thread() is not self._worker:
            self._worker.join(timeout=.2)

    def _emit(self, kind, **data):
        if not self._closed:
            self._send(dict(type=kind, **data))

    def add(self, paths):
        """Add paths from the native picker or from the app's file-open handler."""
        with self._work:
            if paths and not self._closed and not self._batch:
                self._imports.append(tuple(paths))
                self._work.notify()

    def _import(self, paths):
        photos = []
        seen = set()
        for value in paths:
            if self._closed:
                return
            try:
                path = Path(os.path.abspath(value))
                if path.suffix.lower() not in _EXTENSIONS or path in seen or not path.is_file():
                    continue
            except (OSError, TypeError, ValueError):
                continue
            seen.add(path)
            with self._work:
                key = self._ids.setdefault(path, uuid4().hex)
                self._paths[key] = path
                photos.append(dict(id=key, name=path.name))
                self._thumbs.append((key, path))
        if photos:
            self._emit('add', photos=photos)

    def _item(self, request):
        if not isinstance(request, dict):
            return None
        key, recipe = request.get('id'), request.get('recipe')
        if not isinstance(key, str) or not isinstance(recipe, str):
            return None
        with self._work:
            path = self._paths.get(key)
        record = self._lookup(recipe) if path else None
        if not isinstance(record, dict) or not isinstance(record.get('settings'), dict):
            return None
        return path, recipe, record['settings'].copy()

    def receive(self, request):
        if self._closed or not isinstance(request, dict):
            return
        action = request.get('action')
        if action == 'photoCancel':
            self._stop.set()
        elif self.exporting:
            return
        elif action == 'photoOpen':
            self.add(self._choose_files())
        elif action == 'photoRemove':
            ids = request.get('ids')
            if isinstance(ids, list):
                with self._work:
                    for key in ids:
                        if isinstance(key, str) and key in self._paths:
                            del self._ids[self._paths.pop(key)]
                    self._pending = self._current = None
                    self._clear = True
                    self._work.notify()
        elif action == 'photoPreview':
            item = self._item(request)
            if item and type(request.get('serial')) is int:
                with self._work:
                    self._pending = self._current = (request['id'], request['serial'], item)
                    self._work.notify()
        elif action == 'photoExport':
            self._export(request)
        elif action == 'photoReveal' and self._last_folder:
            self._reveal(self._last_folder)

    def _export(self, request):
        wanted = request.get('items')
        options = {k: request.get(k) for k in ('edge', 'quality', 'maxWidth', 'maxHeight')}
        if (not isinstance(wanted, list) or not wanted
                or any(type(v) is not int or not 0 <= v <= 65535 for v in options.values())
                or not 1 <= options['quality'] <= 100):
            return self._emit('invalid')
        items = [self._item(row) for row in wanted]
        if not all(items):
            return self._emit('invalid')
        folder = self._choose_folder()
        if not folder:
            return self._emit('dismissFolder')
        with self._work:
            self._stop.clear()
            self._batch = (items, options, Path(folder), self._lang() == 'en')
            self._work.notify()

    def _run(self):
        while True:
            with self._work:
                self._work.wait_for(lambda: self._closed or self._clear or self._batch or
                                    self._pending or self._imports or self._thumbs)
                if self._closed:
                    develop.clear()
                    return
                if self._clear:
                    self._clear = False
                    develop.clear()
                    continue
                if self._batch:
                    fn, args = self._render_batch, self._batch
                elif self._pending:
                    fn, args = self._preview, (self._pending,)
                    self._pending = None
                elif self._imports:
                    fn, args = self._import, (self._imports.popleft(),)
                else:
                    fn, args = self._thumbnail, self._thumbs.popleft()
            fn(*args)

    def _thumbnail(self, key, path):
        if key not in self._paths:
            return
        try:
            data = develop.thumbnail(path)
        except Exception:
            return  # Selecting this photo will show its localized decode error.
        if key in self._paths:
            self._emit('thumb', id=key, src=data)

    def _preview(self, task):
        key, serial, (path, _, settings) = task
        try:
            pair = develop.preview(path, settings)
        except develop.DevelopError as exc:
            pair = dict(zh=exc.zh, en=exc.en)
        except Exception:
            pair = dict(zh='无法打开照片。请检查文件是否完整。', en='Cannot open this photo. Check its contents.')
        if task is self._current:
            self._emit('preview', id=key, serial=serial, **pair)

    def _render_batch(self, items, options, folder, english):
        saved, errors = 0, []
        self._emit('start', total=len(items))
        for path, recipe, settings in items:
            if self._stop.is_set():
                break
            try:
                payload = develop.jpeg(path, settings, **options)
                if self._stop.is_set() or not _publish(folder, path, recipe, payload, self._stop):
                    break
                saved += 1
                del payload
            except Exception as exc:
                if self._stop.is_set():
                    break
                if isinstance(exc, develop.DevelopError):
                    message = exc.en if english else exc.zh
                else:
                    message = ('Cannot save the JPEG. Check folder access and free space.' if english
                               else '无法保存 JPEG，请检查文件夹权限和可用空间。')
                errors.append(dict(name=path.name, error=message))
            self._emit('progress', total=len(items), completed=saved+len(errors), name=path.name)
        with self._work:
            self._last_folder = folder if saved else None
            self._batch = None
        self._emit('done', saved=saved, folder=folder.name, errors=errors,
                   cancelled=saved+len(errors) < len(items))
