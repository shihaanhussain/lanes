"""Durable resume records for local copies. Only the copy worker touches files."""
import json
import re
import time
from pathlib import Path, PureWindowsPath

import store

_KEY = "file_power_part"
_ERROR = "The saved copy journal needs review. No partial copies were removed."


def _key(src, dest, stamp):
    # Windows path casing can change between the folder and file pickers.
    # Keep spelling on disk but use one key for reads, conflicts and updates.
    return PureWindowsPath(src), PureWindowsPath(dest), tuple(stamp)


def _validate(row):
    fields = {"src", "dest", "stamp", "id", "name"}
    rooted = fields | {"folder", "folder_id"}
    if type(row) is not dict or set(row) not in (fields, rooted, rooted | {"parent_id"}):
        raise ValueError(_ERROR)
    if any(type(row[k]) is not str or not row[k] or "\0" in row[k] for k in ("src", "dest", "name")):
        raise ValueError(_ERROR)
    if not re.fullmatch(r"\.lanes-[0-9a-f]{32}\.part", row["name"]):
        raise ValueError(_ERROR)
    checks = [("id", 2), ("stamp", 4)]
    if "folder" in row:
        folder = row["folder"]
        if (type(folder) is not str or not folder or "\0" in folder
                or not Path(folder).is_absolute() or not Path(row["dest"]).is_relative_to(folder)):
            raise ValueError(_ERROR)
        checks.append(("folder_id", 2))
        if "parent_id" in row:
            checks.append(("parent_id", 2))
    for field, length in checks:
        values = row[field]
        if (type(values) is not list or len(values) != length or
                any(type(n) is not int for n in values) or any(n < 0 for n in values[:3])):
            raise ValueError(_ERROR)
    return _key(row["src"], row["dest"], row["stamp"])


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError(_ERROR)
    return obj


def _read(db):
    entry = db.execute("SELECT value FROM settings WHERE key=?", (_KEY,)).fetchone()
    if not entry:
        return {}
    # store.get normally falls back to a default on malformed JSON. Doing that
    # here could overwrite an unrelated paused copy on the next write.
    try:
        value = json.loads(entry[0], object_pairs_hook=_unique)
    except (ValueError, TypeError, RecursionError):
        raise ValueError(_ERROR) from None
    if value is None:
        return {}
    if type(value) is dict and set(value) == {"version", "rows"}:
        if type(value["version"]) is not int or value["version"] != 1 or type(value["rows"]) is not list:
            raise ValueError(_ERROR)
        rows = value["rows"]
    else:
        rows = [value]  # Legacy single partial.
    records = {_validate(row): row for row in rows}
    if len(records) != len(rows):
        raise ValueError(_ERROR)
    return records


def check_pair(plan, *, legacy=None, published=None):
    """A disconnected device can be replaced under its old Windows drive letter."""
    folder = Path(plan["folder"])
    parents = {}
    with store._db() as db:
        records = _read(db)
    for row in records.values():
        # Legacy records have only the file volume. New records also bind
        # the selected root directory, even for a deeply nested partial.
        if not Path(row["dest"]).is_relative_to(folder):
            continue
        if ("source" in plan and Path(row["src"]).is_relative_to(plan["source"])
                and row["stamp"][0] != plan["source_id"][0]):
            raise ValueError("The source drive was replaced. Reconnect it or choose another source.")
        if (row["id"][0] != plan["folder_id"][0]
                or ("folder" in row and Path(row["folder"]) == folder
                    and row["folder_id"] != plan["folder_id"])):
            raise ValueError("The backup drive or folder was replaced. Reconnect it or choose another destination.")
        # Supply expected identities only. The worker checks against the
        # directories it visits, never opening paths supplied by the journal.
        if ("parent_id" in row and "source" in plan
                and Path(row["src"]).is_relative_to(plan["source"])):
            parent = Path(row["dest"]).parent
            if parents.setdefault(parent, row["parent_id"]) != row["parent_id"]:
                raise ValueError(_ERROR)
        elif (legacy is not None and "parent_id" not in row and
              Path(row["src"]).is_relative_to(plan["source"])):
            # A source timestamp or size change creates a new copy key, but
            # cannot prove that a directory holding an older partial is safe.
            parent = Path(row["dest"]).parent
            if "folder" in row and Path(row["folder"]) == parent:
                if parents.setdefault(parent, row["folder_id"]) != row["folder_id"]:
                    raise ValueError(_ERROR)
            else:
                legacy.setdefault(parent, []).append((row["name"], row["id"]))
        # Reuse this single validated read to find interrupted final renames.
        # Ignore mtime only for cleanup, never for resuming partial writes.
        if published is not None and ("parent_id" in row or
                "folder" in row and Path(row["folder"]) == Path(row["dest"]).parent):
            key = Path(row["src"]), Path(row["dest"]), tuple(row["stamp"][:3])
            published.setdefault(key, []).append(row)
    return parents


def lookup(src, dest, stamp):
    with store._db() as db:
        return _read(db).get(_key(src, dest, stamp), {})


def _update(row, *, remove, previous=None):
    key = _validate(row)
    with store._db() as db:
        # Serialize read/modify/write across app instances as well as threads.
        db.execute("BEGIN IMMEDIATE")
        records = _read(db)
        if remove:
            if records.get(key) != row:
                return
            del records[key]
        else:
            if records.get(key) != previous:
                raise ValueError("Another copy changed the resume record. Try again.")
            records[key] = row
        rows = list(records.values())
        value = {"version": 1, "rows": rows} if len(rows) > 1 else next(iter(rows), None)
        db.execute("INSERT INTO settings (key,value,updated) VALUES (?,?,?) "
                   "ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated=excluded.updated",
                   (_KEY, json.dumps(value), time.time()))
    store.WRITES[0] += 1


def remember(row, previous=None):
    _update(row, remove=False, previous=previous)


def forget(row):
    _update(row, remove=True)
