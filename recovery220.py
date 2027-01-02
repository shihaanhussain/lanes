"""Validate local snapshots and recover saved preferences after confirmation."""

import json
import math
import os
import secrets
import sqlite3
import threading
import time
from contextlib import ExitStack, closing, contextmanager
from dataclasses import dataclass

import convert
import db_safety
import recovery210
import store

RECEIPT = "recovery220_last"
MAX_BACKUP = 128 * 1024 * 1024
MAX_RECORD = 64 * 1024
_RECOVERY_LOCK = threading.Lock()
PREVIEW_SECONDS = 300
INVALID_BACKUP = "Could not validate this local Lanes backup."
STALE = "The preview expired or the settings or backup changed. Preview again before restoring."
ERRORS = (OSError, ValueError, sqlite3.Error, RecursionError, OverflowError)


def _side_label(value):
    if convert.valid_side(value):
        return f"{value} px" if value else "Original size"
    return None


def _label(value, default, choices):
    if type(value) is not type(default):
        return None
    return choices(value) if callable(choices) else choices.get(value)


FIELDS = (
    ("convert", "quality", "Conversion quality", "high", dict(zip(convert.QUALITY, ("High", "Medium", "Small")))),
    ("convert", "side", "Maximum long side", 0, _side_label),
    ("convert", "clean", "Remove metadata", False, {False: "Off", True: "On"}),
    ("ui", "theme", "Appearance", "auto",
     {"auto": "Windows", "light": "Light", "dark": "Dark", "black": "True black"}),
)
SECTIONS = ("convert", "ui", "profiles")


def device_choices():
    """Use only unambiguous labels from the optional device provider."""
    try:
        import device_events220
        choices = device_events220.choices()
        if type(choices) is not list:
            return []
        labels = {}
        for row in choices:
            if type(row) is not dict:
                continue
            ident, label = row.get("id"), row.get("label")
            if (type(ident) is str and 0 < len(ident) <= 256 and ident.isprintable() and ident.strip()
                    and type(label) is str and 0 < len(label) <= 120 and label.isprintable() and label.strip()):
                if labels.setdefault(ident, label.strip()) != label.strip():
                    labels[ident] = None
        return [{"id": key, "label": label} for key, label in labels.items() if label]
    except Exception:
        return []


def _connected_labels():
    try:
        import device_events220
        connected = device_events220.snapshot()
        if type(connected) is not set:
            return None
        return [row["label"] for row in device_choices() if row["id"] in connected]
    except Exception:
        return None


def _name(value):
    return type(value) is str and len(value) <= 48 and recovery210.BACKUP_NAME.fullmatch(value) is not None


def _object(raw):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate setting")
        return result

    def invalid_number(_):
        raise ValueError("Invalid number")

    if type(raw) is not bytes or len(raw) > MAX_RECORD:
        raise ValueError("Invalid record")
    value = json.loads(raw, object_pairs_hook=unique, parse_constant=invalid_number)
    if type(value) is not dict:
        raise ValueError("Invalid record")
    stack = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        if depth > 12 or isinstance(item, float) and not math.isfinite(item):
            raise ValueError("Invalid record")
        if isinstance(item, (dict, list)):
            stack.extend((child, depth + 1)
                         for child in (item.values() if isinstance(item, dict) else item))
    return value


def _row(db, key):
    rows = db.execute("SELECT CAST(value AS BLOB), updated FROM main.settings WHERE key=? LIMIT 2",
                      (key,)).fetchall()
    if len(rows) > 1:
        raise ValueError("Duplicate settings rows")
    return (rows[0], _object(rows[0][0])) if rows else (None, {})


def _preferences(db):
    records = {section: _row(db, section)[1] for section in SECTIONS}
    desired = {}
    for section, key, _, default, choices in FIELDS:
        value = records[section].get(key, default)
        if _label(value, default, choices) is None:
            raise ValueError("Invalid preferences")
        desired[section, key] = value
    for mode, profile in records["profiles"].items():
        if (not mode.strip() or len(mode) > 64 or not mode.isprintable()
                or any(c in mode for c in ":/\\") or not isinstance(profile, dict)):
            continue
        reserve = profile.get("reserve_gb", 0)
        if not _reserve(reserve):
            raise ValueError("Invalid mode reserve")
        desired["profiles", mode] = reserve
    return desired


def _reserve(value):
    return type(value) in (int, float) and 0 <= value <= 256


def _plan(db, desired):
    # Preserve unrelated fields, even when a supported preference is damaged.
    originals = {section: _row(db, section) for section in SECTIONS}
    baseline = tuple(row for row, _ in originals.values())
    changes, updates = [], {}
    for section, key, label, default, choices in FIELDS:
        record = originals[section][1]
        current = record.get(key, default)
        value = desired[section, key]
        before = _label(current, default, choices)
        if before is not None and current == value:
            continue
        changes.append({"label": label, "before": before or "Invalid saved value",
                        "after": _label(value, default, choices)})
        updates.setdefault(section, record.copy())[key] = value
    profiles = originals["profiles"][1]
    for (section, mode), reserve in desired.items():
        if section != "profiles" or not isinstance(profiles.get(mode), dict):
            continue
        profile = profiles[mode]
        current = profile.get("reserve_gb", 0)
        if _reserve(current) and current == reserve:
            continue
        changes.append({"label": f"{mode} queued-job RAM reserve",
                        "before": f"{current} GB" if _reserve(current) else "Invalid saved value",
                        "after": f"{reserve} GB"})
        if section not in updates:
            updates[section] = profiles.copy()
        updates[section][mode] = {**profile, "reserve_gb": reserve}
    encoded = {}
    for section, record in updates.items():
        text = json.dumps(record, allow_nan=False, separators=(",", ":"), ensure_ascii=False)
        _object(text.encode("utf-8"))  # Must fit verification before offering a confirmation.
        encoded[section] = text
    return baseline, changes, encoded


def _configure(db):
    deadline = time.monotonic() + 5
    db.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
    db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1024 * 1024)
    db.execute("PRAGMA trusted_schema=OFF")
    db.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER, False)
    db_safety.check_version(db)
    for table, columns in (
        ("settings", "key, value, updated"),
        ("sessions", "start, end, profile, game, data"),
    ):
        rows = db.execute(f"PRAGMA main.table_list('{table}')").fetchmany(2)
        if len(rows) != 1 or rows[0][2] != "table":
            raise ValueError("Invalid Lanes schema")
        db.execute(f"SELECT {columns} FROM main.{table} LIMIT 0")
    primary = [row[1] for row in db.execute("PRAGMA main.table_info(settings)") if row[5]]
    if primary != ["key"]:
        raise ValueError("Invalid settings key")


def _identity(stream):
    info = os.fstat(stream.fileno())
    return info.st_dev, info.st_ino


@contextmanager
def _backup(name):
    if not _name(name):
        raise ValueError(INVALID_BACKUP)
    path = store.DB.absolute().parent / "backups" / name
    with recovery210._pinned_file(path) as pin:
        size = os.fstat(pin.fileno()).st_size
        if not 0 < size <= MAX_BACKUP:
            raise ValueError(INVALID_BACKUP)
        for suffix in ("-journal", "-wal", "-shm"):
            try:
                path.with_name(path.name + suffix).lstat()
            except FileNotFoundError:
                continue
            raise ValueError(INVALID_BACKUP)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            _configure(db)
            if db.execute("PRAGMA integrity_check(1)").fetchall() != [("ok",)]:
                raise ValueError(INVALID_BACKUP)
            yield size, _identity(pin), _preferences(db)


@contextmanager
def _live(*, write=False):
    path = store.DB.absolute()
    with ExitStack() as pins:
        pin = pins.enter_context(recovery210._pinned_file(path, live=True))
        for suffix in ("-journal", "-wal", "-shm"):
            try:
                pins.enter_context(recovery210._pinned_file(path.with_name(path.name + suffix), live=True))
            except FileNotFoundError:
                pass
        mode = "rw" if write else "ro"
        db = pins.enter_context(closing(sqlite3.connect(
            path.as_uri() + "?mode=" + mode, uri=True, timeout=0.25)))
        _configure(db)
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db, _identity(pin)


def _receipt(value):
    backup, when = value.get("safety"), value.get("at")
    if (_name(backup) and backup.startswith("before-restore-") and type(when) is int
            and 0 < when < 253402300800):
        return {"safety": backup, "at": when}
    return None


def status():
    last = None
    try:
        with _live() as (db, _):
            _, record = _row(db, RECEIPT)
            last = _receipt(record)
    except ERRORS:
        pass
    return {"last": last, "devices": _connected_labels()}


def validate(name):
    if not _RECOVERY_LOCK.acquire(blocking=False):
        return {"error": "Recovery is busy."}
    try:
        with _backup(name):
            return {"valid": True}
    except ERRORS:
        return {"error": INVALID_BACKUP}
    finally:
        _RECOVERY_LOCK.release()


@dataclass(frozen=True)
class Preview:
    token: str
    expires: float
    name: str
    source: tuple
    destination: tuple
    baseline: tuple | None


class Recovery:
    """Keep one short-lived, single-use confirmation per desktop bridge."""

    def __init__(self):
        self._lock = _RECOVERY_LOCK
        self._preview = None

    def preview(self, name):
        if not self._lock.acquire(blocking=False):
            return {"error": "Recovery is busy."}
        try:
            self._preview = None
            try:
                with _backup(name) as source:
                    _, _, desired = source
            except ERRORS:
                return {"error": INVALID_BACKUP}
            with _live() as (db, destination):
                baseline, changes, _ = _plan(db, desired)
            if not changes:
                return {"changes": []}
            token = secrets.token_hex(16)
            self._preview = Preview(token, time.monotonic() + PREVIEW_SECONDS, name, source, destination, baseline)
            return {"changes": changes, "token": token}
        except ERRORS:
            return {"error": "Could not safely prepare the current settings for recovery."}
        finally:
            self._lock.release()

    def discard(self, token):
        if type(token) is str and len(token) == 32 and self._lock.acquire(blocking=False):
            try:
                if self._preview is not None and self._preview.token == token:
                    self._preview = None
            finally:
                self._lock.release()

    def restore(self, token, confirmed):
        if confirmed is not True or type(token) is not str or len(token) != 32:
            return {"error": "Confirm the settings shown in the preview before restoring."}
        if not self._lock.acquire(blocking=False):
            return {"error": "Recovery is busy."}
        try:
            preview = self._preview
            if preview is None or token != preview.token:
                return {"error": STALE}
            self._preview = None
            if time.monotonic() > preview.expires:
                return {"error": STALE}
            with _backup(preview.name) as source, _live(write=True) as (db, destination):
                size, _, desired = source
                baseline, _, updates = _plan(db, desired)
                if source != preview.source or destination != preview.destination or baseline != preview.baseline:
                    return {"error": STALE}
                saved = store._before_restore(size)
                receipt = {"at": int(time.time()), "safety": saved.name}
                if _receipt(receipt) is None:
                    raise ValueError("Invalid safety copy")
                updates[RECEIPT] = json.dumps(receipt)
                when = time.time()
                db.executemany(
                    "INSERT INTO main.settings (key, value, updated) VALUES (?, ?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated=excluded.updated",
                    ((section, text, when) for section, text in updates.items()),
                )
                for section, text in updates.items():
                    stored, _ = _row(db, section)
                    if not stored or stored[0] != text.encode("utf-8"):
                        raise ValueError("Recovery verification failed")
                _, stored_receipt = _row(db, RECEIPT)
                if stored_receipt != receipt:
                    raise ValueError("Recovery verification failed")
            store.WRITES[0] += 1
            result = {"verified": receipt}
            if "ui" in updates:
                result["theme"] = desired["ui", "theme"]
            return result
        except ERRORS:
            return {"error": "Restore could not be verified. Any pending changes were rolled back."}
        finally:
            self._lock.release()
