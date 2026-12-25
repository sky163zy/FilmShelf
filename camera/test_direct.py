"""Offline direct-bank protocol tests. Never enumerate USB devices."""
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bridge as b
import direct as d


def string(s):
    return bytes([len(s) + 1]) + (s + '\0').encode('utf-16-le')


class Cable:
    """Simulates a body whose bank properties may not be advertised."""
    def __init__(self, model='X-T5'):
        self.model, self.serial, self.firmware = model, 'SYNTHETIC', '4.20'
        self.selector = 2
        self.mode = 6
        self.reject = self.ignore = self.missing = None
        self.writes = []
        self.closed = 0
        self.banks = {}
        for index in range(1, d.COUNTS[model] + 1):
            self.banks[index] = {
                0xD18D: f'Film {index}', 0xD190: 100, 0xD191: 0, 0xD192: 1,
                0xD193: 0, 0xD194: 0, 0xD195: 6, 0xD196: 1, 0xD197: 1,
                0xD199: 2, 0xD19A: 0, 0xD19B: 0, 0xD19C: 5000,
                0xD19D: 0, 0xD19E: 0, 0xD19F: 0, 0xD1A0: 0, 0xD1A1: 0x2000, 0xD1A2: 0,
            }

    def command(self, op, params=()):
        if op == 0x1001:
            return 0x2001, bytes(31)+b''.join(string(s) for s in ('FUJIFILM', self.model, self.firmware, self.serial))
        assert op == 0x1015 and len(params) == 1
        code = params[0]
        if self.missing == code:
            return 0x200A, b''
        value = self.mode if code == 0xD16E else (
            self.selector if code == 0xD18C else self.banks[self.selector][code])
        return 0x2001, string(value) if isinstance(value, str) else value.to_bytes(2, 'little')

    def send(self, op, params, payload):
        assert op == 0x1016 and len(params) == 1
        code = params[0]
        if code == 0xD18C:
            if self.ignore != code:
                self.selector = int.from_bytes(payload, 'little')
                assert self.selector in self.banks
            return 0x2001
        bank = self.banks[self.selector]
        assert code in bank
        if code == 0xD18D:
            value, end = b.ptp.parse_string(payload)
            assert end == len(payload)
        else:
            assert len(payload) == 2
            value = int.from_bytes(payload, 'little')
        self.writes.append((self.selector, code, value))
        if self.reject == code:
            return 0x201C
        if self.ignore == code:
            return 0x2001
        if code == 0xD19C:
            assert bank[0xD199] == 0x8007
            bank[0xD19A] = bank[0xD19B] = 0
        if code in (0xD190, 0xD19D, 0xD19E):
            assert bank[0xD191] == 0
        if code == 0xD19F:
            assert bank[0xD192] not in d.MONO
        if code in (0xD193, 0xD194):
            assert bank[0xD192] in d.TONED
        if code == 0xD195:
            assert value in range(1, 6)
            if value == 1:
                value = 7 if bank[code] in (4, 5, 7) else 6
        bank[code] = value
        return 0x2001

    def close(self):
        self.closed += 1


def recipe(**settings):
    return dict(name='Settings Test', models=list(d.COUNTS), groups=['IV'],
                settings=dict(filmSimulation='Classic Chrome', grain='Weak', grainSize='Large',
                              dynamicRange='DR200', wbRed='+2', wbBlue='-3', whiteBalance='Daylight',
                              noiseReduction='-4', sharpness='-2', color='+1', shadow='+1') | settings)


class DirectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.link = Cable()
        for mocked in (patch.object(b.ptp, 'SLOT_SWITCH_DELAY', 0),
                       patch.object(b, 'single_device', side_effect=AssertionError('Forbidden USB access'))):
            mocked.start()
            self.addCleanup(mocked.stop)

    def call(self, action, **kw):
        req = dict(model=self.link.model, action=action) | kw
        return b.response(req, root=self.root, camera=self.link)

    def commit(self, preview, **kw):
        return self.call('commit', **(dict(confirm=True, allowUnverified=True, token=preview['token']) | kw))

    def test_all_bodies_and_visible_restore(self):
        self.assertEqual(len(d.COUNTS), 20)
        for model, count in d.COUNTS.items():
            with self.subTest(model=model):
                self.link = Cable(model)
                slot = f'C{count}'
                before = self.call('read')
                self.assertTrue(before['ok'], before)
                self.assertEqual([v['slot'] for v in before['slots']], [f'C{i}' for i in range(1, count+1)])
                self.assertIn(before['backup'], self.call('backups')['backups'])
                p = self.call('preview', slot=slot, recipe=recipe())
                self.assertTrue(p['ok'] and p['token'] and p['changes'], p)
                self.assertEqual(self.link.writes, [])
                committed = self.commit(p)
                self.assertTrue(committed.get('verified'), committed)
                self.assertEqual({n for n, _, _ in self.link.writes}, {count})
                self.assertEqual(self.link.banks[count][0xD19B], 65533)
                self.assertEqual(self.link.banks[count][0xD1A1], 0x8000)
                self.assertEqual(self.link.banks[count][0xD195], 4)
                self.assertEqual(self.link.selector, 2)
                self.assertFalse(self.commit(p)['ok'])
                restore = self.call('restorePreview', backup=before['backup'])
                restored = self.commit(restore)
                self.assertTrue(restored.get('verified'), restored)
                self.assertEqual(restored['slots'], before['slots'])
                self.assertEqual(self.link.selector, 2)
                self.assertTrue((self.root / committed['backup']).exists())

    def test_reala_minimum_firmware(self):
        for model, floor in [('X-T5','4.00'), ('X-S20','3.00'), ('X-H2S','7.00'), ('X-H2','5.00')]:
            self.link = Cable(model)
            for version in ('1.01', 'unknown', floor):
                self.link.firmware = version
                result = self.call('preview', slot='C1', recipe=recipe(filmSimulation='Reala Ace'))
                self.assertEqual(result['ok'], version == floor, result)
                self.assertFalse(self.link.writes)

    def test_visible_readback_matches_local_name_independently_of_ptp_label(self):
        ref = dict(id='long-title', name='A Very Long Recipe Title For Direct Transfer', zh='长名称测试')
        p = self.call('preview', slot='C2', recipe=recipe() | ref)
        self.assertNotIn('recipeRef', p['slots'][1])
        result = self.commit(p)
        self.assertEqual(ref, result['slots'][1].get('recipeRef'))
        self.assertNotEqual(ref['name'], result['slots'][1]['name'])
        self.assertEqual(ref, self.call('read')['slots'][1]['recipeRef'])
        self.assertEqual(ref, self.call('preview', slot='C4', recipe=recipe())['slots'][1]['recipeRef'])
        with patch.object(self.link, 'serial', 'OTHER'):
            self.assertNotIn('recipeRef', self.call('read')['slots'][1])
        self.link.banks[2][0xD19A] = 1
        self.assertNotIn('recipeRef', self.call('read')['slots'][1])
        restored = self.commit(self.call('restorePreview', backup=result['backup']))
        self.assertFalse(any('recipeRef' in slot for slot in restored['slots']))

    def test_dependencies_and_guards(self):
        bank = self.link.banks[1]
        bank.update({0xD191: 2, 0xD19A: 2, 0xD19B: 65533})
        p = self.call('preview', slot='C1', recipe=recipe(whiteBalance='6200K', highlight='-1.5'))
        self.assertTrue(self.commit(p)['ok'])
        writes = [c for _, c, _ in self.link.writes]
        self.assertLess(writes.index(0xD191), writes.index(0xD190))
        self.assertLess(writes.index(0xD199), writes.index(0xD19C))
        self.assertLess(writes.index(0xD19C), writes.index(0xD19A))
        self.assertEqual((bank[0xD19D], bank[0xD19A], bank[0xD19B]), (65521, 2, 65533))
        mono = recipe(filmSimulation='Acros+R', monochromaticMG='-2')
        del mono['settings']['color']
        self.assertTrue(self.commit(self.call('preview', slot='C1', recipe=mono))['ok'])
        self.assertEqual(bank[0xD194], 65516)
        self.assertFalse(self.call('preview', slot='C1', recipe=recipe(filmSimulation='Acros'))['ok'])
        self.assertFalse(self.call('preview', slot='C1', recipe=recipe(shadow='+4.5'))['ok'])
        self.assertFalse(self.call('preview', slot='C1', recipe=recipe() | dict(groups=['Video']))['ok'])
        self.assertFalse(self.call('preview', slot='C8', recipe=recipe())['ok'])

    def test_selector_identity_and_incomplete_banks(self):
        self.link.ignore = 0xD18C
        self.assertEqual(self.call('read')['code'], 'selector')
        self.link.ignore = None
        self.link.missing = 0xD195
        self.assertEqual(self.call('read')['code'], 'direct')
        self.assertEqual(self.link.selector, 2)
        self.link.missing = None
        self.assertEqual(self.call('read', model='X-T50')['code'], 'model')
        self.link.mode = 5
        self.assertEqual(self.call('read')['code'], 'mode')
        self.assertEqual(self.link.writes, [])

    def test_drift_confirmation_and_backups(self):
        p = self.call('preview', slot='C7', recipe=recipe())
        self.assertFalse(self.commit(p, allowUnverified=False)['ok'])
        self.assertFalse(self.commit(p, confirm=False)['ok'])
        self.link.serial = 'OTHER'
        self.assertFalse(self.commit(p)['ok'])
        self.link.serial = 'SYNTHETIC'
        self.link.banks[1][0xD19E] = 10
        self.assertEqual(self.commit(p)['code'], 'drift')
        name = self.call('read')['backup']
        self.link.firmware = '1.11'
        self.assertFalse(self.call('restorePreview', backup=name)['ok'])
        self.link.firmware = '4.20'
        (self.root / name).write_bytes(b'{}')
        self.assertFalse(self.call('restorePreview', backup=name)['ok'])
        self.assertEqual(self.link.writes, [])

    def test_ignored_write_and_refusal(self):
        self.link.ignore = 0xD192
        p = self.call('preview', slot='C1', recipe=recipe())
        failed = self.commit(p)
        self.assertEqual(failed['code'], 'mismatch')
        self.assertTrue((self.root / failed['readback']).exists())
        self.link.ignore = None
        self.link.reject = 0xD192
        p = self.call('preview', slot='C1', recipe=recipe())
        failed = self.commit(p)
        self.assertEqual(failed['code'], 'uncertain')
        self.assertTrue((self.root / failed['backup']).exists())
        self.assertEqual(self.link.selector, 2)
        self.assertFalse(self.commit(p)['ok'])

    def test_library_plans(self):
        from test_catalog import rows
        count = 0
        for r in rows():
            if set(r['groups']) & {'Video', 'IR'}:
                continue
            for model in set(r['models']) & d.COUNTS.keys():
                with self.subTest(model=model, recipe=r['id']):
                    _, _, report = d._plan(b, self.root, {'model': model, 'firmware': '9.00'}, {'C1': {
                        key: self.link.banks[1][code] for key, code in d.FIELDS.items()}},
                        dict(action='preview', slot='C1', recipe=r))
                    self.assertTrue(report['changes'])
                    count += 1
        self.assertGreaterEqual(count, 3906)


if __name__ == '__main__':
    unittest.main()
