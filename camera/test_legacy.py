"""Synthetic USB regression tests for pre-property Fujifilm custom banks.

These fixtures encode published bank offsets independently of the bridge. The
Gen3 layout is measured on X100F, not evidence of a successful X-T20 transfer.
No USB hardware, user settings or user backup folders are accessed.
"""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import bridge as b
import test_bridge as xt3
from test_catalog import rows


GEN3 = {'X-T20': '2.01', 'X-T2': '4.40', 'X-Pro2': '5.11', 'X100F': '2.12', 'X-E3': '1.32'}
SLOTS = [f'C{x}' for x in range(1, 8)]
COLOR = {-4: 10, -3: 9, -2: 7, -1: 8, 0: 0, 1: 6, 2: 5, 3: 4, 4: 3}
KELVIN = [10000, 9100, 8300, 7700, 7100, 6700, 6300, 5900, 5600, 5300,
          5000, 4800, 4500, 4300, 4200, 4000, 3800, 3700, 3600, 3400,
          3300, 3200, 3100, 3000, 2950, 2850, 2800, 2700, 2650, 2550, 2500]


def fixture(model='X-T20'):
    if model == 'X-T30':
        data = bytearray(xt3.fixture())
        data[20:25] = b'X-T30'
        for i in range(7):
            p = 31658 + i * 256
            data[p - 34], data[p - 33], data[p - 8] = 1, 10, 4
            data[p + 4] = 1
            data[p + 11:p + 16] = bytes([4, 4, 4, 0, 2])
        return b.blob.with_checksum(bytes(data))
    data = bytearray(5660)
    data[:8] = b'FUJIFILM'
    data[20:20 + len(model)] = model.encode('ascii')
    data[52:62] = b'TESTCAMERA'
    data[176:178] = b'GB'  # Not a Gen4 checksum field.
    data[1000:1008] = b'PRESERVE'
    for i in range(7):
        p = 3909 + i * 256
        data[p - 33], data[p - 32], data[p - 7] = 1, 10, 4
        data[p], data[p + 3], data[p + 7] = 0, 1, 0
        data[p + 9:p + 13] = bytes([4, 4, 4, 2])
        data[p + 67:p + 75] = b'NOTANAME'  # X-T3 name field must not be used here.
    return bytes(data)


def recipe(slot='C1', **changes):
    return xt3.preview(slot, **({'colorChrome': 'Off'} | changes))


class Cable(xt3.Transport):
    def select(self, model, firmware):
        self.model, self.firmware = model, firmware
        self.data = fixture(model)
        self.writes.clear()

    def send(self, op, args, data):
        assert not self.downloaded
        if op == 0x100c:
            assert args == [0, 0]
            assert data == b.ptp.object_info(len(self.data))
        elif op == 0x100d:
            assert args == [] and len(data) == len(self.data)
            self.writes.append(data)
            if not self.corrupt:
                self.data = data
        else:
            raise AssertionError(op)
        return b.ptp.OK


class LegacyBanks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.usb = Cable()
        self.usb.select('X-T20', GEN3['X-T20'])
        for guard in (patch.object(b, 'WINDOWS', False),
                      patch.object(b, 'backend', return_value=object()),
                      patch.object(b.usb.core, 'find', return_value=[object()]),
                      patch.object(b.ptp, 'connect', self.usb.open)):
            guard.start()
            self.addCleanup(guard.stop)

    def call(self, req):
        return b.response({'model': self.usb.model, **req}, root=self.root)

    def success(self, req):
        result = self.call(req)
        self.assertTrue(result.get('ok'), result)
        return result

    def write(self, req):
        count = len(self.usb.writes)
        plan = self.success(req)
        self.assertEqual(count, len(self.usb.writes))
        self.assertTrue(plan['token'], plan)
        result = self.success(xt3.commit(plan))
        self.assertTrue(result['verified'])
        self.assertEqual(count + 1, len(self.usb.writes))
        self.assertEqual(self.usb.data, (self.root / result['readback']).read_bytes())
        return result

    def test_read_write_and_restore_all_bodies(self):
        for model, version in [*GEN3.items(), ('X-T20', '2.11'), ('X-T2', '4.41'), ('X-T30', '2.01')]:
            with self.subTest(model=model, version=version):
                self.usb.select(model, version)
                snap = self.success(dict(action='read'))
                self.assertEqual(model, snap['model'])
                self.assertEqual(version, snap['firmware'])
                self.assertEqual(SLOTS, [s['slot'] for s in snap['slots']])
                name = snap['backup']
                self.assertEqual(fixture(model), (self.root / name).read_bytes())
                meta = json.loads((self.root / name).with_suffix('.json').read_text())
                self.assertEqual(model, meta['model'])
                self.assertIn(name, self.success(dict(action='backups'))['backups'])
                self.assertNotIn(name, self.success(dict(action='backups', model='X-T3'))['backups'])
                for i, slot in enumerate(SLOTS):
                    previous = self.usb.data
                    result = self.write(recipe(slot) | dict(includeSharedWB=True))
                    self.assertEqual('Classic Chrome', result['slots'][i]['filmSimulation'])
                    if model == 'X-T30':
                        self.assertEqual(13, self.usb.data[31658 + i * 256])
                        self.assertEqual(self.usb.data, b.blob.with_checksum(self.usb.data))
                        self.assertEqual(previous[:176], self.usb.data[:176])
                        self.assertEqual(previous[178:31624], self.usb.data[178:31624])
                    else:
                        self.assertEqual(13, self.usb.data[3909 + i * 256])
                self.write(dict(action='restorePreview', backup=name))
                self.assertEqual(fixture(model), self.usb.data)
                self.assertTrue(self.usb.closed)

    def test_gen3_physical_offsets_and_manual_fields(self):
        before = fixture()
        request = recipe('C7', whiteBalance='5900K', color='-1') | dict(includeSharedWB=True)
        request['recipe']['name'] = 'Do not write this bank name'
        plan = self.success(request)
        self.assertFalse({'wbRed', 'wbBlue', 'name', 'colorChrome'} & {c['field'] for c in plan['changes']})
        self.assertTrue(plan['warnings'] and plan['warningsEN'])
        result = self.write(request)
        p = 3909 + 6 * 256
        expected = bytearray(before)
        for delta, code in {-33: 8, -32: 7, -7: 0, 0: 13, 3: 3, 7: 8, 9: 2, 10: 3, 11: 2, 12: 1}.items():
            expected[p + delta] = code
        self.assertEqual(bytes(expected), self.usb.data)
        self.assertEqual(before, (self.root / result['backup']).read_bytes())
        self.assertEqual('5900K', result['slots'][6]['whiteBalance'])
        self.assertFalse({'name', 'wbRed', 'wbBlue', 'colorChrome'} & result['slots'][6].keys())
        self.assertFalse(self.success(request)['token'])

    def test_minimum_firmware_checks(self):
        for model, old, minimum in [('X-T20', '1.11', '2.00'), ('X-T2', '4.01', '4.10')]:
            with self.subTest(model=model):
                self.usb.select(model, old)
                self.assertFalse(self.call(recipe())['ok'])
                self.assertFalse(self.usb.writes)
                self.usb.firmware = minimum
                self.write(recipe())

    def test_nameless_banks_keep_distinct_verified_recipe_references(self):
        for model in ('X-T2', 'X-T20'):
            self.usb.select(model, GEN3[model])
            original = self.success(dict(action='read'))
            for key in ('C1','C2'):
                req = recipe(key)
                req['recipe'].update(id='test-'+key.lower(), zh='测试'+key)
                result = self.write(req)
                slot = result['slots'][int(key[1])-1]
                self.assertNotIn('name', slot)
                self.assertEqual('测试'+key, slot.get('recipeRef', {}).get('zh'))
            actual = self.success(dict(action='read'))
            self.assertEqual(['test-c1', 'test-c2', None, None, None, None, None],
                             [s.get('recipeRef', {}).get('id') for s in actual['slots']])
            restored = self.write(dict(action='restorePreview', backup=original['backup']))
            self.assertEqual(original['slots'], restored['slots'])

    def test_color_and_kelvin_codebooks(self):
        p = 3909
        for value, code in COLOR.items():
            result = self.write(recipe(color=str(value)))
            self.assertEqual(code, self.usb.data[p + 7])
            self.assertEqual(value, int(result['slots'][0]['color']))
        for index, kelvin in enumerate(KELVIN):
            result = self.write(recipe(whiteBalance=f'{kelvin}K'))
            self.assertEqual(index, self.usb.data[p - 32])
            self.assertEqual(f'{kelvin}K', result['slots'][0]['whiteBalance'])

    def test_xt2_and_xt20_recipe_library(self):
        for model in ('X-T2','X-T20'):
            self.usb.select(model, GEN3[model])
            self.check_gen3_recipes(model)

    def check_gen3_recipes(self, model):
        compatible = [r for r in rows() if model in r['models']]
        self.assertGreaterEqual(len(compatible), 73)
        for i, r in enumerate(compatible):
            with self.subTest(model=model,recipe=r['id']):
                self.usb.data = fixture(model)
                slot = i % 7
                p = 3909 + 256 * slot
                allowed = {p + delta for delta in (-33, -32, -7, 0, 3, 7, 9, 10, 11, 12)}
                result = self.write(dict(action='preview', slot=SLOTS[slot], recipe=r, includeSharedWB=True))
                actual = result['slots'][slot]
                for key in ('filmSimulation', 'dynamicRange', 'grain', 'whiteBalance',
                            'color', 'sharpness', 'highlight', 'shadow', 'noiseReduction'):
                    value = r['settings'].get(key)
                    if value is None or value in ('Custom', 'N/A'):
                        continue
                    if key in ('color', 'sharpness', 'highlight', 'shadow', 'noiseReduction'):
                        self.assertEqual(int(value), int(actual[key]), key)
                    else:
                        check = 'Auto' if value == 'DR-Auto' else value
                        self.assertEqual(check.lower().replace(' ', ''), actual[key].lower().replace(' ', ''), key)
                changed = {j for j, (x, y) in enumerate(zip(fixture(model), self.usb.data)) if x != y}
                self.assertLessEqual(changed, allowed)

    def test_mismatched_headers_and_invalid_requests_do_not_write(self):
        valid = fixture()
        bad_slot = bytearray(valid)
        bad_slot[3909 + 256] = 255
        blank = valid[:72] + bytes(len(valid)-72)
        partial = blank[:3909] + b'\x01' + blank[3910:]
        for value in (partial, valid[:-1], valid + b'\0', b'?' + valid[1:], fixture('X-T2'), bytes(bad_slot), xt3.fixture(), blank):
            self.usb.data = value
            self.assertFalse(self.call(recipe())['ok'])
        self.usb.data = valid
        for req in (recipe('C0'), recipe('C8'), recipe(whiteBalance='4123K'), recipe(color='+5'),
                    recipe(filmSimulation='Eterna'), recipe(colorChrome='Strong'), recipe() | {'model': 'X-T2'}):
            self.assertFalse(self.call(req)['ok'], req)
        self.assertFalse(self.usb.writes)

    def test_unknown_layout_read_only_copy_never_offered_for_restore(self):
        self.usb.data = fixture() + b'alternate format'
        self.assertFalse(self.call(recipe())['ok'])
        self.assertFalse(list(self.root.rglob('*.bin')))
        failed = self.call(dict(action='read'))
        self.assertFalse(failed['ok'])
        self.assertEqual('layout', failed['code'])
        copies = list((self.root / 'Unrecognized').glob('*.bin'))
        self.assertEqual(1, len(copies))
        self.assertEqual(self.usb.data, copies[0].read_bytes())
        if sys.platform != 'win32':
            self.assertEqual(0o600, copies[0].stat().st_mode & 0o777)
        self.assertEqual([], self.success(dict(action='backups'))['backups'])
        self.usb.data = fixture()
        for filename in (copies[0].name, 'Unrecognized/' + copies[0].name):
            self.assertFalse(self.call(dict(action='restorePreview', backup=filename))['ok'])
        self.assertFalse(self.usb.writes)

    def test_swap_between_confirmation_and_transfer(self):
        plan = self.success(recipe())
        self.usb.swap = True
        self.assertFalse(self.call(xt3.commit(plan))['ok'])
        self.assertFalse(self.usb.writes)
        self.assertTrue(self.usb.closed)

    def test_foreign_or_modified_backup_and_stale_preview(self):
        name = self.success(dict(action='read'))['backup']
        request = dict(action='restorePreview', backup=name)
        for key, value in [('serial', 'OTHERBODY'), ('firmware', '2.11')]:
            with patch.object(self.usb, key, value):
                self.assertFalse(self.call(request)['ok'])
        self.usb.select('X-T2', '4.40')
        self.assertFalse(self.call(request)['ok'])
        self.usb.select('X-T20', '2.01')
        (self.root / name).write_bytes(fixture()[:-1] + b'?')
        self.assertFalse(self.call(request)['ok'])
        plan = self.success(recipe())
        self.assertFalse(self.call(xt3.commit(plan, confirm=False))['ok'])
        self.assertFalse(self.call(xt3.commit(plan, model='X-T2'))['ok'])
        plan = self.success(recipe())
        self.usb.data = fixture()[:-1] + b'?'
        self.assertFalse(self.call(xt3.commit(plan))['ok'])
        self.assertFalse(self.usb.writes)

    def test_unmapped_bytes_reported_and_restored(self):
        name = self.success(dict(action='read'))['backup']
        new = bytearray(self.usb.data)
        new[1002] ^= 1
        self.usb.data = bytes(new)
        request = dict(action='restorePreview', backup=name)
        plan = self.success(request)
        self.assertIn('otherBytes', [e['field'] for e in plan['changes']])
        result = self.write(request)
        self.assertEqual(bytes(new), (self.root / result['backup']).read_bytes())
        self.assertEqual(fixture(), self.usb.data)

    def test_silent_noop_is_never_reported_as_success(self):
        self.usb.corrupt = True
        failed = self.call(xt3.commit(self.success(recipe())))
        self.assertFalse(failed['ok'])
        self.assertEqual(fixture(), (self.root / failed['backup']).read_bytes())
        self.assertEqual(1, len(self.usb.writes))


if __name__ == '__main__':
    unittest.main()
