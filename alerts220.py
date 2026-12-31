"""On-demand Notification Centre using existing Lanes evidence (MIT)."""
import hashlib
import json
import re
import sqlite3
import time
from threading import Lock

import health210
import store

STATE_KEY = "alerts220_state"
MAX_STATE = 256
MAX_STATE_BYTES = 20_000
MAX_DEVICE_ID = 256
_ALERT_ID = re.compile(r"[0-9a-f]{32}", re.ASCII)
_PENDING = {
    "mode": "Mode changes are waiting to be restored.",
    "mouse": "Mouse settings are waiting to be restored.",
    "audio": "Audio settings are waiting to be restored.",
    "display": "Display settings are waiting to be restored.",
}
_COPY = {
    "Interrupted": "A copy was interrupted.",
    "Paused": "A copy was paused.",
    "Stopped": "A copy was stopped.",
}
_HEALTH_LINKS = ("cpu", "memory", "disk", "startup")
_STATES = ("unread", "read", "dismissed")


def _device_provider():
    try:
        import device_events220
    except ModuleNotFoundError as exc:
        if exc.name != "device_events220":
            raise
        return None
    return device_events220


def _choices(provider, conflicts=None):
    if provider is None:
        return []
    rows = provider.choices()
    if type(rows) is not list:
        raise ValueError("Invalid device choices")
    choices = {}
    ambiguous = set()
    for row in rows:
        if type(row) is not dict:
            continue
        ident, label = row.get("id"), row.get("label")
        if (_device_id(ident)
                and type(label) is str and 0 < len(label) <= 120 and label.isprintable()
                and label.strip()):
            label = label.strip()
            if choices.setdefault(ident, label) != label:
                ambiguous.add(ident)
    for ident in ambiguous:
        del choices[ident]
    if conflicts is not None:
        conflicts.update(ambiguous)
    return [{"id": ident, "label": label} for ident, label in choices.items()]


def _device_id(value):
    return type(value) is str and 0 < len(value) <= MAX_DEVICE_ID and value.isprintable() and bool(value.strip())


def device_choices():
    """Optional provider contract. Return only validated display choices."""
    try:
        return _choices(_device_provider())
    except Exception:
        return []


def _read_state(db):
    # Enforce the byte limit in SQLite, before fetching the value. Restore
    # the connection limit before replacing a damaged record in set_state.
    previous = db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_STATE_BYTES)
    try:
        row = db.execute("SELECT CAST(value AS BLOB) FROM settings "
                         "WHERE key=? AND typeof(value)='text'", (STATE_KEY,)).fetchone()
    except sqlite3.DataError:
        return {}
    finally:
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, previous)
    if not row:
        return {}
    try:
        states = json.loads(row[0].decode("utf-8"))
    except (ValueError, RecursionError):
        return {}
    if type(states) is not dict or len(states) > MAX_STATE:
        return {}
    return {key: value for key, value in states.items()
            if len(key) == 32 and _ALERT_ID.fullmatch(key) and value in ("read", "dismissed")}


class Centre:
    def __init__(self):
        self._lock = Lock()
        self._shown = set()

    def snapshot(self, recovery, drive):
        if not self._lock.acquire(blocking=False):
            return {"status": "busy"}
        try:
            self._shown.clear()
            rows, unavailable = self._collect(recovery, drive)
            states = {}
            try:
                if store.DB.exists():
                    with store._db() as db:
                        states = _read_state(db)
            except (OSError, sqlite3.Error, ValueError):
                unavailable.append("local state")
            self._shown = {row["id"] for row in rows}
            for row in rows:
                row["state"] = states.get(row["id"], "unread")
            return {"status": "ok", "rows": rows, "unavailable": unavailable}
        finally:
            self._lock.release()

    @staticmethod
    def _collect(recovery, drive):
        rows, unavailable = {}, []

        def add(key, kind, title, detail, target, **extra):
            ident = hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
            rows.setdefault(ident, dict(id=ident, kind=kind, title=title, detail=detail,
                                        target=target, **extra))

        if drive and drive.get("level") in ("watch", "bad"):
            level = drive["level"]
            title = "Drive health problem" if level == "bad" else "Drive health warning"
            add("drive:" + level, "alert", title,
                "The latest Lanes drive summary flagged a drive. Review its health and back up important files.",
                "drive")
        try:
            report = recovery()
            if any(key in report["unavailable"] for key in ("engine", "database")):
                unavailable.append("recovery")
            if report["interrupted_mode"]:
                add("interrupted:mode:" + report["incidents"]["mode"], "failure", "Interrupted mode",
                    "A Lanes mode ended without finishing its recovery.", "recovery")
            copy = report["interrupted_copy"]
            if copy in _COPY:
                add("copy:" + report["incidents"]["copy"], "pending", "Copy needs review", _COPY[copy], "copy")
            for key in report["pending"]:
                if key in _PENDING:
                    add("pending:" + key, "pending", "Recovery pending", _PENDING[key], "recovery")
            for row in report["failures"][:25]:
                end, count = row["end"], row["count"]
                if type(end) not in (int, float) or not 0 < end < 253402300800:
                    end = None
                detail = f"{count} {'change' if count == 1 else 'changes'} left unrestored when a mode ended."
                add("restore:" + row["incident"], "failure", "Failed restore", detail, "recovery", end=end)
        except (OSError, RuntimeError, sqlite3.Error, ValueError):
            if "recovery" not in unavailable:
                unavailable.append("recovery")

        try:
            report = health210.snapshot()
            if report["status"] != "ok" or any(row["state"] == "unavailable" for row in report["rows"]):
                unavailable.append("Lanes Health")
            for row in report.get("rows", []):
                target = row.get("action")
                if target in _HEALTH_LINKS and row["state"] in ("high", "context") and row.get("advice"):
                    # The only variable heading used in the key is a validated drive letter.
                    disk = row["label"].removeprefix("Disk ").removesuffix(":") if target == "disk" else ""
                    if target == "disk" and (len(disk) != 1 or disk not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
                        continue
                    advice = row["advice"] if row["state"] == "context" else row["evidence"] + " " + row["advice"]
                    add("health:" + target + disk, "recommendation", row["label"], advice, target)
        except (OSError, RuntimeError, ValueError):
            if "Lanes Health" not in unavailable:
                unavailable.append("Lanes Health")

        try:
            provider = _device_provider()
            if provider is not None:
                seen = provider.snapshot()
                if type(seen) is not set:
                    raise ValueError("Invalid device events")
                conflicts = set()
                choices = _choices(provider, conflicts)
                if conflicts.intersection(seen) or not all(map(_device_id, seen)):
                    unavailable.append("device events")
                for choice in choices:
                    if choice["id"] in seen:
                        add("device:" + choice["id"], "alert", "Device event",
                            choice["label"], "devices")
        except Exception:
            unavailable.append("device events")
        return list(rows.values()), unavailable

    def set_state(self, ident, state):
        if (type(ident) is not str or len(ident) != 32 or not _ALERT_ID.fullmatch(ident)
                or type(state) is not str or len(state) > 9 or state not in _STATES):
            return {"status": "invalid"}
        if not self._lock.acquire(blocking=False):
            return {"status": "busy"}
        try:
            if ident not in self._shown:
                return {"status": "invalid"}
            with store._db() as db:
                db.execute("BEGIN IMMEDIATE")
                states = _read_state(db)
                states.pop(ident, None)
                if state != "unread":
                    states[ident] = state
                states = dict(list(states.items())[-MAX_STATE:])
                db.execute("INSERT INTO settings VALUES (?,?,?) ON CONFLICT(key) DO UPDATE "
                           "SET value=excluded.value, updated=excluded.updated",
                           (STATE_KEY, json.dumps(states), time.time()))
            return {"status": "ok", "state": state}
        except (OSError, sqlite3.Error, ValueError):
            return {"status": "unavailable"}
        finally:
            self._lock.release()
