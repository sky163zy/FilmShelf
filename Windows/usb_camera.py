"""Windows host bridge. Importing this module never enumerates USB devices."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import re
import secrets
import sys
import threading
import time

_HERE = Path(__file__).resolve().parent
for _location in (_HERE.parent / 'camera', _HERE / 'camera'):
    if (_location / 'bridge.py').is_file():
        sys.path.insert(0, str(_location))
        break
import bridge
import winptp

BACKUPS = bridge.ROOT
_instance = secrets.token_bytes(16)
_guard = threading.Lock()
_probe = None


def _model(label):
    """Match whole labels. X-T2, X-T20 and X-T200 must remain distinct."""
    name = re.sub(r'^(?:FUJIFILM|FINEPIX)\s+', '', label.upper().strip())
    key = re.sub(r'[- ]', '', name)
    if re.fullmatch(r'X[QF]?[0-9]{1,3}(S|T|F|V|VI)?', key):
        return key
    if key == 'GFXETERNA55':
        return 'GFX ETERNA 55'
    if key == 'XT4ES':
        return 'X-T4 ES'
    if re.fullmatch(r'X(T|E|A|H|S|M|PRO)[0-9]{1,3}S?(II|III)?', key):
        return 'X-' + key[1:].replace('PRO', 'Pro').replace('II', ' II')
    if re.fullmatch(r'GFX(50|100)(R|S|RF)?(II)?', key):
        return key.replace('GFX50', 'GFX 50').replace('II', ' II')
    return ''


def detect():
    """Poll from the host worker. Fast path reads only local PnP device IDs.

    A generic product ID can trigger a GetDeviceInfo request (never a backup
    read). Debounce that query and never disclose raw Windows device paths.
    """
    global _probe
    message = dict(status='offline', model='', firmware='', reason='', id='')
    if sys.platform != 'win32':
        return message
    with _guard:
        try:
            items = winptp.devices()
        except (OSError, bridge.ptp.PtpError):
            _probe = None
            return dict(message, status='unknown', reason='driver')
        if len(items) != 1:
            _probe = None
            return dict(message, status='multiple' if items else 'offline')
        item, = items
        identity = sha256(_instance + item.path.encode('utf-8')).hexdigest()[:24]
        message['id'] = identity
        model = winptp.PRODUCTS.get(item.pid)
        if model:
            _probe = None
            return dict(message, status='connected', model=model)
        if _probe and _probe[0] == identity and _probe[1] > time.monotonic():
            return _probe[2].copy()
        result = execute({'action': 'identify'})
        model = _model(result.get('model', ''))
        if result.get('ok') and model:
            message.update(status='connected', model=model, firmware=result.get('firmware', ''))
        else:
            message.update(status='unknown', reason=result.get('code', 'model'))
        _probe = (identity, time.monotonic() + (300 if model else 3), message.copy())
        return message


def execute(request):
    """Run on the host worker, only after validating the UI request."""
    if isinstance(request, dict) and request.get('action') in {'read', 'preview', 'restorePreview', 'commit'}:
        if not request.get('model'):
            return dict(ok=False, code='model', error='请重新识别机身。', errorEN='Rescan the camera.')
    return bridge.response(request, root=BACKUPS)

