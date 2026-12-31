"""Bound the optional Workspace Plus fields in saves and restored backups."""
import re
from pathlib import PureWindowsPath

_SHELL_SUFFIX = re.compile(r"\.\{[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\}$", re.I)
MAX_FOLDERS = 8
MAX_DEVICES = 16
FOLDER_ERROR = "Pick an existing local folder without links or shortcuts."
DEVICE_ERROR = "Choose available workspace devices once each."


def folder_path(raw):
    from workspace210_data import _text
    if not _text(raw, 259):
        raise ValueError(FOLDER_ERROR)
    parts = raw.replace("/", "\\").split("\\")
    path = PureWindowsPath(raw)
    if (not path.is_absolute() or len(path.drive) != 2 or not path.drive[0].isascii()
            or not path.drive[0].isalpha() or not path.name
            or any(not part or part[-1] in ". " or _SHELL_SUFFIX.search(part) or any(ch in ':*?"<>|' for ch in part)
                   for part in parts[1:])):
        raise ValueError(FOLDER_ERROR)
    return str(path)


def approved_folder(folder, generation):
    from workspace210_data import _id
    stamp = folder.get("stamp")
    return (generation is not None and _id(generation) and folder.get("generation") == generation
            and type(stamp) is list and len(stamp) == 3
            and all(type(n) is int and 0 <= n < 2**128 for n in stamp))


def folders(raw, restored=False):
    from workspace210_data import _id
    if type(raw) is not list or len(raw) > MAX_FOLDERS:
        raise ValueError(FOLDER_ERROR)
    result, ids, paths = [], set(), set()
    for folder in raw:
        if type(folder) is not dict or not _id(folder.get("id")):
            raise ValueError(FOLDER_ERROR)
        ident, path = folder["id"], folder_path(folder.get("path"))
        if ident in ids or path.lower() in paths:
            raise ValueError("Choose each folder once.")
        item = dict(id=ident, path=path)
        if not restored and approved_folder(folder, folder.get("generation")):
            item.update(stamp=folder["stamp"], generation=folder["generation"])
        result.append(item)
        ids.add(ident)
        paths.add(path.lower())
    return result


def device_id(value):
    from workspace210_data import _text
    return _text(value, 256)


def device_ids(raw):
    if (type(raw) is not list or len(raw) > MAX_DEVICES or not all(map(device_id, raw))
            or len(set(raw)) != len(raw)):
        raise ValueError(DEVICE_ERROR)
    return raw
