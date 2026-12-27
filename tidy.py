"""Tidy a folder: sort the loose files in Downloads (and folders the user adds) into folders by simple rules.

plan(root) only looks and says where each file would go. go(plan) moves the ones the user kept ticked. Every move can be
undone. tick() looks for files that arrived since Lanes first saw the folder: "suggest" counts them, "auto" moves them.

Never touched: folders and what is in them, open files, unfinished downloads, saved web pages, shortcuts, links, hidden
and system files, files that are only online, Riot's files and the never-clean list. Nothing is deleted or overwritten."""
import ctypes, datetime, fnmatch, os, re, threading, time, uuid
from ctypes import wintypes
from pathlib import Path

import cleaner, filedl, junk, store, tobin

HIDDEN, SYSTEM = 0x2, 0x4
CLOUD = 0x1000 | 0x40000 | 0x400000  # not on this PC
MODES = ("off", "suggest", "auto")
KINDS = {
    "pictures": "png jpg jpeg webp gif bmp tif tiff heic heif avif svg ico raw dng cr2 cr3 nef arw",
    "videos": "mp4 mov mkv webm avi m4v wmv flv mpg mpeg",
    "documents": "pdf doc docx odt rtf txt md epub xls xlsx ods csv ppt pptx odp mht mhtml",
    "zips": "zip 7z rar tar gz tgz bz2 xz zst",
    "installers": "exe msi msix msixbundle appx appxbundle iso",
    "audio": "mp3 wav m4a flac ogg opus aac wma aiff"}
KINDS = {k: set(v.split()) for k, v in KINDS.items()}
PART = {"crdownload", "part", "partial", "download", "opdownload", "tmp", "temp", "!ut", "!qb", "aria2", "ytdl", "bc!"}
LINKS = {"lnk", "url", "website", "ini"}
SIDE = {"srt", "vtt", "ass", "lrc", "xmp", "aae"}  # belong to the file with the same name
PROJECT = {"blend", "prproj", "aep", "drp", "kdenlive", "veg", "psd", "psb", "ai", "indd", "flp", "als", "fcpxml", "c4d", "ma", "mb", "max"}
HOLD = re.compile(r"\{(\w+)\}")
WORDS = ("year", "month", "day", "name", "ext")
BAD = re.compile(r'[\x00-\x1f<>:"|?*]')
FRESH_S = 30     # a file must have been left alone this long
AUTO_MAX = 100   # more new files than this at once and Automatic asks first
KEEP_LOG = 30
DAY = 86400
DEFAULTS = [
    {"id": "pictures", "name": "Pictures", "types": ["pictures"], "to": "Pictures\\{year}-{month}"},
    {"id": "videos", "name": "Videos", "types": ["videos"], "to": "Videos\\{year}-{month}"},
    {"id": "documents", "name": "Documents", "types": ["documents"], "to": "Documents"},
    {"id": "zips", "name": "Zips", "types": ["zips"], "to": "Zips"},
    {"id": "installers", "name": "Installers", "types": ["installers"], "to": "Installers"},
    {"id": "audio", "name": "Audio", "types": ["audio"], "to": "Audio"}]
BLANK = {"words": "", "min_mb": 0, "older": 0, "rename": "", "stay": False, "to": "", "types": []}

_LOCK = threading.RLock()
_JOB = {"running": False, "undo": False, "at": 0, "total": 0, "stop": False, "result": None}
_PLAN = {}
_NEW, _WAIT = {}, {}  # folder -> how many new files a rule covers; file -> (size, time, since when it is unchanged)


# ---------- settings ----------
def _set():
    s = store.get("tidy")
    s = s if isinstance(s, dict) else {}
    return {"mode": s.get("mode") if s.get("mode") in MODES else "suggest",
            "roots": [r for r in s.get("roots") or [] if isinstance(r, str) and os.path.isabs(r)], "told": float(s.get("told") or 0)}


def _put(**k):
    with _LOCK:
        store.put("tidy", {**_set(), **k})


def roots():
    d = str(junk.downloads())
    return [d] + [r for r in _set()["roots"] if tobin.norm(r) != tobin.norm(d)]


def _root(path):
    return next((r for r in roots() if tobin.norm(r) == tobin.norm(path)), None)


def set_mode(mode):
    if mode not in MODES:
        return "Pick off, suggest or automatic."
    with _LOCK:
        if _set()["mode"] == "off" and mode != "off":
            store.delete("tidy_seen")  # what came while it was off counts as already there
        _put(mode=mode)
        _NEW.clear(), _WAIT.clear()
    return ""


def _system(path):
    """Is this Windows', a program's, an app's data or Lanes' own?"""
    p = tobin.norm(path)
    parts, home = p.split("\\"), tobin.norm(Path.home())
    if len(parts) > 1 and parts[1] in tobin.TOP_SYSTEM or any(x == ".git" for x in parts):
        return True
    return any(tobin.inside(p, x) for x in (home + "\\appdata", tobin.norm(store.DB.parent), tobin.norm(Path(__file__).parent)))


def add_root(path):
    raw = str(path or "").strip()
    if not os.path.isabs(raw) or raw.startswith(("\\\\", "//")) or not os.path.isdir(raw):
        return "That folder isn't there."
    p = os.path.abspath(raw)
    n = tobin.norm(p)
    if len(n) < 3 or n == tobin.norm(Path.home()) or _system(p) or cleaner._never(p):
        return "Lanes won't tidy that folder. Pick one with your own files."
    if (Path(p) / ".git").exists() or junk._in_repo(p):
        return "That's a code project. Moving its files would break it."
    if _root(p):
        return "Lanes already tidies that folder."
    with _LOCK:
        _put(roots=_set()["roots"] + [p])
    return ""


def remove_root(path):
    with _LOCK:
        _put(roots=[r for r in _set()["roots"] if tobin.norm(r) != tobin.norm(path)])
        seen = store.get("tidy_seen") or {}
        if seen.pop(tobin.norm(path), None) is not None:
            store.put("tidy_seen", seen)
        _NEW.pop(tobin.norm(path), None)
    return ""


# ---------- rules ----------
def _types(v):
    raw = v if isinstance(v, list) else re.split(r"[\s,;]+", str(v or ""))
    return [t for t in dict.fromkeys(str(x).strip().lower().lstrip("*").lstrip(".") for x in raw) if t]


def _clean_rule(r):
    """A rule ready to keep, or a ValueError that says what is wrong with it."""
    if not isinstance(r, dict):
        raise ValueError("That isn't a rule.")
    try:
        out = {"id": str(r.get("id") or uuid.uuid4().hex[:8])[:20], "name": str(r.get("name") or "").strip()[:60],
               "types": _types(r.get("types"))[:60], "words": str(r.get("words") or "").strip()[:200],
               "min_mb": float(r.get("min_mb") or 0), "older": float(r.get("older") or 0), "stay": r.get("stay") is True,
               "to": str(r.get("to") or "").strip().strip('"').replace("/", "\\").rstrip("\\"), "rename": str(r.get("rename") or "").strip()[:120]}
    except (TypeError, ValueError):
        raise ValueError("Size and age need a number.") from None
    if not out["name"]:
        raise ValueError("Give the rule a name.")
    if not 0 <= out["min_mb"] < 1e7 or not 0 <= out["older"] <= 36500:
        raise ValueError("Size and age need a number.")
    bad = next((t for t in out["types"] if not re.fullmatch(r"[\w!~+-]{1,16}", t)), None)
    if bad:
        raise ValueError(f"“{bad}” isn't a file type. Use endings like pdf, or a kind like pictures.")
    if out["stay"]:
        return {**out, "to": "", "rename": ""}
    if not out["to"] and not out["rename"]:
        raise ValueError("Say where the files go, or how to rename them.")
    for text in (out["to"], out["rename"]):
        odd = next((w for w in HOLD.findall(text) if w not in WORDS), None)
        if odd or re.search(r"[{}]", HOLD.sub("", text)):
            raise ValueError("Use only {year}, {month}, {day}, {name} and {ext} in braces.")
    if BAD.search(HOLD.sub("", out["rename"])) or "\\" in out["rename"]:
        raise ValueError("A file name can't contain \\ / : * ? \" < > |")
    if out["to"]:
        drive, rest = os.path.splitdrive(out["to"])
        parts = rest.strip("\\").split("\\")
        if drive and not re.fullmatch(r"[A-Za-z]:", drive) or drive and not rest.startswith("\\") or not drive and rest.startswith("\\"):
            raise ValueError("Pick a folder on this PC's own drives.")
        if BAD.search(HOLD.sub("", rest)) or any(not p or p.rstrip(" .") != p or p.lstrip(" ") != p for p in parts) or len(out["to"]) > 200:
            raise ValueError("That folder name won't work in Windows.")
        if drive and (_system(HOLD.sub("x", out["to"])) or cleaner._never(out["to"])):
            raise ValueError("Pick a folder with your own files.")
    return out


def rules():
    have = store.get("tidy_rules")
    if not isinstance(have, list):
        return [{**BLANK, **r} for r in DEFAULTS]
    out = []
    for r in have[:100]:  # checked again each time: a settings backup can bring rules too
        try:
            out.append(_clean_rule(r))
        except ValueError:
            pass
    return out


def save_rule(rule):
    with _LOCK:
        try:
            r = _clean_rule(rule)
        except ValueError as e:
            return str(e)
        have = rules()
        i = next((k for k, x in enumerate(have) if x["id"] == r["id"]), None)
        if i is None:
            if len(have) >= 100:
                return "That's enough rules."
            have.insert(0, r)  # a new rule is usually the exception, so it is looked at first
        else:
            have[i] = r
        store.put("tidy_rules", have)
        _PLAN.clear()
    return ""


def remove_rule(i):
    with _LOCK:
        store.put("tidy_rules", [r for r in rules() if r["id"] != i])
        _PLAN.clear()


def raise_rule(i):
    """One step up: the first rule that fits a file decides."""
    with _LOCK:
        have = rules()
        k = next((k for k, r in enumerate(have) if r["id"] == i), 0)
        if k:
            have[k - 1], have[k] = have[k], have[k - 1]
            store.put("tidy_rules", have)
            _PLAN.clear()


def reset_rules():
    with _LOCK:
        store.delete("tidy_rules")
        _PLAN.clear()


def _fits(r, f, now):
    if r["types"] and not any(f["ext"] in KINDS[t] if t in KINDS else f["ext"] == t for t in r["types"]) \
            and not ("zips" in r["types"] and re.fullmatch(r"\d{3}|[rz]\d\d", f["ext"])):
        return False
    if r["words"]:
        n = f["name"].casefold()
        if not any(fnmatch.fnmatchcase(n, w) if "*" in w else w in n
                   for w in (x.strip().casefold() for x in r["words"].split(",")) if w):
            return False
    return f["size"] >= r["min_mb"] * 2 ** 20 and (not r["older"] or now - max(f["mtime"], f["birth"]) / 1e9 > r["older"] * DAY)


def _fill(text, f):
    try:
        d = datetime.datetime.fromtimestamp(f["mtime"] / 1e9)
    except (OSError, OverflowError, ValueError):
        d = datetime.datetime.now()
    v = {"year": f"{d.year:04}", "month": f"{d.month:02}", "day": f"{d.day:02}", "name": f["stem"], "ext": f["ext"] or "file"}
    return HOLD.sub(lambda m: v[m[1]], text)


# ---------- looking ----------
def _split(name):
    stem, dot, ext = name.rpartition(".")
    if not dot or not stem or len(ext) > 16 or " " in ext:
        return name, ""
    if stem.lower().endswith(".tar"):
        return stem[:-4], "tar." + ext  # .tar.gz stays whole
    return stem, ext


def _scan(root):
    """The loose files in one folder and the names of its folders. Raises OSError when the folder isn't there."""
    files, dirs = [], set()
    with os.scandir(root) as it:
        for e in it:
            try:
                st = e.stat(follow_symlinks=False)
                if e.is_dir(follow_symlinks=False) or e.is_junction():
                    dirs.add(e.name.lower())
                    continue
                stem, ext = _split(e.name)
                files.append({"name": e.name, "path": e.path, "stem": stem, "tail": ext, "ext": ext.lower().rpartition(".")[2], "size": st.st_size,
                              "mtime": st.st_mtime_ns, "birth": getattr(st, "st_birthtime_ns", st.st_ctime_ns),
                              "attrs": st.st_file_attributes, "link": e.is_symlink()})
            except OSError:
                continue
    return files, dirs


def _stays(f, names, dirs, dll, keep, now):
    """Why this file must stay whatever the rules say, or ""."""
    low, ext = f["name"].lower(), f["ext"]
    if f["attrs"] & (HIDDEN | SYSTEM) or f["link"] or ext in LINKS or low.startswith(("~$", ".")):
        return "Shortcuts, links and hidden files"
    if cleaner._never_name(f["name"]) or re.search(r"riot|valorant|vanguard|faceit|easyanticheat|battleye", low):
        return "Riot and other protected software"
    if ext in PART or not f["size"] or any(f"{low}.{p}" in names for p in PART):
        return "Unfinished or empty files"
    if 0 <= now - max(f["mtime"], f["birth"]) / 1e9 < FRESH_S:
        return "Just arrived"
    if f["attrs"] & CLOUD:
        return "Only online, not on this PC"
    if ext in ("htm", "html") and any(d.startswith(f["stem"].lower()) and re.fullmatch(r"[_\-. ]\w{1,14}", d[len(f["stem"]):]) for d in dirs):
        return "Saved web pages"
    if ext == "exe" and dll:
        return "Programs that sit next to their own files"
    if cleaner.is_kept(f["path"], keep):
        return "On your never-clean list"
    return ""


def _folder_part(text):
    """A folder name. filedl.clean strips a leading dot, which a folder may keep."""
    n = filedl.clean(text)
    raw = str(text or "").lstrip()
    return "." + n if raw.startswith(".") and not n.startswith(".") else n


def _where(r, f, root):
    """(folder, file name) a rule gives this file. ValueError says why it can't."""
    folder = root
    if r["to"]:
        parts = [_folder_part(_fill(p, f)) for p in os.path.splitdrive(r["to"])[1].strip("\\").split("\\")]
        drive = os.path.splitdrive(r["to"])[0]
        folder = os.path.join(drive + "\\" if drive else root, *parts)
    name = f["name"]
    if r["rename"]:
        ext = "." + f["tail"] if f["tail"] else ""
        stem = BAD.sub("", _fill(r["rename"], f)).strip(" .")[:150]
        if not stem:
            raise ValueError("The new name would be empty")
        name = filedl.clean(stem + ext)
    return folder, name


def _folder_ok(folder, root, others):
    """Why files can't go into this folder, or ""."""
    n = tobin.norm(folder)
    if n in others:
        return "The folder is one Lanes tidies too"
    if n != tobin.norm(root) and (_system(folder) or cleaner._never(folder)):
        return "Lanes doesn't put files in that folder"
    p = Path(folder)
    if not os.path.isdir(p.anchor):
        return "That drive isn't connected"
    for x in (p, *p.parents):
        if tobin.norm(x) == tobin.norm(root):
            break
        if os.path.isfile(x):
            return "A file has the folder's name"
        if tobin.inside(tobin.norm(x), tobin.norm(root)) and (os.path.islink(x) or os.path.isjunction(x)):
            return "The folder is a link to somewhere else"
    return ""


def _make(root, only=None):
    """Where every loose file would go. only: just these file names."""
    now, have, keep = time.time(), rules(), tobin.keep_list()
    files, dirs = _scan(root)
    names = {f["name"].lower() for f in files}
    dll = any(f["ext"] == "dll" for f in files)
    others = {tobin.norm(r) for r in roots()} - {tobin.norm(root)}
    named = {tobin.norm(i["to"]) for b in _log() for i in b["items"] if not i.get("back")}
    items, left, sides, taken, ok = [], {}, [], {}, {}

    def stay(why):
        left[why] = left.get(why, 0) + 1

    def add(f, folder, name, rule):
        d = tobin.norm(folder)
        if d not in ok:
            ok[d] = _folder_ok(folder, root, others)
            try:
                taken[d] = {x.lower() for x in os.listdir(folder)}
            except OSError:
                taken[d] = set()
        if ok[d]:
            return stay(ok[d])
        stem, ext = _split(name)
        ext, n, new = "." + ext if ext else "", 2, name
        while new.lower() in taken[d]:
            new, n = f"{stem} ({n}){ext}", n + 1
        taken[d].add(new.lower())
        items.append({"i": len(items), "name": f["name"], "to": os.path.join(folder, new), "folder": folder, "new": new, "rule": rule,
                      "size": f["size"], "mtime": f["mtime"], "birth": f["birth"]})
        return items[-1]

    placed = {}
    for f in sorted(files, key=lambda f: f["name"].lower()):
        if only is not None and f["name"] not in only:
            continue
        why = _stays(f, names, dirs, dll, keep, now)
        if why:
            stay(why)
            continue
        r = next((r for r in have if _fits(r, f, now)), None)
        if not r:
            sides.append(f) if f["ext"] in SIDE else stay("No rule for this kind")
            continue
        if r["stay"]:
            stay("A rule says to leave them")
            continue
        try:
            folder, name = _where(r, f, root)
        except ValueError as e:
            stay(str(e))
            continue
        if tobin.norm(folder) == tobin.norm(root) and (name == f["name"] or tobin.norm(f["path"]) in named):
            stay("Already named by a rule")
            continue
        got = add(f, folder, name, r["name"])
        if got:
            placed[f["stem"].lower()] = (f, got)
    for f in sides:  # subtitles and the like go with the file they belong to
        s = f["stem"].lower()
        main = placed.get(s) or placed.get(s.rpartition(".")[0])
        if main:
            add(f, main[1]["folder"], _split(main[1]["new"])[0] + f["name"][len(main[0]["stem"]):], main[1]["rule"])
        else:
            stay("No rule for this kind")
    return {"id": uuid.uuid4().hex[:12], "root": root, "items": items, "left": sorted(left.items(), key=lambda x: -x[1]),
            "projects": sum(f["ext"] in PROJECT for f in files)}


def plan(root, new=False, keep=True):
    """Look at one folder. Nothing is moved. keep: this is the list go() may move next."""
    r = _root(root)
    if not r:
        return {"error": "Lanes doesn't tidy that folder."}
    try:
        p = _make(r, {f["name"] for f in _fresh(r)} if new else None)
    except OSError:
        return {"error": "That folder isn't here right now."}
    if keep:
        with _LOCK:
            _PLAN.clear()
            _PLAN[p["id"]] = p
    return {**p, "items": [{"i": i["i"], "name": i["name"], "new": i["new"], "size": i["size"], "rule": i["rule"],
                            "folder": _short(i["folder"], r)} for i in p["items"]]}


def _short(folder, root):
    a, b = tobin.norm(folder), tobin.norm(root)
    if a == b:
        return "Stays here, new name"
    return folder[len(root.rstrip("\\")) + 1:] if tobin.inside(a, b) else folder


# ---------- moving ----------
_k = ctypes.WinDLL("kernel32", use_last_error=True)
_k.CreateFileW.restype = wintypes.HANDLE
_k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
_k.CloseHandle.argtypes = [wintypes.HANDLE]
_k.MoveFileExW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]


def _long(p):
    p = os.path.abspath(p)
    return p if p.startswith("\\\\") else "\\\\?\\" + p


def _open_now(path):
    """Is a program using this file? Asked without reading or changing it."""
    for access in (0x40000000 | 0x10000, 0x10000):  # write + delete finds running programs too; read-only files allow just delete
        h = _k.CreateFileW(_long(path), access, 0, None, 3, 0x02000000 | 0x00200000, None)
        if h != wintypes.HANDLE(-1).value:
            _k.CloseHandle(h)
            return False
        if ctypes.get_last_error() in (32, 33):
            return True
    return False


def _same(path, i, birth=True):
    try:
        st = os.lstat(_long(path))
    except OSError:
        return False
    return st.st_size == i["size"] and st.st_mtime_ns == i["mtime"] and (not birth or getattr(st, "st_birthtime_ns", st.st_ctime_ns) == i["birth"])


def _move(a, b):
    """Move one file. Windows itself refuses when b exists, and copies then removes a when b is on another drive."""
    if not _k.MoveFileExW(_long(a), _long(b), 0x2 | 0x8):
        raise ctypes.WinError(ctypes.get_last_error())


def _log():
    """What was moved, oldest first. A run that was cut off keeps the files that really moved."""
    out = [b for b in (store.get("tidy_log") or []) if isinstance(b, dict) and isinstance(b.get("items"), list)]
    for b in out:
        if b.get("open") and not _JOB["running"]:
            b["items"] = [i for i in b["items"] if os.path.lexists(i["to"]) and not os.path.lexists(i["from"])]
            b["open"] = False
    return [b for b in out if b["items"]]


def _write(b):
    with _LOCK:
        store.put("tidy_log", ([x for x in _log() if x["id"] != b["id"]] + ([b] if b["items"] else []))[-KEEP_LOG:])


def _told_downloads(pairs):
    import fetch
    try:
        fetch.moved(pairs)  # Lanes' own download list keeps finding its files
    except Exception:  # the files are where they should be; only that list's Show button is affected
        pass


def _run(p, items, auto):
    root, left, moved, made = p["root"], {}, [], []
    b = {"id": p["id"], "t": time.time(), "root": root, "auto": auto, "open": True, "made": made,
         "items": [{"from": os.path.join(root, i["name"]), "to": i["to"], "size": i["size"], "mtime": i["mtime"]} for i in items]}
    _write(b)  # before the first file moves, so even a power cut can be undone
    for n, (i, rec) in enumerate(zip(items, b["items"])):
        _JOB["at"] = n
        if _JOB["stop"]:
            break
        a, why = rec["from"], ""
        try:
            if not _same(a, i):
                why = "Changed or gone since the list was made"
            elif _open_now(a):
                why = "Open in a program"
            else:
                d, new = Path(i["folder"]), []
                while d != d.parent and not d.exists():
                    new.append(str(d))
                    d = d.parent
                why = _folder_ok(i["folder"], root, {tobin.norm(r) for r in roots()} - {tobin.norm(root)})
                if not why:
                    os.makedirs(i["folder"], exist_ok=True)
                    made += reversed(new)
                    _move(a, i["to"])
                    moved.append(rec)
        except OSError as e:
            why = "Open in a program" if e.winerror in (32, 33) else "A file with that name is there" if e.winerror in (80, 183) \
                else "The drive is full" if e.winerror in (39, 112) else "Windows didn't allow it"
        if why:
            left[why] = left.get(why, 0) + 1
    b.update(items=moved, open=False)
    _write(b)
    _told_downloads({r["from"]: r["to"] for r in moved})
    tidied = {tobin.norm(r) for r in roots()}
    _saw([r["to"] for r in moved if tobin.norm(os.path.dirname(r["to"])) in tidied])
    return {"undo": False, "moved": len(moved), "left": sorted(left.items(), key=lambda x: -x[1]), "stopped": _JOB["stop"], "id": b["id"]}


def _back(b, picked):
    """Put files back where they were."""
    left, back = {}, []
    for n, k in enumerate(reversed(picked)):
        _JOB["at"] = n
        if _JOB["stop"]:
            break
        i, why = b["items"][k], ""
        try:
            if not os.path.lexists(_long(i["to"])):
                why = "Moved or deleted since"
            elif not _same(i["to"], i, birth=False):
                why = "Changed since, so left where it is"
            elif os.path.lexists(_long(i["from"])):
                why = "Another file has its old name now"
            elif not os.path.isdir(os.path.dirname(i["from"])):
                why = "The old folder isn't here"
            elif _open_now(i["to"]):
                why = "Open in a program"
            else:
                _move(i["to"], i["from"])
                i["back"] = True
                back.append(i)
        except OSError:
            why = "Windows didn't allow it"
        if why:
            left[why] = left.get(why, 0) + 1
    for d in sorted(b.get("made") or [], key=len, reverse=True):
        try:
            os.rmdir(d)  # only folders Lanes made, and Windows refuses unless they are empty
        except OSError:
            pass
    _write(b)
    _told_downloads({i["to"]: i["from"] for i in back})
    _saw([i["from"] for i in back])  # put back by hand: Automatic leaves it there
    return {"undo": True, "moved": len(back), "left": sorted(left.items(), key=lambda x: -x[1]), "stopped": _JOB["stop"], "id": b["id"]}


def _begin(total, undo):
    with _LOCK:
        if _JOB["running"]:
            return False
        _JOB.update(running=True, undo=undo, at=0, total=total, stop=False, result=None)
        return True


def _work(fn, *a):
    try:
        _JOB["result"] = fn(*a)
    except Exception as e:
        _JOB["result"] = {"undo": _JOB["undo"], "moved": 0, "left": [], "stopped": False, "error": f"It stopped early: {e}"}
    finally:
        _JOB["running"] = False


def go(plan_id, skip=()):
    """Move the files of the last list, except the ones the user unticked."""
    p = _PLAN.get(str(plan_id))
    if not p:
        return "The list is out of date. Look again."
    skip = {int(x) for x in skip or ()}
    items = [i for i in p["items"] if i["i"] not in skip]
    if not items:
        return "Nothing is ticked."
    if not _begin(len(items), False):
        return "Lanes is still moving files."
    why = _launch(_run, p, items, False)
    if not why:
        _PLAN.clear()
    return why


def undo(batch, item=None):
    b = next((x for x in _log() if x["id"] == batch), None)
    if not b:
        return "That isn't in the list any more."
    picked = [k for k, i in enumerate(b["items"]) if not i.get("back") and (item is None or k == int(item))]
    if not picked:
        return "Those files are already back."
    if not _begin(len(picked), True):
        return "Lanes is still moving files."
    return _launch(_back, b, picked)


def _launch(*args):
    try:
        threading.Thread(target=_work, args=args, daemon=True).start()
    except (RuntimeError, OSError):
        _JOB["running"] = False
        return "Tidying couldn't start. Try again."
    return ""


def stop():
    _JOB["stop"] = True


# ---------- new files ----------
def _saw(paths):
    """These files are not new, whatever a later look finds."""
    with _LOCK:
        seen = store.get("tidy_seen") or {}
        for p in paths:
            have = seen.get(tobin.norm(os.path.dirname(p)))
            if have is not None:
                try:
                    st = os.lstat(p)
                    have[os.path.basename(p)] = [getattr(st, "st_birthtime_ns", st.st_ctime_ns), st.st_mtime_ns]
                except OSError:
                    pass
        if paths:
            store.put("tidy_seen", seen)


def _fresh(root):
    """Files that came after Lanes first saw this folder. The first look only remembers what is there."""
    files, key = _scan(root)[0], tobin.norm(root)
    with _LOCK:
        seen = store.get("tidy_seen") or {}
        have = seen.get(key)
        if have is None:
            seen[key] = {f["name"]: [f["birth"], f["mtime"]] for f in files}
            store.put("tidy_seen", seen)
            return []
    born = {v[0] for v in have.values()}  # a renamed file keeps the time it was made
    return [f for f in files if f["birth"] not in born and have.get(f["name"], [0, 0])[1] != f["mtime"]]


def dismiss(root):
    r = _root(root)
    if r:
        try:
            _saw([f["path"] for f in _fresh(r)])
        except OSError:
            pass
        _NEW.pop(tobin.norm(r), None)


def tick(game=False):
    """One look for new files. Returns a line for the tray, or ""."""
    s = _set()
    if s["mode"] == "off" or game or _JOB["running"]:
        return ""
    done, now = [], time.monotonic()
    for root in roots():
        key = tobin.norm(root)
        try:
            new = _fresh(root)
            ready = set()
            for f in new:
                was = _WAIT.get(f["path"])
                if not was or was[:2] != (f["size"], f["mtime"]):
                    _WAIT[f["path"]] = was = (f["size"], f["mtime"], now)
                if now - was[2] >= FRESH_S:
                    ready.add(f["name"])
            p = _make(root, ready) if ready else None
        except OSError:
            continue  # the drive is away: nothing is forgotten
        items = p["items"] if p else []
        _NEW[key] = len(items)
        if s["mode"] != "auto" or len(items) > AUTO_MAX:
            continue
        items = [i for i in items if not _open_now(os.path.join(root, i["name"]))]
        if items and _begin(len(items), False):
            _work(_run, p, items, True)
            r = _JOB["result"]
            _JOB["result"] = None  # nobody pressed anything: the tray line says it
            if r["moved"]:
                done.append((r["moved"], os.path.basename(root)))
                _NEW[key] = max(0, _NEW[key] - r["moved"])
    if len(_WAIT) > 5000:
        _WAIT.clear()
    if done:
        n = sum(x[0] for x in done)
        return f"Tidied {n} new file{'s' * (n > 1)} in {done[0][1]}. Undo is in the Downloads tab."
    n = sum(_NEW.values())
    if n and time.time() - s["told"] > DAY:
        _put(told=time.time())
        return f"{n} new file{'s' * (n > 1)} can be tidied. See the Downloads tab."
    return ""


# ---------- for the page ----------
def state():
    out = []
    for r in roots():
        try:
            n, here = sum(1 for _ in _scan(r)[0]), True
        except OSError:
            n, here = 0, False
        out.append({"path": r, "name": os.path.basename(r) or r, "here": here, "loose": n, "new": _NEW.get(tobin.norm(r), 0)})
    log = [{"id": b["id"], "t": b["t"], "folder": os.path.basename(b["root"]), "auto": bool(b.get("auto")), "count": len(b["items"]),
            "left": sum(not i.get("back") for i in b["items"])} for b in reversed(_log()) if not b.get("open")]
    return {"mode": _set()["mode"], "roots": out, "rules": [{**r, "cloud": _in_cloud(r["to"])} for r in rules()], "kinds": list(KINDS),
            "log": log, "job": dict(_JOB)}


def _in_cloud(folder):
    n = tobin.norm(folder) if os.path.isabs(folder) else ""
    return bool(n) and any(tobin.inside(n, tobin.norm(os.environ[k])) for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial") if os.environ.get(k))


def batch(i):
    b = next((x for x in _log() if x["id"] == i), None)
    return [{"i": k, "name": os.path.basename(x["from"]), "to": _short(os.path.dirname(x["to"]), b["root"]), "new": os.path.basename(x["to"]),
             "back": bool(x.get("back"))} for k, x in enumerate(b["items"])] if b else []
