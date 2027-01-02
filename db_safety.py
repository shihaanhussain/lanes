"""Verify a self-contained snapshot before any upgrade touches an existing database."""
import errno
import hashlib
import os
import sqlite3
import shutil
import tempfile
import time
from contextlib import closing, nullcontext
from pathlib import Path

SCHEMA_VERSION = 1


def check_version(con):
    version = con.execute("PRAGMA user_version").fetchone()[0]
    if not 0 <= version <= SCHEMA_VERSION:
        raise ValueError("This database needs a newer version of Lanes.")
    return version


def snapshot_digest(stream, check):
    digest = hashlib.sha256()
    while block := stream.read(1024 * 1024):
        check()
        digest.update(block)
    return digest.digest()


def before_upgrade(db=None, *, cancelled=None, publish=None, restore_size=None):
    if db is None:
        home = Path(os.environ.get("LANES_HOME") or Path.home()/".lanes")
        db = Path(os.environ.get("LANES_DB") or home/"lanes.db")
    if (cancelled and cancelled()) or not db.exists() or not db.stat().st_size:
        return None
    directory = db.parent/"backups"
    directory.mkdir(exist_ok=True)
    prefix = "before-restore-" if restore_size is not None else "lanes-"
    guarded = bool(publish) or restore_size is not None
    with tempfile.NamedTemporaryFile(prefix=time.strftime(prefix + "%Y%m%d-%H%M%S-"),
                                     suffix=".tmp", dir=directory, delete=False) as tmp:
        part = Path(tmp.name)
        if publish:
            created = os.fstat(tmp.fileno())
            identity = (created.st_dev, created.st_ino)
    dest = part.with_suffix(".db")
    published = False
    try:
        deadline = time.monotonic() + 45
        def check_deadline():
            if cancelled and cancelled():
                raise InterruptedError("Backup stopped.")
            if time.monotonic() > deadline:
                raise TimeoutError("The database is busy. Close Lanes and try again.")
        with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro", uri=True)) as src, closing(sqlite3.connect(part)) as out:
            check_version(src)
            def progress(status, remaining, total):
                check_deadline()
                if guarded and (remaining == 0 or remaining // 4096 != progress.last):
                    progress.last = remaining // 4096
                    check_space(remaining)

            # Daily copies may grow indefinitely. Always reserve at least
            # 1 GiB or another full database, whichever is larger.
            if guarded:
                page_size = src.execute("PRAGMA page_size").fetchone()[0]
                pages = src.execute("PRAGMA page_count").fetchone()[0]
                reserve = max(1 << 30, page_size * pages)
                if restore_size is not None:
                    # Keep space for the replacement WAL and its eventual checkpoint.
                    reserve += 2 * restore_size
                def check_space(left):
                    if shutil.disk_usage(directory).free < reserve + page_size * left:
                        if restore_size is not None:
                            raise OSError(errno.ENOSPC, "Not enough space for a safe restore.")
                        raise OSError("Not enough space for daily backup.")
                check_space(pages)
                progress.last = None
            src.backup(out, pages=256, progress=progress)
            out.execute("PRAGMA journal_mode=DELETE")
            if publish:
                # Bind the bytes undergoing quick_check to the final handle.
                with part.open("rb") as stream:
                    fingerprint = snapshot_digest(stream, check_deadline)
            # The backup writer can return cached pages even if the disk file
            # was damaged. Validate scheduled snapshots using a new reader.
            reader = (closing(sqlite3.connect(part.as_uri() + "?mode=ro&immutable=1", uri=True))
                      if publish else nullcontext(out))
            with reader as snapshot:
                if cancelled:
                    def stop_verification():
                        return int(cancelled() or time.monotonic() > deadline)
                    snapshot.set_progress_handler(stop_verification, 1000)
                if snapshot.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                    raise ValueError("Backup verification failed. The update was stopped.")
                snapshot.execute("SELECT key,value,updated FROM settings LIMIT 0")
                snapshot.execute("SELECT start,end,profile,game,data FROM sessions LIMIT 0")
            if publish:
                verified = part.lstat()
                if (verified.st_dev, verified.st_ino) != identity:
                    raise OSError("The snapshot file changed during verification.")
        if cancelled:
            check_deadline()
        if publish:
            publish(part, dest, (identity, fingerprint, check_deadline))
        else:
            part.rename(dest)
        published = True
        return dest
    except sqlite3.Error as exc:
        raise ValueError("The Lanes database could not be backed up. The update was stopped.") from exc
    finally:
        if publish and not published:
            # Only discard the file we made. A replacement at the same path
            # belongs to someone else even if publication failed.
            import file_power as fp
            import msvcrt
            try:
                with fp._file_stream(part, fp._READ | fp._DELETE, 0, fp._OPEN_EXISTING, "rb") as stream:
                    info = os.fstat(stream.fileno())
                    if (info.st_dev, info.st_ino) == identity and not fp._discard(msvcrt.get_osfhandle(stream.fileno())):
                        raise OSError("Could not remove the incomplete backup.")
            except FileNotFoundError:
                pass
        elif not publish:
            part.unlink(missing_ok=True)
