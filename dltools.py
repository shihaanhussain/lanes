"""The helpers Downloads uses, fetched only when the user clicks.

ffmpeg and Deno come through winget, Windows' own installer, which checks each file against its published hash. yt-dlp
comes from PyPI, the Python package index, checked against the SHA-256 it lists, and is tried in its own process before
Lanes switches to it. The copy inside Lanes stays as it is and is used again if the newer one is missing."""
import hashlib, io, json, os, re, shutil, subprocess, sys, threading, time, urllib.request, zipfile
from pathlib import Path

import store

NOWIN = 0x08000000
KIT = store.HOME / "tools"
WINGET = {"ffmpeg": "Gyan.FFmpeg.Essentials", "deno": "DenoLand.Deno", "libreoffice": "TheDocumentFoundation.LibreOffice"}
INDEX, FILES = "https://pypi.org/pypi/", "https://files.pythonhosted.org/"
VER = re.compile(r"\d{1,5}(\.\d{1,8}){1,4}")
STATE = {"busy": "", "msg": "", "ok": True}
_LOCK = threading.Lock()
_OK = {}  # ffmpeg's path: whether Windows lets it run


def number(v):
    return tuple(map(int, str(v).split("."))) if VER.fullmatch(str(v or "")) else ()


def bundled():
    try:
        from importlib.metadata import version
        return version("yt-dlp")
    except Exception:
        return ""


def newer():
    """(version, folder) of a fetched yt-dlp that is newer than the one inside Lanes, else ("", "")."""
    v = store.get("dl_ytdlp")
    d = KIT / f"yt-dlp-{v}"
    if not getattr(sys, "frozen", False) and number(v) > number(bundled()) and (d / "yt_dlp").is_dir():
        return v, str(d)
    return "", ""


def find(name):
    """A helper's path: on PATH, or where winget puts it, which a running program doesn't see on PATH yet."""
    if name == "libreoffice":
        import papers
        return papers.libre() or None
    p = shutil.which(name)
    if p:
        return p
    base = Path(os.environ.get("LOCALAPPDATA") or "") / "Microsoft" / "WinGet"
    link = base / "Links" / f"{name}.exe"
    if link.exists():
        return str(link)
    own = WINGET["deno"] if name == "deno" else WINGET["ffmpeg"]
    return next((str(x) for pat in ("*.exe", "*/bin/*.exe") for x in sorted(base.glob(f"Packages/{own}_*/{pat}")) if x.stem.lower() == name), None)


def runs(path):
    """Whether Windows lets this program start. Smart App Control can block one that isn't signed."""
    if path not in _OK:
        try:
            _OK[path] = subprocess.run([path, "-version"], capture_output=True, timeout=20, creationflags=NOWIN).returncode == 0
        except (OSError, subprocess.SubprocessError):
            _OK[path] = False
    return _OK[path]


def _get(url, limit):
    r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Lanes"}), timeout=30)
    with r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise RuntimeError("The download was larger than expected, so it wasn't used.")
    return data


def _wheel(info):
    """The package's file from its index entry, checked against its SHA-256."""
    f = next((u for u in info["urls"] if u["filename"].endswith("-py3-none-any.whl")), None)
    if not f or not f["url"].startswith(FILES):
        raise RuntimeError("The newer version isn't in a form Lanes can use.")
    data = _get(f["url"], 60 << 20)
    if hashlib.sha256(data).hexdigest() != f["digests"]["sha256"]:
        raise RuntimeError("The download didn't match its published checksum, so it wasn't used.")
    return data


def _unpack(data, into):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for n in z.namelist():
            if n.startswith(("/", "\\")) or ":" in n or ".." in re.split(r"[\\/]", n):
                raise RuntimeError("The download had an unexpected file in it, so it wasn't used.")
        if sum(x.file_size for x in z.infolist()) > 200 << 20:
            raise RuntimeError("The download was larger than expected, so it wasn't used.")
        z.extractall(into)


def _ytdlp():
    if getattr(sys, "frozen", False):
        raise RuntimeError("This copy of Lanes updates yt-dlp only with Lanes itself.")
    info = json.loads(_get(INDEX + "yt-dlp/json", 20 << 20))
    v, have = info["info"]["version"], newer()[0] or bundled()
    if not VER.fullmatch(v) or number(v) <= number(have):
        return f"yt-dlp {have} is the newest."
    need = re.match(r"\s*>=\s*(\d+)\.(\d+)", info["info"].get("requires_python") or "")
    if need and (int(need[1]), int(need[2])) > sys.version_info[:2]:
        raise RuntimeError("The newest yt-dlp needs a newer Lanes.")
    pin = next((m[1] for r in info["info"].get("requires_dist") or [] if (m := re.match(r"yt-dlp-ejs\s*==\s*([\d.]+)", r))), "")
    ejs = json.loads(_get(INDEX + (f"yt-dlp-ejs/{pin}/json" if VER.fullmatch(pin) else "yt-dlp-ejs/json"), 20 << 20))
    KIT.mkdir(parents=True, exist_ok=True)
    new, dest = KIT / f"new-{os.getpid()}-{time.time_ns()}", KIT / f"yt-dlp-{v}"
    try:
        for data in (_wheel(info), _wheel(ejs)):
            _unpack(data, new)
        import fetch
        if fetch.trial(str(new)) != v:
            raise RuntimeError("The newer yt-dlp didn't start here, so Lanes kept the one it has.")
        shutil.rmtree(dest, ignore_errors=True)
        os.rename(new, dest)
    finally:
        shutil.rmtree(new, ignore_errors=True)
    old = store.get("dl_ytdlp")
    store.put("dl_ytdlp", v)
    if number(old) and old != v:  # a download still using it keeps the files it has open
        shutil.rmtree(KIT / f"yt-dlp-{old}", ignore_errors=True)
    return f"yt-dlp is now {v}."


def _update():
    """yt-dlp, and whatever of the others came through winget."""
    msg = _ytdlp()
    for name in WINGET:
        if "\\winget\\" in (find(name) or "").lower():
            _winget(name, "upgrade")
    return msg


def _winget(name, verb="install"):
    exe = shutil.which("winget")
    if not exe:
        raise RuntimeError("This PC doesn't have winget. Install App Installer from the Microsoft Store, then try again.")
    r = subprocess.run([exe, verb, "--id", WINGET[name], "--exact", "--source", "winget", "--silent", "--accept-package-agreements",
                        "--accept-source-agreements", "--disable-interactivity"], capture_output=True, timeout=1800, creationflags=NOWIN)
    code = r.returncode & 0xFFFFFFFF
    _OK.clear()
    nice = {"ffmpeg": "ffmpeg", "deno": "Deno", "libreoffice": "LibreOffice"}[name]
    if verb == "upgrade" and code in (0x8A15002B, 0x8A150014):  # nothing newer, or another edition of it
        return ""
    p = find(name)
    if code or not p:
        raise RuntimeError(f"Windows couldn't install {nice} (code {code:08X}). Try again later.")
    if name == "ffmpeg" and not runs(p):
        raise RuntimeError("ffmpeg is installed, but Windows blocks it on this PC. The basic formats still work.")
    return f"{nice} is ready."


def get(name):
    """Fetch ffmpeg or Deno, or "update" what is there, in the background. "" when started, else why not."""
    if name not in ("update", *WINGET):
        return "Lanes doesn't know that one."
    with _LOCK:
        if STATE["busy"]:
            return "One is being fetched already."
        STATE.update(busy=name, msg="", ok=True)

    def work():
        try:
            msg, ok = (_update() if name == "update" else _winget(name)), True
        except RuntimeError as e:
            msg, ok = str(e), False
        except subprocess.TimeoutExpired:
            msg, ok = "Windows took too long. Try again.", False
        except Exception:
            msg, ok = "That couldn't be fetched. Check your connection and try again.", False
        STATE.update(busy="", msg=msg, ok=ok)
    threading.Thread(target=work, daemon=True, name="download helper").start()
    return ""
