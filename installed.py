"""Installed apps with their sizes: the same list as Settings > Apps > Installed apps (Windows' Uninstall entries for
this PC and this user), with each app's size, publisher, version and install date.

Sizes: the size an app gave Windows when it installed, or, where it gave none, its folder measured by Lanes in the
background (links and junctions not followed). Uninstall runs the app's own uninstaller, the same command Windows
runs, after the user says yes in Lanes; the uninstaller then asks its own questions.

Riot Vanguard and other anti-cheat are never listed. Riot Client and VALORANT are listed by name with nothing to
press, and their folders are never read, not even for a size."""
import ctypes
import os, re, stat, subprocess, threading, time, winreg

import store
from cleaner import _never_name

UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
VIEWS = [("HKLM64", winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY), ("HKLM32", winreg.HKEY_LOCAL_MACHINE,
         winreg.KEY_WOW64_32KEY), ("HKCU", winreg.HKEY_CURRENT_USER, 0)]
HIDE = ("vanguard", "anti-cheat", "anticheat", "easyanticheat", "easy anti-cheat", "battleye", "faceit ac",
        "faceit anti", "punkbuster", "ricochet", "javelin", "gameguard", "xigncode", "nprotect")
RIOT = re.compile(r"\briot\b|valorant|vanguard|faceit|easy[ _-]?anti[ _-]?cheat|battleye|beservice|eaanticheat|\beac\b|\bdrivers?\b", re.I)  # whole word: "Patriot" isn't Riot
REPARSE = 0x400
MEASURE_MAX_S = 20       # one folder is measured for at most this long
_SIZES = {}              # install folder (lower) -> [bytes, when measured, complete]
_JOB = {"running": False, "left": 0}
_LOCK = threading.Lock()


def _val(k, name):
    try:
        return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None


# Query into caller-owned storage. QueryValueEx allocates for the complete
# registry value before Python can check its type or size.
_query_metadata = ctypes.WinDLL("advapi32").RegQueryValueExW
_query_metadata.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_void_p,
                            ctypes.POINTER(ctypes.c_ulong), ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong))
_query_metadata.restype = ctypes.c_long


def _metadata_val(key, name):
    data = ctypes.create_string_buffer(1024)
    size, kind = ctypes.c_ulong(len(data)), ctypes.c_ulong()
    status = _query_metadata(int(key), name, None, ctypes.byref(kind), data, ctypes.byref(size))
    if status == 2:  # ERROR_FILE_NOT_FOUND
        return None
    if status:
        raise ctypes.WinError(status)
    raw = data.raw[:size.value]
    if name in ("NoRemove", "SystemComponent") and kind.value == winreg.REG_DWORD and len(raw) == 4:
        return int.from_bytes(raw, "little")
    if kind.value in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
        try:
            text = raw.decode("utf-16-le").removesuffix("\0")
        except UnicodeError as exc:
            raise OSError("Invalid registry text") from exc
        if "\0" not in text:
            return text
    raise OSError("Unexpected registry metadata type or format")


def is_riot(name, publisher, path=""):
    low = f"{name} {publisher}".lower()
    return bool(RIOT.search(low)) or any(_never_name(x) for x in str(path).replace("/", "\\").split("\\") if x)


def hidden(name, publisher=""):
    low = f"{name} {publisher}".lower()
    return any(h in low for h in HIDE)


def _icon_path(raw):
    """DisplayIcon is "path,index" or a quoted path; Lanes shows the logo of an .exe or .ico only."""
    s = str(raw or "").strip().strip('"')
    if "," in s and not os.path.isfile(s):
        s = s.rsplit(",", 1)[0].strip().strip('"')
    return s if s.lower().endswith((".exe", ".ico")) and os.path.isfile(s) else ""


def read_entries():
    """Every visible Uninstall entry: [{id, name, publisher, version, date, est, folder, icon, uninstall, ...}]."""
    return _read_entries()[0]


def read_replacement_inventory():
    """Bounded, read-only desktop app metadata and whether the scan was incomplete."""
    return _read_entries(metadata_only=True)


def _read_entries(metadata_only=False):
    value = _metadata_val if metadata_only else _val
    out, seen, incomplete = [], set(), False
    for view, hive, flag in VIEWS:
        try:
            root = winreg.OpenKey(hive, UNINSTALL, 0, winreg.KEY_READ | flag)
        except FileNotFoundError:
            continue
        except OSError:
            incomplete = True
            continue
        with root:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, i)
                except OSError as exc:
                    incomplete |= getattr(exc, "winerror", None) != 259  # ERROR_NO_MORE_ITEMS
                    break
                if metadata_only and i == 2048:
                    incomplete = True
                    break
                i += 1
                try:
                    child = winreg.OpenKey(root, sub, 0, winreg.KEY_READ | flag) if metadata_only else winreg.OpenKey(root, sub)
                    with child as k:
                        name = value(k, "DisplayName")
                        if not name or value(k, "SystemComponent") == 1 or value(k, "ParentKeyName") \
                                or str(value(k, "ReleaseType") or "").lower() in ("security update", "update rollup", "hotfix"):
                            continue
                        publisher, version = value(k, "Publisher"), value(k, "DisplayVersion")
                        if metadata_only and (not isinstance(name, str) or len(name) > 240 or
                                (publisher is not None and (not isinstance(publisher, str) or len(publisher) > 240))):
                            incomplete = True
                            continue
                        if metadata_only and (not isinstance(version, str) or len(version) > 80):
                            version = ""
                        e = {"name": str(name).strip(), "publisher": str(publisher or "").strip(),
                             "version": str(version or "").strip(), "noremove": value(k, "NoRemove") == 1}
                        if not metadata_only:
                            estimate = _val(k, "EstimatedSize")
                            e.update({
                                "id": f"{view}|{sub}", "date": str(_val(k, "InstallDate") or "").strip(),
                                "est": estimate * 1024 if isinstance(estimate, int) else 0,
                                "folder": str(_val(k, "InstallLocation") or "").strip().strip('"'),
                                "icon_raw": _val(k, "DisplayIcon"),
                                "uninstall": str(_val(k, "UninstallString") or "").strip(),
                                "user": view == "HKCU",
                            })
                except OSError:
                    incomplete = True
                    continue
                if hidden(e["name"], e["publisher"]):
                    continue
                dup = (e["name"].lower(), e["version"])
                if metadata_only:
                    dup += (e["publisher"].lower(), e["noremove"])
                if dup in seen:  # the same app registered for both views
                    continue
                seen.add(dup)
                out.append(e)
    return out, incomplete


def _folder_size(path, deadline):
    total, stack, complete = 0, [path], True
    while stack:
        if time.monotonic() > deadline:
            return total, False
        d = stack.pop()
        try:
            it = os.scandir(d)
        except OSError:
            complete = False
            continue
        with it:
            for e in it:
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                if stat.S_ISDIR(st.st_mode):
                    if not st.st_file_attributes & REPARSE and not _never_name(e.name):
                        stack.append(e.path)
                elif not _never_name(e.name):
                    total += st.st_size
    return total, complete


def _measure(folders):
    try:
        for f in folders:
            n, ok = _folder_size(f, time.monotonic() + MEASURE_MAX_S)
            with _LOCK:
                _SIZES[f.lower()] = [n, time.time(), ok]
                _JOB["left"] -= 1
        store.put("app_sizes", {k: v for k, v in _SIZES.items() if time.time() - v[1] < 30 * 86400})
    finally:
        _JOB["running"] = False


def icon_id(e):
    """The id app_icons() knows this entry's logo by, or ""."""
    import lanes, hashlib
    p = "" if is_riot(e["name"], e["publisher"], e["folder"]) else _icon_path(e["icon_raw"])
    if not p:
        return ""
    ico = hashlib.md5(p.encode("utf-8", "replace")).hexdigest()[:12]
    lanes._ICON_SRC[ico] = p
    return ico


def can_uninstall(e):
    return bool(e["uninstall"]) and not e["noremove"] and not is_riot(e["name"], e["publisher"], e["folder"])


def listing():
    """{"apps": [...], "measuring": folders left, "total": bytes}. Apps without a size from the installer get their
    folder measured in the background; the page asks again to pick the sizes up."""
    if not _SIZES:
        _SIZES.update(store.get("app_sizes") or {})
    apps, todo = [], []
    for e in read_entries():
        riot = is_riot(e["name"], e["publisher"], e["folder"])
        folder = e["folder"] if e["folder"] and not riot and os.path.isdir(e["folder"]) else ""
        size, how = e["est"], "installer" if e["est"] else ""
        m = _SIZES.get(folder.lower()) if folder else None
        if m and (not size or m[2]):
            size, how = m[0], "measured" if m[2] else "partial"
        elif folder and not size and not m:
            todo.append(folder)
        apps.append({"id": e["id"], "name": e["name"], "publisher": e["publisher"], "version": e["version"],
                     "date": e["date"] if len(e["date"]) == 8 and e["date"].isdigit() else "", "size": size, "how": how,
                     "folder": folder, "ico": icon_id(e), "riot": riot,
                     "can_uninstall": can_uninstall(e)})
    import storeapps
    rows, loading = storeapps.rows()
    for a in rows or []:
        m = _SIZES.get(a["folder"].lower()) if a["folder"] else None
        if a["folder"] and not m:
            todo.append(a["folder"])
        apps.append({"id": a["id"], "name": a["name"], "publisher": "Store app", "version": a["version"], "date": "",
                     "size": m[0] if m else 0, "how": ("measured" if m[2] else "partial") if m else "", "folder": a["folder"],
                     "ico": "", "riot": False, "store": True, "can_uninstall": a["can_uninstall"]})
    with _LOCK:
        if todo and not _JOB["running"]:
            _JOB.update(running=True, left=len(todo))
            threading.Thread(target=_measure, args=(todo,), daemon=True).start()
    apps.sort(key=lambda a: -(a["size"] or 0))
    return {"apps": apps, "measuring": _JOB["left"] if _JOB["running"] else 0,
            "store_loading": loading, "store_ok": rows is not None,
            "total": sum(a["size"] or 0 for a in apps)}


def _find(app_id):
    for e in read_entries():
        if e["id"] == app_id:
            return e
    return None


def uninstall(app_id):
    """Run an app's own uninstaller, looked up again from Windows by its id (the page never sends a command).
    Returns "" when it started, else why not."""
    if str(app_id).startswith("STORE|"):
        import storeapps
        return storeapps.remove(app_id)
    e = _find(str(app_id))
    if not e:
        return "Windows doesn't list that app any more."
    if is_riot(e["name"], e["publisher"], e["folder"]):
        return "Lanes leaves Riot and other protected software alone. Use Windows Settings to remove them."
    if e["noremove"] or not e["uninstall"]:
        return "This app has no uninstaller. Windows Settings may still offer to remove it."
    cmd = e["uninstall"]
    import leftovers
    try:
        subprocess.Popen(cmd, close_fds=True)  # the same command line Windows starts
        leftovers.note(e)
        return ""
    except OSError as err:
        if getattr(err, "winerror", 0) != 740:  # 740: it needs admin, so Windows asks first
            return "Windows couldn't start its uninstaller."
    exe, args = _split(cmd)
    import ctypes
    r = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, args or None, None, 1)
    if r > 32:
        leftovers.note(e)
    return "" if r > 32 else "The uninstaller wasn't started." if r == 5 else "Windows couldn't start its uninstaller."


def _split(cmd):
    """'"C:\\x y\\un.exe" /S' -> ('C:\\x y\\un.exe', '/S'); also unquoted paths with spaces, as Windows reads them."""
    cmd = cmd.strip()
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        return (cmd[1:end], cmd[end + 1:].strip()) if end > 0 else (cmd.strip('"'), "")
    low = cmd.lower()
    for ext in (".exe", ".cmd", ".bat"):
        i = low.find(ext + " ")
        if i > 0:
            return cmd[:i + len(ext)], cmd[i + len(ext) + 1:].strip()
    return cmd, ""


def open_folder(app_id):
    e = _find(str(app_id))
    if not e or not e["folder"] or is_riot(e["name"], e["publisher"], e["folder"]) or not os.path.isdir(e["folder"]):
        return False
    os.startfile(e["folder"])
    return True
