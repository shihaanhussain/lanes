"""Files: look through folders, preview, tag, copy, move, rename and recycle.

Lanes never overwrites here: a name that is taken gets a number, or the file is skipped. Nothing is deleted for good:
what goes, goes to the Recycle Bin (tobin.py, with the same list of things that must stay). Copying and moving are done
by Windows' own calls, so dates, notes about where a file came from, and other hidden parts stay with it. The last move
or rename can be undone. Links inside a folder are left out and counted. File Explorer stays as it is."""
import base64, ctypes, io, os, string, threading, time
from collections import deque
from ctypes import wintypes as w

import cleaner, finder, store, tobin
from cleaner import REPARSE
from tidy import _long

MOST = 3000          # rows shown for one folder
FIND_S = 4           # looking through a folder by name takes at most this long
HIDDEN, SYSTEM = 0x2, 0x4
KIND = {e: k for k, v in finder.TYPES.items() for e in v}
COLOURS = ("amber", "green", "blue", "red", "purple", "grey")
TAGS = [{"name": "To do", "colour": "amber"}, {"name": "Important", "colour": "red"}, {"name": "Done", "colour": "green"}]
BAD = set('<>:"/\\|?*') | {chr(i) for i in range(32)}
_LOCK = threading.Lock()
_JOB = {"running": False, "what": "", "done": 0, "total": 0, "files": 0, "name": "", "stop": False, "error": "", "errors": [], "completed": 0, "unattempted": 0, "said": "", "id": 0}
_UNDO = []           # [(now at, was at)] of the last move or rename
_THUMBS = {}

_k = ctypes.WinDLL("kernel32", use_last_error=True)
_PROGRESS = ctypes.WINFUNCTYPE(w.DWORD, w.LARGE_INTEGER, w.LARGE_INTEGER, w.LARGE_INTEGER, w.LARGE_INTEGER, w.DWORD, w.DWORD, w.HANDLE, w.HANDLE, w.LPVOID)
_k.CopyFileExW.argtypes = [w.LPCWSTR, w.LPCWSTR, _PROGRESS, w.LPVOID, w.LPVOID, w.DWORD]
_k.MoveFileWithProgressW.argtypes = [w.LPCWSTR, w.LPCWSTR, _PROGRESS, w.LPVOID, w.DWORD]


# ---------- looking ----------
def places():
    """The standard folders, the drives and the tags, for the first column."""
    known = [("Desktop", "3accbfb42cdb4c42b0297fe99a87c641"), ("Documents", "d09ad3fd8f23af46adb46c85480369c7"), ("Downloads", "90e24d373f126545916439c4925e467b"),
             ("Pictures", "3081e2331e4e7646835a98395c3bc3bb"), ("Music", "71d5d84b196dd348be973f420abfb4ba"), ("Videos", "1d9b9818b599455b841cab7c74e4ddfc")]
    out = []
    for name, guid in known:
        p = finder._known(guid, name)
        if os.path.isdir(p):
            out.append({"name": name, "path": p})
    drives, bits = [], _k.GetLogicalDrives()
    for i, letter in enumerate(string.ascii_uppercase):
        root = f"{letter}:\\"
        if not bits >> i & 1:
            continue
        kind = _k.GetDriveTypeW(root)
        if kind not in (2, 3):  # memory sticks and drives; a network drive that is away would hold everything up
            continue
        free, total = ctypes.c_ulonglong(), ctypes.c_ulonglong()
        if _k.GetDiskFreeSpaceExW(root, ctypes.byref(free), ctypes.byref(total), None):
            drives.append({"name": f"{letter}:", "path": root, "free": free.value, "total": total.value, "stick": kind == 2})
    return {"folders": out, "drives": drives, "tags": tags(), "home": out[0]["path"] if out else (drives[0]["path"] if drives else "")}


def _allowed(path):
    """Why Lanes doesn't look here, or ""."""
    raw = str(path or "")
    if not os.path.isabs(raw) or raw.startswith(("\\\\", "//")) or ".." in raw.replace("/", "\\").split("\\"):
        return "Lanes shows folders on this PC's own drives."
    if cleaner._never(raw) or cleaner._never(os.path.realpath(raw)):
        return "Lanes doesn't look inside Riot's folders."
    return ""


def _row(e, st, marks):
    folder = e.is_dir()
    name = e.name
    ext = "" if folder else name.rpartition(".")[2].lower() if "." in name else ""
    return {"name": name, "path": e.path, "dir": folder, "ext": ext, "kind": "folder" if folder else KIND.get(ext, "file"), "size": 0 if folder else st.st_size, "mtime": st.st_mtime,
            "cloud": bool(st.st_file_attributes & finder.CLOUD), "tags": marks.get(tobin.norm(e.path), [])}


def look(path):
    """What is in a folder: folders first, then files, by name. Hidden and system files stay hidden."""
    why = _allowed(path)
    if why:
        return {"path": str(path), "items": [], "error": why}
    path = os.path.abspath(str(path))
    marks, rows, more = _marks(), [], False
    try:
        with os.scandir(path) as it:
            for e in it:
                try:
                    st = e.stat(follow_symlinks=False)
                    if st.st_file_attributes & (HIDDEN | SYSTEM) or cleaner._never_name(e.name):
                        continue
                    if len(rows) >= MOST:
                        more = True
                        break
                    rows.append(_row(e, st, marks))
                except OSError:
                    continue
    except PermissionError:
        return {"path": path, "items": [], "error": "Windows doesn't let this account open that folder."}
    except OSError:
        return {"path": path, "items": [], "error": "That folder isn't there any more."}
    return {"path": path, "name": os.path.basename(path) or path[:2], "items": sorted(rows, key=_order), "more": more, "error": ""}


def _order(r):
    return not r["dir"], [int(t) if t.isascii() and t.isdecimal() else t for t in _split(r["name"].casefold())]


def _split(s):
    """Numbers inside names count as numbers: "10" after "9". Even places are always text, odd ones always digits."""
    out, digits = [""], False
    for c in s:
        d = c.isascii() and c.isdigit()
        if d != digits:
            out.append("")
            digits = d
        out[-1] += c
    return out


def find(path, q):
    """Files under a folder by name, and by the words inside them where Search has read them."""
    q = str(q or "").strip()[:200]
    if _allowed(path) or not q:
        return {"items": [], "more": False}
    root, marks, words = os.path.abspath(str(path)), _marks(), q.casefold().split()
    end, rows, seen, todo, late = time.monotonic() + FIND_S, [], set(), deque([root]), False
    while todo and len(rows) < 200 and not late:
        if time.monotonic() > end:
            late = True
            break
        try:
            with os.scandir(todo.popleft()) as it:
                for e in it:
                    # One flat directory can exceed both limits on its own.
                    if len(rows) >= 200 or time.monotonic() > end:
                        late = True
                        break
                    try:
                        st = e.stat(follow_symlinks=False)
                        if st.st_file_attributes & (HIDDEN | SYSTEM) or cleaner._never_name(e.name):
                            continue
                        if e.is_dir(follow_symlinks=False) and not e.is_junction() and e.name.lower() not in finder.SKIP_DIRS:
                            todo.append(e.path)
                        if all(x in e.name.casefold() for x in words):
                            rows.append({**_row(e, st, marks), "snippet": ""})
                            seen.add(tobin.norm(e.path))
                    except OSError:
                        continue
        except OSError:
            continue
    if late or len(rows) >= 200 or time.monotonic() > end:
        return {"items": rows, "more": True}
    base = tobin.norm(root)
    for i in finder.search(q, 300)["items"]:
        if len(rows) >= 200 or time.monotonic() > end:
            late = True
            break
        n = tobin.norm(i["path"])
        if n not in seen and tobin.inside(n, base) and os.path.isfile(i["path"]):
            rows.append({"name": i["name"], "path": i["path"], "dir": False, "ext": i["ext"], "kind": KIND.get(i["ext"], "file"), "size": i["size"], "mtime": i["mtime"],
                         "cloud": False, "tags": marks.get(n, []), "snippet": i["snippet"]})
    return {"items": rows[:200], "more": late or bool(todo) or len(rows) > 200}


# ---------- preview ----------
class _GUID(ctypes.Structure):
    _fields_ = [("a", w.DWORD), ("b", w.WORD), ("c", w.WORD), ("d", ctypes.c_ubyte * 8)]


class _BITMAP(ctypes.Structure):
    _fields_ = [("type", w.LONG), ("w", w.LONG), ("h", w.LONG), ("stride", w.LONG), ("planes", w.WORD), ("bits", w.WORD), ("data", ctypes.c_void_p)]


class _INFO(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("w", w.LONG), ("h", w.LONG), ("planes", w.WORD), ("bits", w.WORD), ("comp", w.DWORD), ("img", w.DWORD), ("x", w.LONG), ("y", w.LONG), ("used", w.DWORD), ("imp", w.DWORD)]


def _call(o, n, types, *a):
    table = ctypes.cast(ctypes.cast(o, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[n])(o, *a)


def _windows_picture(path, side):
    """The small picture Windows itself shows for a file (photos, films, PDFs, covers), as a Pillow image, or None."""
    from PIL import Image
    ole, shell, gdi, user = ctypes.windll.ole32, ctypes.windll.shell32, ctypes.WinDLL("gdi32"), ctypes.WinDLL("user32")
    P = ctypes.c_void_p
    com = ole.CoInitializeEx(None, 2)
    o, bmp = P(), w.HBITMAP()
    try:
        iid = _GUID()
        ole.CLSIDFromString("{bcc18b79-ba16-442f-80c4-8a59c30c463b}", ctypes.byref(iid))  # IShellItemImageFactory
        shell.SHCreateItemFromParsingName.argtypes = [w.LPCWSTR, P, P, P]
        if shell.SHCreateItemFromParsingName(path, None, ctypes.byref(iid), ctypes.byref(o)) or not o:
            return None
        if _call(o, 3, (w.SIZE, ctypes.c_int, P), w.SIZE(side, side), 0x8 | 0x1, ctypes.byref(bmp)) or not bmp:  # a real picture only, never an icon
            return None
        b = _BITMAP()
        gdi.GetObjectW.argtypes = [w.HANDLE, ctypes.c_int, P]
        gdi.GetObjectW(bmp, ctypes.sizeof(b), ctypes.byref(b))
        if not 0 < b.w <= 4096 or not 0 < b.h <= 4096:
            return None
        i = _INFO(ctypes.sizeof(_INFO), b.w, -b.h, 1, 32)
        buf = ctypes.create_string_buffer(b.w * b.h * 4)
        user.GetDC.restype, user.GetDC.argtypes, user.ReleaseDC.argtypes = w.HDC, [w.HWND], [w.HWND, w.HDC]
        gdi.GetDIBits.argtypes = [w.HDC, w.HBITMAP, w.UINT, w.UINT, P, P, w.UINT]
        dc = user.GetDC(None)
        try:
            if not gdi.GetDIBits(dc, bmp, 0, b.h, buf, ctypes.byref(i), 0):
                return None
        finally:
            user.ReleaseDC(None, dc)
        im = Image.frombuffer("RGBA", (b.w, b.h), buf, "raw", "BGRA", 0, 1)
        return im.convert("RGB") if im.getextrema()[3][1] == 0 else im  # some pictures come without a see-through layer
    except (OSError, ValueError):
        return None
    finally:
        if bmp:
            gdi.DeleteObject.argtypes = [w.HANDLE]
            gdi.DeleteObject(bmp)
        if o:
            _call(o, 2, ())
        if com >= 0:
            ole.CoUninitialize()


def picture(path, side=96):
    """A small picture of a file as a data address, or "". A file that is only in the cloud isn't downloaded for it."""
    side = 96 if int(side) <= 96 else 640
    try:
        st = os.stat(str(path))
    except OSError:
        return ""
    if _allowed(path) or st.st_file_attributes & finder.CLOUD or os.path.isdir(str(path)):
        return ""
    key = (tobin.norm(path), st.st_mtime_ns, st.st_size, side)
    if key not in _THUMBS:
        im = _windows_picture(os.path.abspath(str(path)), side)
        out = io.BytesIO()
        if im:
            im.save(out, "WEBP", quality=82, method=2)
        if len(_THUMBS) > 600:
            _THUMBS.clear()
        _THUMBS[key] = "data:image/webp;base64," + base64.b64encode(out.getvalue()).decode() if im else ""
    return _THUMBS[key]


def preview(path):
    """What the last column shows: {name, kind, size, mtime, w, h, picture, text, count, tags, error}."""
    path = os.path.abspath(str(path or ""))
    if why := _allowed(path):
        return {"error": why}
    try:
        st = os.stat(path)
    except OSError:
        return {"error": "That isn't there any more."}
    name = os.path.basename(path) or path[:2]
    folder = os.path.isdir(path)
    ext = "" if folder else name.rpartition(".")[2].lower() if "." in name else ""
    r = {"path": path, "name": name, "dir": folder, "ext": ext, "kind": "folder" if folder else KIND.get(ext, "file"), "size": 0 if folder else st.st_size, "mtime": st.st_mtime,
         "cloud": bool(st.st_file_attributes & finder.CLOUD), "tags": _marks().get(tobin.norm(path), []), "w": 0, "h": 0, "picture": "", "text": "", "count": None, "error": ""}
    if folder:
        r["count"] = len(look(path)["items"])
        return r
    if r["cloud"]:
        return r
    if r["kind"] == "image":
        from PIL import Image
        try:
            with Image.open(path) as im:
                turned = im.getexif().get(0x0112) in (5, 6, 7, 8)
                r["w"], r["h"] = im.size[::-1] if turned else im.size
        except Exception:  # not one Pillow knows, or damaged: Windows may still have a picture of it
            pass
    if ext in finder.PLAIN and ext != "svg" and not finder.SECRET_NAME.search(name) and not finder.KEY_NAME.match(name):
        try:
            with open(path, "rb") as f:
                b = f.read(6000)
            t = b.decode("utf-16", "replace") if b[:2] in (b"\xff\xfe", b"\xfe\xff") else "" if b"\0" in b else b.decode("utf-8-sig", "replace")
            r["text"] = t[:2400]
        except OSError:
            pass
    else:
        r["picture"] = picture(path, 640)
    return r


def open_path(path):
    """"" when opened, else why not. Programs and scripts are shown in their folder instead of run."""
    if why := _allowed(path):
        return why
    path = os.path.abspath(str(path))
    if not os.path.exists(path):
        return "That isn't there any more."
    if os.path.isfile(path) and finder.runs(path):
        show(path)
        return "That one would run if opened, so Lanes shows it in its folder."
    try:
        os.startfile(path)
        return ""
    except OSError:
        return "Windows has no app set to open that file."


def show(path):
    """Show a file in File Explorer, or open the folder there."""
    import subprocess
    if _allowed(path) or not os.path.exists(str(path)):
        return False
    subprocess.Popen(f'explorer.exe /select,"{os.path.abspath(str(path))}"')
    return True


# ---------- tags ----------
def tags():
    t = store.get("file_tag_names")
    return t if isinstance(t, list) else [dict(x) for x in TAGS]


def _tagged():
    t = store.get("file_tags")
    return t if isinstance(t, dict) else {}


def _marks():
    return {n: v["tags"] for n, v in _tagged().items() if isinstance(v, dict)}


def tag(paths, name, on):
    """Put a tag on files or folders, or take it off. "" when done, else why not."""
    name = str(name)
    if not any(t["name"] == name for t in tags()):
        return "That tag isn't there any more."
    with _LOCK:
        have = _tagged()
        for p in list(paths)[:MOST]:
            if _allowed(p) or not os.path.exists(str(p)):
                continue
            n = tobin.norm(p)
            mine = [x for x in have.get(n, {}).get("tags", []) if x != name] + ([name] if on else [])
            if mine:
                have[n] = {"path": os.path.abspath(str(p)), "tags": mine}
            else:
                have.pop(n, None)
        store.put("file_tags", have)
    return ""


def tag_edit(old, name="", colour=""):
    """Make a tag (old=""), change one, or take one away (name=""). "" when done, else why not."""
    old, name, have = str(old or ""), " ".join(str(name or "").split())[:24], tags()
    if name and colour not in COLOURS:
        return "Pick a colour."
    if name and any(t["name"].casefold() == name.casefold() and t["name"] != old for t in have):
        return "There is a tag with that name already."
    if not old:
        if not name:
            return "Type a name."
        if len(have) >= 12:
            return "Twelve tags is the most. Remove one first."
        have.append({"name": name, "colour": colour})
    else:
        have = [{"name": name, "colour": colour} if t["name"] == old else t for t in have if name or t["name"] != old]
        with _LOCK:
            on = _tagged()
            for n in list(on):
                on[n]["tags"] = [name if x == old else x for x in on[n]["tags"] if name or x != old]
                if not on[n]["tags"]:
                    del on[n]
            store.put("file_tags", on)
    store.put("file_tag_names", have)
    return ""


def with_tag(name):
    """Everything with a tag that is there now. A file on an unplugged drive keeps its tag."""
    marks, rows = _marks(), []
    for v in _tagged().values():
        if name in v.get("tags", []) and not _allowed(v["path"]):
            try:
                with os.scandir(os.path.dirname(v["path"])) as it:
                    e = next((e for e in it if tobin.norm(e.path) == tobin.norm(v["path"])), None)
                    if e:
                        rows.append(_row(e, e.stat(follow_symlinks=False), marks))
            except OSError:
                continue
    return {"path": "", "name": name, "items": sorted(rows, key=_order), "more": False, "error": ""}


def _follow_tags(a, b):
    """A tag goes along when Lanes moves or renames something, and everything inside it."""
    with _LOCK:
        have, x, y = _tagged(), tobin.norm(a), tobin.norm(b)
        hit = [n for n in have if tobin.inside(n, x)]
        for n in hit:
            v = have.pop(n)
            have[y + n[len(x):]] = {"path": os.path.abspath(b) + v["path"][len(os.path.abspath(a)):], "tags": v["tags"]}
        if hit:
            store.put("file_tags", have)


# ---------- changing ----------
def _name_ok(name):
    if not name or name in (".", "..") or len(name) > 240:
        return "Type a name."
    if set(name) & BAD:
        return 'A name can\'t have any of these: \\ / : * ? " < > |'
    if name[-1] in ". ":
        return "A name can't end with a dot or a space."
    if os.path.isreserved(name):
        return "Windows keeps that name for itself."
    return ""


def _into(folder, *, extended=False):
    """Why nothing may be put into this folder, or ""."""
    if why := _allowed(folder):
        return why
    p = os.path.abspath(str(folder))
    if not os.path.isdir(_long(p) if extended else p):
        return "That folder isn't there any more."
    for n in {tobin.norm(p), tobin.norm(os.path.realpath(p))}:
        first = n.split("\\")[1] if n.count("\\") else ""
        if first in tobin.TOP_SYSTEM or tobin.inside(n, tobin.norm(cleaner.WIN)) or any(tobin.inside(n, tobin.norm(os.path.join(os.path.expanduser("~"), t))) for t in tobin.APP_TREES):
            return "That folder belongs to Windows or to installed programs."
    return ""


def free_name(folder, name, folder_like=False):
    """The name itself, or "name (2)" and so on when it is taken."""
    stem, dot, ext = name.rpartition(".") if "." in name[1:] and not folder_like else (name, "", "")
    if os.path.lexists(_long(os.path.join(folder, name))):
        for n in range(2, 10000):
            new = f"{stem} ({n}){dot}{ext}"
            if not os.path.lexists(_long(os.path.join(folder, new))):
                return new
    return name


def new_folder(folder, name):
    name = str(name or "").strip()
    why = _name_ok(name) or _into(folder)
    if why:
        return {"error": why}
    p = os.path.join(os.path.abspath(str(folder)), name)
    try:
        os.mkdir(_long(p))
        return {"path": p, "error": ""}
    except FileExistsError:
        return {"error": "There is something with that name already."}
    except OSError:
        return {"error": "Windows didn't let Lanes make a folder there."}


def rename(path, name):
    name = str(name or "").strip()
    if why := _name_ok(name) or _allowed(path) or tobin.refuse(path):
        return {"error": why}
    path = os.path.abspath(str(path))
    new = os.path.join(os.path.dirname(path), name)
    if new == path:
        return {"path": path, "error": ""}
    if os.path.lexists(_long(new)) and tobin.norm(new) != tobin.norm(path):  # only the capitals may differ
        return {"error": "There is something with that name already."}
    if _JOB["running"]:
        return {"error": "Wait until the copying is done."}
    try:
        os.rename(_long(path), _long(new))
    except OSError as e:
        return {"error": _said(e)}
    _follow_tags(path, new)
    _UNDO[:] = [(new, path)]
    return {"path": new, "error": ""}


def _said(e):
    n = getattr(e, "winerror", 0)
    return ("A program is still using it." if n in (32, 33) else "There isn't enough room on that drive." if n in (39, 112) else "Windows didn't allow it." if n in (5, 1314)
            else "There is something with that name already." if n in (80, 183) else "It isn't there any more." if n in (2, 3) else "That drive can't hold a file this big." if n == 223 else "Windows didn't do it.")


def recycle(paths):
    """Move things to the Recycle Bin: {"done": n, "errors": [[name, why]]}."""
    done, errors = 0, []
    for p in list(paths)[:MOST]:
        why = _allowed(p) or tobin.move(p)
        if why:
            errors.append([os.path.basename(str(p)), why])
        else:
            done += 1
    return {"done": done, "errors": errors}


def clashes(paths, folder):
    """How many of these have a name that is taken in that folder."""
    return sum(os.path.lexists(_long(os.path.join(str(folder), os.path.basename(str(p).rstrip("\\"))))) for p in list(paths)[:MOST])


def put(paths, folder, move, taken="both"):
    """Start copying or moving into a folder. taken: "both" keeps both under a new name, "skip" leaves that one. "" when it
    started, else why not."""
    if why := _into(folder):
        return why
    if taken not in ("both", "skip"):
        return "Pick what to do with names that are taken."
    folder, todo, seen = os.path.abspath(str(folder)), [], set()
    for p in list(paths)[:MOST]:
        if why := _allowed(p) or (tobin.refuse(p) if move else ""):
            return f"{os.path.basename(str(p))}: {why}"
        p = os.path.abspath(str(p))
        n = tobin.norm(p)
        if not os.path.exists(p):
            return f"{os.path.basename(p)}: It isn't there any more."
        if len(n) < 3:
            return "That's a whole drive."
        if os.lstat(p).st_file_attributes & REPARSE and (os.path.islink(p) or os.path.isjunction(p)):
            return f"{os.path.basename(p)}: It's a link to somewhere else, so Lanes leaves it."
        if tobin.inside(tobin.norm(folder), n):
            return "A folder can't go inside itself."
        if n in seen or move and tobin.norm(os.path.dirname(p)) == tobin.norm(folder):
            continue
        seen.add(n)
        todo.append(p)
    if not todo:
        return "It's in that folder already."
    with _LOCK:
        if _JOB["running"]:
            return "Lanes is still copying. Wait until that's done."
        _JOB.update(running=True, what="Moving" if move else "Copying", done=0, total=0, files=0, name="", stop=False, error="", errors=[], completed=0, unattempted=0, said="", id=_JOB["id"] + 1)
    try:
        threading.Thread(target=_work, args=(todo, folder, bool(move), taken), daemon=True, name="files").start()
    except (RuntimeError, OSError):
        _JOB["running"] = False
        return "The file job couldn't start. Try again."
    return ""


class _Stopped(Exception):
    pass


def _tree(p):
    """(folders, files with sizes, links left out) of one thing, parents first."""
    if not os.path.isdir(p):
        return [], [(p, os.path.getsize(_long(p)))], 0
    dirs, files, links, todo = [p], [], 0, [p]
    while todo:
        if _JOB["stop"]:
            raise _Stopped
        with os.scandir(_long(todo.pop())) as it:
            for e in it:
                if _JOB["stop"]:
                    raise _Stopped
                real = e.path[4:] if e.path.startswith("\\\\?\\") else e.path
                if e.is_symlink() or e.is_junction():
                    links += 1
                elif e.is_dir(follow_symlinks=False):
                    dirs.append(real)
                    todo.append(real)
                else:
                    files.append((real, e.stat(follow_symlinks=False).st_size))
    return dirs, files, links


def _step(base):
    def on(total, moved, *_):
        _JOB["done"] = base + moved
        return 1 if _JOB["stop"] else 0  # 1: Windows stops and takes its half-made copy away
    return _PROGRESS(on)


def _one(a, b, size, move):
    """One file, by Windows. It refuses when b is there."""
    base, tell = _JOB["done"], None
    _JOB["name"] = os.path.basename(a)
    tell = _step(base)
    ok = _k.MoveFileWithProgressW(_long(a), _long(b), tell, None, 0x2 | 0x8) if move else _k.CopyFileExW(_long(a), _long(b), tell, None, None, 0x1)
    if not ok:
        e = ctypes.get_last_error()
        if e == 1235:
            raise _Stopped
        raise ctypes.WinError(e)
    _JOB["done"] = base + size
    _JOB["files"] += 1


def _work(todo, folder, move, taken):
    undo, links, skipped, bad = [], 0, 0, []
    attempted = completed = 0  # top-level selections, independent of nested file progress
    try:
        plan = []
        for p in todo:
            if _JOB["stop"]:
                raise _Stopped
            name, isdir = os.path.basename(p), os.path.isdir(p)
            same = os.path.splitdrive(p)[0].lower() == os.path.splitdrive(folder)[0].lower()
            if move and same:
                plan.append((p, name, isdir, None))
                continue
            dirs, files, n = _tree(p)
            links += n
            _JOB["total"] += sum(s for _, s in files)
            plan.append((p, name, isdir, (dirs, files, n)))
        free = ctypes.c_ulonglong()
        if _k.GetDiskFreeSpaceExW(folder, ctypes.byref(free), None, None) and _JOB["total"] > free.value:
            raise OSError(0, "", None, 112)
        for p, name, isdir, tree in plan:
            if _JOB["stop"]:
                raise _Stopped
            attempted += 1
            if os.path.lexists(_long(os.path.join(folder, name))) and taken == "skip":
                skipped += 1
                _JOB["done"] += sum(s for _, s in tree[1]) if tree else 0
                continue
            to = os.path.join(folder, free_name(folder, name, isdir))
            try:
                if tree is None:  # on one drive a whole folder moves at once
                    os.rename(_long(p), _long(to))
                    _JOB["files"] += 1
                    undo.append((to, p))
                    completed += 1
                    _follow_tags(p, to)
                    continue
                dirs, files, n = tree
                if not isdir:
                    _one(p, to, files[0][1], move)
                else:
                    for d in dirs:
                        if _JOB["stop"]:
                            raise _Stopped
                        os.mkdir(_long(to + d[len(p):]))
                    for f, size in files:
                        if _JOB["stop"]:
                            raise _Stopped
                        _one(f, to + f[len(p):], size, move)
                    if move:
                        for d in reversed(sorted(dirs, key=len)):
                            try:
                                os.rmdir(_long(d))  # only ever an empty folder; one that still holds a link stays
                            except OSError:
                                pass
                completed += 1
                if move:
                    undo.append((to, p))
                    _follow_tags(p, to)
            except OSError as e:
                split = move and tree and isdir and os.path.lexists(_long(to))
                bad.append((name, _said(e) + (" Part of it moved; the rest is still where it was." if split else "")))
                if getattr(e, "winerror", 0) in (39, 112):
                    break
    except _Stopped:
        _JOB["said"] = "Stopped. What was finished stays where it is."
    except OSError as e:
        bad.append(("", _said(e)))
    except Exception:
        bad.append(("", "Lanes couldn't finish that."))
    if undo:
        _UNDO[:] = undo
    unattempted = len(todo) - attempted
    notes = [_JOB["said"]]
    if completed:
        notes.append(f"{'Moved' if move else 'Copied'} {completed} item{'s' if completed != 1 else ''}.")
    if skipped:
        notes.append(f"{skipped} left where a name was taken.")
    if links:
        notes.append(f"{links} link{'s' if links != 1 else ''} left out.")
    if unattempted:
        notes.append(f"{unattempted} not started.")
    # Keep the status line short. The job API retains every failure for details.
    summary = " ".join(f"{a}: {b}" if a else b for a, b in bad[:3])
    if len(bad) > 3:
        summary += f" And {len(bad) - 3} more."
    _JOB.update(error=summary, errors=bad, completed=completed, unattempted=unattempted,
                said=" ".join(filter(None, notes)), running=False)


def job():
    return {k: v for k, v in _JOB.items() if k != "stop"} | {"undo": len(_UNDO)}


def stop():
    _JOB["stop"] = True


def undo():
    """Put the last move or rename back where it was. "" when done, else why not."""
    if _JOB["running"]:
        return "Wait until the copying is done."
    if not _UNDO:
        return "There is nothing to undo."
    left, why = [], ""
    for now, was in reversed(_UNDO):
        try:
            if os.path.lexists(_long(was)) and tobin.norm(was) != tobin.norm(now):
                raise OSError(0, "", None, 183)
            if not os.path.isdir(os.path.dirname(was)):
                raise OSError(0, "", None, 3)
            if os.path.splitdrive(was)[0].lower() != os.path.splitdrive(now)[0].lower() and os.path.isdir(now):
                left.append((now, was))
                why = "A folder that went to another drive has to be moved back by hand."
                continue
            if not _k.MoveFileWithProgressW(_long(now), _long(was), _PROGRESS(), None, 0x2 | 0x8):
                raise ctypes.WinError(ctypes.get_last_error())
            _follow_tags(now, was)
        except OSError as e:
            left.append((now, was))
            why = f"{os.path.basename(was)}: {_said(e)}"
    _UNDO[:] = left[::-1]
    return why
