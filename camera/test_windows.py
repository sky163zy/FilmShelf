"""Offline tests for Windows PnP matching, WPD transfers and USB routing.

No device discovery or actual device access, including on a Windows host.
"""
from contextlib import contextmanager
import ctypes as c
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / 'Windows')]
import usb_camera as host
import bridge as b
import winptp as w
import test_bridge as t3
import test_legacy as legacy
import test_direct as direct

T2 = r'USB\VID_04CB&PID_02CD\CAMERA123'
T20 = r'USB\VID_04CB&PID_02D4\CAMERA234'
T3 = r'USB\VID_04CB&PID_02DD\CAMERA345'
T5 = r'USB\VID_04CB&PID_02FC\CAMERA456'
GENERIC = r'USB\VID_04CB&PID_02EA\CAMERA567'


class Reply:
    def __init__(self, values):
        self.values = values

    def number(self, prop, default=None):
        return self.values.get(prop, default)

    def cookie(self):
        return 'cookie'

    def data(self):
        return self.values[w.DATA]


class VirtualPort:
    """Transport mock that requires the real sequence of MTP data phases."""
    def __init__(self, cable):
        self.cable = cable
        self.closed = False
        self.log = []
        self.partial = False
        self.active = False

    @contextmanager
    def request(self, operation, fields):
        assert not self.closed
        self.log.append(operation)
        if operation in (w.START_READ, w.START_WRITE):
            assert not self.active
            self.active = True
            self.code = fields[w.OPCODE]
            self.params = fields[w.ARGUMENTS]
            self.read = operation == w.START_READ
            if self.read:
                self.status, self.data = self.cable.command(self.code, self.params)
                size = len(self.data)
            else:
                size = fields[w.TOTAL]
                self.data = bytearray()
            self.expected = size
            yield Reply({w.TOTAL: size, w.OPTIMAL: 512})
            return
        assert self.active and fields[w.COOKIE] == 'cookie'
        if operation == w.READ:
            dst = fields[w.DATA]
            assert self.read and len(dst) == fields[w.REQUEST_READ] and not any(dst)
            n = min(len(dst), 256)
            piece, self.data = self.data[:n], self.data[n:]
            yield Reply({w.DATA: piece, w.READ_COUNT: 0 if self.partial else n})
        elif operation == w.WRITE:
            src = fields[w.DATA]
            assert not self.read and len(src) == fields[w.REQUEST_WRITE]
            self.data.extend(src)
            yield Reply({w.WRITE_COUNT: len(src) - int(self.partial)})
        else:
            assert operation == w.END
            if self.read:
                assert not self.data
            else:
                assert self.expected == len(self.data)
                self.status = self.cable.send(self.code, self.params, bytes(self.data))
            self.active = False
            yield Reply({w.RESPONSE: self.status})

    def close(self):
        self.closed = True
        self.cable.close()


class TestWindows(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.paths = [T2]
        self.ports = []
        self.cable = legacy.Cable()
        self.cable.select('X-T2', '4.41')
        self.forbidden = Mock(side_effect=AssertionError('Physical access forbidden'))
        self.portable = Mock(side_effect=lambda: [r'\\?\\' + s.replace('\\', '#') + '#{WPD}' for s in self.paths])
        for mock in (patch.object(host, 'BACKUPS', self.root),
                     patch.object(host, 'sys', SimpleNamespace(platform='win32')),
                     patch.object(host, '_probe', None), patch.object(b, 'WINDOWS', True),
                     patch.object(w, 'devices', lambda: w._filter_devices(self.paths)),
                     patch.object(w, '_portable_names', self.portable),
                     patch.object(w, '_Wpd', self.new_port),
                     patch.object(b, 'single_device', self.forbidden),
                     patch.object(b.ptp, 'SLOT_SWITCH_DELAY', 0),
                     patch.object(b.ptp, 'connect', self.forbidden)):
            mock.start()
            self.addCleanup(mock.stop)

    def new_port(self, path, probe):
        cable = self.cable
        if hasattr(cable, 'open'):
            cable = cable.open()
        self.ports.append(VirtualPort(cable))
        return self.ports[-1]

    def checked(self, req):
        result = host.execute(dict(req, model=self.cable.model))
        self.assertTrue(result['ok'], result)
        return result

    def test_usb_id_filter_and_aliases(self):
        self.assertEqual(w._filter_devices([T2, T2, r'USB\VID_04CB&PID_02CD&MI_00\child',
                                            r'USB\VID_04AB&PID_02CD\other']), [w.Device(T2, 0x2cd)])
        for path, model in [(T2, 'X-T2'), (T20, 'X-T20'), (T3, 'X-T3'), (T5, 'X-T5')]:
            self.paths = [path]
            state = host.detect()
            self.assertEqual((state['status'], state['model']), ('connected', model))
            self.assertNotIn('CAMERA', repr(state))
        self.assertFalse(self.ports)
        self.portable.assert_not_called()
        self.paths = [T5 + 'A']
        self.assertNotEqual(host.detect()['id'], state['id'])
        self.paths = []
        self.assertEqual(host.detect()['status'], 'offline')
        for label in (*w.PRODUCTS.values(), *b.PROFILES, *direct.d.COUNTS, 'X-T200', 'X-T4 ES'):
            self.assertEqual(host._model('FUJIFILM ' + label), label)
        self.assertFalse(host._model('X-T2 / X-T20'))

    def test_multiple_and_changed_devices(self):
        self.paths = [T2, T3]
        self.assertEqual(host.detect()['status'], 'multiple')
        self.assertEqual(host.execute(dict(action='read',model='X-T2'))['code'], 'multiple')
        self.paths = [T2]
        self.portable.side_effect = lambda: [r'\\?\USB#VID_04CB&PID_02D4#body']
        self.assertEqual(host.execute(dict(action='read',model='X-T2'))['code'], 'changed')
        self.assertFalse(self.ports)

    def test_generic_identification(self):
        self.paths = [GENERIC]
        state = host.detect()
        self.assertEqual(state['model'], 'X-T2')
        self.assertEqual(state['firmware'], '4.41')
        self.assertEqual(host.detect(), state)
        self.assertEqual(len(self.ports), 1)
        self.assertFalse(self.cable.writes)
        self.assertEqual(self.ports[0].log[0], w.START_READ)
        self.assertEqual(self.ports[0].code, 0x1001)
        self.assertTrue(self.ports[0].closed)
        self.assertFalse(list(self.root.glob('*.bin')))

    def test_winusb_probe_reuses_existing_binding_only(self):
        self.portable.side_effect = lambda: []
        candidate = SimpleNamespace(idProduct=0x02cd)
        with patch.object(b, 'single_device', return_value=candidate), \
             patch.object(b.usb.util, 'dispose_resources') as dispose, \
             patch.object(b, 'get_device_info', return_value=t3.info(model='X-T2')) as query:
            self.assertEqual(w.identify(b), t3.info(model='X-T2'))
            query.assert_called_once_with(candidate)
            dispose.assert_called_once_with(candidate)
            self.assertFalse(self.ports)
            self.forbidden.assert_not_called()

    def test_no_fallback_after_wpd_refusal(self):
        with patch.object(w, '_Wpd', side_effect=w._ComError('driver refused')):
            response = host.execute(dict(action='read', model='X-T2'))
            self.assertEqual(response['code'], 'driver')
            self.forbidden.assert_not_called()

    def test_legacy_and_direct_transfers(self):
        for model, fw, path in [('X-T2','4.41',T2), ('X-T20','2.11',T20), ('X-T3','5.11',T3), ('X-T5','4.20',T5)]:
            with self.subTest(model=model):
                self.paths = [path]
                if model == 'X-T5':
                    self.cable = direct.Cable(model)
                    req = dict(action='preview', slot='C7', recipe=direct.recipe())
                elif model == 'X-T3':
                    self.cable = t3.Transport()
                    req = t3.preview('C7')
                else:
                    self.cable = legacy.Cable()
                    self.cable.select(model, fw)
                    req = legacy.recipe('C7')
                snap = self.checked(dict(action='read'))
                self.assertEqual(len(snap['slots']), 7)
                self.assertIn(snap['backup'], self.checked(dict(action='backups'))['backups'])
                plan = self.checked(req)
                self.assertFalse(self.cable.writes)
                self.assertTrue(self.checked(t3.commit(plan))['verified'])
                restore = self.checked(dict(action='restorePreview', backup=snap['backup']))
                self.assertEqual(snap['slots'], self.checked(t3.commit(restore))['slots'])
                self.assertTrue(all(p.closed for p in self.ports))

    def test_probe_and_short_transfer_guards(self):
        port = VirtualPort(self.cable)
        probe = w.Transport(port, probe=True)
        with self.assertRaises(b.ptp.PtpError):
            probe.send(0x1016, [0xd18c], b'\1\0')
        with self.assertRaises(b.ptp.PtpError):
            probe.command(0x1009, [0])
        self.assertFalse(port.log)
        for read in (True, False):
            port = VirtualPort(self.cable)
            port.partial = True
            link = w.Transport(port)
            with self.assertRaises(b.ptp.PtpError):
                if read:
                    link.command(0x1001)
                else:
                    link.send(0x100d, [], bytes(5660))
            self.assertTrue(link._broken)
            self.assertNotIn(w.END, port.log)
            self.assertEqual(len(port.log), 2)
            self.assertFalse(self.cable.writes)

    def test_cross_process_lock_reentry(self):
        with patch.object(b, 'identify', lambda: b.response(dict(action='read', model='X-T2'), root=self.root)):
            nested = b.run(dict(action='identify'), root=self.root)
            self.assertEqual(nested['code'], 'busy')
        self.checked(dict(action='read'))

    def test_native_abi_sizes(self):
        self.assertEqual((c.sizeof(w.GUID), c.sizeof(w._Key), c.sizeof(w._Variant)), (16, 20, 24))

    @unittest.skipUnless(sys.platform == 'win32', 'Windows COM only')
    def test_native_com_values_without_camera(self):
        with w.closing(w._Com()) as com, com.object(w.VALUES) as v:
            w._call(v, 9, c.byref(w._Key(w.MTP, w.OPCODE)), w.U32(0x1001))
            w._call(v, 13, c.byref(w._Key(w.MTP, w.TOTAL)), w.U64(33404))
            w._call(v, 7, c.byref(w._Key(w.MTP, w.COOKIE)), c.c_wchar_p('FilmShelf'))
            data = c.create_string_buffer(b'\x00\x80', 2)
            w._call(v, 29, c.byref(w._Key(w.MTP, w.DATA)), data, w.U32(2))
            reply = w._Result(com, v)
            self.assertEqual(reply.number(w.OPCODE), 0x1001)
            self.assertEqual(reply.number(w.TOTAL), 33404)
            self.assertEqual(reply.cookie(), 'FilmShelf')
            self.assertEqual(reply.data(), b'\x00\x80')
            with com.object(w.PARAMS) as args:
                item = w._Variant(vt=19, number=0xd18c)
                w._call(args, 5, c.byref(item))
                w._call(v, 33, c.byref(w._Key(w.MTP, w.ARGUMENTS)), args)


if __name__ == '__main__':
    unittest.main()
