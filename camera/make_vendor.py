"""Rebuild the isolated, offline USB dependencies from verified PyPI wheels."""
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
import json
import sys

HOME = Path(__file__).resolve().parent
VENDOR = HOME / 'vendor'
LICENSES = HOME / 'LICENSES'

WHEELS = {
    'fujistuff-0.1.1-py3-none-any.whl': 'c68bfe79dbbc5d73c23154f3a23dec4ac4ed8345d8a55a426a6418d2871940cc',
    'pyusb-1.3.1-py3-none-any.whl': 'bf9b754557af4717fe80c2b07cc2b923a9151f5c08d17bdb5345dac09d6a0430',
    'pyyaml-6.0.3-cp314-cp314-macosx_11_0_arm64.whl': '34d5fcd24b8445fadc33f9cf348c1047101756fd760b4dacb5c3e99755703310',
    'libusb_package-1.0.30.1-py3-none-macosx_11_0_arm64.whl': '46c7ca9931c46cd63ff89ce17c947653c3c5dec46a441c6bc103f1fda86d52df',
    'libusb_package-1.0.30.1-py3-none-win_amd64.whl': '57ed575796016854a85fb6e58a6735e26b166c46a98a6bd2d636caae98638a68',
}

def prepare(folder):
    folder.mkdir(parents=True, exist_ok=True)
    for wheel, digest in WHEELS.items():
        path = folder / wheel
        if not path.exists():
            package, version, _ = wheel.split('-', 2)
            with urlopen(f'https://pypi.org/pypi/{package}/{version}/json', timeout=30) as response:
                url = next(u['url'] for u in json.load(response)['urls'] if u['filename'] == wheel)
            if not url.startswith('https://files.pythonhosted.org/'):
                raise ValueError(url)
            with urlopen(url, timeout=60) as response:
                path.write_bytes(response.read())
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f'Unrecognized wheel: {wheel}')

    VENDOR.mkdir(exist_ok=True)
    LICENSES.mkdir(exist_ok=True)
    with ZipFile(VENDOR / 'modules.zip', 'w') as bundle:
        for wheel in WHEELS:
            package = wheel.split('-')[0]
            with ZipFile(folder / wheel) as archive:
                for name in sorted(archive.namelist()):
                    if name.endswith('/LICENSE'):
                        (LICENSES / (package + '.txt')).write_bytes(archive.read(name).replace(b'\r\n', b'\n'))
                    elif name == 'fujistuff/cameras/xt3.yaml':
                        (VENDOR / 'xt3.yaml').write_bytes(archive.read(name))
                    elif name in ('libusb_package/libusb-1.0.dylib', 'libusb_package/libusb-1.0.dll'):
                        (VENDOR / Path(name).name).write_bytes(archive.read(name))
                    elif (name in ('fujistuff/__init__.py', 'fujistuff/blob.py', 'fujistuff/catalogue.py',
                                   'fujistuff/ptp.py') or
                          name.startswith(('usb/', 'yaml/')) and name.endswith('.py')):
                        bundle.writestr(ZipInfo(name), archive.read(name), compress_type=ZIP_DEFLATED)

if __name__ == '__main__':
    prepare(Path(sys.argv[1]))
