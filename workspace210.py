"""Explicitly launch a saved Windows workspace from the Lanes desktop bridge."""
from contextlib import ExitStack, contextmanager
import os
import hashlib
import json
import stat
import subprocess
import threading
import time
from uuid import uuid4

import lanes
import store
import window_layouts
from workspace210_data import (MAX_APPS, MAX_WORKSPACES, _PATH_ERROR, _approved, _apps,
                               _exe_path, _id, _text, clean_rows)

KEY = "workspace210"
MAX_PICKS = 32
_REPICK = "Pick the executable again before launching this workspace."
_STALE = "This workspace changed. Refresh and try again."
_lock = threading.Lock()
_picker = threading.Lock()
_picks = {}


@contextmanager
def _action():
    if not _lock.acquire(blocking=False):
        raise ValueError("A workspace action is already in progress.")
    try:
        yield
    finally:
        _lock.release()


@contextmanager
def _checked_exe(raw):
    # Reuse Lanes' local-drive, name, protected-path and pinned ancestor checks.
    import file_power
    import msvcrt

    with ExitStack() as handles:
        try:
            path = file_power._checked_path(_exe_path(raw), handles)
            stream = handles.enter_context(file_power._file_stream(
                path, file_power._READ, 1, file_power._OPEN_EXISTING, "rb"))
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise ValueError(_PATH_ERROR)
            identity = file_power._lock_identity(msvcrt.get_osfhandle(stream.fileno()))
            digest = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
            stamp = [*identity, info.st_size, info.st_mtime_ns, digest.hexdigest()]
        except (OSError, ValueError):
            raise ValueError(_PATH_ERROR) from None
        yield path, stamp


def _generation(snapshot):
    value = json.loads(snapshot.get(store.WORKSPACE210_APPROVAL, "null"))
    return value if _id(value) else None


def _rows(snapshot):
    return clean_rows(json.loads(snapshot.get(KEY, "[]")))


def _layouts():
    # The saved-layout index does not inspect or move windows.
    with window_layouts._LOCK:
        return [dict(id=row["id"], name=row["name"], automatic=bool(row.get("enabled")),
                     mode=row.get("mode"))
                for row in window_layouts._layouts()
                if _text(row.get("id"), 64) and _text(row.get("name"), 60)]


def _public_app(app, generation):
    return dict(id=app["id"], path=app["path"], picked=_approved(app, generation))


def state():
    snapshot = store.workspace210_snapshot()
    generation = _generation(snapshot)
    return dict(app_limit=MAX_APPS, workspace_limit=MAX_WORKSPACES,
                modes=list(lanes.profiles()), layouts=_layouts(),
                workspaces=[dict(id=row["id"], revision=row["revision"], name=row["name"],
                                 layout=row["layout"], mode=row["mode"],
                                 apps=[_public_app(app, generation) for app in row["apps"]])
                            for row in _rows(snapshot)])


def pick(native_picker, retained=()):
    if not isinstance(retained, (list, tuple)) or len(retained) > MAX_APPS or not all(map(_id, retained)):
        raise ValueError("Refresh the workspace and try again.")
    if not _picker.acquire(blocking=False):
        raise ValueError("An executable picker is already open.")
    try:
        selected = native_picker()
        if not selected:
            return None
        with _action(), _checked_exe(selected) as (path, stamp):
            generation = _generation(store.workspace210_snapshot())
            if generation is None:
                generation = uuid4().hex
                store.put(store.WORKSPACE210_APPROVAL, generation)
            for item in _picks.values():
                if item["path"] == str(path) and item["stamp"] == stamp and item["generation"] == generation:
                    return _public_app(item, generation)
            app = dict(id=uuid4().hex, path=str(path), stamp=stamp, generation=generation)
            if len(_picks) >= MAX_PICKS:
                del _picks[next(key for key in _picks if key not in retained)]
            _picks[app["id"]] = app
            return _public_app(app, generation)
    finally:
        _picker.release()


def _find(rows, ident, revision):
    if not _id(ident) or not _id(revision):
        raise ValueError(_STALE)
    old = next((row for row in rows if row["id"] == ident), None)
    if old is None or old["revision"] != revision:
        raise ValueError(_STALE)
    return old


def _choices(layout, mode):
    layouts = _layouts() if layout else []
    if layout and not any(row["id"] == layout for row in layouts):
        raise ValueError("Choose an available window layout.")
    if mode and mode not in lanes.profiles():
        raise ValueError("Choose an available activity mode.")
    if layout and mode and any(row["automatic"] and row["mode"] == mode for row in layouts):
        raise ValueError("This activity mode already applies a window layout. Choose just the activity mode.")


def save(data):
    if (not isinstance(data, dict) or len(data) != 6
            or data.keys() != {"id", "revision", "name", "apps", "layout", "mode"}):
        raise ValueError("Enter valid workspace details.")
    name = data["name"]
    if type(name) is not str or len(name) > 60 or not _text(name.strip(), 60):
        raise ValueError("Enter a workspace name of up to 60 characters.")
    name = name.strip()
    layout, mode = data["layout"], data["mode"]
    if layout != "" and not _text(layout, 64):
        raise ValueError("Choose an available window layout.")
    if mode != "" and not _text(mode, 64):
        raise ValueError("Choose an available activity mode.")
    ids = data["apps"]
    if not isinstance(ids, list) or len(ids) > MAX_APPS or not all(map(_id, ids)):
        raise ValueError("Choose up to eight executables using the file picker.")
    if not (ids or layout or mode):
        raise ValueError("Choose at least one app, window layout or activity mode.")
    with _action():
        snapshot = store.workspace210_snapshot()
        rows = _rows(snapshot)
        ident, revision = data["id"], data["revision"]
        if ident == "" and revision == "":
            if len(rows) == MAX_WORKSPACES:
                raise ValueError("Remove a workspace before adding another.")
            old = None
            ident = uuid4().hex
        else:
            old = _find(rows, ident, revision)
        if any(row is not old and row["name"].casefold() == name.casefold() for row in rows):
            raise ValueError("A workspace already uses that name.")
        _choices(layout, mode)
        existing = {app["id"]: app for app in old["apps"]} if old else {}
        apps = _apps([existing.get(key) or _picks.get(key) for key in ids])
        row = dict(id=ident, revision=uuid4().hex, name=name, layout=layout, mode=mode, apps=apps)
        if old:
            rows[rows.index(old)] = row
        else:
            rows.append(row)
        store.workspace210_write(snapshot, rows)
        for key in ids:
            _picks.pop(key, None)
        return ident


def remove(ident, revision):
    with _action():
        snapshot = store.workspace210_snapshot()
        rows = _rows(snapshot)
        rows.remove(_find(rows, ident, revision))
        store.workspace210_write(snapshot, rows)
        return True


def _start(path):
    return subprocess.Popen([str(path)], executable=str(path), cwd=str(path.parent), shell=False)


def _wait_for_layout(ident):
    # A pre-existing window can satisfy every rule even before a new window
    # appears. Give all launched apps the full grace period, then let the
    # layout engine enforce its normal exact-window and ambiguity checks.
    time.sleep(4)


def _confirm(row, layout_only):
    import ctypes
    details = [f'Apply the layout for "{row["name"]}"?' if layout_only
               else f'Launch workspace "{row["name"]}"?']
    if not layout_only:
        details.extend(app["path"] for app in row["apps"])
    if row["layout"]:
        layout = next((item for item in _layouts() if item["id"] == row["layout"]), None)
        if not layout:
            raise ValueError(_STALE)
        details.append("Window layout: " + layout["name"])
    if row["mode"] and not layout_only:
        details.append("Activity mode: " + row["mode"])
    # MB_YESNO | MB_ICONQUESTION | MB_DEFBUTTON2. Only IDYES authorizes a launch.
    return ctypes.windll.user32.MessageBoxW(None, "\n\n".join(details), "Lanes Workspaces", 0x124) == 6


def launch(ident, revision, activate, layout_only=False):
    if type(layout_only) is not bool:
        raise ValueError(_STALE)
    with _action():
        snapshot = store.workspace210_snapshot()
        row = _find(_rows(snapshot), ident, revision)
        layout, mode = row["layout"], row["mode"]
        _choices(layout, "" if layout_only else mode)
        if layout_only and not layout:
            raise ValueError("Choose a saved layout.")
        generation = _generation(snapshot)
        if not layout_only and not all(_approved(app, generation) for app in row["apps"]):
            raise ValueError(_REPICK)
        if not _confirm(row, layout_only):
            return "Cancelled."
        if store.workspace210_snapshot() != snapshot:
            raise ValueError(_STALE)
        _choices(layout, "" if layout_only else mode)
        started, failed = [], []
        messages = []
        # Pin and verify every executable before starting any of them.
        if not layout_only:
            with ExitStack() as handles:
                paths = []
                for app in row["apps"]:
                    try:
                        path, stamp = handles.enter_context(_checked_exe(app["path"]))
                    except ValueError:
                        raise ValueError(_REPICK) from None
                    if stamp != app["stamp"]:
                        raise ValueError(_REPICK)
                    paths.append(path)
                if store.workspace210_snapshot() != snapshot:
                    raise ValueError(_STALE)
                for path in paths:
                    try:
                        started.append(_start(path))
                    except OSError:
                        failed.append(path.name)
            if paths:
                messages.append(f"Started {len(started)} of {len(paths)} apps.")
                if failed:
                    messages.append("Could not start " + ", ".join(failed) + ".")
        if layout:
            try:
                if started:
                    _wait_for_layout(layout)
                messages.append(window_layouts.apply(layout))
            except ValueError as exc:
                messages.append(str(exc))
            except (OSError, RuntimeError):
                messages.append("Windows could not apply the saved layout.")
        if mode and not layout_only:
            messages.append(f"Requested {mode}." if activate(mode) == mode else "The activity mode could not start.")
        return " ".join(messages)
