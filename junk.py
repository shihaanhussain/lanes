"""Two lists to clear by hand, nothing ticked beforehand, everything to the Recycle Bin:

- Project junk: folders that tools build again (node_modules, venv, caches, build output) in the folders the user
  picks. A folder counts only with proof: its own marker file, or, for ordinary names like build and dist, Git
  saying the project ignores it. A folder with files Git tracks, a repository inside it, or keys in it isn't listed.
- Old installers: installer files in Downloads that arrived over 14 days ago.

Each item is checked again just before it moves, and one that changed since the search is left."""
import ctypes, fnmatch, os, re, shutil, stat, subprocess, threading, time
from ctypes import wintypes
from pathlib import Path

import cleaner, store, tobin
from cleaner import REPARSE, _never_name

RECENT_S = 7 * 86400
INSTALLER_AGE_S = 14 * 86400
MAX_DEPTH = 10
MAX_ITEMS = 500
NOWIN = 0x08000000
CLOUD = 0x1000 | 0x40000 | 0x400000  # not on this PC: reading or moving it would download it
SKIP = tobin.TOP_SYSTEM | {"appdata", ".git", ".svn", ".hg", "onedrivetemp"}

# name -> files that must sit beside it (any one), or a file that must be inside it
BESIDE = {"node_modules": ("package.json",), ".next": ("package.json",), ".nuxt": ("package.json",),
          ".parcel-cache": ("package.json",), ".turbo": ("package.json",), ".svelte-kit": ("package.json",),
          ".gradle": ("build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts")}
WITHIN = {"venv": "pyvenv.cfg", ".venv": "pyvenv.cfg", "env": "pyvenv.cfg", ".mypy_cache": "CACHEDIR.TAG",
          ".pytest_cache": "CACHEDIR.TAG", ".ruff_cache": "CACHEDIR.TAG"}
IGNORED = {"build", "dist", "out", "target", "obj"}  # ordinary words: only when Git ignores them
SECRETS = ("*-keypair.json", ".env", ".env.*", "*.keystore", "*.jks", "*.pfx", "*.p12")
SETUP_NAME = re.compile(r"setup|install", re.I)

_S = {"projects": None, "installers": None}
_LOCK = threading.Lock()


# ---------- folders to look in ----------
def roots():
    return [r for r in (store.get("junk_roots") or []) if isinstance(r, str)]


def add_root(path):
    raw = str(path or "").strip()
    if not os.path.isabs(raw) or raw.startswith("\\\\") or not os.path.isdir(raw):
        return "That folder isn't there."
    p, n = os.path.abspath(raw), tobin.norm(raw)
    if len(n) > 2 and n.split("\\")[1] in tobin.TOP_SYSTEM:
        return "Pick a folder with your own projects."
    if cleaner._never(p):
        return "Lanes doesn't look inside Riot's folders."
    have = roots()
    if any(tobin.inside(n, tobin.norm(x)) for x in have):
        return "Lanes already looks there."
    store.put("junk_roots", [x for x in have if not tobin.inside(tobin.norm(x), n)] + [p])
    return ""


def remove_root(path):
    store.put("junk_roots", [x for x in roots() if tobin.norm(x) != tobin.norm(path)])


def downloads():
    """The Downloads folder, wherever the user moved it."""
    guid = (ctypes.c_ubyte * 16).from_buffer_copy(bytes.fromhex("90e24d373f126545916439c4925e467b"))
    out = ctypes.c_wchar_p()
    try:
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out)) == 0 and out.value:
            try:
                return Path(out.value)
            finally:
                ctypes.windll.ole32.CoTaskMemFree(out)
    except (OSError, AttributeError):
        pass
    return Path.home() / "Downloads"


# ---------- project junk ----------
def _git(folder, *args):
    git = shutil.which("git")
    if not git:
        return None
    try:
        return subprocess.run([git, "-c", "core.fsmonitor=false", "-C", str(folder), *args], capture_output=True, text=True,
                              errors="replace", timeout=20, creationflags=NOWIN, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None


def _in_repo(path):
    return any((p / ".git").exists() for p in Path(path).parents)


def is_junk(path):
    """Is this folder certainly something a tool builds again?"""
    p = Path(path)
    name = p.name.lower()
    try:
        st = os.lstat(p)
        if not stat.S_ISDIR(st.st_mode) or st.st_file_attributes & REPARSE:
            return False
        if name in BESIDE:
            ok = any((p.parent / m).is_file() for m in BESIDE[name])
        elif name in WITHIN:
            ok = (p / WITHIN[name]).is_file()
        elif name == "__pycache__":
            ok = True
        elif name in IGNORED:
            r = _git(p.parent, "check-ignore", "-q", "--", p.name) if _in_repo(p) else None
            ok = bool(r and r.returncode == 0)
        else:
            return False
    except OSError:
        return False
    if not ok:
        return False
    if _in_repo(p):  # a project may keep such a folder on purpose
        r = _git(p.parent, "ls-files", "--", p.name)
        if r is None or r.returncode or r.stdout.strip():
            return False
    return True


def _holds_own_work(path, name):
    """A repository anywhere inside, or keys in a build folder."""
    libs = name in ("node_modules", "venv", ".venv", "env")  # libraries carry sample keys and settings files
    for d, dirs, files in os.walk(path):
        if ".git" in dirs or ".git" in files:
            return True
        if not libs and any(fnmatch.fnmatch(f.lower(), s) for f in files for s in SECRETS):
            return True
        dirs[:] = [x for x in dirs if not cleaner._junction(os.path.join(d, x))]
    return False


def _look(scan):
    names = set(BESIDE) | set(WITHIN) | IGNORED | {"__pycache__"}
    stack = [(r, 0) for r in scan["roots"] if os.path.isdir(r)]
    while stack and not scan["_cancel"].is_set():
        d, depth = stack.pop()
        scan["current"] = d
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue
        for e in entries:
            try:
                if e.stat(follow_symlinks=False).st_file_attributes & (REPARSE | CLOUD) or not e.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            low = e.name.lower()
            if low in SKIP or _never_name(e.name):
                continue
            if low in names and is_junk(e.path):
                _add(scan, e.path, low)
            elif low not in BESIDE and depth < MAX_DEPTH:  # an unproven node_modules is libraries all the way down
                stack.append((e.path, depth + 1))


def _add(scan, path, name):
    if tobin.kept(path):
        return
    size, files, newest, why = tobin.measure(path)
    if why or _holds_own_work(path, name):
        scan["left"] += 1
        return
    if files:
        scan["items"].append({"path": path, "name": name, "project": os.path.dirname(path), "size": size, "files": files,
                              "newest": round(newest), "recent": time.time() - newest < RECENT_S})


# ---------- old installers ----------
def is_installer(path):
    """An installer by content and name: a real .msi database, a Store package, or an .exe named setup or install."""
    import installed
    name = os.path.basename(path)
    stem, ext = os.path.splitext(name.lower())
    if ext not in (".msi", ".exe", ".msix", ".msixbundle", ".appx", ".appxbundle") or installed.RIOT.search(name) \
            or installed.hidden(name) or _never_name(name):
        return False
    if ext == ".exe" and not SETUP_NAME.search(stem):
        return False
    try:
        with open(path, "rb") as f:
            head = f.read(8)
    except OSError:
        return False
    return head.startswith({".msi": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", ".exe": b"MZ"}.get(ext, b"PK"))


def _installers(scan):
    d = downloads()
    scan["current"] = str(d)
    scan["roots"] = [str(d)]
    entries = []
    for folder in (d, d / "Installers"):  # Lanes' own tidying puts them there
        try:
            if folder != d and cleaner._junction(folder):
                continue  # a junction inside Downloads is not Downloads
            entries += os.scandir(folder)
        except OSError:
            pass
    for e in entries:
        if scan["_cancel"].is_set():
            return
        try:
            st = e.stat(follow_symlinks=False)
        except OSError:
            continue
        age = cleaner._age_time(st)
        if stat.S_ISREG(st.st_mode) and not st.st_file_attributes & (REPARSE | CLOUD) and time.time() - age > INSTALLER_AGE_S \
                and is_installer(e.path) and not tobin.kept(e.path):
            scan["items"].append({"path": e.path, "name": e.name, "project": str(d), "size": st.st_size, "files": 1,
                                  "newest": round(age), "recent": False})


# ---------- running a search, moving what was picked ----------
def _run(scan):
    try:
        (_look if scan["kind"] == "projects" else _installers)(scan)
    except Exception as e:  # never leave the page waiting
        scan["error"] = f"The search stopped: {e}"
    finally:
        scan["items"].sort(key=lambda x: -x["size"])
        scan.update(running=False, done=True, cancelled=scan["_cancel"].is_set())


def start(kind):
    if kind not in _S:
        raise ValueError("Unknown search.")
    if kind == "projects" and not roots():
        raise ValueError("Add a folder with your projects first.")
    with _LOCK:
        s = _S[kind]
        if not (s and s["running"]):
            _S[kind] = s = {"kind": kind, "roots": roots(), "running": True, "done": False, "current": "", "items": [], "left": 0,
                            "error": None, "cancelled": False, "_cancel": threading.Event()}
            threading.Thread(target=_run, args=(s,), daemon=True, name="junk").start()
    return status(kind)


def cancel(kind):
    s = _S.get(kind)
    if s:
        s["_cancel"].set()
    return bool(s)


def status(kind):
    """The search so far, with its biggest items; None before the first one."""
    s = _S.get(kind)
    if not s:
        return None
    items = sorted(s["items"], key=lambda x: -x["size"])
    return {k: v for k, v in s.items() if not k.startswith("_") and k != "items"} | {
        "items": items[:MAX_ITEMS], "more": max(0, len(items) - MAX_ITEMS), "total": sum(x["size"] for x in items)}


def _find(kind, path):
    s = _S.get(kind)
    if not s or not s["done"]:
        return None
    return next((x for x in s["items"] if tobin.norm(x["path"]) == tobin.norm(path)), None)


def recycle(kind, path):
    """Move one found item to the Recycle Bin. "" when done, else why not."""
    x = _find(kind, path)
    if not x:
        return "Lanes only moves what its last search found. Search again."
    p = x["path"]
    if not os.path.lexists(p):
        _S[kind]["items"].remove(x)
        return "It isn't there any more."
    if kind == "installers":
        parent = os.path.dirname(p)
        if tobin.norm(parent) != tobin.norm(str(downloads())) and cleaner._junction(parent):
            return "It's a link to somewhere else, so Lanes left it."
    if not (is_junk(p) if kind == "projects" else is_installer(p)):
        return "It changed since the search, so Lanes left it."
    size, files, newest, why = tobin.measure(p)
    if why:
        return why
    if (size, files, round(newest)) != (x["size"], x["files"], x["newest"]) or \
            (kind == "projects" and _holds_own_work(p, x["name"])):
        return "It changed since the search, so Lanes left it."
    why = tobin.move(p)
    if not why:
        _S[kind]["items"].remove(x)
    return why


def reveal(kind, path):
    x = _find(kind, path)
    if not x or not os.path.lexists(x["path"]):
        return False
    subprocess.Popen(["explorer.exe", "/select,", x["path"]])
    return True
