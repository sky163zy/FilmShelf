"""The Android host provides only a permission-scoped USB interface, never file paths from the UI."""
import json
from pathlib import Path
import struct

import bridge
from bridge import legacy, ptp
from syncfx import engine, network
from syncfx.catalog import merge_library, preferences

PROFILES = {
    'X-T3': dict(count=7, kind='early', exact='5.11'),
    'X-T2': dict(count=7, kind='gen3', min='4.10'),
    'X-T20': dict(count=7, kind='gen3', min='2.00')
}


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


class Transport:
    """PTP/USB framing, including partial reads and multiple containers per bulk transfer."""
    def __init__(self, port, session=True):
        self.port = port
        self.tid = 0 if session else -1
        self.buffer = bytearray()
        self.opened = self.broken = False
        try:
            port.claim()
            if session:
                code, _ = self.command(0x1002, [1])
                if code != ptp.OK:
                    raise ptp.PtpError('OpenSession failed', code)
                self.opened = True
        except Exception as exc:
            port.release()
            raise ptp.PtpError('Could not claim USB session') from exc

    def need(self, size):
        while len(self.buffer) < size:
            packet = self.port.receive()
            if packet is None or not len(packet):
                raise ptp.PtpError('Empty transfer')
            self.buffer.extend(bytes(packet))

    def exchange(self, op, args, data=None):
        self.tid += 1
        try:
            self.port.transmit(ptp.pack_command(op, self.tid, args))
            if data is not None:
                self.port.transmit(ptp.pack_data(op, self.tid, data))
            result = None
            while True:
                self.need(12)
                length, kind, code, tid = struct.unpack_from('<IHHI', self.buffer)
                if not 12 <= length <= 1048588 or tid != self.tid:
                    raise ptp.PtpError('Unexpected PTP header')
                self.need(length)
                body = bytes(self.buffer[12:length])
                del self.buffer[:length]
                if kind == 3 and not self.buffer and len(body) <= 20 and len(body) % 4 == 0:
                    return code, result or b''
                if kind != 2 or data is not None or code != op or result is not None:
                    raise ptp.PtpError('Invalid PTP data phase')
                result = body
        except Exception as exc:
            self.broken = True
            raise ptp.PtpError('USB transfer failed') from exc

    def command(self, code, params=()):
        return self.exchange(code, params)

    def send(self, code, params, payload):
        return self.exchange(code, params, payload)[0]

    def close(self):
        try:
            if self.opened and not self.broken:
                self.command(0x1003)
        except ptp.PtpError:
            pass
        finally:
            self.port.release()


class Phone:
    def __init__(self, folder, catalog, prefs):
        self.root = Path(folder)
        self.library = self.root / 'Library'
        data = json.loads(catalog)
        self.base = {r['id']: r for r in data['rows']}
        self.families = data['cameras']
        self.prefs = preferences(json.loads(prefs))
        self.camera = self.pending = None
        self.read = False

    def snapshot(self, initial=True):
        self.rows, models, updated = merge_library(self.base, self.families, engine.read_library(self.library))
        result = dict(rows=list(self.rows.values()), cameras=models, updated=updated)
        if initial:
            result.update(usbProfiles=PROFILES, **self.prefs)
        return encode(result)

    def article(self, key):
        return self.rows.get(key, {}).get('source', '')

    def identify(self, port):
        self.camera = self.pending = None
        self.read = False
        with bridge.closing(Transport(port, session=False)) as link:
            rc, data = link.command(0x1001)
            if rc != ptp.OK:
                raise ptp.PtpError('No DeviceInfo')
        maker, name, firmware = bridge.device_fields(data, display_only=True)
        if maker.upper() != 'FUJIFILM' or not name:
            raise ValueError('Unknown camera')
        model = next((m for m in PROFILES if legacy.same_model(name, m)), name)
        if model in PROFILES:
            self.camera = bridge.Camera(model, transport=lambda: Transport(port))
            self.camera.firmware, self.camera.body = bridge.identity(data, model)
        return encode(dict(status='connected', model=model, firmware=firmware))

    def perform(self, raw, confirmed=False):
        req = json.loads(raw)
        action = req['action']
        camera = self.camera
        if camera is None:
            return encode(dict(ok=False, code='changed'))
        model = camera.model
        cmd = dict(action=action, model=model)
        pending, self.pending = self.pending, None
        if action in ('preview', 'restorePreview', 'commit') and not self.read:
            return encode(dict(ok=False, error='请先点击「读取并备份」，核对机内设置。', errorEN='Read and back up the camera first.'))
        if action == 'preview':
            row = self.rows.get(req.get('id'))
            if (not row or model not in row['models'] or row.get('approximate')
                    or set(row['groups']) & {'IR','Video'} or (model == 'X-T3' and not row.get('usbXT3'))):
                return encode(dict(ok=False, error='此配方不适用于当前机身。', errorEN='Incompatible recipe.'))
            cmd.update(slot=req.get('slot'), recipe=row, includeSharedWB=model=='X-T3' and req.get('shared') is True)
        elif action == 'restorePreview':
            cmd.update(backup=req.get('backup'))
        elif action == 'commit':
            if not confirmed or not pending or req.get('token') != pending:
                return encode(dict(ok=False, code='cancel'))
            cmd.update(token=pending, confirm=True, allowUnverified=True)
        elif action not in ('read', 'backups'):
            raise ValueError('Invalid request')
        result = bridge.response(cmd, root=self.root/'Backups', camera=camera)
        if action in ('read', 'commit'):
            self.read = bool(result['ok'])
        if result['ok'] and action in ('preview','restorePreview'):
            self.pending = result.get('token')
        result.pop('directory', None)
        return encode(result)

    def update(self, host, all_photos):
        def progress(value):
            host.progress(encode(value))
        status = engine.sync(self.library, progress, host.cancelled, all_photos)
        if status.get('phase') == 'done':
            host.updated(self.snapshot(False))
        progress(status)
