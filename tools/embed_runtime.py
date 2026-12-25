"""Bundle the private Apple silicon USB and catalog helper in a staged .app."""
from pathlib import Path
from subprocess import run, check_output
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import json
import os
import sys

TOOLS = Path(__file__).resolve().parent
PYTHON = Path(os.environ.get('FILMSHELF_PYTHON_FRAMEWORK',
                             '/Library/Frameworks/Python.framework/Versions/3.14'))
STDLIB = PYTHON / 'lib/python3.14'
INSTALL_ID = '@executable_path/../Frameworks/libFilmPython.dylib'
# Only include stdlib extensions with system dependencies. hashlib uses
# CPython's own hash modules. HTTPS is handled by /usr/bin/curl on macOS.
EXTENSIONS = """
_asyncio _bisect _blake2 _bz2 _ctypes _elementtree _heapq _hmac _interpreters _json _md5
_pickle _posixsubprocess _queue _random _scproxy _sha1 _sha2 _sha3 _socket _struct _uuid
array binascii fcntl grp math pyexpat select unicodedata zlib
""".split()
PACKAGES = """
asyncio collections compression concurrent ctypes email encodings html http importlib
json logging pathlib re string sysconfig tomllib unittest urllib xml zipfile
""".split()

# Exercise lazy imports, XML/HTML parsing, concurrency and subprocess support
# in the actual isolated interpreter without opening a network connection.
CATALOG_CHECK = r'''
import datetime, email.utils, fcntl, hashlib, html.parser, http.client, ipaddress
import json, random, re, secrets, shutil, signal, socket, subprocess, tempfile
import threading, unicodedata, urllib.request, urllib.error, urllib.parse, urllib.robotparser
import xml.etree.ElementTree as ET
import xml.parsers.expat
from concurrent.futures import ThreadPoolExecutor
rules = urllib.robotparser.RobotFileParser()
rules.parse(['User-agent: *', 'Disallow: /private/'])
url = urllib.parse.urljoin('https://example.invalid/', 'private/recipe')
assert not rules.can_fetch('FilmShelf', urllib.request.Request(url).full_url)
html.parser.HTMLParser().feed('<p>FilmShelf &amp; samples</p>')
assert ET.fromstring('<url><loc>sample</loc></url>').findtext('loc') == 'sample'
with ThreadPoolExecutor(max_workers=1) as pool:
    assert pool.submit(hashlib.sha256, b'data').result().digest() == hashlib.sha256(b'data').digest()
assert b'https' in subprocess.check_output(['/usr/bin/curl', '-q', '--version']).lower()
'''


def command(*args):
    run(args, check=True)


def thin(source, output):
    command('lipo', source, '-thin', 'arm64', '-output', output)
    output.chmod(0o755)


def sign(path):
    result = run(['codesign', '--force', '--sign', '-', '--timestamp=none', path],
                 capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError('Could not sign '+str(path)+': '+result.stderr)


def check_links(*files):
    for line in check_output(['otool','-L',*files], text=True).splitlines():
        if ' (compatibility version ' not in line:
            continue
        target = line.strip().split(' (compatibility version ')[0]
        if target != INSTALL_ID and not target.startswith(('/System/Library/', '/usr/lib/')):
            raise RuntimeError('Unexpected dynamic dependency: '+target)


def build(app):
    contents = app.resolve() / 'Contents'
    resources = contents / 'Resources'
    bridge = resources / 'camera/bridge.py'
    if app.suffix != '.app' or not bridge.is_file():
        raise ValueError('Expected a staged .app with camera/bridge.py')
    if not (PYTHON / 'Python').is_file():
        raise FileNotFoundError('Building FilmUSB requires the python.org macOS universal2 Python 3.14 framework')
    frameworks = contents / 'Frameworks'
    helper = contents / 'MacOS/FilmUSB'
    runtime = resources / 'runtime'
    for directory in (frameworks, helper.parent, runtime):
        directory.mkdir(parents=True, exist_ok=True)
    lib = frameworks / 'libFilmPython.dylib'
    thin(PYTHON / 'Python', lib)
    command('codesign', '--remove-signature', lib)
    command('install_name_tool', '-id', INSTALL_ID, lib)
    sign(lib)
    command('clang', '-target', 'arm64-apple-macos11', '-Os',
            '-I'+str(PYTHON / 'include/python3.14'), TOOLS / 'embed_runtime.c', lib, '-o', helper)
    sign(helper)
    extensions = []
    for name in EXTENSIONS:
        source = STDLIB / 'lib-dynload' / (name+'.cpython-314-darwin.so')
        output = frameworks / source.name
        thin(source, output)
        sign(output)
        extensions.append(output)
    check_links(lib, helper, *extensions)
    with ZipFile(runtime / 'python314.zip', 'w') as archive:
        names = set(check_output([PYTHON / 'bin/python3.14', '-I', '-S', '-B', '-c',
                                  'import sys; print(*sys.stdlib_module_names)'], text=True).split())
        sources = [path for path in STDLIB.glob('*.py') if path.stem in names]
        for package in PACKAGES:
            sources.extend((STDLIB / package).rglob('*.py'))
        for source in sorted(sources):
            name = source.relative_to(STDLIB).as_posix()
            if name in {'antigravity.py', 'this.py', 'turtle.py'}:
                continue
            archive.writestr(ZipInfo(name), source.read_bytes(), compress_type=ZIP_DEFLATED)
        archive.writestr(ZipInfo('LICENSE.txt'), (STDLIB / 'LICENSE.txt').read_bytes())
    # Deliberately poison external Python paths and remove access to tools on PATH.
    env = dict(PATH='/nonexistent', PYTHONHOME='/nonexistent', PYTHONPATH='/nonexistent', LC_ALL='C')
    def check(*args):
        return check_output([helper, '-I', '-S', '-B', *args], input='{"action":"diagnose"}',
                            env=env, cwd='/', text=True)
    paths = json.loads(check('-c', 'import sys,json; print(json.dumps([sys.prefix,*sys.path]))'))
    if paths != [str(contents), str(runtime / 'python314.zip'), str(frameworks)]:
        raise RuntimeError('Unexpected Python paths: '+repr(paths))
    check('-c', CATALOG_CHECK)
    print('PASS isolated catalog helper, HTML, XML, URL rules and system curl')
    response = json.loads(check(bridge))
    if not response.get('ok'):
        raise RuntimeError(response)
    print('PASS bundled FilmUSB runtime and USB backend:',response)


if __name__ == '__main__':
    build(Path(sys.argv[1]))
