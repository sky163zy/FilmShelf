"""Fujifilm PTP photo recipe banks only. See DIRECT.md for scope and sources."""
from __future__ import annotations

from datetime import datetime
import json
import re
import secrets
import struct
import time

COUNTS = {
    'X-Pro3': 7, 'X100V': 7, 'X-T4': 7, 'X-S10': 4, 'X-E4': 7, 'X-T30 II': 7,
    'X-H2S': 7, 'X-H2': 7, 'X-T5': 7, 'X-S20': 4, 'X100VI': 7, 'X-T50': 7,
    'X-M5': 4, 'X-E5': 7, 'X-T30 III': 7, 'GFX100S': 6, 'GFX 50S II': 6,
    'GFX100 II': 6, 'GFX100S II': 6, 'GFX100RF': 7,
}
REALA_MIN = {'X-H2S': 7, 'X-H2': 5, 'X-T5': 4, 'X-S20': 3}
SELECTOR = 0xD18C
# This is both the write allow-list and the dependency order. Never touch live
# properties, image quality, image size, autofocus, capture or transfer mode.
FIELDS = {
    'dynamicRangePriority': 0xD191, 'dynamicRange': 0xD190,
    'filmSimulation': 0xD192, 'monochromaticColor': 0xD193, 'monochromaticMG': 0xD194,
    'grain': 0xD195, 'colorChrome': 0xD196, 'colorChromeBlue': 0xD197,
    'whiteBalance': 0xD199, 'wbKelvin': 0xD19C, 'wbRed': 0xD19A, 'wbBlue': 0xD19B,
    'highlight': 0xD19D, 'shadow': 0xD19E, 'color': 0xD19F,
    'sharpness': 0xD1A0, 'noiseReduction': 0xD1A1, 'clarity': 0xD1A2,
    'name': 0xD18D,
}
SIMS = ('Provia', 'Velvia', 'Astia', 'PRO Neg. Hi', 'PRO Neg. Std',
        'Monochrome', 'Monochrome+Ye', 'Monochrome+R', 'Monochrome+G', 'Sepia',
        'Classic Chrome', 'Acros', 'Acros+Ye', 'Acros+R', 'Acros+G', 'Eterna',
        'Classic Neg.', 'Eterna Bleach Bypass', 'Nostalgic Neg.', 'Reala Ace')
TONED = {6, 7, 8, 9, 12, 13, 14, 15}
MONO = TONED | {10}
KELVIN = 0x8007
EFFECT = {1: 'Off', 2: 'Weak', 3: 'Strong'}
OPTIONS = {
    'filmSimulation': dict(enumerate(SIMS, 1)),
    'whiteBalance': {2: 'Auto', 4: 'Daylight', 6: 'Incandescent', 8: 'Underwater',
                     0x8001: 'Fluorescent 1', 0x8002: 'Fluorescent 2', 0x8003: 'Fluorescent 3',
                     0x8006: 'Shade', KELVIN: 'Kelvin', 0x8008: 'Custom 1',
                     0x8009: 'Custom 2', 0x800A: 'Custom 3',
                     0x8020: 'Auto White Priority', 0x8021: 'Auto Ambience Priority'},
    'dynamicRangePriority': {0: 'Off', 1: 'Weak', 2: 'Strong', 0x8000: 'Auto'},
    'dynamicRange': {100: 'DR100', 200: 'DR200', 400: 'DR400', 0xFFFF: 'DR-Auto'},
    'colorChrome': EFFECT, 'colorChromeBlue': EFFECT,
    'noiseReduction': {k: str(i) for i, k in enumerate(
        [0x8000, 0x7000, 0x4000, 0x3000, 0x2000, 0x1000, 0, 0x6000, 0x5000], -4)},
}
# signed wire range, grid, wire units per step in the menu
NUMERIC = {
    'highlight': (-20, 40, 5, 10), 'shadow': (-20, 40, 5, 10),
    'sharpness': (-40, 40, 10, 10), 'color': (-40, 40, 10, 10),
    'wbRed': (-9, 9, 1, 1), 'wbBlue': (-9, 9, 1, 1),
    'monochromaticColor': (-180, 180, 10, 10), 'monochromaticMG': (-180, 180, 10, 10),
    'clarity': (-50, 50, 10, 10), 'wbKelvin': (2500, 10000, 10, 1),
}
GRAIN = {1: ('Off', None), 2: ('Weak', 'Small'), 3: ('Strong', 'Small'),
         4: ('Weak', 'Large'), 5: ('Strong', 'Large'), 6: ('Off', 'Small'), 7: ('Off', 'Large')}
MANUAL = {'iso', 'exposureCompensation', 'flash', 'aspectRatio', 'imageQuality', 'other'}
INVALID = ('setting', '此配方包含无法精确写入的参数，请核对机型和设置。',
           'Unsupported recipe value. Check the camera and recipe settings.')
INCOMPLETE = ('direct', '相机未完整提供配方档位，请核对连接模式和固件。',
              'The camera did not expose complete custom banks. Check USB mode and firmware.')
BAD_BACKUP = ('backup', '档位备份无效或与当前机身和固件不匹配。',
              'Invalid recipe bank backup or different body or firmware.')


def _bytes(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()


def _valid(key, value):
    if key == 'name':
        return isinstance(value, str) and value.isascii() and value.isprintable() and len(value) <= 25
    if type(value) is not int:
        return False
    if key in NUMERIC:
        lo, hi, grid, _ = NUMERIC[key]
        return lo <= value <= hi and value % grid == 0
    return value in (GRAIN if key == 'grain' else OPTIONS[key])


def _visible(bank):
    """Filter conditional registers. Hidden WB shifts are not inspectable."""
    values = bank.copy()
    if values['dynamicRangePriority'] != 0:
        for key in ('dynamicRange', 'highlight', 'shadow'):
            values.pop(key)
    if values['filmSimulation'] in MONO:
        values.pop('color')
    if values['filmSimulation'] not in TONED:
        values.pop('monochromaticColor')
        values.pop('monochromaticMG')
    if values['whiteBalance'] != KELVIN:
        values.pop('wbKelvin')
    if values['grain'] in (6, 7):
        values['grain'] = 1
    return values


def _label(key, value):
    if not _valid(key, value):
        return f'?{value}'
    if key in OPTIONS:
        return OPTIONS[key][value]
    if key in NUMERIC:
        return format(value / NUMERIC[key][3], 'g')
    if key == 'grain':
        return ' / '.join(x for x in GRAIN[value] if x)
    return value


def _slots(banks):
    for slot, raw in banks.items():
        bank = _visible(raw)
        row = {key: _label(key, value) for key, value in bank.items()}
        if bank['whiteBalance'] == KELVIN:
            row['whiteBalance'] = row.pop('wbKelvin') + 'K'
        if bank['grain'] in (2, 3, 4, 5):
            row['grain'], row['grainSize'] = GRAIN[bank['grain']]
        yield dict(slot=slot, **row)


def _encode(api, model, recipe, slot, old, warn):
    api.require(isinstance(recipe, dict) and isinstance(recipe.get('settings'), dict)
                and model in recipe.get('models', []) and not recipe.get('approximate')
                and not {'Video', 'IR'}.intersection(recipe.get('groups', [])), *INVALID)
    source = recipe['settings'] | recipe.get('modelSettings', {}).get(model, {})
    api.require('filmSimulation' in source and all(isinstance(v, str) for v in source.values())
                and set(source) <= (FIELDS.keys() | {'grainSize'} | MANUAL), *INVALID)
    settings = {k: v.strip() for k, v in source.items() if k not in MANUAL}
    settings['name'] = api.slot_name(recipe, slot)
    if settings.get('dynamicRange') == 'N/A':
        settings.pop('dynamicRange')
    if {'dynamicRange', 'highlight', 'shadow'}.intersection(settings):
        settings.setdefault('dynamicRangePriority', 'Off')
    wb = settings.get('whiteBalance', '')
    if not wb or wb == 'Custom':
        for key in ('whiteBalance', 'wbRed', 'wbBlue', 'wbKelvin'):
            settings.pop(key, None)
        warn('白平衡保留原值，必要时在机内手动测量。', 'White balance stays unchanged. Meter it manually if needed.')
    elif re.fullmatch(r'\d{4,5}K', wb):
        settings.update(whiteBalance='Kelvin', wbKelvin=wb[:-1])
    if set(source) & MANUAL or recipe.get('secondSettings'):
        warn('感光度、曝光补偿等拍摄建议及后续曝光需手动设置。',
             'Set ISO, exposure compensation, shooting notes and subsequent exposures manually.')
    size = settings.pop('grainSize', None)
    result = {}
    for key, v in settings.items():
        if key == 'name':
            code = v
        elif key == 'grain':
            if v == 'Off':
                code = 1
            else:
                size = size or GRAIN.get(old[key], (None, None))[1] or 'Small'
                code = next((i for i, pair in GRAIN.items() if pair == (v, size)), None)
        elif key in NUMERIC:
            api.require(re.fullmatch(r'[+-]?[0-9]{1,5}(?:\.5)?', v), *INVALID)
            raw = float(v) * NUMERIC[key][3]
            api.require(raw.is_integer(), *INVALID)
            code = int(raw)
        else:
            if key == 'noiseReduction':
                v = v.lstrip('+')
            code = next((i for i, label in OPTIONS[key].items() if v == label), None)
        api.require(_valid(key, code), *INVALID)
        result[key] = code
    api.require(result.keys() <= _visible(old | result).keys(), *INVALID)
    api.require('whiteBalance' not in result or {'wbRed', 'wbBlue'} <= result.keys(), *INVALID)
    return result


class _Session:
    """One connection throughout read, preflight, confirmed writes and verification."""
    def __init__(self, api, link, model):
        self.api, self.link, self.model = api, link, model
        rc, info = link.command(0x1001)
        api.require(rc == api.ptp.OK, *INCOMPLETE)
        maker, name, firmware, serial = api.device_fields(info)
        normalized = re.sub(r'^FUJIFILM +', '', name.upper())
        api.require(maker.upper() == 'FUJIFILM'
                    and re.sub('[ -]', '', normalized) == re.sub('[ -]', '', model.upper()),
                    'model', '相机型号与选择的机型不一致。', 'Camera model mismatch.')
        api.require(firmware and serial and serial.isprintable(), 'identity',
                    '无法核实机身编号或固件。', 'Missing body serial or firmware.')
        self.meta = dict(model=model, firmware=firmware, body=api.digest(serial.encode()), kind='direct')
        mode, payload = link.command(0x1015, [api.ptp.USB_MODE_PROP])
        if mode != api.ptp.OK or int.from_bytes(payload, 'little') != api.ptp.MODE_BACKUP:
            raise api.ptp.ModeError('Select USB RAW CONV./BACKUP RESTORE')
        self.original = self.get(SELECTOR)
        api.require(1 <= self.original <= COUNTS[model], *INCOMPLETE)
        self.selected = self.original

    def get(self, code, key=None):
        api = self.api
        rc, data = self.link.command(0x1015, [code])
        api.require(rc == api.ptp.OK and data, *INCOMPLETE)
        if key == 'name':
            api.require(len(data) == 1 + 2 * data[0] and (not data[0] or data.endswith(b'\0\0')),
                        *INCOMPLETE)
            name, _ = api.ptp.parse_string(data)
            api.require(name.isprintable() and len(name) <= 25, *INCOMPLETE)
            return name
        api.require(len(data) == 2, *INCOMPLETE)
        return int.from_bytes(data, 'little', signed=key in NUMERIC and key != 'wbKelvin')

    def select(self, index):
        self.api.require(1 <= index <= COUNTS[self.model], *INCOMPLETE)
        rc = self.link.send(0x1016, [SELECTOR], struct.pack('<H', index))
        self.api.require(rc == self.api.ptp.OK, *INCOMPLETE)
        self.selected = index
        time.sleep(self.api.ptp.SLOT_SWITCH_DELAY)
        self.api.require(self.get(SELECTOR) == index, 'selector',
                         '相机没有切换到目标档位，已停止。', 'The selected bank did not match. Stopped.')

    def bank(self):
        return {key: self.get(code, key) for key, code in FIELDS.items()}

    def snapshot(self):
        banks = {}
        for index in range(1, COUNTS[self.model] + 1):
            self.select(index)
            banks[f'C{index}'] = self.bank()
        return banks

    def apply(self, banks, planned):
        for slot, edits in planned.items():
            index = int(slot[1:])
            self.select(index)
            self.api.require(self.bank() == banks[slot], 'drift', '档位内容已变更。',
                             'The selected bank changed during the write.')
            for key, value in edits.items():
                self.api.require(self.get(SELECTOR) == index, *INCOMPLETE)
                if key == 'name':
                    payload = bytes([len(value) + 1]) + (value + '\0').encode('utf-16-le')
                else:
                    payload = struct.pack('<H', value & 0xFFFF)
                rc = self.link.send(0x1016, [FIELDS[key]], payload)
                self.api.require(rc == self.api.ptp.OK, 'refused',
                                 f'{slot} {key} 被拒绝 (0x{rc:04X})。', f'{slot} {key} refused (0x{rc:04X}).')


def _save(api, root, identity, banks, phase):
    payload = _bytes(dict(identity, format=1, banks=banks))
    digest = api.digest(payload)
    name = datetime.now().strftime('%Y%m%d-%H%M%S-%f') + f'_{phase}_{digest[:16]}.bin'
    meta = _bytes(dict(identity, sha256=digest))
    target = root / name
    api.save(target, payload)
    api.save(target.with_suffix('.json'), meta)
    api.require(target.read_bytes() == payload and target.with_suffix('.json').read_bytes() == meta,
                'storage', '无法确认档位备份已保存。', 'Could not verify the saved backup.')
    return name


def _load(api, root, identity, name, banks):
    api.require(isinstance(name, str) and api.BACKUP.fullmatch(name), *BAD_BACKUP)
    raw = root / name
    meta = raw.with_suffix('.json')
    api.require(all(p.is_file() and not p.is_symlink() and p.stat().st_size <= 65536
                    for p in (raw, meta)), *BAD_BACKUP)
    payload = raw.read_bytes()
    digest = api.digest(payload)
    api.require(name.endswith(digest[:16]+'.bin') and
                meta.read_bytes() == _bytes(dict(identity, sha256=digest)), *BAD_BACKUP)
    saved = json.loads(payload)['banks']
    api.require(isinstance(saved, dict) and set(saved) == set(banks)
                and _bytes(dict(identity, format=1, banks=saved)) == payload, *BAD_BACKUP)
    for bank in saved.values():
        api.require(isinstance(bank, dict) and bank.keys() == FIELDS.keys()
                    and isinstance(bank['name'], str)
                    and all(type(v) is int for k, v in bank.items() if k != 'name'), *BAD_BACKUP)
    return saved


def _plan(api, root, identity, banks, request):
    model = identity['model']
    zh, en, changes = [], [], []

    def warn(a, b):
        zh.append(a)
        en.append(b)

    if request['action'] == 'restorePreview':
        saved = _load(api, root, identity, request.get('backup'), banks)
        desired = {slot: _visible(values) for slot, values in saved.items()}
    else:
        slot = request.get('slot')
        api.require(request['action'] == 'preview' and slot in banks, *INVALID)
        desired = {slot: _encode(api, model, request.get('recipe'), slot, banks[slot], warn)}
    operations, expected = {}, banks.copy()
    for slot, values in desired.items():
        if model in REALA_MIN and OPTIONS['filmSimulation'].get(values.get('filmSimulation')) == 'Reala Ace':
            floor = REALA_MIN[model]
            version = re.fullmatch(r'(\d+)\.\d{1,2}', identity['firmware'])
            api.require(version and int(version[1]) >= floor, 'firmware',
                        f'{model} 使用 REALA ACE 需要固件 {floor}.00 或更高版本。',
                        f'REALA ACE on {model} requires firmware {floor}.00 or later.')
        old = banks[slot]
        current = _visible(old)
        edits = {}
        # If a mode changes, the previously visible shifts may belong to a
        # different WB mode. Kelvin writes can also reset both shifts.
        shift_reset = any(key in values and current.get(key) != values[key]
                          for key in ('whiteBalance', 'wbKelvin'))
        sim_changed = values.get('filmSimulation', old['filmSimulation']) != old['filmSimulation']
        for key in FIELDS:
            if key not in values:
                continue
            value = values[key]
            repeat = (shift_reset and key in ('wbRed', 'wbBlue')) or (
                sim_changed and key in ('highlight', 'shadow', 'color'))
            if not repeat and current.get(key) == value:
                continue
            api.require(_valid(key, value) and (key not in current or _valid(key, current[key])),
                        'value', f'{slot} 的 {key} 超出已核实的参数范围。', f'Unsupported {key} value in {slot}.')
            edits[key] = value
            changes.append(dict(field=f'{slot}.{key}',
                                before=_label(key, current[key]) if key in current else '—',
                                after=_label(key, value)))
        if edits:
            operations[slot] = edits
            expected[slot] = old | values
    warn('仅处理静态照片档位的名称和可见配方参数。未启用的参数、其他白平衡模式的偏移及机身其他设置不在恢复范围内。',
         'Photo bank names and visible recipe fields only. Inactive values, other WB modes and camera settings are outside the restore scope.')
    warn('逐项写入可能部分生效。请先在机内保存未保存的修改，并确认 ISO 满足动态范围要求，使用 JPEG 格式。',
         'Individual writes may take partial effect. Save pending edits first. Check ISO for dynamic range and use JPEG mode.')
    if model in ('X-T50', 'X-E5', 'X-M5', 'X-T30 III'):
        warn('拍摄时将胶片模拟转盘设为 C。FS1–FS3 不受影响。',
             'Set the Film Simulation dial to C when shooting. FS1–FS3 are unaffected.')
    return operations, expected, dict(changes=changes, warnings=zh, warningsEN=en,
                                     unverified=[c['field'] for c in changes])


def _run(api, root, session, request):
    identity = session.meta
    pending = root / '.pending-direct.json'
    action = request['action']
    expired = ('expired', '预览已失效，请重新预览。', 'Preview expired. Preview again.')
    if action == 'commit':
        api.require(request.get('confirm') is True and request.get('allowUnverified') is True,
                    'confirm', '请先确认本次实验性写入。', 'Confirm this experimental write first.')
        api.require(pending.is_file() and not pending.is_symlink(), *expired)
        raw = pending.read_bytes()
        api.require(api.digest(raw) == request.get('token'), *expired)
        rec = json.loads(raw)
        api.require(0 <= time.time() - rec['created'] <= api.TTL and rec['identity'] == identity, *expired)
        request = rec['request']
    banks = session.snapshot()
    result = dict(model=identity['model'], firmware=identity['firmware'], slots=list(_slots(banks)),
                  activeSlot='', backup='', warnings=[], warningsEN=[])
    if action == 'read':
        result['backup'] = _save(api, root, identity, banks, 'read')
        return result, None

    pending.unlink(missing_ok=True)
    planned, expected, report = _plan(api, root, identity, banks, request)
    base = api.digest(_bytes(banks))
    target = api.digest(_bytes(planned))
    if action != 'commit':
        result.update(report, token='')
        if planned:
            payload = _bytes(dict(created=time.time(), nonce=secrets.token_hex(16), identity=identity,
                                  request=request, base=base, target=target))
            api.save(pending, payload)
            result['token'] = api.digest(payload)
        return result, None
    api.require(planned and base == rec['base'] and target == rec['target'],
                'drift', '档位或预览发生变化，请重新预览。', 'Bank settings changed. Preview again.')
    original = _save(api, root, identity, banks, 'before')
    try:
        session.apply(banks, planned)
        actual = session.snapshot()
        matched = all((_visible(actual[k]) == _visible(expected[k])) if k in planned else
                      actual[k] == expected[k] for k in actual)
        readback = _save(api, root, identity, actual, 'verified' if matched else 'check')
    except Exception as exc:
        detail = exc.payload if isinstance(exc, api.Failure) else {}
        raise api.Failure('uncertain', detail.get('error', '')+f'档位可能已部分更新，请重新读取核对。原备份为 {original}。',
                          detail.get('errorEN', '')+f' Changes may be partial. Read the camera again. Backup: {original}.',
                          backup=original) from exc
    if not matched:
        raise api.Failure('mismatch', f'回读与预期不一致，请检查机内设置。原备份为 {original}。',
                          f'Read-back mismatch. Check the camera. Backup: {original}.',
                          backup=original, readback=readback)
    result.update(backup=original, verified=True, readback=readback, slots=list(_slots(actual)))
    return result, request


def transfer(api, root, request, camera=None):
    """Called with bridge's USB lock held. A test may inject a simulated transport."""
    model = request['model']
    api.require(model in COUNTS, *INCOMPLETE)
    if camera is None:
        link = api.open_transport()
    else:
        link = camera
    try:
        session = _Session(api, link, model)
        try:
            result, plan = _run(api, root, session, request)
        except api.Failure:
            # A known PTP refusal can leave the selector on another bank.
            # Don't resume a broken or timed-out transfer for cleanup.
            if not getattr(link, '_broken', False) and session.selected != session.original:
                try:
                    session.select(session.original)
                except Exception:
                    pass
            raise
        if session.selected != session.original:
            try:
                session.select(session.original)
            except Exception as exc:
                raise api.Failure('selector', '任务已完成，但未能恢复 USB 选档状态，请重新读取。',
                                  'Operation completed but the USB bank selector could not be restored. Read again.',
                                  backup=result['backup']) from exc
    finally:
        link.close()
    return api.recipe_refs(root, session.meta['body'], result, plan)
