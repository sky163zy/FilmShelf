"""Offline tests. Never open or enumerate physical USB devices."""
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bridge as b


def fixture():
    data = bytearray(b.blob.SIZE)
    data[:8] = b'FUJIFILM'
    data[20:24] = b'X-T3'
    data[52:60] = b'TESTBODY'
    data[5000:5012] = b'DO NOT TOUCH'
    data = b.catalogue.patch(b.CAT, bytes(data), {
        **{f'{c}.name': f'Original {c}' for c in b.SLOTS},
        **{f'{c}.wb_mode': 'Daylight' for c in ('C3', 'C4')},
        **{f'wb.daylight.shift_{p}': 0 for p in 'rb'},
    })
    return data


def shifted(data, shift):
    out = bytearray(data)
    out[176:178] = ((b.blob.checksum(data) + shift) % 65536).to_bytes(2, 'little')
    return bytes(out)


def relative_fixture(shift=1401):
    """Only the simulated PTP cable provides the live, double-read baseline."""
    defaults = {'image.aspect': '3:2'}
    for slot in b.SLOTS:
        defaults.update({slot+'.name': '', slot+'.wb_mode': 'Auto', slot+'.noise_reduction': 0})
    return shifted(b.catalogue.patch(b.CAT, fixture(), defaults), shift)


def ptp_string(value):
    return bytes([len(value) + 1]) + (value + '\0').encode('utf-16-le')


def info(model='X-T3', serial='TESTCAMERA', firmware='5.11', maker='FUJIFILM'):
    # Exercise nonempty arrays and a real-world X-T3 descriptor shape, no device captures.
    fields = b''.join(ptp_string(s) for s in (maker, model, firmware, serial))
    arrays = b''.join(n.to_bytes(4, 'little') + bytes(2*n) for n in (27, 6, 168, 0, 2))
    return bytes(8) + ptp_string('fujifilm.co.jp: 1.0; ') + bytes(2) + arrays + fields


def preview(slot='C1', **settings):
    return dict(action='preview', slot=slot, recipe={
        'name': 'Test Chrome', 'settings': {
            'filmSimulation': 'Classic Chrome', 'dynamicRange': 'DR400', 'highlight': '+1',
            'shadow': '+2', 'color': '0', 'noiseReduction': '-4', 'sharpness': '+2',
            'grain': 'Weak', 'colorChrome': 'Weak', 'whiteBalance': 'Daylight',
            'wbRed': '+2', 'wbBlue': '-5', 'iso': 'Auto', 'exposureCompensation': '+1',
            **settings,
        }})


def commit(plan, **overrides):
    return dict(action='commit', token=plan['token'], confirm=True, allowUnverified=True) | overrides


class Transport:
    """Mock only the cable. Real fujistuff executes mode checks, transfers and patching."""
    def __init__(self):
        self.data = fixture()
        self.firmware = '5.11'
        self.serial = 'TESTCAMERA'
        self.model = 'X-T3'
        self.mode = b.ptp.MODE_BACKUP
        self.writes = []
        self.connections = 0
        self.corrupt = self.disconnect = self.swap = False
        self.closed = True

    def open(self):
        assert self.closed, 'Each session should be closed before opening another'
        self.closed = False
        self.connections += 1
        self.downloaded = False
        if self.swap and self.connections == 3:
            self.serial = 'OTHER'
        return self

    def command(self, op, args=()):
        if op == 0x1001:
            return b.ptp.OK, info(self.model, self.serial, self.firmware)
        if op == 0x1015:
            assert args == [b.ptp.USB_MODE_PROP]
            return b.ptp.OK, self.mode.to_bytes(2, 'little')
        if op == 0x1008:
            return b.ptp.OK, b''
        if op == 0x1009:
            assert args == [0]
            self.downloaded = True
            return b.ptp.OK, self.data
        raise AssertionError(op)

    def send(self, op, args, data):
        assert not self.downloaded
        if op == 0x100c:
            assert args == [0, 0]
            assert data == b.ptp.object_info(b.blob.SIZE)
        elif op == 0x100d:
            assert args == []
            self.writes.append(data)
            self.data = data
            if self.disconnect:
                raise b.ptp.PtpError('Disconnected')
            if self.corrupt:
                self.data = b.catalogue.patch(b.CAT, data, {'C7.name': 'Unexpected'})
        else:
            raise AssertionError(op)
        return b.ptp.OK

    def close(self):
        self.closed = True


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.usb = Transport()
        for guard in (patch.object(b, 'WINDOWS', False),
                      patch.object(b, 'backend', return_value=object()),
                      patch.object(b.usb.core, 'find', return_value=[object()]),
                      patch.object(b.ptp, 'connect', self.usb.open)):
            guard.start()
            self.addCleanup(guard.stop)

    def call(self, obj):
        return b.response(obj, root=self.root)

    def probe(self, data=None, code=b.ptp.OK, fault=None, kind=6):
        incoming = Mock(bEndpointAddress=0x81, bmAttributes=2)
        outgoing = Mock(bEndpointAddress=0x01, bmAttributes=2)
        intf = Mock(bInterfaceClass=kind, bAlternateSetting=0)
        intf.__iter__ = lambda _: iter([outgoing, incoming])
        device = Mock()
        device.get_active_configuration.return_value = [intf]
        packets = []
        if data is not None:
            frame = b.ptp.pack_data(0x1001, 0, data)
            packets.extend([frame[:12], frame[12:]])
        packets.append(b.struct.pack('<IHHI', 12, 3, code, 0))
        incoming.read.side_effect = packets
        outgoing.write.return_value = 12
        with patch.object(b.usb.core, 'find', return_value=[device]), \
             patch.object(b.usb.util, 'claim_interface', side_effect=fault), \
             patch.object(b.usb.util, 'dispose_resources') as dispose:
            result = self.call(dict(action='identify'))
        dispose.assert_called_once_with(device)
        device.set_configuration.assert_not_called()
        if kind != 6 or fault:
            outgoing.write.assert_not_called()
        else:
            outgoing.write.assert_called_once()
            self.assertEqual(outgoing.write.call_args.args[0], b.ptp.pack_command(0x1001, 0, []))
        self.assertEqual(self.usb.connections, 0)
        self.assertFalse(self.usb.writes)
        self.assertFalse(list(self.root.glob('*.bin')))
        self.assertFalse(list(self.root.glob('*.json')))
        return result

    def test_identify_without_session_or_serial(self):
        for model, expected in [('X-T3','X-T3'), ('FUJIFILM X-T20', 'X-T20'), ('xt20', 'X-T20'),
                                ('X-T30', 'X-T30'), ('X-T30 II', 'X-T30 II')]:
            self.assertEqual(self.probe(info(model=model)), dict(ok=True, model=expected, firmware='5.11'))
        self.assertEqual(self.probe(info(model='X-T20', firmware='', serial='')),
                         dict(ok=True, model='X-T20', firmware=''))
        self.assertEqual(self.probe(info(model='X-T20', serial='')[:-3]),
                         dict(ok=True, model='X-T20', firmware='5.11'))
        for data in (info(model=''), info(model='USB PTP Camera'), info(maker='other'), info()[:18]):
            self.assertFalse(self.probe(data)['ok'])

    def test_identify_errors(self):
        self.assertEqual('busy', self.probe(code=b.ptp.BUSY)['code'])
        self.assertEqual('busy', self.probe(fault=b.usb.core.USBError('busy', -6))['code'])
        self.assertEqual('offline', self.probe(fault=b.usb.core.USBError('no device', -4))['code'])
        self.assertEqual('usb', self.probe(fault=b.usb.core.USBTimeoutError('timeout', -7))['code'])
        self.assertFalse(self.probe(kind=8)['ok'])
        for devices, code in (([], 'offline'), ([1, 2], 'multiple')):
            with patch.object(b.usb.core, 'find', return_value=devices):
                self.assertEqual(code, self.call(dict(action='identify'))['code'])

    def test_normalized_names_are_exact(self):
        for expected in ('X-T2', 'X-T20', 'X-T3'):
            for label in (expected, 'FUJIFILM ' + expected, expected.replace('-', '')):
                self.assertEqual(b.identity(info(label), expected), b.identity(info(expected), expected))
        for label in ('X-T20', 'X-T200', 'FUJIFILM X-T2 II', 'X-T2S'):
            with self.assertRaises(b.Failure):
                b.identity(info(label), 'X-T2')

    def test_reject_other_bodies_in_xt3_session(self):
        backup = self.call(dict(action='read'))['backup']
        pending = self.call(preview())
        for model in ('X-T20', 'FUJIFILM X-T20', 'XT20', 'X-T30', 'FUJIFILM X-T30'):
            self.usb.model = model
            for action in (dict(action='read'), preview(), dict(action='restorePreview', backup=backup),
                           commit(pending)):
                with self.subTest(model=model, action=action['action']):
                    self.assertEqual('model', self.call(action)['code'])
                    self.assertFalse(self.usb.downloaded)
                    self.assertTrue(self.usb.closed)
                    self.assertFalse(self.usb.writes)
        self.assertEqual(len(list(self.root.glob('*.bin'))), 1)

    def test_read_and_restore(self):
        read = self.call(dict(action='read'))
        self.assertEqual('5.11', read['firmware'])
        self.assertEqual(7, len(read['slots']))
        self.assertEqual('Original C6', read['slots'][5]['name'])
        if sys.platform != 'win32':
            self.assertEqual(0o600, (self.root / read['backup']).stat().st_mode & 0o777)
        plan = self.call(preview())
        self.assertTrue(plan['ok'])
        self.assertIn('C3, C4', ' '.join(plan['warnings']))
        self.assertIn('ISO', ' '.join(plan['warningsEN']))
        self.assertIn('filmSimulation', plan['unverified'])
        self.assertFalse(self.usb.writes)
        self.assertEqual('confirm', self.call(commit(plan, confirm=False))['code'])
        written = self.call(commit(plan))
        self.assertTrue(written['verified'])
        self.assertEqual(5, self.usb.connections)
        self.assertEqual(1, len(self.usb.writes))
        self.assertEqual('Classic Chrome', written['slots'][0]['filmSimulation'])
        self.assertEqual('-5', written['slots'][0]['wbBlue'])
        self.assertEqual('2', written['slots'][2]['wbRed'])
        self.assertEqual('Original C7', written['slots'][6]['name'])
        self.assertEqual(b'DO NOT TOUCH', self.usb.data[5000:5012])
        self.assertEqual('expired', self.call(commit(plan))['code'])
        self.assertEqual('', self.call(preview())['token'])
        backups = self.call(dict(action='backups'))['backups']
        self.assertIn(written['backup'], backups)
        self.assertEqual(fixture(), (self.root / written['backup']).read_bytes())
        restore = self.call(dict(action='restorePreview', backup=written['backup']))
        self.assertTrue(restore['changes'])
        self.assertTrue(self.call(commit(restore))['verified'])
        self.assertEqual(fixture(), self.usb.data)

    def test_no_shared_changes(self):
        plan = self.call(preview('C7', whiteBalance='5900K') | dict(includeSharedWB=False))
        self.assertTrue(self.call(commit(plan))['verified'])
        self.assertEqual(5900, b.snapshot(self.usb.data)['C7.wb_kelvin'])
        self.assertEqual(fixture()[:31400], self.usb.data[:176] + fixture()[176:178] + self.usb.data[178:31400])

    def test_relative_read_write_restore(self):
        for offset in (1401, 65529):
            with self.subTest(offset=offset):
                raw = self.usb.data = relative_fixture(offset)
                count = self.usb.connections
                read = self.call(dict(action='read'))
                self.assertTrue(read['ok'], read)
                self.assertEqual(count+2, self.usb.connections)
                self.assertEqual('relative', read['checksumMode'])
                self.assertTrue(read['warnings'] and read['warningsEN'])
                self.assertEqual([''] * 7, [s['name'] for s in read['slots']])
                self.assertEqual(raw, (self.root/read['backup']).read_bytes())
                req = preview('C5')
                plan = self.call(req)
                self.assertEqual('relative', plan['checksumMode'])
                self.assertIn('checksum', plan['unverified'])
                self.assertEqual('experimental', self.call(commit(plan, allowUnverified=False))['code'])
                pending = self.call(req)
                count = self.usb.connections
                result = self.call(commit(pending))
                self.assertTrue(result.get('verified'), result)
                self.assertEqual('relative', result['checksumMode'])
                self.assertEqual(count+5, self.usb.connections)
                actual = self.usb.data
                self.assertEqual('Test Chrome', result['slots'][4]['name'])
                self.assertEqual(shifted(actual, offset), actual)
                self.assertEqual(raw, (self.root/result['backup']).read_bytes())
                self.assertEqual(actual, (self.root/result['readback']).read_bytes())
                self.assertFalse(self.call(req)['token'])
                restore = dict(action='restorePreview', backup=read['backup'])
                plan = self.call(restore)
                self.assertEqual('relative', plan['checksumMode'])
                self.assertIn('checksum', plan['unverified'])
                self.assertEqual('experimental', self.call(commit(plan, allowUnverified=False))['code'])
                self.assertTrue(self.call(commit(self.call(restore)))['verified'])
                self.assertEqual(raw, self.usb.data)

    def test_relative_guards(self):
        raw = self.usb.data = relative_fixture()
        with self.assertRaises(b.Failure):
            b.snapshot(raw)
        fake = Mock(model='X-T3', body='fake', firmware='5.11', read=lambda:raw)
        self.assertEqual('checksum', b.response(preview(),root=self.root,camera=fake)['code'])
        self.usb.firmware = '5.10'
        self.assertEqual('checksum', self.call(dict(action='read'))['code'])
        self.usb.firmware = '5.11'
        for key, value in [('C1.film_simulation',255), ('C2.noise_reduction',0),
                           ('C3.name', 0x80), ('wb.auto.shift_r', 100)]:
            bad = bytearray(raw)
            bad[b.catalogue.offsets(b.CAT,key).start] = value
            self.usb.data = bytes(bad)
            self.assertFalse(self.call(preview())['ok'], key)
        self.usb.data = raw
        with patch.object(b.ptp, 'read_backup', side_effect=[raw, shifted(raw, 3)]):
            self.assertFalse(self.call(preview())['ok'])
        with patch.object(b.ptp, 'read_backup', side_effect=[raw, raw]), \
             patch.object(b, 'identity', side_effect=[('5.11','a'*64), ('5.11','b'*64)]):
            self.assertEqual('swapped', self.call(preview())['code'])
        self.assertFalse(self.usb.writes)

    def test_relative_preview_pins_checksum_baseline(self):
        self.usb.data = relative_fixture()
        for new in (5,0):
            p = self.call(preview())
            self.assertTrue(p['ok'], p)
            self.usb.data = shifted(self.usb.data,new)
            self.assertEqual('drift', self.call(commit(p))['code'])
        self.assertFalse(self.usb.writes)

    def test_relative_backup_identity_and_baseline(self):
        raw = self.usb.data = relative_fixture()
        read = self.call(dict(action='read'))
        self.assertTrue(read['ok'], read)
        path = self.root/read['backup']
        meta = path.with_suffix('.json')
        record = json.loads(meta.read_bytes())
        restore = dict(action='restorePreview', backup=read['backup'])
        for change in [{'checksumOffset': 1}, {'checksumMode':'absolute'}, {'body':'other'},
                       {'firmware':'5.10'}, {'sha256':'0'*64}]:
            meta.write_text(json.dumps(record | change))
            self.assertFalse(self.call(restore)['ok'])
        meta.write_text(json.dumps({k:v for k,v in record.items() if k != 'model'}))
        self.assertFalse(self.call(restore)['ok'])
        meta.write_text(json.dumps(record))
        self.usb.data = shifted(raw, 5)
        self.assertFalse(self.call(restore)['ok'])
        self.usb.data = raw
        tampered = bytearray(raw)
        tampered[5000] ^= 1
        path.write_bytes(shifted(tampered, 1401))
        self.assertFalse(self.call(restore)['ok'])
        self.assertFalse(self.usb.writes)

    def test_relative_readback_requires_current_baseline_and_all_stable_bytes(self):
        for changed_byte in (176, 5001, b.catalogue.offsets(b.CAT,'C5.shadow').start):
            self.usb.data = relative_fixture()
            plan = self.call(preview())
            self.assertTrue(plan['ok'],plan)
            transmit = self.usb.send
            def mutate(op, args, data):
                rc = transmit(op, args, data)
                if op == 0x100d:
                    bad = bytearray(self.usb.data)
                    bad[changed_byte] ^= 1
                    self.usb.data = bytes(bad) if changed_byte==176 else shifted(bad,1401)
                return rc
            with patch.object(self.usb,'send',side_effect=mutate):
                result = self.call(commit(plan))
            self.assertFalse(result['ok'])
            self.assertIn(result['code'], ('mismatch','uncertain'))
            self.assertEqual(relative_fixture(), (self.root/result['backup']).read_bytes())

    def test_verified_recipe_references_are_scoped_to_snapshot(self):
        req = preview('C3')
        ref = dict(id='test-chrome', name='Test Chrome', zh='测试正片')
        req['recipe'].update(ref)
        plan = self.call(req)
        self.assertNotIn('recipeRef', plan['slots'][2])
        result = self.call(commit(plan))
        self.assertEqual(ref, result['slots'][2].get('recipeRef'))
        for action in (dict(action='read'), req, dict(action='restorePreview', backup=result['backup'])):
            slots = self.call(action)['slots']
            self.assertEqual([None, None, ref, None, None, None, None], [s.get('recipeRef') for s in slots])
        for key, value in (('serial', 'OTHER'), ('firmware', '5.10')):
            with patch.object(self.usb, key, value):
                self.assertNotIn('recipeRef', self.call(dict(action='read'))['slots'][2])
        other = preview('C1', wbRed='-1')
        other['recipe'].update(id='cool', name='Cool', zh='冷调')
        changed = self.call(commit(self.call(other)))
        self.assertEqual('cool', changed['slots'][0]['recipeRef']['id'])
        self.assertNotIn('recipeRef', changed['slots'][2])
        self.assertNotIn('recipeRef', self.call(dict(action='read'))['slots'][2])
        restored = self.call(commit(self.call(dict(action='restorePreview', backup=result['backup']))))
        self.assertFalse(any('recipeRef' in s for s in restored['slots']))

    def test_recipe_reference_damage_and_unwritable_cache(self):
        req = preview('C4')
        req['recipe'].update(id='test-chrome', zh='测试')
        written = self.call(commit(self.call(req)))
        self.assertEqual('test-chrome', written['slots'][3].get('recipeRef', {}).get('id'))
        record, = self.root.glob('.recipe-*.json')
        if sys.platform != 'win32':
            self.assertEqual(0o600, record.stat().st_mode & 0o777)
        self.assertNotIn(self.usb.serial.encode(), record.read_bytes())
        original = record.read_bytes()
        for damaged in (original.replace(b'test-chrome', b'wrong'), b'{', b'[]', b'{}', b'x'*65536):
            record.write_bytes(damaged)
            self.assertNotIn('recipeRef', self.call(dict(action='read'))['slots'][3])
        record.unlink()
        record.mkdir()
        req['recipe']['settings']['shadow'] = '-1'
        result = self.call(commit(self.call(req)))
        self.assertTrue(result['verified'])
        self.assertEqual('test-chrome', result['slots'][3]['recipeRef']['id'])
        self.assertNotIn('recipeRef', self.call(dict(action='read'))['slots'][3])

    def test_failed_commit_and_noop_do_not_create_references(self):
        req = preview('C2')
        req['recipe'].update(id='not-verified', zh='测试')
        self.usb.corrupt = True
        self.assertEqual('mismatch', self.call(commit(self.call(req)))['code'])
        self.assertEqual('', self.call(req)['token'])
        read = self.call(dict(action='read'))
        self.assertNotIn('recipeRef', read['slots'][1])
        self.assertFalse(list(self.root.glob('.recipe-*.json')))

    def test_reject_bad_input(self):
        for req in (preview('C8'), preview(highlight='-3'), preview(filmSimulation='Classic Neg.'),
                    preview(whiteBalance='5820K'), preview(wbRed='-10'), preview(noiseReduction=1),
                    dict(action='restorePreview', backup='../../bad')):
            self.assertFalse(self.call(req)['ok'], req)
        self.assertFalse(self.usb.writes)

    def test_manual_fields(self):
        req = preview(dynamicRange='N/A', whiteBalance='Custom', monochromaticColor='-9',
                      flash='On (typically)', imageQuality='Normal', aspectRatio='1:1')
        req['recipe']['name'] = '风格 Vintage FAKE Name That Is Too Long 1234'
        plan = self.call(req)
        self.assertTrue(plan['ok'])
        result = self.call(commit(plan))
        self.assertTrue(result['ok'])
        self.assertLessEqual(len(result['slots'][0]['name']), 25)
        self.assertEqual('Auto', result['slots'][0]['whiteBalance'])
        for label in ('闪光灯', '图像质量', '画幅比例', '黑白调节'):
            self.assertIn(label, ' '.join(plan['warnings']))
        for label in ('Flash', 'Image quality', 'Aspect ratio', 'B&W'):
            self.assertIn(label, ' '.join(plan['warningsEN']))

    def test_presence_and_partial_info(self):
        for devices, code in (([], 'offline'), ([1, 2], 'multiple')):
            with patch.object(b.usb.core, 'find', return_value=devices):
                self.assertEqual(code, self.call(dict(action='read'))['code'])
        for dev in (b'', info()[:-1], info(serial='')):
            with self.assertRaises(b.Failure):
                b.identity(dev)
        self.assertFalse(self.usb.connections)

    def test_unknown_field_restore(self):
        original = self.call(dict(action='read'))
        changed = bytearray(self.usb.data)
        changed[5002] ^= 1  # outside the decoded catalogue
        self.usb.data = b.blob.with_checksum(bytes(changed))
        plan = self.call(dict(action='restorePreview', backup=original['backup']))
        self.assertEqual([dict(field='otherBytes', before='—', after='1')], plan['changes'])
        self.assertIn('未解析', ' '.join(plan['warnings']))
        self.assertFalse(self.usb.writes)
        self.assertTrue(self.call(commit(plan))['verified'])
        self.assertEqual(fixture(), self.usb.data)

    def test_firmware_model_and_mode(self):
        self.usb.model = 'X-T30'
        self.assertEqual('model', self.call(preview())['code'])
        self.usb.model = 'X-T3'
        self.usb.firmware = '5.10'
        self.assertTrue(self.call(dict(action='read'))['warnings'])
        self.assertEqual('firmware', self.call(preview())['code'])
        self.usb.mode = 5
        self.assertEqual('mode', self.call(preview())['code'])
        self.assertFalse(self.usb.writes)

    def test_fresh_drift_and_expiration(self):
        plan = self.call(preview())
        self.usb.data = b.catalogue.patch(b.CAT, self.usb.data, {'C5.name': 'Changed on body'})
        self.assertEqual('drift', self.call(commit(plan))['code'])
        plan = self.call(preview())
        self.assertEqual('experimental', self.call(commit(plan, allowUnverified=False))['code'])
        plan = self.call(preview())
        with patch.object(b.time, 'time', return_value=b.time.time() + 301):
            self.assertEqual('expired', self.call(commit(plan))['code'])
        self.assertFalse(self.usb.writes)

    def test_keep_latest_volatile(self):
        plan = self.call(preview())
        data = bytearray(self.usb.data)
        data[345] = 9
        self.usb.data = b.blob.with_checksum(bytes(data))
        self.assertTrue(self.call(commit(plan))['verified'])
        self.assertEqual(9, self.usb.data[345])

    def test_reject_foreign_or_changed_backup(self):
        read = self.call(dict(action='read'))
        request = dict(action='restorePreview', backup=read['backup'])
        self.usb.serial = 'NEWBODY'
        self.assertEqual('body', self.call(request)['code'])
        self.usb.serial = 'TESTCAMERA'
        bad = bytearray(self.usb.data)
        bad[-12] ^= 1
        (self.root / read['backup']).write_bytes(b.blob.with_checksum(bytes(bad)))
        self.assertEqual('backup', self.call(request)['code'])
        self.usb.data = bytes(bad)
        self.assertEqual('checksum', self.call(preview())['code'])
        self.assertFalse(self.usb.writes)

    def test_swap_before_write(self):
        self.usb.swap = True
        result = self.call(commit(self.call(preview())))
        self.assertFalse(result['ok'])
        self.assertFalse(self.usb.writes)

    def test_io_fault_and_verify_fail(self):
        self.usb.disconnect = True
        result = self.call(commit(self.call(preview())))
        self.assertEqual('uncertain', result['code'])
        self.assertEqual(fixture(), (self.root / result['backup']).read_bytes())
        self.usb.corrupt, self.usb.disconnect = True, False
        result = self.call(commit(self.call(preview('C2'))))
        self.assertEqual('mismatch', result['code'])
        self.assertFalse(result['ok'])
        self.assertTrue((self.root / result['readback']).is_file())

    def test_backups_follow_model_and_preserve_legacy(self):
        name = self.call(dict(action='read'))['backup']
        meta = (self.root / name).with_suffix('.json')
        record = json.loads(meta.read_text())
        self.assertEqual(record.pop('model'), 'X-T3')
        meta.write_text(json.dumps(record))
        self.assertIn(name,self.call(dict(action='backups',model='X-T3'))['backups'])
        self.assertNotIn(name,self.call(dict(action='backups',model='X-T20'))['backups'])
        meta.write_text(json.dumps(dict(record,model='X-T20')))
        self.assertNotIn(name,self.call(dict(action='backups',model='X-T3'))['backups'])
        self.assertFalse(self.call(dict(action='restorePreview', backup=name))['ok'])
        meta.write_text('{')
        self.assertEqual([],self.call(dict(action='backups'))['backups'])

    def test_library(self):
        path = HERE.parent / 'data' / 'recipes.json'
        full = path.parent / 'full_recipes.json'
        if not path.is_file() or not full.is_file():
            self.skipTest('External local recipe sources')
        rows = json.loads(path.read_text(encoding='utf-8'))
        rows += [r for r in json.loads(full.read_text(encoding='utf-8'))
                 if r['id'] in ('ektachrome-gfx','provia-400')]
        self.assertTrue(rows)
        for index, recipe in enumerate(rows):
            with self.subTest(recipe=recipe['id']):
                slot = b.SLOTS[index % len(b.SLOTS)]
                original = self.usb.data
                report = self.call(dict(action='preview', recipe=recipe, slot=slot))
                self.assertTrue(report['ok'], report)
                self.assertTrue(report['changes'])
                result = self.call(commit(report))
                self.assertTrue(result['ok'], result)
                actual = result['slots'][index % len(b.SLOTS)]
                self.assertEqual(slot, actual['slot'])
                self.assertLessEqual(len(actual['name']), 25)
                self.assertTrue(actual['name'].isascii())
                for field, value in recipe['settings'].items():
                    if field not in b.COLUMNS or value in ('Custom', 'N/A'):
                        continue
                    if field in ('wbRed', 'wbBlue') and recipe['settings'].get('whiteBalance') == 'Custom':
                        continue
                    if field in b.NUMERIC:
                        self.assertEqual(int(value), int(actual[field]), field)
                    else:
                        expected = 'Auto' if value == 'DR-Auto' else value
                        self.assertEqual(expected.lower().replace(' ', ''), actual[field].lower().replace(' ', ''), field)
                # Check every unrelated slot's bytes, including fields outside the catalogue.
                for other in range(7):
                    if other != index % len(b.SLOTS):
                        start = 31658 + other * 256 - 34
                        self.assertEqual(original[start:start+256], self.usb.data[start:start+256])


if __name__ == '__main__':
    unittest.main()
