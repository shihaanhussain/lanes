"""Explicit app-to-mode rules, evaluated by the desktop engine's existing tick."""
from contextlib import contextmanager
import json
import sqlite3
import threading

import store

KEY = "app_mode_rules210"
LIMIT = 32
EXE_LENGTH = 255
MAX_BYTES = 256 * 1024
FAILURE_LIMIT = 3


def saved_setting(key, max_bytes=None):
    # Bound the SQLite read before decoding JSON. The connection may be
    # shared by store.one(), so leave its previous limit intact.
    with store._db() as db:
        previous = db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_BYTES if max_bytes is None else max_bytes)
        try:
            row = db.execute("SELECT CAST(value AS BLOB) FROM settings WHERE key=?", (key,)).fetchone()
        except sqlite3.DataError:
            return []
        finally:
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, previous)
    try:
        return json.loads(row[0].decode("utf-8")) if row and isinstance(row[0], bytes) else []
    except (ValueError, TypeError, RecursionError):
        return []


def _fold(name):
    # Single-character folds match final sigma without merging sharp s with ss.
    return "".join(c.casefold() if len(c.casefold()) == 1 else c.lower() for c in name)


def exe_name(value):
    if (type(value) is not str or not 5 <= len(value) <= EXE_LENGTH
            or value != value.strip()
            or not all(c.isprintable() and c not in '<>:"/\\|?*' for c in value)):
        raise ValueError("Enter an executable name such as game.exe, without a folder.")
    name = _fold(value)
    if len(name) > EXE_LENGTH or not name.endswith(".exe"):
        raise ValueError("Enter an executable name such as game.exe, without a folder.")
    return name


def mode_name(value):
    return (type(value) is str and 1 <= len(value) <= 255 and value == value.strip()
            and value.casefold() not in {"off", "constructor", "prototype", "__proto__"}
            and value.isprintable())


def process_names(processes):
    names = {}
    for pid, process in processes.items():
        if process[0]:
            names.setdefault(_fold(process[0]), []).append(pid)
    return names


class Rules:
    def __init__(self, lock=None):
        self._lock = lock or threading.RLock()
        self._failures = 0
        self._rules = None
        self._selected = None

    def _load(self):
        if self._rules is not None:
            return self._rules
        saved = saved_setting(KEY)
        self._rules = {}
        seen = set()
        if type(saved) is list and len(saved) <= LIMIT:
            for row in saved:
                if type(row) is not dict or len(row) != 3 or set(row) != {"exe", "mode", "enabled"}:
                    continue
                if type(row["enabled"]) is not bool or not mode_name(row["mode"]):
                    continue
                try:
                    exe = exe_name(row["exe"])
                except ValueError:
                    continue
                if exe in seen:
                    self._rules.pop(exe, None)  # ambiguous consent, including any later copies
                    continue
                seen.add(exe)
                self._rules[exe] = dict(row, exe=exe)
        return self._rules

    def _save(self, rules):
        store.put(KEY, list(rules.values()))
        self._rules = rules
        if self._selected:
            exe, mode = self._selected
            row = rules.get(exe)
            if not row or not row["enabled"] or row["mode"] != mode:
                self.clear()

    @contextmanager
    def transition(self, match):
        """Serialize the final match check and mode start with edits and manual selection."""
        with self._lock:
            yield self._selected == match

    def save(self, profiles, exe, mode, enabled, previous=None):
        exe = exe_name(exe)
        if not mode_name(mode) or mode not in profiles:
            raise ValueError("Choose an existing mode.")
        if type(enabled) is not bool:
            raise ValueError("Choose whether to enable the rule.")
        if previous is not None:
            previous = exe_name(previous)
        with self._lock:
            rules = self._load()
            if previous is not None and previous not in rules:
                raise ValueError("That rule is gone. Refresh and try again.")
            if exe in rules and exe != previous:
                raise ValueError("That executable already has a rule.")
            if previous is None and len(rules) >= LIMIT:
                raise ValueError("Remove a rule before adding another.")
            row = dict(exe=exe, mode=mode, enabled=enabled)
            if previous is None:
                self._save({**rules, exe: row})
            else:
                self._save({(exe if key == previous else key): (row if key == previous else value)
                            for key, value in rules.items()})

    def remove(self, exe):
        exe = exe_name(exe)
        with self._lock:
            rules = self._load()
            if exe in rules:
                self._save({key: value for key, value in rules.items() if key != exe})

    def state(self, profiles):
        with self._lock:
            rules = [dict(row, available=row["mode"] in profiles) for row in self._load().values()]
            return dict(rules=rules, modes=[mode for mode in profiles if mode_name(mode)],
                        selected=self._selected, limit=LIMIT)

    def enabled(self):
        with self._lock:
            return any(row["enabled"] for row in self._load().values())

    def clear(self):
        with self._lock:
            self._failures = 0
            self._selected = None

    def match(self, profiles, snapshot):
        """Keep the current match until it leaves. Break ties in saved order."""
        with self._lock:
            eligible = {exe: row["mode"] for exe, row in self._load().items()
                        if row["enabled"] and row["mode"] in profiles}
            if not eligible:
                self.clear()
                return None, {}
            try:
                processes = snapshot()
            except OSError:
                processes = {}  # failure is different from an app exit
            if not processes:
                self._failures += 1
                if self._failures >= FAILURE_LIMIT or (self._selected and eligible.get(self._selected[0]) != self._selected[1]):
                    self._selected = None
                return self._selected, None
            self._failures = 0
            names = process_names(processes)
            current = self._selected[0] if self._selected else None
            if current not in eligible or current not in names:
                current = next((exe for exe in eligible if exe in names), None)
            self._selected = (current, eligible[current]) if current else None
            return self._selected, names
