"""Read the existing Lanes recovery records without running any recovery actions."""
import json
import msvcrt
import os
import re
import sqlite3
import stat
import time
from contextlib import ExitStack, closing, contextmanager
from itertools import islice

import file_power
import lanes
import store

MAX_RECORD = 1024 * 1024
HISTORY_LIMIT = 25
BACKUP_LIMIT = 25
BACKUP_SCAN_LIMIT = 4096
BACKUP_NAME = re.compile(r"(lanes|before-restore)-[0-9]{8}-[0-9]{6}-[a-z0-9_]{8}\.db")


def _decode(raw):
    if not raw or len(raw) > MAX_RECORD:
        return None
    try:
        value = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        return None
    return value


def _record(raw):
    value = _decode(raw)
    return value if isinstance(value, dict) else None


def _plain(info, kind):
    return kind(info.st_mode) and not store._recovery_reparse(info)


@contextmanager
def _pinned_file(path, *, live=False):
    """Open the entry itself and keep its name stable until the reader closes."""
    path = path.absolute()
    with ExitStack() as pins:
        for folder in reversed(path.parents):
            if folder != folder.parent:
                pins.enter_context(file_power._pin_folder(folder))
        # Share writes for the live SQLite store, but never share deletion.
        stream = pins.enter_context(file_power._file_stream(
            path, file_power._READ, 3 if live else 1, file_power._OPEN_EXISTING, "rb"))
        attrs = file_power._attributes(msvcrt.get_osfhandle(stream.fileno()))
        info = os.fstat(stream.fileno())
        if (attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT or not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1):
            raise ValueError("Invalid recovery file")
        yield stream


def _engine_state():
    damaged = False
    for path in (lanes.STATE, lanes.STATE.with_suffix(".undo")):
        try:
            with _pinned_file(path) as stream:
                record = _record(stream.read(MAX_RECORD + 1))
                if (record is not None and "daemon_pid" in record
                        and (record["daemon_pid"] is None or type(record["daemon_pid"]) is int)
                        and isinstance(record.get("paused", []), list)
                        and all(record.get(key) is None or isinstance(record[key], dict)
                                for key in ("session", "tweaks", "owners", "boosted", "calmed"))):
                    return record, False
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            pass
        damaged = True
    return {}, damaged


def _database():
    settings, failures = {}, []
    damaged = False
    path = store.DB.absolute()
    # Keep SQLite on the checked profile file while allowing concurrent writers.
    with ExitStack() as pins:
        pins.enter_context(_pinned_file(path, live=True))
        for suffix in ("-wal", "-shm", "-journal"):
            try:
                pins.enter_context(_pinned_file(path.with_name(path.name + suffix), live=True))
            except FileNotFoundError:
                pass
        db = pins.enter_context(closing(sqlite3.connect(
            path.as_uri() + "?mode=ro", uri=True, timeout=0.25)))
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_RECORD)
        db.execute("PRAGMA trusted_schema=OFF")
        deadline = time.monotonic() + 1
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        for key, raw in db.execute("""
            SELECT key, CAST(value AS BLOB) FROM settings WHERE key IN
            ('file_power_last', 'slot_restore', 'desktop_mouse_restore', 'sound_restore', 'native_hz_undo')
        """):
            value = _decode(raw)
            if not isinstance(value, list if key == "sound_restore" else dict):
                damaged = True
                continue
            settings[key] = bool(value) if key == "sound_restore" else value
        for end, raw in db.execute("""
            SELECT end, CAST(data AS BLOB) FROM sessions WHERE id IN
                (SELECT id FROM sessions ORDER BY start DESC, id DESC LIMIT ?)
            ORDER BY start DESC, id DESC
        """, (HISTORY_LIMIT,)):
            record = _record(raw)
            if record is None or not isinstance(record.get("not_restored", []), list):
                damaged = True
                continue
            failed = record.get("not_restored")
            if failed:
                failures.append({
                    "end": end if type(end) in (int, float) and 0 < end < 253402300800 else None,
                    "count": len(failed),
                })
    return settings, failures, damaged


def _backups():
    try:
        folder = store._recovery_folder()
    except FileNotFoundError:
        return [], False
    found = []
    with os.scandir(folder) as entries:
        for index, entry in enumerate(islice(entries, BACKUP_SCAN_LIMIT + 1)):
            if index == BACKUP_SCAN_LIMIT:
                break
            match = BACKUP_NAME.fullmatch(entry.name)
            if not match:
                continue
            try:
                info = (folder / entry.name).lstat()
            except FileNotFoundError:
                continue
            if _plain(info, stat.S_ISREG) and info.st_nlink == 1 and info.st_size > 0:
                found.append({
                    "name": entry.name,
                    "kind": "safety" if match[1] == "before-restore" else "automatic",
                })
        else:
            index = -1
    found.sort(key=lambda item: item["name"].removeprefix("before-restore-").removeprefix("lanes-"), reverse=True)
    return found[:BACKUP_LIMIT], index == BACKUP_SCAN_LIMIT or len(found) > BACKUP_LIMIT


def snapshot(copy_busy):
    """Return a bounded summary using public labels and backup basenames only."""
    unavailable = []
    state, damaged = _engine_state()
    if damaged:
        unavailable.append("engine")
    try:
        settings, failures, damaged = _database()
        if damaged:
            unavailable.append("database")
    except FileNotFoundError:
        settings, failures = {}, []
    except (OSError, sqlite3.Error, ValueError):
        unavailable.append("database")
        settings, failures = {}, []
    try:
        backups, more_backups = _backups()
    except (OSError, ValueError):
        unavailable.append("backups")
        backups, more_backups = [], False

    active = bool(state.get("daemon_pid") and lanes._lanes_alive(state["daemon_pid"], state))
    session = state.get("session") or {}
    active_mode = active and bool(state.get("profile") or session)
    copy = None if copy_busy else (settings.get("file_power_last") or {}).get("state")
    display = settings.get("native_hz_undo") or {}
    return {
        "interrupted_mode": bool(not active and (state.get("profile") or session)),
        "interrupted_copy": copy if copy in ("Interrupted", "Paused", "Stopped") else None,
        "pending": [
            name for name, present in (
                ("mode", not active_mode and any(state.get(key) for key in ("tweaks", "paused", "boosted", "calmed"))),
                ("mouse", not active_mode and (settings.get("slot_restore") or settings.get("desktop_mouse_restore"))),
                ("audio", not active_mode and settings.get("sound_restore")),
                ("display", display.get("stage") in ("trying", "keeping", "undoing")
                 and display.get("before") is not None and display.get("after") is not None),
            ) if present
        ],
        "failures": failures,
        "backups": backups,
        "more_backups": more_backups,
        "unavailable": unavailable,
    }
