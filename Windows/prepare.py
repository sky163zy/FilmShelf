"""Stage the Windows x64 app resources using Python 3.9+ on Windows or macOS.

    python Windows/prepare.py --output .build/win-app

The default generates only the independent example library. An explicitly
private build uses the local collection. Always use an empty output directory.
No pip installation, system changes, or camera access are required.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from hashlib import sha256
from http.client import HTTPException
import json
from pathlib import Path
import re
import shutil
import sqlite3
import ssl
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / '.build' / 'win-deps'
# The cache can also be populated offline. Filenames are the dictionary keys.
ARCHIVES = {
    'python.zip': (
        'https://www.python.org/ftp/python/3.13.9/python-3.13.9-embed-amd64.zip',
        '91d828c2da3a029b41699e918674a0cb379c02cf20dab9c501306885f837402a'),
    'webview.zip': (
        'https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/1.0.3537.50/microsoft.web.webview2.1.0.3537.50.nupkg',
        '5ea526bbd728adda0da4d31219267e96460494a427e4894c4e09d9f320f4b9aa'),
    'numpy-2.5.5-cp313-cp313-win_amd64.whl': (
        'https://files.pythonhosted.org/packages/45/74/bb9161943fb65caf24e4bb04c788f5c7815e6cb78ac595e7f46781033c82/numpy-2.5.5-cp313-cp313-win_amd64.whl',
        'e0608d1585557b68dcb6a70a41654f7536567960afad79d91752d2863b242b68'),
    'pillow-13.0.0-cp313-cp313-win_amd64.whl': (
        'https://files.pythonhosted.org/packages/d7/ed/1b16fb66a37e1b9e41370b93b2c614c7da761a5b2a41dc333f7af4639962/pillow-13.0.0-cp313-cp313-win_amd64.whl',
        '9dda0788a9932776a75d8bcc020076edc308ce2508b51f6739a45e3158b3fc42'),
    'rawpy-0.28.0-cp313-cp313-win_amd64.whl': (
        'https://files.pythonhosted.org/packages/d4/01/32de29d5a43067d41d48e8c4c0b2de28d33843de6019fe65581cc565ba59/rawpy-0.28.0-cp313-cp313-win_amd64.whl',
        '5dddd07b8c126402962f75562a66f94b30ee554405d5b4ae4d4ca2dbad8c5aca'),
}


def dependency(name):
    url, digest = ARCHIVES[name]
    path = CACHE / name
    CACHE.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        print('Downloading', name, flush=True)
        with TemporaryDirectory(dir=CACHE) as tmp:
            part = Path(tmp) / name
            context = ssl.create_default_context()
            if sys.platform == 'darwin' and Path('/etc/ssl/cert.pem').is_file():
                context.load_verify_locations('/etc/ssl/cert.pem')
            try:
                with urlopen(url, timeout=60, context=context) as response, part.open('wb') as out:
                    if not response.geturl().startswith('https://'):
                        raise OSError('Expected HTTPS')
                    shutil.copyfileobj(response, out)
            except (OSError, HTTPException) as exc:
                raise ValueError(f'Cannot download {name}. For an offline build save {url} as {path}. {exc}') from exc
            if sha256(part.read_bytes()).hexdigest() != digest:
                raise ValueError(f'Incorrect SHA-256 for {url}. Expected {digest}.')
            part.replace(path)
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f'Incorrect SHA-256 for {path}. Replace it with {url} (SHA-256 {digest}).')
    return path


def runtime(output):
    """All five archives are pinned and verified before extraction."""
    files = {name: dependency(name) for name in ARCHIVES}
    python = output / 'runtime'
    packages = python / 'Lib' / 'site-packages'
    packages.mkdir(parents=True)
    with ZipFile(files['python.zip']) as archive:
        archive.extractall(python)
    # Keep isolated _pth startup. host.py inserts its own directory explicitly.
    (python / 'python313._pth').write_bytes(b'python313.zip\r\n.\r\nLib\\site-packages\r\n')
    for name, path in files.items():
        if name.endswith('.whl'):
            with ZipFile(path) as wheel:
                wheel.extractall(packages)

    # NumPy's wheel gives this Microsoft DLL a hash suffix. rawpy's raw_r.dll
    # imports the same library under its original name. Keep both import paths.
    [cpp] = (packages / 'numpy.libs').glob('msvcp140-*.dll')
    if sha256(cpp.read_bytes()).hexdigest() != 'a4c2229bdc2a2a630acdc095b4d86008e5c3e3bc7773174354f3da4f5beb9cde':
        raise ValueError('Unexpected Microsoft C++ runtime in the NumPy wheel')
    shutil.copyfile(cpp, python / 'msvcp140.dll')
    for component in ('vcruntime140.dll', 'vcruntime140_1.dll', 'python.exe', 'python313.dll',
                      'python313.zip', 'sqlite3.dll', 'Lib/site-packages/rawpy/vcomp140.dll',
                      'Lib/site-packages/rawpy/raw_r.dll'):
        if not (python / component).stat().st_size:
            raise ValueError('Missing runtime component ' + component)

    licenses = output / 'LICENSES'
    licenses.mkdir()
    with ZipFile(files['webview.zip']) as package:
        for item in ('runtimes/win-x64/native/WebView2Loader.dll',
                     'lib/net462/Microsoft.Web.WebView2.Core.dll',
                     'lib/net462/Microsoft.Web.WebView2.WinForms.dll'):
            (output / Path(item).name).write_bytes(package.read(item))
        for notice in ('LICENSE.txt', 'NOTICE.txt'):
            (licenses / ('WebView2-' + notice)).write_bytes(package.read(notice))
    shutil.copyfile(python / 'LICENSE.txt', licenses / 'CPython.txt')
    for source in packages.glob('*.dist-info/licenses'):
        shutil.copytree(source, licenses / source.parent.name.split('.dist-info')[0])
    details = ['Windows x64 dependencies and SHA-256 digests', '',
               'The Python runtime and wheel licenses are included in this directory.',
               'The original license folders also remain inside runtime/Lib/site-packages.',
               'Camera and USB component notices are under camera/LICENSES.',
               'The MSVCP140 runtime in the NumPy wheel is also provided under its original filename.',
               'WebView2Loader requires the Microsoft Edge WebView2 Runtime on the target PC.', '']
    for name, (url, digest) in ARCHIVES.items():
        details.extend((name, url, digest, ''))
    (licenses / 'Components.txt').write_text('\n'.join(details), encoding='utf-8')


def application(output):
    for name in ('host.py', 'companion.py', 'develop.py', 'usb_camera.py'):
        copy(output, 'Windows/' + name)
    # Copy the engine code only, never its local cache or personal photos.
    for source in sorted((ROOT / 'recipeio').glob('*.py')):
        copy(output, 'recipeio/' + source.name)
    if not (output / 'recipeio/exchange.py').is_file():
        raise ValueError('Missing offline recipe exchange')
    for suffix in ('*.css', '*.js', '*.html'):
        for source in (ROOT / 'App').glob(suffix):
            shutil.copyfile(source, output / 'UI' / source.name)
    for name in ('bridge.py', 'legacy.py', 'direct.py', 'winptp.py', 'vendor/xt3.yaml',
                 'vendor/modules.zip', 'vendor/libusb-1.0.dll', 'README.md', 'DIRECT.md'):
        copy(output, 'camera/' + name)
    if (ROOT / 'camera/WINDOWS.md').is_file():
        copy(output, 'camera/WINDOWS.md')
    shutil.copytree(ROOT / 'camera/LICENSES', output / 'camera/LICENSES',
                    ignore=shutil.ignore_patterns('.*', '*.dylib'))
    for name in ('docs/SOURCES.md', 'docs/DISCLAIMER.md', 'docs/FORMAT.md'):
        copy(output, name)
    for name in ('LICENSE', 'LICENSE.md', 'Windows/README.md', 'docs/WINDOWS.md'):
        if (ROOT / name).is_file():
            copy(output, name)


def copy(output, relative):
    path = output / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / relative, path)


def library(output, private):
    photos = output / 'UI/photos'
    photos.mkdir(parents=True)
    if private:
        source = ROOT / 'Library'
    else:
        sys.path.insert(0, str(ROOT / 'tools'))
        import public_library
        source = output.parent / 'examples'
        public_library.build(source)
    db_path = output / 'recipes.sqlite'
    shutil.copyfile(source / 'recipes.sqlite', db_path)
    with closing(sqlite3.connect(db_path.as_uri()+'?mode=ro&immutable=1', uri=True)) as db:
        if db.execute('PRAGMA integrity_check').fetchone() != ('ok',):
            raise ValueError('Invalid recipe database')
        rows = [json.loads(raw) for raw, in db.execute('SELECT json FROM recipes')]
        if not rows or (not private and not all(row.get('original') and row['author'] == 'FilmShelf' for row in rows)):
            raise ValueError('Empty catalog or unexpected content in the example build')
        count = db.execute('SELECT count(*) FROM cameras').fetchone()[0]
    names = {row['photoID'] for row in rows}
    for name in names:
        if not re.fullmatch(r'[A-Za-z0-9_-]+', name):
            raise ValueError('Invalid photo identifier')
        shutil.copyfile(source / 'photos' / (name+'.jpg'), photos / (name+'.jpg'))
    if private:
        (output / 'PRIVATE.txt').write_text('Personal offline catalog. Do not publish this build.\n', encoding='utf-8')
    print(f'{len(rows)} recipes, {len(names)} images, {count} camera filters.')


def prepare(output, private=False):
    output = output.absolute()
    if output.is_symlink() or output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError('Choose a new or empty output directory to keep private and public builds separate.')
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / 'stage'
        stage.mkdir()
        library(stage, private)
        application(stage)
        runtime(stage)
        if output.exists():
            output.rmdir()  # Only succeeds while the destination is still empty.
        stage.rename(output)
    print('Prepared', 'private' if private else 'public', 'Windows x64 files in', output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--private', action='store_true', help='Use personal offline content. Do not publish.')
    args = parser.parse_args()
    try:
        prepare(args.output, args.private)
    except (OSError, ValueError, BadZipFile, sqlite3.DatabaseError) as error:
        parser.exit(1, 'Build failed. ' + str(error) + '\n')
