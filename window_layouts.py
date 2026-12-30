"""Opt-in placement of already open desktop windows, without hooks or app launches."""
import ctypes as c
from ctypes import wintypes as w
import hashlib
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path

import psutil
import store

_LOCK = threading.RLock()
SAVED = "window_layouts"
UNDO = "window_layouts_undo"
ZONES = {
    "full": (0, 0, 1, 1), "left": (0, 0, .5, 1), "right": (.5, 0, 1, 1),
    "wide": (0, 0, .6, 1), "narrow": (.6, 0, 1, 1),
    "top": (.6, 0, 1, .5), "bottom": (.6, .5, 1, 1),
    "first": (0, 0, 1/3, 1), "middle": (1/3, 0, 2/3, 1), "last": (2/3, 0, 1, 1),
}
MAX_WINDOWS = 40
MAX_LAYOUTS = 40


def _digest(*fields):
    # Persist identity tokens, never titles or paths.
    return hashlib.sha256(repr(fields).encode("utf-8", "surrogatepass")).hexdigest()


def _rect(r):
    return [r.left, r.top, r.right, r.bottom]


def _near(a, b):
    return isinstance(a, (tuple, list)) and isinstance(b, (tuple, list)) and len(a) == len(b) == 4 and all(
        type(x) is int and type(y) is int and abs(x-y) <= 2 for x, y in zip(a, b))


def _coords(box, area):
    x, y, r, b = area
    return [(box[0]-x)/(r-x), (box[1]-y)/(b-y), (box[2]-x)/(r-x), (box[3]-y)/(b-y)]


def _fit(box, area):
    """Move a box inside an area, and shrink it only when it is larger."""
    x, y, r, b = area
    width, height = min(r-x, box[2]-box[0]), min(b-y, box[3]-box[1])
    left, top = max(x, min(r-width, box[0])), max(y, min(b-height, box[1]))
    return [left, top, left+width, top+height]


def _target(fractions, area, grow=False):
    """The place on this screen. grow: a small window from a larger screen gets the smallest usable size."""
    if not isinstance(fractions, (list, tuple)) or len(fractions) != 4:
        return None
    if not all(type(n) in (int, float) and -4 <= n <= 5 for n in fractions):
        return None
    x, y, r, b = area
    a, t, u, v = fractions
    left, right = x+round(a*(r-x)), x+round(u*(r-x))
    top, bottom = y+round(t*(b-y)), y+round(v*(b-y))
    if grow and right > left and bottom > top:
        right, bottom = max(right, left+160), max(bottom, top+100)
    box = _fit([left, top, right, bottom], area)
    return box if box[2]-box[0] >= 160 and box[3]-box[1] >= 100 else None


def _shows(fractions, area):
    """A usable part of the place is on this screen before it is moved in from the edge."""
    x, y, r, b = area
    a, t, u, v = [max(0, min(1, n)) for n in fractions]
    return round((u-a)*(r-x)) >= 160 and round((v-t)*(b-y)) >= 100


def _reachable(box, area):
    """Enough of the title bar is on this screen to drag the window by."""
    return min(box[2], area[2])-max(box[0], area[0]) >= 48 and area[1]-16 <= box[1] <= area[3]-16


@contextmanager
def _dpi():
    u = c.WinDLL("user32", use_last_error=True)
    u.SetThreadDpiAwarenessContext.argtypes = [w.HANDLE]
    u.SetThreadDpiAwarenessContext.restype = w.HANDLE
    last = u.SetThreadDpiAwarenessContext(w.HANDLE(-4))
    if not last:
        raise RuntimeError("Windows could not read physical display coordinates.")
    try:
        yield u
    finally:
        u.SetThreadDpiAwarenessContext(last)


def _displays(u):
    from gamescreen import MONITORINFOEX
    result = {}
    callback = c.WINFUNCTYPE(w.BOOL, w.HANDLE, w.HDC, c.POINTER(w.RECT), w.LPARAM)

    def each(h, _dc, _rect_ptr, _param):
        info = MONITORINFOEX()
        info.cbSize = c.sizeof(info)
        if u.GetMonitorInfoW(w.HANDLE(h), c.byref(info)):
            area = _rect(info.rcWork)
            if area[2] > area[0] and area[3] > area[1]:
                result[h] = dict(id=info.szDevice, primary=bool(info.dwFlags & 1),
                                 area=area, bounds=_rect(info.rcMonitor))
        return True
    u.EnumDisplayMonitors(None, None, callback(each), 0)
    return result


def _inspect(u, hwnd, displays):
    import lanes
    handle = w.HWND(hwnd)
    # Skip maximized, minimized, fullscreen, protected, cloaked and non-resizable surfaces.
    if not u.IsWindowVisible(handle) or u.IsIconic(handle) or u.IsZoomed(handle) or u.IsHungAppWindow(handle):
        return
    if u.GetWindow(handle, 4) or not u.GetWindowTextLengthW(handle):
        return
    style = u.GetWindowLongW(handle, -16)
    if not style & 0x40000 or u.GetWindowLongW(handle, -20) & 0x80:
        return
    cloak = w.DWORD()
    if c.windll.dwmapi.DwmGetWindowAttribute(handle, 14, c.byref(cloak), c.sizeof(cloak)) or cloak.value:
        return
    pid = w.DWORD()
    u.GetWindowThreadProcessId(handle, c.byref(pid))
    process = psutil.Process(pid.value)
    if lanes.protected(process):
        return
    u.MonitorFromWindow.restype = w.HANDLE
    display = displays.get(u.MonitorFromWindow(handle, 2))
    rect = w.RECT()
    if not display or not u.GetWindowRect(handle, c.byref(rect)):
        return
    box = _rect(rect)
    a, t, r, b = display["bounds"]
    if box[0] <= a and box[1] <= t and box[2] >= r and box[3] >= b:
        return
    cls = c.create_unicode_buffer(256)
    if not u.GetClassNameW(handle, cls, len(cls)):
        return
    path = process.exe()
    if not path:
        return
    key = _digest(path.casefold(), cls.value)
    return dict(id=_digest(hwnd, pid.value, process.create_time(), key), key=key, hwnd=hwnd,
                app=Path(path).stem, device=display["id"], box=box)


def _snapshot():
    with _dpi() as u:
        displays = _displays(u)
        handles = []
        callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        u.EnumWindows(callback(lambda h, _: handles.append(h) is None), 0)
        windows = []
        for hwnd in handles:
            try:
                info = _inspect(u, hwnd, displays)
                if info:
                    windows.append(info)
            except (psutil.Error, OSError):
                continue
    return sorted(displays.values(), key=lambda m: not m["primary"]), windows


def _move(window, target, screen):
    with _dpi() as u:
        displays = _displays(u)
        if screen not in displays.values():
            return None
        current = _inspect(u, window["hwnd"], displays)
        if not current or current["id"] != window["id"] or not _near(current["box"], window["box"]):
            return None
        x, y, r, b = target
        handle = w.HWND(window["hwnd"])
        # Keep z-order, activation and owner order unchanged.
        if not u.SetWindowPos(handle, None, x, y, r-x, b-y, 0x0004 | 0x0010 | 0x0200):
            return None
        actual = w.RECT()
        if u.GetWindowRect(handle, c.byref(actual)):
            return _rect(actual)
        return None


def _modes():
    import lanes
    return list(lanes.profiles())


def _layouts():
    rows = store.get(SAVED, [])
    return [r for r in rows if isinstance(r, dict) and isinstance(r.get("rules"), list)] if isinstance(rows, list) else []


def _candidate(rule, windows):
    found = next((w for w in windows if w["id"] == rule.get("window")), None)
    if found:
        return found
    matches = [w for w in windows if w["key"] == rule.get("key")]
    if rule.get("unique") is True and len(matches) == 1:
        return matches[0]


def state():
    with _LOCK:
        screens, windows = _snapshot()
        layouts = _layouts()
        for layout in layouts:
            for rule in layout["rules"]:
                current = _candidate(rule, windows)
                rule["live"] = current["id"] if current else ""
        return dict(screens=screens, windows=[{k: w[k] for k in ("id", "device", "app", "box")} for w in windows],
                    layouts=layouts, modes=_modes(), undo=bool(store.get(UNDO)))


def save(data):
    if not isinstance(data, dict):
        raise ValueError("Choose a layout.")
    with _LOCK:
        screens, windows = _snapshot()
        layouts = _layouts()
        ident = data.get("id")
        old = next((l for l in layouts if l["id"] == ident), None)
        if ident and not old:
            raise ValueError("Layout no longer exists. Refresh and try again.")
        if not ident and len(layouts) >= MAX_LAYOUTS:
            raise ValueError("Remove an unused layout before saving another.")
        name = data.get("name")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
            raise ValueError("Give the layout a name of up to 60 characters.")
        mode = data.get("mode", "")
        enabled = data.get("enabled") is True
        if mode and mode not in _modes() or enabled and not mode:
            raise ValueError("Choose an available mode.")
        for other in layouts:
            if other is old:
                continue
            if other["name"].casefold() == name.strip().casefold():
                raise ValueError("A layout already uses this name.")
            if enabled and other["enabled"] and mode == other["mode"]:
                raise ValueError("Another layout already runs for this mode. Disable that rule first.")
        rows = data.get("rules")
        if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_WINDOWS:
            raise ValueError("Select between 1 and 40 windows.")
        existing = {r["window"]: r for r in old["rules"]} if old else {}
        rules = []
        occupied = set()
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("Choose valid window rules.")
            token, device, zone = row.get("window"), row.get("device"), row.get("zone")
            if not all(isinstance(value, str) and 1 <= len(value) <= 256 for value in (token, device, zone)):
                raise ValueError("Choose valid window rules.")
            prior = existing.get(token)
            win = (_candidate(prior, windows) if prior else
                   next((w for w in windows if w["id"] == token), None))
            screen = next((d for d in screens if d["id"] == device), None)
            identities = {token, win["id"] if win else token}
            if occupied.intersection(identities):
                raise ValueError("Choose just one position per window.")
            occupied.update(identities)
            # A metadata edit must not promote a same-app match to the saved original.
            if prior and device == prior["device"] and zone == prior["zone"]:
                rules.append(prior)
                continue
            if not win or not screen:
                raise ValueError("A window or monitor is unavailable. Refresh the list.")
            if zone == "saved":
                if not prior:
                    raise ValueError("Capture a window position first.")
                fractions = prior["rect"]
            elif zone == "capture":
                device = win["device"]
                screen = next(d for d in screens if d["id"] == device)
                fractions = _coords(win["box"], screen["area"])
                zone = "saved"
            elif zone in ZONES:
                fractions = list(ZONES[zone])
            else:
                raise ValueError("Unknown zone.")
            if not _target(fractions, screen["area"]):
                raise ValueError("That position is too small or outside the screen.")
            rules.append(dict(window=win["id"], key=win["key"], app=win["app"], device=device, zone=zone,
                              rect=fractions, unique=sum(w["key"] == win["key"] for w in windows) == 1))
        saved = dict(id=ident or uuid.uuid4().hex, name=name.strip(), mode=mode, enabled=enabled, rules=rules)
        if old:
            layouts[layouts.index(old)] = saved
        else:
            layouts.append(saved)
        store.put(SAVED, layouts)
        return saved["id"]


def remove(ident):
    with _LOCK:
        layouts = _layouts()
        if not any(l["id"] == ident for l in layouts):
            raise ValueError("Layout no longer exists.")
        store.put(SAVED, [l for l in layouts if l["id"] != ident])
        return True


def _still_open(row):
    """Missing from the movable list can just mean minimized. Never target a reused HWND."""
    hwnd = row.get("hwnd")
    if not hwnd:
        return True  # Legacy rows have no handle, so there is no proof of closure.
    u = c.WinDLL("user32", use_last_error=True)
    handle = w.HWND(hwnd)
    if not u.IsWindow(handle):
        return False
    pid = w.DWORD()
    cls = c.create_unicode_buffer(256)
    if not u.GetWindowThreadProcessId(handle, c.byref(pid)) or not u.GetClassNameW(handle, cls, len(cls)):
        return True
    try:
        process = psutil.Process(pid.value)
        path = process.exe()
        if not path:
            return True
        key = _digest(path.casefold(), cls.value)
        return row["window"] == _digest(hwnd, pid.value, process.create_time(), key)
    except psutil.NoSuchProcess:
        return False
    except (psutil.Error, OSError):
        return True


def _restore(manual=None):
    saved = store.get(UNDO) or {}
    rows = saved.get("rows", [])
    if not rows:
        return "No window changes to undo."
    screens, windows = _snapshot()
    restored = skipped = 0
    pending = []
    for row in rows:
        win = next((w for w in windows if w["id"] == row["window"]), None)
        if not win:
            if _still_open(row):
                pending.append(row)
            else:
                skipped += 1
            continue
        screen = next((s for s in screens if s["id"] == row["device"] and s["area"] == row["area"]), None)
        if not screen:
            pending.append(row)
            continue
        if _near(win["box"], row["before"]):
            restored += 1
            continue
        if not _near(win["box"], row["after"]):
            # The user moved this window. Do not re-tile it on the same transition.
            if manual is not None:
                manual.add(row["window"])
            skipped += 1
            continue
        target = row["before"]
        if not any(_reachable(target, s["area"]) for s in screens):
            target = _fit(target, screen["area"])
        try:
            actual = _move(win, target, screen)
        except (OSError, psutil.Error):
            actual = None
        if _near(actual, target):
            restored += 1
        else:
            # A partial move is still ours. Any later manual movement will differ.
            if actual:
                row["after"] = actual
            pending.append(row)
    store.put(UNDO, dict(mode=saved.get("mode", ""), rows=pending, pending=True) if pending else None)
    msg = f"Restored {restored} windows. Skipped {skipped} changed or closed windows."
    if pending:
        msg += f" {len(pending)} still pending. Restore the windows or reconnect their displays and retry Undo."
    return msg


def undo():
    with _LOCK:
        return _restore()


def _apply(layout, mode, manual=(), use_main=False):
    screens, windows = _snapshot()
    previous = store.get(UNDO) or {}
    moved = skipped = adjusted = redirected = 0
    changes = []
    # Preserve outstanding restores in every write-ahead snapshot, including a
    # crash between two moves. A fresh layout cannot take ownership of them.
    pending = previous.get("rows", []) if previous.get("pending") else []
    used = {r["window"] for r in pending} | set(manual)
    reserved = {r.get("key") for r in pending if r.get("key")}
    main = next((d for d in screens if d["primary"]), None) if use_main else None
    originals = {w["id"]: w for w in windows}
    exact = {r["window"] for r in layout["rules"]}
    for rule in layout["rules"]:
        win = originals.get(rule["window"])
        if not win and not use_main:
            win = _candidate(rule, windows)
            if win and win["id"] in exact:
                win = None
        screen = next((d for d in screens if d["id"] == rule["device"]), None)
        fallback = not screen and main is not None
        if fallback:
            screen = main
        # Only the window that was saved is brought back from an edge or made larger.
        # Another window of the same app takes the place only when enough of it shows there.
        original = bool(win) and win["id"] == rule["window"]
        target = _target(rule["rect"], screen["area"], grow=original) if screen else None
        if target and not original and not _shows(rule["rect"], screen["area"]):
            target = None
        if not win or not target or win["id"] in used or rule.get("key") in reserved:
            skipped += 1
            continue
        used.add(win["id"])
        if _near(win["box"], target):
            continue
        orig = next(s for s in screens if s["id"] == win["device"])
        record = dict(window=win["id"], hwnd=win.get("hwnd"), key=win["key"], before=win["box"], after=target,
                      device=orig["id"], area=orig["area"])
        # Write a recovery record before moving, then verify the actual Windows position.
        store.put(UNDO, dict(mode=mode, rows=pending+changes+[record]))
        try:
            actual = _move(win, target, screen)
        except (OSError, psutil.Error):
            actual = None
        if not actual or _near(actual, win["box"]):
            skipped += 1
            continue
        record["after"] = actual
        changes.append(record)
        if fallback:
            redirected += 1
        if _near(actual, target):
            moved += 1
        else:
            adjusted += 1
    store.put(UNDO, dict(mode=mode, rows=pending+changes) if changes else previous or None)
    message = f"Moved {moved} windows. Windows adjusted {adjusted}. Skipped {skipped}."
    if use_main:
        message += f" Used the main display for {redirected} windows whose saved display was unavailable."
    return message


def apply(ident, use_main=False):
    if type(use_main) is not bool:
        raise ValueError("Choose a saved layout.")
    with _LOCK:
        layout = next((l for l in _layouts() if l["id"] == ident), None)
        if layout is None:
            raise ValueError("Choose a saved layout.")
        if (store.get(UNDO) or {}).get("mode"):
            raise ValueError("Undo the automatic layout before applying another one.")
        return _apply(layout, "", use_main=use_main)


def switch(old, new):
    """Run from the mode hook, including shutdown and crash recovery."""
    with _LOCK:
        if old == new and new is not None:
            return
        saved = store.get(UNDO) or {}
        active = saved.get("mode")
        if active and active == new and not saved.get("pending"):
            return
        manual = set()
        if active:
            _restore(manual)
        if new:
            layout = next((l for l in _layouts() if l["enabled"] and l["mode"] == new), None)
            if layout:
                _apply(layout, new, manual)
