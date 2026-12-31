"""Bound and normalize saved workspace preferences without loading the app."""
from pathlib import PureWindowsPath

MAX_WORKSPACES = 24
MAX_APPS = 8
_PATH_ERROR = "Pick an existing .exe on a local drive, without links or shortcuts."


def _id(value):
    return (type(value) is str and len(value) == 32
            and all(ch in "0123456789abcdef" for ch in value))


def _text(value, limit):
    return (type(value) is str and 0 < len(value) <= limit
            and value.isprintable() and value == value.strip())


def _exe_path(raw):
    if not _text(raw, 259) or ".." in raw.replace("/", "\\").split("\\"):
        raise ValueError(_PATH_ERROR)
    path = PureWindowsPath(raw)
    if (not path.is_absolute() or len(path.drive) != 2 or not path.drive[0].isascii()
            or not path.drive[0].isalpha() or path.suffix.lower() != ".exe"):
        raise ValueError(_PATH_ERROR)
    return str(path)


def _apps(rows):
    if not isinstance(rows, list) or len(rows) > MAX_APPS:
        raise ValueError("Choose up to eight executables.")
    paths, ids = set(), set()
    for app in rows:
        if not isinstance(app, dict) or not _id(app.get("id")):
            raise ValueError(_PATH_ERROR)
        path = _exe_path(app.get("path")).lower()
        if path in paths or app["id"] in ids:
            raise ValueError("Choose each executable once.")
        paths.add(path)
        ids.add(app["id"])
    return rows


def clean_rows(raw, restored=False):
    if not isinstance(raw, list) or len(raw) > MAX_WORKSPACES:
        raise ValueError("The saved workspaces could not be read.")
    from workspace220_data import device_ids, folders

    seen, rows = set(), []
    for row in raw:
        if not isinstance(row, dict) or not _id(row.get("id")) or not _id(row.get("revision")):
            continue
        if row["id"] in seen or not _text(row.get("name"), 60):
            continue
        if any(row.get(key) != "" and not _text(row.get(key), limit)
               for key, limit in (("layout", 64), ("mode", 64))):
            continue
        plus = {}
        try:
            _apps(row.get("apps"))
            if "folders" in row or "devices" in row:
                plus = dict(folders=folders(row.get("folders", []), restored),
                            devices=device_ids(row.get("devices", [])))
        except ValueError:
            continue
        if not (row["apps"] or row["layout"] or row["mode"] or plus.get("folders")):
            continue
        seen.add(row["id"])
        apps = []
        for app in row["apps"]:
            item = dict(id=app["id"], path=_exe_path(app["path"]))
            if not restored and _approved(app, app.get("generation")):
                item.update(stamp=app["stamp"], generation=app["generation"])
            apps.append(item)
        rows.append(dict(id=row["id"], revision=row["revision"], name=row["name"],
                         layout=row["layout"], mode=row["mode"], apps=apps, **plus))
    return rows


def _approved(app, generation):
    stamp = app.get("stamp")
    return (generation is not None and _id(app.get("generation"))
            and app["generation"] == generation and isinstance(stamp, list)
            and len(stamp) == 6 and all(type(n) is int and n.bit_length() <= 64 for n in stamp[:5])
            and type(stamp[5]) is str and len(stamp[5]) == 64
            and all(c in "0123456789abcdef" for c in stamp[5]))
