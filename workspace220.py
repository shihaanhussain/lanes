"""Workspace Plus native folder picks and optional read-only device integration."""
from contextlib import ExitStack, contextmanager
import ctypes
from pathlib import Path
import time
from uuid import uuid4

from workspace210_data import _id, _text
from workspace220_data import (DEVICE_ERROR, FOLDER_ERROR, MAX_DEVICES, MAX_FOLDERS, approved_folder,
                               device_id, device_ids, folder_path, folders)

MAX_PICKS = 32
MAX_DEVICE_CHOICES = 3073
_INVENTORY_LIMIT = "Device inventory exceeds the 3,073-device limit."
REPICK_FOLDER = "Pick the folder again before restoring this workspace."
_picks = {}

try:
    import device_events220 as _devices
except ImportError:
    _devices = None


def _device_choices():
    try:
        choices = _devices.choices() if _devices is not None else []
    except (AttributeError, OSError, RuntimeError, ValueError):
        return []
    if type(choices) is not list:
        return []
    if len(choices) > MAX_DEVICE_CHOICES:
        raise ValueError(_INVENTORY_LIMIT)
    rows = {}
    for choice in choices:
        if type(choice) is dict and device_id(choice.get("id")) and _text(choice.get("label"), 160):
            rows.setdefault(choice["id"], dict(id=choice["id"], label=choice["label"]))
    return list(rows.values())


def _connected():
    try:
        connected = _devices.snapshot() if _devices is not None else set()
    except (AttributeError, OSError, RuntimeError, ValueError):
        return set()
    if type(connected) is not set:
        return set()
    if len(connected) > MAX_DEVICE_CHOICES:
        raise ValueError(_INVENTORY_LIMIT)
    return {ident for ident in connected if device_id(ident)}


def require_devices(ids):
    if ids and (not set(ids) <= {item["id"] for item in _device_choices()}
                or not set(ids) <= _connected()):
        raise ValueError("Connect the workspace's preferred devices or edit its device preferences.")


@contextmanager
def checked_folder(raw):
    import file_power

    with ExitStack() as handles:
        try:
            path = file_power._checked_path(folder_path(raw), handles)
            handles.enter_context(file_power._pin_folder(path, file_power._UNSUPPORTED_ATTRIBUTES))
            info = path.stat()
            stamp = [info.st_dev, info.st_ino, info.st_birthtime_ns]
            if not info.st_ino:
                raise ValueError(FOLDER_ERROR)
        except (ValueError, OSError):
            raise ValueError(FOLDER_ERROR) from None
        yield path, stamp


def _show_folder(path):
    # Resolve the filesystem path synchronously while the complete directory
    # chain is pinned. Pass that PIDL, never a command line, to the Shell.
    shell = ctypes.WinDLL("shell32")
    parse = shell.SHParseDisplayName
    parse.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
                      ctypes.c_ulong, ctypes.c_void_p]
    parse.restype = ctypes.HRESULT
    show = shell.SHOpenFolderAndSelectItems
    show.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_ulong]
    show.restype = ctypes.HRESULT
    free = ctypes.WinDLL("ole32").CoTaskMemFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = None
    pidl = ctypes.c_void_p()
    try:
        parse(str(path), None, ctypes.byref(pidl), 0, None)
        if not pidl:
            raise OSError("Windows could not resolve the folder.")
        show(pidl, 0, None, 0)
    finally:
        if pidl:
            free(pidl)


def _visible(shell, path):
    from _ctypes import COMError
    for window in shell.Windows():
        try:
            if Path(window.Document.Folder.Self.Path) == path:
                return True
        except (COMError, OSError, AttributeError, TypeError):
            continue
    return False


def open_folder(path):
    import sound_modes  # Registers the bundled comtypes path in source builds.
    import comtypes
    from _ctypes import COMError
    from comtypes.client import CreateObject

    comtypes.CoInitialize()
    try:
        shell = CreateObject("Shell.Application", dynamic=True)
        _show_folder(path)
        deadline = time.monotonic() + 5
        while not _visible(shell, path):
            if time.monotonic() >= deadline:
                raise OSError("Explorer did not confirm the folder.")
            time.sleep(0.1)
    except (COMError, AttributeError, TypeError) as exc:
        raise OSError("Windows Explorer is unavailable.") from exc
    finally:
        comtypes.CoUninitialize()


def public_folder(folder, generation):
    return dict(id=folder["id"], path=folder["path"], picked=approved_folder(folder, generation))


def pick_folder(native_picker, retained=()):
    import workspace210 as workspace

    if type(retained) not in (list, tuple) or len(retained) > MAX_FOLDERS or not all(map(_id, retained)):
        raise ValueError(FOLDER_ERROR)
    if not workspace._picker.acquire(blocking=False):
        raise ValueError("A workspace picker is already open.")
    try:
        selected = native_picker()
        if not selected:
            return None
        with workspace._action(), checked_folder(selected) as (path, stamp):
            generation = workspace._pick_generation()
            for item in _picks.values():
                if item["path"] == str(path) and item["stamp"] == stamp and item["generation"] == generation:
                    return public_folder(item, generation)
            item = dict(id=uuid4().hex, path=str(path), stamp=stamp, generation=generation)
            if len(_picks) >= MAX_PICKS:
                del _picks[next(key for key in _picks if key not in retained)]
            _picks[item["id"]] = item
            return public_folder(item, generation)
    finally:
        workspace._picker.release()


def save_fields(data, old):
    folder_ids = data["folders"]
    if type(folder_ids) is not list or len(folder_ids) > MAX_FOLDERS or not all(map(_id, folder_ids)):
        raise ValueError(FOLDER_ERROR)
    existing = {item["id"]: item for item in (old or {}).get("folders", [])}
    picks = folders([existing.get(ident) or _picks.get(ident) for ident in folder_ids])
    devices = device_ids(data["devices"])
    new_devices = set(devices) - set((old or {}).get("devices", []))
    if new_devices and not new_devices <= {item["id"] for item in _device_choices()}:
        raise ValueError(DEVICE_ERROR)
    return dict(folders=picks, devices=devices)


def consume_picks(row):
    for folder in row.get("folders", []):
        _picks.pop(folder["id"], None)


def checked_folders(row, handles):
    for folder in row.get("folders", []):
        try:
            path, stamp = handles.enter_context(checked_folder(folder["path"]))
        except ValueError:
            raise ValueError(REPICK_FOLDER) from None
        if stamp != folder["stamp"]:
            raise ValueError(REPICK_FOLDER)
        yield path
