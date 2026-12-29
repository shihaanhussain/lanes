"""The one door to the Recycle Bin for the storage map, project junk, old installers and uninstall leftovers.

refuse(path) says why a file or folder must stay ("" when it may go). move(path) checks that again and then moves it
to the Recycle Bin. Lanes never deletes these for good: what the Recycle Bin can't take is left where it is.

Always left alone: whole drives, Windows, program folders, installed apps (uninstall those), the profile and its
standard folders, Lanes itself, links, Riot and other anti-cheat, and the user's keep list."""
import ctypes, os, stat, threading, time, winreg
from ctypes import wintypes
from contextlib import ExitStack
from pathlib import Path

import cleaner, store
from cleaner import REPARSE, _never, _never_name

SYSTEM = 0x4
CHECK_S = 25  # a folder is looked through for at most this long before it may go
TOP_SYSTEM = {"windows", "program files", "program files (x86)", "programdata", "$recycle.bin", "recovery", "boot", "efi",
              "system volume information", "windowsapps", "wpsystem", "$winreagent", "$windows.~bt", "$windows.~ws",
              "$sysreset", "windows.old", "config.msi", "msocache", "perflogs", "documents and settings"}
ROOT_FILES = {"users", "pagefile.sys", "hiberfil.sys", "swapfile.sys", "dumpstack.log", "dumpstack.log.tmp", "bootmgr", "bootnxt"}
HOME_DIRS = ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos", "Saved Games", "Contacts", "Favorites",
             "Links", "Searches", "AppData", "AppData/Local", "AppData/Roaming", "AppData/LocalLow", "AppData/Local/Temp")
APP_TREES = ("AppData/Local/Programs", "AppData/Local/Packages", "AppData/Local/Microsoft", "AppData/Roaming/Microsoft",
             "AppData/Local/Lanes")


def norm(p):
    return os.path.normcase(os.path.abspath(str(p))).rstrip("\\")


def inside(p, root):
    """p is root or somewhere under it (both from norm)."""
    return p == root or p.startswith(root + "\\")


# ---------- keep list ----------
_KEEP_LOCK = threading.Lock()


def keep_list():
    return [p for p in (store.get("keep_list") or []) if isinstance(p, str)]


def keep_add(path):
    """Returns "" when added, else why not."""
    raw = str(path or "").strip().strip('"')
    if not os.path.isabs(raw) or not os.path.exists(raw):
        return "That file or folder isn't there."
    p = os.path.abspath(raw)
    if len(norm(p)) < 3:
        return "Pick a folder, not a whole drive."
    return _keep_add(p)


def _keep_add(path, limit=None):
    with _KEEP_LOCK:
        have = keep_list()
        if any(norm(p) == norm(path) for p in have):
            return "It's already on the list."
        if limit is not None and len(have) >= limit:
            return "The keep list is full. Remove an entry first."
        store.put("keep_list", have + [path])
    return ""


def _pin_keep_component(stack, path):
    """Hold the entry itself open through persistence. Deny write and delete sharing."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    # FILE_READ_DATA (FILE_LIST_DIRECTORY), FILE_SHARE_READ, OPEN_EXISTING.
    # OPEN_REPARSE_POINT and BACKUP_SEMANTICS open the directory itself.
    handle = create(path, 1, 1, None, 3, 0x00200000 | 0x02000000, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    stack.callback(close, handle)


def keep_file(path):
    """Protect a file chosen in the native picker. Check each component before going deeper."""
    error = "Pick an existing file on a local drive."
    if not isinstance(path, str) or not 3 < len(path) < 32767:
        return error
    drive, tail = os.path.splitdrive(path)
    if len(drive) != 2 or drive[0] not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz" or drive[1] != ":":
        return error
    parts = tail[1:].split("\\")
    if (not tail.startswith("\\") or "/" in tail or ":" in tail or len(parts) > 128
            or any(part in ("", ".", "..") or os.path.isreserved(part) for part in parts)):
        return error
    current = drive + "\\"
    if ctypes.windll.kernel32.GetDriveTypeW(current) != 3:
        return error
    with ExitStack() as stack:
        try:
            checked = []
            for part in parts:
                current = os.path.join(current, part)
                _pin_keep_component(stack, current)
                info = os.lstat(current)
                if info.st_file_attributes & REPARSE:
                    return error
                checked.append((current, info))
            if not stat.S_ISREG(info.st_mode):
                return error
            # Expand short names without resolving a newly inserted junction to
            # its target. Only the selected path may become a keep-list entry.
            buf = ctypes.create_unicode_buffer(32768)
            size = ctypes.windll.kernel32.GetLongPathNameW(current, buf, len(buf))
            if not 0 < size < len(buf):
                return error
            expanded = buf.value
            if os.path.splitdrive(expanded)[0].lower() != drive.lower():
                return error
            # Reject replacements during expansion, including a same-drive
            # junction and a file replaced under the original name.
            for component, before in checked:
                after = os.lstat(component)
                if after.st_file_attributes & REPARSE or not os.path.samestat(before, after):
                    return error
            if not os.path.samestat(info, os.lstat(expanded)):
                return error
        except (OSError, ValueError):
            return error
        return _keep_add(expanded, limit=1000)


def keep_remove(path):
    with _KEEP_LOCK:
        store.put("keep_list", [x for x in keep_list() if norm(x) != norm(path)])


def kept(path):
    """On the keep list, inside something on it, or holding something on it."""
    return cleaner.is_kept(path, keep_list())


# ---------- what must stay ----------
def _app_folders():
    """Folders of installed apps. An app that names a whole drive or the profile as its folder is ignored."""
    import installed
    home = norm(Path.home())
    out = []
    for e in installed.read_entries():
        f = e["folder"]
        if f and os.path.isabs(f):
            n = norm(f)
            if n.count("\\") >= 1 and not inside(home, n):
                out.append((n, e["name"]))
    return out


def refuse(path, programs=False):
    """Why this must stay, in plain words, or "". programs=True is for uninstall leftovers, which live in program
    folders by nature; leftovers.py has its own, stricter rules for those."""
    raw = str(path or "")
    if not os.path.isabs(raw) or raw.startswith(("\\\\", "//")) or ".." in Path(raw).parts:
        return "Lanes only moves files on this PC's own drives."
    try:
        st = os.lstat(raw)
    except OSError:
        return "It isn't there any more."
    p, real = norm(raw), norm(os.path.realpath(raw))
    if len(p) < 3 or len(real) < 3:
        return "That's a whole drive."
    if _never(raw) or _never(real):
        return "Lanes leaves Riot and other protected software alone."
    if st.st_file_attributes & REPARSE:
        return "It's a link to somewhere else, so Lanes leaves it."
    if st.st_file_attributes & SYSTEM:
        return "Windows marks this as a system file."
    if kept(raw) or kept(real):
        return "It's on your keep list."
    home = Path.home()
    trees = [norm(cleaner.WIN)] + [norm(home / t) for t in APP_TREES[1:]]
    if not programs:
        trees += [norm(cleaner.PDATA), norm(home / APP_TREES[0])]
    here = Path(__file__).resolve().parent
    own = [norm(here), norm(store.DB.parent)]
    exact = [norm(home)] + [norm(home / d) for d in HOME_DIRS] + [norm(home / t) for t in APP_TREES] \
        + [norm(os.environ[k]) for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial") if os.environ.get(k)]
    for x in {p, real}:
        parts = x.split("\\")
        if parts[1] in TOP_SYSTEM and not (programs and parts[1].startswith("program") and len(parts) > 2):
            return "It belongs to Windows or to installed programs."
        if any(inside(x, t) for t in trees):
            return "It belongs to Windows or to installed programs."
        if any(inside(x, o) or inside(o, x) for o in own):
            return "It holds Lanes' own files."
        if any(inside(e, x) for e in exact + trees):
            return "It holds your Windows folders."
        if os.path.dirname(x) == norm(home) and os.path.basename(x).startswith("ntuser"):
            return "It belongs to Windows or to installed programs."
    if not programs:
        for f, name in _app_folders():
            if inside(p, f) or inside(f, p):
                return f"It belongs to {name}. Uninstall that app instead."
    return ""


# ---------- the Recycle Bin ----------
def bin_limit(path):
    """(works, biggest item in bytes or None) for the Recycle Bin of this path's drive, as set in Windows."""
    root = os.path.splitdrive(os.path.abspath(str(path)))[0] + "\\"
    k = ctypes.windll.kernel32
    if k.GetDriveTypeW(root) != 3:  # DRIVE_FIXED: memory sticks and network drives have no Recycle Bin
        return False, None
    buf = ctypes.create_unicode_buffer(64)
    if not k.GetVolumeNameForVolumeMountPointW(root, buf, 64):
        return False, None
    guid = buf.value[buf.value.find("{"):buf.value.find("}") + 1]
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            rf"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume\{guid}") as key:
            def val(n):
                try:
                    return winreg.QueryValueEx(key, n)[0]
                except OSError:
                    return None
            cap = val("MaxCapacity")
            return val("NukeOnDelete") != 1, cap * 2 ** 20 if isinstance(cap, int) and cap else None
    except OSError:
        return True, None  # never changed: Windows' own default


def bin_refuses(path, size):
    works, cap = bin_limit(path)
    if not works:
        return "That drive has no Recycle Bin, so Lanes left it."
    if cap is not None and size > cap:
        return "It's bigger than the Recycle Bin on that drive, so Lanes left it."
    return ""


def measure(path):
    """(bytes, files, newest change, why it must stay or "")."""
    st = os.lstat(path)
    if not os.path.isdir(path):
        return st.st_size, 1, cleaner._age_time(st), ""
    size, files, newest, keep = cleaner._tree(str(path), time.time() + CHECK_S)
    return size, files, newest, "It holds protected files, or is too big to check first, so Lanes left it." if keep else ""


def move(path, programs=False, ask_windows=False):
    """Move one file or folder to the Recycle Bin: "" when done, else why not. ask_windows lets Windows show its own
    administrator question (program folders need it)."""
    import dupes
    path = os.path.abspath(str(path))
    why = refuse(path, programs)
    if why:
        return why
    try:
        size, _, _, why = measure(path)
    except OSError:
        return "Windows didn't let Lanes read it."
    why = why or bin_refuses(path, size)
    if why:
        return why
    if dupes.to_recycle_bin(path, ask_windows):
        return ""
    return "Windows didn't move it. A program may still be using it."
