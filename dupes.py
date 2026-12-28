"""Duplicate files: files with exactly the same content in a folder or drive, so the extra copies can go.

How: list every file with the system's directory listing, keep the sizes that occur more than once, compare the
first 64 KB of those, then the whole file (BLAKE2b) of what still matches. Only byte-for-byte copies are shown.
Two names for the same file on disk (hard links) aren't copies and aren't shown.

Never read: links and junctions, Windows' own folders, the Recycle Bin, Riot, Vanguard and Valorant folders, and
cloud files that aren't on this PC (OneDrive "online-only" files would otherwise be downloaded).

The only change Lanes makes is the one the user asks for: one copy moved to the Recycle Bin, from where it can be
put back. The last copy in a group can never be moved, and a file is checked again just before it is moved."""
import ctypes, hashlib, os, stat, threading, time
from ctypes import wintypes
from pathlib import Path

from cleaner import _never_name

REPARSE = 0x400
SYSTEM = 0x4
OFFLINE = 0x1000
RECALL_OPEN, RECALL_ACCESS = 0x40000, 0x400000   # cloud placeholders: reading them would download them
SKIP_DIRS = {"$recycle.bin", "system volume information", "$windows.~bt", "$windows.~ws", "windows.old",
             "$sysreset", "recovery", "config.msi", "msocache"}
HEAD = 64 * 1024
MAX_GROUPS = 400
_S = {"scan": None}
_LOCK = threading.Lock()
_RECYCLE = threading.Lock()


def _skip_dir(name, path, windir):
    low = name.lower()
    return low in SKIP_DIRS or _never_name(name) or os.path.normcase(path) == windir


def _hash(path, head=False, cancel=None):
    h = hashlib.blake2b(digest_size=20)
    with open(path, "rb", buffering=0) as f:
        if head:
            h.update(f.read(HEAD))
        else:
            while True:
                if cancel is not None and cancel.is_set():
                    raise InterruptedError
                b = f.read(1 << 20)
                if not b:
                    break
                h.update(b)
    return h.hexdigest()


def _list(scan):
    """Walk the folder; returns {size: [(path, mtime)]} for files at or over the minimum size."""
    windir = os.path.normcase(os.environ.get("SystemRoot") or r"C:\Windows")
    by_size, stack, cancel = {}, [scan["root"]], scan["_cancel"]
    while stack and not cancel.is_set():
        d = stack.pop()
        scan["current"] = d
        try:
            it = os.scandir(d)
        except OSError:
            scan["denied"] += 1
            continue
        with it:
            for e in it:
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                attr = st.st_file_attributes
                if stat.S_ISDIR(st.st_mode):
                    if not attr & REPARSE and not _skip_dir(e.name, e.path, windir):
                        stack.append(e.path)
                    continue
                if attr & (REPARSE | SYSTEM | OFFLINE | RECALL_OPEN | RECALL_ACCESS) or _never_name(e.name):
                    if attr & (OFFLINE | RECALL_OPEN | RECALL_ACCESS):
                        scan["cloud"] += 1
                    continue
                scan["files"] += 1
                if st.st_size >= scan["min"]:
                    by_size.setdefault(st.st_size, []).append((e.path, st.st_mtime))
    return by_size


def _split(scan, groups, head):
    """Split each group of same-size files by a hash of their start (head) or whole content."""
    out, cancel = [], scan["_cancel"]
    for size, items in groups:
        by = {}
        for it in items:
            if cancel.is_set():
                return out
            try:
                k = _hash(it[0], head, cancel)
            except InterruptedError:
                return out
            except OSError:
                continue
            scan["hashed"] += HEAD if head else size
            by.setdefault(k, []).append(it)
        out += [(size, v, k) for k, v in by.items() if len(v) > 1]
    return out


def _run(scan):
    try:
        by_size = _list(scan)
        groups = []
        for size, items in by_size.items():
            if len(items) < 2:
                continue
            one = {}
            for p, m in items:  # hard links: one file with two names (a listing doesn't say; os.stat does)
                try:
                    st = os.stat(p)
                    one.setdefault((st.st_dev, st.st_ino) if st.st_ino else p, (p, m))
                except OSError:
                    continue
            if len(one) > 1:
                groups.append((size, list(one.values())))
        scan["phase"] = "compare"
        scan["to_hash"] = sum(size * len(v) for size, v in groups)
        first = _split(scan, [(s, v) for s, v in groups if s > HEAD], head=True)
        whole = [(s, v) for s, v in groups if s <= HEAD]
        full = _split(scan, whole + [(s, v) for s, v, _ in first], head=False)
        full.sort(key=lambda g: -(g[0] * (len(g[1]) - 1)))
        scan["groups"] = [{"size": s, "hash": k, "files": [{"path": p, "mtime": round(m)} for p, m in
                                                            sorted(v, key=lambda x: x[1])]} for s, v, k in full[:MAX_GROUPS]]
        scan["more"] = max(0, len(full) - MAX_GROUPS)
        scan["extra"] = sum(s * (len(v) - 1) for s, v, _ in full)
    except Exception as e:  # never leave the page waiting
        scan["error"] = f"The search stopped: {e}"
    finally:
        scan.update(running=False, done=True, elapsed=round(time.monotonic() - scan["_t0"], 1),
                    cancelled=scan["_cancel"].is_set())


def start(root, min_bytes=1 << 20):
    root = str(Path(str(root)))
    if len(root) == 2 and root[1] == ":":
        root += "\\"
    if not os.path.isdir(root):
        raise ValueError("That drive or folder isn't there.")
    if any(_never_name(x) for x in Path(root).parts):
        raise ValueError("Lanes doesn't look inside Riot's folders.")
    windir = os.path.normcase(os.environ.get("SystemRoot", r"C:\Windows"))
    if os.path.normcase(os.path.realpath(root) + "\\").startswith(windir + "\\"):
        raise ValueError("Those are Windows' own files. Pick another folder.")
    with _LOCK:
        s = _S["scan"]
        if s and s["running"]:
            return status()
        _S["scan"] = s = {"root": root, "min": max(1, int(min_bytes)), "running": True, "done": False, "phase": "list",
                          "files": 0, "denied": 0, "cloud": 0, "hashed": 0, "to_hash": 0, "current": root, "groups": [],
                          "more": 0, "extra": 0, "error": None, "elapsed": 0, "cancelled": False,
                          "_cancel": threading.Event(), "_t0": time.monotonic()}
    try:
        threading.Thread(target=_run, args=(s,), daemon=True, name="dupes").start()
    except (RuntimeError, OSError):
        s.update(running=False, done=True, error="The search couldn't start. Try again.")
    return status()


def cancel():
    s = _S["scan"]
    if s:
        s["_cancel"].set()
    return bool(s)


def status():
    s = _S["scan"]
    if not s:
        return None
    out = {k: v for k, v in s.items() if not k.startswith("_") and k != "groups"}
    out["elapsed"] = s["elapsed"] if s["done"] else round(time.monotonic() - s["_t0"], 1)
    out["n_groups"] = len(s["groups"])
    return out


def result():
    s = _S["scan"]
    if not s or not s["done"]:
        return None
    gs = []
    for g in s["groups"]:
        files = [f | {"gone": not os.path.exists(f["path"])} for f in g["files"]]
        if sum(1 for f in files if not f["gone"]) > 1:
            gs.append({"size": g["size"], "files": files})
    return {"groups": gs, "status": status()}


def _in_result(path):
    s = _S["scan"]
    if not s or not s["done"]:
        return None
    key = os.path.normcase(str(path))
    for g in s["groups"]:
        if any(os.path.normcase(f["path"]) == key for f in g["files"]):
            return g
    return None


def reveal(path):
    if not _in_result(path) or not os.path.exists(str(path)):
        return False
    import subprocess
    subprocess.Popen(["explorer.exe", "/select,", str(path)])
    return True


class _SHFILEOP(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]


FO_DELETE = 3
FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI, FOF_WANTNUKEWARNING = 0x4, 0x10, 0x40, 0x400, 0x4000


def to_recycle_bin(path, ask_windows=False):
    """Move one file or folder to the Recycle Bin. If Windows can't recycle it, it asks before deleting it for good.
    ask_windows: Windows may also show its own administrator question (needed in program folders)."""
    quiet = 0 if ask_windows else FOF_SILENT | FOF_NOERRORUI
    op = _SHFILEOP(None, FO_DELETE, str(path) + "\0\0", None,
                   FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_WANTNUKEWARNING | quiet, False, None, None)
    com = ctypes.windll.ole32.CoInitializeEx(None, 2) if ask_windows else -1  # the question is a COM window
    try:
        r = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    finally:
        if com >= 0:
            ctypes.windll.ole32.CoUninitialize()
    return r == 0 and not op.fAnyOperationsAborted and not os.path.exists(str(path))


def recycle(path):
    """Move one copy to the Recycle Bin. "" when done, else why not. Checks first: it is in the last result, it isn't
    the group's last copy, and its content still matches the others."""
    with _RECYCLE:
        return _recycle(str(path))


def _recycle(path):
    g = _in_result(path)
    if not g:
        return "Lanes only moves files from its last search. Search again."
    if any(_never_name(x) for x in Path(path).parts):
        return "Lanes leaves Riot's files alone."
    import tobin
    if tobin.kept(path):
        return "It's on your keep list."
    if why := tobin.bin_refuses(path, g["size"]):
        return why
    others = [f["path"] for f in g["files"] if os.path.normcase(f["path"]) != os.path.normcase(path)
              and os.path.exists(f["path"])]
    if not others:
        return "This is the last copy, so Lanes keeps it."
    try:
        if os.path.getsize(path) != g["size"] or _hash(path) != g["hash"]:
            return "This file changed since the search, so Lanes left it. Search again."
        if not any(os.path.getsize(o) == g["size"] and _hash(o) == g["hash"] for o in others):
            return "The other copies changed since the search, so Lanes kept this one. Search again."
    except OSError:
        return "Windows didn't let Lanes read the file."
    return "" if to_recycle_bin(path) else "Windows didn't move it to the Recycle Bin."
