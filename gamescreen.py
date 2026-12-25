"""Screens for per-game vibrance and resolution: which screen a window is on, whether it fills it, the modes a screen
offers, and switching a screen's resolution while a game is in front (what vibranceGUI's resolution option does).

A resolution is changed with Windows' own ChangeDisplaySettingsEx, as a temporary change (CDS_FULLSCREEN): it is
never written to Windows' saved settings, so a restart always brings your normal resolution back. Lanes puts it back
itself when you leave the game, when Lanes quits, and from the crash watcher. Only modes the screen lists are used.
Nothing here opens a game's process or reads anything from a game."""
import ctypes
from ctypes import wintypes

import store

ENUM_CURRENT = 0xFFFFFFFF
DM_BITS, DM_W, DM_H, DM_HZ = 0x40000, 0x80000, 0x100000, 0x400000
CDS_TEST, CDS_FULLSCREEN = 0x2, 0x4


class DEVMODE(ctypes.Structure):
    _fields_ = [("dmDeviceName", ctypes.c_wchar * 32), ("dmSpecVersion", ctypes.c_ushort),
                ("dmDriverVersion", ctypes.c_ushort), ("dmSize", ctypes.c_ushort), ("dmDriverExtra", ctypes.c_ushort),
                ("dmFields", ctypes.c_uint32), ("dmPositionX", ctypes.c_long), ("dmPositionY", ctypes.c_long),
                ("dmDisplayOrientation", ctypes.c_uint32), ("dmDisplayFixedOutput", ctypes.c_uint32),
                ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short), ("dmYResolution", ctypes.c_short),
                ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short), ("dmFormName", ctypes.c_wchar * 32),
                ("dmLogPixels", ctypes.c_ushort), ("dmBitsPerPel", ctypes.c_uint32), ("dmPelsWidth", ctypes.c_uint32),
                ("dmPelsHeight", ctypes.c_uint32), ("dmDisplayFlags", ctypes.c_uint32),
                ("dmDisplayFrequency", ctypes.c_uint32), ("dmICMMethod", ctypes.c_uint32),
                ("dmICMIntent", ctypes.c_uint32), ("dmMediaType", ctypes.c_uint32), ("dmDitherType", ctypes.c_uint32),
                ("dmReserved1", ctypes.c_uint32), ("dmReserved2", ctypes.c_uint32),
                ("dmPanningWidth", ctypes.c_uint32), ("dmPanningHeight", ctypes.c_uint32)]


class MONITORINFOEX(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", ctypes.c_uint32), ("szDevice", ctypes.c_wchar * 32)]


def _u():
    u = ctypes.windll.user32
    u.MonitorFromWindow.restype, u.MonitorFromWindow.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_uint32]
    u.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    u.GetForegroundWindow.restype = ctypes.c_void_p
    u.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    u.EnumDisplaySettingsW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_void_p]
    u.ChangeDisplaySettingsExW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
    u.EnumDisplayMonitors.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    return u


def _info(hmon):
    mi = MONITORINFOEX()
    mi.cbSize = ctypes.sizeof(mi)
    return mi if hmon and _u().GetMonitorInfoW(hmon, ctypes.byref(mi)) else None


def window_screen(hwnd=None):
    """(screen device name, is the main screen, the window fills its screen) for a window, the front one by default."""
    u = _u()
    hwnd = hwnd or u.GetForegroundWindow()
    mi = _info(u.MonitorFromWindow(hwnd, 2)) if hwnd else None  # 2: the nearest screen
    if not mi:
        return None, False, False
    r = wintypes.RECT()
    full = bool(u.GetWindowRect(hwnd, ctypes.byref(r))) and r.left <= mi.rcMonitor.left and r.top <= mi.rcMonitor.top \
        and r.right >= mi.rcMonitor.right and r.bottom >= mi.rcMonitor.bottom
    return mi.szDevice, bool(mi.dwFlags & 1), full


def screens():
    """[{"device", "primary", "w", "h"}] for every screen Windows shows on, main screen first."""
    u, out = _u(), []
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)

    def each(hmon, _dc, _rect, _):
        mi = _info(hmon)
        if mi:
            out.append({"device": mi.szDevice, "primary": bool(mi.dwFlags & 1),
                        "w": mi.rcMonitor.right - mi.rcMonitor.left, "h": mi.rcMonitor.bottom - mi.rcMonitor.top})
        return True
    u.EnumDisplayMonitors(None, None, proto(each), None)
    return sorted(out, key=lambda s: (not s["primary"], s["device"]))


def primary():
    s = screens()
    return s[0]["device"] if s else None


def _mode(device, i):
    dm = DEVMODE()
    dm.dmSize = ctypes.sizeof(dm)
    return dm if _u().EnumDisplaySettingsW(device, i, ctypes.byref(dm)) else None


def current(device):
    dm = _mode(device, ENUM_CURRENT)
    return {"w": dm.dmPelsWidth, "h": dm.dmPelsHeight, "hz": dm.dmDisplayFrequency} if dm else None


def modes(device):
    """Every resolution and refresh rate the screen lists, largest first, without repeats."""
    seen, i = set(), 0
    while True:
        dm = _mode(device, i)
        if not dm:
            break
        i += 1
        if dm.dmBitsPerPel >= 24 and dm.dmPelsWidth >= 640:
            seen.add((dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency))
        if i > 4000:
            break
    return [{"w": w, "h": h, "hz": hz} for w, h, hz in sorted(seen, reverse=True)]


def clean_mode(m):
    """A resolution from the page, as numbers in sane ranges, or ValueError."""
    try:
        w, h, hz = int(m["w"]), int(m["h"]), int(m.get("hz") or 0)
    except (TypeError, ValueError, KeyError):
        raise ValueError("A resolution needs a width and a height.")
    if not (640 <= w <= 16384 and 480 <= h <= 16384 and 0 <= hz <= 1000):
        raise ValueError("That resolution is out of range.")
    return {"w": w, "h": h, "hz": hz}


def _changed():
    v = store.get("res_on")
    return [d for d in v if isinstance(d, str)] if isinstance(v, list) else []


def apply(device, m):
    """Switch a screen to a listed mode for now. Raises OSError if the screen doesn't offer it."""
    m = clean_mode(m)
    if not any(x["w"] == m["w"] and x["h"] == m["h"] and (not m["hz"] or x["hz"] == m["hz"]) for x in modes(device)):
        raise OSError(f"{device} doesn't offer {m['w']}×{m['h']}" + (f" at {m['hz']} Hz" if m["hz"] else ""))
    dm = _mode(device, ENUM_CURRENT)
    if not dm:
        raise OSError(f"couldn't read {device}")
    dm.dmPelsWidth, dm.dmPelsHeight, dm.dmFields = m["w"], m["h"], DM_W | DM_H
    if m["hz"]:
        dm.dmDisplayFrequency, dm.dmFields = m["hz"], dm.dmFields | DM_HZ
    u = _u()
    r = u.ChangeDisplaySettingsExW(device, ctypes.byref(dm), None, CDS_TEST, None)
    if r != 0:
        raise OSError(f"Windows won't set that resolution on {device} (code {r})")
    if device not in _changed():
        store.put("res_on", _changed() + [device])  # before the change, so a crash right after still puts it back
    r = u.ChangeDisplaySettingsExW(device, ctypes.byref(dm), None, CDS_FULLSCREEN, None)
    if r != 0:
        raise OSError(f"Windows didn't set that resolution on {device} (code {r})")


def restore(device):
    """Give a screen its saved resolution back (Windows' own settings)."""
    r = _u().ChangeDisplaySettingsExW(device, None, None, 0, None)
    # a screen that was unplugged can't answer and has nothing left to undo: it comes back with its saved resolution
    done = r == 0 or device not in {s["device"] for s in screens()}
    if done:
        store.put("res_on", [d for d in _changed() if d != device])
    return done


def restore_all():
    """Every screen Lanes switched goes back to its saved resolution. Safe to call any time."""
    done = []
    for d in _changed():
        try:
            if restore(d):
                done.append(d)
        except OSError:
            pass
    return done


if __name__ == "__main__":  # reads only
    for s in screens():
        print(s, current(s["device"]), len(modes(s["device"])), "modes")
    print("front window:", window_screen())
