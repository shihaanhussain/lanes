"""Mouse DPI for Logitech mice, spoken directly to the mouse with Logitech's HID++ 2.0 protocol, the same way
G HUB and Solaar do it. No G HUB, no driver: Windows' own HID calls (hid.dll, setupapi.dll) through ctypes.

Two HID++ features set DPI:
  0x2201 Adjustable DPI           getSensorDpi fn2, setSensorDpi fn3 (one DPI for both axes)
  0x2202 Extended adjustable DPI  getSensorDpiParameters fn5, setSensorDpiParameters fn6 (X and Y apart)
The mouse is reached through its LIGHTSPEED receiver (device index 1..6) or directly when wired (0xFF).

What is set here is the DPI the sensor uses now. G HUB, if it runs in software mode, may put its own DPI back
when its profile changes; with G HUB closed or in onboard-memory mode the DPI Lanes sets stays until the mouse
is switched off.

  py mousedpi.py            list Logitech mice and their DPI (read only)
  py mousedpi.py set 1600   set every found mouse to 1600 DPI
"""
import ctypes, struct, sys, threading, time
from ctypes import wintypes as W
import mouse_guard

LOGITECH = 0x046D
SHORT, LONG = 0x10, 0x11
SW = 0x0A  # our software id, so our answers are told apart from G HUB's
F_ROOT, F_NAME, F_DPI, F_XDPI = 0x0000, 0x0005, 0x2201, 0x2202
DPI_MIN, DPI_MAX = 50, 64000

_hid = ctypes.WinDLL("hid")
_setup = ctypes.WinDLL("setupapi")
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)


class GUID(ctypes.Structure):
    _fields_ = [("a", W.DWORD), ("b", W.WORD), ("c", W.WORD), ("d", ctypes.c_ubyte * 8)]


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("guid", GUID), ("flags", W.DWORD), ("reserved", ctypes.c_void_p)]


class HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Size", W.ULONG), ("VendorID", W.USHORT), ("ProductID", W.USHORT), ("Version", W.USHORT)]


class HIDP_CAPS(ctypes.Structure):
    _fields_ = [("Usage", W.USHORT), ("UsagePage", W.USHORT), ("InputReportByteLength", W.USHORT),
                ("OutputReportByteLength", W.USHORT), ("FeatureReportByteLength", W.USHORT),
                ("Reserved", W.USHORT * 17), ("rest", W.USHORT * 10)]


class OVERLAPPED(ctypes.Structure):
    _fields_ = [("Internal", ctypes.c_void_p), ("InternalHigh", ctypes.c_void_p), ("Offset", W.DWORD),
                ("OffsetHigh", W.DWORD), ("hEvent", W.HANDLE)]


_k32.CreateFileW.restype = W.HANDLE
_k32.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, ctypes.c_void_p, W.DWORD, W.DWORD, W.HANDLE]
_k32.CreateEventW.restype = W.HANDLE
_k32.CreateEventW.argtypes = [ctypes.c_void_p, W.BOOL, W.BOOL, W.LPCWSTR]
_k32.WriteFile.argtypes = [W.HANDLE, ctypes.c_void_p, W.DWORD, ctypes.POINTER(W.DWORD), ctypes.c_void_p]
_k32.ReadFile.argtypes = [W.HANDLE, ctypes.c_void_p, W.DWORD, ctypes.POINTER(W.DWORD), ctypes.c_void_p]
_k32.GetOverlappedResult.argtypes = [W.HANDLE, ctypes.c_void_p, ctypes.POINTER(W.DWORD), W.BOOL]
_k32.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]
_k32.CancelIo.argtypes = [W.HANDLE]
_k32.CloseHandle.argtypes = [W.HANDLE]
_k32.ResetEvent.argtypes = [W.HANDLE]
_setup.SetupDiGetClassDevsW.restype = W.HANDLE
_setup.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(GUID), W.LPCWSTR, W.HWND, W.DWORD]
_setup.SetupDiEnumDeviceInterfaces.argtypes = [W.HANDLE, ctypes.c_void_p, ctypes.POINTER(GUID), W.DWORD,
                                                ctypes.POINTER(SP_DEVICE_INTERFACE_DATA)]
_setup.SetupDiGetDeviceInterfaceDetailW.argtypes = [W.HANDLE, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
                                                     ctypes.c_void_p, W.DWORD, ctypes.POINTER(W.DWORD), ctypes.c_void_p]
_setup.SetupDiDestroyDeviceInfoList.argtypes = [W.HANDLE]
_hid.HidD_GetAttributes.argtypes = [W.HANDLE, ctypes.POINTER(HIDD_ATTRIBUTES)]
_hid.HidD_GetPreparsedData.argtypes = [W.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
_hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
_hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]

INVALID = W.HANDLE(-1).value
GENERIC_RW = 0x80000000 | 0x40000000
SHARE_RW = 0x1 | 0x2
OPEN_EXISTING, FILE_FLAG_OVERLAPPED = 3, 0x40000000


def _hid_paths():
    guid = GUID()
    _hid.HidD_GetHidGuid(ctypes.byref(guid))
    info = _setup.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, 0x2 | 0x10)  # PRESENT | DEVICEINTERFACE
    out = []
    try:
        i = 0
        while True:
            d = SP_DEVICE_INTERFACE_DATA(cbSize=ctypes.sizeof(SP_DEVICE_INTERFACE_DATA))
            if not _setup.SetupDiEnumDeviceInterfaces(info, None, ctypes.byref(guid), i, ctypes.byref(d)):
                break
            i += 1
            need = W.DWORD()
            _setup.SetupDiGetDeviceInterfaceDetailW(info, ctypes.byref(d), None, 0, ctypes.byref(need), None)
            if need.value < 6:
                continue
            buf = ctypes.create_string_buffer(need.value)
            struct.pack_into("I", buf, 0, 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6)  # cbSize of the detail
            if _setup.SetupDiGetDeviceInterfaceDetailW(info, ctypes.byref(d), buf, need, None, None):
                out.append(ctypes.wstring_at(ctypes.addressof(buf) + 4))
    finally:
        _setup.SetupDiDestroyDeviceInfoList(info)
    return out


class Channel:
    """One open HID++ long-report collection (usage page 0xFF00 or 0xFF43, 20-byte reports)."""

    def __init__(self, path):
        self.path = path
        self.h = _k32.CreateFileW(path, GENERIC_RW, SHARE_RW, None, OPEN_EXISTING, FILE_FLAG_OVERLAPPED, None)
        if self.h in (None, INVALID):
            raise OSError(ctypes.get_last_error(), "can't open " + path)
        self.ev = _k32.CreateEventW(None, True, False, None)

    def close(self):
        _k32.CloseHandle(self.ev)
        _k32.CloseHandle(self.h)

    def _io(self, fn, buf, timeout_ms):
        ov = OVERLAPPED(hEvent=self.ev)
        _k32.ResetEvent(self.ev)
        n = W.DWORD()
        fn(self.h, buf, len(buf), None, ctypes.byref(ov))
        if _k32.WaitForSingleObject(self.ev, timeout_ms) != 0:
            _k32.CancelIo(self.h)
            _k32.GetOverlappedResult(self.h, ctypes.byref(ov), ctypes.byref(n), True)
            return None
        _k32.GetOverlappedResult(self.h, ctypes.byref(ov), ctypes.byref(n), False)
        return buf.raw[:n.value]

    def request(self, dev, feat_index, fn, params=b"", timeout=1.0):
        """Send one HID++ 2.0 long request and wait for its answer. Returns the 16 answer bytes, or None."""
        msg = bytes([LONG, dev, feat_index, (fn << 4) | SW]) + bytes(params)
        msg = msg.ljust(20, b"\0")
        if self._io(_k32.WriteFile, ctypes.create_string_buffer(msg, 20), 1000) is None:
            return None
        end = time.time() + timeout
        while time.time() < end:
            r = self._io(_k32.ReadFile, ctypes.create_string_buffer(20), int(max(1, (end - time.time()) * 1000)))
            if not r or len(r) < 4 or r[1] != dev:
                continue
            if r[0] == LONG and r[2] == feat_index and r[3] == ((fn << 4) | SW):
                return r[4:20]
            if r[0] == LONG and r[2] == 0xFF and r[3] == feat_index and r[4] == ((fn << 4) | SW):
                return None  # HID++ 2.0 error for our request
            if r[0] == SHORT and r[2] == 0x8F:
                return None  # HID++ 1.0 error: no such device on the receiver
        return None


def _long_channels():
    for p in _hid_paths():
        if f"vid_{LOGITECH:04x}" not in p.lower():
            continue
        try:
            c = Channel(p)
        except OSError:
            continue
        caps, attrs, pre = HIDP_CAPS(), HIDD_ATTRIBUTES(Size=ctypes.sizeof(HIDD_ATTRIBUTES)), ctypes.c_void_p()
        ok = _hid.HidD_GetAttributes(c.h, ctypes.byref(attrs)) and _hid.HidD_GetPreparsedData(c.h, ctypes.byref(pre))
        if ok:
            _hid.HidP_GetCaps(pre, ctypes.byref(caps))
            _hid.HidD_FreePreparsedData(pre)
        # HID++ long reports: page 0xFF00 on older receivers, 0xFF43 (usage 0x0302) on newer LIGHTSPEED ones
        if ok and caps.UsagePage in (0xFF00, 0xFF43) and caps.OutputReportByteLength == 20:
            yield c, attrs.ProductID
        else:
            c.close()


class Mouse:
    def __init__(self, ch, pid, dev):
        self.ch, self.pid, self.dev = ch, pid, dev
        self.feat = {}

    def index(self, fid):
        if fid not in self.feat:
            r = self.ch.request(self.dev, 0, 0, struct.pack(">H", fid))
            self.feat[fid] = r[0] if r and r[0] else None
        return self.feat[fid]

    def name(self):
        i = self.index(F_NAME)
        if not i:
            return None
        r = self.ch.request(self.dev, i, 0)
        n = r[0] if r else 0
        s = b""
        while r and len(s) < n:
            r = self.ch.request(self.dev, i, 1, bytes([len(s)]))
            s += r[:n - len(s)] if r else b""
        return s.decode("utf-8", "replace") or None

    def get_dpi(self):
        """(x, y) DPI the sensor uses now, or None."""
        i = self.index(F_XDPI)
        if i:
            r = self.ch.request(self.dev, i, 5, b"\0")
            if r:
                x, y = struct.unpack(">H", r[1:3])[0], struct.unpack(">H", r[5:7])[0]
                return x, (y or x)
        i = self.index(F_DPI)
        if i:
            r = self.ch.request(self.dev, i, 2, b"\0")
            if r:
                d = struct.unpack(">H", r[1:3])[0]
                return d, d
        return None

    def set_dpi(self, x, y=None):
        """Set the sensor's DPI now. True if the mouse took it."""
        y = y or x
        if not (DPI_MIN <= x <= DPI_MAX and DPI_MIN <= y <= DPI_MAX):
            raise ValueError(f"DPI must be {DPI_MIN} to {DPI_MAX}")
        i = self.index(F_XDPI)
        if i:
            cur = self.ch.request(self.dev, i, 5, b"\0")
            if not cur or len(cur) < 10:
                return False
            lod = cur[9]
            mouse_guard.check()
            return self.ch.request(self.dev, i, 6, struct.pack(">BHHB", 0, x, y, lod)) is not None
        i = self.index(F_DPI)
        if i:
            mouse_guard.check()
            return self.ch.request(self.dev, i, 3, struct.pack(">BH", 0, x)) is not None
        return False


def mice():
    """Every Logitech mouse that answers with a DPI feature: list of Mouse (their channels stay open).
    Each slot is pinged first with a short wait, so empty receiver slots and headsets cost little."""
    found = []
    for ch, pid in _long_channels():
        keep = False
        for dev in (0xFF, 1, 2, 3, 4, 5, 6):
            if ch.request(dev, 0, 1, timeout=0.25) is None:  # root ping: nothing there, or not HID++ 2.0
                continue
            m = Mouse(ch, pid, dev)
            if m.index(F_XDPI) or m.index(F_DPI):
                found.append(m)
                keep = True
                if dev == 0xFF:
                    break
        if not keep:
            ch.close()
    return found


_LOCK = threading.Lock()
_FOUND = [0.0, None]  # [when looked, Mouse or None]


def _mouse(fresh=False):
    """The first DPI-capable Logitech mouse, looked for again at most every 60 s (or when it stops answering)."""
    if fresh or _FOUND[0] == 0.0 or (_FOUND[1] is None and time.monotonic() - _FOUND[0] > 60):
        if _FOUND[1]:
            _FOUND[1].ch.close()
        ms = mice()
        for channel in {extra.ch for extra in ms[1:] if extra.ch is not ms[0].ch}:
            channel.close()
        _FOUND[:] = [time.monotonic(), ms[0] if ms else None]
    return _FOUND[1]


def status():
    """{"found", "name", "dpi"} for the Mouse tab. Never raises."""
    with _LOCK:
        try:
            m = _mouse()
            dpi = m.get_dpi() if m else None
            if m and dpi is None:  # switched off or out of range: look again
                m = _mouse(fresh=True)
                dpi = m.get_dpi() if m else None
            if not m:
                return {"found": False, "name": None, "dpi": None}
            if not hasattr(m, "_name"):
                m._name = m.name()
            return {"found": dpi is not None, "name": m._name, "dpi": dpi[0] if dpi else None}
        except OSError:
            return {"found": False, "name": None, "dpi": None}


def set_dpi(dpi):
    """Set the mouse's DPI now. None, or what went wrong."""
    if type(dpi) not in (str, int):
        return "DPI must be a whole number."
    try:
        dpi = int(dpi)
    except (TypeError, ValueError):
        return "DPI must be a whole number."
    if not DPI_MIN <= dpi <= DPI_MAX:
        return f"DPI must be {DPI_MIN} to {DPI_MAX}."
    with _LOCK:
        try:
            mouse_guard.check()
            m = _mouse() or _mouse(fresh=True)
            # A lost acknowledgement can mean the write succeeded. Never replay
            # it on a different mouse discovered after the first one vanished.
            if not m:
                return "The mouse didn't answer. Is it switched on and its receiver plugged in?"
            m.set_dpi(dpi)
            if m.get_dpi() != (dpi, dpi):
                return "The mouse did not confirm both DPI values. Refresh and check other mouse apps."
            return None
        except (OSError, ValueError, struct.error, mouse_guard.Blocked) as e:
            return str(e)


if __name__ == "__main__":
    ms = mice()
    if not ms:
        print("No Logitech mouse with adjustable DPI answered.")
    for m in ms:
        print(f"pid={m.pid:04x} dev={m.dev:#x} name={m.name()!r} features={ {hex(k): v for k, v in m.feat.items()} } dpi={m.get_dpi()}")
        if len(sys.argv) == 3 and sys.argv[1] == "set":
            print("set:", m.set_dpi(int(sys.argv[2])), "now:", m.get_dpi())
