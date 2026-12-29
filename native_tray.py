"""1.45 Native Windows tray controls replacing Windows Settings links.

All controls use documented Win32 APIs (powrprof, user32, winreg) with read-before-write verification and Undo.
"""
import ctypes as c
import threading, uuid
from ctypes import wintypes as W
import change, store, tweaks

_LOCK = threading.RLock()

# Documented Windows 10/11 Power Mode Overlay GUIDs
POWER_OVERLAYS = {
    "efficiency": "961cc777-2547-4f9d-8174-7d86181b8a7a",
    "balanced": "00000000-0000-0000-0000-000000000000",
    "performance": "ded574b5-45a0-4f42-8737-46345c09c238",
}
_GUID_TO_MODE = {v: k for k, v in POWER_OVERLAYS.items()}

THEME_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
WM_SETTINGCHANGE = 0x001A
HWND_BROADCAST = 0xFFFF
DM_DISPLAYFREQUENCY = 0x00400000
CDS_TEST = 0x00000002
CDS_UPDATEREGISTRY = 0x00000001
CDS_FULLSCREEN = 0x00000004  # for now only: Windows doesn't save it, so a restart brings the old one back


class _GUID(c.Structure):
    _fields_ = [("Data1", W.DWORD), ("Data2", W.WORD), ("Data3", W.WORD), ("Data4", c.c_ubyte * 8)]

    @classmethod
    def from_str(cls, text):
        raw = uuid.UUID(text).bytes_le
        return cls.from_buffer_copy(raw)

    def to_str(self):
        return str(uuid.UUID(bytes_le=bytes(self)))


class DEVMODEW(c.Structure):
    _fields_ = [
        ("dmDeviceName", c.c_wchar * 32),
        ("dmSpecVersion", W.WORD),
        ("dmDriverVersion", W.WORD),
        ("dmSize", W.WORD),
        ("dmDriverExtra", W.WORD),
        ("dmFields", W.DWORD),
        ("dmPositionX", c.c_long),
        ("dmPositionY", c.c_long),
        ("dmDisplayOrientation", W.DWORD),
        ("dmDisplayFixedOutput", W.DWORD),
        ("dmColor", c.c_short),
        ("dmDuplex", c.c_short),
        ("dmYResolution", c.c_short),
        ("dmTTOption", c.c_short),
        ("dmCollate", c.c_short),
        ("dmFormName", c.c_wchar * 32),
        ("dmLogPixels", W.WORD),
        ("dmBitsPerPel", W.DWORD),
        ("dmPelsWidth", W.DWORD),
        ("dmPelsHeight", W.DWORD),
        ("dmDisplayFlags", W.DWORD),
        ("dmDisplayFrequency", W.DWORD),
        ("dmICMMethod", W.DWORD),
        ("dmICMIntent", W.DWORD),
        ("dmMediaType", W.DWORD),
        ("dmDitherType", W.DWORD),
        ("dmReserved1", W.DWORD),
        ("dmReserved2", W.DWORD),
        ("dmPanningWidth", W.DWORD),
        ("dmPanningHeight", W.DWORD),
    ]


def _get_overlay_guid():
    pp = c.WinDLL("powrprof")
    fn = getattr(pp, "PowerGetEffectiveOverlayScheme", None)
    if not fn:
        return None
    g = _GUID()
    if fn(c.byref(g)) != 0:
        return None
    return g.to_str()


def _set_overlay_guid(guid_str):
    pp = c.WinDLL("powrprof")
    fn = getattr(pp, "PowerSetActiveOverlayScheme", None)
    if not fn:
        raise RuntimeError("Windows Power Mode API is unavailable.")
    g = _GUID.from_str(guid_str)
    if fn(c.byref(g)) != 0:
        raise RuntimeError("Windows declined the Power Mode change.")


def power_mode(mode=None, undo=False):
    """Read or set native Windows Power Mode (efficiency / balanced / performance) with Undo."""
    with _LOCK:
        cur_guid = _get_overlay_guid()
        cur_mode = _GUID_TO_MODE.get(cur_guid)
        saved = store.get("native_power_mode_undo")
        if not undo and (mode is None or mode == cur_mode):
            return dict(
                supported=cur_mode is not None,
                current=cur_mode,
                choices=list(POWER_OVERLAYS),
                undo=bool(saved and saved.get("after") == cur_mode),
            )
        if cur_mode is None:
            raise ValueError("Windows Power Mode slider is unavailable on this power plan.")
        if undo:
            if not saved or saved.get("after") != cur_mode:
                raise ValueError("Power mode changed outside Lanes. Refresh first.")
            mode = saved["before"]
        if mode not in POWER_OVERLAYS:
            raise ValueError("Choose efficiency, balanced, or performance.")
        if mode != cur_mode:
            _set_overlay_guid(POWER_OVERLAYS[mode])
            after = _GUID_TO_MODE.get(_get_overlay_guid())
            if after != mode:
                raise RuntimeError("Windows did not confirm the Power Mode change.")
        if undo:
            store.delete("native_power_mode_undo")
        else:
            store.put("native_power_mode_undo", dict(before=cur_mode, after=mode))
        return dict(supported=True, current=mode, choices=list(POWER_OVERLAYS), undo=not undo)


def _theme_values():
    """[apps, Windows]: 1 is light. People can set the two differently."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, THEME_KEY) as k:
        return [int(winreg.QueryValueEx(k, n)[0]) for n in ("AppsUseLightTheme", "SystemUsesLightTheme")]


def _read_theme():
    return "light" if _theme_values() == [1, 1] else "dark"


def _write_theme(theme, values=None):
    import winreg
    apps, system = values or [1 if theme == "light" else 0] * 2
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, THEME_KEY) as k:
        winreg.SetValueEx(k, "AppsUseLightTheme", 0, winreg.REG_DWORD, apps)
        winreg.SetValueEx(k, "SystemUsesLightTheme", 0, winreg.REG_DWORD, system)
    c.windll.user32.SendMessageTimeoutW(HWND_BROADCAST, WM_SETTINGCHANGE, 0, "ImmersiveColorSet", 2, 1000, None)


def windows_theme(theme=None, undo=False):
    """Read or switch Windows Light/Dark mode natively without opening Windows Settings."""
    with _LOCK:
        before = _read_theme()
        saved = store.get("native_theme_undo")
        mixed = _theme_values() not in ([0, 0], [1, 1])  # light apps on a dark taskbar, or the other way round
        if not undo and (theme is None or theme == before and not mixed):
            return dict(current=before, undo=bool(saved and saved.get("after") == before))
        if undo:
            if not saved or saved.get("after") != before:
                raise ValueError("Windows theme changed outside Lanes. Refresh first.")
            theme = saved["before"]
        if theme not in ("dark", "light"):
            raise ValueError("Choose dark or light theme.")
        values = _theme_values()
        if theme != before or mixed or undo:
            _write_theme(theme, saved.get("values") if undo else None)
            if _read_theme() != theme:
                raise RuntimeError("Windows did not confirm the theme switch.")
        if undo:
            store.delete("native_theme_undo")
        else:
            store.put("native_theme_undo", dict(before=before, after=theme, values=values))
        return dict(current=theme, undo=not undo)


def _display_query():
    u = c.windll.user32
    cur = DEVMODEW()
    cur.dmSize = c.sizeof(DEVMODEW)
    if not u.EnumDisplaySettingsW(None, -1, c.byref(cur)):  # ENUM_CURRENT_SETTINGS = -1
        return None
    w, h, bpp, hz = int(cur.dmPelsWidth), int(cur.dmPelsHeight), int(cur.dmBitsPerPel), int(cur.dmDisplayFrequency)
    rates = set()
    i = 0
    while True:
        dm = DEVMODEW()
        dm.dmSize = c.sizeof(DEVMODEW)
        if not u.EnumDisplaySettingsW(None, i, c.byref(dm)):
            break
        i += 1
        if dm.dmPelsWidth == w and dm.dmPelsHeight == h and dm.dmBitsPerPel == bpp and dm.dmDisplayFrequency >= 24:
            rates.add(int(dm.dmDisplayFrequency))
    # Mirrored screens and two different panels can have the same mode list.
    # Retain the active display paths locally, never send them to the UI.
    import gamescreen, monitors
    primary = gamescreen.primary()
    panels = sorted(path for path, desc in monitors._display_config().items()
                    if primary and desc.get("gdi") == primary)
    return dict(width=w, height=h, current=hz, rates=sorted(rates), _panels=panels)


def _display_set_hz(hz, save=True):
    u = c.windll.user32
    dm = DEVMODEW()
    dm.dmSize = c.sizeof(DEVMODEW)
    if not u.EnumDisplaySettingsW(None, -1, c.byref(dm)):
        raise RuntimeError("Could not read current display mode.")
    dm.dmFields = DM_DISPLAYFREQUENCY
    dm.dmDisplayFrequency = int(hz)
    # Test mode first before committing
    if u.ChangeDisplaySettingsExW(None, c.byref(dm), None, CDS_TEST, None) != 0:
        raise ValueError(f"Display rejected {hz} Hz at the current resolution.")
    if u.ChangeDisplaySettingsExW(None, c.byref(dm), None, CDS_UPDATEREGISTRY if save else CDS_FULLSCREEN, None) != 0:
        raise RuntimeError(f"Windows could not switch the display to {hz} Hz.")


def _hz_now():
    info = _display_query()
    return info and info["current"]


def _screen():
    info = _display_query()
    if not info:
        return None
    return [info["width"], info["height"], info["rates"], info.get("_panels", [])]


def _same_screen(saved, current):
    # 1.71 saved only resolution and supported rates.
    return saved == current or saved == current[:3]


RATE = change.Change("native_hz_undo", _hz_now, lambda hz, save: _display_set_hz(hz, save), _screen,
                     name="refresh rate", same_target=_same_screen)


def refresh_rate(hz=None, undo=False, keep=None):
    """Read or switch the main screen's refresh rate. A new rate is only tried: keep=True keeps it, and without that
    it goes back by itself after 15 seconds, or when Lanes ends."""
    if type(undo) is not bool or keep is not None and type(keep) is not bool:
        raise ValueError("Choose Keep or Undo.")
    if sum((undo, keep is not None, hz is not None)) > 1:
        raise ValueError("Choose just one refresh rate action.")
    with _LOCK, RATE.lock:
        info = _display_query()
        if not info:
            return dict(supported=False, current=None, rates=[], undo=False, trying=False, back=None, left=0)
        if undo:
            RATE.undo()
        elif keep is not None:
            RATE.keep() if keep else RATE.go_back()
        elif hz is not None:
            if type(hz) is not int or hz not in info["rates"]:
                raise ValueError("Choose one of this display's supported refresh rates.")
            RATE.start(hz)
        state = RATE.state()  # may complete a deferred rollback on reconnect
        info = _display_query() or info
        info.pop("_panels", None)
        return dict(supported=len(info["rates"]) > 1, **info, **state)


def dnd_control(enable=None):
    """Native Windows Focus Assist / Do Not Disturb toggle via WNF."""
    with _LOCK:
        before = tweaks.dnd_get()
        if enable is None:
            return dict(supported=before is not None, enabled=bool(before), level=before)
        if type(enable) is not bool:
            raise ValueError("Specify True or False for Do Not Disturb.")
        target = 2 if enable else 0
        if not tweaks.dnd_set(target):
            raise RuntimeError("Windows declined the Do Not Disturb change.")
        if bool(tweaks.dnd_get()) != enable:
            raise RuntimeError("Windows didn't keep the Do Not Disturb change.")
        return dict(supported=True, enabled=enable, level=target)


def tray_capabilities():
    """Summary of all native tray controls available without opening Windows Settings."""
    return dict(
        power_mode=power_mode(),
        theme=windows_theme(),
        refresh_rate=refresh_rate(),
        dnd=dnd_control(),
    )
