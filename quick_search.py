"""On-demand access to Windows AppsFolder. Never execute a path from the page."""
import hashlib
import threading
import time

_lock = threading.Lock()
_catalog = []
_expires = 0


def _scan(items, target=None):
    rows = []
    for item in items:
        try:
            name, path = item.Name, item.Path
        except (AttributeError, OSError):
            continue
        if not name or not path:
            continue
        token = hashlib.sha256((name + "\0" + path).encode("utf-8")).hexdigest()
        if target is None:
            rows.append({"name": name, "id": token})
        elif token == target:
            item.InvokeVerb()
            return ""
    if target is not None:
        return "This app is no longer in Windows Start. Search again."
    return rows


def _windows(target=None):
    import comtypes
    comtypes.CoInitialize()
    try:
        from comtypes.client import CreateObject
        return _scan(CreateObject("Shell.Application", dynamic=True).NameSpace("shell:AppsFolder").Items(), target)
    finally:
        comtypes.CoUninitialize()


def apps():
    global _catalog, _expires
    with _lock:
        if time.monotonic() >= _expires:
            _catalog = _windows()
            _expires = time.monotonic() + 60
        return _catalog


def launch(token):
    global _expires
    if not isinstance(token, str) or len(token) != 64:
        raise ValueError("Choose an app from the search results.")
    with _lock:
        if not any(row["id"] == token for row in _catalog):
            raise ValueError("Search again to choose an installed app.")
        result = _windows(token)
        if result:
            _expires = 0
        return result
