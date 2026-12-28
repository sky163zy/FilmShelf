"""Build and check a self-contained FilmShelf folder on Windows x64."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from prepare import ROOT, prepare

VERSION = '1.7.0'


def compile_app(app):
    compiler = Path(os.environ['WINDIR']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    if not compiler.is_file():
        raise RuntimeError('Please install Microsoft .NET Framework 4.8 (x64).')
    refs = ['System.Drawing.dll', 'System.Core.dll', 'System.Web.Extensions.dll',
            'System.Windows.Forms.dll', app / 'Microsoft.Web.WebView2.Core.dll',
            app / 'Microsoft.Web.WebView2.WinForms.dll']
    subprocess.run([compiler, '/nologo', '/target:winexe', '/platform:x64', '/codepage:65001',
                    '/optimize+', '/win32icon:' + str(HERE / 'FilmShelf.ico'),
                    '/win32manifest:' + str(HERE / 'app.manifest'),
                    '/out:' + str(app / 'FilmShelf.exe'),
                    *('/reference:' + str(dll) for dll in refs), HERE / 'FilmShelf.cs'],
                   cwd=ROOT, check=True)


def verify(app, smoke):
    python = [app / 'runtime/python.exe', '-I', '-B']
    # Resolve imports against the staged bundle, even for a headless build.
    subprocess.run(python + ['-c', 'import os,sys,numpy,rawpy,sqlite3,ssl,PIL.ImageCms; '
                            'sys.path.insert(0,os.getcwd()); from recipeio.exchange import Collection'],
                   cwd=app, check=True)
    for script in (['camera/test_windows.py', '-q'],
                   ['-m', 'unittest', 'discover', '-s', 'Windows/tests', '-q']):
        subprocess.run(python + script, cwd=ROOT, check=True)
    if smoke:
        result = subprocess.run([app / 'FilmShelf.exe', '--smoke'], cwd=app, timeout=240)
        log = app / 'smoke-ok.log'
        if result.returncode or not log.exists():
            for err in app.glob('smoke-*.log'):
                print(err.read_text(encoding='utf-8-sig', errors='replace'))
            raise RuntimeError('WebView2 smoke test failed')
        print('WebView2 OK', log.read_text(encoding='utf-8-sig'))


def package(app, destination):
    """Archive a clean, newly prepared app and check every entry."""
    private = (app / 'PRIVATE.txt').exists()
    destination.mkdir(parents=True, exist_ok=True)
    name = f'FilmShelf-{VERSION}-Windows-x64' + ('-PRIVATE' if private else '') + '.zip'
    target = destination / name
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        part = Path(tmp) / name
        with ZipFile(part, 'w', ZIP_DEFLATED, compresslevel=6) as archive:
            for src in sorted(app.rglob('*')):
                if (src.is_file() and '__pycache__' not in src.parts and
                        src.suffix not in ('.log', '.pyc') and not src.name.startswith('.')):
                    archive.write(src, 'FilmShelf/' + src.relative_to(app).as_posix())
        with ZipFile(part) as archive:
            for required in ['FilmShelf.exe', 'runtime/python.exe', 'Windows/host.py', 'recipeio/exchange.py',
                             'UI/index.html', 'recipes.sqlite', 'docs/SOURCES.md', 'docs/DISCLAIMER.md', 'docs/FORMAT.md']:
                archive.getinfo('FilmShelf/' + required)
            damaged = archive.testzip()
            if damaged:
                raise RuntimeError('Damaged ZIP entry ' + damaged)
        part.replace(target)
    digest = sha256(target.read_bytes()).hexdigest()
    target.with_suffix('.zip.sha256').write_bytes((digest + '  ' + name + '\n').encode('ascii'))
    print(target, digest)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--smoke', action='store_true', help='Verify a real WebView2 window on the desktop.')
    parser.add_argument('--private', action='store_true', help='Local library only. Do not distribute this ZIP.')
    args = parser.parse_args()
    if sys.platform != 'win32':
        parser.error('Use 64-bit Windows to build. For resources only, use prepare.py.')
    dest = ROOT / '.build' / ('private' if args.private else 'dist')
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest) as temp:
        app = Path(temp) / 'FilmShelf'
        prepare(app, args.private)
        compile_app(app)
        verify(app, args.smoke)
        package(app, dest)


if __name__ == '__main__':
    main()
