"""One local backup pair, additive one-way sync and resumable file copies.

Do not move, overwrite or remove anything the user already has. A partial
file belongs to Lanes only while the local journal and file identity agree.
"""
import ctypes as ct
from ctypes import wintypes as wt
import hashlib
import os
from pathlib import Path
import shutil
import stat
import threading
import uuid

import filer
import store

BLOCK = 1024 * 1024
RESERVE = 256 * BLOCK
PLAN = "file_power_plan"
LAST = "file_power_last"
PART = "file_power_part"
_lock = threading.RLock()
_stop = threading.Event()
_worker = _timer = None
_closing = False
_job = {}


class Paused(Exception):
    pass


def _check():
    if _stop.is_set():
        raise Paused


def _safe(path):
    raw = str(path)
    if why := filer._allowed(raw):
        raise ValueError(why)
    p = Path(raw)
    if not p.is_absolute() or len(p.drive) != 2 or not p.name:
        raise ValueError("Choose a local file or folder, not an entire drive.")
    for name in tuple(p.parts)[1:]:
        if why := filer._name_ok(name):
            raise ValueError(why)
    if ct.windll.kernel32.GetDriveTypeW(p.anchor) not in (2, 3):
        raise ValueError("Choose a local disk or USB drive.")
    for item in (*reversed(p.parents), p):
        s = item.lstat()
        if s.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Links, junctions and cloud placeholders are not supported.")
    if s.st_file_attributes & stat.FILE_ATTRIBUTE_ENCRYPTED:
        raise ValueError("Encrypted Windows files need an encryption-aware backup.")
    if not (stat.S_ISREG(s.st_mode) or stat.S_ISDIR(s.st_mode)):
        raise ValueError("Only regular files and folders are supported.")
    return p


def _id(s):
    return [s.st_dev, s.st_ino]


def _pair(source, folder):
    src, dest = _safe(source), _safe(folder)
    if src.is_dir() and src.resolve() == Path.home().resolve():
        raise ValueError("Choose a specific folder, not the entire Windows profile.")
    if why := filer._into(dest):
        raise ValueError(why)
    a, b = src.resolve(), dest.resolve()
    if a.is_relative_to(b) or b.is_relative_to(a):
        raise ValueError("Choose separate folders, neither inside the other.")
    return {"source": str(src), "folder": str(dest), "source_id": _id(src.stat()),
            "folder_id": _id(dest.stat())}


def _stamp(s):
    return _id(s) + [s.st_size, s.st_mtime_ns]


def _digest(stream):
    h = hashlib.sha256()
    while data := stream.read(BLOCK):
        _check()
        h.update(data)
    return h.hexdigest()


def _zone(p):
    try:
        with open(str(p) + ":Zone.Identifier", "rb") as f:
            data = f.read(65537)
            if len(data) > 65536:
                raise ValueError("Cannot preserve this file's Windows security marker.")
            return data
    except FileNotFoundError:
        return None


def _same(dest, size, digest, zone):
    p = _safe(dest)
    if not p.is_file() or p.stat().st_size != size:
        return False
    if zone is not None and _zone(p) != zone:
        return False
    with p.open("rb") as f:
        return _digest(f) == digest


def _space(folder, size):
    if shutil.disk_usage(folder).free < size + RESERVE:
        raise ValueError("Free up space on the destination. Lanes leaves 256 MiB free.")


def _partial(dest, stamp, src):
    saved = store.get(PART) or {}
    if saved.get("dest") == str(dest) and saved.get("stamp") == stamp and saved.get("src") == str(src):
        name = saved.get("name", "")
        if len(name) == 44 and name.startswith(".lanes-") and name.endswith(".part") and Path(name).name == name:
            p = dest.with_name(name)
            if os.path.lexists(p):
                _safe(p)
                s = p.stat()
                if _id(s) == saved.get("id") and s.st_nlink == 1 and s.st_size <= stamp[2]:
                    return p, saved["id"]
                raise ValueError("The partial copy changed. Move it aside before resuming.")
    _space(dest.parent, stamp[2])
    part = dest.with_name(".lanes-" + uuid.uuid4().hex + ".part")
    with part.open("xb") as f:
        identity = _id(os.fstat(f.fileno()))
    store.put(PART, {"dest": str(dest), "src": str(src), "stamp": stamp,
                     "id": identity, "name": part.name})
    return part, identity


def _copy(src, dest, info):
    _check()
    _safe(src)
    _safe(dest.parent)
    stamp = _stamp(src.stat())
    size = stamp[2]
    zone = _zone(src)
    info.update(name=src.name, size=size, done=0, state="Checking")
    with src.open("rb") as inp:
        digest = _digest(inp)
        if os.path.lexists(dest):
            if _same(dest, size, digest, zone):
                info["unchanged"] += 1
                return
            # A changed file gets a deterministic version alongside the first.
            version = hashlib.sha256((digest + repr(zone)).encode()).hexdigest()[:16]
            dest = dest.with_name(f"{dest.stem} (Lanes {version}){dest.suffix}")
            if os.path.lexists(dest):
                if not _same(dest, size, digest, zone):
                    raise ValueError("A different file already uses the version name.")
                info["unchanged"] += 1
                return
        inp.seek(0)
        part, identity = _partial(dest, stamp, src)
        info.update(state="Copying", partial=str(part))
        with part.open("r+b") as out:
            s = os.fstat(out.fileno())
            if _id(s) != identity or s.st_nlink != 1:
                raise ValueError("The partial file was replaced.")
            while chunk := out.read(BLOCK):
                _check()
                if inp.read(len(chunk)) != chunk:
                    raise ValueError("Partial data differs. Move the partial file aside before retrying.")
                info["done"] += len(chunk)
            info["resumed"] += info["done"]
            _space(dest.parent, size - info["done"])
            while chunk := inp.read(BLOCK):
                _check()
                if info["done"] + len(chunk) > size:
                    raise ValueError("The source grew during copy. Try again.")
                _space(dest.parent, len(chunk))
                out.write(chunk)
                info["done"] += len(chunk)
            out.flush()
            os.fsync(out.fileno())
            out.seek(0)
            info.update(state="Verifying")
            if _digest(out) != digest or _stamp(src.stat()) != stamp:
                raise ValueError("The source changed or verification failed.")
    _check()
    _safe(part)
    if _id(part.stat()) != identity or part.stat().st_nlink != 1:
        raise ValueError("The partial file was replaced.")
    if zone is not None and _zone(part) != zone:
        with open(str(part) + ":Zone.Identifier", "xb") as stream:
            stream.write(zone)
    os.utime(part, ns=(stamp[3], stamp[3]))
    # Windows rename fails if another program won the race for this name.
    os.rename(part, dest)
    info.update(copied=info["copied"] + 1, partial="", latest=str(dest))
    store.put(PART, None)


def _sync(plan, info):
    if _pair(plan["source"], plan["folder"]) != plan:
        raise ValueError("A drive or folder has been replaced. Choose the pair again.")
    src, folder = Path(plan["source"]), Path(plan["folder"])
    if src.is_file():
        return _copy(src, folder / src.name, info)
    pending = [(src, folder / src.name)]
    while pending:
        _check()
        source, output = pending.pop()
        _safe(source)
        _safe(output.parent)
        output.mkdir(exist_ok=True)
        _safe(output)
        if why := filer._into(output):
            raise ValueError(why)
        with os.scandir(source) as it:
            for entry in it:
                _check()
                if (entry.stat(follow_symlinks=False).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                        or filer._allowed(entry.path)):
                    info["skipped"] += 1
                    continue
                pair = Path(entry.path), output / entry.name
                if entry.is_dir(follow_symlinks=False):
                    pending.append(pair)
                else:
                    _copy(*pair, info)


def _execute(plan):
    global _worker
    try:
        _sync(plan, _job)
        _job["state"] = "Finished"
    except Paused:
        _job["state"] = "Paused"
    except Exception as exc:
        _job.update(state="Stopped", error=str(exc))
    finally:
        with _lock:
            _worker = None
            store.put(LAST, _job)


def busy():
    return _worker is not None


def state():
    with _lock:
        return dict(_job or store.get(LAST) or {}, busy=busy(), hourly=bool(store.get(PLAN)))


def _start(plan):
    global _worker, _job
    _stop.clear()
    _job = dict(source=plan["source"], folder=plan["folder"], state="Starting",
                copied=0, unchanged=0, skipped=0, resumed=0)
    store.put(LAST, dict(_job, state="Interrupted"))
    _worker = threading.Thread(target=_execute, args=(plan,), daemon=True, name="Lanes backup")
    _worker.start()


def schedule():
    global _timer
    if not _closing and _timer is None and store.get(PLAN):
        _timer = threading.Timer(3600, _tick)
        _timer.daemon = True
        _timer.start()


def _tick():
    global _timer
    with _lock:
        _timer = None
        plan = store.get(PLAN)
        if not _closing and plan:
            if not busy():
                _start(plan)
            schedule()


def start(source, folder, hourly=False):
    with _lock:
        if _closing or busy():
            return {"error": "Wait for the current copy to finish."}
        try:
            plan = _pair(source, folder)
            saved = store.get(PLAN)
            if saved and saved != plan:
                raise ValueError("Backup pair changed. Stop hourly backup and choose the folders again.")
            if hourly is True:
                if not Path(source).is_dir():
                    raise ValueError("Choose a folder for hourly backup.")
                store.put(PLAN, plan)
                schedule()
            elif saved:
                raise ValueError("Turn off hourly backup before starting a separate copy.")
            _start(plan)
            return state()
        except (OSError, ValueError) as exc:
            return {"error": str(exc)}


def pause():
    global _timer
    with _lock:
        _stop.set()
        if _timer:
            _timer.cancel()
            _timer = None
        store.put(PLAN, None)
        return state()


def shutdown():
    global _closing
    with _lock:
        _closing = True
        _stop.set()
        if _timer:
            _timer.cancel()
        worker = _worker
    if worker:
        worker.join(timeout=2)


def lockers(path):
    """Windows Restart Manager, report only. Never request process shutdown."""
    class Process(ct.Structure):
        _fields_ = [("pid", wt.DWORD), ("start", wt.FILETIME)]

    class App(ct.Structure):
        _fields_ = [("process", Process), ("name", wt.WCHAR * 256),
                    ("service", wt.WCHAR * 64), ("kind", wt.DWORD),
                    ("status", wt.DWORD), ("session", wt.DWORD), ("restartable", wt.BOOL)]

    def check(error):
        if error:
            raise ct.WinError(error)

    try:
        p = _safe(path)
        if not p.is_file():
            raise ValueError("Choose one file.")
        rm = ct.WinDLL("rstrtmgr.dll", winmode=0x800)
        handle, key = wt.DWORD(), ct.create_unicode_buffer(33)
        check(rm.RmStartSession(ct.byref(handle), 0, key))
        try:
            check(rm.RmRegisterResources(handle, 1, (wt.LPCWSTR * 1)(str(p)), 0, None, 0, None))
            count, needed, reasons = wt.UINT(), wt.UINT(), wt.DWORD()
            results = None
            for _ in range(4):
                err = rm.RmGetList(handle, ct.byref(needed), ct.byref(count), results, ct.byref(reasons))
                if err != 234:
                    check(err)
                    return {"apps": [{"pid": results[i].process.pid, "name": results[i].name or "Process"}
                                     for i in range(count.value)]}
                count.value = needed.value
                results = (App * count.value)()
            raise ValueError("The list changed. Try again.")
        finally:
            rm.RmEndSession(handle)
    except (OSError, ValueError) as exc:
        return {"error": str(exc)}
