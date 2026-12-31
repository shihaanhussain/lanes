"""Monitors: every screen connected to the PC (external monitors, a laptop's built-in screen, a TV), set the way
a TV's picture menu sets itself, from one place.

Two layers work together:
- On the monitor: the settings behind its own buttons (brightness, contrast, colour preset, picture mode), set
  over DDC/CI, the standard line every monitor cable carries, through Windows' Monitor Configuration API
  (dxva2.dll). Only monitors that answer get these. A laptop's built-in screen has no DDC/CI: its brightness goes
  through Windows' WMI brightness setting instead.
- Picture: a colour curve Windows applies to everything one screen shows (SetDeviceGammaRamp, the documented call
  f.lux and games' brightness sliders use). It works on every screen, whether it answers DDC/CI or not: warmth,
  gamma, shadow detail, punch, dimming and tint. It changes only the colours sent to the screen; it never
  touches a game or another program.

Rules:
- Only the standard controls named in FEATURES and CHOICES are ever written over DDC/CI. Maker-specific codes,
  factory resets (04, 05, 08), power (D6) and input switching (60) are never written: a wrong value there can
  blank the screen or wipe the monitor's settings.
- Before Lanes first changes a control it saves the value the monitor had (store key mon_before), and before it
  first changes a screen's colour curve it saves the curve it had (mon_ramp_before), so "Put back" works even
  after a crash. Quitting Lanes puts every screen's colour curve back; the next start puts the user's picture
  back on.
- Lanes re-applies its picture only when Windows has reset the screen to plain colours (a display change, sleep).
  If a game or another program sets its own curve, Lanes leaves it alone.

`py monitors.py` prints what the connected screens report (read-only)."""
import contextlib, ctypes, hashlib, math, re, subprocess, threading, time
from ctypes import wintypes as w

import store

NOWIN = 0x08000000
LOCK = threading.RLock()
BACKEND = None  # tests put a function here that returns stand-in displays

# key -> VCP code. Sliders.
FEATURES = {"brightness": 0x10, "contrast": 0x12, "sharpness": 0x87, "saturation": 0x8A,
            "red": 0x16, "green": 0x18, "blue": 0x1A, "volume": 0x62}
# key -> (VCP code, {value: name}). Pick-one controls; only the values a monitor lists are offered.
PRESETS = {0x01: "sRGB", 0x02: "Native", 0x03: "4000K", 0x04: "5000K", 0x05: "6500K", 0x06: "7500K", 0x07: "8200K",
           0x08: "9300K", 0x09: "10000K", 0x0A: "11500K", 0x0B: "Custom 1", 0x0C: "Custom 2", 0x0D: "Custom 3"}
MODES = {0x00: "Standard", 0x01: "Productivity", 0x02: "Mixed", 0x03: "Movie", 0x04: "User", 0x05: "Games",
         0x06: "Sports", 0x07: "Professional", 0x08: "Standard, medium power", 0x09: "Standard, low power",
         0x0A: "Demo"}
CHOICES = {"preset": (0x14, PRESETS), "mode": (0xDC, MODES)}
USER_PRESETS = (0x0B, 0x0C, 0x0D)
ORDER = ("mode", "preset", "brightness", "contrast", "sharpness", "saturation", "red", "green", "blue", "volume")

# Stored alongside per-monitor looks. Real monitor IDs are uppercase.
PROFILE_GROUP = "screen_profiles"
PROFILE_CONTROLS = ("brightness", "contrast", "sharpness", "saturation")
MAX_PROFILES, MAX_PROFILE_SCREENS, MAX_PROFILE_NAME = 20, 16, 24

# Picture layer: key -> (neutral, lowest, highest). warmth in kelvin, gamma as a TV states it (2.2 is a PC's
# normal), shadows and punch and dim in percent, red/green/blue as percent of full.
LAYER = {"warmth": (6500, 2700, 10000), "gamma": (2.2, 1.8, 2.6), "shadows": (0, 0, 100), "punch": (0, -40, 40),
         "dim": (0, 0, 50), "red": (100, 40, 100), "green": (100, 40, 100), "blue": (100, 40, 100)}
# TV-style modes. brightness is percent of the monitor's own range (or, on a screen without DDC/CI, turned into
# dimming); preset and mode are wishes in order of preference, and a monitor that has none of them keeps what
# it had. The monitor is set to a plain 6500K base where it can be, so the picture layer gives the same look on
# every screen.
LOOKS = {
    "Standard": {"brightness": 70, "preset": [0x05, 0x02], "mode": [0x00], "layer": {}},
    "Vivid": {"brightness": 90, "preset": [0x05, 0x02], "mode": [0x00], "layer": {"punch": 18, "warmth": 7200, "gamma": 2.1}},
    "Cinema": {"brightness": 40, "preset": [0x05, 0x02], "mode": [0x03, 0x00], "layer": {"warmth": 6200, "gamma": 2.4, "punch": 6}},
    "Filmmaker": {"brightness": 45, "preset": [0x01, 0x05], "mode": [0x07, 0x00], "layer": {"gamma": 2.4}},
    "Game": {"brightness": 85, "preset": [0x05, 0x02], "mode": [0x05, 0x00], "layer": {"shadows": 35, "punch": 8}},
    "Sports": {"brightness": 90, "preset": [0x05, 0x02], "mode": [0x06, 0x00], "layer": {"punch": 14, "warmth": 7000}},
    "Reader": {"brightness": 50, "preset": [0x05, 0x02], "mode": [0x00], "layer": {"warmth": 5000, "punch": -8}},
    "Night": {"brightness": 25, "preset": [0x05, 0x02], "mode": [0x00], "layer": {"warmth": 3400}},
}
# The three-letter maker code in every monitor's EDID (PNP ids).
MAKERS = {"DEL": "Dell", "SAM": "Samsung", "SEC": "Samsung", "GSM": "LG", "LGD": "LG Display", "ACI": "Asus",
          "AUS": "Asus", "AOC": "AOC", "BNQ": "BenQ", "ACR": "Acer", "HWP": "HP", "HPN": "HP", "LEN": "Lenovo",
          "MSI": "MSI", "PHL": "Philips", "VSC": "ViewSonic", "GBT": "Gigabyte", "SNY": "Sony", "BOE": "BOE",
          "AUO": "AU Optronics", "SHP": "Sharp", "CMN": "Innolux", "IVO": "InfoVision", "SDC": "Samsung Display",
          "APP": "Apple", "HSD": "HannStar", "NEC": "NEC", "EIZ": "EIZO", "XMI": "Xiaomi", "HKC": "HKC", "KTC": "KTC",
          "MEI": "Panasonic", "TCL": "TCL", "HIS": "Hisense", "VIZ": "Vizio", "TOS": "Toshiba", "PNP": "",
          "RTK": "", "MZI": "Microsoft", "MS_": "Microsoft", "SAN": "Sanyo", "CPT": "Chunghwa", "NCP": "Najing CEC",
          "TMX": "Tianma", "CSO": "CSOT", "CSW": "CSOT", "SKG": "Skyworth", "XEC": "Xiaomi", "ONN": "onn",
          "INL": "InnoLux", "PKB": "Pixio", "MON": "Monoprice", "GWD": "Arzopa", "HYO": "Hyundai"}
CONN = {0: "VGA", 4: "DVI", 5: "HDMI", 6: "Built-in", 10: "DisplayPort", 11: "Built-in", 12: "UDI", 13: "Built-in",
        15: "Wireless", 16: "USB or dock", 17: "Virtual", 0x80000000: "Built-in"}
INTERNAL = (6, 11, 13, 0x80000000)
_STRENGTH = {}  # monitor id -> how much of its picture Windows accepted (1.0 = all of it)


def parse_caps(s):
    """A monitor's capabilities string -> {VCP code: [listed values]}. [] for a control with a free range."""
    i = (s or "").find("vcp(")
    if i < 0:
        return {}
    depth, j = 1, i + 4
    while j < len(s) and depth:
        depth += {"(": 1, ")": -1}.get(s[j], 0)
        j += 1
    out = {}
    for m in re.finditer(r"([0-9A-Fa-f]{2})\s*(?:\(([^()]*)\))?", s[i + 4:j - 1]):
        out[int(m.group(1), 16)] = [int(v, 16) for v in re.findall(r"[0-9A-Fa-f]{2}", m.group(2) or "")]
    return out


def parse_edid(b):
    """(id, name) from a monitor's EDID block. The id is maker + product + serial: the same monitor keeps it on
    any PC and any port."""
    if not b or len(b) < 128 or bytes(b[:8]) != b"\x00\xff\xff\xff\xff\xff\xff\x00":
        return None, None
    v = (b[8] << 8) | b[9]
    maker = "".join(chr(64 + ((v >> s) & 31)) for s in (10, 5, 0))
    ident = f"{maker}{b[10] | (b[11] << 8):04X}-{int.from_bytes(bytes(b[12:16]), 'little'):08X}"
    name = None
    for o in (54, 72, 90, 108):
        if bytes(b[o:o + 3]) == b"\x00\x00\x00" and b[o + 3] == 0xFC:
            name = bytes(b[o + 5:o + 18]).decode("ascii", "replace").split("\n")[0].strip()
    return ident, name


# ---- the picture layer: pure maths --------------------------------------------------------------------------
def _num(v, d):
    try:
        v = float(v)
        return d if math.isnan(v) else v
    except (TypeError, ValueError):
        return d


def clean_layer(p):
    """Every picture setting, inside its range; missing or broken ones at neutral."""
    p = p if isinstance(p, dict) else {}
    return {k: min(hi, max(lo, _num(p.get(k), d))) for k, (d, lo, hi) in LAYER.items()}


def is_neutral(p):
    c = clean_layer(p)
    return all(abs(c[k] - d) < 1e-6 for k, (d, _, _) in LAYER.items())


def kelvin(k):
    """Red, green, blue strength of white light at k kelvin, with 6500K as plain white (1, 1, 1)."""
    def raw(k):
        t = k / 100
        r = 255 if t <= 66 else 329.698727446 * (t - 60) ** -0.1332047592
        g = 99.4708025861 * math.log(t) - 161.1195681661 if t <= 66 else 288.1221695283 * (t - 60) ** -0.0755148492
        b = 255 if t >= 66 else 0 if t <= 19 else 138.5177312231 * math.log(t - 10) - 305.0447927307
        return [min(255.0, max(0.0, x)) for x in (r, g, b)]
    base, now = raw(6500), raw(k)
    rgb = [n / b for n, b in zip(now, base)]
    top = max(rgb)
    return [x / top for x in rgb]


def build_ramp(p, strength=1.0):
    """The 3 x 256 colour curve for these settings, as Windows takes it (768 numbers, 0-65535). strength 0..1
    blends toward plain colours."""
    p = clean_layer(p)
    tint = [k * p[c] / 100 for k, c in zip(kelvin(p["warmth"]), ("red", "green", "blue"))]
    s, c, dim = p["shadows"] / 200, p["punch"] / 100, 1 - p["dim"] / 100
    out = []
    for gain in tint:
        last = 0
        for i in range(256):
            x = i / 255
            y = x ** (p["gamma"] / 2.2)
            y = y + s * 4 * y * (1 - y) ** 3              # lifts dark detail, leaves black and white where they are
            y = y + c * 2 * y * (1 - y) * (2 * y - 1)     # an S-curve: more punch, or softer for c < 0
            y = y * dim * gain
            y = x + (y - x) * strength
            v = int(round(min(1.0, max(0.0, y)) * 65535))
            last = max(last, v)                            # never goes down: Windows refuses a curve that does
            out.append(last)
    return out


IDENTITY = [min(65535, i * 257) for _ in range(3) for i in range(256)]


def _close(a, b, tol=600):
    return bool(a) and bool(b) and len(a) == len(b) == 768 and max(abs(x - y) for x, y in zip(a, b)) <= tol


def _compose(ramp, base):
    """Our curve on top of the one the screen already had (a calibration loaded by Windows or a colour tool), so
    a calibrated screen stays calibrated underneath."""
    if not isinstance(base, list) or len(base) != 768 or _close(base, IDENTITY, 300):
        return ramp
    out = []
    for c in range(3):
        b = base[c * 256:(c + 1) * 256]
        for i in range(256):
            y = ramp[c * 256 + i] / 65535 * 255
            j = min(255, int(y))
            k = min(255, j + 1)
            out.append(int(round(b[j] + (b[k] - b[j]) * (y - j))))
    return out


# ---- Windows -------------------------------------------------------------------------------------------------
class _Phys(ctypes.Structure):
    _fields_ = [("h", w.HANDLE), ("desc", w.WCHAR * 128)]


class _DD(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("DeviceName", w.WCHAR * 32), ("DeviceString", w.WCHAR * 128),
                ("StateFlags", w.DWORD), ("DeviceID", w.WCHAR * 128), ("DeviceKey", w.WCHAR * 128)]


class _MI(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT), ("dwFlags", w.DWORD),
                ("szDevice", w.WCHAR * 32)]


class _LUID(ctypes.Structure):
    _fields_ = [("lo", w.DWORD), ("hi", ctypes.c_long)]


class _PathSrc(ctypes.Structure):
    _fields_ = [("adapter", _LUID), ("id", ctypes.c_uint32), ("mode", ctypes.c_uint32), ("status", ctypes.c_uint32)]


class _PathTgt(ctypes.Structure):
    _fields_ = [("adapter", _LUID), ("id", ctypes.c_uint32), ("mode", ctypes.c_uint32), ("tech", ctypes.c_uint32),
                ("rot", ctypes.c_uint32), ("scale", ctypes.c_uint32), ("rn", ctypes.c_uint32), ("rd", ctypes.c_uint32),
                ("scan", ctypes.c_uint32), ("avail", w.BOOL), ("status", ctypes.c_uint32)]


class _Path(ctypes.Structure):
    _fields_ = [("src", _PathSrc), ("tgt", _PathTgt), ("flags", ctypes.c_uint32)]


class _Mode(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("id", ctypes.c_uint32), ("adapter", _LUID), ("data", ctypes.c_uint64 * 6)]


class _Hdr(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("size", ctypes.c_uint32), ("adapter", _LUID), ("id", ctypes.c_uint32)]


class _TgtName(ctypes.Structure):
    _fields_ = [("h", _Hdr), ("flags", ctypes.c_uint32), ("tech", ctypes.c_uint32), ("mfg", ctypes.c_uint16),
                ("prod", ctypes.c_uint16), ("conn", ctypes.c_uint32), ("friendly", ctypes.c_wchar * 64),
                ("path", ctypes.c_wchar * 128)]


class _SrcName(ctypes.Structure):
    _fields_ = [("h", _Hdr), ("gdi", ctypes.c_wchar * 32)]


class _Color(ctypes.Structure):
    _fields_ = [("h", _Hdr), ("value", ctypes.c_uint32), ("enc", ctypes.c_uint32), ("bits", ctypes.c_uint32)]


def _display_config():
    """{monitor device path, lower case: {gdi, tech, friendly, hdr}} for every screen Windows is showing on, from
    Windows' own display list: built-in screens and monitors that don't answer DDC/CI are in it too."""
    u = ctypes.windll.user32
    n_p, n_m = ctypes.c_uint32(), ctypes.c_uint32()
    paths = None
    for _ in range(3):
        if u.GetDisplayConfigBufferSizes(2, ctypes.byref(n_p), ctypes.byref(n_m)):  # 2: active screens only
            return {}
        paths, modes = (_Path * max(1, n_p.value))(), (_Mode * max(1, n_m.value))()
        r = u.QueryDisplayConfig(2, ctypes.byref(n_p), paths, ctypes.byref(n_m), modes, None)
        if r == 0:
            break
        if r != 122:  # ERROR_INSUFFICIENT_BUFFER: a screen was added in between, ask again
            return {}
    else:
        return {}
    out = {}
    for p in paths[:n_p.value]:
        t = _TgtName()
        t.h.type, t.h.size, t.h.adapter, t.h.id = 2, ctypes.sizeof(t), p.tgt.adapter, p.tgt.id
        if u.DisplayConfigGetDeviceInfo(ctypes.byref(t)) or not t.path:
            continue
        s = _SrcName()
        s.h.type, s.h.size, s.h.adapter, s.h.id = 1, ctypes.sizeof(s), p.src.adapter, p.src.id
        gdi = s.gdi if not u.DisplayConfigGetDeviceInfo(ctypes.byref(s)) else ""
        c = _Color()
        c.h.type, c.h.size, c.h.adapter, c.h.id = 9, ctypes.sizeof(c), p.tgt.adapter, p.tgt.id
        hdr = None if u.DisplayConfigGetDeviceInfo(ctypes.byref(c)) else (bool(c.value & 1), bool(c.value & 2))
        out[t.path.lower()] = {"gdi": gdi, "tech": t.tech if t.tech else p.tgt.tech, "friendly": t.friendly,
                               "hdr": hdr}
    return out


_WMI = [0.0, {}]


def _wmi_brightness(fresh=False):
    """{instance name, lower case: brightness percent} for built-in screens. Empty on a desktop PC."""
    if not fresh and time.monotonic() - _WMI[0] < 30:
        return _WMI[1]
    out = {}
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightness -ErrorAction "
                            "SilentlyContinue | ForEach-Object { $_.InstanceName + '|' + $_.CurrentBrightness }"],
                           capture_output=True, text=True, timeout=20, creationflags=NOWIN)
        for line in r.stdout.splitlines():
            name, _, v = line.strip().rpartition("|")
            if name and v.isdigit():
                out[name.lower()] = int(v)
    except (OSError, subprocess.SubprocessError):
        pass
    _WMI[:] = [time.monotonic(), out]
    return out


class _WinDisplay:
    def __init__(self, handle, desc, inst, edid, primary, size, gdi="", tech=None, friendly="", hdr=None):
        # a physical monitor handle can be 0 (Windows numbers them from 0); None means DDC/CI can't be reached
        self.phys = handle is not None
        self.h, self.inst, self.primary, self.size, self.gdi, self.hdr = handle or 0, inst, primary, size, gdi, hdr
        ident, ename = parse_edid(edid)
        code = (ident or (inst.split("\\")[1] if inst.count("\\") >= 2 else ""))[:3].upper()
        self.maker = MAKERS.get(code, code)
        self.internal = tech in INTERNAL
        self.conn = CONN.get(tech, "")
        self.id = ident or (inst or friendly or desc or gdi or "display").upper()
        # Keep the original undo key before enumeration adds an order-dependent suffix.
        self.profile_base_id = self.id
        self.profile_identity = (f"{ident or ''}|{inst.upper()}" if inst else
                                 ident if ident and not ident.endswith("-00000000") else "")
        self.model = ename or friendly or ""
        plain = desc if desc and "generic" not in desc.lower() else ""
        self.name = "Built-in display" if self.internal else (ename or friendly or plain or "Monitor")
        self.wmi = None  # the WMI instance name when this is a built-in screen

    def caps(self):
        if not self.phys:
            return ""
        d, n = ctypes.windll.dxva2, w.DWORD()
        for _ in range(2):  # monitors often miss the first request
            if d.GetCapabilitiesStringLength(self.h, ctypes.byref(n)) and n.value:
                buf = ctypes.create_string_buffer(n.value)
                if d.CapabilitiesRequestAndCapabilitiesReply(self.h, buf, n.value):
                    return buf.value.decode("ascii", "replace")
            time.sleep(0.1)
        return ""

    def get(self, code):
        if self.wmi:
            v = _wmi_brightness().get(self.wmi) if code == 0x10 else None
            return None if v is None else (v, 100)
        if not self.phys:
            return None
        cur, mx = w.DWORD(), w.DWORD()
        for _ in range(2):
            if ctypes.windll.dxva2.GetVCPFeatureAndVCPFeatureReply(self.h, code, None, ctypes.byref(cur), ctypes.byref(mx)):
                return cur.value, mx.value
            time.sleep(0.05)
        return None

    def set(self, code, value):
        if self.wmi:
            if code != 0x10:
                return False
            name = self.wmi.replace("'", "''")
            r = subprocess.run(["powershell", "-NoProfile", "-Command",
                                "Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightnessMethods | "
                                f"Where-Object {{ $_.InstanceName -eq '{name}' }} | Invoke-CimMethod -MethodName "
                                f"WmiSetBrightness -Arguments @{{Timeout=[uint32]1;Brightness=[byte]{int(value)}}}"],
                               capture_output=True, timeout=20, creationflags=NOWIN)
            _WMI[0] = 0.0
            return r.returncode == 0
        if not self.phys:
            return False
        ok = bool(ctypes.windll.dxva2.SetVCPFeature(self.h, code, int(value)))
        time.sleep(0.06)  # the DDC/CI rules: leave a monitor 50 ms after a change
        return ok

    def _dc(self):
        g = ctypes.windll.gdi32
        g.CreateDCW.argtypes, g.CreateDCW.restype = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_void_p], ctypes.c_void_p
        g.DeleteDC.argtypes = [ctypes.c_void_p]
        g.GetDeviceGammaRamp.argtypes = g.SetDeviceGammaRamp.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        return g.CreateDCW(self.gdi, self.gdi, None, None) if self.gdi else None

    def ramp_get(self):
        hdc = self._dc()
        if not hdc:
            return None
        try:
            buf = (ctypes.c_ushort * 768)()
            return list(buf) if ctypes.windll.gdi32.GetDeviceGammaRamp(hdc, buf) else None
        finally:
            ctypes.windll.gdi32.DeleteDC(hdc)

    def ramp_set(self, ramp):
        hdc = self._dc()
        if not hdc:
            return False
        try:
            return bool(ctypes.windll.gdi32.SetDeviceGammaRamp(hdc, (ctypes.c_ushort * 768)(*ramp)))
        finally:
            ctypes.windll.gdi32.DeleteDC(hdc)


def _edid(interface):
    """The EDID Windows keeps for a monitor, from its device interface path
    (\\\\?\\DISPLAY#DELA0F1#5&abc&0&UID4353#{...}). (registry instance, bytes or None)."""
    import winreg
    parts = interface.split("#")
    if len(parts) < 3:
        return "", None
    inst = f"DISPLAY\\{parts[1]}\\{parts[2]}"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            rf"SYSTEM\CurrentControlSet\Enum\{inst}\Device Parameters") as k:
            return inst, winreg.QueryValueEx(k, "EDID")[0]
    except OSError:
        return inst, None


def _win_displays():
    u, d = ctypes.windll.user32, ctypes.windll.dxva2
    V = ctypes.c_void_p
    d.GetVCPFeatureAndVCPFeatureReply.argtypes = [w.HANDLE, w.BYTE, V, ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD)]
    d.SetVCPFeature.argtypes = [w.HANDLE, w.BYTE, w.DWORD]
    d.GetCapabilitiesStringLength.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
    d.CapabilitiesRequestAndCapabilitiesReply.argtypes = [w.HANDLE, ctypes.c_char_p, w.DWORD]
    d.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [w.HMONITOR, ctypes.POINTER(w.DWORD)]
    d.GetPhysicalMonitorsFromHMONITOR.argtypes = [w.HMONITOR, w.DWORD, V]
    d.DestroyPhysicalMonitor.argtypes = [w.HANDLE]
    u.GetMonitorInfoW.argtypes = [w.HMONITOR, V]
    try:
        cfg = _display_config()
    except Exception:
        cfg = {}
    hmons = []
    proc = ctypes.WINFUNCTYPE(w.BOOL, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)
    u.EnumDisplayMonitors(None, None, proc(lambda h, dc, r, l: hmons.append(h) or True), 0)
    out, seen = [], set()
    for hm in hmons:
        mi = _MI()
        mi.cbSize = ctypes.sizeof(mi)
        u.GetMonitorInfoW(hm, ctypes.byref(mi))
        size = (mi.rcMonitor.right - mi.rcMonitor.left, mi.rcMonitor.bottom - mi.rcMonitor.top)
        kids, i = [], 0
        while True:
            dd = _DD()
            dd.cb = ctypes.sizeof(dd)
            if not u.EnumDisplayDevicesW(mi.szDevice, i, ctypes.byref(dd), 1):  # 1: give the interface path
                break
            if dd.StateFlags & 1:  # active
                kids.append(dd.DeviceID)
            i += 1
        handles, n = [], w.DWORD()
        if d.GetNumberOfPhysicalMonitorsFromHMONITOR(hm, ctypes.byref(n)) and n.value:
            arr = (_Phys * n.value)()
            if d.GetPhysicalMonitorsFromHMONITOR(hm, n.value, arr):
                handles = [(p.h or 0, p.desc) for p in arr]
        for k in range(max(len(kids), len(handles), 1 if hm else 0)):
            path = kids[k] if k < len(kids) else ""
            h, desc = handles[k] if k < len(handles) else (None, "")
            c = cfg.get(path.lower(), {})
            seen.add(path.lower())
            inst, edid = _edid(path) if path else ("", None)
            out.append(_WinDisplay(h, desc, inst, edid, bool(mi.dwFlags & 1), size, gdi=mi.szDevice,
                                   tech=c.get("tech"), friendly=c.get("friendly", ""), hdr=c.get("hdr")))
    for path, c in cfg.items():  # in Windows' list but not reached above
        if path not in seen and c.get("gdi"):
            inst, edid = _edid(path)
            out.append(_WinDisplay(None, "", inst, edid, False, (0, 0), gdi=c["gdi"], tech=c.get("tech"),
                                   friendly=c.get("friendly", ""), hdr=c.get("hdr")))
    ids = {}
    for m in out:  # two identical monitors without serial numbers: keep them apart
        ids[m.id] = ids.get(m.id, 0) + 1
        if ids[m.id] > 1:
            m.id = f"{m.id}@{m.gdi.strip(chr(92) + '.')}"
    return out


@contextlib.contextmanager
def _open():
    """The connected displays, one user at a time; Windows' handles are given back afterwards."""
    with LOCK:
        shown = (BACKEND or _win_displays)()
        try:
            yield shown
        finally:
            for m in shown:
                if getattr(m, "phys", False) and not BACKEND:
                    ctypes.windll.dxva2.DestroyPhysicalMonitor(m.h)


# ---- reading -------------------------------------------------------------------------------------------------
def _caps(m):
    """{code: [values]} this monitor supports. Remembered per monitor: asking takes a second or two."""
    known = store.get("mon_caps") or {}
    if isinstance(known.get(m.id), str) and known[m.id]:
        return parse_caps(known[m.id])
    s = m.caps()
    if parse_caps(s):
        store.put("mon_caps", {**known, m.id: s})
    return parse_caps(s)


def _info(m):
    caps = _caps(m)
    first = m.get(0x10)
    if not caps and first is None and not getattr(m, "wmi", None):  # a built-in screen?
        inst = (getattr(m, "inst", "") or "").lower()
        hit = next((k for k in _wmi_brightness() if inst and k.startswith(inst)), None)
        if hit:
            m.wmi = hit
            first = m.get(0x10)
    hdr = getattr(m, "hdr", None)
    ramp = m.ramp_get()
    lay = (store.get("mon_layer") or {}).get(m.id)
    out = {"id": m.id, "name": m.name, "maker": getattr(m, "maker", ""), "model": getattr(m, "model", ""),
           "conn": getattr(m, "conn", ""), "primary": bool(getattr(m, "primary", False)),
           "size": list(getattr(m, "size", (0, 0))), "internal": bool(getattr(m, "internal", False) or getattr(m, "wmi", None)),
           "hdr": bool(hdr and hdr[1]), "controls": {}, "choices": {}, "ok": True, "why": "",
           "layer": {"ok": ramp is not None, "v": clean_layer(lay), "on": bool(lay),
                     "strength": _STRENGTH.get(m.id, 1.0)}}
    if first is None and not caps:
        out.update(ok=False, why="no_ddc")
        return out
    for key, code in FEATURES.items():
        if caps and code not in caps:
            continue
        r = first if code == 0x10 else m.get(code)
        if r and r[1] > 0:
            out["controls"][key] = {"v": min(r[0], r[1]), "max": r[1]}
    for key, (code, names) in CHOICES.items():
        opts = [v for v in caps.get(code, []) if v in names]
        r = m.get(code) if len(opts) > 1 else None
        if r:
            out["choices"][key] = {"v": r[0] & 0xFF, "options": [{"v": v, "name": names[v]} for v in opts]}
    if not out["controls"] and not out["choices"]:
        out.update(ok=False, why="no_ddc")
    return out


def _decorate(info):
    before = (store.get("mon_before") or {}).get(info["id"]) or {}
    info["changed"] = bool(before) or info["layer"]["on"] or info["id"] in (store.get("mon_ramp_before") or {})
    info["looks"] = looks(info) if info["ok"] or info["layer"]["ok"] else []
    info["look"] = (store.get("mon_look_on") or {}).get(info["id"])
    return info


def list_monitors():
    """Every connected screen with what it lets the PC set, and its looks."""
    with _open() as shown:
        return [_decorate(_info(m)) for m in shown]


def forget_caps():
    """Ask every monitor again what it supports (after DDC/CI was switched on in a monitor's own menu)."""
    store.put("mon_caps", {})
    _WMI[0] = 0.0


# ---- changing: on the monitor --------------------------------------------------------------------------------
def _remember(mid, key, value):
    """The value a control had before Lanes first changed it, on disk before the change is made."""
    rec = store.get("mon_before") or {}
    mine = rec.get(mid) or {}
    if key not in mine:
        store.put("mon_before", {**rec, mid: {**mine, key: value}})


def _write(m, info, key, value):
    """Set one control if this monitor has it and the value is one it accepts. The new reading, or None."""
    try:
        value = int(value)
    except (TypeError, ValueError):
        return None
    if key in FEATURES and key in info["controls"]:
        c = info["controls"][key]
        value, code, was = max(0, min(c["max"], value)), FEATURES[key], c["v"]
    elif key in CHOICES and key in info["choices"]:
        c = info["choices"][key]
        if value not in [o["v"] for o in c["options"]]:
            return None
        code, was = CHOICES[key][0], c["v"]
    else:
        return None
    _remember(m.id, key, was)
    if not m.set(code, value):
        return None
    r = m.get(code)
    now = value if r is None else (r[0] & 0xFF if key in CHOICES else r[0])
    c["v"] = now
    return now


def _find(shown, mid):
    return next((m for m in shown if m.id == mid), None)


def _look_off(mid):
    on = store.get("mon_look_on") or {}
    if mid in on:
        on.pop(mid)
        store.put("mon_look_on", on)


def set_value(mid, key, value):
    """One slider or pick from the page. {"ok", "v", "also": {other controls that changed with it}}."""
    with _open() as shown:
        m = _find(shown, mid)
        if not m or key not in FEATURES and key not in CHOICES:
            return {"ok": False}
        info, also = _info(m), {}
        if not info["ok"]:
            return {"ok": False}
        p = info["choices"].get("preset")
        if key in ("red", "green", "blue") and p and p["v"] not in USER_PRESETS:
            # a monitor only takes its own colour mix in a custom slot: switch to the first one it has
            slot = next((o["v"] for o in p["options"] if o["v"] in USER_PRESETS), None)
            if slot is not None and _write(m, info, "preset", slot) is not None:
                also["preset"] = slot
        v = _write(m, info, key, value)
        if v is None:
            return {"ok": False}
        if key in ("preset", "mode") or also:  # the monitor swaps its other settings along with these
            time.sleep(0.25)
            fresh = _info(m)
            also = {k: c["v"] for k, c in {**fresh["controls"], **fresh["choices"]}.items() if k != key}
        _look_off(mid)
        return {"ok": True, "v": v, "also": also}


# ---- changing: the picture layer -----------------------------------------------------------------------------
def _target(mid, p, st=1.0):
    """The curve a screen should show for these settings."""
    return _compose(build_ramp(p, st), (store.get("mon_ramp_before") or {}).get(mid))


def _ramp_apply(m, p):
    """Send the curve; Windows refuses curves that stray too far from plain, so step back until it takes one.
    Return the verified strength and whether any write might have changed the display."""
    acknowledged = False
    for st in (1.0, 0.85, 0.7, 0.55, 0.4, 0.25):
        target = _target(m.id, p, st)
        if m.ramp_set(target):
            acknowledged = True
            actual = m.ramp_get()
            if actual is None:
                break  # Stop writing if Windows stopped reporting the curve.
            if _close(actual, target):
                return st, True
    return 0.0, acknowledged


def _restore_curve(m, curve):
    return m.ramp_set(curve) and _close(m.ramp_get(), curve)


def _layer_apply(m, p, *, keep_failed=True):
    """Put these picture settings on one screen. Returns the share Windows took (0..1), or None if the screen
    can't take a colour curve at all."""
    p = clean_layer(p)
    before = store.get("mon_ramp_before") or {}
    layers = store.get("mon_layer") or {}
    if is_neutral(p):  # back to plain: the curve the screen had before Lanes
        if m.id not in before and m.id not in layers:
            return 1.0  # Lanes never touched this screen's colours: nothing to undo, a calibration stays
        old = before.get(m.id)
        # no curve on record: Lanes has already put it back, so what the screen shows now is its own
        if m.id in before and not _restore_curve(m, old if isinstance(old, list) and len(old) == 768 else IDENTITY):
            return None
        layers.pop(m.id, None)
        store.put("mon_layer", layers)
        _STRENGTH.pop(m.id, None)
        before.pop(m.id, None)
        store.put("mon_ramp_before", before)
        return 1.0
    if m.id not in before:
        cur = m.ramp_get()
        if cur is None:
            return None
        mine = layers.get(m.id)  # a curve Lanes itself left on the screen is not the one to go back to
        store.put("mon_ramp_before", {**before, m.id: IDENTITY if mine and _close(cur, build_ramp(mine, _STRENGTH.get(m.id, 1.0))) else cur})
    store.put("mon_layer", {**layers, m.id: p})  # on disk before the change
    st, acknowledged = _ramp_apply(m, p)
    if not st and not keep_failed:
        store.put("mon_layer", layers)
        # If an unverified write may have changed the display, keep Put back
        # available without scheduling another application of the failed profile.
        if m.id not in before and (not acknowledged or m.ramp_get() == cur):
            store.put("mon_ramp_before", before)
        return st
    _STRENGTH[m.id] = st
    return st


def set_layer(mid, key, value):
    """One picture slider. {"ok", "v", "strength"}."""
    if key not in LAYER:
        return {"ok": False}
    with _open() as shown:
        m = _find(shown, mid)
        if not m:
            return {"ok": False}
        cur = clean_layer((store.get("mon_layer") or {}).get(mid))
        cur[key] = _num(value, cur[key])
        cur = clean_layer(cur)
        st = _layer_apply(m, cur)
        _look_off(mid)
        return {"ok": bool(st), "v": cur[key], "strength": st or 0.0}


def reset_layer(mid):
    """The picture back to plain on one screen: the colour curve it had before Lanes."""
    with _open() as shown:
        m = _find(shown, mid)
        if not m:
            return False
        ok = _layer_apply(m, {}) is not None
        if ok:
            _look_off(mid)
        return ok


def keep_layers(first=False):
    """Put each screen's picture back on after Windows reset it (sleep, a display change, a restart: first=True).
    A curve someone else set (a game's own brightness, another colour app) is left alone. Screens fixed."""
    if not store.get("mon_layer"):
        return 0
    fixed = 0
    with _open() as shown:
        layers = store.get("mon_layer") or {}  # read once it's our turn: another change may have just ended
        before = store.get("mon_ramp_before") or {}
        for m in shown:
            p = layers.get(m.id)
            if not p:
                continue
            cur = m.ramp_get()
            if cur is None or _close(cur, _target(m.id, p, _STRENGTH.get(m.id, 1.0))):
                continue
            if first or _close(cur, IDENTITY) or _close(cur, before.get(m.id)):
                if _layer_apply(m, p):
                    fixed += 1
    return fixed


def release_layers():
    """Quitting, or Lanes went away: every screen gets the colour curve it had before. The user's picture
    settings stay saved and go back on at the next start."""
    if not store.get("mon_ramp_before"):
        return 0
    done = 0
    with _open() as shown:
        before = store.get("mon_ramp_before") or {}
        for m in shown:
            old = before.get(m.id)
            if isinstance(old, list) and len(old) == 768 and _restore_curve(m, old):
                before.pop(m.id)
                _STRENGTH.pop(m.id, None)
                done += 1
        store.put("mon_ramp_before", before)
    return done


# ---- looks ---------------------------------------------------------------------------------------------------
def _resolve(look, info):
    """A ready-made look -> the values this screen can actually take."""
    out, c, ch = {}, info["controls"], info["choices"]
    if "brightness" in look and "brightness" in c:
        out["brightness"] = round(look["brightness"] * c["brightness"]["max"] / 100)
    for key in ("mode", "preset"):
        if key in look and key in ch:
            have = [o["v"] for o in ch[key]["options"]]
            pick = next((v for v in look[key] if v in have), None)
            if pick is not None:
                out[key] = pick
    if info["layer"]["ok"]:
        lay = dict(look.get("layer") or {})
        if "brightness" in look and "brightness" not in c:  # no brightness of its own: the picture dims instead
            lay["dim"] = min(40, max(0, round((70 - look["brightness"]) * 0.6)))
        out["layer"] = clean_layer(lay)
    return out


def looks(info):
    """[{name, values, builtin, custom}] for one screen: the ready-made looks, with the user's own versions of
    them, then the looks the user added."""
    mine = (store.get("mon_looks") or {}).get(info["id"]) or {}
    out = []
    for name, look in LOOKS.items():
        v = mine.get(name)
        vals = v if isinstance(v, dict) else _resolve(look, info)
        if vals:
            out.append({"name": name, "values": vals, "builtin": True, "custom": isinstance(v, dict)})
    out += [{"name": n, "values": v, "builtin": False, "custom": True} for n, v in mine.items()
            if n not in LOOKS and isinstance(v, dict)]
    return out


def apply_look(mid, name):
    """Switch a screen to a look. {"ok", "set": {key: value}, "strength"}."""
    with _open() as shown:
        m = _find(shown, mid)
        info = _info(m) if m else None
        if not info or not (info["ok"] or info["layer"]["ok"]):
            return {"ok": False, "set": {}}
        look = next((l for l in looks(info) if l["name"] == name), None)
        if not look:
            return {"ok": False, "set": {}}
        done, st = {}, None
        for key in ORDER:
            if key in look["values"] and info["ok"]:
                v = _write(m, info, key, look["values"][key])
                if v is not None:
                    done[key] = v
                if key in CHOICES:
                    time.sleep(0.25)  # the monitor loads that mode's own settings; ours go on top
        if "layer" in look["values"] and info["layer"]["ok"]:
            st = _layer_apply(m, look["values"]["layer"])
            if st:
                done["layer"] = clean_layer(look["values"]["layer"])
        if done:
            store.put("mon_look_on", {**(store.get("mon_look_on") or {}), mid: name})
        return {"ok": bool(done), "set": done, "strength": st}


def save_look(mid, name):
    """Keep the screen's settings as they are now under this name (a new look, or the user's version of a
    ready-made one). Volume is not part of a look."""
    name = " ".join(str(name or "").split())[:24]
    with _open() as shown:
        m = _find(shown, mid)
        info = _info(m) if m else None
        if not name or not info or not (info["ok"] or info["layer"]["ok"]):
            return False
        vals = {k: c["v"] for k, c in {**info["controls"], **info["choices"]}.items() if k != "volume"}
        if vals.get("preset") is not None and vals["preset"] not in USER_PRESETS:
            for k in ("red", "green", "blue"):
                vals.pop(k, None)  # the monitor ignores a colour mix outside its custom slots
        if info["layer"]["ok"]:
            vals["layer"] = info["layer"]["v"]
        all_ = store.get("mon_looks") or {}
        mine = all_.get(mid) or {}
        if name not in mine and len(mine) >= 20:
            return False
        store.put("mon_looks", {**all_, mid: {**mine, name: vals}})
        store.put("mon_look_on", {**(store.get("mon_look_on") or {}), mid: name})
        return True


def delete_look(mid, name):
    """Remove a look the user added, or put a ready-made one back to how Lanes ships it."""
    if mid == PROFILE_GROUP:
        return False
    with LOCK:
        all_ = store.get("mon_looks") or {}
        mine = dict(all_.get(mid) or {})
        if name not in mine:
            return False
        mine.pop(name)
        store.put("mon_looks", {**all_, mid: mine})
        return True


def _profile_name(value):
    if isinstance(value, str) and 0 < len(value) <= MAX_PROFILE_NAME and value.isprintable():
        return value.strip()
    return ""


def _valid_profile(values):
    if not isinstance(values, dict) or not 2 <= len(values) <= MAX_PROFILE_SCREENS:
        return False
    for ident, settings in values.items():
        if not isinstance(ident, str) or len(ident) != 64 or any(c not in "0123456789abcdef" for c in ident):
            return False
        if not isinstance(settings, dict) or not 1 <= len(settings) <= len(PROFILE_CONTROLS) + 1:
            return False
        for key, value in settings.items():
            if key == "layer":
                if (not isinstance(value, dict) or value.keys() != LAYER.keys() or
                        any(type(value[k]) not in (int, float) or not lo <= value[k] <= hi
                            for k, (_, lo, hi) in LAYER.items())):
                    return False
            elif key not in PROFILE_CONTROLS or type(value) is not int or not 0 <= value <= 0xFFFFFFFF:
                return False
    return True


def _profile_store():
    looks = store.get("mon_looks", {})
    if not isinstance(looks, dict):
        return None, {}
    profiles = looks.get(PROFILE_GROUP, {})
    if not isinstance(profiles, dict):
        return None, {}
    return looks, profiles


def _usable_profiles(profiles):
    # The cap is for new saves. Keep other records intact, and allow removal
    # even when a previous installation left more entries than we now accept.
    return {name: values for name, values in profiles.items()
            if name and _profile_name(name) == name and _valid_profile(values)}


def _profile_targets(shown):
    """Match individual displays and avoid writing a picture curve to a shared Windows output."""
    identities, outputs, undo_keys = {}, {}, {}
    for m in shown:
        # A profile may have a unique instance path while calibration and DDC
        # undo still share an EDID key. Never guess which sibling owns it.
        for key in {m.id, getattr(m, "profile_base_id", m.id)}:
            undo_keys[key] = undo_keys.get(key, 0) + 1
        identity = getattr(m, "profile_identity", m.id)
        if identity:
            ident = hashlib.sha256(identity.encode("utf-8", "surrogatepass")).hexdigest()
            identities.setdefault(ident, []).append(m)
        output = getattr(m, "gdi", "").upper()
        outputs[output] = outputs.get(output, 0) + 1
    targets = {}
    for ident, group in identities.items():
        if len(group) == 1:
            m = group[0]
            if undo_keys[m.id] != 1 or undo_keys[getattr(m, "profile_base_id", m.id)] != 1:
                continue
            output = getattr(m, "gdi", "").upper()
            targets[ident] = m, not output or outputs[output] == 1
    return targets


def _profile_values(info, use_layer):
    values = {k: info["controls"][k]["v"] for k in PROFILE_CONTROLS if k in info["controls"]}
    if use_layer and info["layer"]["ok"]:
        values["layer"] = info["layer"]["v"]
    return values


def profile_state(fresh=False):
    with _open() as shown:
        if fresh:
            forget_caps()
        infos = {m: _info(m) for m in shown}
        available = {ident: vals for ident, (m, layer) in _profile_targets(shown).items()
                     if (vals := _profile_values(infos[m], layer))}
        looks, profiles = _profile_store()
        profiles = _usable_profiles(profiles)
        return {"screens": [_decorate(info) for info in infos.values()],
                "can_save": looks is not None and len(profiles) < MAX_PROFILES and
                2 <= len(available) <= MAX_PROFILE_SCREENS,
                "profiles": [{"name": name, "total": len(values),
                              "connected": sum(bool(available.get(ident, {}).keys() & vals.keys())
                                               for ident, vals in values.items())}
                             for name, values in profiles.items()]}


def save_profile(name):
    name = _profile_name(name)
    if not name:
        return False
    with LOCK:
        looks, profiles = _profile_store()
        if (looks is None or len(_usable_profiles(profiles)) >= MAX_PROFILES or
                any(name.casefold() == _profile_name(n).casefold() for n in profiles)):
            return False
        with _open() as shown:
            values = {ident: vals for ident, (m, layer) in _profile_targets(shown).items()
                      if (vals := _profile_values(_info(m), layer))}
        if not _valid_profile(values):
            return False
        store.put("mon_looks", {**looks, PROFILE_GROUP: {**profiles, name: values}})
        return True


def remove_profile(name):
    name = _profile_name(name)
    with LOCK:
        looks, profiles = _profile_store()
        if not name or name not in profiles:
            return False
        store.put("mon_looks", {**looks, PROFILE_GROUP: {n: v for n, v in profiles.items() if n != name}})
        return True


def apply_profile(name):
    name = _profile_name(name)
    result = {"applied": 0, "partial": 0, "failed": 0, "missing": 0}
    with LOCK:
        _, profiles = _profile_store()
        saved = profiles.get(name) if name else None
        if not _valid_profile(saved):
            return None
        with _open() as shown:
            targets = _profile_targets(shown)
            for ident, settings in saved.items():
                if ident not in targets:
                    result["missing"] += 1
                    continue
                m, use_layer = targets[ident]
                info = _info(m)
                current = _profile_values(info, use_layer)
                accepted = 0
                for key, value in settings.items():
                    if key not in current:
                        continue
                    # Picture sliders hold the requested values, even when Windows
                    # only took a reduced curve. Verify the actual full curve before
                    # skipping a retry (for example, after leaving HDR).
                    matched = current[key] == value
                    if matched and key == "layer":
                        if is_neutral(value):
                            matched = m.id not in (store.get("mon_ramp_before") or {})
                        else:
                            matched = info["layer"]["strength"] == 1 and _close(m.ramp_get(), _target(m.id, value))
                    if matched:
                        accepted += 1
                        continue
                    if key == "layer":
                        strength = _layer_apply(m, value, keep_failed=False)
                        if strength:
                            _look_off(m.id)
                        accepted += strength or 0
                    else:
                        if value > info["controls"][key]["max"]:
                            continue
                        try:
                            now = _write(m, info, key, value)
                        except (OSError, subprocess.TimeoutExpired):
                            continue
                        if now is not None and now != current[key]:
                            _look_off(m.id)
                        accepted += now == value
                result["applied" if accepted == len(settings) else "partial" if accepted else "failed"] += 1
    return result


def restore(mid):
    """Put back every setting Lanes changed on this screen, the picture included. {"ok", "left": [keys]}."""
    rec = store.get("mon_before") or {}
    before = rec.get(mid) or {}
    layered = mid in (store.get("mon_layer") or {}) or mid in (store.get("mon_ramp_before") or {})
    if not before and not layered:
        return {"ok": True, "left": []}
    with _open() as shown:
        m = _find(shown, mid)
        if not m:
            return {"ok": False, "left": sorted(before) + (["picture"] if layered else [])}
        rec = store.get("mon_before") or {}  # again: another screen's change may have just ended
        before = rec.get(mid) or {}
        left = []
        if layered and _layer_apply(m, {}) is None:
            left.append("picture")
        if before:
            info = _info(m)
            if not info["ok"]:
                left += sorted(before)
            else:
                now = {**info["controls"], **info["choices"]}
                for key in ORDER:
                    if key not in before or before[key] == (now.get(key) or {}).get("v"):
                        continue
                    code = FEATURES.get(key) or CHOICES[key][0]
                    if key not in now or not m.set(code, before[key]):
                        left.append(key)
                        continue
                    if key in CHOICES:
                        time.sleep(0.25)
                        info = _info(m)
                        now = {**info["controls"], **info["choices"]}
                        ok = (now.get(key) or {}).get("v") == before[key]
                    else:  # some screens say yes and do nothing; others are slow, or miss a reply after taking it
                        for wait in (0, 0.15, 0.4):
                            time.sleep(wait)
                            got = m.get(code)
                            ok = got is None or min(got[0], got[1]) == min(before[key], got[1])
                            if ok:
                                break
                    if not ok:
                        left.append(key)
        if not [k for k in left if k != "picture"]:
            rec.pop(mid, None)
            store.put("mon_before", rec)
        if not left:
            _look_off(mid)
        return {"ok": not left, "left": left}


if __name__ == "__main__":
    for mon in list_monitors():
        bits = [mon["maker"], mon["model"], mon["conn"], "built-in" if mon["internal"] else "", "HDR on" if mon["hdr"] else ""]
        print(mon["name"], "|", mon["id"], "|", ", ".join(b for b in bits if b),
              "| DDC/CI" if mon["ok"] else "| no DDC/CI", "| picture layer" if mon["layer"]["ok"] else "| no picture layer")
        for k, c in mon["controls"].items():
            print(f"   {k}: {c['v']} of {c['max']}")
        for k, c in mon["choices"].items():
            print(f"   {k}: {next((o['name'] for o in c['options'] if o['v'] == c['v']), c['v'])} "
                  f"(of {', '.join(o['name'] for o in c['options'])})")
        for l in mon["looks"]:
            print("   look", l["name"], {k: v for k, v in l["values"].items() if k != "layer"},
                  {k: v for k, v in (l["values"].get("layer") or {}).items() if v != LAYER[k][0]})
