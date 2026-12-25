"""Simulated USB bulk endpoint. No physical USB device or personal backup is accessed."""
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/'camera'), str(ROOT), str(ROOT/'Android/src/main/python')]
import test_bridge as xt3
import test_legacy as gen3
import mobile


class Port:
    def __init__(self, model):
        self.usb = gen3.Cable()
        if model != 'X-T3':
            self.usb.select(model, gen3.GEN3[model])
        self.frames = bytearray()
        self.bad = self.ignore = False
        self.op = None

    def claim(self):
        self.usb.open()

    def transmit(self, raw):
        length, kind, op, tid = struct.unpack_from('<IHHI', raw)
        assert length == len(raw)
        body = raw[12:]
        if kind == 1:
            args = list(struct.unpack('<'+'I'*(len(body)//4), body))
            if op in (0x100c, 0x100d):
                self.op = (op, tid, args)
                return
            if op in (0x1002, 0x1003):
                code, payload = 0x2001, b''
            else:
                code, payload = self.usb.command(op,args)
            if payload:
                self.frames.extend(mobile.ptp.pack_data(op,tid,payload))
        else:
            assert kind==2 and (op,tid)==self.op[:2]
            code = 0x2001 if self.ignore else self.usb.send(op,self.op[-1],body)
        self.frames.extend(struct.pack('<IHHI',12,3,code,tid+int(self.bad)))

    def receive(self):
        # Both split containers and a response sharing the last input chunk.
        data = self.frames[:509]
        del self.frames[:509]
        return data

    def release(self):
        self.usb.close()
        self.frames.clear()


class MobileTest(unittest.TestCase):
    def start(self, model):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        row = dict(gen3.recipe()['recipe'], id='test',zh='测试',models=[model],groups=['III'],usbXT3=True)
        self.phone = mobile.Phone(folder.name, json.dumps(dict(rows=[row],cameras={'III':[model]})), '{}')
        self.phone.snapshot()
        self.port = Port(model)
        self.assertEqual(json.loads(self.phone.identify(self.port))['model'],model)

    def request(self, action, confirmed=False, **opts):
        return json.loads(self.phone.perform(json.dumps(dict(action=action, **opts)), confirmed))

    def test_all_banks_and_restore(self):
        for model in mobile.PROFILES:
            with self.subTest(model=model):
                self.start(model)
                self.assertFalse(self.request('preview',slot='C1',id='test')['ok'])
                first=self.request('read')
                self.assertTrue(first['ok'],first)
                self.assertEqual(len(first['slots']),7)
                self.assertIn(first['backup'],self.request('backups')['backups'])
                for i in range(7):
                    plan=self.request('preview',slot='C'+str(i+1),id='test')
                    self.assertTrue(plan.get('token'),plan)
                    self.assertEqual(i,len(self.port.usb.writes))
                    saved=self.request('commit',True,token=plan['token'])
                    self.assertTrue(saved.get('verified'),saved)
                    self.assertEqual('Classic Chrome',saved['slots'][i]['filmSimulation'])
                    self.assertEqual(plan['slots'][:i]+plan['slots'][i+1:],saved['slots'][:i]+saved['slots'][i+1:])
                restore=self.request('restorePreview',backup=first['backup'])
                done=self.request('commit',True,token=restore['token'])
                self.assertTrue(done['verified'])
                self.assertEqual(done['slots'],first['slots'])

    def test_mode_or_transaction_mismatch(self):
        self.start('X-T3')
        self.port.usb.mode=5
        self.assertEqual(self.request('read')['code'],'mode')
        self.port.bad=True
        self.assertFalse(self.request('read')['ok'])
        self.assertFalse(self.port.usb.writes)

    def test_rejected_and_ignored_writes(self):
        self.start('X-T20')
        self.request('read')
        plan=self.request('preview',slot='C4',id='test')
        self.assertFalse(self.request('commit',token=plan['token'])['ok'])
        self.assertFalse(self.request('commit',True,token=plan['token'])['ok'])
        self.assertFalse(self.port.usb.writes)
        self.port.ignore=True
        plan=self.request('preview',slot='C4',id='test')
        self.assertEqual(self.request('commit',True,token=plan['token'])['code'],'mismatch')

    def test_mismatched_camera(self):
        self.start('X-T2')
        self.request('read')
        plan=self.request('preview',slot='C4',id='test')
        self.port.usb.serial='CHANGED'
        self.assertFalse(self.request('commit',True,token=plan['token'])['ok'])
        self.assertFalse(self.port.usb.writes)


if __name__ == '__main__':
    unittest.main()
