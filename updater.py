"""Auto-update from GitHub releases (github.com/shihaanhussain/lanes).

check() asks GitHub for the latest release; if it is newer, download() fetches Lanes.exe and checks it against the
release checksum and a detached signature; install() waits for this Lanes to quit, swaps the exe and starts the new one.
Lanes never updates on its own mid-game: the user presses Update, and Lanes quits cleanly first (everything a mode
changed is put back before the swap).
"""
import hashlib, json, os, re, shutil, subprocess, sys, time, urllib.request, zipfile
from pathlib import Path
import update_signature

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


def _allowed(url):
    if _TEST:
        return re.match(r"http://127\.0\.0\.1:\d+/", url) is not None
    return url == API or url.startswith((DOWNLOADS, "https://release-assets.githubusercontent.com/",
                                         "https://objects.githubusercontent.com/"))


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed(newurl):
            raise ValueError("The update redirected to an unexpected site. Try again later.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(req, timeout):
    if not _allowed(req.full_url):
        raise ValueError("Unexpected update address.")
    response = urllib.request.build_opener(_Redirect()).open(req, timeout=timeout)
    if not _allowed(response.geturl()):
        response.close()
        raise ValueError("Unexpected update address.")
    return response


def _get(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "Lanes-updater", "Accept": "application/vnd.github+json"})
    with _open(req, timeout) as r:
        return r.read()


def _valid(rel):
    if not isinstance(rel, dict):
        return False
    version, url = rel.get("version"), rel.get("url")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        return False
    if not isinstance(url, str) or rel.get("sha_url") != url + ".sha256":
        return False
    if "size" in rel and (type(rel["size"]) is not int or rel["size"] <= 0):
        return False
    base = f"{DOWNLOADS}v{version}/"
    return _allowed(url) and (_TEST or url in (base + "Lanes.exe", base + f"Lanes-{version}-win64.zip"))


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
    stamp, release = cached.get("t"), cached.get("release")
    fresh = not force and type(stamp) in (float, int) and time.time() - EVERY < stamp <= time.time()
    frozen = bool(getattr(sys, "frozen", False))
    if fresh and cached.get("frozen", frozen) == frozen and (release is None or _valid(release) and
                  not (frozen and release["url"].endswith(".zip"))):
        rel = cached.get("release")
    else:
        try:
            r = json.loads(_get(API))
        except (OSError, ValueError):
            ERROR[0] = "offline"
            return None  # offline, GitHub down or rate-limited: try again next time
        if (not isinstance(r, dict) or not isinstance(r.get("tag_name"), str)
                or not isinstance(r.get("body") or "", str) or not isinstance(r.get("assets"), list)
                or any(not isinstance(a, dict) or not isinstance(a.get("name"), str) for a in r["assets"])):
            ERROR[0] = "offline"
            return None
        assets = {a["name"]: a for a in r.get("assets", [])}
        name = "Lanes.exe"
        if not frozen:  # installed with Python: that download is a zip, opened by the user
            pack = f"Lanes-{r.get('tag_name', '').lstrip('vV')}-win64.zip"
            name = pack if pack in assets else name
        exe, sha = assets.get(name), assets.get(name + ".sha256")
        rel = {"version": r.get("tag_name", "").lstrip("vV"), "notes": (r.get("body") or "").strip(),
               "page": r.get("html_url"), "url": exe and exe.get("browser_download_url"),
               "size": exe and exe.get("size"), "sha_url": sha and sha.get("browser_download_url")} if exe and sha else None
        if rel and not _valid(rel):
            ERROR[0] = "offline"
            return None
        try:
            HOME.mkdir(parents=True, exist_ok=True)
            CACHE.write_text(json.dumps({"t": time.time(), "release": rel, "frozen": frozen}))
        except OSError:
            pass
    return rel if rel and ver(rel["version"]) > ver(current) else None


def _authenticate(rel, length, digest):
    data = update_signature.message(rel["version"], rel["url"].rsplit("/", 1)[1], length, digest)
    if not update_signature.PUBLIC_MODULUS:
        raise ValueError("This development build has no update verification key. No update was installed.")
    req = urllib.request.Request(rel["url"] + ".sig", headers={"User-Agent": "Lanes-updater"})
    try:
        with _open(req, 15) as response:
            signature = response.read(385)
    except OSError as exc:
        raise ValueError("Could not get the Lanes update signature. No update was installed.") from exc
    update_signature.verify(data, signature)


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
    try:
        with _open(req, 60) as r, open(tmp, "wb") as f:
            while chunk := r.read(1 << 16):
                f.write(chunk); h.update(chunk); got += len(chunk)
                if progress and rel.get("size"):
                    progress(got / rel["size"])
        if h.hexdigest() != want or (rel.get("size") and got != rel["size"]):
            raise ValueError("download didn't match its checksum; nothing was changed")
        _authenticate(rel, got, want)
        os.replace(tmp, dest)
        _verified[Path(dest).resolve()] = want
    finally:
        tmp.unlink(missing_ok=True)
    return dest


_verified = {}


def _verify(source):
    want = _verified.pop(Path(source.name).resolve(), None)
    if not want or hashlib.file_digest(source, "sha256").hexdigest() != want:
        raise ValueError("The downloaded file changed. Check for updates again.")
    source.seek(0)
    return want


def open_setup(rel, work, progress=None):
    """For Lanes installed with Python: fetch the release's zip, check it and open its Setup through the signed
    pythonw.exe inside it. Windows can still block the launch."""
    if not _valid(rel) or not rel["url"].endswith(".zip"):
        raise ValueError("The update address does not match the release.")
    work = Path(work)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    pack = download(rel, work / "lanes.zip", progress)
    root = work / f"Lanes-{rel['version']}-win64"
    setup = root / "app" / "build" / "setup_window.py"
    main = root / "app" / "lanes_app.pyw"
    try:
        with pack.open("rb") as source:
            _verify(source)
            with zipfile.ZipFile(source) as z:
                z.extractall(work)
    except zipfile.BadZipFile as exc:
        raise ValueError("The download is damaged. Try downloading it again.") from exc
    finally:
        pack.unlink(missing_ok=True)
    if not setup.is_file() or not (root / "py" / "pythonw.exe").is_file() or not (_TEST or main.is_file()):
        raise ValueError("the download isn't complete; nothing was changed")
    if main.is_file():
        with main.open(encoding="utf-8") as f:
            version = re.search(r'^VERSION = "([0-9.]+)"', f.read(8192), re.M)
        if not version or version[1] != rel["version"]:
            raise ValueError("The version in the download does not match the release. Check for updates again.")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
    subprocess.Popen([str(root / "py" / "pythonw.exe"), "-B", "-s", str(setup)], cwd=root, env=env)
    return root


def install(new_exe, exe=None):
    """Once this process exits, replace exe with new_exe and start it. The caller then quits Lanes cleanly."""
    import psutil
    with Path(new_exe).open("rb") as source:
        want = _verify(source)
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
          f"if ((Get-FileHash -LiteralPath {q(new_exe)} -Algorithm SHA256).Hash -ne '{want}') "
          f"{{ Start-Process -FilePath {q(exe)}; exit }}; "
          f"try {{ Copy-Item -Force -LiteralPath {q(exe)} -Destination {q(old)} -ErrorAction Stop }} "
          f"catch {{ Start-Process -FilePath {q(exe)}; exit }}; "
          f"for ($i = 0; $i -lt 40; $i++) {{ try {{ Move-Item -Force -LiteralPath {q(new_exe)} -Destination {q(exe)} "
          f"-ErrorAction Stop; break }} catch {{ Start-Sleep -Milliseconds 500 }} }}; "
          f"if ((Get-FileHash -LiteralPath {q(exe)} -Algorithm SHA256).Hash -ne '{want}') "
          f"{{ Copy-Item -Force -LiteralPath {q(old)} -Destination {q(exe)} -ErrorAction Stop }}; "
          f"Start-Process -FilePath {q(exe)}")
    subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                     creationflags=0x08000000 | 0x00000008, close_fds=True)  # no window, detached
