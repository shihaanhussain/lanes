"""Auto-update from GitHub releases (github.com/shihaanhussain/lanes).

check() asks GitHub for the latest release; if it is newer, download() fetches Lanes.exe and checks it against the
release's Lanes.exe.sha256; install() waits for this Lanes to quit, swaps the exe and starts the new one.
Lanes never updates on its own mid-game: the user presses Update, and Lanes quits cleanly first (everything a mode
changed is put back before the swap).
"""
import hashlib, json, os, shutil, subprocess, sys, time, urllib.request, zipfile
from pathlib import Path

REPO = "shihaanhussain/lanes"
# Tests point Lanes at a stand-in server by setting both variables; one alone is ignored.
_TEST = bool(os.environ.get("LANES_UPDATE_API") and os.environ.get("LANES_HOME"))
API = os.environ["LANES_UPDATE_API"] if _TEST else f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOADS = f"https://github.com/{REPO}/releases/download/"
ERROR = [None]  # why the last check() found nothing: "offline", or None when GitHub answered
HOME = Path(os.environ.get("LANES_HOME") or Path.home() / ".lanes")
CACHE = HOME / "update.json"
EVERY = 6 * 3600  # check at start, then every 6 hours


def ver(v):
    try:
        return tuple(int(x) for x in str(v).lstrip("vV").split("-")[0].split("."))
    except ValueError:
        return (0,)


def _get(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "Lanes-updater", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _trusted(url):
    """Downloads come only from this project's own GitHub releases, whatever a cache file or a reply says."""
    return isinstance(url, str) and (_TEST or url.startswith(DOWNLOADS))


def _valid(rel):
    return (isinstance(rel, dict) and isinstance(rel.get("version"), str) and _trusted(rel.get("url"))
            and _trusted(rel.get("sha_url")))


def check(current, force=False):
    """Newer release info {version, notes, url, sha_url, size, page} or None. Cached so GitHub is asked rarely.
    ERROR[0] says "offline" when None means "couldn't ask" rather than "nothing newer"."""
    ERROR[0] = None
    try:
        cached = json.loads(CACHE.read_text())
    except (OSError, ValueError):
        cached = {}
    if not isinstance(cached, dict):
        cached = {}
    fresh = not force and time.time() - float(cached.get("t") or 0) < EVERY
    if fresh and (cached.get("release") is None or _valid(cached.get("release"))):
        rel = cached.get("release")
    else:
        try:
            r = json.loads(_get(API))
        except (OSError, ValueError):
            ERROR[0] = "offline"
            return None  # offline, GitHub down or rate-limited: try again next time
        if not isinstance(r, dict):
            ERROR[0] = "offline"
            return None
        assets = {a["name"]: a for a in r.get("assets", [])}
        name = "Lanes.exe"
        if not getattr(sys, "frozen", False):  # installed with Python: that download is a zip, opened by the user
            pack = f"Lanes-{r.get('tag_name', '').lstrip('vV')}-win64.zip"
            name = pack if pack in assets else name
        exe, sha = assets.get(name), assets.get(name + ".sha256")
        rel = {"version": r.get("tag_name", "").lstrip("vV"), "notes": (r.get("body") or "").strip(),
               "page": r.get("html_url"), "url": exe and exe["browser_download_url"],
               "size": exe and exe["size"], "sha_url": sha and sha["browser_download_url"]} if exe and sha else None
        if rel and not _valid(rel):
            rel = None
        try:
            HOME.mkdir(parents=True, exist_ok=True)
            CACHE.write_text(json.dumps({"t": time.time(), "release": rel}))
        except OSError:
            pass
    return rel if rel and ver(rel["version"]) > ver(current) else None


def download(rel, dest, progress=None):
    """Download the new exe to dest and verify size and SHA-256. Returns dest; raises ValueError if it doesn't match."""
    if not _valid(rel):
        raise ValueError("the update's address isn't Lanes' own release page; nothing was changed")
    want = (_get(rel["sha_url"]).decode(errors="replace").split() or [""])[0].lower()
    if len(want) != 64:
        raise ValueError("the release has no usable checksum; nothing was changed")
    req = urllib.request.Request(rel["url"], headers={"User-Agent": "Lanes-updater"})
    h, got = hashlib.sha256(), 0
    tmp = Path(str(dest) + ".part")
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 16):
            f.write(chunk); h.update(chunk); got += len(chunk)
            if progress and rel.get("size"):
                progress(got / rel["size"])
    if h.hexdigest() != want or (rel.get("size") and got != rel["size"]):
        tmp.unlink(missing_ok=True)
        raise ValueError("download didn't match its checksum; nothing was changed")
    os.replace(tmp, dest)
    return dest


def open_setup(rel, work, progress=None):
    """For Lanes installed with Python: fetch the release's zip, check it and open its Setup through the signed
    pythonw.exe inside it. Lanes' own unsigned Setup files aren't used, so Smart App Control has nothing to refuse there."""
    work = Path(work)
    shutil.rmtree(work, ignore_errors=True)  # the one from last time
    work.mkdir(parents=True, exist_ok=True)
    pack = download(rel, work / "lanes.zip", progress)
    with zipfile.ZipFile(pack) as z:
        z.extractall(work)
    pack.unlink()
    root = next((p for p in work.glob("Lanes-*") if (p / "py" / "pythonw.exe").is_file()), None)
    if not root:
        raise ValueError("the download isn't complete; nothing was changed")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
    subprocess.Popen([str(root / "py" / "pythonw.exe"), "-B", "-s", str(root / "app" / "build" / "setup_window.py")], cwd=root, env=env)
    return root


def install(new_exe, exe=None):
    """Once this process exits, replace exe with new_exe and start it. The caller then quits Lanes cleanly."""
    import psutil
    exe = Path(exe or sys.executable)
    q = lambda s: "'" + str(s).replace("'", "''") + "'"
    pids = [os.getpid()]
    try:  # a one-file exe runs as two processes; the outer one holds the file until it exits too
        parent = psutil.Process().parent()
        if parent and parent.name().lower() == exe.name.lower():
            pids.append(parent.pid)
    except psutil.Error:
        pass
    old = exe.with_name(exe.stem + ".old" + exe.suffix)  # the version being replaced, kept until the new one runs
    # The swap is tried for 20 seconds (antivirus or OneDrive can hold the file for a moment). If it never works
    # the old exe is still in place and starts again; if the exe is somehow gone, the kept copy is put back.
    ps = (f"Wait-Process -Id {','.join(map(str, pids))} -Timeout 60 -ErrorAction SilentlyContinue; "
          f"Start-Sleep -Milliseconds 800; "
          f"Copy-Item -Force -LiteralPath {q(exe)} -Destination {q(old)} -ErrorAction SilentlyContinue; "
          f"for ($i = 0; $i -lt 40; $i++) {{ try {{ Move-Item -Force -LiteralPath {q(new_exe)} -Destination {q(exe)} "
          f"-ErrorAction Stop; break }} catch {{ Start-Sleep -Milliseconds 500 }} }}; "
          f"if (-not (Test-Path -LiteralPath {q(exe)}) -and (Test-Path -LiteralPath {q(old)})) "
          f"{{ Copy-Item -Force -LiteralPath {q(old)} -Destination {q(exe)} }}; "
          f"Start-Process -FilePath {q(exe)}")
    subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                     creationflags=0x08000000 | 0x00000008, close_fds=True)  # no window, detached
