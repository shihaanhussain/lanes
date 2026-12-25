"""Apps. Only the reviewed, single-use plan can start a batch. No shell or automatic agreements."""
from concurrent.futures import ThreadPoolExecutor
import time, copy, json, os, re, secrets, shutil, subprocess, tempfile, threading
from pathlib import Path

import appreport, dltools, installed as programs, store

# Verified with winget show on the test PC.
_VERIFIED = {dltools.WINGET["libreoffice"], "7zip.7zip", "VideoLAN.VLC", "KeePassXCTeam.KeePassXC"}
GOOD_FREE = [
    dict(group=g, id=i, name=n, line=line, verified=i in _VERIFIED)
    for g, i, n, line in [
        ("Files", "7zip.7zip", "7-Zip", "Pack files or open archives."),
        ("Files", "LocalSend.LocalSend", "LocalSend", "Send files to nearby devices on the same network."),
        ("Files", "WinMerge.WinMerge", "WinMerge", "Compare folders and merge text changes."),
        ("Files", "Syncthing.Syncthing", "Syncthing", "Keep folders in sync between your devices."),
        ("Files", "qBittorrent.qBittorrent", "qBittorrent", "Download torrents and share pieces with other peers."),
        ("Pictures", "KDE.Krita", "Krita", "Paint with brushes and layers."),
        ("Pictures", "GIMP.GIMP.3", "GIMP", "Retouch photos and edit layered images."),
        ("Pictures", "Inkscape.Inkscape", "Inkscape", "Draw shapes and logos that scale cleanly."),
        ("Pictures", "BlenderFoundation.Blender", "Blender", "Model and render 3D scenes."),
        ("Sound and video", "VideoLAN.VLC", "VLC", "Play music and videos."),
        ("Sound and video", "Audacity.Audacity", "Audacity", "Record and edit sound."),
        ("Sound and video", "HandBrake.HandBrake", "HandBrake", "Convert video files to other formats."),
        ("Sound and video", "OBSProject.OBSStudio", "OBS Studio", "Record your screen or stream live."),
        ("Sound and video", "Meltytech.Shotcut", "Shotcut", "Cut clips together on a video timeline."),
        ("Writing", "TheDocumentFoundation.LibreOffice", "LibreOffice", "Write documents and work with spreadsheets."),
        ("Writing", "Joplin.Joplin", "Joplin", "Organize notes in notebooks."),
        ("Writing", "Notepad++.Notepad++", "Notepad++", "Edit plain text and source code."),
        ("Writing", "SumatraPDF.SumatraPDF", "SumatraPDF", "Read PDFs and e-books."),
        ("Privacy", "KeePassXCTeam.KeePassXC", "KeePassXC", "Keep passwords in a local vault."),
        ("Privacy", "OpenWhisperSystems.Signal", "Signal", "Link your phone for encrypted chats."),
        ("Privacy", "Cryptomator.Cryptomator", "Cryptomator", "Encrypt files before syncing them to the cloud."),
        ("Tools", "Microsoft.PowerToys", "PowerToys", "Arrange windows and rename files in batches."),
        ("Tools", "Git.Git", "Git", "Track changes to project files."),
        ("Tools", "Rufus.Rufus", "Rufus", "Make a bootable USB drive, erasing its contents."),
        ("Tools", "ShareX.ShareX", "ShareX", "Capture screenshots and optionally upload them."),
    ]
]
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_+-]*(?:\.[A-Za-z0-9_+-]+)+")
_SOURCE = ["--source", "winget"]
_QUIET = ["--disable-interactivity"]
_MISSING = "Winget, Windows' app installer, is not available. Get App Installer from the Microsoft Store, then try again."
_LOCK = threading.Lock()
_TURN = threading.Lock()
_SETTLE = 2  # seconds between looks at an app whose uninstaller is still working
_PLAN = None
_CACHE = None
_GENERATION = 0
_JOB = dict(running=False, id=0, what="", name="", done=0, total=0, stop=False, results=[], error="")


def _valid(value):
    return isinstance(value, str) and len(value) <= 128 and bool(_ID.fullmatch(value))


def _error(message):
    return {"ok": False, "error": message}


def _exe():
    return shutil.which("winget.exe")


# microsoft/winget-cli doc/windows/package-manager/winget/returnCodes.md
# plus HRESULT_FROM_WIN32 for access denied, disk full and cancellation.
_ERRORS = {
    0x8A150002: "Winget rejected an option. Update App Installer and try again.",
    0x8A15000F: "Winget is missing source data. Refresh the winget source and retry.",
    0x8A150010: "No installer fits this PC. Check the Windows version and processor.",
    0x8A150011: "The download's hash isn't the one its maker published, so nothing was installed. Try again in a day or two.",
    0x8A150014: "No matching package was found. Refresh the list and check the ID.",
    0x8A150016: "More than one package matched. Check the edition in Installed apps.",
    0x8A15002B: "No applicable update was found. Refresh the list.",
    0x8A150041: "Its maker wants you to accept their terms first. Install it from their website.",
    0x8A150061: "A version is already installed.",
    0x8A150101: "The app is open. Close it and try again.",
    0x8A150102: "Another installation is running. Try again when it ends.",
    0x8A150103: "The app is open. Close it and try again.",
    0x8A150105: "The disk is full. Free some space and retry.",
    0x8A15010C: "You cancelled it. Nothing more was done.",
    0x8A150111: "Another app is using it. Close that app and try again.",
    0x8A150109: "Restart Windows to finish installing.",
    0x8A15010A: "Installation failed. Restart Windows and try again.",
    0x8A15010B: "Windows is restarting to finish installing.",
    0x8A15010D: "Another version is already installed.",
    0x80070005: "Access was denied. Ask the PC administrator for help.",
    0x80070070: "The disk is full. Free some space and retry.",
    0x800704C7: "The operation was cancelled. Try again when ready.",
}


def _call(args, changing=False):
    """winget now and then fails (0x8A150001) when several copies start together, so questions take turns."""
    if changing:
        return _winget(args, True)
    with _TURN:
        result = _winget(args)
        return _winget(args) if result.get("code") == 0x8A150001 else result


def _winget(args, changing=False):
    try:
        # Redirect both streams so winget can use wide output without a console window.
        r = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                           env={**os.environ, "COLUMNS": "1024"}, timeout=None if changing else 60,
                           creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return _error("Winget took too long. Check your connection and try again.")
    except OSError:
        return _error(_MISSING)
    code = r.returncode & 0xffffffff
    if code:
        reason = _ERRORS.get(code, "Winget could not finish. Check its logs with winget --logs.")
        return _error(f"{reason} (0x{code:08X})") | {"code": code}
    return {"ok": True, "text": re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", r.stdout.decode("utf-8-sig", "replace")).replace("\r", "\n")}


def status():
    exe = _exe()
    result = _call([exe, "--version"]) if exe else _error(_MISSING)
    return dict(ok=result["ok"], available=result["ok"], version=result.get("text", "").strip(),
                error=result.get("error", ""))


def _exact(ident):
    return ["--id", ident, "--exact", *_SOURCE, *_QUIET]


def _rows(text):
    """Use the ID column, never a dotted version or a search match in another column."""
    lines = [line for line in text.splitlines() if line.strip()]
    rule = next((n for n, line in enumerate(lines) if len(line) > 20 and not line.strip("-─ ")), 0)
    if not rule:
        return []
    heading = lines[rule - 1]
    label = re.search(r"(?<=\s)(?:id|identificador|kennung|識別子|标识符|識別碼|идентификатор)\s", heading, re.I)
    if not label:
        return appreport.parse_list(text)
    start = len(appreport._cells(heading[:label.start()]))
    rows = []
    for line in lines[rule + 1:]:
        cells = appreport._cells(line)
        if len(cells) <= start or cells[start - 1] != " " or cells[start] == " ":
            continue
        name = "".join(cells[:start]).strip()
        fields = re.sub(r"^([^ ]+ +[<>]) ", r"\1", "".join(cells[start:])).split()
        if name and fields and _valid(fields[0]):
            version = fields[1] if len(fields) > 1 else ""
            update = fields[2] if len(fields) > 2 and fields[2].lower() != "winget" else ""
            rows.append((name, fields[0], version, update))
    return rows


def search(text):
    exe = _exe()
    if not exe:
        return _error(_MISSING)
    if not isinstance(text, str) or not text.strip() or text.strip().startswith("-") or "\0" in text:
        return _error("Enter a program name.")
    result = _call([exe, "search", "--query", text.strip(), *_SOURCE, *_QUIET])
    if result.get("code") == 0x8A150014:
        return dict(ok=True, items=[])
    if not result["ok"]:
        return result
    rows = [dict(name=name, id=i, version=v, source="winget", maker="")
            for name, i, v, _ in _rows(result["text"]) if _valid(i) and name and not _protected(name, ident=i)]
    return dict(ok=True, items=rows) if rows else _error("Winget returned no readable IDs. Try a narrower search.")


def details(id):
    exe = _exe()
    if not exe:
        return _error(_MISSING)
    if not _valid(id) or _protected(id):
        return _error("Invalid or protected winget ID.")
    result = _call([exe, "show", *_exact(id)])
    if not result["ok"]:
        return result
    text = result["text"]

    def field(labels):
        match = re.search(r"^[ \t]*(?:" + labels + r")[ \t]*[:：][ \t]*(.+)$", text, re.M | re.I)
        return match[1].strip() if match else ""

    licence = appreport.LICENCE.search(text)
    elevation = field("Elevation Requirement|ElevationRequirement").lower().replace(" ", "")
    admin = {"elevationrequired": "yes", "elevatesself": "yes", "elevationprohibited": "no"}.get(elevation, "unknown")
    found = re.search(r"^\S+[ \t]+(.+?)[ \t]+\[" + re.escape(id) + r"\]", text, re.M | re.I)
    return dict(ok=True, id=id, name=found[1] if found else id, source="winget",
                version=field("Version|Versión|バージョン|版本"), maker=field("Publisher|Herausgeber|Éditeur|Editor|発行元|发布者"),
                licence=licence[1].strip() if licence else "", home=field("Homepage|Home Page|Página principal|ホームページ"),
                installer_type=field("Installer Type|Installertyp|Tipo de instalador|インストーラーの種類"),
                installer_url=field("Installer URL|Installer-URL|URL del instalador|インストーラーの URL"), admin=admin)


def _protected(name, maker="", ident=""):
    return (programs.hidden(name, maker) or programs.is_riot(name + " " + ident, maker)
            or "riotgames" in re.sub(r"[^a-z]", "", (ident + name + maker).lower()))


def _packages(path, importing=False):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    sources = data["Sources"]
    if not isinstance(sources, list):
        raise ValueError
    out = {}
    for source in sources:
        info = source["SourceDetails"]
        if info["Name"] != "winget" or info.get("Identifier", "Microsoft.Winget.Source_8wekyb3d8bbwe") != "Microsoft.Winget.Source_8wekyb3d8bbwe":
            raise ValueError
        if not isinstance(source["Packages"], list):
            raise ValueError
        for package in source["Packages"]:
            ident, version = package["PackageIdentifier"], package.get("Version", "")
            if (not importing and not _valid(ident)) or not isinstance(ident, str) or not isinstance(version, str):
                raise ValueError
            out[ident] = version
    return out


def save_list(path):
    exe = _exe()
    if not exe:
        return _error(_MISSING)
    try:
        target = Path(path).absolute()
        with tempfile.TemporaryDirectory(dir=target.parent) as folder:
            tmp = Path(folder) / "apps.json"
            result = _call([exe, "export", "--output", str(tmp), "--include-versions", *_SOURCE, *_QUIET])
            if not result["ok"]:
                return result
            count = len(_packages(tmp))
            tmp.replace(target)
        return dict(ok=True, path=str(target), count=count)
    except (OSError, ValueError, TypeError, KeyError, RecursionError, AttributeError):
        return _error("Could not save the winget export. Check the folder and file permissions.")


def read_list(path):
    if not _exe():
        return _error(_MISSING)
    try:
        ids = list(_packages(path, importing=True))
    except (OSError, ValueError, TypeError, KeyError, RecursionError, AttributeError):
        return _error("Choose a valid winget export containing only the winget source.")
    return plan("install", ids)


def _invalidate():
    global _CACHE, _GENERATION
    _CACHE = None
    _GENERATION += 1


def _entry(e):
    """What Windows' own list knows about it: the maker, the logo and how to uninstall it."""
    return dict(maker=e["publisher"], key=e["id"] if programs.can_uninstall(e) else "", ico=programs.icon_id(e)) if e \
        else dict(maker="", key="", ico="")


def installed(fresh=True):
    """Use fresh=False for an immediate snapshot, then refresh on a worker."""
    global _CACHE
    exe = _exe()
    if not exe:
        return _error(_MISSING)
    with _LOCK:
        if not fresh and _CACHE:
            when, rows = _CACHE
            return dict(ok=True, items=copy.deepcopy(rows), age=time.monotonic() - when, cached=True)
        generation = _GENERATION
    with ThreadPoolExecutor(3) as pool:
        export = pool.submit(_export)
        listing = pool.submit(_call, [exe, "list", *_SOURCE, *_QUIET])
        pins = pool.submit(_call, [exe, "pin", "list", *_QUIET])
        saved, listing, pins = export.result(), listing.result(), pins.result()
    if not saved["ok"]:
        return saved
    packages = saved["packages"]
    if not listing["ok"]:
        return listing
    if not pins["ok"]:
        return pins
    held = {i.lower() for _, i, _, _ in _rows(pins["text"])}
    matches = {i.lower(): (n, v, a) for n, i, v, a in _rows(listing["text"])}
    entries = programs.read_entries()
    known = {e["name"].casefold(): e for e in entries}
    skipped = store.get("apphub_skip", {})
    items, seen = [], set()
    for ident, version in packages.items():
        key = ident.lower()
        name, current, update = matches.get(key, (ident, "", ""))
        seen.add(name.casefold())
        e = known.get(name.casefold())
        if not _protected(name, e["publisher"] if e else "", ident):
            items.append(_entry(e) | dict(name=name, id=ident, version=version or current, available=update, source="winget",
                              held=key in held, skipped=bool(update and skipped.get(key) == update)))
    for e in entries:
        name = e["name"]
        if name.casefold() not in seen and not _protected(name, e["publisher"]):
            items.append(_entry(e) | dict(name=name, id="", version=e["version"], available="", source="", held=False, skipped=False))
    with _LOCK:
        if generation == _GENERATION:
            _CACHE = time.monotonic(), copy.deepcopy(items)
    return dict(ok=True, items=items, age=0, cached=False)


def _export():
    try:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "apps.json"
            saved = save_list(path)
            return dict(ok=True, packages=_packages(path)) if saved["ok"] else saved
    except (OSError, ValueError, TypeError, KeyError, RecursionError, AttributeError):
        return _error("Could not read winget's list. Check the temporary folder.")


def hold(id, on):
    global _PLAN
    exe = _exe()
    if not exe:
        return _error(_MISSING)
    if not _valid(id) or _protected(id) or type(on) is not bool:
        return _error("Choose a package and whether to hold it.")
    with _LOCK:
        if _JOB["running"]:
            return _error("Wait for the current job to finish.")
        _JOB.update(running=True, what="pin", id=_JOB["id"] + 1, name=id, done=0, total=1,
                    results=[], stop=False, error="")
    try:
        args = ["add", "--blocking"] if on else ["remove"]
        result = _call([exe, "pin", *args, *_exact(id)], changing=True)
        with _LOCK:
            if result["ok"]:
                _PLAN = None
                _invalidate()
            _JOB.update(done=1, error=result.get("error", ""))
        return dict(ok=True, id=id, held=on) if result["ok"] else result
    finally:
        with _LOCK:
            _JOB.update(running=False, name="")


def skip(id, version):
    global _PLAN
    if not _exe():
        return _error(_MISSING)
    if not _valid(id) or not isinstance(version, str):
        return _error("Choose a package and version.")
    with _LOCK:
        if _JOB["running"]:
            return _error("Wait for the current job to finish.")
        versions = store.get("apphub_skip", {})
        if version:
            versions[id.lower()] = version
        else:
            versions.pop(id.lower(), None)
        store.put("apphub_skip", versions)
        _PLAN = None
        _invalidate()
    return dict(ok=True, id=id, skipped=version)


def plan(action, ids):
    """Review the latest catalogue versions. Only the most recent review stays live."""
    global _PLAN
    exe = _exe()
    if not exe:
        return _error(_MISSING)
    verbs = {"install": "install", "update": "upgrade", "remove": "uninstall"}
    if not isinstance(action, str) or action not in verbs or not isinstance(ids, list) or not ids:
        return _error("Choose install, update or remove and a list of winget IDs.")
    unique, rejected = {}, []
    for ident in ids:
        if not _valid(ident) or _protected(ident):
            rejected.append(dict(id=ident if isinstance(ident, str) else "", reason="Invalid or protected ID."))
        else:
            unique.setdefault(ident.lower(), ident)
    with _LOCK:
        if _JOB["running"]:
            return _error("Wait for the current job to finish.")
        _PLAN = None
        _JOB.update(running=True, what="plan", id=_JOB["id"] + 1, done=0, total=len(unique),
                    results=[], stop=False, error="", name="")
    try:
        inventory = {}
        if action != "install" and unique:
            result = installed()
            if not result["ok"]:
                return result
            inventory = {r["id"].lower(): r for r in result["items"] if r["id"]}
        with ThreadPoolExecutor(4) as pool:
            reviews = list(pool.map(lambda i: _review(exe, verbs[action], action, i, inventory), unique.values()))
        items = []
        for ident, row in zip(unique.values(), reviews):
            if row and row["ok"]:
                items.append(row)
            elif row:
                rejected.append(dict(id=ident, reason=row["error"]))
        with _LOCK:
            if _JOB["stop"]:
                return _error("Review stopped.")
            if not items:
                return _error(rejected[0]["reason"]) | dict(items=[], rejected=rejected)
            review = dict(ok=True, action=action, token=secrets.token_hex(16), items=items, rejected=rejected,
                          notice="Check each maker and source. Windows may ask for administrator approval. "
                                 "Stopping lets the current program finish.")
            _PLAN = copy.deepcopy(review)
            return review
    finally:
        with _LOCK:
            _JOB.update(running=False, name="")


def _review(exe, verb, action, ident, inventory):
    with _LOCK:
        if _JOB["stop"]:
            return None
        _JOB["name"] = ident
    try:
        key = ident.lower()
        row = inventory.get(key)
        if action != "install" and not row:
            return _error("Not in the list of eligible installed apps.")
        info = details(ident)
        if not info["ok"]:
            return info
        if _protected(info["name"], info["maker"], ident) or (action == "remove" and not info["maker"]):
            return _error("Protected program or unknown removal publisher.")
        args = [exe, verb, *_exact(ident)]
        reason = ""
        if action == "update":
            if row["held"]:
                reason = "Held by a winget pin."
            elif row["skipped"] or (info["version"] and store.get("apphub_skip", {}).get(key) == info["version"]):
                reason = "You skipped this version."
        if action == "install":
            args.append("--no-upgrade")
        if action == "remove":
            info.update(admin="unknown", version=row["version"], name=row["name"])
        return info | {"args": [] if reason else args, "reason": reason}
    finally:
        with _LOCK:
            _JOB["done"] += 1


def run(plan):
    global _PLAN
    exe = _exe()
    if not exe:
        return _error(_MISSING)
    with _LOCK:
        if _JOB["running"]:
            return _error("Wait for the current job to finish.")
        if not _PLAN or plan != _PLAN or any(i["args"] and i["args"][0] != exe for i in _PLAN["items"]):
            return _error("Review a fresh plan before starting.")
        review, _PLAN = _PLAN, None
        _JOB.update(running=True, id=_JOB["id"] + 1, what=review["action"], name="", done=0,
                    total=len(review["items"]), stop=False, results=[], error="")
        threading.Thread(target=_work, args=(review["items"],), daemon=True, name="apps").start()
        return dict(ok=True, id=_JOB["id"])


def _work(items):
    try:
        for item in items:
            with _LOCK:
                _JOB["name"] = item["name"]
                stopped = _JOB["stop"]
            if stopped:
                result = dict(ok=False, state="cancelled", error="Stopped before starting.")
            elif item["reason"]:
                result = dict(ok=True, state="skipped", reason=item["reason"])
            else:
                reply = _call(item["args"], changing=True)
                with _LOCK:
                    _invalidate()
                state = {0x8A150109: "restart_needed", 0x8A15010A: "restart_retry",
                         0x8A15010B: "restarting", 0x8A150061: "already_installed",
                         0x8A15010D: "already_installed"}.get(reply.get("code"), "failed")
                result = dict(ok=False, state="checking") if reply["ok"] else reply | {"state": state}
            with _LOCK:
                _JOB["results"].append(result | {"id": item["id"]})
                _JOB["done"] += 1
        pending = ("checking", "already_installed", "restart_needed", "restarting")
        if any(r["state"] in pending for r in _JOB["results"]):
            # An uninstaller often hands over to a second program and returns at once, so give it up to 20 seconds.
            leaving = {i["id"].lower() for i, r in zip(items, _JOB["results"]) if r["state"] == "checking"} \
                if _JOB["what"] == "remove" else set()
            for look in range(11):
                saved = _export()
                versions = {i.lower(): v for i, v in saved.get("packages", {}).items()}
                if look == 10 or not saved["ok"] or not leaving & set(versions):
                    break
                time.sleep(_SETTLE)
            with _LOCK:
                _invalidate()
                for item, result in zip(items, _JOB["results"]):
                    if result["state"] in pending:
                        _verify(item, result, saved, versions)
    finally:
        with _LOCK:
            _JOB.update(running=False, name="")


def _verify(item, result, saved, versions):
    actual = versions.get(item["id"].lower())
    action = _JOB["what"]
    match = actual is None if action == "remove" else (
        actual is not None and (action == "install" or bool(actual and actual == item["version"])))
    result.update(verified=saved["ok"] and match, installed_version=actual)
    if result["state"] == "checking":
        if result["verified"]:
            result.update(ok=True, state="finished")
        else:
            result.update(state="unverified", error=saved.get("error") or "Winget did not confirm the requested change.")
    elif result["state"] == "already_installed" and action == "install" and result["verified"]:
        result.update(ok=True, reason=result.pop("error"))


def job():
    with _LOCK:
        snapshot = copy.deepcopy(_JOB)
    return dict(ok=True, **snapshot) if snapshot["running"] or _exe() else _error(_MISSING)


def stop():
    with _LOCK:
        if not _JOB["running"] and not _exe():
            return _error(_MISSING)
        _JOB["stop"] = _JOB["running"]
        return dict(ok=True, stopping=_JOB["stop"])
