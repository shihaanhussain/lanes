"""Storage map: what fills each drive, by folder, by file and by file type. Scanning only reads. The one change is the
one the user asks for: a file or folder moved to the Recycle Bin, through the checks in tobin.py.

Folders are walked with the system's directory listing (os.scandir), which gives each file's size without opening
it. Links and junctions are not followed, so nothing is counted twice and no loop is possible. Riot, Vanguard and
Valorant folders are never walked (the same names the cleaner leaves alone): they show as one item, not read."""
import heapq, os, stat, threading, time
from pathlib import Path

import psutil

from cleaner import _never_name

REPARSE = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT: a link, junction or cloud placeholder folder
TOP_FILES = 100
VIEW_MAX = 80

# node: [name, size, files, kids (dict name -> node) or None for a file, flag] ; flag "riot" | "denied" | ""
_SCANS = {}  # root -> scan dict
_LOCK = threading.Lock()


def drives():
    """Fixed and removable drives with their space. [{root, label, fs, total, used, free}] in GB."""
    out = []
    for p in psutil.disk_partitions(all=False):
        if "cdrom" in p.opts or not p.fstype:
            continue
        try:
            u = psutil.disk_usage(p.mountpoint)
        except OSError:
            continue
        label = ""
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(261)
            if ctypes.windll.kernel32.GetVolumeInformationW(p.mountpoint, buf, 261, None, None, None, None, 0):
                label = buf.value
        except Exception:
            pass
        out.append({"root": p.mountpoint, "label": label, "fs": p.fstype, "total": u.total, "used": u.used, "free": u.free,
                    "removable": "removable" in p.opts})
    return out


def _worker(q, scan, big, types):
    """Takes folders from the shared queue, lists them and puts their subfolders back, so every thread stays busy
    however uneven the drive is. Each folder's node is filled only by the thread that lists it."""
    cancel = scan["_cancel"]
    while True:
        job = q.get()
        if job is None:
            q.task_done()
            return
        d, node = job
        try:
            if cancel.is_set():
                continue
            scan["current"] = d
            try:
                it = os.scandir(d)
            except PermissionError:
                node[4] = "denied"
                scan["denied"] += 1
                continue
            except OSError:
                continue
            with it:
                for e in it:
                    try:
                        st = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if stat.S_ISDIR(st.st_mode):
                        if st.st_file_attributes & REPARSE:
                            continue  # a junction or link: what it points at is counted where it really lives
                        if _never_name(e.name):
                            node[3][e.name] = [e.name, 0, 0, {}, "riot"]
                            continue
                        kid = [e.name, 0, 0, {}, ""]
                        node[3][e.name] = kid
                        scan["dirs"] += 1
                        q.put((e.path, kid))
                    elif _never_name(e.name):
                        node[3][e.name] = [e.name, 0, 0, None, "riot"]  # listed by name only, never counted
                    else:
                        sz = st.st_size
                        node[3][e.name] = [e.name, sz, 1, None, ""]
                        scan["files"] += 1
                        scan["bytes"] += sz
                        ext = os.path.splitext(e.name)[1].lower() or "(none)"
                        types[ext] = types.get(ext, 0) + sz
                        if len(big) < TOP_FILES:
                            heapq.heappush(big, (sz, e.path))
                        elif sz > big[0][0]:
                            heapq.heapreplace(big, (sz, e.path))
        finally:
            q.task_done()


def _total(node):
    """Fill in folder sizes and file counts from the leaves up, without recursion."""
    order, stack = [], [node]
    while stack:
        n = stack.pop()
        order.append(n)
        if n[3]:
            stack.extend(k for k in n[3].values() if k[3] is not None)
    for n in reversed(order):
        if n[3] is not None:
            n[1] = sum(k[1] for k in n[3].values())
            n[2] = sum(k[2] for k in n[3].values())


def _run(scan):
    import queue
    root = scan["root"]
    if not os.path.isdir(root):
        scan.update(error="That drive or folder isn't there.", running=False, done=True)
        return
    tree = [root, 0, 0, {}, ""]
    q = queue.Queue()
    q.put((root, tree))
    n = min(12, max(4, os.cpu_count() or 4))
    bigs, typess = [[] for _ in range(n)], [{} for _ in range(n)]
    ts = [threading.Thread(target=_worker, args=(q, scan, bigs[i], typess[i]), daemon=True) for i in range(n)]
    for t in ts:
        t.start()
    q.join()  # every folder listed (or skipped after a cancel)
    for _ in ts:
        q.put(None)
    for t in ts:
        t.join()
    big = heapq.nlargest(TOP_FILES, (x for b in bigs for x in b))
    types = {}
    for t in typess:
        for k, v in t.items():
            types[k] = types.get(k, 0) + v
    _total(tree)
    scan.update(_big=big, _types=types, tree=tree, running=False, done=True,
                elapsed=round(time.monotonic() - scan["_t0"], 1), cancelled=scan["_cancel"].is_set())


def start(root):
    """Start a scan of one drive or folder in the background. Returns its status."""
    root = str(Path(root))
    if not os.path.isdir(root):
        raise ValueError("That drive or folder isn't there.")
    if not root.endswith("\\") and len(root) == 2:
        root += "\\"
    with _LOCK:
        old = _SCANS.get(root)
        if old and old["running"]:
            return status(root)
        scan = {"root": root, "running": True, "done": False, "files": 0, "dirs": 0, "bytes": 0, "denied": 0,
                "current": root, "error": None, "tree": None, "elapsed": 0, "cancelled": False,
                "_big": [], "_types": {}, "_cancel": threading.Event(), "_t0": time.monotonic()}
        _SCANS[root] = scan
    threading.Thread(target=_run, args=(scan,), daemon=True).start()
    return status(root)


def cancel(root):
    s = _SCANS.get(str(Path(root)) if len(str(root)) != 2 else str(root) + "\\") or _SCANS.get(root)
    if s:
        s["_cancel"].set()
    return bool(s)


def status(root=None):
    """Progress of a scan, or of every scan. Never the tree itself."""
    def one(s):
        return {k: v for k, v in s.items() if not k.startswith("_") and k != "tree"} | {
            "elapsed": s["elapsed"] if s["done"] else round(time.monotonic() - s["_t0"], 1)}
    if root is None:
        return {r: one(s) for r, s in _SCANS.items()}
    s = _SCANS.get(root)
    return one(s) if s else None


def view(root, parts=()):
    """One folder of a finished scan: its biggest items, the biggest files and the biggest file types.
    parts are folder names from the drive down."""
    from tobin import ROOT_FILES, TOP_SYSTEM
    s = _SCANS.get(root)
    if not s or not s["tree"]:
        return None
    node = s["tree"]
    drive = len(root.rstrip("\\")) == 2

    def stays(rel):  # no Recycle button where tobin.py would always refuse; it still checks every move itself
        top = rel[0].lower()
        return drive and (top in TOP_SYSTEM or (len(rel) == 1 and top in ROOT_FILES))
    for p in parts or ():
        k = node[3].get(p) if node[3] else None
        if not k or k[3] is None:
            return None
        node = k
    kids = sorted(node[3].values(), key=lambda k: -k[1])
    shown, rest = kids[:VIEW_MAX], kids[VIEW_MAX:]
    path = os.path.join(root, *parts) if parts else root
    big = sorted(s["_big"], reverse=True)
    if parts:
        pre = os.path.normcase(path.rstrip("\\") + "\\")
        big = [b for b in big if os.path.normcase(b[1]).startswith(pre)]
    types = sorted(s["_types"].items(), key=lambda t: -t[1])[:12]
    return {"root": root, "parts": list(parts or ()), "path": path, "size": node[1], "files": node[2],
            "items": [{"name": k[0], "size": k[1], "files": k[2], "dir": k[3] is not None, "flag": k[4], "stays": stays([*(parts or ()), k[0]]),
                       "kids": len(k[3]) if k[3] else 0} for k in shown],
            "rest": {"n": len(rest), "size": sum(k[1] for k in rest)},
            "big": [{"path": p, "size": sz, "stays": stays(p[len(root.rstrip(chr(92))) + 1:].split(chr(92)))} for sz, p in big[:25]],
            "types": [{"ext": e, "size": sz} for e, sz in types] if not parts else [],
            "scan": status(root)}


def reveal(path):
    """Show a file or folder in File Explorer, selected. Only for paths inside a finished scan, never Riot's."""
    p = Path(str(path))
    if not any(os.path.normcase(str(p)).startswith(os.path.normcase(r)) for r in _SCANS):
        return False
    if any(_never_name(x) for x in p.parts):
        return False
    if not p.exists():
        return False
    import subprocess
    subprocess.Popen(["explorer.exe", "/select,", str(p)])
    return True


def _trail(path):
    """(scan, [nodes from the drive down to this item]) for a path in a finished scan, else (None, None)."""
    p = os.path.abspath(str(path))
    for root, s in _SCANS.items():
        r = root.rstrip("\\")
        if not s["tree"] or not os.path.normcase(p).startswith(os.path.normcase(r) + "\\"):
            continue
        nodes = [s["tree"]]
        for part in p[len(r) + 1:].split("\\"):
            kids = nodes[-1][3] or {}
            k = kids.get(part) or next((v for n, v in kids.items() if n.lower() == part.lower()), None)
            if not k:
                break
            nodes.append(k)
        else:
            return s, nodes
    return None, None


def recycle(path):
    """Move one item of the map to the Recycle Bin and take it off the map. "" when done, else why not."""
    import tobin
    s, nodes = _trail(path)
    if not s:
        return "Lanes only moves what its last scan found. Scan again."
    item = nodes[-1]
    if item[4]:
        return "Lanes didn't look inside that one, so it stays."
    why = tobin.move(path)
    if why:
        return why
    stack = [item]
    while stack:  # what left the drive leaves the file-type totals too
        n = stack.pop()
        if n[3] is not None:
            stack.extend(n[3].values())
        elif n[1]:
            ext = os.path.splitext(n[0])[1].lower() or "(none)"
            s["_types"][ext] = max(0, s["_types"].get(ext, 0) - n[1])
    nodes[-2][3].pop(item[0], None)
    for n in nodes[:-1]:
        n[1] -= item[1]
        n[2] -= item[2]
    root = tobin.norm(path)
    s["_big"] = [b for b in s["_big"] if not tobin.inside(tobin.norm(b[1]), root)]
    return ""


if __name__ == "__main__":
    import sys
    r = sys.argv[1] if len(sys.argv) > 1 else "C:\\"
    print(drives())
    start(r)
    while status(r)["running"]:
        time.sleep(1)
        print(status(r))
    v = view(r)
    print(v["size"] / 2 ** 30, "GB", v["files"], "files")
    for it in v["items"][:15]:
        print(f'{it["size"] / 2 ** 30:8.2f} GB  {it["name"]}  {it["flag"]}')
