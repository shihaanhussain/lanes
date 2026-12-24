"""What an app leaves behind: after its own uninstaller finishes, the install folder that is still on the drive.

Lanes notes the app's folder when the user presses Uninstall. Once Windows no longer lists the app, the folder is
offered for the Recycle Bin, never taken by itself. It is only offered when it is clearly that app's own folder:
its name matches the app, no other installed app uses it, and nothing runs from it. Anything doubtful isn't shown."""
import os, re, time

import store, tobin
from cleaner import REPARSE

KEY = "uninstalled"
SETTLE_S = 30        # uninstallers often remove their last files just after the app leaves Windows' list
FORGET_S = 30 * 86400
SHARED = {"common files", "windowsapps", "modifiablewindowsapps", "internet explorer", "windows defender", "windows nt",
          "windows mail", "windows media player", "windows photo viewer", "windows security", "reference assemblies",
          "dotnet", "microsoft", "package cache", "packages", "programs", "temp"}


def note(entry):
    """Remember an app whose uninstaller was just started."""
    f = entry.get("folder") or ""
    if f and os.path.isabs(f):
        d = store.get(KEY) or {}
        d[entry["id"]] = {"name": entry["name"], "folder": os.path.abspath(f), "t": time.time(), "gone": None}
        store.put(KEY, d)


def forget(app_id):
    d = store.get(KEY) or {}
    d.pop(str(app_id), None)
    store.put(KEY, d)


def _word(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _in_use(folder):
    """A program or a Windows service that runs from this folder."""
    import psutil
    root = tobin.norm(folder)
    for p in psutil.process_iter(["exe"]):
        if p.info["exe"] and tobin.inside(tobin.norm(p.info["exe"]), root):
            return True
    for s in psutil.win_service_iter():
        try:
            if root + "\\" in s.binpath().replace('"', "").lower():
                return True
        except (psutil.Error, OSError):
            continue
    return False


def why_not(name, folder, entries):
    """Why this folder isn't offered, or ""."""
    if not os.path.isdir(folder):
        return "gone"
    why = tobin.refuse(folder, programs=True)
    if why:
        return why
    root = tobin.norm(folder)
    parts = root.split("\\")
    if len(parts) < 3 or parts[-1] in SHARED or (parts[1].startswith("program files") and parts[2] in SHARED):
        return "a shared folder"
    a, b = _word(parts[-1]), _word(name)
    if min(len(a), len(b)) < 3 or not (a in b or b in a):
        return "its name doesn't match the app"
    if tobin.norm(os.path.realpath(folder)) != root or os.lstat(folder).st_file_attributes & REPARSE:
        return "a link"
    for e in entries:
        f = e["folder"]
        if f and os.path.isabs(f):
            n = tobin.norm(f)
            if tobin.inside(n, root) or (n.count("\\") >= 2 and tobin.inside(root, n)):
                return "another app uses it"
        if any(root + "\\" in str(e.get(k) or "").replace("/", "\\").lower() for k in ("uninstall", "icon_raw")):
            return "another app uses it"
    return "in use" if _in_use(folder) else ""


def listing():
    """{"items": [{id, name, folder, size, files}], "waiting": apps whose uninstaller may still be busy}."""
    import installed
    d = store.get(KEY) or {}
    if not d:
        return {"items": [], "waiting": 0}
    entries, now = installed.read_entries(), time.time()
    here = {e["id"] for e in entries}
    items, waiting, keep = [], 0, {}
    for i, a in d.items():
        if now - a["t"] > FORGET_S:
            continue
        if i in here:
            if now - a["t"] < 86400:  # still listed: the uninstaller is open, or the user cancelled it
                keep[i] = {**a, "gone": None}
                waiting += now - a["t"] < 900
            continue
        if not os.path.isdir(a["folder"]):
            continue
        a = {**a, "gone": a["gone"] or now}
        keep[i] = a
        if now - a["gone"] < SETTLE_S:
            waiting += 1
            continue
        if why_not(a["name"], a["folder"], entries):
            continue
        size, files, _, why = tobin.measure(a["folder"])
        if not why:
            items.append({"id": i, "name": a["name"], "folder": a["folder"], "size": size, "files": files})
    if keep != d:
        store.put(KEY, keep)
    return {"items": items, "waiting": waiting}


def recycle(app_id):
    """Move the leftover folder to the Recycle Bin. "" when done, else why not. Everything is checked again."""
    import installed
    a = (store.get(KEY) or {}).get(str(app_id))
    if not a:
        return "Lanes only removes the folder of an app you uninstalled from here."
    entries = installed.read_entries()
    if any(e["id"] == str(app_id) for e in entries):
        return "That app is still installed."
    why = why_not(a["name"], a["folder"], entries)
    if why:
        return "It isn't there any more." if why == "gone" else f"Lanes left the folder: {why}."
    why = tobin.move(a["folder"], programs=True, ask_windows=True)
    if not why:
        forget(app_id)
    return why


def reveal(app_id):
    a = (store.get(KEY) or {}).get(str(app_id))
    if not a or not os.path.isdir(a["folder"]):
        return False
    os.startfile(a["folder"])
    return True
