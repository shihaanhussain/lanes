"""One local backup pair, additive one-way sync and resumable file copies.

Do not move, overwrite or remove anything the user already has. A partial
file belongs to Lanes only while the local journal and file identity agree.
"""
import ctypes as ct
import errno
from ctypes import wintypes as wt
import hashlib
import msvcrt
import os
import re
from pathlib import Path
import shutil
import stat
import threading
import uuid
from contextlib import ExitStack, contextmanager

import cleaner
import filer
import store

BLOCK = 1024 * 1024
RESERVE = 256 * BLOCK
PLAN = "file_power_plan"
LAST = "file_power_last"
PART = "file_power_part"
FOLDERS = "file_power_folders"  # where copies have gone, so recovery never lands inside one
_lock = threading.RLock()
_lock_query = threading.Lock()
_stop = threading.Event()
_worker = _timer = None
_recovery = None
_recovery_stop = threading.Event()
_closing = False
_job = {}


class Paused(Exception):
    pass


def _check():
    if _stop.is_set():
        raise Paused


def _safe(path, *, extended=False):
    with ExitStack() as parents:
        return _checked_path(path, parents, extended=extended)


def _checked_path(path, parents, *, extended=False, file_only=False):
    raw = str(path)
    if ".." in raw.replace("/", "\\").split("\\"):
        raise ValueError("Choose a file on a local disk or USB drive.")
    if cleaner._never(raw):
        raise ValueError("Lanes doesn't look inside Riot's folders.")
    p = Path(raw)
    if not p.is_absolute() or len(p.drive) != 2 or not p.name:
        raise ValueError("Choose a local file or folder, not an entire drive.")
    for name in tuple(p.parts)[1:]:
        if why := filer._name_ok(name):
            raise ValueError(why)
    if ct.windll.kernel32.GetDriveTypeW(p.anchor) not in (2, 3):
        raise ValueError("Choose a local disk or USB drive.")
    # Do not resolve or inspect a child before its parent is pinned. Keep the
    # handles open for the entire Restart Manager session, including retries.
    for parent in reversed(p.parents):
        parents.enter_context(_pin_folder(parent))
    if file_only:
        # Validate the opened object before any path-based inspection of the leaf.
        verify = parents.enter_context(_pin_lock_file(p))
    s = os.lstat(filer._long(p) if extended else p)
    if s.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Links, junctions and cloud placeholders are not supported.")
    if s.st_file_attributes & stat.FILE_ATTRIBUTE_ENCRYPTED:
        raise ValueError("Encrypted Windows files need an encryption-aware backup.")
    if not (stat.S_ISREG(s.st_mode) or stat.S_ISDIR(s.st_mode)):
        raise ValueError("Only regular files and folders are supported.")
    if file_only and not stat.S_ISREG(s.st_mode):
        raise ValueError("Choose one file.")
    if why := filer._allowed(str(p)):
        raise ValueError(why)
    return (p, verify) if file_only else p


def _id(s):
    return [s.st_dev, s.st_ino]


def _pair(source, folder, *, include_kind=False):
    with ExitStack() as parents:
        src = _checked_path(source, parents)
        dest = _checked_path(folder, parents)
        source_stat = src.stat()
        if stat.S_ISDIR(source_stat.st_mode) and src.resolve() == Path.home().resolve():
            raise ValueError("Choose a specific folder, not the entire Windows profile.")
        if why := filer._into(dest):
            raise ValueError(why)
        a, b = src.resolve(), dest.resolve()
        if a.is_relative_to(b) or b.is_relative_to(a):
            raise ValueError("Choose separate folders, neither inside the other.")
        plan = {"source": str(src), "folder": str(dest), "source_id": _id(source_stat),
                "folder_id": _id(dest.stat())}
        return (plan, stat.S_ISREG(source_stat.st_mode)) if include_kind else plan


def _stamp(s):
    return _id(s) + [s.st_size, s.st_mtime_ns]


def _digest(stream, check=_check):
    h = hashlib.sha256()
    while data := stream.read(BLOCK):
        check()
        h.update(data)
    return h.hexdigest()


def _zone(p):
    try:
        with open("\\\\?\\" + str(p) + ":Zone.Identifier", "rb") as f:
            data = f.read(65537)
            if len(data) > 65536:
                raise ValueError("Cannot preserve this file's Windows security marker.")
            return data
    except FileNotFoundError:
        return None
    except OSError as exc:  # FAT and exFAT have no such names at all
        if exc.errno == errno.EINVAL:
            return None
        raise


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
        with open("\\\\?\\" + str(part) + ":Zone.Identifier", "xb") as stream:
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
    return _worker is not None or _recovery is not None


def state():
    with _lock:
        return dict(_job or store.get(LAST) or {}, busy=_worker is not None, hourly=bool(store.get(PLAN)))


def _start(plan, source_is_file=False):
    global _worker, _job
    _stop.clear()
    _job = dict(source=plan["source"], source_is_file=source_is_file,
                folder=plan["folder"], state="Starting",
                copied=0, unchanged=0, skipped=0, resumed=0)
    store.put(LAST, dict(_job, state="Interrupted"))
    folders = store.get(FOLDERS) or []
    if plan["folder"] not in folders:
        store.put(FOLDERS, [plan["folder"], *folders][:50])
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
            plan, source_is_file = _pair(source, folder, include_kind=True)
            saved = store.get(PLAN)
            if saved and saved != plan:
                raise ValueError("Backup pair changed. Stop hourly backup and choose the folders again.")
            if hourly is True:
                if source_is_file:
                    raise ValueError("Choose a folder for hourly backup.")
                store.put(PLAN, plan)
                schedule()
            elif saved:
                raise ValueError("Turn off hourly backup before starting a separate copy.")
            _start(plan, source_is_file=source_is_file)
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
        worker = _worker or _recovery
    if worker:
        worker.join(timeout=2)


_kernel = ct.WinDLL("kernel32", use_last_error=True)
_kernel.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID, wt.DWORD, wt.DWORD, wt.HANDLE]
_kernel.CreateFileW.restype = wt.HANDLE
_kernel.CloseHandle.argtypes = [wt.HANDLE]
_kernel.GetFileInformationByHandleEx.argtypes = [wt.HANDLE, ct.c_int, wt.LPVOID, wt.DWORD]
_kernel.SetFileInformationByHandle.argtypes = [wt.HANDLE, ct.c_int, wt.LPVOID, wt.DWORD]
_kernel.SetFileTime.argtypes = [wt.HANDLE, ct.POINTER(wt.FILETIME), ct.POINTER(wt.FILETIME), ct.POINTER(wt.FILETIME)]
_kernel.GetFileTime.argtypes = _kernel.SetFileTime.argtypes
_READ, _WRITE, _DELETE, _LIST = 0x80000000, 0x40000000, 0x10000, 1
_STREAMS = 0x40000  # FILE_NAMED_STREAMS
_PARTIAL = re.compile(r"\.lanes-[0-9a-f]{8,32}\.part", re.I)
_OPEN_EXISTING, _CREATE_NEW = 3, 1
_OPEN_REPARSE_POINT, _BACKUP_SEMANTICS = 0x200000, 0x02000000
_FILE_RENAME_INFO, _FILE_DISPOSITION_INFO, _FILE_ATTRIBUTE_TAG_INFO = 3, 4, 9
_UNSUPPORTED_ATTRIBUTES = stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_ENCRYPTED


def _open_handle(path, access, share, disposition, flags=_OPEN_REPARSE_POINT):
    # The prefix lifts the 260 character limit. These paths are already absolute and checked.
    handle = _kernel.CreateFileW("\\\\?\\" + str(path), access, share, None, disposition, flags, None)
    if handle == ct.c_void_p(-1).value:
        raise ct.WinError(ct.get_last_error())
    return handle


def _attributes(handle):
    data = (wt.DWORD * 2)()  # FILE_ATTRIBUTE_TAG_INFO has attributes followed by the reparse tag.
    if not _kernel.GetFileInformationByHandleEx(handle, _FILE_ATTRIBUTE_TAG_INFO, data, ct.sizeof(data)):
        raise ct.WinError(ct.get_last_error())
    return data[0]


@contextmanager
def _pin_folder(path, refuse=stat.FILE_ATTRIBUTE_REPARSE_POINT):
    # Each ancestor stays in place while its children are checked and used. Windows applies
    # sharing only to handles that ask for some access, so ask to list the folder.
    handle = _open_handle(path, _LIST, 3, _OPEN_EXISTING, _OPEN_REPARSE_POINT | _BACKUP_SEMANTICS)
    try:
        attrs = _attributes(handle)
        if not attrs & stat.FILE_ATTRIBUTE_DIRECTORY or attrs & refuse:
            raise ValueError("Choose local folders without links, junctions or unsupported encryption.")
        yield
    finally:
        _kernel.CloseHandle(handle)


def _discard(handle):
    """Mark our own open file for deletion without following a pathname."""
    yes = ct.c_ubyte(1)
    return _kernel.SetFileInformationByHandle(handle, _FILE_DISPOSITION_INFO, ct.byref(yes), ct.sizeof(yes))


def _file_stream(path, access, share, disposition, mode):
    handle = _open_handle(path, access, share, disposition)
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_BINARY | (os.O_RDWR if "+" in mode else 0))
    except OSError:
        if access & _DELETE:
            _discard(handle)  # a file this call just made
        _kernel.CloseHandle(handle)
        raise
    return os.fdopen(fd, mode)


def _recovery_path(raw):
    if type(raw) is not str or not 3 <= len(raw) <= 1024 or ".." in raw.replace("/", "\\").split("\\"):
        raise ValueError("Choose a local backup file and a separate destination folder.")
    path = Path(raw)
    if path.is_absolute() and not path.name:
        raise ValueError("Choose a folder on that drive, not the whole drive.")
    if (len(path.drive) != 2 or not path.is_absolute() or not path.name or len(path.parts) > 64
            or any(filer._name_ok(name) for name in path.parts[1:])
            or ct.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3)):
        raise ValueError("Choose a file or folder on a local disk or USB drive.")
    return path


class _RenameInfo(ct.Structure):
    _fields_ = [("replace", wt.DWORD), ("root", wt.HANDLE), ("length", wt.DWORD), ("name", wt.WCHAR)]


def _publish_recovery(handle, target):
    name = ("\\\\?\\" + str(target)).encode("utf-16-le")
    size = _RenameInfo.name.offset + len(name) + ct.sizeof(wt.WCHAR)
    buffer = ct.create_string_buffer(max(size, ct.sizeof(_RenameInfo)))
    info = _RenameInfo.from_buffer(buffer)
    info.length = len(name)
    ct.memmove(ct.addressof(buffer) + _RenameInfo.name.offset, name, len(name))
    # FileRenameInfo with ReplaceIfExists left false atomically claims the name.
    if not _kernel.SetFileInformationByHandle(handle, _FILE_RENAME_INFO, buffer, len(buffer)):
        if ct.get_last_error() in (80, 183) or os.path.lexists(filer._long(target)):
            return False
        raise OSError("Could not publish the recovered file.")
    return True


def _written(handle):
    """The modification time the drive really kept, in Windows' own ticks."""
    when = wt.FILETIME()
    if not _kernel.GetFileTime(handle, None, None, ct.byref(when)):
        raise ct.WinError(ct.get_last_error())
    return when.dwHighDateTime << 32 | when.dwLowDateTime


def _volume(folder):
    """(format, whether it can keep a file's Windows download marker)"""
    flags, name = wt.DWORD(), ct.create_unicode_buffer(32)
    if not ct.windll.kernel32.GetVolumeInformationW(Path(folder).anchor, None, 0, None, None, ct.byref(flags), name, len(name)):
        raise OSError("Could not read the destination drive.")
    return name.value, bool(flags.value & _STREAMS)


def _recovery_check():
    if _closing or _recovery_stop.is_set():
        raise Paused


def _recover_copy(src, target):
    with _file_stream(src, _READ, 1, _OPEN_EXISTING, "rb") as inp:
        if _attributes(msvcrt.get_osfhandle(inp.fileno())) & _UNSUPPORTED_ATTRIBUTES:
            raise ValueError("Choose an ordinary backup file without links or encryption.")
        s = os.fstat(inp.fileno())
        if not stat.S_ISREG(s.st_mode):
            raise ValueError("Choose a regular backup file.")
        _safe(src, extended=True)
        if s.st_size > 16 * 1024**3:
            raise ValueError("Recovery supports files up to 16 GiB.")
        kind, streams = _volume(target)
        if kind.upper() in ("FAT", "FAT32") and s.st_size >= 4 * 1024**3:
            raise ValueError("That drive's format can't hold a file of 4 GB or more. Choose another destination.")
        zone, lost = _zone(src), []
        if zone is not None and not streams:  # Explorer drops the marker on such a drive too
            zone = None
            lost.append("Windows' download marker")
        _space(filer._long(target.parent), s.st_size)
        stage = target.with_name(".lanes-" + uuid.uuid4().hex[:8] + ".part")  # short, for folders near the path limit
        # No sharing: nobody else can read the bytes before they are checked and named.
        with _file_stream(stage, _READ | _WRITE | _DELETE, 0, _CREATE_NEW, "r+b") as out:
            handle = msvcrt.get_osfhandle(out.fileno())
            published = False
            try:
                digest = hashlib.sha256()
                remaining = s.st_size
                while data := inp.read(BLOCK):
                    _recovery_check()
                    remaining -= len(data)
                    if remaining < 0:
                        raise ValueError("The backup file changed during recovery.")
                    _space(filer._long(target.parent), len(data))
                    digest.update(data)
                    out.write(data)
                out.flush()
                os.fsync(out.fileno())
                out.seek(0)
                if (remaining or _digest(out, _recovery_check) != digest.hexdigest()
                        or _stamp(os.fstat(inp.fileno())) != _stamp(s)):
                    raise ValueError("The backup file changed or verification failed.")
                if zone is not None:
                    with _file_stream(str(stage) + ":Zone.Identifier", _WRITE, 7, _CREATE_NEW, "wb") as marker:
                        marker.write(zone)
                        marker.flush()
                        os.fsync(marker.fileno())
                ticks = s.st_mtime_ns // 100 + 116444736000000000
                mtime = wt.FILETIME(ticks & 0xffffffff, ticks >> 32)
                if not _kernel.SetFileTime(handle, None, None, ct.byref(mtime)):
                    raise ct.WinError(ct.get_last_error())
                if _written(handle) != ticks:
                    lost.append("the exact time")
                _recovery_check()
                published = _publish_recovery(handle, target)
                return lost if published else None
            finally:
                if not published and not _discard(handle):
                    raise ValueError("Recovery stopped and left a partial file in the destination.")


def _backup_roots(src):
    """Protect the selected file's folder and every known backup tree."""
    roots = {src.parent.resolve()}
    known = [saved.get("folder") for saved in (store.get(PLAN), store.get(LAST)) if isinstance(saved, dict)]
    for folder in [*known, *(store.get(FOLDERS) or [])]:
        if isinstance(folder, str):
            top = Path(folder)
            if not top.is_absolute() or len(top.drive) != 2 or not top.name or top in roots:
                continue
            roots.add(top)
            try:
                roots.add(top.resolve())
            except (OSError, RuntimeError, ValueError):
                # A disconnected or inaccessible drive still has a protected path.
                pass
    return roots


def stop_recovery():
    with _lock:
        if _recovery is not None:
            _recovery_stop.set()
    return True


def recover(source, folder):
    """Recover one selected version without changing the backup plan, journal or Undo."""
    global _recovery
    with _lock:
        if _closing or busy():
            return {"error": "Wait for the current copy to finish."}
        _recovery = threading.current_thread()
        _recovery_stop.clear()
    try:
        src, dest = _recovery_path(source), _recovery_path(folder)
        if _PARTIAL.fullmatch(src.name):
            raise ValueError("Choose a completed backup file.")
        with ExitStack() as stack:
            for p in dict.fromkeys((*reversed(src.parents), *reversed(dest.parents), dest)):
                stack.enter_context(_pin_folder(p, _UNSUPPORTED_ATTRIBUTES) if p == dest else _pin_folder(p))
            if why := filer._into(dest, extended=True):
                raise ValueError(why)
            real = dest.resolve()
            if any(real.is_relative_to(root) for root in _backup_roots(src)):
                raise ValueError("Choose a separate destination outside the backup folder.")
            target = dest / src.name
            lost = None if os.path.lexists(filer._long(target)) else _recover_copy(src, target)
            if lost is None:
                return {"message": "A file or folder already uses that name. Choose another destination."}
        return {"message": "Recovered the selected file." + (f" That drive can't keep {' or '.join(lost)}." if lost else "")}
    except ValueError as exc:
        return {"error": str(exc)}
    except OSError:
        return {"error": "Could not recover the file. Check that the backup and destination are available."}
    except Paused:
        return {"error": "Recovery stopped. Nothing was added to the destination."}
    finally:
        with _lock:
            _recovery = None


class _FileInfo(ct.Structure):
    # BY_HANDLE_FILE_INFORMATION, including the volume and 64-bit file index.
    _fields_ = [("attributes", wt.DWORD), ("created", wt.FILETIME),
                ("accessed", wt.FILETIME), ("written", wt.FILETIME),
                ("volume", wt.DWORD), ("size_high", wt.DWORD), ("size_low", wt.DWORD),
                ("links", wt.DWORD), ("high", wt.DWORD), ("low", wt.DWORD)]


_kernel.GetFileInformationByHandle.argtypes = [wt.HANDLE, ct.POINTER(_FileInfo)]


def _lock_identity(handle):
    info = _FileInfo()
    if not _kernel.GetFileInformationByHandle(handle, ct.byref(info)):
        raise ct.WinError(ct.get_last_error())
    if info.attributes & (_UNSUPPORTED_ATTRIBUTES | stat.FILE_ATTRIBUTE_DIRECTORY):
        raise ValueError("Choose one ordinary local file without links or encryption.")
    if not (info.high or info.low):
        raise ValueError("Windows could not verify this file's identity.")
    return info.volume, info.high, info.low


@contextmanager
def _pin_lock_file(path):
    # FILE_READ_DATA enforces deny-delete sharing without reading any bytes.
    # An exclusive owner may deny data access. Keep a no-follow metadata handle
    # then, and compare the live name against it before releasing any result.
    try:
        handle = _open_handle(path, 1, 3, _OPEN_EXISTING)
    except OSError as exc:
        if getattr(exc, "winerror", None) != 32:
            raise
        handle = _open_handle(path, 0, 7, _OPEN_EXISTING)
    def verify():
        current = _open_handle(path, 0, 7, _OPEN_EXISTING)
        try:
            if _lock_identity(current) != identity:
                raise ValueError("The selected file changed. Choose the file again.")
        finally:
            _kernel.CloseHandle(current)

    try:
        identity = _lock_identity(handle)
        yield verify
        verify()
    finally:
        _kernel.CloseHandle(handle)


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

    def query(p, verify):
        rm = ct.WinDLL("rstrtmgr.dll", winmode=0x800)
        handle, key = wt.DWORD(), ct.create_unicode_buffer(33)
        check(rm.RmStartSession(ct.byref(handle), 0, key))
        try:
            verify()
            check(rm.RmRegisterResources(handle, 1, (wt.LPCWSTR * 1)(str(p)), 0, None, 0, None))
            count, needed, reasons = wt.UINT(), wt.UINT(), wt.DWORD()
            results = None
            for _ in range(4):
                verify()
                err = rm.RmGetList(handle, ct.byref(needed), ct.byref(count), results, ct.byref(reasons))
                if err != 234:
                    check(err)
                    if count.value > (len(results) if results is not None else 0):
                        raise ValueError("Windows returned an invalid application list. Try again.")
                    apps = {}
                    for i in range(count.value):
                        pid = results[i].process.pid
                        if pid == os.getpid():
                            continue  # Our own validation handle may appear in the list.
                        name = results[i].name or "Process"
                        apps.setdefault((pid, name), {"pid": pid, "name": name})
                    return {"apps": list(apps.values())}
                if not 0 < needed.value <= 1024:
                    raise ValueError("Windows reported too many applications to list safely.")
                count.value = needed.value
                results = (App * count.value)()
            raise ValueError("The list changed. Try again.")
        finally:
            rm.RmEndSession(handle)

    if type(path) is not str or not 3 <= len(path) <= 1024 or "\x00" in path:
        return {"error": "Choose one local file."}
    if not _lock_query.acquire(False):
        return {"error": "A file check is already running. Try again."}
    try:
        with ExitStack() as parents:
            p, verify = _checked_path(path, parents, file_only=True)
            return query(p, verify)
    except FileNotFoundError:
        return {"error": "That file is no longer available."}
    except PermissionError:
        return {"error": "Windows denied access to the file check."}
    except OSError:
        return {"error": "Windows could not check who is using this file."}
    except ValueError as exc:
        return {"error": str(exc)}
    finally:
        _lock_query.release()
