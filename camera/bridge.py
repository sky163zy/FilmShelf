"""One offline request per process. USB is opened only inside camera actions."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import json
import os
import re
import secrets
import struct
import sys
import time
import unicodedata

WINDOWS = os.name == 'nt'
if WINDOWS:
    import msvcrt
else:
    import fcntl

VENDOR = Path(__file__).resolve().parent / 'vendor'
sys.path.insert(0, str(VENDOR / 'modules.zip'))
from fujistuff import blob, catalogue, ptp
import usb.backend.libusb1
import usb.core
import usb.util

sys.path.insert(0, str(VENDOR.parent))
import legacy

CAT = catalogue.load(VENDOR / 'xt3.yaml')
SLOTS = [f'C{i}' for i in range(1, CAT.slot_count + 1)]
_DATA = (Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local') if WINDOWS
         else Path.home() / 'Library' / 'Application Support')
ROOT = _DATA / 'FilmShelf' / 'Backups'
PROFILES = {model: legacy.profile(model, CAT) for model in legacy.MODELS}
TTL = 300
COLUMNS = {
    'name': 'name', 'filmSimulation': 'film_simulation', 'dynamicRange': 'dynamic_range',
    'highlight': 'highlight', 'shadow': 'shadow', 'color': 'color',
    'noiseReduction': 'noise_reduction', 'sharpness': 'sharpness',
    'grain': 'grain', 'colorChrome': 'color_chrome', 'whiteBalance': 'wb_mode',
    'wbKelvin': 'wb_kelvin', 'wbRed': 'shift_r', 'wbBlue': 'shift_b',
}
NUMERIC = {'highlight', 'shadow', 'color', 'noiseReduction', 'sharpness', 'wbRed', 'wbBlue'}
MANUAL = {'iso': ('ISO', 'ISO'), 'exposureCompensation': ('曝光补偿', 'EV'),
          'monochromaticColor': ('黑白调节', 'B&W adjustment'), 'flash': ('闪光灯', 'Flash'),
          'imageQuality': ('图像质量', 'Image quality'), 'aspectRatio': ('画幅比例', 'Aspect ratio'),
          'other': ('其他', 'Other')}
LABELS = {'filmSimulation': '胶片模拟', 'dynamicRange': '动态范围', 'sharpness': '锐度',
          'noiseReduction': '降噪', 'grain': '颗粒效果', 'colorChrome': '彩色效果',
          'highlight': '高光', 'shadow': '阴影', 'color': '色彩', 'whiteBalance': '白平衡',
          'wbKelvin': '色温', 'wbRed': '红色偏移', 'wbBlue': '蓝色偏移', 'name': '档位名称'}
MODES = {'Auto': '自动', 'Daylight': '日光', 'Shade': '阴影', 'Kelvin': '色温',
         'Incandescent': '白炽灯', 'Underwater': '水下',
         **{f'Fluorescent{i}': f'荧光灯 {i}' for i in range(1, 4)}}


class Failure(Exception):
    def __init__(self, code, zh, en, **details):
        super().__init__(en)
        self.payload = dict(ok=False, code=code, error=zh, errorEN=en, **details)


def require(ok, *args):
    if not ok:
        raise Failure(*args)


def backend():
    # PyUSB caches this backend. fujistuff's later lookups reuse the bundled library.
    library = VENDOR / ('libusb-1.0.dll' if WINDOWS else 'libusb-1.0.dylib')
    instance = usb.backend.libusb1.get_backend(find_library=lambda _: str(library))
    require(instance, 'libusb', '内置 USB 驱动加载失败，请重新安装完整应用。',
            'Could not load the bundled USB library. Reinstall the full application.')
    return instance


def device_fields(info, *, display_only=False):
    """PTP 1.1 DeviceInfo. Only setting transfers require the body serial."""
    try:
        _, pos = ptp._device_props(info)
        for _ in range(2):  # Supported capture / image formats
            pos += 4 + 2 * struct.unpack_from('<I', info, pos)[0]
        fields = []
        for index in range(3 if display_only else 4):
            if display_only and index == 2 and pos == len(info):
                fields.append('')  # A display name is useful even without firmware.
                break
            text, pos = ptp.parse_string(info, pos)
            fields.append(text.strip())
        if pos > len(info):
            raise IndexError()
    except (IndexError, struct.error, UnicodeDecodeError):
        raise Failure('identity', '机身识别信息不完整，请重新连接。', 'Incomplete device identity. Reconnect the camera.')
    return fields


def identity(info, expected='X-T3'):
    """Revalidate exact model and body on every transfer, independent of detection."""
    maker, model, firmware, serial = device_fields(info)
    require(maker.upper() == 'FUJIFILM' and expected in PROFILES and legacy.same_model(model, expected), 'model',
            '相机与预期型号不符，请重新连接。', 'Unexpected camera model. Reconnect and try again.')
    require(serial and firmware, 'identity', '无法确认机身编号或固件。', 'Cannot identify the body or firmware.')
    return firmware, sha256(serial.encode()).hexdigest()


def single_device():
    devices = list(usb.core.find(idVendor=ptp.VENDOR, backend=backend(), find_all=True))
    if not devices:
        raise ptp.NotConnected('No camera')
    require(len(devices) == 1, 'multiple', '请只连接一台富士相机。', 'Connect only one Fujifilm camera.')
    return devices[0]


def get_device_info(device):
    """Issue only GetDeviceInfo (transaction 0). Never reset USB or open/close PTP sessions."""
    fail = ('identity', '无法读取相机型号，请检查 USB 模式。', 'Cannot read the camera model. Check the USB mode.')
    # Ignore other Fuji interfaces such as storage, printing and video.
    interface = next((i for i in device.get_active_configuration()
                      if i.bInterfaceClass == 6 and i.bAlternateSetting == 0), None)
    require(interface is not None, *fail)
    endpoints = {usb.util.endpoint_direction(e.bEndpointAddress): e for e in interface
                 if usb.util.endpoint_type(e.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK}
    incoming, outgoing = endpoints.get(usb.util.ENDPOINT_IN), endpoints.get(usb.util.ENDPOINT_OUT)
    require(incoming is not None and outgoing is not None, *fail)
    usb.util.claim_interface(device, interface)
    command = ptp.pack_command(0x1001, 0, [])
    require(outgoing.write(command, timeout=1000) == len(command), *fail)
    payload = None
    buffer = bytearray()
    # A camera may split the dataset across transfers. Bound both time and payload size.
    for _ in range(8):
        buffer.extend(incoming.read(65536, timeout=1500))
        while len(buffer) >= 12:
            size, kind, code, transaction = struct.unpack_from('<IHHI', buffer)
            require(12 <= size <= 65536 and transaction == 0, *fail)
            if len(buffer) < size:
                break
            if kind == 3:
                require(code != ptp.BUSY, 'busy', '相机忙，请稍后重试。', 'The camera is busy. Try again shortly.')
                require(code == ptp.OK and payload, *fail)
                return payload
            require(kind == 2 and code == 0x1001 and payload is None, *fail)
            payload = bytes(buffer[12:size])
            del buffer[:size]
    raise Failure(*fail)


def identify():
    if WINDOWS:
        import winptp
        data = winptp.identify(sys.modules[__name__])
    else:
        device = single_device()
        try:
            data = get_device_info(device)
        finally:
            usb.util.dispose_resources(device)
    maker, model, firmware = device_fields(data, display_only=True)
    model = re.sub(r'^FUJIFILM(?:\s+|$)', '', model, flags=re.I)
    require(maker.upper() == 'FUJIFILM' and model.isprintable() and model
            and model.upper() not in ('USB PTP CAMERA', 'PTP CAMERA', 'DIGITAL CAMERA', 'UNKNOWN'),
            'model', '设备未提供富士相机型号。', 'The device did not report a Fujifilm camera model.')
    match = re.fullmatch(r'X[- ]?T[- ]?(2|3|20)', model, flags=re.I)
    if match:
        model = 'X-T' + match[1]
    return dict(model=model, firmware=firmware if firmware.isprintable() else '')


def open_transport():
    if WINDOWS:
        import winptp
        return winptp.connect(sys.modules[__name__])
    single_device()
    return ptp.connect()


class Camera:
    """Separate PTP sessions for download, restore and verification, bound to one physical body."""
    def __init__(self, model='X-T3', transport=None):
        self.transport = transport
        self.model = model
        self.firmware = self.body = None

    def connect(self):
        t = (self.transport or open_transport)()
        try:
            rc, info = t.command(0x1001)  # GetDeviceInfo in the very session used for transfer
            require(rc == ptp.OK, 'identity', '无法读取相机信息。', 'Cannot read device information.')
            firmware, body = identity(info, self.model)
            require(not self.body or (self.body, self.firmware) == (body, firmware), 'swapped',
                    '相机或固件已更换，请重新读取。', 'Body or firmware changed. Read the camera again.')
            self.firmware, self.body = firmware, body
            return t
        except Exception:
            t.close()
            raise

    def read(self):
        with closing(self.connect()) as session:
            return ptp.read_backup(session)

    def write(self, data):
        with closing(self.connect()) as session:
            ptp.restore_backup(session, data)


def checksum_offset(data):
    """Difference between the body's additive u16 and the catalogue's fixed sum."""
    at = blob.CHECKSUM_AT
    return (int.from_bytes(data[at:at+2], 'little') - blob.checksum(data)) & 0xffff


def patch_checksum(data, offset):
    # Equivalent to the byte delta in https://github.com/p5k369/grawji/pull/112
    # stored(fresh) + sum(target) - sum(fresh), using the same exclusions.
    at = blob.CHECKSUM_AT
    value = (blob.checksum(data) + offset) & 0xffff
    return data[:at] + value.to_bytes(2, 'little') + data[at+2:]


def validate(data, cat=CAT, offset=0):
    model = cat.camera
    require(legacy.same_model(legacy.header(data), model), 'layout',
            f'备份与 {model} 机身型号不符，已停止。', 'Unexpected backup header or model.')
    require(len(data) == cat.blob_size, 'layout',
            f'{model} 备份为 {len(data)} 字节，与已知格式 {cat.blob_size} 字节不符，已停止。',
            f'{model} returned {len(data)} bytes. Expected {cat.blob_size}. Transfer stopped.')
    if model not in legacy.THIRD:
        require((not offset or cat is CAT) and checksum_offset(data) == offset,
                'checksum', '备份校验失败，已停止。', 'Invalid backup checksum.')


def check_relative_fields(data, values):
    """Require a coherent layout even for banks other than the one being edited."""
    invalid = ('checksum', '无法确认 X-T3 档位结构，已停止。', 'Unable to confirm the X-T3 bank layout.')
    require(not any(isinstance(v, catalogue.Unknown) for v in values.values()), *invalid)
    for slot in SLOTS:
        offsets = (i for k in values if k.startswith(slot+'.') and k != slot+'.name'
                   for i in catalogue.offsets(CAT, k))
        require(any(data[i] for i in offsets), *invalid)
        field = catalogue.offsets(CAT, slot+'.name')
        name, end, _ = data[field.start:field.stop].partition(b'\0')
        require(end and all(32 <= c < 127 for c in name), *invalid)


def snapshot(data, cat=CAT, offset=0):
    validate(data, cat, offset)
    try:
        values = legacy.checked_fields(cat, data)
    except ValueError:
        raise Failure('layout', f'{cat.camera} 有无法识别的档位参数，无法确认结构，已停止改写。',
                      'Unrecognized bank parameters. Cannot validate this layout for writing.')
    if offset:
        check_relative_fields(data, values)
    return values


def live_snapshot(camera, fresh, cat):
    """Only fresh USB reads may establish an X-T3 checksum baseline."""
    try:
        return snapshot(fresh, cat), 0
    except Failure as fault:
        if (fault.payload['code'] != 'checksum' or cat is not CAT or type(camera) is not Camera
                or camera.model != 'X-T3' or camera.firmware != '5.11' or not camera.body):
            raise
    # Camera.connect rechecks body, firmware and model in every new PTP session.
    require(camera.read() == fresh, 'checksum', '两次 USB 读取的相机设置不一致，已停止。',
            'Two live USB reads of the camera settings differed. Stopped.')
    offset = checksum_offset(fresh)
    return snapshot(fresh, cat, offset), offset


def text(value):
    if isinstance(value, catalogue.Unknown):
        return f'?{value.byte}'
    return str(value)


def slots(before, cat=CAT):
    result = []
    for c in SLOTS:
        mode = text(before[f'{c}.wb_mode'])
        fields = {'slot': c}
        for key, column in COLUMNS.items():
            if key in ('wbRed', 'wbBlue'):
                if cat.camera != 'X-T3':
                    continue
                v = before.get(f'wb.{mode.lower()}.{column}', '?')
            elif key == 'wbKelvin':
                continue
            elif key == 'whiteBalance' and mode == 'Kelvin':
                v = text(before[f'{c}.wb_kelvin']) + 'K'
            elif f'{c}.{column}' not in before:
                continue
            else:
                v = before[f'{c}.{column}']
            fields[key] = text(v)
        result.append(fields)
    return result


def slot_name(recipe, slot):
    def clean(value):
        ascii_text = unicodedata.normalize('NFKD', value).encode('ascii', 'ignore').decode()
        return ' '.join(re.sub('[^ -~]', ' ', ascii_text).split())
    name = clean(recipe.get('name', '')) or clean(recipe.get('id', '')) or slot
    for source, short in (('Fujicolor ', 'Fuji '), ('Kodak ', ''), ('Overexposed', 'Overexp')):
        if len(name) > 25:
            name = name.replace(source, short, 1)
    return name if len(name) <= 25 else name[:17].rstrip() + ' ' + name[-7:].lstrip()


def compact(value):
    return re.sub(r'[^a-z0-9]', '', value.lower())


def select(key, value, column, cat=CAT):
    """Recognize only explicit X-T3 settings, never guess the closest unsupported option."""
    if key in NUMERIC:
        return int(value) if re.fullmatch(r'[+-]?\d{1,2}', value) else value
    if key == 'wbKelvin':
        return int(value) if value.isdigit() else value
    if key == 'dynamicRange' and compact(value) == 'drauto':
        return 'Auto'
    if key == 'filmSimulation':
        value = re.sub(r'(?i)\s*\+?\s*(?:red|r)\s+filter$', '+R', value)
        value = re.sub(r'(?i)\s*\+?\s*(?:yellow|ye)\s+filter$', '+Ye', value)
        value = re.sub(r'(?i)\s*\+?\s*(?:green|g)\s+filter$', '+G', value)
    spec = catalogue.field_of(cat, column).spec
    return next((choice for choice in spec if compact(choice) == compact(value)), value)


def recipe_patch(request, before, warn, cat=CAT):
    slot = request.get('slot')
    recipe = request.get('recipe')
    require(slot in SLOTS and isinstance(recipe, dict) and isinstance(recipe.get('settings'), dict),
            'recipe', '请选择 C1 至 C7 和有效配方。', 'Choose C1 through C7 and a valid recipe.')
    require(all(isinstance(k, str) and isinstance(v, str) for k, v in recipe['settings'].items()),
            'recipe', '配方字段必须是文本。', 'Expected text for recipe fields.')
    settings = {k: v.strip().replace('−', '-') for k, v in recipe['settings'].items() if v.strip()}
    require('filmSimulation' in settings, 'recipe', '配方缺少胶片模拟。', 'Film simulation is missing.')
    model = cat.camera
    require('models' not in recipe or model in recipe['models'], 'recipe',
            '配方不适用于当前相机。', 'This recipe is incompatible with the connected camera.')
    if model in legacy.THIRD:
        require(settings.get('colorChrome', 'Off')=='Off' and settings.get('monochromaticColor','0') in ('0','+0','Off'),
                'setting','机身不支持该配方的彩色效果或黑白调节。','Unsupported Color Chrome or B&W adjustment.')
        settings.pop('colorChrome',None)
        settings.pop('name',None)
        warn('此机型仅同步已识别的图像参数，不写入档位名称。','Only decoded image settings will be written. Bank names are unchanged.')
    else:
        settings['name'] = slot_name(recipe, slot)
    if model != 'X-T3':
        red, blue = settings.pop('wbRed',None), settings.pop('wbBlue',None)
        if red is not None or blue is not None:
            warn(f'白平衡偏移需在机内手动设置，R {red or "—"} / B {blue or "—"}。',
                 f'Set the white balance shift manually on the camera, R {red or "—"} / B {blue or "—"}.')
    if 'name' in settings and settings['name'] != recipe.get('name'):
        warn(f"机内名称将简写为 {settings['name']}。", f"Camera name shortened to {settings['name']}.")
    if recipe.get('secondSettings'):
        warn('仅写入第一次曝光，请手动完成后续曝光。', 'Only the first exposure is applied. Complete the others manually.')
    if any(k in settings for k in MANUAL):
        zh = ' · '.join(f'{label[0]} {settings[k]}' for k, label in MANUAL.items() if k in settings)
        zh = (zh.replace('Auto, up to ISO ', '自动，最高 ISO ').replace('Auto, ', '自动，')
              .replace(' (typically)', '（通常）').replace(' to ', ' 至 ').replace(' or ', ' 或 ')
              .replace('On（通常）', '通常开启').replace('Normal', '标准'))
        en = ' · '.join(f'{label[1]} {settings[k]}' for k, label in MANUAL.items() if k in settings)
        warn(f'以下项目请手动设置或参考拍摄建议。{zh}', f'Set separately or use as shooting guidance. {en}')
    extra = set(settings) - COLUMNS.keys() - MANUAL.keys()
    if extra:
        names = ', '.join(sorted(extra))
        warn(f'未识别的参数将保留机内原值。{names}', f'Unrecognized fields are unchanged. {names}')
    if settings.get('dynamicRange') == 'N/A':
        settings.pop('dynamicRange')
        warn('保留机内动态范围，请按配方核对感光度。', 'Dynamic range is unchanged. Check the ISO recommendation.')
    wb = settings.get('whiteBalance', '')
    if not wb or compact(wb) == 'custom':
        for field in ('whiteBalance', 'wbRed', 'wbBlue'):
            settings.pop(field, None)
        warn('机内白平衡和偏移保持原值，请根据配方手动设置。',
             'White balance and shift are unchanged. Set these manually as needed.')
    elif model == 'X-T3' and request.get('includeSharedWB', True) and not all(k in settings for k in ('wbRed', 'wbBlue')):
        warn('配方未指定的白平衡偏移将保留原值，请核对。',
             'Unspecified WB shifts remain unchanged. Check them on the camera.')
    kelvin = re.fullmatch(r'(?i)([0-9]{4,5})\s*K', wb)
    if kelvin:
        settings['whiteBalance'], settings['wbKelvin'] = 'Kelvin', kelvin[1]
    elif compact(wb) == 'kelvin':
        require('wbKelvin' in settings, 'setting', '缺少白平衡色温。', 'Missing Kelvin value.')
    else:
        settings.pop('wbKelvin', None)
    if model == 'X-T3' and not request.get('includeSharedWB', True):
        for field in ('wbRed', 'wbBlue'):
            settings.pop(field, None)
        warn('保留当前共享白平衡偏移，需在机内手动调整。', 'Shared WB shift is unchanged. Adjust it on the camera.')
    mode = None
    changed = {}
    for key, column in COLUMNS.items():
        if key not in settings:
            continue
        if key in ('wbRed', 'wbBlue'):
            require(mode, 'setting', '指定白平衡模式后才能调整偏移。', 'Choose a WB mode before setting its shift.')
            path = f'wb.{mode.lower()}.{column}'
        else:
            path = f'{slot}.{column}'
        value = select(key, settings[key], path, cat)
        field = catalogue.field_of(cat, path)
        try:
            catalogue.encode_value(field, value)
        except ValueError:
            raise Failure('setting', f"{model} 无法精确写入{LABELS[key]} {settings[key]}，请检查配方。",
                          f"The {model} cannot apply {key} {settings[key]} exactly. Review this recipe.")
        if key == 'whiteBalance':
            mode = value
        if before[path] != value:
            changed[path] = value
    if any(path.startswith('wb.') for path in changed):
        affected = ', '.join(c for c in SLOTS if c != slot and before[f'{c}.wb_mode'] == mode)
        warn(f'将修改「{MODES[mode]}」的全局白平衡偏移。' + (f'同时影响 {affected}。' if affected else '使用该模式时均会受影响。'),
             f'Changes global {mode} WB shift. ' + (f'Also affects {affected}.' if affected else 'Affects every use of this mode.'))
    if before.get('current.slot_index') == slot:
        warn(f'写入后请在相机上重新选择 {slot}。', f'Reselect {slot} on the camera after writing.')
    return changed


def changes_in(a, b, cat=CAT):
    return blob.diff_offsets(a, b, cat.volatile)


def digest(data):
    return sha256(data).hexdigest()


def stable_digest(data, cat=CAT):
    stable = bytearray(data)
    for i in cat.volatile:
        stable[i] = 0
    return digest(stable)


def save(path, data):
    tmp = path.with_name('.' + secrets.token_hex(16) + '.tmp')
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0)
        with os.fdopen(os.open(tmp, flags, 0o600), 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


BACKUP = re.compile(r'\d{8}-\d{6}-\d{6}_(?:read|before|verified|check)_[0-9a-f]{16}\.bin')


def backup(root, camera, data, kind, offset=0):
    name = datetime.now().strftime('%Y%m%d-%H%M%S-%f') + f'_{kind}_{digest(data)[:16]}.bin'
    save(root / name, data)
    record = dict(model=getattr(camera, 'model', 'X-T3'), body=camera.body, firmware=camera.firmware, sha256=digest(data))
    if offset:
        record.update(checksumMode='relative', checksumOffset=offset)
    meta = (root / name).with_suffix('.json')
    raw = json.dumps(record).encode()
    save(meta, raw)
    require((root / name).read_bytes() == data and meta.read_bytes() == raw, 'storage', '备份落盘失败。', 'Could not verify the local backup.')
    return name


def load_backup(root, camera, name, fresh, cat=CAT, offset=0):
    require(isinstance(name, str) and BACKUP.fullmatch(name), 'backup', '备份文件名无效。', 'Invalid backup name.')
    raw = root / name
    meta = raw.with_suffix('.json')
    require(raw.is_file() and not raw.is_symlink() and raw.stat().st_size == cat.blob_size
            and meta.is_file() and not meta.is_symlink(), 'backup',
            '备份文件不完整，请选择其他备份。', 'Incomplete backup. Choose another file.')
    data = raw.read_bytes()
    record = json.loads(meta.read_bytes())
    require(record.get('sha256') == digest(data) and name.endswith(digest(data)[:16] + '.bin'),
            'backup', '备份内容已改变，不能用于恢复。', 'This backup has changed and cannot be restored.')
    # Only pre-1.3 standard X-T3 backups may omit the model identifier.
    require(record.get('model', None if offset else 'X-T3') == cat.camera
            and record.get('body') == camera.body and record.get('firmware') == camera.firmware
            and data[0x34:0x48] == fresh[0x34:0x48], 'body',
            '只能恢复本机当前固件的备份。', 'Choose a backup from this same body and firmware.')
    # Use the independently established live value, never a value supplied by a file.
    require(record.get('checksumMode') == ('relative' if offset else None)
            and type(record.get('checksumOffset', 0)) is int and record.get('checksumOffset', 0) == offset,
            'checksum', '备份校验基准与当前机身不符。', 'Backup checksum baseline differs from the camera.')
    snapshot(data, cat, offset)
    return data


def plan(root, camera, request, fresh, before, cat=CAT, offset=0):
    zh, en = [], []

    def warn(a, b):
        zh.append(a)
        en.append(b)

    restore = request.get('action') == 'restorePreview'
    if restore:
        data = load_backup(root, camera, request.get('backup'), fresh, cat, offset)
        # Keep live counters, flags, and the current USB header. Include all other settings.
        merged = bytearray(data)
        for i in cat.volatile:
            merged[i] = fresh[i]
        target = bytes(merged) if cat.camera in legacy.THIRD else patch_checksum(bytes(merged), offset)
        after = snapshot(target, cat, offset)
        changed = {k: v for k, v in after.items() if before[k] != v}
        warn('将恢复整份相机设置，包含其他档位和拍摄设置。', 'Restores the full backup, including other slots and shooting settings.')
    else:
        require(request.get('action') == 'preview', 'action', '请求类型无效。', 'Invalid action.')
        changed = recipe_patch(request, before, warn, cat)
        target = legacy.patch(cat, fresh, changed)
        if offset:
            target = patch_checksum(target, offset)
        checked = snapshot(target, cat, offset)
        allowed = {o for k in changed for o in catalogue.offsets(cat, k)}
        require(all(checked[k] == v for k, v in changed.items())
                and set(changes_in(fresh, target, cat)) <= allowed,
                'patch', '写入预检失败。', 'The proposed update failed validation.')
        warn('USB 会回传整份设置。请保持电量充足，完成前请勿关机或拔线。',
             'USB sends a full settings backup. Keep the battery charged and the cable connected until verification finishes.')

    def label(path):
        group, _, key = path.rpartition('.')
        alias = next((k for k, v in COLUMNS.items() if v == key), key)
        return f'{group}.{alias}' if restore else alias

    changes = [dict(field=label(k), before=text(before[k]), after=text(v)) for k, v in changed.items()]
    if restore:
        known = {i for k in changed for i in catalogue.offsets(cat, k)}
        other = len(set(changes_in(fresh, target, cat)) - known)
        if other:
            warn(f'另有 {other} 个未解析的设置字节将被恢复。', f'Also restores {other} undecoded bytes.')
            changes.append(dict(field='otherBytes', before='—', after=str(other)))
    unverified = [] if restore else [label(k) for k in changed if catalogue.field_of(cat, k).status == 'read']
    if unverified:
        labels = '、'.join(LABELS[k] for k in unverified)
        warn(f'以下参数的写入效果仍须实机核对。{labels}',
             'Check these experimental fields on the camera. ' + ', '.join(unverified))
    if offset:
        unverified.append('checksum')
    if cat.camera != 'X-T3':
        warn(f'{cat.camera} 适配仍需真机验证。请先核对 C1–C7 当前参数。如不一致，请取消。',
             f'{cat.camera} support is experimental. Confirm the current C1–C7 values on your camera before proceeding.')
        if cat.camera == 'X-T20':
            warn('部分固件可能不保留自定义设置。回读后仍请检查相机菜单。','Some firmware may ignore custom settings. Check the camera menus even after read-back.')
    return target, dict(changes=changes, warnings=zh, warningsEN=en, unverified=unverified)


def recipe_refs(root, body, result, plan=None):
    """Decorate UI snapshots only. Never mix local labels into backup or PTP data."""
    if not body:
        return result

    def fingerprint(*values):
        return digest(json.dumps(values, sort_keys=True, separators=(',', ':')).encode())

    assigned = plan if (result.get('verified') is True and plan and plan.get('action') == 'preview') else {}
    for row in result['slots']:
        slot = row['slot']
        key = fingerprint('recipe-v1', body, result['model'], result['firmware'], slot)
        path = root / f'.recipe-{key}.json'
        writing = slot == assigned.get('slot')
        try:
            if writing:
                recipe = assigned['recipe']
            else:
                if path.is_symlink() or not path.is_file() or path.stat().st_size > 8192:
                    continue
                record = json.loads(path.read_bytes())
                recipe = record['recipeRef']
            ref = {k: recipe[k] for k in ('id', 'name', 'zh')}
            if not all(isinstance(v, str) and 0 < len(v) <= 256 and v.isprintable() for v in ref.values()):
                continue
            if not re.fullmatch('[a-z0-9][a-z0-9-]{0,149}', ref['id']):
                continue
            # Include the complete visible bank (including shared WB shifts),
            # body scope and label so a stale or damaged record cannot match.
            stamp = fingerprint(key, row, ref)
            if writing:
                row['recipeRef'] = ref
                save(path, json.dumps(dict(recipeRef=ref, stamp=stamp)).encode())
            elif record['stamp'] == stamp:
                row['recipeRef'] = ref
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            # Cache failures must never turn a verified USB write into a retry.
            continue
    return result


def state(camera, values, name='', *, offset=0, **extra):
    model=getattr(camera, 'model', 'X-T3')
    if offset:
        extra['checksumMode'] = 'relative'
        extra['warnings'].append('两次读取一致，但机身校验值与标准公式不同。增量校验为实验功能，请先用官方工具备份并核对所有档位。')
        extra['warningsEN'].append('Two USB reads matched, but the camera checksum differs from the standard formula. '
                                   'Relative checksums are experimental. Back up with the official tool and check all banks.')
    return dict(model=model, firmware=camera.firmware, slots=slots(values,PROFILES[model]), backup=name,
                activeSlot=text(values.get('current.slot_index','')), writable=legacy.writable(model,camera.firmware), **extra)


def verified_write(root, camera, fresh, target, cat=CAT, offset=0):
    original = backup(root, camera, fresh, 'before', offset)
    try:
        camera.write(target)
        actual = camera.read()
        if offset:
            require(camera.read() == actual, 'checksum', '两次回读结果不一致。', 'The two verification reads differ.')
        # Never learn a new checksum basis from the post-write response.
        after = snapshot(actual, cat, offset)
        if changes_in(actual, target, cat):
            readback = backup(root, camera, actual, 'check', offset)
            raise Failure('mismatch', f'回读结果与预期不符，请检查机内设置。写入前备份为 {original}。',
                          f'Read-back differs from the intended settings. Check the camera. Previous backup: {original}.',
                          backup=original, readback=readback)
        restored = backup(root, camera, actual, 'verified', offset)
    except Exception as exc:
        if isinstance(exc, Failure) and exc.payload['code'] == 'mismatch':
            raise
        raise Failure('uncertain', f'未能完成写入或回读。请检查相机，勿重复写入。原备份为 {original}。',
                      f'Could not confirm the write. Check the camera before retrying. Previous backup: {original}.',
                      backup=original) from exc
    return state(camera, after, original, offset=offset, verified=True, readback=restored, warnings=[], warningsEN=[])


def transfer(root, camera, request):
    action = request['action']
    model = request.get('model', 'X-T3')
    require(model in PROFILES and model == getattr(camera, 'model', 'X-T3'), 'model',
            '相机型号不符。','Camera model mismatch.')
    cat = PROFILES[model]
    pending = root / '.pending.json'
    if action == 'commit':
        require(request.get('confirm') is True, 'confirm', '写入前请确认本次更改。', 'Confirm the changes before writing.')
        needed = ('expired', '预览已失效，请重新预览。', 'Preview expired. Preview again.')
        require(pending.is_file() and not pending.is_symlink(), *needed)
        info = pending.read_bytes()
        require(request.get('token') == digest(info), *needed)
        rec = json.loads(info)
        require(0 <= time.time() - rec['created'] <= TTL, *needed)
        user_plan = rec['request']
        require(user_plan.get('model','X-T3') == model, 'model','预览属于其他机型。','Preview belongs to another camera model.')
    fresh = camera.read()
    try:
        before, offset = live_snapshot(camera, fresh, cat)
    except Failure as fault:
        # Keep an unmodified diagnostic copy on explicit read only, never
        # offer it as a restorable snapshot if this codec cannot validate it.
        if (action == 'read' and fault.payload['code']=='layout' and model!='X-T3'
                and 72<=len(fresh)<=2**20 and legacy.same_model(legacy.header(fresh),model)):
            dest=root / 'Unrecognized'
            dest.mkdir(mode=0o700,exist_ok=True)
            backup(dest,camera,fresh,'read')
            fault.payload['error']+=' 原始副本已存入备份文件夹的 Unrecognized 目录，仅供本地核对。'
            fault.payload['errorEN']+=' A diagnostic copy is in Backups/Unrecognized. It cannot be restored.'
        raise
    if action == 'read':
        warnings, warnings_en = [], []
        if not legacy.writable(model,camera.firmware):
            warnings = [f'{model} 固件 {camera.firmware} 仅支持读取。']
            warnings_en = [f'{model} firmware {camera.firmware} is read-only.']
        result = state(camera, before, backup(root, camera, fresh, 'read', offset), offset=offset,
                       warnings=warnings, warningsEN=warnings_en)
        return recipe_refs(root, camera.body, result)
    require(legacy.writable(model,camera.firmware), 'firmware',
            f'{model} 固件 {camera.firmware} 未开放写入。', f'{model} firmware {camera.firmware} is read-only.')
    if action == 'commit':
        pending.unlink()  # Single-use preview, even if a write fails.
        require(rec['body'] == camera.body and rec.get('firmware') == camera.firmware
                and rec.get('checksumOffset', 0) == offset and rec['base'] == stable_digest(fresh, cat), 'drift',
                '相机或设置在预览后有变动，请重新预览。', 'Camera or settings changed. Preview again.')
        target, report = plan(root, camera, user_plan, fresh, before, cat, offset)
        require(rec['target'] == stable_digest(target, cat) and changes_in(fresh, target, cat), 'drift',
                '预览与准备写入的内容不符，请重新预览。', 'The result differs from your preview. Preview again.')
        require(not report['unverified'] or request.get('allowUnverified') is True, 'experimental',
                '请先确认仍须实机核对的字段。', 'Confirm the experimental fields before writing.')
        result = verified_write(root, camera, fresh, target, cat, offset)
        return recipe_refs(root, camera.body, result, user_plan)

    pending.unlink(missing_ok=True)
    target, report = plan(root, camera, request, fresh, before, cat, offset)
    token = ''
    if report['changes']:
        info = json.dumps(dict(created=time.time(), nonce=secrets.token_hex(16), request=request,
                               base=stable_digest(fresh, cat), body=camera.body, firmware=camera.firmware,
                               checksumOffset=offset, target=stable_digest(target, cat))).encode()
        save(pending, info)
        token = digest(info)
    return recipe_refs(root, camera.body, state(camera, before, offset=offset, token=token, **report))


def run(request, root=ROOT, camera=None):
    action = request.get('action') if isinstance(request, dict) else None
    require(action in ('backups', 'identify', 'read', 'preview', 'restorePreview', 'commit', 'diagnose'),
            'action', '请求类型无效。', 'Invalid action.')
    if action == 'diagnose':
        import direct
        backend()
        profiles = {name:dict(count=cat.slot_count, kind='gen3' if name in legacy.THIRD else 'early')
                    for name, cat in PROFILES.items()}
        profiles['X-T3']['exact']='5.11'
        for name,minimum in legacy.MIN_FW.items():
            profiles[name]['min']=minimum
        profiles.update({name:dict(count=n,kind='direct') for name,n in direct.COUNTS.items()})
        return dict(slotModel='X-T3', slotCount=len(SLOTS), python=sys.version.split()[0], profiles=profiles)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if action == 'backups':
        names = []
        for p in root.glob('*.bin'):
            meta = p.with_suffix('.json')
            if (not BACKUP.fullmatch(p.name) or p.is_symlink() or not p.is_file()
                    or meta.is_symlink() or not meta.is_file()):
                continue
            try:
                record = json.loads(meta.read_bytes())
            except (ValueError, OSError):
                continue
            # Before 1.3 the only driver was X-T3 and it omitted the model.
            if isinstance(record, dict) and record.get('model', 'X-T3') == request.get('model', 'X-T3'):
                names.append(p.name)
        return dict(backups=sorted(names, reverse=True), directory=str(root))
    with (root / '.usb.lock').open('a+b') as lock:
        try:
            if os.name == 'nt':
                # Windows byte-range locks may extend past EOF. The kernel releases
                # the lock when the file handle closes, even if the app exits.
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, PermissionError):
            raise Failure('busy', '已有相机任务在运行。', 'Another camera operation is in progress.')
        if action == 'identify':
            return identify()
        model = request.get('model','X-T3')
        if model not in PROFILES:
            import direct
            if model in direct.COUNTS:
                return direct.transfer(sys.modules[__name__], root, request, camera)
            raise Failure('model', '此机型暂不支持 USB 同步。', 'USB transfers are unavailable for this camera.')
        return transfer(root, camera if camera is not None else Camera(model), request)


def response(request, **kwargs):
    try:
        return dict(ok=True, **run(request, **kwargs))
    except Failure as exc:
        return exc.payload
    except ptp.NotConnected:
        err = Failure('offline', '未发现富士相机。请用 USB 数据线直连相机并开机。', 'Connect the camera with a USB data cable and turn it on.')
    except ptp.ModeError:
        err = Failure('mode', '请将连接模式设为「USB RAW 转换/备份恢复」后重新连接。',
                      'Select USB RAW CONV./BACKUP RESTORE and reconnect.')
    except (ptp.PtpError, ptp.PresetCamera, usb.core.USBError, struct.error) as exc:
        libusb_code = getattr(exc, 'backend_error_code', None)
        if libusb_code == -4:
            err = Failure('offline', '相机连接已断开。', 'The camera disconnected.')
        elif libusb_code == -6:
            err = Failure('busy', '相机正被占用，请退出其他相机软件后重试。',
                          'The camera is busy. Quit other camera apps and try again.')
        else:
            err = Failure('usb', '相机通信失败。请退出其他相机软件，核对 USB 模式并重新连接。',
                          'USB communication failed. Quit other camera apps, check the USB mode and reconnect.')
    except OSError:
        err = Failure('storage', '无法读写本地备份，请检查权限或磁盘空间。', 'Cannot access local backups. Check permissions and free space.')
    except (ValueError, TypeError, AttributeError, KeyError, IndexError):
        err = Failure('data', '配方或备份格式异常，请检查输入。', 'Unexpected recipe or backup data. Check your input.')
    return err.payload


if __name__ == '__main__':
    os.umask(0o077)
    try:
        raw = sys.stdin.buffer.read(262145)
        result = response(json.loads(raw) if len(raw) <= 262144 else None)
    except ValueError:
        result = response(None)
    except Exception:
        result = Failure('internal', '任务未完成，请核对机内设置。', 'Operation incomplete. Check the camera settings.').payload
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + '\n').encode())
