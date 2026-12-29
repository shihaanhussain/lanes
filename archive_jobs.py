"""One on-demand extraction at a time. No files are published until verification succeeds."""
import os
from pathlib import Path
import shutil
import stat
import tempfile
import threading
import uuid

import archive_policy as policy
import archive_reader as reader
import filer

RESERVE = 512 * 1024 * 1024
_LOCK = threading.RLock()
_SCAN = threading.Lock()
_plans = {}
_jobs = {}
_thread = None
_closing = False


class Cancelled(Exception):
    pass


def _folder(folder):
    if not isinstance(folder, str) or not Path(folder).is_absolute():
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


def _stamp(parts):
    stamps = []
    for name in parts:
        st = os.stat(name, follow_symlinks=False)
        if not stat.S_ISREG(st.st_mode) or getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Choose regular archive files on this PC.")
        stamps.append((st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns))
    return stamps


def discard(ref=None):
    """A dismissed review must not retain any archive entry names or metadata."""
    with _LOCK:
        if ref is None:
            _plans.clear()
        else:
            _plans.pop(ref, None)


def scan(path):
    if not isinstance(path,str) or not Path(path).is_absolute() or filer._allowed(path):
        raise ValueError("Choose a local archive.")
    if not _SCAN.acquire(blocking=False):
        raise ValueError("Another archive is being checked. Try again shortly.")
    try:
        parts, folder = policy.resolve_parts(path)
        if not parts or filer._name_ok(folder):
            raise ValueError("Invalid output folder name.")
        stamp = _stamp(parts)
        raw = reader.scan(parts)
        rows = policy.validate([dict(r) for r in raw])
        if _stamp(parts) != stamp:
            raise ValueError("Archive changed during review. Open it again.")
        parent = str(Path(parts[0]).parent)
        ref = uuid.uuid4().hex
        with _LOCK:
            while len(_plans) >= 1:
                _plans.pop(next(iter(_plans)))
            _plans[ref] = (parts, stamp, folder, raw, rows)
        return dict(id=ref, name=Path(parts[0]).name, parts=len(parts), rows=rows,
                    destination=parent, folder=folder, free=shutil.disk_usage(parent).free)
    finally:
        _SCAN.release()


def add(ref, destination, indices):
    global _thread
    parent = _folder(destination)
    with _LOCK:
        if _closing or ref not in _plans:
            raise ValueError("Open the archive again to refresh its contents.")
        plan = _plans[ref]
        parts, stamp, folder, raw, rows = plan
        if not isinstance(indices, list) or not indices or len(indices) > len(rows) or any(
            type(i) is not int or not 0 <= i < len(rows) or rows[i]["kind"] != "file" for i in indices
        ) or len(set(indices)) != len(indices):
            raise ValueError("Choose one or more safe files.")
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
                             _spec=(plan, parent, set(indices)))
        del _plans[ref]
        if _thread is None:
            _thread = threading.Thread(target=_run, name="Lanes archive extraction", daemon=True)
            _thread.start()
        return job_id


def jobs():
    with _LOCK:
        return [{k:v for k,v in job.items() if not k.startswith("_")} for job in _jobs.values()]


def busy():
    with _LOCK:
        return _thread is not None or _SCAN.locked()


def cancel(job_id):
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
        except Cancelled:
            with _LOCK:
                j.update(status="cancelled", message="Cancelled")
        except Exception as exc:
            with _LOCK:
                j.update(status="failed", message=str(exc)[:400] or "Extraction failed.")
        finally:
            with _LOCK:
                j.pop("_spec", None)
            del j


def _extract(j):
    (parts, stamp, folder, raw, rows), parent, selected = j["_spec"]
    def check():
        if j["_stop"].is_set():
            raise Cancelled()
    check()
    if _stamp(parts) != stamp or _folder(str(parent)) != parent:
        raise ValueError("The archive or destination changed. Review it again.")
    _space(parent, j["total"])
    mark = b""
    for part in parts:
        try:
            with open(str(part)+":Zone.Identifier","rb") as source:
                mark = source.read(4096)
            if mark:
                break
        except FileNotFoundError:
            pass
    identity = parent.stat()
    stage = Path(tempfile.mkdtemp(prefix=".lanes-extract-", dir=parent))
    stream = None
    remain = 0
    current = None

    def begin(i, entry):
        nonlocal stream, remain, current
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
            directory /= bit
            directory.mkdir(exist_ok=True)
            if directory.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError("Links are not allowed in the output folder.")
        if current.parent.resolve(strict=True) != current.parent:
            raise ValueError("The output path changed.")
        remain = rows[i]["size"]
        _space(parent, j["total"] - j["done"])
        stream = current.open("xb")
        return True

    def write(data):
        nonlocal remain
        check()
        if stream is None or len(data) > remain or j["done"] + len(data) > j["total"]:
            raise ValueError("Archive exceeded the declared size.")
        _space(parent, j["total"] - j["done"])
        if stream.write(data) != len(data):
            raise OSError("Could not write the entire file.")
        j["done"] += len(data)
        remain -= len(data)

    def end():
        nonlocal stream
        stream.close()
        stream = None
        if remain:
            raise ValueError("An extracted file was incomplete.")
        if mark:
            with open(str(current)+":Zone.Identifier","wb") as zone:
                zone.write(mark)

    try:
        reader.stream(parts, begin, write, end, check)
        check()
        if selected or stream is not None or j["done"] != j["total"] or _stamp(parts) != stamp:
            raise ValueError("Archive incomplete or changed. No files published.")
        _space(parent, 0)
        with _LOCK:
            check()
            if not os.path.samestat(identity, parent.stat()) or parent.resolve(strict=True) != parent:
                raise ValueError("Output folder changed during extraction.")
            target = parent / filer.free_name(str(parent), folder, folder_like=True)
            stage.rename(target)  # Windows refuses to replace any existing destination
            stage = None
            j.update(destination=str(target), status="done", message="Extracted")
    finally:
        try:
            if stream:
                stream.close()
        finally:
            if stage is not None and os.path.samestat(identity, parent.stat()):
                shutil.rmtree(stage)

