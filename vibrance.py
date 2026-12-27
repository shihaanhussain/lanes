"""Vibrance (colour saturation) for NVIDIA and AMD cards. Levels 0-63 = 50%-100%, as NVIDIA Control Panel shows them.

NVIDIA: digital vibrance through nvapi64.dll (what vibranceGUI does).
AMD: display saturation through the Radeon driver's atiadlxx.dll (ADL), 100 (normal) to 200 (max), mapped onto the
same 0-63 scale. Intel's driver offers no saturation setting to other programs, so Intel isn't supported.
"""
import ctypes

_ID = {"init": 0x0150E828, "enum": 0x9ABDD40D, "get": 0x4085DE45, "set": 0x172409B4, "name": 0x22A78B05}
MAX = 63


class DVCInfo(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("current", ctypes.c_uint32),
                ("min", ctypes.c_uint32), ("max", ctypes.c_uint32)]


_fn = {}


def _api():
    if not _fn:
        dll = ctypes.CDLL("nvapi64.dll")  # raises OSError on PCs without an NVIDIA driver
        q = dll.nvapi_QueryInterface
        q.restype, q.argtypes = ctypes.c_void_p, [ctypes.c_uint32]
        proto = {"init": ctypes.CFUNCTYPE(ctypes.c_int),
                 "enum": ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)),
                 "get": ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(DVCInfo)),
                 "set": ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int32),
                 "name": ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_char_p)}
        found = {}
        for k, i in _ID.items():
            ptr = q(i)
            if not ptr and k == "name":  # only used to tell screens apart; without it every screen is set
                continue
            if not ptr:
                raise OSError(f"NVIDIA driver lacks function {k}")
            found[k] = proto[k](ptr)
        if found["init"]() != 0:
            raise OSError("NVIDIA driver didn't initialise")
        _fn.update(found)
    return _fn


BACKEND = None  # "NVIDIA" or "AMD", whichever driver answered
NAMES = {}  # display handle -> Windows screen name (\\.\DISPLAY1), where the driver says


def displays():
    global BACKEND
    try:
        f = _api()
        BACKEND = "NVIDIA"
    except OSError as nv_err:
        try:
            out = _amd.displays()
        except OSError:
            raise OSError("No NVIDIA or AMD driver") from nv_err
        BACKEND = "AMD"
        return out
    out = []
    for i in range(16):
        h = ctypes.c_void_p()
        if f["enum"](i, ctypes.byref(h)) != 0:
            break
        out.append(h.value)
        if "name" in f and h.value not in NAMES:
            b = ctypes.create_string_buffer(64)
            if f["name"](h.value, b) == 0 and b.value:
                NAMES[h.value] = b.value.decode("ascii", "replace")
    if not out:  # an NVIDIA card with no screen on it: the screens may be on an AMD one
        try:
            out = _amd.displays()
            BACKEND = "AMD" if out else BACKEND
        except OSError:
            pass
    return out


def get(h):
    if isinstance(h, tuple):
        return _amd.get(h)
    info = DVCInfo(ctypes.sizeof(DVCInfo) | (1 << 16))
    if _api()["get"](h, 0, ctypes.byref(info)) != 0:
        raise OSError("couldn't read vibrance")
    return info.current


def _set(h, level):
    level = max(0, min(MAX, int(level)))
    if isinstance(h, tuple):
        _amd.set(h, level)
    elif _api()["set"](h, 0, level) != 0:
        raise OSError("couldn't set vibrance")


def set_all(level):
    """Set every display to level (0-63)."""
    set_screens(level, (), level)


def set_screens(level, only, rest):
    """level on the screens named in only (Windows screen names such as DISPLAY1), rest on the others. A display whose
    screen the driver doesn't name gets level, as set_all would."""
    only = {s.upper() for s in only}
    failed = None
    for h in displays():
        n = NAMES.get(h)
        try:
            _set(h, level if n is None or n.upper() in only else rest)
        except OSError as e:
            failed = e
    if failed:
        raise failed


def percent(level):
    return round(50 + level * 50 / MAX)


class _AMD:
    """Radeon display saturation via ADL2 (atiadlxx.dll). Only connected, mapped displays; each set once."""
    SATURATION, CONNECTED_MAPPED = 4, 0x3

    class Adapter(ctypes.Structure):
        _fields_ = [("iSize", ctypes.c_int), ("iAdapterIndex", ctypes.c_int), ("strUDID", ctypes.c_char * 256),
                    ("iBusNumber", ctypes.c_int), ("iDeviceNumber", ctypes.c_int), ("iFunctionNumber", ctypes.c_int),
                    ("iVendorID", ctypes.c_int), ("strAdapterName", ctypes.c_char * 256),
                    ("strDisplayName", ctypes.c_char * 256), ("iPresent", ctypes.c_int), ("iExist", ctypes.c_int),
                    ("strDriverPath", ctypes.c_char * 256), ("strDriverPathExt", ctypes.c_char * 256),
                    ("strPNPString", ctypes.c_char * 256), ("iOSDisplayIndex", ctypes.c_int)]

    class Display(ctypes.Structure):
        _fields_ = [("iLogical", ctypes.c_int), ("iPhysical", ctypes.c_int), ("iLogicalAdapter", ctypes.c_int),
                    ("iPhysicalAdapter", ctypes.c_int), ("iController", ctypes.c_int),
                    ("strDisplayName", ctypes.c_char * 256), ("strManufacturer", ctypes.c_char * 256),
                    ("iType", ctypes.c_int), ("iOutputType", ctypes.c_int), ("iConnector", ctypes.c_int),
                    ("iInfoMask", ctypes.c_int), ("iInfoValue", ctypes.c_int)]

    def __init__(self):
        self.dll, self.ctx, self._keep = None, ctypes.c_void_p(), []

    def _init(self):
        if self.dll is None:
            dll = ctypes.CDLL("atiadlxx.dll")  # raises OSError without a Radeon driver
            alloc = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_int)(lambda n: ctypes.windll.kernel32.GlobalAlloc(0x40, n))
            self._keep.append(alloc)  # the driver calls back into it: must outlive the context
            if dll.ADL2_Main_Control_Create(alloc, 1, ctypes.byref(self.ctx)) != 0:
                raise OSError("Radeon driver didn't initialise")
            self.dll = dll
        return self.dll

    def displays(self):
        dll, out, seen = self._init(), [], set()
        n = ctypes.c_int()
        dll.ADL2_Adapter_NumberOfAdapters_Get(self.ctx, ctypes.byref(n))
        if n.value <= 0:
            raise OSError("no Radeon adapter")
        infos = (self.Adapter * n.value)()
        dll.ADL2_Adapter_AdapterInfo_Get(self.ctx, infos, ctypes.sizeof(infos))
        for a in infos:
            active = ctypes.c_int()
            if dll.ADL2_Adapter_Active_Get(self.ctx, a.iAdapterIndex, ctypes.byref(active)) != 0 or not active.value:
                continue
            count, ptr = ctypes.c_int(), ctypes.POINTER(self.Display)()
            if dll.ADL2_Display_DisplayInfo_Get(self.ctx, a.iAdapterIndex, ctypes.byref(count), ctypes.byref(ptr), 0):
                continue
            for i in range(count.value):
                d = ptr[i]
                key = (d.iLogicalAdapter, d.iLogical)
                if d.iInfoValue & self.CONNECTED_MAPPED == self.CONNECTED_MAPPED and key not in seen:
                    seen.add(key)
                    out.append((a.iAdapterIndex, d.iLogical))
                    if a.strDisplayName:
                        NAMES[(a.iAdapterIndex, d.iLogical)] = a.strDisplayName.decode("ascii", "replace")
        if not out:
            raise OSError("no Radeon display")
        return out

    def get(self, h):
        cur, dflt, lo, hi, step = (ctypes.c_int() for _ in range(5))
        if self._init().ADL2_Display_Color_Get(self.ctx, h[0], h[1], self.SATURATION, ctypes.byref(cur), ctypes.byref(dflt),
                                               ctypes.byref(lo), ctypes.byref(hi), ctypes.byref(step)):
            raise OSError("couldn't read saturation")
        return round(max(0, cur.value - 100) * MAX / 100)

    def set(self, h, level):
        if self._init().ADL2_Display_Color_Set(self.ctx, h[0], h[1], self.SATURATION, 100 + round(level * 100 / MAX)):
            raise OSError("couldn't set saturation")


_amd = _AMD()
