"""Local When / If / Then rules for the desktop mode engine (MIT)."""
from contextlib import contextmanager
from datetime import date, datetime
import json
import time
from sqlite3 import Error as DatabaseError
from threading import Event, Lock, RLock, Thread
from time import monotonic
from typing import NamedTuple
from uuid import uuid4

import rules210
import store

KEY = "automation_studio220"
CLOCK_KEY = "automation_studio220_clock"
LIMIT = 32
ROWS = 8
MAX_RULE_BYTES = 4 * 1024 * 1024
MAX_DEVICES = 3073
DEVICE_AGE = 8
DEVICE_SETTLE = 8
APP = {"app", "app_closed"}
DEVICE = {"device", "device_absent"}
TRIGGERS = {"app", "device", "schedule"}
CONDITIONS = APP | DEVICE
_CHOICES_LOCK = Lock()
_choices_request = None
CHOICE_TIMEOUT = 5
INVALID = "Check the rule's trigger, conditions and mode."


def _text(value, limit):
    return type(value) is str and 0 < len(value) <= limit and value.isprintable() and value == value.strip()


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _token(value):
    return (type(value) is str and len(value) == 32
            and all(char in "0123456789abcdef" for char in value))


def _rows(rows, allowed, minimum):
    if type(rows) is not list or not minimum <= len(rows) <= ROWS:
        raise ValueError(INVALID)
    seen = {}
    for row in rows:
        if type(row) is not dict or len(row) > 4:
            raise ValueError(INVALID)
        kind = row.get("kind")
        if not _text(kind, 16) or kind not in allowed:
            raise ValueError(INVALID)
        if kind == "schedule":
            days, minute, duration = row.get("days"), row.get("minute"), row.get("duration")
            if (set(row) != {"kind", "days", "minute", "duration"}
                    or type(days) is not list or not 1 <= len(days) <= 7
                    or not all(_integer(day, 0, 6) for day in days)
                    or not _integer(minute, 0, 1439) or not _integer(duration, 1, 1440)):
                raise ValueError(INVALID)
            days = tuple(sorted(set(days)))
            seen[kind, days, minute, duration] = dict(kind=kind, days=list(days), minute=minute, duration=duration)
        else:
            value = row.get("value")
            if set(row) != {"kind", "value"} or not _text(value, 512):
                raise ValueError(INVALID)
            if kind in APP:
                value = rules210.exe_name(value)
            seen[kind, value] = dict(kind=kind, value=value)
    return list(seen.values())


def _rule(row):
    if (type(row) is not dict or len(row) != 6
            or set(row) != {"name", "mode", "enabled", "priority", "triggers", "conditions"}
            or not _text(row["name"], 80) or not rules210.mode_name(row["mode"])
            or type(row["enabled"]) is not bool or not _integer(row["priority"], 0, 100)):
        raise ValueError(INVALID)
    return dict(row, triggers=_rows(row["triggers"], TRIGGERS, 1),
                conditions=_rows(row["conditions"], CONDITIONS, 0))


def _devices(rule):
    return {row["value"] for row in rule["triggers"] + rule["conditions"] if row["kind"] in DEVICE}


def _device_choices():
    try:
        import device_events220
        rows = device_events220.choices()
        if type(rows) is not list or len(rows) > MAX_DEVICES:
            return []
        result = {}
        for row in rows:
            if type(row) is not dict:
                continue
            ident, label = row.get("id"), row.get("label")
            if _text(ident, 512) and _text(label, 160):
                result.setdefault(ident, dict(id=ident, label=label))
        return list(result.values())
    except Exception:
        return []


def device_choices():
    """Share an in-flight validation without letting a lost result block future reads."""
    global _choices_request
    with _CHOICES_LOCK:
        now = monotonic()
        if (_choices_request is None or _choices_request[1].is_set()
                or now - _choices_request[0] >= CHOICE_TIMEOUT):
            done, rows = Event(), []
            def read():
                try:
                    rows.extend(_device_choices())
                finally:
                    done.set()
            try:
                Thread(target=read, daemon=True, name="Studio device choices").start()
            except RuntimeError:
                return []
            _choices_request = now, done, rows
        started, finished, result = _choices_request
    if finished.wait(max(0, started + CHOICE_TIMEOUT - monotonic())):
        return result
    with _CHOICES_LOCK:
        if _choices_request and _choices_request[1] is finished:
            _choices_request = None
    return []


def device_snapshot():
    import device_events220
    return device_events220.snapshot()


class DeviceReader:
    """Discard stale reads and let a later sample supersede a stalled worker."""
    def __init__(self, snapshot):
        self._snapshot = snapshot
        self._lock = Lock()
        self._pending = None
        self._generation = 0
        self._sample = (float("-inf"), None)

    def _read(self, started, generation):
        devices = None
        try:
            sample = self._snapshot()
            if (type(sample) is set and len(sample) <= MAX_DEVICES
                    and all(_text(value, 512) for value in sample)):
                devices = set(sample)
        except Exception:
            pass
        finally:
            with self._lock:
                if generation == self._generation:
                    self._sample = started, devices
                    self._pending = None

    def sample(self):
        with self._lock:
            self.last_started, devices = self._sample
            now = monotonic()
            if self._pending is None or now - self._pending > DEVICE_AGE:
                self._pending = now
                self._generation += 1
                try:
                    Thread(target=self._read, args=(now, self._generation), daemon=True,
                           name="Studio device snapshot").start()
                except RuntimeError:
                    self._pending = None
                    return None
            return devices if now - self.last_started <= DEVICE_AGE else None

    def clear(self):
        with self._lock:
            self._generation += 1
            self._pending = None
            self._sample = (float("-inf"), None)


class Selection(NamedTuple):
    id: str
    mode: str
    app: str | None


def _condition(row, apps, devices):
    kind, value = row["kind"], row["value"]
    sample = apps if kind in APP else devices
    return sample is not None and ((value in sample) == (kind in {"app", "device"}))


@contextmanager
def _clock_connection():
    """Limit SQLite contention while holding the engine's activation lock."""
    with store.one(), store._db() as db:
        previous = db.execute("PRAGMA busy_timeout").fetchone()[0]
        try:
            db.execute("PRAGMA busy_timeout=50")
            yield
        finally:
            db.execute(f"PRAGMA busy_timeout={previous}")


class Studio:
    def __init__(self, lock=None, read_devices=None):
        self._lock = lock or RLock()
        self._reader = DeviceReader(device_snapshot)
        self._read_devices = read_devices
        self._rules = None
        self._unrecorded = []
        self._returning = set()
        self._device_resume = float('-inf')
        self.clear()

    def _load(self):
        if self._rules is None:
            saved = rules210.saved_setting(KEY, MAX_RULE_BYTES)
            self._rules = {}
            seen = set()
            if type(saved) is list and len(saved) <= LIMIT:
                for row in saved:
                    if type(row) is not dict or len(row) != 8:
                        continue
                    ident, revision = row.get("id"), row.get("revision")
                    if not _token(ident):
                        continue
                    if ident in seen:
                        self._rules.pop(ident, None)
                        continue
                    seen.add(ident)
                    if not _token(revision):
                        continue
                    try:
                        rule = _rule({key: value for key, value in row.items() if key not in {"id", "revision"}})
                    except ValueError:
                        continue
                    self._rules[ident] = dict(rule, id=ident, revision=revision)
        return self._rules

    def _commit(self, rules, changed):
        store.put(KEY, list(rules.values()))
        self._rules = rules
        self._observed.discard(changed)
        if self._selected and self._selected.id == changed:
            self._selected = self._source = None

    def _previous(self, ident, revision):
        if ident is None and revision is None:
            if len(self._load()) >= LIMIT:
                raise ValueError("Remove a rule before adding another.")
            return None
        rule = self._load().get(ident) if _token(ident) else None
        if not rule or not _token(revision) or rule["revision"] != revision:
            raise ValueError("That rule changed. Refresh and try again.")
        return rule

    def save(self, profiles, row, ident=None, revision=None):
        rule = _rule(row)
        if rule["mode"] not in profiles:
            raise ValueError("Choose an existing mode.")
        with self._lock:
            previous = self._previous(ident, revision)
            known = _devices(previous) if previous and (previous["enabled"] or not rule["enabled"]) else set()
        if (new := _devices(rule) - known) and not new <= {row["id"] for row in device_choices()}:
            raise ValueError("Choose a device from the available device choices.")
        with self._lock:
            self._previous(ident, revision)
            ident = ident or uuid4().hex
            rule.update(id=ident, revision=uuid4().hex)
            self._commit({**self._load(), ident: rule}, ident)

    def extend(self, legacy, exe, mode, enabled):
        """Move a legacy rule atomically. Editing or enabling the draft is separate."""
        exe = rules210.exe_name(exe)
        with self._lock:
            current = legacy._load().get(exe)
            if not current or current["mode"] != mode or current["enabled"] is not enabled:
                raise ValueError("That app rule changed. Refresh and try again.")
            self._previous(None, None)
            ident = uuid4().hex
            draft = dict(id=ident, revision=uuid4().hex, name=exe[:80].strip(), mode=mode,
                         enabled=False, priority=0, triggers=[dict(kind="app", value=exe)], conditions=[])
            updated = {**self._load(), ident: draft}
            remaining = {key: value for key, value in legacy._load().items() if key != exe}
            with store._db() as db:
                db.executemany("INSERT OR REPLACE INTO settings VALUES (?,?,?)", [
                    (key, json.dumps(list(rows.values())), time.time())
                    for key, rows in ((KEY, updated), (rules210.KEY, remaining))])
            store.WRITES[0] += 1
            self._rules = updated
            legacy._rules = remaining
            if legacy._selected and legacy._selected[0] == exe:
                legacy.clear()

    def disable_mode(self, mode):
        with self._lock:
            rules = self._load().copy()
            changed = [key for key, row in rules.items() if row["mode"] == mode and row["enabled"]]
            if changed:
                for key in changed:
                    rules[key] = dict(rules[key], enabled=False, revision=uuid4().hex)
                store.put(KEY, list(rules.values()))
                self._rules = rules
                self._observed.difference_update(changed)
                if self._selected and self._selected.id in changed:
                    self._selected = self._source = None

    def remove(self, ident, revision):
        with self._lock:
            if not _token(ident):
                raise ValueError("That rule changed. Refresh and try again.")
            self._previous(ident, revision)
            self._commit({key: row for key, row in self._load().items() if key != ident}, ident)

    def state(self, profiles):
        with self._lock:
            rows = [dict(row, available=row["mode"] in profiles) for row in self._load().values()]
            return dict(rules=rows, limit=LIMIT, rows=ROWS, selected=self._selected,
                        modes=[mode for mode in profiles if rules210.mode_name(mode)])

    def enabled(self):
        with self._lock:
            return any(row["enabled"] for row in self._load().values())

    def clear(self):
        with self._lock:
            self._observed = set()
            self._apps = self._devices = self._minute = None
            self._selected = self._source = None
            self._reader.clear()

    def mode_changed(self):
        # Give device changes from applying/restoring a mode time to settle.
        # The first good sample afterward only establishes the baseline.
        with self._lock:
            self._returning.intersection_update(
                row["value"] for rule in self._load().values() for row in rule["triggers"] if row["kind"] == "device")
            self._returning.update(self._devices or ())
            self._device_resume = monotonic() + DEVICE_SETTLE
            self._devices = None

    @contextmanager
    def transition(self, selected):
        with self._lock:
            yield self._selected == selected

    def _schedule_due(self, rows, now, stamp, expires):
        if stamp == self._minute:
            return False
        if not any(
                row["kind"] == "schedule" and now.weekday() in row["days"] and stamp % 1440 == row["minute"]
                for rule in rows for row in rule["triggers"]):
            return False
        # A first observation establishes a baseline, including in a repeated
        # wall-clock minute. Persist even when a manual mode blocks the start.
        baseline = self._minute is None or stamp in self._unrecorded
        for attempt in range(2):
            try:
                with _clock_connection():
                    if monotonic() >= expires:
                        raise TimeoutError
                    # A failed write may have committed. Re-read before retry.
                    saved = rules210.saved_setting(CLOCK_KEY)
                    stamps = saved if type(saved) is list else [saved]
                    recorded = dict.fromkeys(n for n in stamps if _integer(n, 0, date.max.toordinal() * 1440 + 1439))
                    if stamp in recorded:
                        return False
                    recorded.update(dict.fromkeys(self._unrecorded))
                    recorded[stamp] = None
                    if monotonic() >= expires:
                        raise TimeoutError
                    store.put(CLOCK_KEY, list(recorded)[-8192:])
            except (OSError, DatabaseError):
                # One immediate retry only. Never queue a missed or blocked
                # start for a later tick, or repeat a long database stall.
                if not attempt and monotonic() < expires:
                    continue
                if stamp not in self._unrecorded:
                    self._unrecorded = self._unrecorded[-8191:] + [stamp]
                return False
            self._unrecorded.clear()
            return not baseline and monotonic() < expires

    def match(self, profiles, snapshot, manual=False, now=None):
        with self._lock:
            for missing in {row["mode"] for row in self._load().values() if row["enabled"] and row["mode"] not in profiles}:
                self.disable_mode(missing)
            rows = [row for row in self._load().values() if row["enabled"] and row["mode"] in profiles]
            if not rows:
                self.clear()
                return None, None

            kinds = {row["kind"] for rule in rows for row in rule["triggers"] + rule["conditions"]}
            # Record the minute before the first process lookup. Legacy rules
            # share the same cached snapshot for the rest of this engine tick.
            started = monotonic()
            now = datetime.now() if now is None else now
            stamp = now.toordinal() * 1440 + now.hour * 60 + now.minute
            expires = started + min(60 - now.second - now.microsecond / 1_000_000, 1)
            due = bool("schedule" in kinds and self._schedule_due(rows, now, stamp, expires))
            if "schedule" in kinds and monotonic() - started >= 1:
                # A long stall may have hidden intermediate changes. Treat
                # the next observations as baselines, not fresh triggers.
                self._apps = self._devices = None
                self._reader.clear()
            names = None
            if kinds & APP:
                try:
                    processes = snapshot()
                    if processes is not None:
                        names = rules210.process_names(processes)
                except OSError:
                    pass
            apps = names.keys() if names is not None else None
            devices = None
            sampled_at = monotonic()
            if kinds & DEVICE:
                if self._read_devices is not None:
                    devices = self._read_devices()
                else:
                    devices = self._reader.sample()
                    sampled_at = self._reader.last_started
            if due and monotonic() >= expires:
                due = False
            new_apps = apps - self._apps if apps is not None and self._apps is not None else set()
            device_baseline = devices if sampled_at >= self._device_resume else None
            new_devices = device_baseline - self._devices if device_baseline is not None and self._devices is not None else set()
            # Suppress a delayed return of any device present when a mode was
            # applied. Rearm it only after a successful post-settle observation.
            new_devices -= self._returning
            if device_baseline is not None:
                self._returning.difference_update(device_baseline)
            observed = self._observed
            self._apps, self._devices = apps, device_baseline
            self._minute = stamp
            self._observed = {row["id"] for row in rows}

            previous = self._selected
            self._selected = None
            if manual:
                self._source = None
                return None, names

            eligible = {rule["id"]: rule for rule in rows
                        if all(_condition(row, apps, devices) for row in rule["conditions"])}
            best = -1
            if previous and (rule := eligible.get(previous.id)):
                source, start = self._source
                if source["kind"] == "schedule":
                    live = monotonic() - start < source["duration"] * 60
                else:
                    live = _condition(source, apps, devices)
                if live:
                    best = rule["priority"]
                    self._selected = previous

            for ident, rule in eligible.items():
                if ident not in observed or rule["priority"] <= best:
                    continue
                for row in rule["triggers"]:
                    kind = row["kind"]
                    if ((kind == "app" and row["value"] in new_apps)
                            or (kind == "device" and row["value"] in new_devices)
                            or (kind == "schedule" and due and now.weekday() in row["days"]
                                and stamp % 1440 == row["minute"])):
                        self._selected = Selection(ident, rule["mode"], row["value"] if kind == "app" else None)
                        self._source = row, monotonic()
                        best = rule["priority"]
                        break
            if self._selected is None:
                self._source = None
            return self._selected, names
