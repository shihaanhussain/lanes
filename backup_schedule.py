"""Opt-in daily snapshots of the local Lanes database."""
import os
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
            raise OSError("Invalid schedule file.")
        return info.st_mtime

    def _save_time(self, when):
        with tempfile.NamedTemporaryFile(prefix="daily-backup-", dir=self.marker.parent,
                                         delete=False) as tmp:
            part = Path(tmp.name)
        try:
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

    def start(self):
        with self._lock:
            try:
                self._sync(self._saved_time())
            except (OSError, RuntimeError):
                self._failed = True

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
        from file_power import _pin_folder

        def publish(part, dest):
            with self._lock, self._exclusive():
                if cancel.is_set() or self._saved_time() != expected:
                    raise InterruptedError("Schedule changed.")
                # Reserve this due time before publishing. A marker write error
                # must never leave another full backup behind on every retry.
                self._save_time(time.time())
                try:
                    part.rename(dest)
                except OSError:
                    self._save_time(expected)
                    raise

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
            except (OSError, RuntimeError):
                self._stop()
                self._failed = True
                return
            self._next = None
            self._workers.add(worker)
        try:
            saved = self._snapshot(cancel, expected)
        except (OSError, ValueError, sqlite3.Error, InterruptedError):
            saved = None
        finally:
            with self._lock:
                self._workers.discard(worker)
        with self._lock:
            if cancel is not self._cancel:
                return
            self._failed = saved is None
            try:
                self._arm(time.time() + (RETRY if self._failed else DAY))
            except RuntimeError:
                self._failed = True
