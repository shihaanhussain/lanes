"""Opt-in Windows sign-in launches. No registry writes and no command strings from the UI."""
import ctypes
from ctypes import wintypes as w
from contextlib import contextmanager
import hashlib
import json
import ntpath
import secrets
import sys
from pathlib import Path
import threading
import time

import lanes
import startup
import privacy210
import store
import workspace210
from startup_delay import DelaySchedule, candidate, MAX_APPS

KEY = "local_startup_delays"
_SIGNIN_KEY = "local_startup_signin"
DELAYS = (30, 60, 120)
_lock = threading.RLock()
_stop = threading.Event()
_started = False
_link = None
_outcome = {}
_review = {}


class _SessionInfo(ctypes.Structure):
    # WTSINFOW, wtsapi32.h. The strings are padding here, never read or stored.
    _fields_ = [("state", w.DWORD), ("session", w.DWORD), ("counters", w.DWORD * 6),
                ("unused", w.WCHAR * (32 + 17 + 21)), ("connect", ctypes.c_longlong),
                ("disconnect", ctypes.c_longlong), ("last_input", ctypes.c_longlong),
                ("logon", ctypes.c_longlong), ("current", ctypes.c_longlong)]


def _sign_in():
    """A session number may be reused after sign-out. Pair it with the last logon."""
    api = ctypes.WinDLL("wtsapi32", winmode=0x800)
    query = api.WTSQuerySessionInformationW
    query.argtypes = [w.HANDLE, w.DWORD, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p),
                      ctypes.POINTER(w.DWORD)]
    api.WTSFreeMemory.argtypes = [ctypes.c_void_p]
    api.WTSFreeMemory.restype = None
    data, length = ctypes.c_void_p(), w.DWORD()
    # WTS_CURRENT_SESSION, WTSSessionInfo
    if not query(None, 0xFFFFFFFF, 24, ctypes.byref(data), ctypes.byref(length)):
        return None
    try:
        if data.value and length.value >= ctypes.sizeof(_SessionInfo):
            info = _SessionInfo.from_address(data.value)
            if info.state == 0 and 0 < info.session < 0xFFFFFFFF and info.logon > 0:
                return info.session, info.logon
    finally:
        if data.value:
            api.WTSFreeMemory(data)
    return None


def _claim_sign_in():
    """Atomically consume the timer opportunity before any app can start."""
    current = _sign_in()
    if not current:
        return False
    session, logon = current
    # Keep one opaque marker per Windows session number. Separate sessions may
    # use the same profile concurrently. Reconnect and process restart keep it.
    marker = hashlib.sha256(f"{session}/{logon}".encode("ascii")).hexdigest()
    with store._db() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT value FROM settings WHERE key=?", (_SIGNIN_KEY,)).fetchone()
        claims = json.loads(row[0]) if row else {}
        if (type(claims) is not dict or claims.get(str(session)) == marker
                or any(not key.isdecimal() or type(value) is not str or len(value) != 64
                       or any(ch not in "0123456789abcdef" for ch in value)
                       for key, value in claims.items())):
            return False
        claims[str(session)] = marker
        con.execute("INSERT OR REPLACE INTO settings (key,value,updated) VALUES (?,?,?)",
                    (_SIGNIN_KEY, json.dumps(claims), time.time()))
    return True


def _binary(path):
    kind = w.DWORD()
    get_type = ctypes.WinDLL("kernel32", winmode=0x800).GetBinaryTypeW
    get_type.argtypes = [w.LPCWSTR, ctypes.POINTER(w.DWORD)]
    return bool(get_type(str(path), ctypes.byref(kind)) and kind.value in (0, 6))


@contextmanager
def _verified_target(path):
    with workspace210._checked_exe(path) as (exe, stamp):
        if not _binary(exe):
            raise ValueError("Choose a Windows application, not a renamed file or library.")
        yield exe, stamp


def _saved():
    data = store.get(KEY, {})
    if type(data) is not dict or len(data) > MAX_APPS:
        raise ValueError("The local delay list could not be read.")
    for key, row in data.items():
        if (type(key) is not str or type(row) is not dict or type(row.get("delay")) is not int
                or row["delay"] not in DELAYS or type(row.get("name")) is not str
                or type(row.get("path")) is not str or type(row.get("stamp")) is not list
                or len(row["stamp"]) != 6):
            raise ValueError("Invalid local startup delay. Automatic launch skipped.")
    return data


def _token(row, saved):
    # Bind the review to both the startup row and the previous delay choice.
    blob = json.dumps([row, saved], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("ascii")).hexdigest()


def _state(group, name):
    return privacy210._startup_state(startup.HK["HKCU"], group, name)


def _eligible(row):
    path = candidate(row)
    _, group, name = row["id"].split("|", 2)
    if _state(group, name) != "Disabled":
        raise ValueError("Windows did not confirm this app is disabled.")
    return path


def _reason(row):
    try:
        if row.get("locked") or row.get("admin"):
            return "Protected or all-users entry."
        candidate(dict(row, on=False))
        if row.get("on"):
            return "Turn off Windows startup first to use a delay."
        _eligible(row)
        return ""
    except ValueError as exc:
        return str(exc)


def _one(key, entries):
    matches = [r for r in entries if r["id"].casefold() == key.casefold()]
    if not matches:
        return None
    if len(matches) != 1 or matches[0]["id"] != key:
        raise ValueError("Multiple startup items match this name. Refresh the list.")
    return matches[0]


def listing():
    with _lock:
        rows = startup.apps()
        try:
            saved = _saved()
        except ValueError:
            return [dict(row, delay=0, delay_reason="Delay settings cannot be read.") for row in rows]
        items = []
        for row in rows:
            key = row["id"]
            old = saved.get(key)
            status = _outcome.get(key, "")
            if old and not _reason(row) and (old["path"] != candidate(row) or old["name"] != row["name"]):
                status = "Entry changed. Review again."
            items.append(dict(row, delay=old["delay"] if old else 0,
                              delay_token=_token(row, old), delay_reason=_reason(row),
                              delay_status=status))
        for key, old in saved.items():
            if not any(row["id"] == key for row in rows):
                items.append(dict(id=key, name=old["name"], where="Missing", command="", locked=True,
                                  admin=False, on=False, missing=True, delay=old["delay"],
                                  delay_reason="Entry missing. Remove its delay.", delay_token=_token(None, old),
                                  delay_status="Skipped"))
        return items


def prepare(key, seconds, token):
    """Check the executable before the confirmation prompt. Retain one review per row."""
    if type(key) is not str or type(seconds) is not int or seconds not in DELAYS:
        raise ValueError("Choose a listed app and delay.")
    with _lock:
        row = _one(key, startup.apps())
        if token != _token(row, _saved().get(key)):
            raise ValueError("Refresh the startup list before review.")
        path = _eligible(row)
        with _verified_target(path) as (_, stamp):
            approval = secrets.token_hex(16)
            if key not in _review and len(_review) >= 8:
                del _review[next(iter(_review))]
            _review[key] = (approval, token, seconds, stamp, time.monotonic() + 180)
            return approval


def configure(key, seconds, token):
    if type(key) is not str or not key or type(seconds) is not int or seconds not in (0, *DELAYS):
        raise ValueError("Choose a listed app and delay.")
    with _lock:
        saved = _saved()
        rows = startup.apps()
        row = _one(key, rows) if seconds else next((r for r in rows if r["id"] == key), None)
        review = _review.pop(key, None)
        if seconds:
            if not review or token != review[0] or seconds != review[2] or time.monotonic() >= review[4]:
                raise ValueError("Review the startup entry again before saving.")
            token = review[1]
        if token != _token(row, saved.get(key)):
            raise ValueError("The entry changed. Refresh Startup and review it again.")
        if not seconds:
            saved.pop(key, None)
        else:
            path = _eligible(row)
            with _verified_target(path) as (_, stamp):
                if stamp != review[3] or _one(key, startup.apps()) != row:
                    raise ValueError("The startup entry changed during verification.")
                saved[key] = dict(name=row["name"], delay=seconds, path=path, stamp=stamp, revision=secrets.token_hex(16))
                if len(saved) > MAX_APPS:
                    raise ValueError("Choose up to eight delayed apps.")
                names = [ntpath.basename(v["path"]).casefold() for v in saved.values()]
                files = [tuple(v["stamp"][:3]) for v in saved.values()]
                if len(set(names)) != len(names) or len(set(files)) != len(files):
                    raise ValueError("Choose each app only once.")
                DelaySchedule(rows, {key: seconds}, {path: stamp})
        store.put(KEY, saved)
        _outcome.pop(key, None)
        return True


def shortcut_ready(link):
    try:
        if (not link or link.suffix.casefold() != ".lnk" or link.is_symlink() or not link.is_file()
                or _state("StartupFolder", link.name) != "Enabled"):
            return False
        import sound_modes  # Register bundled comtypes.
        import comtypes
        from comtypes.persist import IPersistFile
        from comtypes.shelllink import ShellLink, IShellLinkW
        comtypes.CoInitialize()
        try:
            shortcut = comtypes.CoCreateInstance(ShellLink._reg_clsid_, interface=IShellLinkW)
            shortcut.QueryInterface(IPersistFile).Load(str(link), 0)
            target = shortcut.GetPath(0)
            args = shortcut.GetArguments()
            del shortcut
            # Accept only the exact forms emitted by make_shortcut and Setup.
            if not target or len(target) >= 259 or len(args) >= 1023:
                return False
            if getattr(sys, "frozen", False):
                return (Path(target) == Path(sys.executable) and Path(target).is_file()
                        and args == "--min --sign-in")
            pythonw = Path(sys.executable).with_name("pythonw.exe")
            entry = Path(__file__).absolute().with_name("lanes_app.pyw")
            expected = f'"{entry.resolve()}" --min --sign-in'
            installed = f'-B "{entry}" --min --sign-in'
            return (Path(target) == pythonw and pythonw.is_file() and entry.is_file()
                    and args in (expected, installed, "-B " + expected))
        finally:
            comtypes.CoUninitialize()
    except Exception:
        return False


def _allowed():
    # Never launch a per-user startup entry with an elevated Lanes token.
    return (not _stop.is_set() and not ctypes.windll.shell32.IsUserAnAdmin()
            and not ctypes.windll.user32.GetSystemMetrics(0x2000))


def _snapshot_names():
    """Read executable names without opening protected processes."""
    from ctypes import wintypes as w

    class Entry(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD),
                    ("heap", ctypes.c_size_t), ("module", w.DWORD), ("threads", w.DWORD),
                    ("parent", w.DWORD), ("priority", w.LONG), ("flags", w.DWORD),
                    ("name", w.WCHAR * 260)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    snapshot = kernel.CreateToolhelp32Snapshot
    snapshot.argtypes, snapshot.restype = [w.DWORD, w.DWORD], w.HANDLE
    first, next_entry = kernel.Process32FirstW, kernel.Process32NextW
    first.argtypes = next_entry.argtypes = [w.HANDLE, ctypes.POINTER(Entry)]
    kernel.CloseHandle.argtypes = [w.HANDLE]
    handle = snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if handle in (None, w.HANDLE(-1).value):
        return {}
    try:
        entry = Entry(size=ctypes.sizeof(Entry))
        names = {}
        if first(handle, ctypes.byref(entry)):
            while True:
                names[entry.pid] = entry.name
                if not next_entry(handle, ctypes.byref(entry)):
                    return names if ctypes.get_last_error() == 18 else {}  # ERROR_NO_MORE_FILES
        return {}
    finally:
        kernel.CloseHandle(handle)


def _running():
    running = lanes.by_name()
    if (not isinstance(running, dict) or not running
            or any(not isinstance(name, str) or (name and not name.strip())
                   or not isinstance(pids, list) or not pids
                   or any(type(pid) is not int or pid < 0 for pid in pids)
                   for name, pids in running.items())):
        return None
    pids = [pid for group in running.values() for pid in group]
    if len(set(pids)) != len(pids):
        # A process can appear under exactly one name in one snapshot.
        return None
    if "" not in running:
        return running
    # psutil can return an empty name for Secure System on Windows. Require
    # every anonymous PID to be accounted for and keep both sets of names.
    fallback = _snapshot_names()
    if not running[""] or not all(fallback.get(pid) for pid in running[""]):
        return None
    return [name for name in running if name] + list(fallback.values())


def _due(key, old, start):
    with _lock:
        if not _allowed() or _saved().get(key) != old:
            return "Cancelled"
        row = _one(key, startup.apps())
        path = _eligible(row)
        if old["path"] != path or old["name"] != row["name"]:
            return "Entry changed. Review again."
        selected = {key: old["delay"]}
        plan = DelaySchedule([row], selected, {path: old["stamp"]})
    with _verified_target(path) as (exe, stamp):
        with _lock:
            elapsed = int(time.monotonic() - start)
            if elapsed > old["delay"] + 20:
                return "Skipped after the launch window"
            if _saved().get(key) != old or not _allowed():
                return "Cancelled"
            if _link is not None and not shortcut_ready(_link):
                return "Cancelled"
            result = plan.take_due(elapsed, rows=startup.apps(), selected=selected,
                                   verified={path: stamp}, running=_running())
            if not result or result[0]["state"] != "due":
                if result and result[0]["state"] == "already_running":
                    return "Already running"
                return "Skipped. Review the startup item again."
            if not _allowed() or _saved().get(key) != old:
                return "Cancelled"
            latest = _one(key, startup.apps())
            if latest != row or _eligible(latest) != path:
                return "Skipped. Entry changed."
            # Process enumeration and the last startup scan can block. A
            # shortcut or preference withdrawn meanwhile cancels this launch.
            if _link is not None and not shortcut_ready(_link):
                return "Cancelled"
            if _saved().get(key) != old:
                return "Cancelled"
            if int(time.monotonic() - start) > old["delay"] + 20:
                return "Skipped after the launch window"
            if not _allowed():
                return "Cancelled"
            workspace210._start(exe)
            return "Started"


def _run(saved, start):
    for key, old in sorted(saved.items(), key=lambda pair: pair[1]["delay"]):
        if _stop.wait(max(0, start + old["delay"] - time.monotonic())):
            return
        try:
            status = _due(key, old, start)
        except Exception:
            status = "Skipped. The app or startup entry could not be verified."
        with _lock:
            if status != "Cancelled":
                _outcome[key] = status


def boot(link):
    global _started, _link
    with _lock:
        if _started or _stop.is_set():
            return
        _started = True
        _link = link
        saved = _saved()
        if not saved or not _allowed() or not shortcut_ready(link):
            return
        if not _claim_sign_in():
            for key in saved:
                _outcome[key] = "Skipped. Sign-in unavailable or already handled."
            return
        if _allowed():
            threading.Thread(target=_run, args=(saved, time.monotonic()),
                             name="LanesStartupDelay", daemon=True).start()


def stop():
    _stop.set()
