"""One on-demand extraction at a time. No files are published until verification succeeds."""
from contextlib import ExitStack, closing, contextmanager
import ctypes as ct
from ctypes import wintypes as wt
import hashlib
import json
import re
import sqlite3
import store
import msvcrt
import os
from pathlib import Path
import shutil
import stat
import tempfile
import threading
import time
from typing import NamedTuple
import uuid
import winreg

import archive_policy as policy
import archive_reader as reader
import filer
import file_power as power

RESERVE = 512 * 1024 * 1024
_MAX_PATH = 32767
_MAX_RECORD = 12 * _MAX_PATH + 1024
_AUTO_HASH_BYTES = 8 * 1024 ** 2
_RECENT = 128
_READ_LIMIT = 4 * _RECENT
_JOURNAL_BYTES = _RECENT * _MAX_RECORD
_STAGE_SCHEMA = "CREATE TABLE stages (job TEXT PRIMARY KEY, record TEXT)"
_JOB_ID = re.compile(r"[a-f0-9]{32}")
_STAGE = re.compile(r"\.lanes-extract-[a-z0-9_]{8}", re.I | re.ASCII)
_RESTART_UNAVAILABLE = "This extraction can no longer be restarted. Open the original archive again."
_SOURCE_CHANGED = "The original archive or its parts changed or are unavailable. Open the archive again."
_LOCK = threading.RLock()
_SCAN = threading.Lock()
_plans = {}
_jobs = {}
_thread = None
_closing = False
_verification = None
_STALE = object()
_system_registry = winreg
_session_receipts = {}
_get_value = ct.windll.advapi32.RegGetValueW
_get_value.argtypes = [wt.HKEY, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
                       ct.POINTER(wt.DWORD), wt.LPVOID, ct.POINTER(wt.DWORD)]
_get_value.restype = wt.LONG


class Cancelled(Exception):
    pass


class _Retained(OSError):
    def __init__(self, stage):
        super().__init__(f"Temporary files retained for review in {stage}")


class _Restart(NamedTuple):
    fingerprint: str
    stage: Path
    parent_id: list[int]
    stage_id: list[int]


def _folder(folder):
    if not isinstance(folder, str) or not 3 <= len(folder) <= _MAX_PATH or not Path(folder).is_absolute():
        raise ValueError("Choose a local output folder.")
    why = filer._into(folder)
    if why:
        raise ValueError(why)
    parent = Path(folder).resolve(strict=True)
    if not parent.is_dir() or filer._into(str(parent)):
        raise ValueError("Choose a writable local folder.")
    return parent


def free(folder):
    return shutil.disk_usage(_folder(folder)).free


def _space(folder, remaining):
    if remaining + RESERVE > shutil.disk_usage(folder).free:
        raise ValueError("Not enough space. Leave at least 512 MiB free after extraction.")


class _FileBasicInfo(ct.Structure):
    _fields_ = [("creation", ct.c_longlong), ("access", ct.c_longlong),
                ("write", ct.c_longlong), ("change", ct.c_longlong), ("attributes", wt.DWORD)]


def _change_time(path):
    # FILE_READ_ATTRIBUTES and FileBasicInfo. This also detects edits that
    # restore the last-write timestamp.
    handle = power._open_handle(path, 0x80, 7, power._OPEN_EXISTING)
    try:
        info = _FileBasicInfo()
        if not power._kernel.GetFileInformationByHandleEx(handle, 0, ct.byref(info), ct.sizeof(info)):
            return 0  # Keep ordinary extraction available without restart provenance.
        return info.change
    finally:
        power._kernel.CloseHandle(handle)


def _stamp(parts):
    stamps = []
    for name in parts:
        st = Path(name).lstat()
        if not stat.S_ISREG(st.st_mode) or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Choose regular archive files on this PC.")
        stamps.append((*_token(st), st.st_size, st.st_mtime_ns, _change_time(name)))
    return stamps


def _unchanged(path, parts, stamp):
    # Re-discover siblings as well as checking original file identities. Keep
    # the original selection since old-style .r00 sets may start in .part1.rar.
    try:
        current, _ = policy.resolve_parts(path)
        return current == parts and _stamp(current) == stamp
    except (OSError, ValueError):
        return False


def discard(ref=None):
    """A dismissed review must not retain any archive entry names or metadata."""
    with _LOCK:
        if ref is None:
            _plans.clear()
        elif _job_id(ref):
            _plans.pop(ref, None)


def scan(path):
    # The existing bridge accepts opaque IDs for recovery operations.
    if isinstance(path, dict):
        if len(path) == 1 and _job_id(path.get("prepare_restart")):
            return _prepare_restart(path["prepare_restart"])
        if len(path) not in (1, 2) or not _job_id(path.get("restart")) or (
            len(path) == 2 and not _job_id(path.get("verification"))
        ):
            raise ValueError(_RESTART_UNAVAILABLE)
    elif (not isinstance(path, str) or not 3 <= len(path) <= _MAX_PATH
          or not Path(path).is_absolute() or filer._allowed(path)):
        raise ValueError("Choose a local archive.")
    if not _SCAN.acquire(blocking=False):
        raise ValueError("Another archive is being checked. Try again shortly.")
    try:
        if isinstance(path, dict):
            return _verify_restart(path["restart"], path.get("verification"))
        parts, folder = policy.resolve_parts(path)
        return _review(path, parts, _stamp(parts), folder, Path(parts[0]).parent)
    finally:
        _SCAN.release()


def _review(path, parts, stamp, folder, parent, restart=None, *, check=None, ref=None):
    if filer._name_ok(folder):
        raise ValueError("Invalid output folder name.")
    raw = reader.scan(parts) if check is None else reader.scan(parts, check=check)
    if check is not None:
        check()
    rows = policy.validate([dict(r) for r in raw])
    if not _unchanged(path, parts, stamp):
        raise ValueError("Archive changed during review. Open it again.")
    available = shutil.disk_usage(parent).free
    with _LOCK:
        if check is not None:
            check()
        ref = ref or uuid.uuid4().hex
        _plans.clear()
        _plans[ref] = (path, parts, stamp, folder, raw, rows, restart)
    return dict(id=ref, name=Path(parts[0]).name, parts=len(parts), rows=rows,
                destination=str(parent), folder=folder, free=available,
                offer_restart=not restart and _AUTO_HASH_BYTES < sum(t[3] for t in stamp) <= policy.MAX_BYTES)


def add(ref, destination, indices):
    global _thread
    if not _job_id(ref):
        raise ValueError("Open the archive again to refresh its contents.")
    parent = _folder(destination)
    with _LOCK:
        if _closing or ref not in _plans:
            raise ValueError("Open the archive again to refresh its contents.")
        plan = _plans[ref]
        _, parts, _, folder, _, rows, restart = plan
        if restart and parent != _local_path(destination):
            raise ValueError("The output folder changed. Choose a local folder without links.")
        verify = isinstance(indices, dict) and set(indices) == {"indices", "verify"} and indices["verify"] is True
        if verify:
            indices = indices["indices"]
        if not isinstance(indices, list) or not indices or len(indices) > len(rows) or any(
            type(i) is not int or not 0 <= i < len(rows) or rows[i]["kind"] != "file" for i in indices
        ) or len(set(indices)) != len(indices):
            raise ValueError("Choose one or more safe files.")
        destination_id = _restart_destination(parent, restart) if restart else None
        total = sum(rows[i]["size"] for i in indices)
        _space(parent, total)
        if sum(1 for j in _jobs.values() if j["status"] in ("waiting", "running")) >= 8:
            raise ValueError("Wait for an archive to finish before adding another.")
        while len(_jobs) >= 32:
            oldest = next(i for i,j in _jobs.items() if j["status"] not in ("waiting","running"))
            del _jobs[oldest]
        job_id = uuid.uuid4().hex
        _jobs[job_id] = dict(id=job_id, name=Path(parts[0]).name, status="waiting", done=0, total=total,
                             destination=str(parent / folder), message="", _stop=threading.Event(),
                             _verify=verify, _spec=(plan, parent, set(indices), destination_id))
        del _plans[ref]
        if _thread is None:
            _thread = threading.Thread(target=_run, name="Lanes archive extraction", daemon=True)
            _thread.start()
        return job_id


def _journal_path():
    return Path(os.path.abspath(store.db_path())).with_suffix(".archive-stages.sqlite")


def _pin_journal_folders(pins, path, *, create=False):
    if not _local_drive(_local_path(str(path))):
        raise ValueError("Local journal unavailable.")
    for folder in reversed(path.parents):
        if folder != folder.parent:
            try:
                pins.enter_context(power._pin_folder(folder))
            except FileNotFoundError:
                if not create:
                    raise
                # Only create a missing component beneath its pinned parent.
                # exist_ok would follow a directory link to check its target.
                folder.mkdir()
                pins.enter_context(power._pin_folder(folder))


@contextmanager
def _journal():
    # The on-disk database is always a standalone snapshot. SQLite must never
    # open or recover sidecars beside it, even on a refresh that prunes records.
    path = _journal_path()
    with ExitStack() as pins:
        try:
            _pin_journal_folders(pins, path)
            handle = power._open_handle(path, power._READ, 1, power._OPEN_EXISTING)
        except FileNotFoundError:
            yield None
            return
        pins.callback(power._kernel.CloseHandle, handle)
        if power._attributes(handle) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("The extraction journal changed.")
        _owned(path)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            deadline = time.monotonic() + 2
            db.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, _MAX_RECORD + 4096)
            db.execute("PRAGMA trusted_schema=OFF")
            # Both the original and the current writer use this schema. In
            # particular, a declared rowid column must never shadow the ID.
            schema = db.execute("SELECT sql FROM main.sqlite_schema WHERE name='stages'").fetchone()
            if schema not in ((_STAGE_SCHEMA,), (_STAGE_SCHEMA[:-1] + " NOT NULL)",)):
                raise ValueError("The extraction journal changed.")
            yield db


@contextmanager
def _journal_writer(path, *, create):
    # Serialize snapshot replacement across processes. No data is read from
    # or written to the lock file, even if someone replaces it.
    with ExitStack() as pins:
        _pin_journal_folders(pins, path, create=create)
        lock = path.with_suffix(".lock")
        deadline = time.monotonic() + 0.25
        while True:
            try:
                try:
                    handle = power._open_handle(lock, power._READ, 0, power._OPEN_EXISTING)
                except FileNotFoundError:
                    handle = power._open_handle(lock, power._READ, 0, power._CREATE_NEW)
                break
            except OSError as exc:
                if exc.winerror not in (32, 80, 183) or time.monotonic() > deadline:
                    raise
                time.sleep(.01)
        pins.callback(power._kernel.CloseHandle, handle)
        _owned(lock)
        yield


def _pending_digest(info, data):
    return _digest_record(json.dumps(_token(info))) + hashlib.sha256(data).digest()


def _clear_pending(temp):
    # A crash between lifting delete-on-close and renaming can leave one
    # complete snapshot. Remove only a file matching our identity AND bytes.
    try:
        info = _owned(temp)
    except FileNotFoundError:
        return
    if info.st_size > _JOURNAL_BYTES + 4 * 1024 ** 2:
        return
    with _receipts() as key:
        expected = _read_registry(key, "pending", 64) if key is not None else b""
    if expected[:32] == _digest_record(json.dumps(_token(info))):
        with power._file_stream(temp, power._READ | power._DELETE, 0, power._OPEN_EXISTING, "rb") as source:
            current = _owned(temp, info)
            if current.st_size == info.st_size and _pending_digest(current, source.read(info.st_size)) == expected:
                power._discard(msvcrt.get_osfhandle(source.fileno()))


def _publish_journal(db, path):
    # Write a new file and rename by its exclusive handle. A crash leaves
    # either complete snapshot readable; neither SQLite nor the rename writes
    # through an existing destination name.
    temp = path.with_suffix(".pending")
    _clear_pending(temp)
    access = power._READ | power._WRITE | power._DELETE
    with power._file_stream(temp, access, 0, power._CREATE_NEW, "w+b") as output:
        handle = msvcrt.get_osfhandle(output.fileno())
        try:
            # A process exit while writing or flushing closes the exclusive
            # handle and Windows removes the unfinished file. Keep a single
            # reserved name so even an exit at the rename cannot leak a series.
            created = _owned(temp)
            if not power._discard(handle):
                raise ct.WinError(ct.get_last_error())
            data = db.serialize()
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
            name = ("\\\\?\\" + str(path)).encode("utf-16-le")
            offset = power._RenameInfo.name.offset
            buffer = ct.create_string_buffer(max(offset + len(name) + 2, ct.sizeof(power._RenameInfo)))
            info = power._RenameInfo.from_buffer(buffer)
            info.replace, info.length = 1, len(name)
            ct.memmove(ct.addressof(buffer) + offset, name, len(name))
            deadline = time.monotonic() + 0.25
            try:
                with _receipts(write=True, create=True) as key:
                    _save_binary(key, "pending", _pending_digest(created, data))
            except OSError:
                pass  # No authority to clean a stranded file on a later run.
            keep = ct.c_ubyte(0)
            if not power._kernel.SetFileInformationByHandle(handle, power._FILE_DISPOSITION_INFO,
                                                            ct.byref(keep), ct.sizeof(keep)):
                raise ct.WinError(ct.get_last_error())
            while not power._kernel.SetFileInformationByHandle(handle, power._FILE_RENAME_INFO, buffer, len(buffer)):
                error = ct.get_last_error()
                if error not in (5, 32) or time.monotonic() > deadline:
                    raise ct.WinError(error)
                time.sleep(.01)
        except BaseException:
            power._discard(handle)
            raise


@contextmanager
def _receipts(*, write=False, create=False):
    # A journal file can be replaced, including alongside the old receipt DB.
    # Keep the authority in per-user Windows state, scoped to this profile.
    # Store only digests, with neither paths nor archive contents here.
    scope = os.path.normcase(os.path.abspath(store.db_path())).encode("utf-8")
    if winreg is _system_registry and (os.environ.get("LANES_DB") or os.environ.get("LANES_HOME")):
        # Disposable WebView profiles must never leave registry entries.
        with _LOCK:
            if scope not in _session_receipts:
                _session_receipts.clear()
                _session_receipts[scope] = {}
            session = _session_receipts[scope]
        yield session
        return
    name = "Software\\Lanes\\ArchiveRestarts\\" + hashlib.sha256(scope).hexdigest()
    access = winreg.KEY_QUERY_VALUE | (winreg.KEY_SET_VALUE if write else 0)
    open_key = winreg.CreateKeyEx if create else winreg.OpenKey
    try:
        key = open_key(winreg.HKEY_CURRENT_USER, name, 0, access)
    except OSError:
        if write:
            raise
        yield None
        return
    with key as opened:
        yield opened


def _forget(job):
    _change_stages(remove={job: None})


def _token(info):
    return [info.st_dev, info.st_ino, info.st_birthtime_ns]


def _job_id(value):
    return isinstance(value, str) and len(value) == 32 and _JOB_ID.fullmatch(value)


def _local_path(raw):
    if not isinstance(raw, str) or not 3 <= len(raw) <= _MAX_PATH or not re.match(r"[A-Za-z]:\\", raw):
        raise ValueError("Choose a path on a local disk.")
    path = Path(raw)
    if str(path) != raw or any(not policy._valid_component(part) for part in path.parts[1:]):
        raise ValueError("Choose a path on a local disk.")
    return path


def _local_drive(path):
    return ct.windll.kernel32.GetDriveTypeW(path.anchor) in (2, 3)


def _stage_record(value):
    record = json.loads(value)
    if not isinstance(record, list) or len(record) not in (3, 5):
        raise ValueError("Invalid stage record.")
    path, parent_id, stage_id = record[:3]
    stage = _local_path(path)
    if not _STAGE.fullmatch(stage.name) or any(
        not isinstance(token, list) or len(token) != 3 or any(type(i) is not int for i in token)
        for token in (parent_id, stage_id)
    ):
        raise ValueError("Invalid stage record.")
    if len(record) == 5:
        _local_path(record[3])
        if not isinstance(record[4], str) or not re.fullmatch("[a-f0-9]{64}", record[4]):
            raise ValueError("Invalid stage record.")
    return stage, parent_id, stage_id


def _verified_stage(record):
    stage, parent_id, stage_id = record
    if not _local_drive(stage):
        return None
    with ExitStack() as pins:
        for ancestor in reversed(stage.parents):
            if ancestor != ancestor.parent:
                pins.enter_context(power._pin_folder(ancestor))
        if _token(_owned(stage.parent, folder=True)) != parent_id:
            return None
        try:
            info = _owned(stage, folder=True)
            matched = _token(info) == stage_id
        except (FileNotFoundError, ValueError):
            matched = False
        if not matched:
            # Only prune once the original parent is available. Never inspect
            # any children or use a retained stage as the destination.
            return _STALE
        # A live extractor holds DELETE access. This handle excludes it,
        # including when the stage belongs to another process.
        with _pin(stage, info):
            return stage, parent_id, stage_id


def _digest_record(value):
    return hashlib.sha256(value.encode("utf-8")).digest()


def _save_binary(key, name, data):
    if isinstance(key, dict):
        key[name] = data
    else:
        winreg.SetValueEx(key, name, 0, winreg.REG_BINARY, data)


def _read_registry(key, name, capacity):
    if isinstance(key, dict):
        return key.get(name, b"")
    data = (ct.c_ubyte * capacity)()
    size = wt.DWORD(capacity)
    if _get_value(int(key), None, name, 8, None, data, ct.byref(size)) == 0:
        return bytes(data[:size.value])
    return b""


def _receipt_map(key):
    # One bounded binary value. A snapshot cannot leave per-job registry
    # entries behind. Keep the complete index, including jobs beyond the
    # first page and the current extraction until it publishes.
    raw = _read_registry(key, "receipts", _READ_LIMIT * 64) if key is not None else b""
    if len(raw) % 64:
        return {}
    return {raw[i:i+32].decode("ascii"): raw[i+32:i+64] for i in range(0, len(raw), 64)
            if re.fullmatch(b"[a-f0-9]{32}", raw[i:i+32])}


def _source_record(receipts, job, value):
    if receipts.get(job) == _digest_record(value):
        return json.loads(value)[3:] or None
    return None


def _source_digest(parts, stamp, check):
    digest = hashlib.sha256()
    if sum(token[3] for token in stamp) > policy.MAX_BYTES:
        raise ValueError(_SOURCE_CHANGED)
    for part, token in zip(parts, stamp, strict=True):
        check()
        digest.update(json.dumps([part, token]).encode("ascii"))
        with power._file_stream(part, power._READ, 1, power._OPEN_EXISTING, "rb") as source:
            remaining = token[3]
            while remaining:
                check()
                block = source.read(min(power.BLOCK, remaining))
                if not block:
                    raise ValueError(_SOURCE_CHANGED)
                digest.update(block)
                remaining -= len(block)
            if source.read(1):
                raise ValueError(_SOURCE_CHANGED)
    return digest.hexdigest()


@contextmanager
def _pin_original(path, *, check=lambda: None, expected=None, reviewed=None):
    # Pin the ancestry before checking its children. Pin each verified part
    # against writes and renames before the decoder opens any file by name.
    with ExitStack() as pins:
        try:
            check()
            source = _local_path(path)
            if (not source.name or not _local_drive(source)
                    or any(_STAGE.fullmatch(part) for part in source.parts[1:])):
                raise ValueError(_SOURCE_CHANGED)
            for ancestor in reversed(source.parents):
                if ancestor != ancestor.parent:
                    check()
                    pins.enter_context(power._pin_folder(ancestor))
            if filer._allowed(path):
                raise ValueError(_SOURCE_CHANGED)
            parts, folder = policy.resolve_parts(path)
            stamp = _stamp(parts)
            if (any(not token[1] or not token[2] or not token[-1] for token in stamp)
                    or (reviewed is not None and (parts, stamp) != reviewed)):
                raise ValueError(_SOURCE_CHANGED)
            for part in parts:
                check()
                handle = power._open_handle(part, power._READ, 1, power._OPEN_EXISTING)
                pins.callback(power._kernel.CloseHandle, handle)
            if not _unchanged(path, parts, stamp):
                raise ValueError(_SOURCE_CHANGED)
            fingerprint = _source_digest(parts, stamp, check)
            if (expected is not None and fingerprint != expected) or not _unchanged(path, parts, stamp):
                raise ValueError(_SOURCE_CHANGED)
        except (OSError, ValueError):
            raise ValueError(_SOURCE_CHANGED) from None
        yield parts, stamp, folder, fingerprint


def _restart_destination(parent, restart):
    identity = _owned(parent, folder=True)
    if parent == restart.stage.parent and _token(identity) != restart.parent_id:
        raise ValueError("The original output folder changed. Choose a new destination.")
    for path in (parent, *parent.parents):
        info = identity if path == parent else _owned(path, folder=True)
        if _STAGE.fullmatch(path.name) or _token(info) == restart.stage_id:
            raise ValueError("Choose a destination outside the temporary extraction folder.")
    return identity


def _prepare_restart(job):
    global _verification
    with _LOCK:
        if _closing or _SCAN.locked() or job in _jobs:
            raise ValueError(_RESTART_UNAVAILABLE)
        token = uuid.uuid4().hex
        _verification = (token, job, threading.Event())
        return token


def _verify_restart(job, token):
    global _verification
    with _LOCK:
        if token is None:
            token = uuid.uuid4().hex
            _verification = (token, job, threading.Event())
        if _verification is None or _verification[:2] != (token, job):
            raise ValueError(_RESTART_UNAVAILABLE)
        stop = _verification[2]

    def check():
        if stop.is_set():
            raise Cancelled()

    try:
        check()
        return _restart(job, check, token)
    except Cancelled:
        return None
    finally:
        with _LOCK:
            if _verification and _verification[0] == token:
                _verification = None


def _restart(job, check, token):
    with _LOCK:
        if _closing or job in _jobs:
            raise ValueError(_RESTART_UNAVAILABLE)
    try:
        with _journal() as db:
            if db is None:
                raise ValueError(_RESTART_UNAVAILABLE)
            with closing(_stage_rows(db, job=job)) as rows:
                row = next(rows, None)
        if row is None:
            raise ValueError(_RESTART_UNAVAILABLE)
        _, value, stage = row
        with _receipts() as key:
            origin = _source_record(_receipt_map(key), job, value)
        verified = _verified_stage(stage) if origin else None
    except (OSError, TypeError, ValueError, RecursionError, sqlite3.Error):
        verified = None
    if verified is None or verified is _STALE:
        raise ValueError(_RESTART_UNAVAILABLE)
    path, expected = origin
    restart = _Restart(expected, *verified)
    with _pin_original(path, expected=expected, check=check) as (parts, stamp, folder, _):
        check()
        parent = _folder(str(restart.stage.parent))
        if parent != restart.stage.parent:
            raise ValueError("The original output folder changed. Review the archive again.")
        _restart_destination(parent, restart)
        return _review(path, parts, stamp, folder, parent, restart, check=check, ref=token)


def _stage_rows(db, *, job=None):
    # SQLite TEXT length stops at a NUL, and Python's default SQLite text
    # conversion raises before callers can skip invalid UTF-8. Check byte
    # lengths before returning bounded BLOBs for per-row decoding.
    fields = """
        CASE WHEN typeof(job)='text' AND octet_length(job)=32 THEN CAST(job AS BLOB) END,
        CASE WHEN typeof(record)='text' AND octet_length(record)<=? THEN CAST(record AS BLOB) END"""
    if job is not None:
        query = db.execute(f"SELECT {fields} FROM main.stages INDEXED BY sqlite_autoindex_stages_1 WHERE job=?",
                           (_MAX_RECORD, job))
    else:
        query = db.execute(f"SELECT {fields} FROM main.stages NOT INDEXED ORDER BY rowid DESC LIMIT ?",
                           (_MAX_RECORD, _READ_LIMIT))
    with closing(query):
        for ident, value in query:
            try:
                ident = ident.decode("ascii") if ident is not None else None
                if not _job_id(ident) or value is None or (job is not None and ident != job):
                    raise ValueError("Invalid stage record.")
                value = value.decode("utf-8")
                stage = _stage_record(value)
            except (ValueError, TypeError, RecursionError):
                yield None
            else:
                yield ident, value, stage


def _write_receipts(receipts, rows, added):
    retained = {job for job, _ in rows}
    updated = {}
    if added is not None:
        job, value = added
        updated[job] = _digest_record(value)
    updated.update((job, digest) for job, digest in receipts.items() if job in retained)
    if receipts == updated:
        return
    data = b"".join(job.encode("ascii") + digest for job, digest in updated.items())
    try:
        with _receipts(write=True, create=True) as key:
            _save_binary(key, "receipts", data)
    except OSError:
        pass  # A receipt alone cannot authorize an archive open.


def _change_stages(*, add=None, remove=None, receipt=None):
    path = _journal_path()
    removed = set()
    rows = []
    with _journal_writer(path, create=add is not None):
        # Retain receipt-backed records before the bounded set of recent
        # fallback records. Rebuilding never deletes an untrusted SQL key.
        with _receipts() as key, _journal() as db:
            receipts = _receipt_map(key)
            if db is not None:
                with closing(_reminder_rows(db, receipts)) as candidates:
                    size = len(add[1].encode("utf-8")) if add is not None else 0
                    capacity = _READ_LIMIT if add is None else _READ_LIMIT - 1
                    for job, value, _ in candidates:
                        if remove and job in remove and (remove[job] is None or remove[job] == value):
                            removed.add(job)
                            continue
                        size += len(value.encode("utf-8"))
                        if size > _JOURNAL_BYTES or len(rows) == capacity:
                            break
                        rows.append((job, value))
        if add is None and not removed:
            return
        with closing(sqlite3.connect(":memory:")) as snapshot:
            with snapshot:
                snapshot.execute(_STAGE_SCHEMA)
                snapshot.executemany("INSERT INTO stages VALUES (?,?)", reversed(rows))
                if add is not None:
                    snapshot.execute("INSERT INTO stages VALUES (?,?)", add)
            _publish_journal(snapshot, path)
        _write_receipts(receipts, rows, receipt)


def _prune_stale(stale):
    if not stale:
        return
    try:
        _change_stages(remove=stale)
    except (OSError, ValueError, sqlite3.Error):
        return  # A busy journal should not hide other reminders.


def _reminder_rows(db, receipts):
    seen = set()
    # The trusted recent IDs let a restart survive a flood of newer SQLite
    # records. Each ID still needs its matching journal record and digest.
    for job in receipts:
        try:
            with closing(_stage_rows(db, job=job)) as rows:
                row = next(rows, None)
        except sqlite3.Error:
            continue
        if row is not None and _source_record(receipts, job, row[1]) is not None:
            seen.add(job)
            yield row
    for row in _stage_rows(db):
        if row is not None and row[0] not in seen:
            yield row


def _interrupted(active):
    stale = {}
    shown = 0
    with _receipts() as key:
        receipts = _receipt_map(key)
        # Close the snapshot before checking folders which may be offline or
        # busy, so even a slow scan of old reminders cannot block publication.
        candidates = []
        size = 0
        with _journal() as db:
            if db is None:
                return
            with closing(_reminder_rows(db, receipts)) as rows:
                try:
                    for job, value, stage in rows:
                        if job in active:
                            continue
                        size += len(value.encode("utf-8"))
                        if size > _JOURNAL_BYTES:
                            break
                        candidates.append((job, value, stage))
                except sqlite3.Error:
                    if not candidates:
                        raise
        for job, value, stage in candidates:
            try:
                verified = _verified_stage(stage)
                if verified is _STALE:
                    stale[job] = value
                if verified is None or verified is _STALE:
                    continue
                restartable = _source_record(receipts, job, value) is not None
            except (OSError, TypeError, ValueError, RecursionError):
                continue
            path = str(stage[0])
            guidance = "Review the folder." if restartable else "Review the folder and open the original archive again."
            yield dict(id=job, name="Unfinished extraction", status="failed", done=0, total=0,
                       destination=path, restartable=restartable,
                       message=f"Temporary files may be incomplete. {guidance} {path}")
            shown += 1
            if shown == _RECENT:
                break
    _prune_stale(stale)


def jobs():
    with _LOCK:
        existing = set(_jobs)
    try:
        reminders = list(_interrupted(existing))
    except (OSError, ValueError, sqlite3.Error):
        reminders = []
    # The queue can change during filesystem checks. Always return live jobs
    # from the final snapshot so a running job cannot lose its cancel button.
    with _LOCK:
        current = [{k:v for k,v in job.items() if not k.startswith("_")} for job in _jobs.values()]
        return [j for j in reminders if j["id"] not in _jobs] + current


def busy():
    with _LOCK:
        return _thread is not None or _SCAN.locked()


def cancel(job_id):
    if isinstance(job_id, dict):
        token = job_id.get("verification")
        if len(job_id) != 1 or not _job_id(token):
            return False
        with _LOCK:
            plan = _plans.get(token)
            if plan is not None and plan[6] is not None:
                del _plans[token]
                return True
            if _verification and _verification[0] == token:
                _verification[2].set()
                return True
            return False
    if not _job_id(job_id):
        return False
    with _LOCK:
        j = _jobs.get(job_id)
        if not j or j["status"] not in ("running","waiting"):
            return False
        j["_stop"].set()
        if j["status"] == "waiting":
            j.update(status="cancelled", message="Cancelled")
            j.pop("_spec", None)
        return True


def shutdown():
    global _closing
    with _LOCK:
        _closing = True
        if _verification:
            _verification[2].set()
        for job_id in _jobs:
            cancel(job_id)
        worker = _thread
    if worker:
        worker.join(timeout=5)


def _run():
    global _thread
    while True:
        with _LOCK:
            j = next((job for job in _jobs.values() if job["status"]=="waiting"), None)
            if j is None:
                _thread = None
                return
            j["status"] = "running"
        try:
            _extract(j)
        except Cancelled as exc:
            with _LOCK:
                j.update(status="cancelled", message=str(exc) or "Cancelled")
        except Exception as exc:
            message = str(exc) if isinstance(exc, _Retained) else str(exc)[:400]
            with _LOCK:
                j.update(status="failed", message=message or "Extraction failed.")
        finally:
            with _LOCK:
                j.pop("_spec", None)
            del j


def _extract(j):
    plan, parent, _, _ = j["_spec"]
    path, parts, stamp = plan[:3]
    restart = plan[6]

    def check():
        if j["_stop"].is_set():
            raise Cancelled()

    check()
    if _folder(str(parent)) != parent:
        raise ValueError("The archive or destination changed. Review it again.")
    _space(parent, j["total"])
    with ExitStack() as sources:
        fingerprint = None
        if restart:
            sources.enter_context(_pin_original(path, check=check, expected=restart.fingerprint))
            fingerprint = restart.fingerprint
        elif not _unchanged(path, parts, stamp):
            raise ValueError("The archive or destination changed. Review it again.")
        elif j["_verify"] or sum(t[3] for t in stamp) <= _AUTO_HASH_BYTES:
            try:
                *_, fingerprint = sources.enter_context(_pin_original(str(Path(path)), check=check,
                                                                      reviewed=(parts, stamp)))
            except ValueError:
                pass  # Ordinary extraction still works without restart provenance.
        check()
        _extract_to(j, parent, parts, check, fingerprint)


def _record_stage(job, stage, parent_id, stage_id, path, fingerprint):
    record = [str(stage), _token(parent_id), _token(stage_id)]
    if fingerprint is not None:
        record.extend((str(Path(path)), fingerprint))
    value = json.dumps(record)
    row = job, value
    _change_stages(add=row, receipt=row if fingerprint is not None else None)


def _extract_to(j, parent, parts, check, fingerprint):
    plan, _, _, destination_id = j["_spec"]
    mark = b""
    for part in parts:
        try:
            with open(str(part)+":Zone.Identifier","rb") as source:
                mark = source.read(4096)
            if mark:
                break
        except FileNotFoundError:
            pass
    identity = _owned(parent, destination_id, folder=True)
    with ExitStack() as pins:
        for directory in reversed((parent, *parent.parents)):
            if directory != directory.parent:
                pins.enter_context(power._pin_folder(directory))
        _owned(parent, identity, folder=True)
        if plan[6]:
            _restart_destination(parent, plan[6])
        check()
        stage = Path(tempfile.mkdtemp(prefix=".lanes-extract-", dir=parent))
        key = j["id"]
        recorded = False
        try:
            with ExitStack() as stack:
                try:
                    stage_id = _owned(stage, folder=True)
                    handle = stack.enter_context(_pin(stage, stage_id, delete=True))
                except (OSError, ValueError) as exc:
                    raise _Retained(stage) from exc
                try:
                    _record_stage(key, stage, identity, stage_id, plan[0], fingerprint)
                    recorded = True
                except (OSError, ValueError, sqlite3.Error):
                    # Recovery is optional. Never replace an unreadable
                    # journal or abandon an empty stage because it is busy.
                    pass
                _unpack(j, stage, handle, mark, check)
        finally:
            if recorded:
                try:
                    stage.lstat()
                except FileNotFoundError:
                    try:
                        _forget(key)
                    except (OSError, ValueError, sqlite3.Error):
                        pass  # A stale record cannot pass the identity checks.
                except OSError:
                    pass


def _owned(path, previous=None, *, folder=False):
    info = path.lstat()
    valid = stat.S_ISDIR(info.st_mode) if folder else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    if (not valid or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT or not info.st_ino
            or (previous is not None and (not os.path.samestat(previous, info)
                or previous.st_birthtime_ns != info.st_birthtime_ns))):
        raise ValueError("The extraction folder changed. No files published.")
    return info


@contextmanager
def _pin(path, identity, *, delete=False):
    # Deny directory replacement until the checked handle is released.
    access = power._LIST | (power._DELETE if delete else 0)
    flags = power._OPEN_REPARSE_POINT | power._BACKUP_SEMANTICS
    handle = power._open_handle(path, access, 1, power._OPEN_EXISTING, flags)
    try:
        _owned(path, identity, folder=True)
        yield handle
    finally:
        power._kernel.CloseHandle(handle)


def _check_file(path, identity, expected, check, cleanup):
    # Verify and, for rollback only, discard via the very same no-follow
    # handle. Deny other writes or renames until both operations complete.
    access = power._READ | (power._DELETE if cleanup else 0)
    with power._file_stream(path, access, 1, power._OPEN_EXISTING, "rb") as source:
        info = _owned(path, identity)
        if (info.st_size != identity.st_size or info.st_mtime_ns != identity.st_mtime_ns
                or power._digest(source, check) != expected):
            raise ValueError("An extracted file was modified.")
        if cleanup:
            power._discard(msvcrt.get_osfhandle(source.fileno()))


def _check_tree(root, contents, check, *, cleanup=False):
    # Only walk children we created. Windows refuses disposition of
    # nonempty directories, leaving unexpected files untouched.
    children = contents.get(root, {})
    if not cleanup:
        with os.scandir(root) as listing:
            for item in listing:
                check()
                if Path(item.name) not in children:
                    raise ValueError("Unexpected files in the extraction folder.")
    for name, (identity, digest) in children.items():
        if not cleanup or digest is not None:
            check()
        child = root / name
        try:
            if digest is None:
                with _pin(child, identity, delete=cleanup) as handle:
                    _check_tree(child, contents, check, cleanup=cleanup)
                    if cleanup:
                        power._discard(handle)
            else:
                _check_file(child, identity, digest, check, cleanup)
        except (ValueError, OSError):
            if not cleanup:
                raise
            # Preserve changed or inaccessible entries, continue with safe
            # siblings. Disposing the root below detects retained content.


@contextmanager
def _watch_stage(stage):
    # Keep the final input and output checks from invalidating one another.
    # No secondary thread. Only the staging subtree is watched, only while
    # verifying the completed output. No access-time notifications.
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    start = kernel.FindFirstChangeNotificationW
    start.argtypes = [wt.LPCWSTR, wt.BOOL, wt.DWORD]
    start.restype = wt.HANDLE
    wait = kernel.WaitForSingleObject
    wait.argtypes = [wt.HANDLE, wt.DWORD]
    wait.restype = wt.DWORD
    close = kernel.FindCloseChangeNotification
    close.argtypes = [wt.HANDLE]
    # File names, directory names, attributes, size and last write.
    event = start("\\\\?\\" + str(stage), True, 0x1F)
    if event == ct.c_void_p(-1).value:
        raise ct.WinError(ct.get_last_error())
    try:
        yield lambda: wait(event, 0) == 258  # WAIT_TIMEOUT
    finally:
        close(event)


def _unpack(j, stage, handle, mark, check):
    (path, parts, stamp, folder, raw, rows, _), parent, selected, _ = j["_spec"]
    contents = {}
    parents = ExitStack()
    writer = ExitStack()
    stream = None
    created = digest = None
    size = 0
    remain = 0
    current = None

    def begin(i, entry):
        nonlocal stream, remain, current, created, size, digest
        check()
        if stream is not None or not 0 <= i < len(raw) or raw[i] != entry:
            raise ValueError("The archive contents changed.")
        if i not in selected:
            return False
        selected.remove(i)
        name = rows[i]["name"]
        current = stage.joinpath(*name.split("/"))
        if not current.is_relative_to(stage) or any(filer._name_ok(bit) for bit in name.split("/")):
            raise ValueError("Unsafe archive path.")
        directory = stage
        for bit in name.split("/")[:-1]:
            children = contents.setdefault(directory, {})
            bit = Path(bit)
            directory /= bit
            if bit not in children:
                directory.mkdir()
                children[bit] = (_owned(directory, folder=True), None)
            parents.enter_context(_pin(directory, children[bit][0]))
        if current.parent.resolve(strict=True) != current.parent:
            raise ValueError("The output path changed.")
        remain = size = rows[i]["size"]
        _space(parent, j["total"] - j["done"])
        stream = writer.enter_context(power._file_stream(
            current, power._WRITE | power._DELETE, 1, power._CREATE_NEW, "wb"))
        created = _owned(current)
        digest = hashlib.sha256()
        return True

    def write(data):
        nonlocal remain
        check()
        if stream is None or len(data) > remain or j["done"] + len(data) > j["total"]:
            raise ValueError("Archive exceeded the declared size.")
        _space(parent, j["total"] - j["done"])
        if stream.write(data) != len(data):
            raise OSError("Could not write the entire file.")
        digest.update(data)
        j["done"] += len(data)
        remain -= len(data)

    def end():
        nonlocal stream
        if remain:
            raise ValueError("An extracted file was incomplete.")
        if mark:
            with power._file_stream(str(current)+":Zone.Identifier", power._WRITE, 7,
                                    power._CREATE_NEW, "wb") as zone:
                zone.write(mark)
        stream = None
        writer.close()  # Windows finalizes mtime on closing the writer.
        info = _owned(current, created)
        if info.st_size != size:
            raise ValueError("An extracted file changed size.")
        contents.setdefault(current.parent, {})[Path(current.name)] = (info, digest.hexdigest())
        parents.close()

    try:
        reader.stream(parts, begin, write, end, check)
        check()
        _space(parent, 0)
        if selected or stream is not None or j["done"] != j["total"]:
            raise ValueError("Archive incomplete or changed. No files published.")
        with _watch_stage(stage) as unchanged:
            _check_tree(stage, contents, check)
            if not _unchanged(path, parts, stamp):
                raise ValueError("Archive changed. No files published.")
            with _LOCK:
                check()
                if parent.resolve(strict=True) != parent:
                    raise ValueError("Output folder changed during extraction.")
                target = parent / filer.free_name(str(parent), folder, folder_like=True)
                _space(parent, 0)  # Reading back large outputs can take minutes.
                if not unchanged():
                    raise ValueError("The extraction folder changed before publication.")
                if not power._publish_recovery(handle, target):
                    raise ValueError("The extraction destination is already in use.")
                stage = None
                j.update(destination=str(target), status="done", message="Extracted")
    finally:
        try:
            if stream is not None:
                # Only the original exclusive writer may discard an unfinished
                # file. Never reacquire its path after close to guess ownership.
                power._discard(msvcrt.get_osfhandle(stream.fileno()))
        finally:
            try:
                writer.close()
            finally:
                parents.close()
                if stage is not None:
                    retained = _Retained(stage)
                    try:
                        _check_tree(stage, contents, check, cleanup=True)
                    except Cancelled:
                        raise Cancelled(f"Cancelled. {retained}") from None
                    if not power._discard(handle):
                        raise retained
