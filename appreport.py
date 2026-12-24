"""App report: what one installed app is, what it does on this PC and what could drive it. Read-only.

It is put together from Windows' own lists, the names of the app's files, its licence file and winget's catalogue. The app is
never started and its code isn't read: of a program file only the header is looked at, which says whether it is a command-line
program. The licence and update lines ask winget, Windows' own package tool, which gets that app's page from Microsoft's
catalogue. Riot, Vanguard and other anti-cheat have no report."""
import ctypes, os, re, shutil, struct, subprocess, threading, time, unicodedata, winreg
from pathlib import Path

import installed, startup
from cleaner import _never_name

FRESH_S = 120
NOWIN = 0x08000000
_REP, _LOCK = {}, threading.Lock()
_INDEX = {"t": 0.0, "com": [], "links": []}
_WINGET = {"t": 0.0, "rows": None}
HELPER = re.compile(r"unins|uninst|setup|install|update|crash|report|helper|elevat|service|notif|broker|redist|vc_?redist|squirrel|breakpad|handler", re.I)
NOISE = re.compile(r"dump|hook|proxy|host\b|host\.|surrogate|worker|cache|native|bench|test|^\[|askpass|ico(ns?)?\.exe", re.I)  # command-line parts no one runs by hand
SCRIPT_DIRS = {"scripts", "scripting", "macros"}
PLUGIN_DIRS = {"plugins", "plug-ins", "addons", "add-ons", "addins", "extensions", "mods"}
SCRIPT_EXTS = (".py", ".lua", ".jsx", ".js", ".vbs", ".ps1", ".ahk", ".rb", ".tcl")
OPEN = re.compile(r"\b(MIT|A?GPL|LGPL|Apache|BSD|MPL|ISC|PSF|Python|Zlib|Unlicense|EPL|CDDL|CC0|BSL-1|Boost|Artistic|WTFPL|EUPL|MS-PL|0BSD|GNU|Mozilla Public)", re.I)
# the first lines of common licence files
FILES = [("AGPL", r"GNU AFFERO GENERAL PUBLIC LICENSE"), ("LGPL", r"GNU (LESSER|LIBRARY) GENERAL PUBLIC LICENSE|GNU LGPL"), ("GPL", r"GNU GENERAL PUBLIC LICENSE"),
         ("Apache", r"Apache License"), ("MPL", r"Mozilla Public License"), ("MIT", r"MIT License|Permission is hereby granted, free of charge"),
         ("BSD", r"Redistribution and use in source and binary forms"), ("PSF", r"PYTHON SOFTWARE FOUNDATION LICENSE")]
# "License:" the way winget writes it in the languages it speaks
LICENCE = re.compile(r"^(?:Licen[sc]e|Lizenz|Licencia|Licenza|Licença|ライセンス|라이선스|许可证|許可證|授权|授權|Лицензия)\s*[:：]\s*(.+)$", re.M | re.I)


def _norm(p):
    return os.path.normcase(os.path.expandvars(str(p or "")).replace("/", "\\")).rstrip("\\")


def _word(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _own(folder):
    """A folder that belongs to one app, not a shared one such as Program Files itself."""
    import leftovers
    p = _norm(folder)
    parts = p.split("\\")
    if len(parts) < 3 or not re.match(r"[a-z]:$", parts[0]) or parts[1] in ("windows", "users") and len(parts) < 5 or parts[1] == "windows" \
            or parts[-1] in leftovers.SHARED | {"programs", "local", "roaming", "locallow", "appdata", "package cache", "steamapps", "common", "microsoft"} \
            or "package cache" in parts or any(_never_name(x) for x in parts):
        return False
    return os.path.isdir(p)


def _folder(e, name, publisher):
    """(the app's folder, how it was found)."""
    f, how = _place(e, name, publisher)
    up = os.path.dirname(f.rstrip("\\"))
    return (up, how) if f and re.fullmatch(r"v?\d+(\.\d+)+", os.path.basename(f.rstrip("\\"))) and _own(up) else (f, how)  # App\26.1.0


def _place(e, name, publisher):
    if e.get("folder") and _own(e["folder"]):
        return e["folder"], "windows"
    ico = installed._icon_path(e.get("icon_raw"))
    if ico and _own(os.path.dirname(ico)) and (ico.lower().endswith(".exe") or _norm(os.path.dirname(ico)) in _norm(e.get("uninstall"))):
        return os.path.dirname(ico), "windows"
    want, maker, best = _word(name), _word(publisher), ""
    for root in {os.environ.get(k, "") for k in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)")} | {os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")}:
        try:
            dirs = os.listdir(root) if root else []
        except OSError:
            continue
        for d in dirs:
            w = _word(d)
            if len(w) >= 4 and want.startswith(w) and (w == want or not maker.startswith(w)) and len(w) > len(_word(os.path.basename(best))) and _own(os.path.join(root, d)):
                best = os.path.join(root, d)
    return best, "name" if best else ""


def _console(path):
    """True for a command-line program, from the file's header."""
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
        at = struct.unpack_from("<I", head, 60)[0]
        return head[:2] == b"MZ" and head[at:at + 4] == b"PE\0\0" and struct.unpack_from("<H", head, at + 92)[0] == 3
    except (OSError, struct.error):
        return False


def _files(folder, seconds=2.0):
    """Names only, four folders deep: ([(depth, exe, size)], [script folders], [plug-in folders], licence file)."""
    exes, scripts, plugins, licence = [], [], [], ""
    todo, end = [(folder, 0)], time.monotonic() + seconds
    while todo and time.monotonic() < end:
        d, depth = todo.pop(0)
        try:
            items = [i for i in os.scandir(d) if not _never_name(i.name)]
        except OSError:
            continue
        for i in items:
            low = i.name.lower()
            try:
                if i.is_dir(follow_symlinks=False) and not i.is_junction():
                    if depth < 4 and low not in ("node_modules", "locales", "__pycache__", "site-packages", "venv"):
                        todo.append((i.path, depth + 1))
                    if depth < 3 and low in SCRIPT_DIRS and any(x.lower().endswith(SCRIPT_EXTS) or os.path.isdir(os.path.join(i.path, x)) for x in os.listdir(i.path)):
                        scripts.append(i.path)
                    if depth < 3 and low in PLUGIN_DIRS and not {"platforms", "imageformats"} & {x.lower() for x in os.listdir(i.path)}:  # Qt's own parts
                        plugins.append(i.path)
                elif low.endswith(".exe"):
                    exes.append((depth, i.path, i.stat().st_size))
                elif depth == 0 and not licence and re.fullmatch(r"(licen[cs]e|copying)(\.(txt|md|rtf))?", low):
                    licence = i.path
            except OSError:
                continue
    return exes, scripts, plugins, licence


def _main_exe(name, icon, exes, root):
    """The app's own program, or "" when it isn't clear which one that is."""
    want, exe = _word(name), icon.lower().endswith(".exe") and "\\windows\\" not in icon.lower()
    if exe and _inside(icon, root) and not HELPER.search(os.path.basename(icon)):
        return icon

    def score(x):
        w = _word(Path(x[1]).stem)
        return (3 if w == want else 2 if w in want else 1 if want in w else 0) if want and len(w) > 1 else 0, -x[0], x[2]
    good = [x for x in exes if not HELPER.search(Path(x[1]).name)]
    best = max(good, key=score, default=None)
    return best[1] if best and (score(best)[0] or len(good) == 1) else icon if exe else ""


def _licence_file(path):
    try:
        with open(path, "rb") as f:
            text = f.read(6000).decode("utf-8", "replace")
    except OSError:
        return ""
    if "Electron contributors" in text or "Chromium Authors" in text:  # a part it's built with, not the app
        return ""
    return next((n for n, rx in FILES if re.search(rx, text, re.I)), "")


def kind_of(licence):
    """open / free / paid / closed / "" for a licence as winget or a licence file names it."""
    low = licence.lower()
    if re.search(r"commercial|shareware|trial|\bpaid\b|subscription", low) and not OPEN.search(licence):
        return "paid"
    if OPEN.search(licence) or "open source" in low:
        return "open"
    if "freeware" in low or re.search(r"\bfree\b", low):
        return "free"
    return "closed" if re.search(r"propriet|eula|copyright|all rights|terms|closed", low) else ""


# ---------- what is registered with Windows ----------
def _get(key, sub, name=None):
    try:
        with winreg.OpenKey(key, sub) as k:
            return str(winreg.QueryValueEx(k, name)[0])
    except OSError:
        return None


def _registered():
    """Programs that offer automation, and the links Windows opens with them. About half a second, kept two minutes."""
    if time.monotonic() - _INDEX["t"] < FRESH_S and _INDEX["t"]:
        return _INDEX
    H, com, links = winreg.HKEY_CLASSES_ROOT, [], []

    def names(sub):
        with winreg.OpenKey(H, sub) as r:
            i = 0
            while True:
                try:
                    yield winreg.EnumKey(r, i)
                except OSError:
                    return
                i += 1
    try:
        for c in names("CLSID"):
            cmd = _get(H, rf"CLSID\{c}\LocalServer32")
            if cmd:
                prog = _get(H, rf"CLSID\{c}\VersionIndependentProgID") or _get(H, rf"CLSID\{c}\ProgID") or ""
                if re.search(r"\.Application(\.\d+)*$", prog, re.I):
                    com.append((_norm(cmd), re.sub(r"(\.\d+)+$", "", prog)))
        for n in names(""):
            if n[0] not in ".*{" and _get(H, n, "URL Protocol") is not None:
                cmd = _get(H, rf"{n}\shell\open\command")
                if cmd and not re.search(r"url(\.|-|$)", n, re.I):  # "FirefoxURL-1A2B" is a file type, not a link anyone types
                    links.append((_norm(cmd), n))
    except OSError:
        pass
    _INDEX.update(t=time.monotonic(), com=com, links=links)
    return _INDEX


def _inside(cmd, root):
    return root + "\\" in _norm(cmd)


def _mine(d):
    """A test for paths that are this app's: a Store app can still run from its last version's folder."""
    root, fam = _norm(d["folder"]), d.get("family", "").lower().rsplit("_", 1)
    if len(fam) == 2:
        rx = re.compile(r"\\windowsapps\\" + re.escape(fam[0]) + r"_[^\\]*_" + re.escape(fam[1]) + r"\\")
        return lambda p: bool(rx.search(_norm(p)))
    return lambda p: bool(root) and _inside(p, root)


# ---------- winget ----------
def _winget(*args, timeout=40):
    exe = shutil.which("winget")
    if not exe:
        return ""
    try:
        r = subprocess.run([exe, *args, "--source", "winget", "--disable-interactivity"], capture_output=True, timeout=timeout, creationflags=NOWIN, stdin=subprocess.DEVNULL)
        return r.stdout.decode("utf-8", "replace").replace("\r", "\n")
    except (OSError, subprocess.SubprocessError):
        return ""


def _cells(s):
    """One list item per column on screen: Chinese and Japanese letters take two."""
    return [c for ch in s for c in ([ch, ""] if unicodedata.east_asian_width(ch) in "WF" else [ch])]


def parse_list(text):
    """winget's table -> [(name, id, version, update or "")]. Works in any language: the heading isn't read."""
    lines = [x for x in text.split("\n") if x.strip()]
    rule = next((i for i, x in enumerate(lines) if len(x) > 20 and not x.strip("-─")), None)
    if rule is None:
        return []
    rows = [_cells(x) for x in lines[rule + 1:]]
    ident = re.compile(r"[A-Za-z0-9][\w+-]*(\.[\w+-]+)+$")

    def token(r, p):
        return "".join(r[p:]).split(" ")[0]
    good = lambda r, p: len(r) > p and r[p - 1] == " " and r[p] != " " and ident.match(token(r, p)) and re.search("[A-Za-z]", token(r, p))
    width = max((len(r) for r in rows), default=0)
    best = max(range(1, width), key=lambda p: (sum(bool(good(r, p)) for r in rows), -p), default=0)
    out = []
    for r in rows:
        if best and good(r, best):
            rest = re.sub(r"([<>]) ", r"\1", "".join(r[best:])).split()
            out.append(("".join(r[:best]).strip(), rest[0], rest[1] if len(rest) > 1 else "", rest[2] if len(rest) > 2 and rest[2][0].isdigit() else ""))
    return out


def _known():
    with _LOCK:
        if _WINGET["rows"] is None or time.monotonic() - _WINGET["t"] > 600:
            rows = parse_list(_winget("list"))
            _WINGET.update(t=time.monotonic(), rows=rows or None)
        return _WINGET["rows"] or []


def _catalogue(d, licence_file):
    name, ver = d["name"].casefold(), d["version"]
    hits = [r for r in _known() if r[0].casefold() == name]
    row = next((r for r in hits if r[2] == ver), hits[0] if hits else None)
    lic, where, update = "", "", ""
    if row:
        update = row[3]
        m = LICENCE.search(_winget("show", "--id", row[1], "--exact"))
        lic, where = (m[1].strip()[:80], "winget's catalogue") if m else ("", "")
    if not lic and licence_file:
        lic = _licence_file(licence_file)
        where = "its licence file" if lic else ""
    return {"licence": {"name": lic, "kind": kind_of(lic), "from": where}, "update": update, "catalogue": row[1] if row else ""}


# ---------- the slower parts, each in its own thread ----------
SIGN = r"""
$o=@{status='';signer='';tasks=@()}
if ($env:LANES_EXE) { try { $s=Get-AuthenticodeSignature -LiteralPath $env:LANES_EXE; $o.status=[string]$s.Status
 if ($s.SignerCertificate) { $o.signer=$s.SignerCertificate.GetNameInfo('SimpleName',$false) } } catch {} }
if ($env:LANES_DIR) { $o.tasks=@(Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object { $_.State -ne 'Disabled' } | ForEach-Object { $t=$_
 foreach ($a in $t.Actions) { if ($a.Execute -and [Environment]::ExpandEnvironmentVariables($a.Execute).Trim('"').StartsWith($env:LANES_DIR+'\',[StringComparison]::OrdinalIgnoreCase)) { $t.TaskName; break } } }) }
ConvertTo-Json -InputObject $o -Compress
"""


def _signed(d):
    import system_tools
    r = system_tools.ps(SIGN, timeout=40, env={**os.environ, "LANES_EXE": d["exe"], "LANES_DIR": _norm(d["folder"])})
    state = {"Valid": "yes", "NotSigned": "no"}.get(r["status"], "bad" if r["status"] in ("HashMismatch", "NotTrusted") else "")
    tasks = r.get("tasks") or []
    if d["store"] and state != "yes":  # Windows checks the whole package when it installs one
        state = "package"
    return {"signed": {"state": state, "by": r["signer"] or ""}, "tasks": [str(t) for t in ([tasks] if isinstance(tasks, str) else tasks)]}


def _internet(d):
    import netuse
    r = netuse.usage("30d")
    if r.get("error"):
        return {"net": None}
    own, pack = _mine(d), d.get("family", "").lower()
    mine = [o for o in netuse.ALL.get("30d", []) if own(o["path"] or o["key"]) or pack and o["key"].startswith(pack)]
    return {"net": {"down": sum(o["down"] for o in mine), "up": sum(o["up"] for o in mine)}}


def _running(d):
    """RAM, processor and local ports of the app's programs right now."""
    import psutil
    own, mine = _mine(d), []
    for p in psutil.process_iter(["exe"]):
        if p.info["exe"] and own(p.info["exe"]):
            mine.append(p)
    ram = cpu = 0
    for p in mine:
        try:
            p.cpu_percent()
        except psutil.Error:
            pass
    if mine:
        time.sleep(0.5)
    for p in mine:
        try:
            cpu += p.cpu_percent()
            ram += p.memory_info().rss
        except psutil.Error:
            pass
    pids, ports = {p.pid for p in mine}, set()
    if pids:
        try:
            ports = {c.laddr.port for c in psutil.net_connections("tcp") if c.pid in pids and c.status == "LISTEN"}
        except (psutil.Error, OSError):
            pass
    return {"running": {"n": len(mine), "ram": ram, "cpu": round(cpu / (psutil.cpu_count() or 1), 1)}, "ports": sorted(ports)[:8]}


# ---------- one report ----------
def _manifest(folder):
    """A Store app's own description: command names, links and whether it starts with Windows."""
    try:
        text = Path(folder, "AppxManifest.xml").read_text("utf-8", "replace")
    except OSError:
        return {}
    maker = re.search(r"<PublisherDisplayName>([^<]+)<", text)
    return {"publisher": maker[1] if maker and not maker[1].startswith("ms-resource") else "", "commands": re.findall(r"ExecutionAlias[^>]*\sAlias=\"([^\"]+)\"", text),
            "links": re.findall(r"<\w+:Protocol[^>]*\sName=\"([^\"]+)\"", text), "startup": "windows.startupTask" in text,
            "exe": (re.search(r"<Application [^>]*Executable=\"([^\"]+)\"", text) or ["", ""])[1]}


def _base(app_id):
    a = next((x for x in installed.listing()["apps"] if x["id"] == app_id), None)
    if not a:
        return None, "Windows doesn't list that app any more."
    if a["riot"]:
        return None, "Lanes leaves Riot, anti-cheat and driver software alone, so there's no report."
    d = {k: a[k] for k in ("id", "name", "publisher", "version", "date", "size", "how", "ico")}
    d.update(store=bool(a.get("store")), exe="", commands=[], automation=[], links=[], scripts=[], plugins=[], startup=[], services=[])
    if d["store"]:
        m = _manifest(a["folder"])
        full = app_id.split("|", 1)[1]
        d.update(folder=a["folder"], found="windows", publisher=m.get("publisher") or "", family=full.split("_")[0] + "_" + full.rsplit("_", 1)[-1],
                 commands=[{"name": c, "path": True} for c in m.get("commands", [])][:8], links=m.get("links", [])[:8],
                 startup=[{"name": d["name"], "on": None}] if m.get("startup") else [])
        exe = os.path.normpath(os.path.join(a["folder"], m.get("exe") or "?"))
        d["exe"] = exe if os.path.isfile(exe) else ""
    else:
        e = installed._find(app_id) or {}
        d["folder"], d["found"] = _folder(e, a["name"], a["publisher"])
    if not d["folder"]:
        return (d, ""), ""
    root = _norm(d["folder"])
    exes, d["scripts"], d["plugins"], licence = _files(d["folder"])
    short = lambda ps: [os.path.relpath(p, d["folder"]) for p in ps][:5]
    d["scripts"], d["plugins"] = short(d["scripts"]), short(d["plugins"])
    if not d["store"]:
        d["exe"] = _main_exe(d["name"], installed._icon_path(e.get("icon_raw")), exes, root)
        on_path = {_norm(p) for p in os.environ.get("PATH", "").split(";") if p}
        quiet = lambda p: HELPER.search(Path(p).name) or NOISE.search(Path(p).name)
        cons = [p for depth, p, _ in sorted(exes) if depth < 3 and not quiet(p) and _console(p)]
        for o in on_path:  # small scripts on PATH, the way "code" and "cursor" start
            if _inside(o + "\\", root) or o == root:
                try:
                    cons += [os.path.join(o, x) for x in os.listdir(o) if x.lower().endswith((".cmd", ".bat")) and not quiet(x)]
                except OSError:
                    pass
        cons.sort(key=lambda p: (_norm(os.path.dirname(p)) not in on_path, _word(Path(p).stem) not in _word(d["name"])))
        cons = [p for i, p in enumerate(cons) if Path(p).stem.lower() not in {Path(q).stem.lower() for q in cons[:i]}]
        d["commands"] = [{"name": Path(p).name, "path": _norm(os.path.dirname(p)) in on_path} for p in cons][:8]
        d["more_commands"] = max(0, len(cons) - 8)
        reg = _registered()
        d["automation"] = sorted({n for cmd, n in reg["com"] if _inside(cmd, root)})[:8]
        d["links"] = sorted({n for cmd, n in reg["links"] if _inside(cmd, root)})[:8]
    d["startup"] += [{"name": s["name"], "on": s["on"]} for s in startup.apps() if _inside(s["command"], root)]
    d["services"] = _services(root)
    return (d, licence), ""


def _services(root):
    import psutil
    out = []
    for s in psutil.win_service_iter():
        try:
            if _inside(s.binpath(), root):
                out.append({"name": s.display_name(), "auto": s.start_type() == "automatic"})
        except (psutil.Error, OSError):
            continue
    return out


def report(app_id, fresh=False):
    """The report so far: {..., "loading": [parts still being read]} or {"error"}. The page asks again until none are left."""
    app_id = str(app_id)
    with _LOCK:
        r = _REP.get(app_id)
        if r and (r["loading"] or not fresh and time.monotonic() - r["t"] < FRESH_S):
            return _copy(r)
    got, why = _base(app_id)
    if not got:
        return {"error": why}
    d, licence = got
    parts = {"signed": _signed, "net": _internet, "running": _running, "licence": lambda x: _catalogue(x, licence)}
    r = {"d": d, "loading": set(parts), "t": time.monotonic()}
    with _LOCK:
        for k in [k for k, v in _REP.items() if time.monotonic() - v["t"] > 900]:
            del _REP[k]
        _REP[app_id] = r

    def one(name, fn):
        try:
            got = fn(dict(d))
        except Exception:  # one part Windows wouldn't answer; the page says so for that line
            got = {}
        with _LOCK:
            d.update(got)
            r["loading"].discard(name)
    for name, fn in parts.items():
        threading.Thread(target=one, args=(name, fn), daemon=True, name="app report").start()
    with _LOCK:
        return _copy(r)


def _copy(r):
    return {**r["d"], "loading": sorted(r["loading"])}


def full(app_id, seconds=60):
    """The whole report, for the command line."""
    end = time.monotonic() + seconds
    r = report(app_id)
    while r.get("loading") and time.monotonic() < end:
        time.sleep(0.1)
        r = report(app_id)
    return r


def find(words):
    """Apps whose name matches; an exact name wins."""
    want = " ".join(words.split()).casefold()
    apps = [a for a in installed.listing()["apps"] if not a["riot"]]
    exact = [a for a in apps if a["name"].casefold() == want]
    return exact[:1] or [a for a in apps if want in a["name"].casefold()]


def words(r):
    """The report as plain text."""
    gb = lambda n: f"{n / 2 ** 30:.1f} GB" if n >= 2 ** 30 else f"{n / 2 ** 20:.0f} MB"
    s, lic, run, net = r.get("signed") or {}, r.get("licence") or {}, r.get("running"), r.get("net")
    sign = {"yes": f"signed by {s.get('by')}", "package": "installed by Windows as an app package", "no": "not signed",
            "bad": f"changed after {s.get('by') or 'its maker'} signed it"}.get(s.get("state"), "not known")
    kind = {"open": "open source", "free": "free", "paid": "paid", "closed": "closed source"}.get(lic.get("kind"), "")
    known = r["folder"] or r["store"]
    starts = [x["name"] for x in r["startup"] if x["on"] is not False] + [x["name"] for x in r["services"] if x["auto"]] + r.get("tasks", [])
    out = [r["name"], f"Made by: {r['publisher'] or 'not known'}", f"Version: {r['version'] or 'not known'}" + (f" ({r['update']} is out)" if r.get("update") else ""),
           f"Signature: {sign}", f"Licence: {lic['name']}{f' ({kind})' if kind else ''}, from {lic['from']}" if lic.get("name") else "Licence: not known",
           f"Folder: {r['folder'] or 'not known'}"]
    if known:
        out += [f"Runs by itself: {', '.join(starts) or 'nothing'}",
                "Right now: " + ("not known" if not run else f"{run['n']} process{'es' if run['n'] > 1 else ''}, {gb(run['ram'])} RAM, {run['cpu']}% processor" if run["n"] else "not running"),
                f"Internet, 30 days: {gb(net['down'])} down, {gb(net['up'])} up" if net else "Internet, 30 days: not known"]
    drive = [("Commands", [c["name"] + (" (any terminal)" if c["path"] else "") for c in r["commands"]]), ("Windows automation", r["automation"]), ("Scripts", r["scripts"]),
             ("Plug-ins", r["plugins"]), ("Links", [x + ":" for x in r["links"]]), ("Local ports", [str(p) for p in r.get("ports", [])])]
    got = [f"{k}: {', '.join(v)}" for k, v in drive if v]
    return "\n".join(out + (got or ["What can drive it: " + ("nothing found" if known else "not known")]))
