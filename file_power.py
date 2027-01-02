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
import file_power_journal as journal
import filer
import store

BLOCK = 1024 * 1024
RESERVE = 256 * BLOCK
PLAN = "file_power_plan"
LAST = "file_power_last"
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
        # A resumed partial can already hold DELETE access for publication.
        with _file_stream(str(p) + ":Zone.Identifier", _READ, 7, _OPEN_EXISTING, "rb") as f:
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


def _same(dest, size, digest, zone, pending=()):
    p = _safe(dest)
    if not p.is_file() or p.stat().st_size != size:
        return False
    with _file_stream(p, _READ, 1, _OPEN_EXISTING, "rb") as f:
        if _attributes(msvcrt.get_osfhandle(f.fileno())) & _UNSUPPORTED_ATTRIBUTES:
            raise ValueError("Cannot compare a link or encrypted file.")
        if (zone is not None and _zone(p) != zone) or _digest(f) != digest:
            return False
        if pending:
            # A crash can leave a completed rename in the resume journal.
            # Match the pinned final file, not just an identical competing copy.
            current = os.fstat(f.fileno())
            for row in pending:
                if current.st_nlink != 1 or _id(current) != row["id"]:
                    continue
                try:
                    dest.with_name(row["name"]).lstat()
                except FileNotFoundError:
                    journal.forget(row)
                except OSError:
                    pass  # Cannot prove the partial is absent.
        return True


def _space(folder, size):
    if shutil.disk_usage(folder).free < size + RESERVE:
        raise ValueError("Free up space on the destination. Lanes leaves 256 MiB free.")


@contextmanager
def _partial(dest, stamp, src, info):
    row = journal.lookup(src, dest, stamp)
    parent_id = _id(dest.parent.stat())  # _sync holds the folder pin.
    expected = row.get("parent_id")
    if expected is None and "folder" in row and Path(row["folder"]) == dest.parent:
        expected = row["folder_id"]  # Older files copied straight into the root.
    if expected is not None and parent_id != expected:
        raise ValueError("The partial copy folder was replaced. Restore the original folder first.")
    part = dest.with_name(row["name"]) if row else None
    if part and os.path.lexists(part):
        _safe(part)
        disposition = _OPEN_EXISTING
    else:
        if row and expected is None:
            raise ValueError("Cannot verify this folder without the original partial file. "
                             "Restore it or choose another destination.")
        _space(dest.parent, stamp[2])
        part = dest.with_name(".lanes-" + uuid.uuid4().hex + ".part")
        disposition = _CREATE_NEW
    with _file_stream(part, _READ | _WRITE | _DELETE, 0, disposition, "r+b") as out:
        handle = msvcrt.get_osfhandle(out.fileno())
        try:
            s = os.fstat(out.fileno())
            if (_attributes(handle) & _UNSUPPORTED_ATTRIBUTES or not stat.S_ISREG(s.st_mode)
                    or s.st_nlink != 1 or s.st_size > stamp[2]
                    or disposition == _OPEN_EXISTING and _id(s) != row["id"]):
                raise ValueError("The partial copy changed. Move it aside before resuming.")
            # Bind older journal rows only after opening and verifying their
            # exact partial file. A second interruption then has the same guard.
            if disposition == _CREATE_NEW or "parent_id" not in row:
                previous = row or None
                row = {"dest": str(dest), "src": str(src), "stamp": stamp,
                       "id": _id(s), "name": part.name,
                       "folder": info["folder"], "folder_id": info["folder_id"], "parent_id": parent_id}
                journal.remember(row, previous)
        except BaseException:
            if disposition == _CREATE_NEW:
                _discard(handle)
            raise
        yield part, out, row


def _copy(src, dest, info, expected=None, *, published=None):
    # _sync keeps the source and destination directories pinned throughout.
    _check()
    _safe(src)
    with _file_stream(src, _READ, 1, _OPEN_EXISTING, "rb") as inp:
        stamp = _stamp(os.fstat(inp.fileno()))
        if (_attributes(msvcrt.get_osfhandle(inp.fileno())) & _UNSUPPORTED_ATTRIBUTES
                or expected is not None and stamp[:2] != expected):
            raise ValueError("The source was replaced. Choose it again.")
        size = stamp[2]
        zone = _zone(src)
        info.update(name=src.name, size=size, done=0, state="Checking")
        digest = _digest(inp)
        if os.path.lexists(dest):
            def candidates(path):
                return published.get((src, path, tuple(stamp[:3])), ()) if published else ()

            if _same(dest, size, digest, zone, candidates(dest)):
                info["unchanged"] += 1
                return
            # A changed file gets a deterministic version alongside the first.
            version = hashlib.sha256((digest + repr(zone)).encode()).hexdigest()[:16]
            dest = dest.with_name(f"{dest.stem} (Lanes {version}){dest.suffix}")
            if os.path.lexists(dest):
                if not _same(dest, size, digest, zone, candidates(dest)):
                    raise ValueError("A different file already uses the version name.")
                info["unchanged"] += 1
                return
        inp.seek(0)
        with _partial(dest, stamp, src, info) as (part, out, row):
            info.update(state="Copying", partial=str(part))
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
            if _digest(out) != digest or _stamp(os.fstat(inp.fileno())) != stamp or _zone(src) != zone:
                raise ValueError("The source changed or verification failed.")
            _check()
            existing = _zone(part)
            if existing != zone:
                if existing is not None:
                    raise ValueError("The partial copy's Windows security marker changed.")
                with _file_stream(str(part) + ":Zone.Identifier", _WRITE, 7, _CREATE_NEW, "wb") as marker:
                    marker.write(zone)
                    marker.flush()
                    os.fsync(marker.fileno())
            handle = msvcrt.get_osfhandle(out.fileno())
            ticks = stamp[3] // 100 + 116444736000000000
            mtime = wt.FILETIME(ticks & 0xffffffff, ticks >> 32)
            if not _kernel.SetFileTime(handle, None, None, ct.byref(mtime)):
                raise ct.WinError(ct.get_last_error())
            _check()
            if not _publish_recovery(handle, dest):
                raise FileExistsError("Another file already uses the destination name.")
    info.update(copied=info["copied"] + 1, partial="", latest=str(dest))
    journal.forget(row)


def _sync(plan, info):
    with ExitStack() as roots:
        src = _checked_path(plan["source"], roots)
        folder = _checked_path(plan["folder"], roots)
        roots.enter_context(_pin_folder(folder, _UNSUPPORTED_ATTRIBUTES))
        if src.is_dir():
            roots.enter_context(_pin_folder(src, _UNSUPPORTED_ATTRIBUTES))
        if _pair(src, folder) != plan:
            raise ValueError("A drive or folder has been replaced. Choose the pair again.")
        legacy = {}
        published = {}
        parents = journal.check_pair(plan, legacy=legacy, published=published)
        info.update(folder=plan["folder"], folder_id=plan["folder_id"])
        # A nested destination can also be selected directly. Honor its
        # previous binding before checking any existing files or versions.
        if folder in parents and plan["folder_id"] != parents[folder]:
            raise ValueError("The partial copy folder was replaced. Restore the original folder first.")
        _verify_legacy_parent(folder, legacy.get(folder))
        if src.is_file():
            return _copy(src, folder / src.name, info, plan["source_id"], published=published)
        pending = [(src, folder / src.name)]
        while pending:
            _check()
            source, output = pending.pop()
            _sync_folder(source, output, pending, info, parents.get(output), legacy.get(output), published)


def _verify_legacy_parent(folder, partials):
    # Only inspect validated partial names under a pinned, selected directory.
    for name, identity in partials or ():
        part = folder / name
        if not os.path.lexists(part):
            raise ValueError("Cannot verify this folder without the original partial file. "
                             "Restore it or choose another destination.")
        _safe(part)
        with _file_stream(part, _READ, 1, _OPEN_EXISTING, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (_attributes(msvcrt.get_osfhandle(stream.fileno())) & _UNSUPPORTED_ATTRIBUTES
                    or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or _id(info) != identity):
                raise ValueError("The original partial file changed. Restore it or choose another destination.")


def _sync_folder(source, output, pending, info, expected_parent=None, legacy=None, published=None):
    with ExitStack() as pins:
        _checked_path(source, pins)
        pins.enter_context(_pin_folder(source, _UNSUPPORTED_ATTRIBUTES))
        _checked_path(output.parent, pins)
        pins.enter_context(_pin_folder(output.parent, _UNSUPPORTED_ATTRIBUTES))
        # Do not recreate a missing partial directory or publish anything
        # inside a replacement nested under the same selected backup root.
        if expected_parent is None and not legacy:
            output.mkdir(exist_ok=True)
        elif not os.path.lexists(output):
            raise ValueError("The partial copy folder was removed or replaced. Restore the original folder first.")
        pins.enter_context(_pin_folder(output, _UNSUPPORTED_ATTRIBUTES))
        if expected_parent is not None and _id(output.stat()) != expected_parent:
            raise ValueError("The partial copy folder was replaced. Restore the original folder first.")
        _safe(output)
        _verify_legacy_parent(output, legacy)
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
                    _copy(*pair, info, published=published)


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
        summary = dict(_job or store.get(LAST) or {}, busy=_worker is not None, hourly=bool(store.get(PLAN)))
        summary.pop("folder_id", None)
        summary.pop("source_volume", None)
        return summary


def _start(plan, source_is_file=False):
    global _worker, _job
    _stop.clear()
    _job = dict(source=plan["source"], source_volume=plan["source_id"][0], source_is_file=source_is_file,
                folder=plan["folder"], folder_id=plan["folder_id"], state="Starting",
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
            # A paused manual copy has no hourly plan. Check its original
            # folder before replacing LAST, even when no partial exists yet.
            last = store.get(LAST)
            if isinstance(last, dict) and last.get("state") in ("Paused", "Interrupted", "Stopped"):
                if (isinstance(last.get("folder"), str) and Path(last["folder"]) == Path(plan["folder"])
                        and "folder_id" in last and last["folder_id"] != plan["folder_id"]):
                    raise ValueError("The backup drive or folder was replaced. Reconnect it or choose another destination.")
                if (isinstance(last.get("source"), str) and Path(last["source"]) == Path(plan["source"])
                        and "source_volume" in last and last["source_volume"] != plan["source_id"][0]):
                    raise ValueError("The source drive was replaced. Reconnect it or choose another source.")
            journal.check_pair(plan)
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


@contextmanager
def _file_stream(path, access, share, disposition, mode):
    handle = _open_handle(path, access, share, disposition)
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_BINARY | (os.O_RDWR if "+" in mode else 0))
    except OSError:
        if disposition == _CREATE_NEW and access & _DELETE:
            _discard(handle)  # a file this call just made
        _kernel.CloseHandle(handle)
        raise
    # Keep sole ownership of the descriptor until even a failed buffer
    # construction is cleaned up. Never try to reclaim a recycled handle.
    try:
        try:
            stream = os.fdopen(fd, mode, closefd=False)
        except BaseException:
            if disposition == _CREATE_NEW and access & _DELETE:
                _discard(handle)
            raise
        with stream:
            yield stream
    finally:
        os.close(fd)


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
