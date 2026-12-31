"""Opt-in local performance sampling. Licensed under the repository's MIT License."""
from collections import Counter
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
from hashlib import sha256
from tempfile import NamedTemporaryFile
from pathlib import Path
import secrets
import sqlite3
import threading
import time

import hw
import psutil
import store

try:
    import device_events220
except Exception:  # A missing native dependency must not prevent startup.
    device_events220 = None

STEP = 60
CAPACITY = 7 * 24 * 60
PERIODS = {"1h": 3600, "24h": 86400, "7d": 7 * 86400, "all": None}
WINDOWS = (15, 60, 360, 1440)
METRICS = {"cpu": (0, 100), "gpu": (0, 100), "ram": (0, 100),
           "gpuTemp": (1, 150), "zoneTemp": (1, 150)}
MAX_TIME = 253402300799  # Last second representable by an HTML date field with a four-digit year.
MAX_DEVICES = 4096
STORAGE_ERROR = "Performance Timeline could not access local history. Try again."
_PROMPT = threading.Lock()


def confirm_action(message, action):
    if not _PROMPT.acquire(blocking=False):
        return {"error": "Finish the open Performance Timeline confirmation first."}
    try:
        if ctypes.windll.user32.MessageBoxW(None, message, "Performance Timeline", 0x124) != 6:
            return {"error": "Cancelled."}
        return action()
    finally:
        _PROMPT.release()


def _device_id(value):
    return (type(value) is str and 0 < len(value) <= 256 and value == value.strip()
            and value.isprintable() and not value.startswith(("/", "\\"))
            and value[1:3] not in (":/", ":\\"))


def _device_tag(key):
    return sha256(key.encode("utf-8")).hexdigest()


def _connected():
    if device_events220 is None:
        return ""
    try:
        snapshot = device_events220.snapshot()
    except Exception:
        return ""
    if type(snapshot) is not set or len(snapshot) > MAX_DEVICES:
        return ""
    return " ".join(_device_tag(key) for key in snapshot if _device_id(key))


def _app_name(value):
    if (type(value) is str and 0 < len(value) <= 96 and value.isprintable() and "\ufffd" not in value
            and not any(c in value for c in '<>:"/\\|?*')):
        name = value.strip()
        if name not in ("", ".", ".."):
            return name
    return None


def _foreground_app():
    user = ctypes.windll.user32
    foreground = user.GetForegroundWindow
    foreground.restype = wintypes.HWND
    window = foreground()
    if not window:
        return None
    pid = wintypes.DWORD()
    if not user.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(pid)) or not pid.value:
        return None
    return _app_name(psutil.Process(pid.value).name())


def _read_sensor(reader):
    try:
        return reader()
    except Exception:
        return None  # Hardware, processes and drivers can disappear between reads.


def _live_sample(first, cancel=None):
    def read(reader):
        if cancel is not None and cancel.is_set():
            return None
        return _read_sensor(reader)

    cpu = read(psutil.cpu_percent)
    graphics = read(hw.gpu) or {}
    thermal = read(lambda: hw.heat(graphics)) or {}
    return (None if first else cpu, graphics.get("load"),
            read(lambda: psutil.virtual_memory().percent), graphics.get("temp"),
            thermal.get("zone_temp"), read(_foreground_app), read(_connected) or "")


def _reading(value, bounds):
    return round(value, 1) if type(value) in (int, float) and bounds[0] <= value <= bounds[1] else None


@contextmanager
def _db():
    with store._db() as con:
        con.execute("PRAGMA trusted_schema=OFF")
        con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_DEVICES * 65 + 4096)
        con.execute("PRAGMA busy_timeout=1500")
        yield con


def _has_history(con):
    return con.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='timeline220_state'").fetchone()


def _ensure_tables(con):
    # Local tables are outside the settings and sessions replaced by store.restore().
    con.execute("""CREATE TABLE IF NOT EXISTS timeline220_state (
        id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL CHECK(enabled IN (0, 1)),
        revision INTEGER NOT NULL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS timeline220_samples (
        slot INTEGER PRIMARY KEY, t INTEGER NOT NULL, cpu REAL, gpu REAL, ram REAL,
        gpu_temp REAL, zone_temp REAL, app TEXT, devices TEXT NOT NULL)""")


def _consent_file():
    # A database copied from another installation cannot grant recording
    # permission. A fresh Start creates a new local revision outside backups.
    return store.DB.with_name(store.DB.name + ".timeline-consent")


def _authorize(revision):
    marker = _consent_file()
    with NamedTemporaryFile(dir=marker.parent, delete=False) as temp:
        temp.write(str(revision).encode("ascii"))
    try:
        Path(temp.name).replace(marker)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def _authorized(revision):
    try:
        with _consent_file().open("rb") as marker:
            return marker.read(32) == str(revision).encode("ascii")
    except OSError:
        return False


def _state(con):
    if not _has_history(con):
        return 0, 0, 0
    row = con.execute("SELECT enabled, revision FROM timeline220_state WHERE id=1").fetchone()
    if row is None or row[0] not in (0, 1) or type(row[1]) is not int or row[1] < 1:
        raise ValueError("Invalid local consent")
    count = con.execute("SELECT COUNT(*) FROM (SELECT slot FROM timeline220_samples LIMIT ?)",
                        (CAPACITY,)).fetchone()[0]
    return bool(row[0] and _authorized(row[1])), row[1], count


def _summary(rows):
    result = {}
    for index, metric in enumerate(METRICS, start=1):
        values = [row[index] for row in rows if row[index] is not None]
        result[metric] = {"count": len(values), "average": round(sum(values) / len(values), 1) if values else None,
                          "peak": max(values, default=None)}
    apps = Counter(row[6] for row in rows if row[6])
    return {"samples": len(rows), "metrics": result, "apps": apps.most_common(5), "appSamples": apps.total()}


class Recorder:
    def __init__(self, sample=None, clock=time.time):
        self._sample = sample
        self._clock = clock
        self._lock = threading.RLock()
        self._worker = None
        self._cancel = None
        self._failed = False
        self._closed = False

    def _start(self, revision):
        # Keep an exiting sensor read from overlapping a new recording worker.
        if self._closed or (self._worker and self._worker.is_alive()):
            return
        self._cancel = threading.Event()
        self._failed = False
        worker = threading.Thread(target=self._run, args=(revision, self._cancel),
                                        daemon=True, name="performance-timeline")
        worker.start()
        self._worker = worker

    def boot(self):
        with self._lock:
            try:
                with _db() as con:
                    enabled, revision, count = _state(con)
                if enabled and count < CAPACITY:
                    self._start(revision)
            except (OSError, sqlite3.Error, ValueError, RuntimeError):
                self._failed = True

    def close(self):
        with self._lock:
            self._closed = True
            if self._cancel is not None:
                self._cancel.set()
            worker = self._worker
        if worker:
            worker.join(timeout=1)

    def _run(self, revision, cancel):
        first = True
        try:
            # Start is transactional. Wait for commit before any reads.
            with self._lock:
                if cancel.is_set():
                    return
            while not cancel.is_set():
                with _db() as con:
                    enabled, current, count = _state(con)
                if not enabled or current != revision or count >= CAPACITY or cancel.is_set():
                    return
                t = int(self._clock())
                values = self._sample(first) if self._sample else _live_sample(first, cancel)
                cpu, gpu, ram, gpu_temp, zone, app, devices = values
                readings = tuple(_reading(v, bounds) for v, bounds in zip((cpu, gpu, ram, gpu_temp, zone), METRICS.values()))
                if cancel.is_set():
                    return
                inserted = 0
                with self._lock, _db() as con:
                    con.execute("BEGIN IMMEDIATE")
                    enabled, current, count = _state(con)
                    if cancel.is_set() or not enabled or current != revision or count >= CAPACITY:
                        return
                    if 0 <= t <= MAX_TIME:
                        inserted = con.execute(
                            "INSERT OR IGNORE INTO timeline220_samples VALUES (?,?,?,?,?,?,?,?,?)",
                            (t // STEP, t, *readings, _app_name(app), devices)).rowcount
                if count + inserted >= CAPACITY:
                    return
                first = False
                cancel.wait(STEP)
        except Exception:
            with self._lock:
                self._failed = True

    def record(self, enabled):
        if type(enabled) is not bool:
            return {"error": "Choose whether to record Performance Timeline."}
        with self._lock:
            if self._closed:
                return {"error": "Lanes is closing."}
            if enabled and self._cancel and self._cancel.is_set() and self._worker and self._worker.is_alive():
                return {"error": "The previous sample is stopping. Try again shortly."}
            try:
                with _db() as con:
                    con.execute("BEGIN IMMEDIATE")
                    current, revision, count = _state(con)
                    if enabled and count >= CAPACITY:
                        return {"error": "Performance history is full. Saved samples are kept."}
                    if enabled != current:
                        _ensure_tables(con)
                        revision = secrets.randbits(62) + 1
                        con.execute("INSERT OR REPLACE INTO timeline220_state VALUES (1,?,?)", (int(enabled), revision))
                    if enabled:
                        self._start(revision)
                        if not current:
                            _authorize(revision)
                if not enabled and self._cancel is not None:
                    self._cancel.set()
                if not enabled:
                    # Invalidate older copies of an enabled database on this PC.
                    _consent_file().unlink(missing_ok=True)
                return {"ok": True}
            except (OSError, sqlite3.Error, ValueError, RuntimeError):
                if enabled and self._cancel:
                    self._cancel.set()
                return {"error": STORAGE_ERROR}

    def status(self):
        try:
            with _db() as con:
                enabled, _, count = _state(con)
            return dict(enabled=bool(enabled), count=count, capacity=CAPACITY)
        except (OSError, sqlite3.Error, ValueError):
            return {"error": STORAGE_ERROR}

    def clear(self, confirm):
        if confirm is not True:
            return {"error": "Confirm before clearing performance history."}
        try:
            with self._lock, _db() as con:
                if self._closed:
                    return {"error": "Lanes is closing."}
                con.execute("BEGIN IMMEDIATE")
                enabled, _, count = _state(con)
                if enabled:
                    return {"error": "Stop recording before clearing performance history."}
                if count:
                    con.execute("DELETE FROM timeline220_samples")
            return {"ok": True}
        except (OSError, sqlite3.Error, ValueError):
            return {"error": STORAGE_ERROR}

    def read(self, period, pivot, minutes, device):
        if (type(period) is not str or len(period) > 3 or period not in PERIODS
                or (pivot is not None and (type(pivot) is not int or not 0 <= pivot <= MAX_TIME))
                or type(minutes) is not int or minutes not in WINDOWS
                or (device is not None and not _device_id(device))):
            return {"error": "Choose a listed history period, date, comparison window and device."}
        tag = None
        if device is not None:
            tag = _device_tag(device)
        now = int(self._clock())
        since = max(0, now - PERIODS[period]) if PERIODS[period] else 0
        span = minutes * 60
        latest = MAX_TIME if period == "all" else max(now, min(MAX_TIME, pivot + span) if pivot else now)
        earliest = min(since, max(0, pivot - span)) if pivot is not None else since
        try:
            with _db() as con:
                con.execute("BEGIN")
                enabled, _, count = _state(con)
                rows = []
                if count:
                    for row in con.execute("""SELECT t, cpu, gpu, ram, gpu_temp, zone_temp,
                            substr(CAST(app AS BLOB),1,385) FROM timeline220_samples
                            WHERE slot BETWEEN ? AND ? AND t BETWEEN ? AND ?
                            AND (? IS NULL OR instr(' ' || devices || ' ', ' ' || ? || ' ') > 0)
                            ORDER BY slot LIMIT ?""", (earliest // STEP, latest // STEP, earliest, latest, tag, tag, CAPACITY)):
                        rows.append((row[0], *(_reading(v, b) for v, b in zip(row[1:6], METRICS.values())),
                                     _app_name(row[6].decode("utf8", "replace")) if row[6] else None))
            before = after = None
            if pivot is not None:
                before = _summary([row for row in rows if pivot - span <= row[0] < pivot])
                after = _summary([row for row in rows if pivot <= row[0] < pivot + span])
            points = [row for row in rows if row[0] >= since and (period == "all" or row[0] <= now)]
            return {"enabled": bool(enabled), "count": count, "capacity": CAPACITY, "step": STEP,
                    "active": bool(enabled and self._worker and self._worker.is_alive() and not self._failed
                                   and count < CAPACITY),
                    "points": points, "from": since or (points[0][0] if points else now),
                    "until": points[-1][0] if points and period == "all" else now,
                    "before": before, "after": after}
        except (OSError, sqlite3.Error, ValueError):
            return {"error": STORAGE_ERROR}


RECORDER = Recorder()
