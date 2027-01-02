"""Opt-in daily snapshots of the local Lanes database."""
import math
import os
import re
import sqlite3
import stat
import tempfile
import threading
import time
from contextlib import closing, contextmanager, ExitStack
from pathlib import Path

import db_safety

DAY = 24 * 60 * 60
RETRY = 60 * 60
# A relative timer alone can miss sleep or a wall-clock adjustment.
RECHECK = 300


class _InvalidSchedule(OSError):
    """A malformed marker must not be treated as temporary file contention."""


class BackupSchedule:
    def __init__(self, db):
        self.db = db
        # Local to this profile. Restoring SQLite never changes the schedule.
        self.marker = db.with_name(db.name + ".daily-backup")
        self._lock = threading.Lock()
        self._timer = self._cancel = self._next = None
        self._workers = set()
        self._failed = self._closed = False

    def _saved_time(self):
        try:
            info = self.marker.lstat()
        except FileNotFoundError:
            return None
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise _InvalidSchedule("Invalid schedule file.")
        if not info.st_size:
            return info.st_mtime  # Original schedule or completed publication.

        # A nonempty marker is the write-ahead reservation. Never infer success
        # from a timestamp alone after an interruption. Only the same verified
        # file at its final name proves the rename completed.
        import file_power as fp
        try:
            with ExitStack() as pins:
                for parent in reversed(self.marker.parents):
                    pins.enter_context(fp._pin_folder(parent))
                with fp._file_stream(self.marker, fp._READ, 7, fp._OPEN_EXISTING, "rb") as stream:
                    current = os.fstat(stream.fileno())
                    if (not stat.S_ISREG(current.st_mode) or current.st_nlink != 1
                            or current.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                        raise ValueError
                    if not current.st_size:  # Another owner finalized it.
                        return current.st_mtime
                    if current.st_size > 256:
                        raise ValueError
                    previous, name, device, inode = stream.read(257).decode("ascii").split("|")
                previous = float(previous)
                identity = (int(device), int(inode))
                if (not math.isfinite(previous)
                        or not re.fullmatch(r"lanes-\d{8}-\d{6}-[a-z0-9_]+\.db", name)):
                    raise ValueError
                folder = self.db.parent / "backups"
                try:
                    pins.enter_context(fp._pin_folder(folder))
                    saved = (folder / name).lstat()
                except FileNotFoundError:
                    return previous
                if (stat.S_ISREG(saved.st_mode) and not saved.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                        and (saved.st_dev, saved.st_ino) == identity):
                    return current.st_mtime
                return previous
        except ValueError:
            raise _InvalidSchedule("Invalid daily backup reservation.") from None

    def _save_time(self, when, reservation=b""):
        tmp = tempfile.NamedTemporaryFile(prefix="daily-backup-", dir=self.marker.parent,
                                          delete=False)
        part = Path(tmp.name)
        try:
            with tmp:
                if reservation:
                    tmp.write(reservation)
                    tmp.flush()
                    os.fsync(tmp.fileno())
            os.utime(part, (when, when))
            os.replace(part, self.marker)
        finally:
            part.unlink(missing_ok=True)

    @contextmanager
    def _exclusive(self):
        # Serialize only the short final publish or toggle, never the copy.
        # SQLite supplies cross-process exclusion for this exact database.
        if not self.db.exists():
            yield
            return
        with closing(sqlite3.connect(self.db.resolve().as_uri()+"?mode=rw", uri=True, timeout=1)) as con:
            con.execute("BEGIN IMMEDIATE")
            yield

    def _arm(self, deadline):
        self._stop()
        cancel = threading.Event()
        delay = min(RECHECK, max(0, deadline - time.time()))
        timer = threading.Timer(delay, self._run, (cancel,))
        timer.name = "Lanes daily backup"
        timer.daemon = True
        # Caller holds the lock. A zero-delay callback must acquire it first.
        timer.start()
        self._cancel, self._timer, self._next = cancel, timer, deadline

    def _stop(self):
        if self._cancel is not None:
            self._cancel.set()
        if self._timer is not None:
            self._timer.cancel()
        self._timer = self._cancel = self._next = None

    def _sync(self, saved):
        if saved is None or self._closed:
            self._stop()
            return
        if self._cancel is not None and self._next is None:
            return  # Already saving.
        now = time.time()
        if self._failed and self._next is not None and self._next <= now + RETRY:
            deadline = self._next
        else:
            deadline = saved + DAY if saved <= now else now
        if self._timer is None or deadline != self._next or deadline <= now:
            self._arm(deadline)

    def _retry_marker(self):
        # A sharing violation at startup or after sleep must not permanently
        # disarm an enabled schedule. Only re-read the marker on this wake.
        # Never shorten a failed snapshot's one-hour backoff.
        now = time.time()
        deadline = now + RECHECK
        if self._failed and self._next is not None and now < self._next <= now + RETRY:
            deadline = self._next
        try:
            self._arm(deadline)
        except RuntimeError:
            self._failed = True

    def start(self):
        with self._lock:
            if self._closed:
                return
            try:
                self._sync(self._saved_time())
            except (_InvalidSchedule, RuntimeError):
                self._failed = True
            except OSError:
                # Only start a background recheck if opt-in is present.
                if self._cancel is None and self.marker.is_file(follow_symlinks=False):
                    self._retry_marker()

    def stop(self):
        with self._lock:
            self._closed = True
            self._stop()
            workers = list(self._workers)
        # Let active workers discard unpublished files before the process exits.
        for worker in workers:
            if worker is not threading.current_thread():
                worker.join()

    def _status(self, on):
        if not on:
            message = "Daily backups are off."
        elif self._next is None:
            message = "Saving daily backup…" if self._cancel is not None else "Daily backups could not start. Turn off and on to retry."
        elif self._next <= time.time():
            message = "Daily backup due now."
        else:
            when = time.strftime("%x %X", time.localtime(self._next))
            message = (f"Could not save the daily backup. Check free space and folder access. Next attempt at {when}."
                       if self._failed else f"Next backup at {when}.")
        return dict(on=on, available=True, message=message)

    def status(self):
        with self._lock:
            try:
                saved = self._saved_time()
            except OSError:
                return dict(on=False, available=False, message="Could not read the daily backup schedule.")
            try:
                self._sync(saved)
            except RuntimeError:
                self._failed = True
            return self._status(saved is not None)

    def set_enabled(self, enabled):
        if type(enabled) is not bool:
            raise ValueError("Choose whether to enable daily backups.")
        with self._lock:
            if self._closed:
                raise RuntimeError("Lanes is quitting.")
            try:
                with self._exclusive():
                    saved = self._saved_time()
                    if enabled and saved is None:
                        now = time.time()
                        self._failed = False
                        self._arm(now + DAY)
                        try:
                            self._save_time(now)
                        except OSError:
                            self._stop()
                            raise
                    elif enabled:
                        self._sync(saved)
                    else:
                        if saved is not None:
                            self.marker.unlink(missing_ok=True)
                        self._stop()
            except (OSError, RuntimeError, sqlite3.Error):
                raise RuntimeError("Could not change the daily backup schedule.") from None
            return self._status(enabled)

    def _snapshot(self, cancel, expected):
        import file_power as fp
        import msvcrt
        from file_power import _pin_folder

        def publish(part, dest, proof):
            identity, fingerprint, check = proof
            with fp._file_stream(
                    part, fp._READ | fp._DELETE, 0, fp._OPEN_EXISTING, "rb") as snapshot:
                handle = msvcrt.get_osfhandle(snapshot.fileno())
                info = os.fstat(snapshot.fileno())
                if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                        or fp._attributes(handle) & fp._UNSUPPORTED_ATTRIBUTES
                        or (info.st_dev, info.st_ino) != identity):
                    raise OSError("The verified snapshot changed before publication.")
                if db_safety.snapshot_digest(snapshot, check) != fingerprint:
                    raise OSError("The snapshot contents changed before publication.")
                with self._lock, self._exclusive():
                    if cancel.is_set() or self._saved_time() != expected:
                        raise InterruptedError("Schedule changed.")
                    # Reserve this due time before publishing. A marker write error
                    # must never leave another full backup behind on every retry.
                    now = time.time()
                    reservation = f"{expected}|{dest.name}|{info.st_dev}|{info.st_ino}".encode("ascii")
                    self._save_time(now, reservation)
                    if not fp._publish_recovery(handle, dest):
                        raise FileExistsError("A backup already uses this filename.")
                    try:
                        self._save_time(now)
                    except OSError:
                        # The durable reservation also represents a successful
                        # publish. Leave it intact if compaction fails.
                        pass

        directory = self.db.parent / "backups"
        with ExitStack() as pins:
            for parent in reversed(directory.parents):
                pins.enter_context(_pin_folder(parent))
            directory.mkdir(exist_ok=True)
            pins.enter_context(_pin_folder(directory))
            return db_safety.before_upgrade(self.db, cancelled=cancel.is_set, publish=publish)

    def _run(self, cancel):
        worker = threading.current_thread()
        with self._lock:
            if cancel is not self._cancel:
                return
            try:
                expected = self._saved_time()
                now = time.time()
                if expected is None:
                    self._stop()
                    return
                # Re-check the marker on every wake, including stale callbacks
                # from a second Lanes process or after clock correction.
                if now - DAY < expected <= now:
                    self._failed = False
                    self._arm(expected + DAY)
                    return
                if self._failed and now < self._next <= now + RETRY:
                    self._arm(self._next)
                    return
            except (_InvalidSchedule, RuntimeError):
                self._stop()
                self._failed = True
                return
            except OSError:
                self._retry_marker()
                return
            self._next = None
            self._workers.add(worker)
        saved = None
        try:
            saved = self._snapshot(cancel, expected)
        except (OSError, ValueError, sqlite3.Error, RuntimeError):
            pass
        finally:
            # Unexpected errors still reach the thread's exception handler.
            # Leave a retry only if this worker still owns the schedule.
            with self._lock:
                self._workers.discard(worker)
                if cancel is self._cancel:
                    self._failed = saved is None
                    try:
                        self._arm(time.time() + (RETRY if self._failed else DAY))
                    except RuntimeError:
                        self._failed = True
