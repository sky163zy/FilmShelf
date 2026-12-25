"""Windows Portable Devices transport for the FilmShelf camera bridge.

The OS owns the PTP session on WPD devices. Use IPortableDevice::SendCommand
with WpdMtpExtensions.h, never send USB session commands to a WPD camera.
If a camera already uses WinUSB it can instead use the bundled PyUSB path.
No drivers are installed or replaced. See README.md.
"""
from __future__ import annotations

import ctypes as c
from contextlib import closing, contextmanager
from dataclasses import dataclass
import re
from uuid import UUID

from fujistuff import ptp

# USB vendor 04cb. Display hints only, same data as App/USBWatcher.swift.
PRODUCTS = {
    0x0263: 'X10', 0x026e: 'X-S1', 0x0283: 'X-E1', 0x0288: 'XF1',
    0x02a6: 'X20', 0x02b5: 'X-E2', 0x02b6: 'X-M1', 0x02ba: 'X70',
    0x02bf: 'X-T1', 0x02c1: 'X30', 0x02c6: 'X-A2', 0x02c8: 'X-T10',
    0x02cb: 'X-Pro2', 0x02cd: 'X-T2', 0x02d1: 'X100F', 0x02d3: 'GFX 50S',
    0x02d4: 'X-T20', 0x02d5: 'X-A5', 0x02d6: 'X-E3', 0x02d7: 'X-H1',
    0x02dc: 'GFX 50R', 0x02dd: 'X-T3', 0x02de: 'GFX100', 0x02e3: 'X-T30',
    0x02e4: 'X-Pro3', 0x02e5: 'X100V', 0x02e6: 'X-T4', 0x02e8: 'X-E4',
    0x02f0: 'X-H2S', 0x02f2: 'X-H2', 0x02f7: 'X-S20', 0x02fc: 'X-T5',
    0x02fe: 'GFX100 II', 0x0301: 'GFX100S II', 0x0305: 'X100VI',
    0x0306: 'X-T50', 0x030c: 'X-M5', 0x0313: 'X-E5',
}
# Skip MI_00, MI_01 children. Count only the physical device, including those
# in mass storage mode. A second Fuji body must block the whole operation.
PHYSICAL = re.compile(r'USB\\VID_04CB&PID_([0-9A-F]{4})\\[^\\]+', re.I)
PORTABLE = re.compile(r'(?:^|[\\#])USB[\\#]VID_04CB&PID_([0-9A-F]{4})(?:[\\#&]|$)', re.I)

MULTIPLE = ('multiple', '请只连接一台富士相机。', 'Connect only one Fujifilm camera.')
CHANGED = ('changed', 'USB 设备已变化，请重新识别。', 'USB devices changed. Rescan the camera.')
DRIVER = ('driver', 'Windows 未能通过 USB 访问配方。请使用 USB RAW 转换/备份恢复模式，退出相机软件后重新连接。'
          '请勿替换系统驱动。', 'Cannot access recipe settings on Windows. Check USB RAW CONV./BACKUP RESTORE, '
          'quit other camera apps and reconnect. Do not replace system drivers.')


def _validate(value, message):
    if not value:
        raise ptp.PtpError(message)


@dataclass(frozen=True)
class Device:
    path: str
    pid: int


def _filter_devices(names):
    return [Device(name, int(m[1], 16)) for name in sorted(set(names))
            if (m := PHYSICAL.fullmatch(name))]


def devices():
    """No open device handles, no PTP traffic, no administrative access."""
    cm = c.WinDLL('cfgmgr32.dll', winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32
    size = cm.CM_Get_Device_ID_List_SizeW
    size.argtypes = [c.POINTER(c.c_uint32), c.c_wchar_p, c.c_uint32]
    get = cm.CM_Get_Device_ID_ListW
    get.argtypes = [c.c_wchar_p, c.c_wchar_p, c.c_uint32, c.c_uint32]
    flags = 0x101  # CM_GETIDLIST_FILTER_ENUMERATOR | CM_GETIDLIST_FILTER_PRESENT
    for _ in range(3):
        n = c.c_uint32()
        _validate(size(c.byref(n), 'USB', flags) == 0 and 0 < n.value < 2**22, 'USB list size')
        buffer = c.create_unicode_buffer(n.value)
        rc = get('USB', buffer, n, flags)
        if rc == 26:  # CR_BUFFER_SMALL after a hotplug event
            continue
        _validate(rc == 0, 'USB list')
        return _filter_devices(buffer[:].split('\0'))
    raise ptp.PtpError('USB device list changed')


# Minimal COM ABI definitions from the Windows SDK. All interfaces below
# inherit directly from IUnknown. Use fixed-width integers; HRESULT is signed.
U32, U64, Ptr = c.c_uint32, c.c_uint64, c.c_void_p
GUID = c.c_ubyte * 16


def _guid(value):
    return GUID.from_buffer_copy(UUID(value).bytes_le)


class _Key(c.Structure):
    _fields_ = [('category', GUID), ('pid', U32)]


class _Variant(c.Structure):
    # PROPVARIANT for VT_UI4 on Windows x64.
    _fields_ = [('vt', c.c_uint16), ('reserved', c.c_uint16 * 3), ('number', U64), ('pad', U64)]


MANAGER = (_guid('0af10cec-2ecd-4b92-9581-34f6ae0637f3'), _guid('a1567595-4c2f-4574-a6fa-ecef917b9a40'))
PORT = (_guid('f7c0039a-4762-488a-b4b3-760ef9a1ba9b'), _guid('625e2df8-6392-4cf0-9ad1-3cfa5f17775c'))
VALUES = (_guid('0c15d503-d017-47ce-9016-7b3f978721cc'), _guid('6848f6f2-3155-4f86-b6f5-263eeeab3143'))
PARAMS = (_guid('08a99e2f-6d6d-4b80-af5a-baf2bcbe4cb9'), _guid('89b2e422-4f1b-4316-bcef-a44afea83eb3'))
CLIENT = _guid('204d9f0c-2292-4080-9f42-40664e70f859')
COMMON = _guid('f0422a9c-5dc8-4440-b5bd-5df28835658a')
MTP = _guid('4d545058-1a2e-4106-a357-771e0819fc56')

START_READ, START_WRITE, READ, WRITE, END = 13, 14, 15, 16, 17
OPCODE, ARGUMENTS, RESPONSE, COOKIE, TOTAL = 1001, 1002, 1003, 1006, 1007
REQUEST_READ, READ_COUNT, REQUEST_WRITE, WRITE_COUNT, DATA, OPTIMAL = 1008, 1009, 1010, 1011, 1012, 1013
MAX_DATA = 1024 * 1024


class _ComError(ptp.PtpError):
    pass


def _check(hr):
    if hr < 0:
        raise _ComError(f'WPD error 0x{hr & 0xffffffff:08x}')


def _call(ptr, index, *args):
    _validate(ptr, 'Invalid WPD object')
    address = c.cast(ptr, c.POINTER(c.POINTER(Ptr)))[0][index]
    _validate(address, 'Invalid WPD method')
    signature = [type(x) if isinstance(x, (U32, U64, c.c_wchar_p)) else Ptr for x in args]
    method = c.WINFUNCTYPE(c.c_int32, Ptr, *signature)(address)
    _check(method(ptr, *args))


class _Com:
    def __init__(self):
        self.ole = c.WinDLL('ole32.dll', winmode=0x800)
        self.ole.CoInitializeEx.argtypes = [Ptr, U32]
        self.ole.CoCreateInstance.argtypes = [Ptr, Ptr, U32, Ptr, c.POINTER(Ptr)]
        self.ole.CoTaskMemFree.argtypes = [Ptr]
        self.ole.CoTaskMemFree.restype = None
        self.ole.CoUninitialize.restype = None
        hr = self.ole.CoInitializeEx(None, 0)
        # If the caller owns an STA, retain it. PortableDeviceFTM works in both.
        self.owned = hr >= 0
        if hr & 0xffffffff != 0x80010106:  # RPC_E_CHANGED_MODE
            _check(hr)

    def create(self, pair):
        clsid, iid = pair
        result = Ptr()
        _check(self.ole.CoCreateInstance(clsid, None, 1, iid, c.byref(result)))
        _validate(result, 'No COM instance')
        return result

    @contextmanager
    def object(self, pair):
        instance = self.create(pair)
        try:
            yield instance
        finally:
            _call(instance, 2)  # IUnknown::Release

    def close(self):
        if self.owned:
            self.ole.CoUninitialize()
            self.owned = False


def _portable_names():
    with closing(_Com()) as com, com.object(MANAGER) as manager:
        count = U32()
        _call(manager, 3, None, c.byref(count))  # IPortableDeviceManager::GetDevices
        if not count.value:
            return []
        _validate(count.value <= 1024, 'Too many WPD devices')
        names = (Ptr * count.value)()
        try:
            _call(manager, 3, names, c.byref(count))
            _validate(count.value <= len(names), 'WPD list changed')
            return [c.wstring_at(name) for name in names[:count.value] if name]
        finally:
            for name in names:
                if name:
                    com.ole.CoTaskMemFree(name)


def _endpoint(api):
    connected = devices()
    if not connected:
        raise ptp.NotConnected('No Fujifilm USB camera')
    api.require(len(connected) == 1, *MULTIPLE)
    selected = connected[0]
    names = [(path, int(m[1], 16)) for path in _portable_names() if (m := PORTABLE.search(path))]
    api.require(len(names) <= 1, *MULTIPLE)
    api.require(not names or names[0][1] == selected.pid, *CHANGED)
    api.require(devices() == connected, *CHANGED)
    return selected, (names[0][0] if names else None)


class _Result:
    """IPortableDeviceValues returned by SendCommand. The caller owns ptr."""
    def __init__(self, com, ptr):
        self.com, self.ptr = com, ptr

    def number(self, prop, default=None):
        key = c.byref(_Key(MTP, prop))
        if prop == TOTAL:
            # Some drivers expose the total as VT_UI4, others as VT_UI8.
            large = U64()
            try:
                _call(self.ptr, 14, key, c.byref(large))
                return large.value
            except _ComError:
                pass
        value = U32()
        try:
            _call(self.ptr, 10, key, c.byref(value))
            return value.value
        except _ComError:
            if default is None:
                raise
            return default

    def cookie(self):
        value = Ptr()
        try:
            _call(self.ptr, 8, c.byref(_Key(MTP, COOKIE)), c.byref(value))
            _validate(value, 'Missing MTP transfer context')
            return c.wstring_at(value)
        finally:
            if value:
                self.com.ole.CoTaskMemFree(value)

    def data(self):
        address, length = Ptr(), U32()
        try:
            _call(self.ptr, 30, c.byref(_Key(MTP, DATA)), c.byref(address), c.byref(length))
            _validate(address and 0 < length.value <= MAX_DATA, 'Invalid MTP buffer')
            return c.string_at(address, length.value)
        finally:
            if address:
                self.com.ole.CoTaskMemFree(address)


class _Wpd:
    """One COM apartment per synchronous transfer. All methods use the same thread."""
    def __init__(self, path, probe):
        self.com = _Com()
        self.port = None
        self.opened = False
        try:
            self.port = self.com.create(PORT)
            with self.com.object(VALUES) as meta:
                _call(meta, 7, c.byref(_Key(CLIENT, 2)), c.c_wchar_p('FilmShelf'))
                for pid, value in ((3, 1), (4, 4), (5, 0), (9, 0x80000000 if probe else 0xc0000000)):
                    _call(meta, 9, c.byref(_Key(CLIENT, pid)), U32(value))
                _call(self.port, 3, c.c_wchar_p(path), meta)
                self.opened = True
        except Exception:
            self.close()
            raise

    def close(self):
        try:
            if self.port:
                if self.opened:
                    try:
                        _call(self.port, 8)  # Close
                    except _ComError:
                        pass  # the camera was already removed
                _call(self.port, 2)
                self.port = None
        finally:
            self.com.close()

    @contextmanager
    def request(self, command, values):
        with self.com.object(VALUES) as props:
            _call(props, 27, c.byref(_Key(COMMON, 1001)), MTP)
            _call(props, 9, c.byref(_Key(COMMON, 1002)), U32(command))
            for key, value in values.items():
                k = c.byref(_Key(MTP, key))
                if key == COOKIE:
                    _call(props, 7, k, c.c_wchar_p(value))
                elif key == TOTAL:
                    _call(props, 13, k, U64(value))
                elif key == DATA:
                    _call(props, 29, k, c.create_string_buffer(value, len(value)), U32(len(value)))
                elif key == ARGUMENTS:
                    with self.com.object(PARAMS) as args:
                        for arg in value:
                            item = _Variant(vt=19, number=arg)  # VT_UI4
                            _call(args, 5, c.byref(item))
                        _call(props, 33, k, args)
                else:
                    _call(props, 9, k, U32(value))
            answer = Ptr()
            try:
                _call(self.port, 4, U32(0), props, c.byref(answer))
                status = c.c_int32()
                _call(answer, 20, c.byref(_Key(COMMON, 1003)), c.byref(status))
                _check(status.value)
                yield _Result(self.com, answer)
            finally:
                if answer:
                    _call(answer, 2)


class Transport:
    def __init__(self, port, probe=False):
        self.port, self.probe, self._broken = port, probe, False

    def command(self, code, params=()):
        _validate(code in (0x1001, 0x1008, 0x1009, 0x1015), 'Unexpected PTP read')
        _validate(not self.probe or code == 0x1001, 'Only identification is allowed')
        return self._exchange(code, params, None)

    def send(self, code, params, payload):
        _validate(not self.probe and code in (0x100c, 0x100d, 0x1016), 'Unexpected PTP write')
        _validate(0 < len(payload) <= MAX_DATA, 'Invalid write length')
        return self._exchange(code, params, payload)[0]

    def close(self):
        self.port.close()

    def _exchange(self, opcode, params, payload):
        _validate(not self._broken, 'Previous MTP operation failed')
        read = payload is None
        values = {OPCODE: opcode, ARGUMENTS: params}
        if not read:
            values[TOTAL] = len(payload)
        output = bytearray()
        try:
            with self.port.request(START_READ if read else START_WRITE, values) as start:
                status = start.number(RESPONSE, 0)
                if status and status != ptp.OK:
                    return status, b''
                cookie = start.cookie()
                _validate(cookie, 'Empty transfer context')
                length = start.number(TOTAL) if read else len(payload)
                _validate(0 <= length <= MAX_DATA, 'Invalid MTP size')
                chunk_size = min(start.number(OPTIMAL, 0) or 65536, 65536)
            pos = 0
            while pos < length:
                size = min(chunk_size, length - pos)
                block = bytes(size) if read else payload[pos:pos + size]
                fields = {COOKIE: cookie, REQUEST_READ if read else REQUEST_WRITE: size, DATA: block}
                with self.port.request(READ if read else WRITE, fields) as part:
                    actual = part.number(READ_COUNT if read else WRITE_COUNT)
                    # A write may already have taken effect. Never resend it.
                    _validate(0 < actual <= size and (read or actual == size), 'Invalid MTP count')
                    if read:
                        data = part.data()
                        _validate(actual <= len(data) <= size, 'Unexpected MTP read size')
                        output.extend(data[:actual])
                    pos += actual
            with self.port.request(END, {COOKIE: cookie}) as end:
                status = end.number(RESPONSE)
                _validate(0 < status <= 0xffff, 'Invalid camera status')
                return status, bytes(output)
        except Exception:
            # Close the OS session. Do not send another command, complete a
            # partial write or switch to a different transport after an error.
            self._broken = True
            raise


def _open(api, probe):
    try:
        device, path = _endpoint(api)
        if path:
            return Transport(_Wpd(path, probe), probe)
        # Only for a camera with an existing WinUSB-compatible binding.
        raw = api.single_device()
        api.require(raw.idProduct == device.pid, *CHANGED)
        if probe:
            return raw
        return ptp.connect()
    except ptp.NotConnected:
        raise
    except (OSError, ptp.PtpError) as exc:
        raise api.Failure(*DRIVER) from exc


def identify(api):
    connection = _open(api, probe=True)
    if isinstance(connection, Transport):
        try:
            with closing(connection):
                code, data = connection.command(0x1001)
                api.require(code == ptp.OK and data, *DRIVER)
                return data
        except (OSError, ptp.PtpError) as exc:
            raise api.Failure(*DRIVER) from exc
    try:
        return api.get_device_info(connection)
    finally:
        api.usb.util.dispose_resources(connection)


def connect(api):
    return _open(api, probe=False)

