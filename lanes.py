"""Lanes: queue programs and start them only when there is free RAM.

  py lanes.py daemon                          keep this running in its own window
  py lanes.py run [--heavy] [--mem GB] [--kind NAME] [--cwd DIR] -- <command...>
  py lanes.py claude <repo> [branch] [-- <claude args...>]   new git worktree + Claude session
  py lanes.py status
  py lanes.py cancel <job id>                 drop a job that is still queued
  py lanes.py selftest

Profiles (~/.lanes/profiles.json, edit freely): while a profile is active, and one of its
"trigger" programs runs (or always, if it has no triggers), Lanes pauses its "pause"
programs (even ones you opened yourself) and pushes their RAM out to the page file, raises
its "boost" programs to above-normal CPU priority, keeps "reserve_gb" extra RAM free and
drops other Lanes jobs to low priority. With "pause_heavy_jobs", --heavy jobs are paused
and held in the queue too. All of it is undone when the profile goes off. A triggered
profile (Gaming) switches itself off when its trigger closes. Trigger programs and
NEVER_TOUCH programs are never paused or trimmed (safe with anti-cheat).
"""
import re
import ctypes, json, os, shutil, subprocess, sys, threading, time, uuid
from pathlib import Path
from contextlib import contextmanager, nullcontext
from functools import cache

import psutil

import store, tweaks
import mouse_guard

RESERVE_GB = 4.0          # always keep this much RAM free
GAME_GB = 6.0             # default extra kept free while a profile is on
GAMES = ["valorant-win64-shipping.exe", "cs2.exe", "fortniteclient-win64-shipping.exe", "r5apex.exe",
         "r5apex_dx12.exe", "overwatch.exe", "rocketleague.exe", "eldenring.exe", "league of legends.exe",
         "dota2.exe", "gta5.exe", "gta5_enhanced.exe", "cod.exe", "rainbowsix.exe", "tslgame.exe",
         "marvel-win64-shipping.exe", "deadlock.exe", "cyberpunk2077.exe", "rdr2.exe", "fc25.exe", "fc26.exe",
         "eafc25.exe", "eafc26.exe", "destiny2.exe", "escapefromtarkov.exe", "robloxplayerbeta.exe",
         "helldivers2.exe", "thefinals.exe", "witcher3.exe", "bg3.exe", "starfield.exe"]
# heavy creative apps: boosted by their own mode, paused while gaming (they resume after the game)
APPS_3D = ["blender.exe", "cinema 4d.exe", "3dsmax.exe", "maya.exe", "houdinifx.exe", "houdini.exe",
           "unrealeditor.exe", "unity.exe", "zbrush.exe", "substance 3d painter.exe"]
APPS_MOTION = ["afterfx.exe", "aerender.exe", "cinema 4d.exe", "blender.exe", "photoshop.exe", "illustrator.exe",
               "rive.exe", "cavalry.exe"]
APPS_ANIM = ["blender.exe", "maya.exe", "harmonypremium.exe", "harmonyadvanced.exe", "moho.exe",
             "clipstudiopaint.exe", "animate.exe", "cinema 4d.exe", "3dsmax.exe", "houdinifx.exe", "toonboom.exe"]
APPS_VIDEO = ["adobe premiere pro.exe", "resolve.exe", "vegas.exe", "vegas200.exe", "capcut.exe", "afterfx.exe",
              "mediaencoder.exe", "adobe media encoder.exe", "handbrake.exe"]
APPS_CODE = ["code.exe", "cursor.exe", "windsurf.exe", "devenv.exe", "idea64.exe", "pycharm64.exe", "rider64.exe",
             "webstorm64.exe", "claude.exe", "node.exe", "python.exe", "windowsterminal.exe", "docker desktop.exe"]
APPS_STREAM = ["obs64.exe", "streamlabs obs.exe", "streamlabs desktop.exe", "xsplit.core.exe"]
APPS_MUSIC = ["ableton live 12 suite.exe", "ableton live 12 standard.exe", "ableton live 11 suite.exe", "fl64.exe",
              "reaper.exe", "studio one.exe", "cubase14.exe", "cubase13.exe", "bitwig studio.exe", "logic.exe"]
HEAVY_CREATIVE = sorted(set(APPS_3D + APPS_MOTION + APPS_ANIM + APPS_VIDEO) - {"photoshop.exe", "illustrator.exe"})


CREATIVE_MODES = ("Motion design", "Animation", "3D & Rendering", "Video editing")
CALM_DESC = "Background apps hogging the CPU get lower priority until the mode ends."


def _mode(boost, desc, **kw):
    # a work mode: its apps first on the CPU, the fastest power plan, background apps give up RAM once
    return {"desc": desc, "trigger": [], "pause": [], "boost": boost, "reserve_gb": 0, "pause_heavy_jobs": False,
            "free_ram": True, "power": True, "calm_cpu": False, "dnd": False, **kw}


DEFAULT_PROFILES = {
    "Gaming": {"desc": "Turns on when a game starts, off when it closes. Pauses heavy creative apps, frees RAM, "
                       "fastest power plan, Do Not Disturb, pauses Windows Update and calms CPU-hungry background apps.",
               "trigger": GAMES, "pause": HEAVY_CREATIVE, "boost": [], "reserve_gb": GAME_GB,
               "pause_heavy_jobs": True, "free_ram": True, "power": True, "dnd": True, "calm_cpu": True,
               "pause_updates": True, "purge_standby": True, "auto_games": True, "measure": True, "limit_net": True},
    # the fair "before": same game detection and frame-time measuring, nothing optimized
    "Baseline": {"desc": "Measures your game's frame rate and changes nothing. Play a few rounds in Baseline and "
                         "a few in Gaming, then compare them on the Smoothness tab.",
                 "trigger": GAMES, "pause": [], "boost": [], "reserve_gb": 0, "pause_heavy_jobs": False,
                 "auto_games": True, "measure": True},
    "Code": _mode(APPS_CODE + ["codex.exe","antigravity.exe"], "Prioritize editors, terminals, coding assistants, Node and Python."),
    "Motion design": _mode(APPS_MOTION, "After Effects, Cinema 4D, Blender, Photoshop and Illustrator first. " +
                                        CALM_DESC, calm_cpu=True),
    "Animation": _mode(APPS_ANIM, "Blender, Maya, Toon Boom Harmony, Moho, Clip Studio and Animate first. " +
                                  CALM_DESC, calm_cpu=True),
    "3D & Rendering": _mode(APPS_3D, "Blender, Cinema 4D, 3ds Max, Maya, Houdini, Unreal and Unity first. " +
                                     "Pauses Windows Update so renders aren't interrupted. " + CALM_DESC,
                            pause_updates=True, calm_cpu=True),
    "Video editing": _mode(APPS_VIDEO, "Premiere, DaVinci Resolve, Vegas, CapCut and Media Encoder first. " +
                                       CALM_DESC, calm_cpu=True),
    "Streaming": _mode(APPS_STREAM, "OBS and Streamlabs first, Do Not Disturb, calms CPU-hungry background apps.",
                       dnd=True, calm_cpu=True, pause_updates=True, limit_net=True),
    "Music": _mode(APPS_MUSIC, "Ableton, FL Studio, Reaper, Studio One, Cubase and Bitwig first, Do Not Disturb.",
                   dnd=True),
    "Focus": _mode([], "Nothing interrupts you: Do Not Disturb silences every notification, Windows Update can't "
                       "pop up or restart, and the window you're using comes first.",
                   dnd=True, free_ram=False, power=False, focus=True, pause_updates=True, quiet=True),
    "Battery Saver": _mode([], "Use Windows Energy Saver on battery where available. Hold heavy jobs and lower background CPU priority.",
        power=False, free_ram=False, calm_cpu=True, pause_heavy_jobs=True, energy_saver=True),
    "Meetings": _mode(["ms-teams.exe","teams.exe","zoom.exe","webex.exe","slack.exe","discord.exe"],
        "Prioritize call apps, silence notifications and hold heavy jobs. Choose headphones and a microphone under PC.",
        power=False,free_ram=False,dnd=True,pause_heavy_jobs=True),
    "Local AI": _mode(["ollama.exe","ollama app.exe","lm studio.exe","llama-cli.exe","llama-server.exe","jan.exe"],
        "Prioritize local model runners and free background memory. Heavy model jobs can start.",calm_cpu=True,power=False),
    "Presenting": _mode(["powerpnt.exe","soffice.bin","acrord32.exe","acrobat.exe"],
        "Prioritize your presentation and the active window. Silence notifications and hold heavy jobs.",
        focus=True,dnd=True,power=False,free_ram=False,pause_heavy_jobs=True),
    "Photo Editing": _mode(["photoshop.exe","lightroom.exe","lightroomclassic.exe","captureone.exe","photo.exe","gimp-3.0.exe"],
        "Prioritize photo editors, free background memory and lower CPU priority for busy background apps.",calm_cpu=True),
}
# limit_net: during the mode these sync and torrent apps are paused (their downloads and uploads stop; nothing
# else needs them mid-game), and the apps in NET_CAP may upload at most net_cap_mbps (Windows QoS, admin tweaks).
# Windows can only cap what a PC sends, not what it receives, so launchers' downloads are left to their own
# "no downloads while playing" setting (Steam, Epic and Battle.net have it on by default).
NET_PAUSE = ["qbittorrent.exe", "utorrent.exe", "bittorrent.exe", "transmission-qt.exe", "deluge.exe",
             "tixati.exe", "vuze.exe"]
# Cloud-sync apps are never paused, only upload-capped: Desktop and Documents are often cloud folders, and a
# frozen sync app hangs every program that opens a file there (Explorer included).
CLOUD_SYNC = ("onedrive.exe", "dropbox.exe", "googledrivefs.exe", "megasync.exe", "iclouddrive.exe", "box.exe")
NET_CAP = ["steam.exe", "epicgameslauncher.exe", "battle.net.exe", "agent.exe", "eadesktop.exe", "upc.exe",
           "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "opera_gx.exe", *CLOUD_SYNC]
NET_CAP_MBPS = 2
RENAMED = {"Claude": "Code", "Coding": "Code", "Rendering": "3D & Rendering"}  # older profile names
# never lowered by calm_cpu: audio, streaming and voice chat stutter when starved
CALM_SKIP = ("audiodg.exe", "obs64.exe", "obs32.exe", "discord.exe", "streamlabs obs.exe", "nvcontainer.exe",
             "lanes.exe", "streamlabs desktop.exe", "xsplit.core.exe", "nvidia broadcast.exe", "voicemeeter.exe",
             "voicemeeterpro.exe", "voicemeeter8.exe", "voicemeeter8x64.exe", "steelseriessonar.exe", "wavelink.exe",
             "ts3client_win64.exe", "teamspeak.exe", "mumble.exe", "zoom.exe", "teams.exe", "ms-teams.exe",
             "skype.exe", "slack.exe", "spotify.exe", "vrserver.exe", "vrcompositor.exe", "vrmonitor.exe",
             "vrdashboard.exe", "ovrserver_x64.exe", "oculusclient.exe", "virtualdesktop.streamer.exe",
             "parsecd.exe", "sunshine.exe", "moonlight.exe")
CALM_PCT = 10  # a background app over this % of the whole CPU counts as a hog
# never paused, trimmed or re-prioritised, whatever happens: Riot Client, Vanguard anti-cheat, Valorant,
# and Windows parts whose freezing would hang the desktop
NEVER_TOUCH = ("riot", "vgc", "vgtray", "vgk", "vgm", "valorant", "csrss", "dwm", "winlogon", "lsass",
               "services", "smss", "wininit", "system", "explorer", "svchost")
DEFAULT_GB = {"claude": 1.0, "blender": 4.0}   # first-run guesses; Lanes learns real peaks
FALLBACK_GB = 2.0
TICK = 2.0

HOME = Path(os.environ.get("LANES_HOME") or Path.home() / ".lanes")  # LANES_HOME: tests use their own folder
QUEUE = HOME / "queue"
STATE = HOME / "state.json"
STATS = HOME / "stats.json"
PROFILES = HOME / "profiles.json"
MOUSE = HOME / "mouse"                  # Raw Accel settings files: <profile>.json, everyday.json
MOUSE_RESTORE = MOUSE / "_restore.json"  # what the mouse was before a profile changed it
RA_DIR_FILE = HOME / "rawaccel_dir.txt"
RA_SCRIPT = Path(__file__).resolve().with_name("rawaccel.ps1")
GB = 1024 ** 3
STOP = threading.Event()  # set by the UI's Stop button
ACTIVE = None              # name of the profile switched on (UI: Activate button), or None
FOCUS = threading.Event()  # boost whichever app's window is in front
MODE_HOOKS = []  # f(old, new) for each change of the mode that is on; the app adds the per-mode monitor look
ON_MODE = [None]
_HOOK_LOCK = threading.RLock()
_MODE_TICKET = [None]


def mode_changed(old, new, wait=False):
    """Run the mode hooks off the loop's thread (a monitor takes seconds to answer); wait=True as Lanes stops."""
    ticket = object()
    _MODE_TICKET[0], ON_MODE[0] = ticket, new
    def run():
        with _HOOK_LOCK:
            apply_hooks()
    def apply_hooks():
        for f in list(MODE_HOOKS):
            if _MODE_TICKET[0] is not ticket or ON_MODE[0] != new:
                return
            try:
                f(old, new)
            except Exception as e:
                log(f"mode hook: {e!r}")
    if wait:
        run()
    else:
        threading.Thread(target=run, daemon=True).start()
ONE_MATCH = True           # a triggered profile switches off when its trigger closes; the CLI daemon stays on
VIB_NOW = None             # {"app", "level", "desktop"} while per-app vibrance is applied


def _key(path):
    """Settings that live in lanes.db rather than a file (their old file names are kept as handles)."""
    return {PROFILES: "profiles", VIBRANCE: "vibrance", HOME / "ui.json": "ui"}.get(Path(path))


def load(path, default):
    if _key(path):
        return store.get(_key(path), default)
    for file in (path, path.with_suffix(".undo")) if path == STATE else (path,):
        try:
            value = json.loads(file.read_text())
            if path != STATE:
                return value
            if (isinstance(value, dict) and "daemon_pid" in value
                    and (value["daemon_pid"] is None or type(value["daemon_pid"]) is int)
                    and isinstance(value.get("paused", []), list)
                    and all(value.get(k) is None or isinstance(value[k], dict)
                            for k in ("session", "tweaks", "owners", "boosted", "calmed"))):
                return value
        except (OSError, ValueError, RecursionError):
            pass
    return default


def save(path, data):
    if _key(path):
        return store.put(_key(path), data)
    if path == STATE:
        data = dict(data, daemon_pid=data.get("daemon_pid"))
        if _MODE_IDS:
            data["owners"] = dict(_MODE_IDS)
        if _DAEMON_BORN[0] and data["daemon_pid"] == os.getpid():
            data["daemon_born"] = _DAEMON_BORN[0]
    _replace_json(path, json.dumps(data, indent=1))
    if path == STATE:
        # Keep the recovery fields independently of the frequently rewritten dashboard.
        note = {k: data[k] for k in ("daemon_pid","daemon_born","profile","tweaks","paused","boosted",
                                      "calmed","owners","vibrance") if k in data}
        session = data.get("session") or {}
        note["session"] = {k: session[k] for k in ("mouse","measuring") if session.get(k)}
        text = json.dumps(note)
        if _LAST_UNDO[0] != (path, text):
            _replace_json(path.with_suffix(".undo"), json.dumps(dict(note, t=data.get("t"))))
            _LAST_UNDO[0] = (path, text)


_LAST_UNDO = [None]
_DAEMON_BORN = [None]
_MODE_IDS = {}


def _replace_json(path, text):
    tmp = path.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(text)
        for i in range(10):
            try:
                return os.replace(tmp, path)
            except PermissionError:
                if i == 9:
                    raise
                time.sleep(0.05)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


ENGINE_LOG = HOME / "engine.log"
_LOGGED = [None, 0.0]


def log(msg):
    """Engine trouble goes to ~/.lanes/engine.log: the window's exe has no console, so print() alone is lost.
    The same message is written at most once a minute and the file keeps its last 100 KB."""
    print(msg)
    now = time.time()
    if msg == _LOGGED[0] and now - _LOGGED[1] < 60:
        return
    _LOGGED[:] = [msg, now]
    try:
        HOME.mkdir(parents=True, exist_ok=True)
        if ENGINE_LOG.exists() and ENGINE_LOG.stat().st_size > 200_000:
            ENGINE_LOG.write_text(ENGINE_LOG.read_text(encoding="utf-8", errors="replace")[-100_000:], encoding="utf-8")
        with open(ENGINE_LOG, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except OSError:
        pass


def migrate(data):
    """Older profiles.json -> the activity modes, keeping the user's added games, mouse curves and own profiles."""
    out = {name: dict(p) for name, p in DEFAULT_PROFILES.items()}
    for name, p in data.items():
        new = RENAMED.get(name, name)
        if new not in DEFAULT_PROFILES:
            out[name] = p  # a profile the user made: untouched
            continue
        if p.get("rawaccel"):
            out[new]["rawaccel"] = p["rawaccel"]
        if new == "Gaming":
            out[new]["trigger"] = sorted({t.lower() for t in out[new]["trigger"] + p.get("trigger", [])})
    return out


def edit_profiles_file():
    """Edit modes: write the modes to profiles.json for a text editor; saving it brings the edit back in."""
    HOME.mkdir(parents=True, exist_ok=True)
    PROFILES.write_text(json.dumps(profiles(), indent=1))
    return PROFILES


@store.one()
def profiles():
    try:  # an edit made in profiles.json (Edit modes) is newer than the database: take it in
        if PROFILES.stat().st_mtime > store.updated("profiles") + 1:
            edited = json.loads(store.text_of(PROFILES))
            if isinstance(edited, dict) and edited:
                store.put("profiles", edited)
    except (OSError, ValueError):
        pass  # no file, or a typo mid-edit: keep what the database has
    data = load(PROFILES, None)
    if data is None:
        save(PROFILES, DEFAULT_PROFILES)
        data = DEFAULT_PROFILES
    if isinstance(data, dict):  # before anything below reads it: a hand-edit with a wrong type in it
        data = _valid_profiles(data)
    if isinstance(data, dict) and data and "Baseline" not in data:  # a file from before the current modes
        data = migrate(data)
        save(PROFILES, data)
    changed = False
    for name in ("Gaming", "Streaming"):  # 1.4: network limiter, on by default in these two
        if isinstance(data, dict) and isinstance(data.get(name), dict) and "limit_net" not in data[name]:
            data[name]["limit_net"] = True
            changed = True
    if changed:
        save(PROFILES, data)
    if isinstance(data, dict) and not store.get("mig_160_calm"):  # 1.6.1: creative modes calm CPU hogs too
        for name in CREATIVE_MODES:
            p = data.get(name)
            if isinstance(p, dict) and not p.get("calm_cpu"):
                p["calm_cpu"] = True
                if CALM_DESC not in p.get("desc", ""):
                    p["desc"] = (p.get("desc", "").rstrip() + " " + CALM_DESC).strip()
        store.put("mig_160_calm", True)
        save(PROFILES, data)
    if isinstance(data,dict) and data and not store.get("added_modes_122"):
        for preset in ("Battery Saver","Meetings","Local AI","Presenting","Photo Editing"):
            if not any(n.casefold()==preset.casefold() for n in data):
                data[preset]=dict(DEFAULT_PROFILES[preset])
        save(PROFILES,data)
        store.put("added_modes_122",True)
    focus = data.get("Focus") if isinstance(data, dict) else None
    if isinstance(focus, dict) and not focus.get("quiet"):  # 1.3: Focus also stops update pop-ups and restarts
        focus.update(pause_updates=True, quiet=True, desc=DEFAULT_PROFILES["Focus"]["desc"])
        save(PROFILES, data)
    # a typo while editing must not wipe the file: fall back to defaults without saving
    return (_valid_profiles(data) if isinstance(data, dict) else None) or DEFAULT_PROFILES


def _valid_profiles(data):
    """The profiles as the engine can safely use them. A hand-edited file with the wrong kind of value (a word
    where a list belongs, text for a number) would otherwise fail every tick. Only the bad value is replaced."""
    out = {}
    for name, p in data.items():
        if not isinstance(name, str) or not isinstance(p, dict):
            continue
        q = dict(p)
        for k in ("trigger", "pause", "boost"):
            v = q.get(k)
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                q[k] = [x for x in v if isinstance(x, str)] if isinstance(v, list) else []
        if any(x.lower() in CLOUD_SYNC for x in q["pause"]):  # never frozen: see CLOUD_SYNC
            q["pause"] = [x for x in q["pause"] if x.lower() not in CLOUD_SYNC]
        for k in ("pause_updates", "power", "pause_heavy_jobs", "limit_net"):
            if isinstance(q.get(k), str) and q[k].strip().lower() in ("false", "no", "off", "0", ""):
                q[k] = False  # typed as text by hand: a word is never a yes
        r = q.get("reserve_gb", 0)
        if isinstance(r, bool) or not isinstance(r, (int, float)) or not 0 <= r <= 256:
            q["reserve_gb"] = 0
        if not isinstance(q.get("desc", ""), str):
            q["desc"] = ""
        out[name] = q
    return out


_RA_LEGACY = r"F:\Downloads\RawAccel_v1.6.1\RawAccel"  # what Lanes before 1.7 assumed when no folder was chosen


RA_VERSION = "1.6.1"
RA_BUNDLE = Path(__file__).resolve().with_name("rawaccel")  # Raw Accel's release files, unchanged (MIT licence)
RA_FILES = ("installer.exe", "uninstaller.exe", "rawaccel.exe", "wrapper.dll", "Newtonsoft.Json.dll", "writer.exe",
            "LICENSE", "ReadMe.md", "driver/rawaccel.sys")
RA_SYS = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "drivers" / "rawaccel.sys"


_SAME = {}  # both files' size and time -> were they equal: read in full once, and again when either changes


def _same_file(a, b):
    try:
        x, y = a.stat(), b.stat()
        if x.st_size != y.st_size:
            return False
        mark = (x.st_size, x.st_mtime_ns, x.st_ctime_ns, y.st_mtime_ns, y.st_ctime_ns)
        if _SAME.get((a, b), (None,))[0] != mark:
            _SAME[a, b] = mark, a.read_bytes() == b.read_bytes()
        return _SAME[a, b][1]
    except OSError:
        return False


def ra_bundle():
    """Lanes' own copy of Raw Accel, in HOME (the one-file exe unpacks to a folder that goes when Lanes closes).
    Copied again whenever a file differs from what this Lanes carries. None if this Lanes carries none."""
    if not all((RA_BUNDLE / f).exists() for f in RA_FILES):
        return None
    dst = HOME / f"rawaccel-{RA_VERSION}"
    try:
        for f in RA_FILES:
            src, out = RA_BUNDLE / f, dst / f
            if not _same_file(src, out):
                out.parent.mkdir(parents=True, exist_ok=True)
                tmp = out.with_name(out.name + ".new")
                tmp.write_bytes(src.read_bytes())
                os.replace(tmp, out)
    except OSError:
        pass  # a file in use (Raw Accel's app open from the copy): the copy that is there still works if complete
    return dst if all((dst / f).exists() for f in RA_FILES) else None


def driver_state():
    """Raw Accel's driver on this PC: "missing", "same" (the version Lanes carries) or "other"."""
    if not RA_SYS.exists():
        return "missing"
    return "same" if _same_file(RA_SYS, RA_BUNDLE / "driver" / "rawaccel.sys") else "other"


def ra_dir():
    """Folder holding Raw Accel's wrapper.dll. Lanes' own copy, unless this PC has another Raw Accel version
    installed and its folder was chosen in the Mouse tab (that wrapper matches that driver). None if neither."""
    own = ra_bundle()
    chosen = _ra_chosen()
    if own and (chosen is None or driver_state() != "other"):
        return own
    return chosen or own


def _ra_chosen():
    d = store.get("rawaccel_dir")
    if not d and not store.get("mig_170_ra"):  # once: a PC that worked on the old built-in default keeps working
        store.put("mig_170_ra", True)
        if (Path(_RA_LEGACY) / "wrapper.dll").exists():
            d = _RA_LEGACY
            store.put("rawaccel_dir", d)
    if not d or not isinstance(d, str):
        return None
    d = Path(d)
    return d if (d / "wrapper.dll").exists() else None


def faceit_running():
    """Use the same fail-closed decision for labels and mouse writes."""
    return mouse_guard.blocked()


FACEIT_NO = mouse_guard.FACEIT_NO
_CURVE_LOCK = threading.RLock()
_CURVE_WAITING = threading.Event()


def ra(cmd, file=None, extra=None):
    """Run the Raw Accel bridge; returns its output, raises RuntimeError with Raw Accel's message.
    Nothing is sent to the driver while FACEIT runs: Raw Accel is not on FACEIT's list of allowed programs."""
    if cmd not in ("read", "curve", "check", "limits", "apply"):
        raise RuntimeError("Unknown mouse driver command.")
    d = ra_dir()
    if not d:
        raise RuntimeError("Mouse driver folder not set (the one with rawaccel.exe and wrapper.dll)")
    if cmd == "apply" and driver_state() == "missing":
        raise RuntimeError("The Lanes Mouse driver isn't installed. Install it from the Mouse tab, then restart.")
    if cmd == "apply":
        mouse_guard.check()
    args = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(RA_SCRIPT), str(d), cmd]
    r = subprocess.run(args + ([str(file)] if file else []) + ([str(extra)] if extra else []), capture_output=True,
                       text=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
    if r.returncode == 3:
        raise mouse_guard.Blocked(r.stderr.strip() or mouse_guard.UNKNOWN)
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or f"Mouse driver bridge failed ({r.returncode})")
    return r.stdout


def mouse_save(name):
    """Save the mouse settings active right now as <name>.json; a profile name also points the profile at it."""
    if not isinstance(name, str) or not name.strip() or name.startswith("_") or name[-1] in ". " or re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
        raise RuntimeError("That name can't be used for a file.")
    MOUSE.mkdir(parents=True, exist_ok=True)
    f = MOUSE / f"{name}.json"
    cfg = ra("read")
    f.write_text(cfg)
    store.put(f"mouse:{name}", cfg)  # the curve itself is remembered too, in case the file goes
    profs = profiles()
    if name in profs:
        profs[name]["rawaccel"] = str(f)
        save(PROFILES, profs)
    return f


def game_mouse(game):
    """Saved curve for one game (Mouse tab > Per game), or None."""
    if not game:
        return None
    f = MOUSE / f"game-{game}.json"
    if not f.exists() and store.get(f"mouse:game-{game}"):
        MOUSE.mkdir(parents=True, exist_ok=True)
        f.write_text(store.get(f"mouse:game-{game}"))
    return f if f.exists() else None


def _curve_value(text):
    try:
        cfg = json.loads(text)
        if not isinstance(cfg, dict):
            raise ValueError
        return cfg
    except (ValueError, RecursionError):
        raise RuntimeError("The mouse curve could not be verified.") from None


def mouse_on(file):
    with _CURVE_LOCK:
        mouse_guard.check()
        if MOUSE_RESTORE.exists():
            mouse_off()  # finish any pending recovery before a second change
        before = ra("read")
        _curve_value(before)
        requested = Path(file).read_text()
        _curve_value(requested)
        MOUSE.mkdir(parents=True, exist_ok=True)
        # Apply the exact data recorded here even if the user edits the source.
        expected = MOUSE_RESTORE.with_name("_applied.json")
        _replace_json(expected, requested)
        _replace_json(MOUSE_RESTORE, before)
        ra("apply", expected)


def mouse_off():
    with _CURVE_LOCK:
        if not MOUSE_RESTORE.exists():
            _CURVE_WAITING.clear()
            return
        expected = MOUSE_RESTORE.with_name("_applied.json")
        _CURVE_WAITING.set()
        mouse_guard.check()
        # Don't write on a later attempt if the user took control meanwhile.
        # There is no proof that a legacy snapshot still belongs to the live
        # curve. Preserve it for inspection without applying it over a user edit.
        if not expected.exists():
            backup = MOUSE_RESTORE.with_name(f"_legacy-{uuid.uuid4().hex}.json")
            MOUSE_RESTORE.rename(backup)
            _CURVE_WAITING.clear()
            log(f"Could not verify the previous mouse curve. Original retained in {backup.name}.")
            return
        before = _curve_value(MOUSE_RESTORE.read_text())
        current = _curve_value(ra("read"))
        if current != before:
            if current != _curve_value(expected.read_text()):
                log("Leaving the manually changed mouse curve in place.")
            else:
                ra("apply", MOUSE_RESTORE)
                if _curve_value(ra("read")) != before:
                    raise RuntimeError("The mouse curve restore was not confirmed.")
        MOUSE_RESTORE.unlink()
        expected.unlink(missing_ok=True)
        _CURVE_WAITING.clear()


def _startup_curve():
    # A pending undo takes precedence over the everyday default, including
    # when protected detection temporarily prevents the undo.
    if MOUSE_RESTORE.exists():
        mouse(mouse_off)
    elif (MOUSE / "everyday.json").exists():
        mouse(ra, "apply", MOUSE / "everyday.json")


def _retry_mouse():
    import mode_devices
    pending_devices = mode_devices.waiting.is_set()
    if not (_CURVE_WAITING.is_set() or pending_devices) or mouse_guard.blocked():
        return
    if _CURVE_WAITING.is_set():
        mouse(mouse_off)
    if pending_devices:
        try:
            mode_devices.retry_pending()
        except Exception as exc:
            log(f"Pending mouse recovery: {exc!r}")


VIBRANCE = HOME / "vibrance.json"


def vib_cfg():
    cfg = load(VIBRANCE, None)
    if not isinstance(cfg, dict):
        try:
            import vibrance
            now = vibrance.get(vibrance.displays()[0])
        except (OSError, IndexError):
            now = None  # the driver isn't ready yet, or there is none: ask again next time
        cfg = {"enabled": False, "windows": now or 0, "apps": {"valorant-win64-shipping.exe": 63}}  # start from whatever the PC uses today
        if now is not None:
            HOME.mkdir(parents=True, exist_ok=True)
            save(VIBRANCE, cfg)
    if cfg.get("screens") not in ("all", "game", "main"):
        cfg["screens"] = "all"  # which screens get a game's level
    cfg["fullscreen_only"] = bool(cfg.get("fullscreen_only"))
    if not isinstance(cfg.get("res"), dict):
        cfg["res"] = {}  # exe -> {"w", "h", "hz"}: the resolution while that game is in front
    if not isinstance(cfg.get("apps"), dict):
        cfg["apps"] = {}
    if cfg.get("desktop") not in ("normal", "custom"):
        cfg["desktop"] = "custom"  # "normal": games only, the desktop keeps the driver's normal colours
    return cfg


_NAMES = [0.0, {}]


def front_name(pid):
    """The exe name of a process, from Windows' process list: the process itself is never opened (Lanes doesn't
    touch Riot Vanguard or a game). The list is read again only for a process it hasn't seen, at most every 2 s."""
    names = _NAMES[1]
    if pid not in names and time.monotonic() - _NAMES[0] > 2:
        try:
            _NAMES[:] = [time.monotonic(), {p: str(v[0]).lower() for p, v in _snapshot().items()}]
        except Exception:
            _NAMES[0] = time.monotonic()
        names = _NAMES[1]
    return names.get(pid, "")


def _desktop_level(cfg):
    return 0 if cfg.get("desktop") == "normal" else cfg.get("windows", 0)


def vib_target(cfg, name, screen, main, full):
    """What the screens should show for the window in front: (level, screens with that level or None for every
    screen, resolution or None, screen for the resolution). Pure, so the tests can walk every case."""
    desk = _desktop_level(cfg)
    game = name and (name in cfg["apps"] or name in cfg["res"]) and (full or not cfg["fullscreen_only"])
    if not game:
        return desk, None, None, None
    level = cfg["apps"].get(name, desk)
    where = {"all": None, "game": frozenset([screen]) if screen else None,
             "main": frozenset([main]) if main else None}[cfg["screens"]]
    res = cfg["res"].get(name)
    return level, where, (res if isinstance(res, dict) else None), screen


def vibrance_loop():
    """Per-app vibrance and resolution: the game in front gets its level (on the screens chosen) and its resolution;
    everything else the desktop level and the screen's own resolution."""
    import gamescreen
    try:
        import vibrance
        vibrance.displays()
        vib_ok = True
    except (ImportError, OSError) as e:
        print(f"vibrance off: {e}")
        vib_ok = False
    gamescreen.restore_all()  # a resolution left from a crash
    last, res_on, res_failed = None, None, None
    global VIB_NOW
    cfg, seen, read_at = None, None, 0.0
    while not STOP.wait(0.3):
        try:
            if seen != store.WRITES[0] or time.monotonic() - read_at > 3:  # three seconds: another process may have saved
                seen, read_at = store.WRITES[0], time.monotonic()
                cfg = vib_cfg()
        except Exception as e:  # a settings hiccup must not end the thread with a game's level left on screen
            log(f"vibrance settings: {e!r}")
            continue
        if not isinstance(cfg, dict):
            continue
        name, want, res, res_dev = "", None, None, None
        if cfg.get("enabled"):
            try:
                name = front_name(foreground_pid())
                screen, _, full = gamescreen.window_screen()
                main = gamescreen.primary() if cfg["screens"] == "main" else None
                level, where, res, res_dev = vib_target(cfg, name, screen, main, full)
                want = (level, where, _desktop_level(cfg))
            except Exception as e:
                log(f"vibrance front: {e!r}")
                continue
        elif last is not None or res_on:
            want = (_desktop_level(cfg), None, _desktop_level(cfg))
        # resolution: put the old one back first, then the game's
        key = (res_dev, tuple(sorted(res.items()))) if res and res_dev else None
        if res_on and res_on != key:
            try:
                if gamescreen.restore(res_on[0]):
                    res_on = None
            except OSError as e:
                log(f"restore resolution: {e}")
        if key and not res_on and key != res_failed:
            try:
                gamescreen.apply(res_dev, res)
                res_on, res_failed = key, None
            except (OSError, ValueError) as e:
                res_failed = key  # don't try again every 0.3 s; leaving and coming back tries again
                log(f"game resolution: {e}")
        if not key:
            res_failed = None
        if vib_ok and want is not None and want != last:
            try:
                level, where, desk = want
                if where is None:
                    vibrance.set_all(level)
                else:
                    vibrance.set_screens(level, where, desk)
                last = want if cfg.get("enabled") else None
                VIB_NOW = {"app": name, "level": level, "desktop": desk} if last is not None and level != desk else None
            except Exception as e:
                last = ()  # a partial write needs a retry, or a reset if we stop now
                log(f"vibrance: {e!r}")
    gamescreen.restore_all()
    if vib_ok and last is not None:
        try:
            vibrance.set_all(_desktop_level(vib_cfg()))
        except OSError:
            pass


def mouse(fn, *a):
    try:
        fn(*a)
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as e:  # a mouse hiccup must not stop Lanes
        print(f"mouse: {e}")


def estimate(job, stats):
    if job.get("mem_gb"):
        return float(job["mem_gb"])
    return stats.get(job["kind"], DEFAULT_GB.get(job["kind"], FALLBACK_GB))


def base_reserve(total_bytes=None):
    """RAM always kept free: RESERVE_GB, or a quarter of the PC's RAM where that is less (an 8 GB PC keeps 2)."""
    if total_bytes is None:
        total_bytes = psutil.virtual_memory().total
    return min(RESERVE_GB, total_bytes / GB * 0.25)


def _job_ok(j, stem=None):
    """Is this a queue file Lanes can run? Its id must be its file name: the file is deleted by id once started."""
    return (isinstance(j, dict) and isinstance(j.get("id"), str) and (stem is None or j["id"] == stem)
            and isinstance(j.get("kind"), str) and isinstance(j.get("created"), (int, float))
            and not isinstance(j.get("created"), bool)
            and isinstance(j.get("cmd"), list) and bool(j["cmd"]) and all(isinstance(c, str) and c for c in j["cmd"])
            and (j.get("mem_gb") is None or (type(j["mem_gb"]) in (int, float) and 0 <= j["mem_gb"] <= sys.float_info.max))
            and (j.get("adapter") is None or (isinstance(j.get("adapter"),str)
                 and bool(re.fullmatch("[a-f0-9]{4}:[a-f0-9]{4}:[a-f0-9]{8}",j["adapter"])) and bool(j.get("video_gb"))))
            and (j.get("video_gb") is None or (type(j["video_gb"]) in (int,float) and 0.1<=j["video_gb"]<=1024))
            and (j.get("cwd") is None or isinstance(j["cwd"], str)))


def queue_read():
    """The waiting jobs. A file that isn't a job (damaged, hand-made) is moved to queue\bad instead of failing
    every tick and holding up the jobs behind it."""
    out = []
    for f in QUEUE.glob("*.json"):
        try:
            j = json.loads(f.read_text())
        except OSError:
            continue  # a sharing violation doesn't mean the job is damaged
        except (ValueError, RecursionError):
            j = None
        if _job_ok(j, f.stem):
            j["heavy"] = bool(j.get("heavy"))
            out.append(j)
            continue
        try:
            if time.time() - f.stat().st_mtime > 5:  # not one being written this second
                (QUEUE / "bad").mkdir(exist_ok=True)
                os.replace(f, QUEUE / "bad" / f.name)
                log(f"queue: {f.name} is not a job Lanes can run; moved to queue\\bad")
        except OSError:
            pass
    return out


def video_free():
    import hw
    try:
        s=hw.gpu()
        if not s or not s.get("vram_total"):
            return None
        if not s.get("luid") and s.get("vendor")!="NVIDIA" and len(hw.gpus())!=1:
            return None  # No unambiguous binding from Windows counters to multiple adapters.
        total=float(s["vram_total"])
        used=float(s["vram_used"])
        if 0<=used<=total:
            return dict(total=round(total,2),free=int((total-used)*100)/100,name=s.get("name","GPU"))
    except (TypeError,ValueError,KeyError,OSError,AttributeError):
        return None

def video_reservations(running):
    reserved={}
    now=time.time()
    for j in running:
        if j.get("video_gb") and now-j.get("started",0)<30:
            key=j.get("adapter") or ""
            reserved[key]=reserved.get(key,0)+j["video_gb"]
    return reserved


def pick(queued, avail_gb, game, stats, extra_gb=GAME_GB, hold_heavy=True, pending_video=0):
    """Next job to start, or None. FIFO; heavy jobs wait out a profile that pauses them."""
    reserve = base_reserve() + (extra_gb if game else 0)
    for job in sorted(queued, key=lambda j: j["created"]):
        if game and hold_heavy and job.get("heavy"):
            continue
        if estimate(job,stats)+reserve>avail_gb:
            return None
        if job.get("video_gb"):
            import graphics_cards
            key=job.get("adapter")
            snapshot=graphics_cards.available(key) if key else video_free()
            reserved=pending_video
            if isinstance(reserved,dict):
                # Unspecified jobs may run on any adapter.
                reserved=(reserved.get("",0)+reserved.get(key,0)) if key else sum(reserved.values())
            if not snapshot or snapshot["free"]-reserved<job["video_gb"]:
                continue  # A GPU wait must not block unrelated CPU-only jobs.
        return job
    return None


def tree(pid):
    try:
        p = psutil.Process(pid)
        return [p] + p.children(recursive=True)
    except psutil.Error:
        return []


_JOB_PROCS = {}  # keep the launch handle until exit, even if Windows can't list the process yet


def job_tree(job, tracking=False):
    """Only the launched process and its children. None means retry on the next tick."""
    child = _JOB_PROCS.get(job["id"])
    if child and child.poll() is not None:
        return []
    try:
        p = psutil.Process(job["pid"])
        born = p.create_time()
        if child and child.poll() is not None:
            return []
        if child and tracking:
            job.setdefault("born", born)
        if not child and job.get("born") != born:  # our own launch handle keeps the number from being reused
            return []
        return [p] + p.children(recursive=True)
    except psutil.NoSuchProcess:
        if not child or child.poll() is not None:
            return []
    except psutil.Error:
        pass
    return None if tracking else []


def tree_gb(procs):
    total = 0
    for p in procs:
        try:
            total += p.memory_info().rss
        except psutil.Error:
            pass
    return total / GB


def apply(procs, fn):
    for p in procs:
        try:
            fn(p)
        except psutil.Error:
            pass


def set_priority(job, game, saved=None):
    # A queued job can outlive the daemon. Close the mode like any other priority change.
    if not game:
        return
    todo = []
    for p in job_tree(job):
        try:
            if not protected(p) and p.nice() == psutil.NORMAL_PRIORITY_CLASS:
                todo.append(p)
        except psutil.Error:
            pass
    for p in _record_processes(todo, "boosted", psutil.BELOW_NORMAL_PRIORITY_CLASS):
        try:
            p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
            _MODE_PRIO[p.pid] = psutil.NORMAL_PRIORITY_CLASS
            if saved is not None:
                saved[p.pid] = psutil.NORMAL_PRIORITY_CLASS
        except psutil.Error:
            pass


def by_name():
    """{lowercase exe name: [pids]} for everything running."""
    names = {}
    for p in psutil.process_iter(["name"]):
        names.setdefault((p.info["name"] or "").lower(), []).append(p.pid)
    return names


def named_pids(names, wanted):
    """Every pid of the wanted apps and their child processes. One process-table read for all of them: walking
    each instance with tree() re-reads the whole table per instance, which took 5+ s with 100+ node/python."""
    roots = {pid for n in wanted for pid in names.get(n.lower(), [])}
    if not roots:
        return set()
    kids = {}
    try:  # psutil's own one-shot {pid: parent} table (what Process.children uses); public ppid() rescans per process
        pairs = psutil._ppid_map().items()
    except (AttributeError, OSError):
        return {p.pid for r in roots for p in tree(r)}
    for pid, ppid in pairs:
        if ppid and ppid != pid:
            kids.setdefault(ppid, []).append(pid)
    out, todo = set(), list(roots)
    while todo:
        pid = todo.pop()
        if pid not in out:
            out.add(pid)
            todo.extend(kids.get(pid, ()))
    return out


# auto-detect: an app in front of you that lives in a game library folder is a game, whatever its name
GAME_DIRS = ("\\steamapps\\common\\", "\\epic games\\", "\\riot games\\", "\\xboxgames\\", "\\gog galaxy\\games\\",
             "\\gog games\\", "\\ea games\\", "\\electronic arts\\", "\\ubisoft game launcher\\games\\",
             "\\rockstar games\\", "\\battle.net\\games\\", "\\games\\")
# launchers, lobbies and tools that live in those folders but are not the game
NOT_GAMES = ("launcher", "client", "riot", "steam", "crash", "report", "update", "install", "setup", "redist",
             "helper", "service", "overlay", "wallpaper", "vrserver", "vrmonitor", "anticheat", "easyanticheat",
             "beservice", "battleye", "uninst", "unins000", "cef", "webview", "editor", "modmanager", "config",
             "blender", "krita", "aseprite", "godot", "obs", "substance", "painter", "designer", "sdk", "soundpad",
             "vtube", "voicemod", "discord", "davinci", "resolve", "gimp", "inkscape", "unity", "unreal",
             "rpgmaker", "gamemaker", "fl64", "ableton", "reaper", "audacity", "benchmark", "3dmark")
GAME_MIN_GB = 0.3  # a game holds this much RAM; small tools in game folders don't
_GAME_PIDS = {}    # pid -> exe name of games found by auto-detect, kept while they run


def auto_games():
    """Lowercase exe names of running games found by folder, not by a list. Checks only the app in front, so
    tools that sit in a game folder (Wallpaper Engine, SteamVR) don't count unless you're using them."""
    fg = front_pid()
    if fg and fg not in _GAME_PIDS:
        try:
            p = psutil.Process(fg)
            exe, name = (p.exe() or "").lower(), p.name().lower()
            if any(d in exe for d in GAME_DIRS) and not any(w in name for w in NOT_GAMES) \
                    and not name.startswith(NEVER_TOUCH[:2]) and p.memory_info().rss / GB >= GAME_MIN_GB:
                _GAME_PIDS[fg] = name
        except psutil.Error:
            pass
    for pid, name in list(_GAME_PIDS.items()):
        try:
            if psutil.Process(pid).name().lower() != name:  # the pid was reused
                del _GAME_PIDS[pid]
        except psutil.Error:
            del _GAME_PIDS[pid]
    return sorted(set(_GAME_PIDS.values()))


# Anything running from a Riot folder is protected whatever its exe is called (vgm.exe, log-uploader.exe,
# Valorant's own EpicWebHelper.exe and CrashReportClient.exe): names alone miss those.
RIOT_NAMES = ("riot", "vgc", "vgtray", "vgk", "vgm", "valorant")
RIOT_DIRS = ("\\riot vanguard\\", "\\riot games\\", "\\riot client\\", "\\valorant\\")
_IMG = {}  # pid -> (exe name, image path, lower case)
_RIOT = [0.0, frozenset()]
_TOUCHED = {}  # pid -> when Lanes changed it; a pid whose process started later is a different program


class _UnicodeString(ctypes.Structure):
    _fields_ = [("Length", ctypes.c_ushort), ("MaximumLength", ctypes.c_ushort), ("Buffer", ctypes.c_void_p)]


class _ImageNameInfo(ctypes.Structure):
    _fields_ = [("ProcessId", ctypes.c_void_p), ("ImageName", _UnicodeString)]


def _image_path(pid):
    """A process's exe path from the system's own table (NtQuerySystemInformation 88), without opening the
    process: nothing an anti-cheat could see as another program reaching into it. '' if Windows won't say."""
    buf = ctypes.create_unicode_buffer(1024)
    info = _ImageNameInfo(pid, _UnicodeString(0, ctypes.sizeof(buf), ctypes.addressof(buf)))
    r = ctypes.windll.ntdll.NtQuerySystemInformation(88, ctypes.byref(info), ctypes.sizeof(info), None)
    return buf.value if r == 0 else ""


def riot_pids(snap=None):
    """Pids of every Riot, Vanguard and Valorant process, by name or by the folder it runs from.
    Cached for two seconds; pass a fresh snapshot to refresh now."""
    if snap is None and time.monotonic() - _RIOT[0] < 2:
        return _RIOT[1]
    snap = snap or _snapshot()
    out = set()
    for pid, (name, _, _) in snap.items():
        if not name or pid in (0, 4):
            continue
        c = _IMG.get(pid)
        if not c or c[0] != name:
            c = _IMG[pid] = (name, _image_path(pid).lower())
        if name.lower().startswith(RIOT_NAMES) or any(d in c[1] for d in RIOT_DIRS):
            out.add(pid)
    for pid in set(_IMG) - set(snap):
        del _IMG[pid]
    _RIOT[:] = [time.monotonic(), frozenset(out)]
    return _RIOT[1]


def protected(p, skip=()):
    if p.pid in (0, 4, os.getpid()) or (p.pid > 0 and p.pid in riot_pids()):
        return True
    name = p.name().lower()
    return name.startswith(NEVER_TOUCH) or name.startswith(ANTICHEAT) or name in skip


def _ours(pid, since=None):
    """The process Lanes changed earlier, or None when that pid now belongs to another program (it started
    after the change) or to Riot. since: when the change was made, if _TOUCHED no longer knows."""
    since = _TOUCHED.get(pid, since)
    try:
        if pid in riot_pids():
            return None
        p = psutil.Process(pid)
        owner = _MODE_IDS.get(str(pid))
        if owner and p.create_time() != owner["born"]:
            return None
        if not owner and since and p.create_time() > since:
            return None
        return p
    except psutil.NoSuchProcess:
        return None


def _record_processes(procs, key, target=None):
    """Note these processes on disk before they are changed, in one write. Returns those that may be."""
    state, good = load(STATE, {}), []
    for p in procs:
        try:
            born = p.create_time()
        except psutil.Error:
            continue
        owner = _MODE_IDS.setdefault(str(p.pid), {"born": born})
        if born != owner["born"]:
            continue
        if key == "paused":
            state[key] = sorted(set(state.get(key, [])) | {p.pid})
        else:
            owner["priority"] = target
            state[key] = {**(state.get(key) or {}), str(p.pid): psutil.NORMAL_PRIORITY_CLASS}
        good.append(p)
    if good:
        save(STATE, dict(state, t=time.time()))
    return good


def raise_priorities(pids, saved):
    """Above-normal CPU priority for these; remembers the old class in saved[pid] so it can be put back.
    Noted on disk in one go: a mode can cover more than a hundred programs."""
    todo = []
    for pid in pids:
        try:
            p = psutil.Process(pid)
            if pid not in saved and not protected(p) and p.nice() == psutil.NORMAL_PRIORITY_CLASS:
                todo.append(p)
        except psutil.Error:
            pass
    for p in _record_processes(todo, "boosted", psutil.ABOVE_NORMAL_PRIORITY_CLASS) if todo else ():
        try:
            p.nice(psutil.ABOVE_NORMAL_PRIORITY_CLASS)
            saved[p.pid] = _MODE_PRIO[p.pid] = psutil.NORMAL_PRIORITY_CLASS
            _TOUCHED.setdefault(p.pid, time.time())
        except psutil.Error:
            pass


def raise_priority(pid, saved):
    raise_priorities([pid], saved)


def restore_priority(saved, since=None):
    """Put priorities back. A pid that now belongs to another program is left alone."""
    for pid, prio in list(saved.items()):
        try:
            p = _ours(pid, since)
            target = _MODE_IDS.get(str(pid), {}).get("priority")
            if p and (target is None or p.nice() == target):
                p.nice(prio)
        except psutil.NoSuchProcess:
            pass
        except psutil.Error:
            continue
        saved.pop(pid)
        _TOUCHED.pop(pid, None)
        _MODE_PRIO.pop(pid, None)


def foreground_pid():
    u = ctypes.windll.user32
    pid = ctypes.c_ulong()
    u.GetWindowThreadProcessId(u.GetForegroundWindow(), ctypes.byref(pid))
    return pid.value


_FRONT, _OWN = [0], [0.0, set()]


def _front_tree():
    """Identify Lanes windows for foreground tracking without sampling every process's resource use."""
    import struct
    # SystemBasicProcessInformation (Windows 11 build 26100.4770 and later).
    # Only use the 64-bit layout here. Older systems, very large process lists
    # and incomplete replies keep the existing psutil lookup.
    if ctypes.sizeof(ctypes.c_void_p) != 8:
        return _own_tree()
    buf, size = ctypes.create_string_buffer(256 << 10), ctypes.c_ulong()
    try:
        status = ctypes.windll.ntdll.NtQuerySystemInformation(252, buf, len(buf), ctypes.byref(size))
    except (AttributeError, OSError):
        return _own_tree()
    if status or size.value > len(buf):
        return _own_tree()
    off, family = 0, {}
    while off + 48 <= size.value:
        nxt, pid, parent, seq = struct.unpack_from("<I4xQQQ", buf, off)
        if pid in family:
            break
        # Use the process sequence number in place of the creation time for PID reuse.
        family[pid] = (None, 0, 0, parent, seq)
        if not nxt:
            me = os.getpid()
            if me in family:
                return {me, *_descendants([me], family)}
            break
        if nxt < 48:
            break
        off += nxt
    return _own_tree()


def front_pid():
    """The app the user is working in: the window in front, or, while that is Lanes' own window (they just
    clicked a button in it), the app that was in front before. Without this, pressing Free RAM or Ease all in
    Lanes would treat the game behind it as a background app."""
    fg = foreground_pid()
    if fg and fg != os.getpid():
        if time.monotonic() - _OWN[0] > 5:
            _OWN[:] = [time.monotonic(), _front_tree()]
        if fg not in _OWN[1]:
            _FRONT[0] = fg
            return fg
    return _FRONT[0] if _FRONT[0] and psutil.pid_exists(_FRONT[0]) else fg


def trim(pid):
    # push the paused process's RAM out to the page file so the game can use it
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x0400 | 0x0100, False, pid)  # QUERY_INFORMATION | SET_QUOTA
    if h:
        k32.K32EmptyWorkingSet(h)
        k32.CloseHandle(h)


def pause(pids, skip=()):
    """Suspend and trim. Returns {pid: (exe name, GB in RAM before)} for those actually paused.
    skip: exe names never to pause (triggers)."""
    done, todo, about = {}, [], {}
    for pid in pids:
        try:
            p = psutil.Process(pid)
            if not protected(p, skip) and p.status() != psutil.STATUS_STOPPED:
                todo.append(p)
                about[p] = p.name(), p.memory_info().rss / GB
        except psutil.Error:
            pass
    for p in _record_processes([p for p in todo if p in about], "paused"):
        pid, (name, before) = p.pid, about[p]
        try:
            p.suspend()
            _TOUCHED.setdefault(pid, time.time())
            trim(pid)
            done[pid] = (name, round(before, 2))
        except psutil.Error:
            pass
    return done


RAM_SHORT = 0.5  # a mode trims background apps only when less than this share of RAM is free


def ram_short():
    vm = psutil.virtual_memory()
    return vm.available < vm.total * RAM_SHORT


def ram_skip():
    """Programs the user told Lanes never to trim (lowercase names)."""
    import store
    return {n.lower() for n in store.get("ram_skip") or [] if isinstance(n, str)}


def free_ram(keep=()):
    """Trim every background app's working set (nothing is closed or paused). keep: pids to leave alone.
    Returns GB trimmed."""
    fg, before, after, skip = front_pid(), 0, 0, ram_skip()
    for p in psutil.process_iter():
        try:
            if p.pid == fg or p.pid in keep or protected(p) or (skip and p.name().lower() in skip):
                continue
            before += p.memory_info().rss
            trim(p.pid)
            after += p.memory_info().rss
        except psutil.Error:
            pass
    return max(0.0, (before - after) / GB)


def resume(pids, since=None):
    """Resume what Lanes suspended. A pid that now belongs to another program is left alone."""
    failed = set()
    for pid in pids:
        try:
            p = _ours(pid, since)
            p and p.resume()
        except psutil.NoSuchProcess:
            pass
        except psutil.Error:
            failed.add(pid)
            continue
        _TOUCHED.pop(pid, None)
    return failed


def launch(job):
    cmd = list(job["cmd"])
    cmd[0] = shutil.which(cmd[0]) or cmd[0]  # find .exe/.cmd on PATH
    proc = subprocess.Popen(cmd, cwd=job.get("cwd") or None,
                            creationflags=subprocess.CREATE_NEW_CONSOLE)
    _JOB_PROCS[job["id"]] = proc
    return proc.pid


_CANT_TOUCH = set()  # pids Windows won't let Lanes change


_CALM_LAST = [None, 0.0]  # the previous snapshot and when it was taken


def calm(saved, skip_pids, skip_names):
    """Lower background programs using over CALM_PCT of the whole CPU to below-normal priority (Process Lasso's
    ProBalance). Judged per program, all its processes added up: 60 helper processes at 1% each are one 60% hog.
    The program in front, boosted and paused apps, audio and streaming apps, and NEVER_TOUCH are left alone.
    saved[pid] keeps the old class so restore_priority() puts it back."""
    now, t = _snapshot(), time.perf_counter()
    last, t0 = _CALM_LAST
    _CALM_LAST[:] = [now, t]
    if not last or t - t0 < 0.5:
        return  # the first tick only takes the "before" reading
    span = (t - t0) * 1e7 * (psutil.cpu_count() or 1)
    fg = front_pid()
    own = _own_tree()
    fg_name = now.get(fg, ("",))[0].lower()
    # 39. an app calmed earlier that the user has now brought to the front gets its priority back at once
    for pid in [p for p in list(saved) if p == fg or (fg_name and now.get(p, ("",))[0].lower() == fg_name)]:
        retry = {pid: saved[pid]}
        restore_priority(retry)
        if not retry:
            saved.pop(pid)
    use, pids = {}, {}
    for pid, (name, cpu, _) in now.items():
        if pid in last and last[pid][0] == name and name:
            key = name.lower()
            use[key] = use.get(key, 0.0) + max(0, cpu - last[pid][1]) * 100 / span
            pids.setdefault(key, []).append(pid)
    skip = {n.lower() for n in skip_names} | set(CALM_SKIP) | {fg_name}
    riot, todo = riot_pids(now), []
    for key, pct in use.items():
        if pct <= CALM_PCT or key in skip or protected(_Named(-1, key)):  # -1: no real pid, judged by name
            continue
        for pid in pids[key]:
            if pid in saved or pid in skip_pids or pid in own or pid in _CANT_TOUCH or pid in EASED or pid in riot:
                continue
            try:
                p = psutil.Process(pid)
                if p.nice() == psutil.NORMAL_PRIORITY_CLASS:
                    todo.append(p)
            except psutil.AccessDenied:
                _CANT_TOUCH.add(pid)
            except psutil.Error:
                pass
    for p in _record_processes(todo, "calmed", psutil.BELOW_NORMAL_PRIORITY_CLASS):
        try:
            p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
            saved[p.pid] = _MODE_PRIO[p.pid] = psutil.NORMAL_PRIORITY_CLASS
            _TOUCHED.setdefault(p.pid, time.time())
        except psutil.AccessDenied:
            _CANT_TOUCH.add(p.pid)
        except psutil.Error:
            pass


# -- Free CPU & GPU: background apps the user chose to ease or pause by hand -------------------------------------
EASED = {}  # pid -> (CPU priority class before, exe name)
# (Windows lets an app set its own GPU priority only, so GPU is freed by pausing, not easing)
HELD = {}   # pid -> exe name, suspended from the Free CPU & GPU panel
JOBS_HELD = {}  # pid -> exe name, processes of a queue job the user paused by hand
_ECO_BEFORE = {}  # pid -> (ControlMask, StateMask): the efficiency-mode setting before Ease
_MODE_PRIO = {}  # pid -> the priority a process had before a mode raised or lowered it
PANEL = HOME / "panel.json"  # the three above, on disk: a Lanes that crashes must not leave them frozen or slowed


_PANEL_LOCK = threading.RLock()


def _panel_save():
    with _PANEL_LOCK:
        try:
            if not (HELD or EASED or JOBS_HELD):
                PANEL.unlink(missing_ok=True)
                return True
            now = time.time()
            HOME.mkdir(parents=True, exist_ok=True)
            save(PANEL, {"held": {str(p): [n, _TOUCHED.get(p, now)] for p, n in HELD.items()},
                         "jobs": {str(p): [n, _TOUCHED.get(p, now)] for p, n in JOBS_HELD.items()},
                         "eased": {str(p): [c, n, _TOUCHED.get(p, now), _ECO_BEFORE.get(p)] for p, (c, n) in EASED.items()}})
            return True
        except OSError:
            return False


def job_hold(pids, on):
    """Note (or forget) the processes of a queue job the user paused by hand."""
    with _PANEL_LOCK:
        added = set()
        for pid in pids:
            if not on:
                JOBS_HELD.pop(pid, None)
            elif pid not in JOBS_HELD:
                try:
                    JOBS_HELD[pid] = psutil.Process(pid).name()
                    added.add(pid)
                except psutil.Error:
                    pass
        if not _panel_save():
            for pid in added:
                JOBS_HELD.pop(pid, None)
            return set()
        return added


def recover_panel():
    """Put back what an earlier Lanes paused or eased by hand and never got to undo (it crashed or was killed)."""
    with _PANEL_LOCK:
        if HELD or EASED or JOBS_HELD:
            return  # this Lanes made them and is alive: nothing was left behind
        old = load(PANEL, {})
        if not isinstance(old, dict):
            old = {}
        def entries(group):
            rows = old.get(group)
            if isinstance(rows, dict):
                for pid, values in rows.items():
                    if isinstance(values, list):
                        yield pid, values

        for group in ("held", "jobs"):
            for pid, v in entries(group):
                try:
                    pid, since = int(pid), float(v[1])
                    if resume([pid], since):
                        HELD[pid] = str(v[0])
                        _TOUCHED[pid] = since
                except (ValueError, TypeError, IndexError):
                    pass
        for pid, v in entries("eased"):
            try:
                pid, cpu, since = int(pid), int(v[0]), float(v[2])
            except (ValueError, TypeError, IndexError):
                continue
            EASED[pid] = (cpu, str(v[1]))
            _TOUCHED[pid] = since
            if len(v) == 3:  # older records had no masks
                _ECO_BEFORE[pid] = (0, 0)
            elif isinstance(v[3], list) and len(v[3]) == 2 and all(type(x) is int for x in v[3]):
                _ECO_BEFORE[pid] = tuple(v[3])
        _release_eased(lambda n: True)
        _panel_save()
_PROC_ACCESS = 0x0200 | 0x1000  # PROCESS_SET_INFORMATION | PROCESS_QUERY_LIMITED_INFORMATION


def _handle(pid):
    return ctypes.windll.kernel32.OpenProcess(_PROC_ACCESS, False, pid)


def _eco(pid, on):
    """Windows' efficiency mode (the green leaf in Task Manager): EcoQoS runs the app on slower, cooler cores."""
    class Throttle(ctypes.Structure):
        _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong), ("StateMask", ctypes.c_ulong)]
    h = _handle(pid)
    if not h:
        return False
    k = ctypes.windll.kernel32
    try:
        if on:
            if pid not in _ECO_BEFORE:  # some apps (browsers) set efficiency mode on their own helpers themselves
                was = Throttle(1, 0, 0)
                if not k.GetProcessInformation(h, 4, ctypes.byref(was), ctypes.sizeof(was)):
                    return False
                _ECO_BEFORE[pid] = (was.ControlMask, was.StateMask)
                if pid in EASED and not _panel_save():
                    _ECO_BEFORE.pop(pid)
                    return False
            t = Throttle(1, 1, 1)
        else:  # back to what it had; (0, 0) hands the choice to Windows, the state every app starts in
            t = Throttle(1, *_ECO_BEFORE.get(pid, (0, 0)))
        ok = bool(k.SetProcessInformation(h, 4, ctypes.byref(t), ctypes.sizeof(t)))
        if ok and not on:
            _ECO_BEFORE.pop(pid, None)
        return ok
    finally:
        k.CloseHandle(h)


def _own_tree():
    """Lanes and its page window: never listed."""
    me = psutil.Process()
    try:
        return {me.pid} | {c.pid for c in me.children(recursive=True)}
    except psutil.Error:
        return {me.pid}


_snapshot_bytes = 1 << 20


def _snapshot(family=False, session=None, *, include_session=False):
    """{pid: (exe name, CPU time in 100 ns units, RAM bytes)} for every process from one NtQuerySystemInformation
    call, the way Task Manager reads it. Opening each process instead costs 10-20 ms apiece on a busy PC.
    family: each entry also carries (parent pid, start time in Windows' 100 ns units).
    session: include only processes in this Windows session.
    include_session: append the session ID to each returned row."""
    import struct
    global _snapshot_bytes
    # Large process lists would otherwise require two native scans every time.
    # Keep just a bounded size hint. Each caller owns its buffer and takes a fresh reading.
    nt, size = ctypes.windll.ntdll, ctypes.c_ulong(_snapshot_bytes)
    for _ in range(5):  # the list can grow between asking for its size and reading it
        need = max(size.value, 1 << 20) + (64 << 10)
        buf = ctypes.create_string_buffer(need)
        r = nt.NtQuerySystemInformation(5, buf, need, ctypes.byref(size)) & 0xFFFFFFFF
        if r == 0:
            _snapshot_bytes = min(size.value, 8 << 20)
            break
        if r != 0xC0000004:  # STATUS_INFO_LENGTH_MISMATCH: try again with the size Windows gave
            return {}
    else:
        return {}
    out, off, raw = {}, 0, buf
    while True:  # SYSTEM_PROCESS_INFORMATION, 64-bit layout
        nxt = struct.unpack_from("<I", raw, off)[0]
        if session is None or struct.unpack_from("<I", raw, off + 100)[0] == session:
            user, kern = struct.unpack_from("<qq", raw, off + 40)
            nlen, ptr = struct.unpack_from("<H", raw, off + 56)[0], struct.unpack_from("<Q", raw, off + 64)[0]
            pid = struct.unpack_from("<Q", raw, off + 80)[0]
            ram = struct.unpack_from("<Q", raw, off + 144)[0]
            name = ctypes.wstring_at(ptr, nlen // 2) if ptr and nlen else ""
            out[pid] = (name, user + kern, ram)
            if family:
                out[pid] += (struct.unpack_from("<Q", raw, off + 88)[0], struct.unpack_from("<q", raw, off + 32)[0])
            if include_session:
                out[pid] += (struct.unpack_from("<I", raw, off + 100)[0],)
        if not nxt:
            return out
        off += nxt


class _Named:  # just enough of a process for protected()
    def __init__(self, pid, name):
        self.pid, self._n = pid, name

    def name(self):
        return self._n


def hogs(wait=1.0):
    """Background apps by CPU and GPU use, grouped by program, measured over `wait` seconds.
    [{name, cpu, gpu, ram, pids, front, locked, eased, held}] busiest first. Riot, Vanguard, Valorant and the
    Windows parts in NEVER_TOUCH are left out entirely."""
    import hw
    n, fg, own = psutil.cpu_count() or 1, front_pid(), _own_tree()
    hw.gpu_by_pid()  # first sample for the GPU counter
    a, t0 = _snapshot(), time.perf_counter()
    time.sleep(wait)
    b, t1 = _snapshot(), time.perf_counter()
    gpu = hw.gpu_by_pid()
    span = (t1 - t0) * 1e7 * n  # 100 ns units of CPU time the whole processor had
    rows = {}
    for pid, (name, cpu, ram) in b.items():
        if not name or pid in own or protected(_Named(pid, name)):
            continue
        low = name.lower()
        r = rows.get(low)
        if r is None:
            # locked: nothing is offered (audio, voice, drivers, security, anti-cheat, the apps Lanes only ever
            # closes by their X). ease_only: a Windows or service program: slowing it is safe, freezing or
            # closing it is not.
            r = rows[low] = {"name": name, "cpu": 0.0, "gpu": 0.0, "ram": 0.0, "pids": [], "front": False,
                             "locked": low in CALM_SKIP or low.startswith(NOT_SAFE) or low in POLITE_ONLY,
                             "ease_only": False, "eased": False, "held": False, "ico": _ico(pid, name)}
        if not r["locked"] and not r["ease_only"] and not _closable(pid, name):
            r["ease_only"] = True
        if pid in a and a[pid][0] == name:
            r["cpu"] += max(0, cpu - a[pid][1]) * 100 / span
        r["gpu"] += gpu.get(pid, 0.0)
        r["ram"] += ram / GB
        r["pids"].append(pid)
        r["front"] |= pid == fg
        r["eased"] |= pid in EASED
        r["held"] |= pid in HELD
    out = [r for r in rows.values() if r["cpu"] >= 0.5 or r["gpu"] >= 0.5 or r["eased"] or r["held"]]
    for r in out:
        r["cpu"], r["gpu"], r["ram"] = round(min(100.0, r["cpu"]), 1), round(min(100.0, r["gpu"]), 1), round(r["ram"], 2)
        if not r["locked"]:  # one look per listed program: can Lanes change it at all? (antivirus, services: no)
            try:
                psutil.Process(r["pids"][0]).nice()
            except psutil.AccessDenied:
                r["locked"] = True
            except psutil.Error:
                pass
    out.sort(key=lambda r: -(r["cpu"] + r["gpu"]))
    return out


def _pids(name, strict=False):
    """Running pids of this program that Lanes may change: not the app in front, not protected, not Lanes, not a
    driver, security or anti-cheat helper. strict (Pause and Close): also not a Windows or service program."""
    low = name.lower()
    if low.startswith(NOT_SAFE) or low in POLITE_ONLY:
        return []
    fg, own, out = front_pid(), _own_tree(), []
    for p in psutil.process_iter():
        try:
            if p.name().lower() == low and p.pid != fg and p.pid not in own and not protected(p) \
                    and (not strict or _closable(p.pid, low)):
                out.append(p)
        except psutil.Error:
            pass
    return out


def ease(name):
    """Lower a program's CPU priority and put it in efficiency mode. Returns how many processes changed."""
    with _PANEL_LOCK:
        if name.lower() in CALM_SKIP:
            return 0
        done = 0
        for p in _pids(name):
            if p.pid in EASED or p.pid in HELD:
                continue
            try:
                cpu = p.nice()
                if cpu in (psutil.HIGH_PRIORITY_CLASS, psutil.REALTIME_PRIORITY_CLASS):
                    continue  # someone set it high on purpose
                # "before" is what it had before a running mode touched it, not what the mode set
                EASED[p.pid] = (_MODE_PRIO.get(p.pid, cpu), p.name())
                _TOUCHED.setdefault(p.pid, time.time())
                if not _panel_save():
                    EASED.pop(p.pid)
                    continue
                p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if cpu != psutil.IDLE_PRIORITY_CLASS else cpu)
                _eco(p.pid, True)
                done += 1
            except psutil.Error:
                EASED.pop(p.pid, None)
        _panel_save()
        return done


def hold(name):
    """Suspend a program until release(). Returns how many processes were paused."""
    with _PANEL_LOCK:
        done = 0
        for p in _pids(name, strict=True):
            if p.pid in HELD:
                continue
            try:
                HELD[p.pid] = p.name()
                _TOUCHED.setdefault(p.pid, time.time())
                if not _panel_save():  # never freeze without a recovery record
                    HELD.pop(p.pid)
                    continue
                p.suspend()
                done += 1
            except psutil.Error:
                HELD.pop(p.pid, None)
        _panel_save()
        return done


def release(name=None):
    """Put back what ease() and hold() changed, for one program or (name None) for all of them."""
    with _PANEL_LOCK:
        want = lambda n: name is None or n.lower() == name.lower()
        for pid, n in list(HELD.items()):
            if want(n) and not resume([pid]):
                HELD.pop(pid, None)
        _release_eased(want)
        _panel_save()


def _release_eased(want):
    for pid, (cpu, n) in list(EASED.items()):
        if not want(n):
            continue
        try:
            p = _ours(pid)
            if p:
                p.nice(cpu)
                if pid in _ECO_BEFORE and not _eco(pid, False):
                    continue
        except psutil.NoSuchProcess:
            pass
        except (psutil.Error, OSError, ValueError):
            continue
        EASED.pop(pid, None)
        _ECO_BEFORE.pop(pid, None)
        _TOUCHED.pop(pid, None)


def _wake_held(p):
    with _PANEL_LOCK:
        if p.pid in HELD:
            p.resume()
            HELD.pop(p.pid)


def _end_tracked(p):
    with _PANEL_LOCK:
        p.terminate()
        HELD.pop(p.pid, None)
        EASED.pop(p.pid, None)
        _ECO_BEFORE.pop(p.pid, None)


def close(name):
    """Close a program from Busy now the way its own X button would: its windows are asked to close, so it can
    ask to save. A program with no window is ended. Returns windows asked plus processes ended."""
    procs = _pids(name, strict=True)
    wins = _windows_by_pid()
    hwnds = [h for p in procs for h in wins.get(p.pid, [])]
    for p in procs:
        try:
            _wake_held(p)  # a paused app can't answer the request
        except psutil.Error:
            pass
    done = 0
    if hwnds:
        done = _ask_close(hwnds)["asked"]
    else:
        for p in procs:
            try:
                _end_tracked(p)
                done += 1
            except psutil.Error:
                pass
    _panel_save()
    return done


# -- the safe app killer: only apps whose closing can't harm Windows ---------------------------------------------
# Hidden from the list, never closed: anything in the Windows folder, and these programs (name starts with one).
NOT_SAFE = (
    "easy-anti-cheat","easy_anti_cheat","easy anti-cheat","eac_launcher","eaanticheat","beservice",
    # graphics, audio, input and board helpers: closing them can drop the display, sound, mouse settings or fans
    "nvcontainer", "nvdisplay", "nvidia", "nvsphelper", "nvbroadcast", "nvtray", "nvbackend", "amdrs", "amdow",
    "radeon", "atieclxx", "atiesrxx", "rtkaud", "rthdvcpl", "ravcpl", "ravbg", "realtek", "igfx", "intelgraphics",
    "intelaudio", "intel(r)", "armourycrate", "asus", "rogliveservice", "lightingservice", "aura",
    "ac_fdslauncher", "lghub", "lcore", "logi", "razer", "rzsynapse", "rzsdk", "steelseries", "icue", "corsair",
    "nahimic", "a-volute", "dolby", "dtsapo", "wacom", "wtablet", "msi", "dragon center", "gigabyte", "aorus",
    "synaptics", "syntp", "elan", "etdctrl", "apoint", "alps", "rawaccel", "wooting", "voicemeeter", "audiodg",
    "hidhide", "displaylink", "spacedesk", "killer", "thunderbolt", "bluetooth", "btvstack", "ibtsiva",
    # laptop and PC makers' control software (fans, power, hotkeys)
    "dell", "alienware", "awcc", "supportassist", "hp", "omen", "lenovo", "vantage", "acer", "predator",
    "nitrosense", "fancontrol", "argusmonitor", "speedfan", "nbfc", "powerchute", "apcupsd",
    # antivirus and system protection
    "msmpeng", "mpdefender", "nissrv", "securityhealth", "avast", "avg", "norton", "mcafee", "mcshield", "mcuicnt",
    "mfe", "bdservice", "bitdefender", "kaspersky", "avp", "mbam", "malwarebytes", "egui", "ekrn", "eset",
    "sophos", "csfalcon", "crowdstrike", "sentinel", "cylance", "carbonblack", "trendmicro", "coreserviceshell",
    "webroot", "wrsa", "f-secure", "fsecure", "comodo", "panda", "psanhost", "zonealarm", "defender",
    "windowsdefender",
    # VPNs, virtual machines and backup: closing them drops the connection, the running machine or a backup
    "openvpn", "wireguard", "nordvpn", "expressvpn", "protonvpn", "mullvad", "tailscale", "zerotier", "surfshark",
    "windscribe", "vmware", "vmms", "vmmem", "vmcompute", "vmwp", "virtualbox", "vbox", "docker", "com.docker",
    "wsl", "veeam", "acronis", "macrium", "backblaze", "bztransmit", "crashplan", "carbonite",
    # Windows parts installed outside the Windows folder (widgets, feeds): Windows restarts them anyway
    "widget", "microsoftstartfeed", "searchhost", "phoneexperiencehost",
    # anti-cheat
    "easyanticheat", "eac", "eaanticheat", "battleye", "beservice", "faceit", "vgc", "vgtray", "vgm", "vanguard",
    "riot", "valorant", "punkbuster", "mhyprot", "xigncode", "nprotect", "gameguard",
    # shared parts other apps run on, and the apps running this session
    "msedgewebview2", "lanes.", "claude",
)
RUNTIMES = ("python.exe", "pythonw.exe", "node.exe", "bun.exe", "deno.exe", "java.exe", "javaw.exe", "uv.exe",
            "uvx.exe", "ruby.exe", "php.exe")
# Listed only by their windows and closed only the way the X button closes them: Lanes never opens these
# processes, reads them or ends them. Vanguard (vgc, vgk, vgtray) is not here and is never listed.
POLITE_ONLY = ("valorant.exe", "valorant-win64-shipping.exe", "riotclientservices.exe", "riotclientux.exe",
               "riot client.exe", "claude.exe")
WIN_NAMES = tuple(n for n in NEVER_TOUCH if n not in RIOT_NAMES)  # csrss, dwm, explorer, svchost...


def _exe_path(pid):
    k, buf, size = ctypes.windll.kernel32, ctypes.create_unicode_buffer(1024), ctypes.c_ulong(1024)
    h = k.OpenProcess(0x1000, False, pid)
    if not h:
        return None
    try:
        return buf.value if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)) else None
    finally:
        k.CloseHandle(h)


def _in_windows(path):
    """Is this exe inside the Windows folder? Takes a normal path or the system table's device path."""
    low = (path or "").lower()
    win = os.environ.get("SystemRoot", r"C:\Windows").lower().rstrip("\\") + "\\"
    return low.startswith(win) or bool(re.match(r"\\device\\[^\\]+\\windows\\", low))


def safe_to_close(name, path):
    """True only for programs whose closing can't crash or break Windows: not in the Windows folder, not a driver,
    hardware, audio, input, antivirus or anti-cheat helper, not shared by other apps, not NEVER_TOUCH."""
    n = name.lower()
    if not path or protected(_Named(-1, n)) or n.startswith(NOT_SAFE):
        return False
    return not _in_windows(path)


def _session(pid):
    s = ctypes.c_ulong()
    return s.value if ctypes.windll.kernel32.ProcessIdToSessionId(int(pid), ctypes.byref(s)) else -1


def _rules210_snapshot():
    session = _session(os.getpid())
    # This process is always in its own session. An empty native result signals failure.
    return (_snapshot(session=session) or None) if session > 0 else None


def _ordinary_image(pid, name):
    """Shared image filters only. Session checks are still required."""
    low = name.lower()
    if pid in riot_pids() or low.startswith(RIOT_NAMES) or low.startswith(NOT_SAFE) or pid in (0, 4):
        return False
    c = _IMG.get(pid)
    path = c[1] if c and c[0].lower() == low else _image_path(pid).lower()
    return bool(path) and not _in_windows(path)


def _closable(pid, name):
    """May Lanes freeze or end this process? Judged without opening it: by name, by the folder its exe is in
    (from the system's own table) and by whose session it runs in.
    No: Riot and Vanguard, drivers and security (NOT_SAFE), anything in the Windows folder, and services or
    another user's programs (not in this desktop session: antivirus, VPN and backup services live there).
    A program that only borrows a Windows name (svchost.exe somewhere else) is not Windows' own: it counts
    as an ordinary program, so it is shown and can be closed."""
    return _ordinary_image(pid, name) and _session(pid) == _session(os.getpid())


# Never listed anywhere, not even as a locked row: anti-cheat, and everything of Riot's.
ANTICHEAT = ("easy_anti_cheat","easy-anti-cheat","easy anti-cheat","easyanticheat", "eac", "eaanticheat", "battleye", "beservice", "faceit", "vgc", "vgtray", "vgk", "vgm",
             "vanguard", "riot", "valorant", "punkbuster", "mhyprot", "xigncode", "nprotect", "gameguard")
_ICON_SRC = {}   # logo id -> exe path; the page asks for logos by id, so it can never name a file itself
_ICON_PNG = {}   # logo id -> PNG as a data URL ("" when the exe has none)
_DRIVES = [0.0, []]


def _dos_path(dev):
    """\\Device\\HarddiskVolume3\\x from the system table -> C:\\x. '' when no drive letter leads there."""
    if not dev.lower().startswith("\\device\\"):
        return dev
    if time.monotonic() - _DRIVES[0] > 60 or not _DRIVES[1]:
        found, buf = [], ctypes.create_unicode_buffer(512)
        for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            if ctypes.windll.kernel32.QueryDosDeviceW(c + ":", buf, 512):
                found.append((buf.value.lower() + "\\", c + ":\\"))
        _DRIVES[:] = [time.monotonic(), found]
    low = dev.lower()
    for d, letter in _DRIVES[1]:
        if low.startswith(d):
            return letter + dev[len(d):]
    return ""


def _ico(pid, name):
    """The logo id for a listed process, or ''. The path comes from the system's table; Riot's files are never read."""
    c = _IMG.get(pid)
    if not c or c[0] != name or not c[1] or pid in _RIOT[1] or name.lower().startswith(ANTICHEAT):
        return ""
    path = _dos_path(c[1])
    if not path:
        return ""
    import hashlib
    i = hashlib.md5(path.encode("utf-8", "replace")).hexdigest()[:12]
    _ICON_SRC[i] = path
    return i


def _icon_png(path, kind=0):
    """The program's own logo (the one Explorer shows for the exe) as a PNG data URL, or ''. With kind (file attributes):
    the logo for that type of name, without looking at any file."""
    import base64, io
    from ctypes import wintypes as w
    try:
        from PIL import Image
    except ImportError:
        return ""

    class SHFILEINFO(ctypes.Structure):
        _fields_ = [("hIcon", ctypes.c_void_p), ("iIcon", ctypes.c_int), ("dwAttributes", w.DWORD),
                    ("szDisplayName", ctypes.c_wchar * 260), ("szTypeName", ctypes.c_wchar * 80)]

    class ICONINFO(ctypes.Structure):
        _fields_ = [("fIcon", w.BOOL), ("x", w.DWORD), ("y", w.DWORD), ("mask", ctypes.c_void_p),
                    ("color", ctypes.c_void_p)]

    class BITMAP(ctypes.Structure):
        _fields_ = [("bmType", ctypes.c_long), ("bmWidth", ctypes.c_long), ("bmHeight", ctypes.c_long),
                    ("bmWidthBytes", ctypes.c_long), ("bmPlanes", w.WORD), ("bmBitsPixel", w.WORD),
                    ("bmBits", ctypes.c_void_p)]

    class BMIH(ctypes.Structure):
        _fields_ = [("biSize", w.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long), ("biPlanes", w.WORD),
                    ("biBitCount", w.WORD), ("biCompression", w.DWORD), ("biSizeImage", w.DWORD),
                    ("a", ctypes.c_long), ("b", ctypes.c_long), ("c", w.DWORD), ("d", w.DWORD)]
    sh, u, g = ctypes.WinDLL("shell32"), ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    V = ctypes.c_void_p
    sh.SHGetFileInfoW.argtypes, sh.SHGetFileInfoW.restype = [ctypes.c_wchar_p, w.DWORD, V, ctypes.c_uint, ctypes.c_uint], V
    u.GetIconInfo.argtypes, u.DestroyIcon.argtypes, u.GetDC.argtypes, u.GetDC.restype = [V, V], [V], [V], V
    u.ReleaseDC.argtypes, g.DeleteObject.argtypes = [V, V], [V]
    g.GetObjectW.argtypes = [V, ctypes.c_int, V]
    g.GetDIBits.argtypes = [V, V, ctypes.c_uint, ctypes.c_uint, V, V, ctypes.c_uint]
    info, ii = SHFILEINFO(), ICONINFO()
    if not sh.SHGetFileInfoW(path, kind, ctypes.byref(info), ctypes.sizeof(info), 0x110 if kind else 0x100) or not info.hIcon:  # SHGFI_ICON
        return ""
    hdc = None
    try:
        if not u.GetIconInfo(info.hIcon, ctypes.byref(ii)) or not ii.color:
            return ""
        bm = BITMAP()
        g.GetObjectW(ii.color, ctypes.sizeof(bm), ctypes.byref(bm))
        wd, ht = bm.bmWidth, bm.bmHeight
        if not 8 <= wd <= 256 or not 8 <= ht <= 256:
            return ""
        hdc = u.GetDC(None)

        def bits(hbm):
            head = BMIH(ctypes.sizeof(BMIH), wd, -ht, 1, 32, 0, 0, 0, 0, 0, 0)
            buf = ctypes.create_string_buffer(wd * ht * 4)
            return buf.raw if g.GetDIBits(hdc, hbm, 0, ht, buf, ctypes.byref(head), 0) else None
        raw = bits(ii.color)
        if not raw:
            return ""
        img = Image.frombuffer("RGBA", (wd, ht), raw, "raw", "BGRA", 0, 1)
        if not img.getchannel("A").getbbox():  # an old-style logo with no transparency of its own: use its mask
            m = bits(ii.mask) if ii.mask else None
            alpha = Image.frombuffer("RGBA", (wd, ht), m, "raw", "BGRA", 0, 1).getchannel("R").point(lambda v: 255 - v) \
                if m else Image.new("L", (wd, ht), 255)
            img.putalpha(alpha)
        out = io.BytesIO()
        img.save(out, "PNG")
        return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()
    except Exception as e:
        log(f"logo {os.path.basename(path)}: {e!r}")
        return ""
    finally:
        if hdc:
            u.ReleaseDC(None, hdc)
        for h in (ii.color, ii.mask):
            if h:
                g.DeleteObject(h)
        u.DestroyIcon(info.hIcon)


def app_icons(ids):
    """{id: PNG data URL} for logo ids that hogs() or apps() handed out."""
    out = {}
    for i in list(ids or [])[:400]:
        if i not in _ICON_SRC:
            continue
        if i not in _ICON_PNG:
            _ICON_PNG[i] = _icon_png(_ICON_SRC[i])
        if _ICON_PNG[i]:
            out[i] = _ICON_PNG[i]
    return out


def _windows_by_pid():
    """{pid: [hwnd]} for visible top-level windows with a title: the apps a person sees on the taskbar."""
    u, out = ctypes.windll.user32, {}
    proto = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def each(hwnd, _):
        if u.IsWindowVisible(hwnd) and u.GetWindowTextLengthW(hwnd) and not u.GetWindow(hwnd, 4):  # 4: GW_OWNER
            pid = ctypes.c_ulong()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            out.setdefault(pid.value, []).append(hwnd)
        return True
    u.EnumWindows(proto(each), 0)
    return out


def _ask_close(hwnds):
    """Send each window the request its X button sends. {"asked", "busy", "denied"}:
    busy: the window is disabled because the app has a dialog of its own open on top (Save? Open file): a close
    request there can make an app quit without asking, so none is sent.
    denied: Windows refused to deliver it (the app runs as administrator)."""
    u, out = ctypes.windll.user32, {"asked": 0, "busy": 0, "denied": 0}
    for h in hwnds:
        if not u.IsWindowEnabled(ctypes.c_void_p(h)):
            out["busy"] += 1
        elif u.PostMessageW(ctypes.c_void_p(h), 0x0010, 0, 0):  # WM_CLOSE
            out["asked"] += 1
        else:
            out["denied"] += 1
    return out


def _script(cmd):
    """What a Python/Node process runs, for a readable label: the script, module or tool name."""
    args = cmd[1:]
    for i, a in enumerate(args):
        low = a.lower()
        if a == "-m" and i + 1 < len(args):
            return args[i + 1]
        if a == "--from" and i + 2 < len(args):
            return args[i + 2]
        if low.endswith((".py", ".pyw", ".js", ".mjs", ".cjs", ".ts", ".jar")):
            return os.path.basename(a)
    return "no script"


def _script_id(p):
    """(label, identity, folder) of what a runtime process runs. Two different files both called main.py get
    different identities, and a process with no script stands alone: ending one never ends another."""
    cmd = p.cmdline()
    what = _script(cmd)
    if what == "no script":
        return f"no script (process {p.pid})", f"pid:{p.pid}", ""
    for a in cmd[1:]:
        if os.path.basename(a) == what and a.lower().endswith((".py", ".pyw", ".js", ".mjs", ".cjs", ".ts", ".jar")):
            full = a
            if not os.path.isabs(a):
                try:
                    full = os.path.join(p.cwd(), a)
                except (psutil.Error, OSError):
                    pass
            full = os.path.normcase(os.path.normpath(full))
            return what, full, os.path.basename(os.path.dirname(full))
    return what, "m:" + what.lower(), ""


def apps(*, home_memory=False):
    """Every running program that is safe to close, idle ones too. Python, Node and other runtimes are split by
    the script they run, so a leftover helper can be closed without the training run next to it.
    Returns {"apps": [{key, name, label, kind, ram, cpu, n, ico}], "hidden": programs that can't be closed,
    "system": [{name, label, why, ram, cpu, n, ico}]}. system: Windows' own, driver, security and service
    programs, shown the way Task Manager shows them but with nothing to press. Riot, Vanguard and other
    anti-cheat are in neither list. Home needs only the five largest groups, without CPU sampling or icons."""
    if home_memory:
        family = _snapshot(family=True, include_session=True)
        if not family:
            return []
        # The memory sample already contains the WebView tree. Avoid enumerating
        # every process again via psutil, and compare start times for reused PIDs.
        me = os.getpid()
        own = {me, *_descendants([me], family)} if me in family else _own_tree()
        a, b = {}, {pid: row[:3] for pid, row in family.items()}
        # This display has no process actions. Group by SessionId from the
        # same reading as RAM instead of two live Win32 calls per candidate.
        def ordinary(pid, name):
            if me not in family:
                return _closable(pid, name)
            return family[pid][5] == family[me][5] and _ordinary_image(pid, name)
    else:
        ordinary = _closable
        a, t0 = _snapshot(), time.perf_counter()
        time.sleep(0.5)
        b, t1 = _snapshot(), time.perf_counter()
        span = (t1 - t0) * 1e7 * (psutil.cpu_count() or 1)
        own = _own_tree()
    wins = _windows_by_pid()
    riot_pids(b)  # refreshes the exe paths _closable reads
    groups, hidden, system = {}, set(), {}
    for pid, (name, cpu, ram) in b.items():
        if not name or pid in own:
            continue
        key = name.lower()
        polite = key in POLITE_ONLY
        if polite:
            if pid not in wins:
                continue  # its helpers and background parts stay untouched; only its windows are listed
        elif not ordinary(pid, name):
            hidden.add(key)  # judged by name, folder and session alone: Lanes doesn't open these at all
            if pid in _RIOT[1] or key.startswith(ANTICHEAT):
                continue
            c = _IMG.get(pid)
            s = system.setdefault(key, {
                "name": name, "label": name[:-4] if key.endswith(".exe") else name, "n": 0, "ram": 0.0, "cpu": 0.0,
                "ico": "" if home_memory else _ico(pid, name), "why": "windows" if pid == 4 or key.startswith(WIN_NAMES)
                or not (c and c[1]) or _in_windows(c[1]) else "protected"})
            s["n"] += 1
            s["ram"] += ram / GB
            if pid in a and a[pid][0] == name:
                s["cpu"] += max(0, cpu - a[pid][1]) * 100 / span
            continue
        label = name[:-4] if key.endswith(".exe") else name
        if not polite and key.startswith(WIN_NAMES):
            label += " (not in the Windows folder)"  # borrows a Windows name: worth a look
        where = ""
        if key in RUNTIMES:
            try:
                what, ident, where = _script_id(psutil.Process(pid))
            except psutil.Error:
                continue
            key, label = f"{key}|{ident}", f"{label}: {what}"
        g = groups.setdefault(key, {"key": key, "name": name, "label": label, "pids": [], "ram": 0.0, "cpu": 0.0,
                                    "window": False, "polite": polite, "where": where, "ico": "" if home_memory else _ico(pid, name)})
        g["pids"].append(pid)
        g["ram"] += ram / GB
        if pid in a and a[pid][0] == name:
            g["cpu"] += max(0, cpu - a[pid][1]) * 100 / span
        g["window"] |= pid in wins
    seen = {}
    for g in groups.values():
        seen[g["label"]] = seen.get(g["label"], 0) + 1
    out = []
    for g in groups.values():
        label = g["label"] + (f" (in {g['where']})" if seen[g["label"]] > 1 and g["where"] else "")
        out.append({"key": g["key"], "name": g["name"], "label": label, "n": len(g["pids"]),
                    "kind": "window" if g["window"] else "background", "ram": round(g["ram"], 2),
                    "cpu": round(min(100.0, g["cpu"]), 1), "pids": g["pids"], "polite": g["polite"],
                    "ico": g["ico"]})
    out.sort(key=lambda r: (r["kind"] != "window", -r["ram"]))
    locked = sorted(system.values(), key=lambda r: -r["ram"])
    for s in locked:
        s["ram"], s["cpu"] = round(s["ram"], 2), round(min(100.0, s["cpu"]), 1)
    if home_memory:
        # Match the stable sort on the combined, rounded rows in workspace.js, including ties.
        largest = sorted((r for r in out + locked if r["ram"] > 0), key=lambda r: -r["ram"])[:5]
        return [{"label": r["label"], "kind": r.get("kind"), "ram": r["ram"], "n": r["n"]} for r in largest]
    return {"apps": out, "hidden": len(hidden), "system": locked}


def processes():
    """One row per process, the way Task Manager's Details tab lists them. Read from the system's own table, like
    apps(): nothing is opened to list it. Riot, Vanguard and other anti-cheat are not listed; Valorant, Riot Client
    and Claude only with their windows, and with Close only.
    [{pid, name, cpu, ram (MB), parent, parent_name, window, can: "end" | "close" | None, why, ico}]"""
    a, t0 = _snapshot(), time.perf_counter()
    time.sleep(0.5)
    b, t1 = _snapshot(True), time.perf_counter()
    span = (t1 - t0) * 1e7 * (psutil.cpu_count() or 1)
    wins, own = _windows_by_pid(), _own_tree()
    riot_pids({k: v[:3] for k, v in b.items()})
    out = []
    for pid, v in b.items():
        name = v[0]
        if not name:
            continue
        low = name.lower()
        polite = low in POLITE_ONLY
        if polite and pid not in wins:
            continue
        if not polite and (pid in _RIOT[1] or low.startswith(ANTICHEAT)):
            continue
        cpu = max(0, v[1] - a[pid][1]) * 100 / span if pid in a and a[pid][0] == name else 0.0
        if pid in own:
            can, why = None, "lanes"
        elif polite:
            can, why = "close", ""
        elif _closable(pid, name):
            can, why = "end", ""
        else:
            c = _IMG.get(pid)
            can = None
            why = "windows" if pid in (0, 4) or not low.endswith(".exe") or low.startswith(WIN_NAMES) or not (c and c[1]) or _in_windows(c[1]) else "protected"
        par = b.get(v[3])
        out.append({"pid": pid, "name": name, "cpu": round(min(100.0, cpu), 1), "ram": round(v[2] / 2 ** 20, 1),
                    "parent": v[3], "parent_name": par[0] if par and par[4] <= v[4] else "", "window": pid in wins,
                    "can": can, "why": why, "ico": _ico(pid, name)})
    out.sort(key=lambda r: -r["ram"])
    return out


SERVICE_STATES = {1: "stopped", 2: "starting", 3: "stopping", 4: "running", 5: "continuing", 6: "pausing", 7: "paused"}
SERVICE_START = {0: "boot", 1: "system", 2: "automatic", 3: "manual", 4: "disabled"}


def services():
    """Windows services with their state, start type and process, read-only, like Task Manager's Services tab.
    From Windows' service list (EnumServicesStatusEx) and the start type from the registry; no service is opened
    or changed. Anti-cheat services (Vanguard's vgc and vgk, FACEIT, EasyAntiCheat, BattlEye) are not listed.
    [{name, display, state, start, pid}]"""
    import winreg
    from ctypes import wintypes

    class SSP(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("state", wintypes.DWORD), ("controls", wintypes.DWORD),
                    ("exit", wintypes.DWORD), ("svc_exit", wintypes.DWORD), ("check", wintypes.DWORD),
                    ("wait", wintypes.DWORD), ("pid", wintypes.DWORD), ("flags", wintypes.DWORD)]

    class ESSP(ctypes.Structure):
        _fields_ = [("name", wintypes.LPWSTR), ("display", wintypes.LPWSTR), ("status", SSP)]

    adv = ctypes.windll.advapi32
    adv.OpenSCManagerW.restype = ctypes.c_void_p
    adv.OpenSCManagerW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, wintypes.DWORD]
    adv.EnumServicesStatusExW.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                          wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
                                          ctypes.POINTER(wintypes.DWORD), ctypes.c_wchar_p]
    adv.CloseServiceHandle.argtypes = [ctypes.c_void_p]
    h = adv.OpenSCManagerW(None, None, 0x0004)  # SC_MANAGER_ENUMERATE_SERVICE: list only
    if not h:
        raise OSError("Windows didn't share its service list")
    try:
        need, n, resume = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
        adv.EnumServicesStatusExW(h, 0, 0x30, 3, None, 0, ctypes.byref(need), ctypes.byref(n), ctypes.byref(resume), None)
        buf = ctypes.create_string_buffer(need.value + 4096)
        resume.value = 0
        if not adv.EnumServicesStatusExW(h, 0, 0x30, 3, buf, len(buf), ctypes.byref(need), ctypes.byref(n),
                                         ctypes.byref(resume), None):
            raise OSError("Windows didn't share its service list")
        items = ctypes.cast(buf, ctypes.POINTER(ESSP))
        out = []
        for i in range(n.value):
            e = items[i]
            name = e.name or ""
            if name.lower().startswith(ANTICHEAT) or (e.display or "").lower().startswith(("riot vanguard", "faceit")):
                continue
            start = None
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Services\{name}") as k:
                    start = SERVICE_START.get(winreg.QueryValueEx(k, "Start")[0])
                    try:
                        if winreg.QueryValueEx(k, "DelayedAutostart")[0] and start == "automatic":
                            start = "automatic (delayed)"
                    except OSError:
                        pass
            except OSError:
                pass
            out.append({"name": name, "display": e.display or name, "state": SERVICE_STATES.get(e.status.state, "?"),
                        "start": start or "?", "pid": e.status.pid or None})
        out.sort(key=lambda s: (s["state"] != "running", s["display"].lower()))
        return out
    finally:
        adv.CloseServiceHandle(h)


def perf():
    """One sample for the performance graphs: CPU (total and each thread), memory, graphics card, disk and network
    totals (the page turns totals into per-second rates)."""
    import hw
    vm = psutil.virtual_memory()
    per = psutil.cpu_percent(percpu=True)
    g = None
    try:
        g = hw.gpu()
    except Exception:
        pass
    d = n = None
    try:
        io = psutil.disk_io_counters()
        d = [io.read_bytes, io.write_bytes] if io else None
    except Exception:
        pass
    try:
        io = psutil.net_io_counters()
        n = [io.bytes_recv, io.bytes_sent] if io else None
    except Exception:
        pass
    return {"t": time.time(), "cpu": round(sum(per) / len(per), 1) if per else 0.0, "cores": [round(c) for c in per],
            "ram": round((vm.total - vm.available) / GB, 2), "ram_total": round(vm.total / GB, 1),
            "gpu": g.get("load") if g else None, "vram": round(g["vram_used"], 2) if g and g.get("vram_used") is not None else None,
            "vram_total": g.get("vram_total") if g else None, "gpu_name": g.get("name") if g else None,
            "disk": d, "net": n, "procs": len(psutil.pids()), "up": round(time.time() - psutil.boot_time())}


def _descendants(pids, snap):
    """Every process these started, directly or through others, read from the system's own table: nothing is
    opened. A "child" older than its parent is no child: the parent's number was handed out again."""
    kids = {}
    for pid, v in snap.items():
        par = snap.get(v[3])
        if par and pid not in (0, 4) and v[3] not in (0, 4, pid) and par[4] <= v[4]:
            kids.setdefault(v[3], []).append(pid)
    out, seen, todo = [], set(pids), list(pids)
    while todo:
        for c in kids.get(todo.pop(), ()):
            if c not in seen:
                seen.add(c)
                out.append(c)
                todo.append(c)
    return out


def _tree_ok(pid, name, own):
    """May this process go down with the app that started it? Judged by name and session, without opening it.
    Shells and helpers from the Windows folder (cmd, conhost, powershell) may: they belong to the app that
    started them. Riot, anti-cheat, drivers, security, Windows' core parts, Claude and Lanes never."""
    low = name.lower()
    if pid in own or pid in (0, 4) or pid in riot_pids() or low.startswith(RIOT_NAMES) or low.startswith(NOT_SAFE) \
            or low in POLITE_ONLY or low.startswith(WIN_NAMES):
        return False
    return _session(pid) == _session(os.getpid())


def _live(key, pids):
    """The listed processes that are still the same program (and, for a script row, the same script) and still
    safe to end."""
    name, _, ident = key.partition("|")
    live, own = [], _own_tree()
    if name in POLITE_ONLY:
        return live
    riot_pids(_snapshot())
    for pid in pids or []:
        try:
            p = psutil.Process(int(pid))
            if p.name().lower() != name or p.pid in own or not _closable(p.pid, name):
                continue
            if ident and _script_id(p)[1] != ident:
                continue
            live.append(p)
        except (psutil.Error, ValueError, TypeError):
            pass
    return live


def _tree(key, pids):
    live = _live(key, pids)
    if not live:
        return [], [], []
    snap, own, ends, kept = _snapshot(True), _own_tree(), [], []
    for c in _descendants([p.pid for p in live], snap):
        (ends if _tree_ok(c, snap[c][0], own) else kept).append((c, snap[c][0], snap[c][4]))
    return live, ends, kept


def app_tree(key, pids):
    """What End task tree would end, for the question Lanes asks first.
    {"n": listed processes, "ends": names of programs it started, "kept": names that would be left running}."""
    live, ends, kept = _tree(key, pids)
    return {"n": len(live), "ends": sorted({n for _, n, _ in ends}, key=str.lower), "count": len(ends),
            "kept": sorted({n for _, n, _ in kept}, key=str.lower)}


def end_tree(key, pids):
    """End a listed program and everything it started (Task Manager's End process tree). Protected programs
    among them are left running and named. {"ended", "kept": [names], "asked", "busy", "denied"}."""
    live, ends, kept = _tree(key, pids)
    ended, left = 0, {n for _, n, _ in kept}
    for p in live:
        try:
            _end_tracked(p)
            ended += 1
        except psutil.Error:
            left.add(p.name())
    for pid, name, born in ends:
        try:
            p = psutil.Process(pid)
            # still the process the table showed: same name, same start time (the table counts from 1601)
            if p.name() != name or abs(p.create_time() - (born / 1e7 - 11644473600)) > 2:
                continue
            _end_tracked(p)
            ended += 1
        except psutil.NoSuchProcess:
            pass  # went with its parent
        except psutil.Error:
            left.add(name)
    _panel_save()
    return {"asked": 0, "busy": 0, "denied": 0, "ended": ended, "kept": sorted(left, key=str.lower)}


def close_app(key, pids, force=False):
    """Close one listed program. Politely first: its windows get the same close request as clicking X, so it can
    ask to save. A program with no window, or force=True, is ended. Every pid is checked again first: still the
    same program (and, for a script row, still the same script), still safe to close.
    Returns {"asked": windows asked to close, "ended": processes ended, "busy": windows with a dialog open,
    "denied": windows Windows wouldn't let Lanes ask}."""
    name, _, ident = key.partition("|")
    none = {"asked": 0, "ended": 0, "busy": 0, "denied": 0}
    if name in POLITE_ONLY:  # only the X-button request, force or not; the process itself is never opened
        snap, wins, hwnds = _snapshot(), _windows_by_pid(), []
        for pid in pids:
            try:
                pid = int(pid)
            except (ValueError, TypeError):
                continue
            if pid in snap and snap[pid][0].lower() == name:
                hwnds += wins.get(pid, [])
        return {**none, **_ask_close(hwnds)}
    live, own = [], _own_tree()
    riot_pids(_snapshot())
    for pid in pids:
        try:
            p = psutil.Process(int(pid))
            if p.name().lower() != name or p.pid in own or not _closable(p.pid, name):
                continue
            if ident and _script_id(p)[1] != ident:
                continue  # the number now belongs to another script
            live.append(p)
        except (psutil.Error, ValueError, TypeError):
            pass
    if not force:
        wins = _windows_by_pid()
        hwnds = [h for p in live for h in wins.get(p.pid, [])]
        if hwnds:
            for p in live:
                try:
                    _wake_held(p)  # a paused app can't answer
                except psutil.Error:
                    pass
            _panel_save()
            return {**none, **_ask_close(hwnds)}
    if ident:  # a script's own worker processes (multiprocessing, node workers) end with it; other apps it started stay
        for p in list(live):
            try:
                live += [c for c in p.children(recursive=True) if c.name().lower() in RUNTIMES
                         and c.pid not in own and _closable(c.pid, c.name()) and c not in live]
            except psutil.Error:
                pass
    ended = 0
    for p in live:
        try:
            _wake_held(p)
            _end_tracked(p)
            ended += 1
        except psutil.Error:
            pass
    _panel_save()
    return {**none, "ended": ended}


def net_pause():
    """Apps a mode freezes while it limits the network. Cloud-sync apps are never among them, even if an older
    saved list names them."""
    return [n for n in (store.get("net_pause") or NET_PAUSE) if isinstance(n, str) and n.lower() not in CLOUD_SYNC]


def gpu_now():
    """Main graphics card reading, any brand (hw.gpu), or None."""
    try:
        import hw
        return hw.gpu()
    except Exception:  # no readable GPU, or the driver hiccuped: the report just shows no GPU peak
        return None


def gpu_load():
    g = gpu_now()
    return g["load"] if g else None


def track_heat(sess, g, now):
    """Session report: hottest GPU temperature, and how long the GPU or CPU slowed itself down (heat or power)."""
    try:
        import hw
        h = hw.heat(g)
    except Exception:
        return
    rec = sess.setdefault("heat", {"gpu_max": None, "gpu_slow_s": 0.0, "cpu_slow_s": 0.0, "cpu_min": None})
    dt = min(5.0, now - rec.get("_t", now))
    rec["_t"] = now
    if h["gpu_temp"] is not None:
        rec["gpu_max"] = max(rec["gpu_max"] or 0, h["gpu_temp"])
    if h["gpu_slowing"] or h["gpu_hot"]:
        rec["gpu_slow_s"] = round(rec["gpu_slow_s"] + dt, 1)
    if h["cpu_limit"] is not None:
        rec["cpu_min"] = min(rec["cpu_min"] if rec["cpu_min"] is not None else 100, h["cpu_limit"])
        if h["cpu_slowing"]:
            rec["cpu_slow_s"] = round(rec["cpu_slow_s"] + dt, 1)


def recover(old):
    """Undo what a Lanes that died mid-profile left changed: frozen apps, lowered priorities, Windows tweaks."""
    if not isinstance(old, dict):
        old = {}
    since = old.get("t") or (STATE.stat().st_mtime if STATE.exists() else None)
    pending = {"paused": [], "boosted": {}, "calmed": {}}
    if isinstance(old.get("owners"), dict):
        _MODE_IDS.update({pid: row for pid, row in old["owners"].items()
                          if pid.isdecimal() and isinstance(row, dict) and type(row.get("born")) in (int, float)})
    paused = old.get("paused")
    if isinstance(paused, list):
        for pid in paused:
            try:
                pending["paused"].extend(resume([int(pid)], since))
            except (ValueError, TypeError, OverflowError):
                continue
    for key in ("calmed", "boosted"):
        if isinstance(old.get(key), dict):
            for pid, priority in old[key].items():
                try:
                    retry = {int(pid): int(priority)}
                    restore_priority(retry, since)
                    if retry:
                        pending[key][str(pid)] = int(priority)
                except (ValueError, TypeError, OverflowError):
                    continue
    recover_panel()
    try:
        pending["tweaks"] = {}
        tweaks.undo(old.get("tweaks"), pending["tweaks"])
        pending["tweaks"] = pending["tweaks"] or None
    except Exception as e:  # recovery must finish the rest even if one tweak can't be undone
        pending["tweaks"] = old.get("tweaks")
        log(f"recover: {e!r}")
    sess = old.get("session")
    if isinstance(sess, dict) and sess.get("measuring"):
        try:
            tweaks.fps_stop(wait=2)  # the frame-rate helper of the mode that never ended
        except Exception as e:
            log(f"recover fps: {e!r}")
    return pending


def _lanes_alive(pid, state):
    """Is pid the Lanes that wrote this state? After a reboot the same number can belong to any program: it only
    counts if it is a Lanes (or Python, from source) that was already running when the state was last written."""
    try:
        p = psutil.Process(int(pid))
        names = {Path(sys.executable).name.lower(), "lanes.exe", "python.exe", "pythonw.exe", "py.exe"}
        if state.get("daemon_born"):
            return p.name().lower() in names and p.create_time() == state["daemon_born"]
        t = state.get("t") or STATE.stat().st_mtime
        return p.name().lower() in names and p.create_time() <= float(t)
    except psutil.AccessDenied:
        return True  # don't start a second daemon on an inconclusive lookup
    except (psutil.Error, OSError, ValueError, TypeError):
        return False


WATCH_EVERY = 20  # seconds between checks that the crash watcher is still there
_WATCH_PENDING = [0]  # startup deadline while waiting for the first watcher note
_WATCH_T = [None]  # when it was last started or checked; None: this process has no watcher (tests, one-off commands)


def _watched():
    """Is this Lanes' crash watcher still running? It notes itself in watcher.json when it starts."""
    w = load(HOME / "watcher.json", {})
    try:
        return w["of"] == os.getpid() and psutil.Process(w["pid"]).create_time() == w["born"]
    except psutil.AccessDenied:
        return True  # check again on the next tick
    except (psutil.Error, KeyError, TypeError, ValueError):
        return False


def keep_watched():
    """Start the crash watcher again if something ended it: without it a killed Lanes leaves apps paused."""
    if _WATCH_T[0] is None or time.monotonic() - _WATCH_T[0] < WATCH_EVERY:
        return
    _WATCH_T[0] = time.monotonic()
    if _watched():
        _WATCH_PENDING[0] = 0
    elif _WATCH_T[0] >= _WATCH_PENDING[0]:
        log("the crash watcher was gone: started again")
        spawn_watcher()


def watch(pid):
    """A delayed start or a missed watcher note can launch two workers. Only one owns recovery."""
    with _ownership(rf"Local\LanesWatcher-{pid}", 0) as acquired:
        if acquired:
            return _watch_parent(pid)


@contextmanager
def _ownership(name, timeout):
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    k.CreateMutexW.restype = wintypes.HANDLE
    handle = k.CreateMutexW(None, False, name)
    if not handle:
        log(f"watcher mutex unavailable: {ctypes.get_last_error()}")
        yield False
        return
    h = wintypes.HANDLE(handle)
    try:
        result = k.WaitForSingleObject(h, timeout)
        if result not in (0, 128):  # acquired or abandoned
            if result != 258 or timeout:
                log(f"watcher mutex wait failed: {ctypes.get_last_error()}")
            yield False
            return
        try:
            yield True
        finally:
            k.ReleaseMutex(h)
    finally:
        k.CloseHandle(h)


def _recovery_guard():
    # A retiring watcher and its replacement daemon must never restore in parallel.
    # Take this only for the state transition, never while waiting for parent exit.
    import hashlib
    profile = os.path.normcase(os.path.realpath(HOME))
    key = hashlib.sha256(os.fsencode(profile)).hexdigest()
    return _ownership(rf"Local\LanesRecovery-{key}", 60000)


def _watch_parent(pid):
    """Separate process: wait for Lanes (pid) to exit; if it died without cleaning up, clean up for it."""
    initial = load(STATE, {})
    if initial.get("daemon_pid") not in (pid, None):
        return
    try:
        save(HOME / "watcher.json", {"pid": os.getpid(), "of": pid, "born": psutil.Process().create_time()})
    except OSError as e:
        log(f"watcher note: {e!r}")
    born = initial.get("daemon_born")
    try:
        parent = psutil.Process(pid)
        if not born or parent.create_time() == born:
            parent.wait()  # the watcher lives for the lifetime of this daemon
    except psutil.NoSuchProcess:
        pass
    except psutil.Error:
        return  # a failed wait is not proof of exit
    with _recovery_guard() as acquired:
        if acquired:
            _recover_after_exit(pid, born)


def _recover_after_exit(pid, born):
    current = load(STATE, {})
    if current.get("daemon_pid") not in (pid, None) or (
            current.get("daemon_pid") == pid and born and current.get("daemon_born") != born):
        return
    try:  # every screen's colours back to its own
        import monitors
        monitors.release_layers()
    except Exception as e:
        log(f"watch screens: {e!r}")
    try:  # Windows' own proxy setting, or no browser would find the internet
        import proxies
        proxies.recover()
    except Exception as e:
        log(f"watch proxy: {e!r}")
    try:  # a refresh rate nobody said yes to yet
        import native_tray
        native_tray.RATE.recover()
    except Exception as e:
        log(f"watch refresh rate: {e!r}")
    recover_panel()  # panel pauses are undone even if the engine was stopped when Lanes died
    old = load(STATE, {})
    if not isinstance(old, dict):
        return
    if old.get("daemon_pid") == pid:  # a clean exit sets daemon_pid to None
        try:
            import mode_eq
            mode_eq.switch(None,None)
        except Exception as e:
            log(f"watch playback EQ: {e!r}")
        try:
            import mode_devices
            mode_devices.switch(None, None)
        except Exception as e:
            log(f"watch mouse: {e!r}")
        try:
            import sound_modes
            sound_modes.switch(None, None)
        except Exception as e:
            log(f"watch sound: {e!r}")
        try:
            import window_layouts
            window_layouts.switch(None, None)
        except Exception as e:
            log(f"watch window layouts: {e!r}")
        try:
            import modelook
            modelook.switch(None, None)
        except Exception as e:
            log(f"watch look: {e!r}")
        try:
            import mouse_prog
            if store.get("rgb_mode_profiles"):
                mouse_prog.apply_mode_rgb(old.get("profile"), None)
        except Exception as e:
            log(f"watch mode RGB: {e!r}")
        try:
            if store.get("nv_fan_override"):
                import hardware_controls
                hardware_controls.desktop_gpu_fan(undo=True)
        except Exception as e:
            log(f"watch GPU fan: {e!r}")
        pending = recover(old)
        sess = old.get("session") if isinstance(old.get("session"), dict) else {}
        if (sess.get("mouse") or MOUSE_RESTORE.exists()) and load(STATE, {}).get("daemon_pid") == pid:
            mouse(mouse_off)
        if old.get("vibrance"):  # a game's vibrance level was on the screen
            try:
                import vibrance
                vibrance.set_all(_desktop_level(vib_cfg()))
            except Exception as e:
                log(f"watch vibrance: {e!r}")
        try:  # a game's resolution was on a screen
            import gamescreen
            gamescreen.restore_all()
        except Exception as e:
            log(f"watch resolution: {e!r}")
        if load(STATE, {}).get("daemon_pid") in (pid, None):  # a new Lanes may have started meanwhile: its notes stay
            save(STATE, {**old, **pending, "profile": None,
                         "session": None, "daemon_pid": None})
            return pending


def spawn_watcher():
    _WATCH_T[0] = time.monotonic()
    # Accelerated checks can run before a detached launch has imported Lanes.
    # Once the note appears, a dead worker is replaced on the very next check.
    _WATCH_PENDING[0] = _WATCH_T[0] + 20
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--watch", str(os.getpid())]
    else:
        cmd = [str(Path(sys.executable).with_name("pythonw.exe")), str(Path(__file__).resolve()), "watch",
               str(os.getpid())]
    shell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "cmd.exe"
    # through "start", so the watcher isn't Lanes' child: ending Lanes with everything under it must not end the watcher too.
    # Every part in quotes, as a folder's name may hold & or ^
    line = f'"{shell}" /c start "" /b ' + " ".join(f'"{c}"' for c in cmd)
    try:
        subprocess.Popen(line, creationflags=subprocess.CREATE_NO_WINDOW, close_fds=True)
    except OSError as e:
        _WATCH_PENDING[0] = 0
        log(f"watcher: {e}")


def daemon(app_rules=None, studio_rules=None, startup=None):
    HOME.mkdir(parents=True, exist_ok=True)
    QUEUE.mkdir(exist_ok=True)
    with _recovery_guard() as acquired:
        if not acquired:
            raise RuntimeError("Cannot start Lanes while recovery ownership is unresolved")
        old = load(STATE, {})
        if not isinstance(old, dict):
            old = {}
        if old.get("daemon_pid") and old["daemon_pid"] != os.getpid() and _lanes_alive(old["daemon_pid"], old):
            sys.exit(f"Lanes daemon already running (pid {old['daemon_pid']}).")
        _MODE_IDS.clear()
        _DAEMON_BORN[0] = psutil.Process().create_time()
        previous = old.get("daemon_pid")
        reused = previous == os.getpid() and old.get("daemon_born") and old["daemon_born"] != _DAEMON_BORN[0]
        if type(previous) is int and previous > 0 and (previous != os.getpid() or reused):
            # Startup won the lock before the outgoing watcher. Finish the
            # same device and mode teardown before replacing its ownership.
            pending = _recover_after_exit(previous, old.get("daemon_born"))
            old = load(STATE, {})
            if pending is None or not isinstance(old, dict) or old.get("daemon_pid") is not None:
                raise RuntimeError("Previous Lanes recovery did not finish")
        else:
            pending = recover(old)
        if startup is not None:
            startup()
        save(STATE, {**old, **pending, "t": time.time(),
                     "daemon_pid": os.getpid()})
    spawn_watcher()  # and if this Lanes is force-killed, the watcher does the same
    # shortcut: jobs running before a daemon restart are forgotten, not re-adopted
    # mouse curve files lost (a cleaned ~/.lanes)? lanes.db remembers them: write them back
    with store.one():
        with_curves = [k[6:] for k in ("mouse:everyday", *(f"mouse:{n}" for n in profiles())) if store.get(k)]
    for name in with_curves:
        if not (MOUSE / f"{name}.json").exists():
            MOUSE.mkdir(parents=True, exist_ok=True)
            (MOUSE / f"{name}.json").write_text(store.get(f"mouse:{name}"))
    _startup_curve()
    paused = set(pending["paused"])
    boosted = {int(k): v for k, v in {**pending["calmed"], **pending["boosted"]}.items()}
    focus = {}
    for pid in paused | boosted.keys():
        _TOUCHED.setdefault(pid, old.get("t"))
    mode_changed(None, None)  # a look left on by a crash goes back
    print("Lanes running. Ctrl+C to stop (running jobs keep going).")
    vib = threading.Thread(target=vibrance_loop, daemon=True)
    vib.start()
    try:
        loop([], paused, boosted, focus, app_rules, studio_rules)
    finally:
        STOP.set()
        _JOB_PROCS.clear()
        vib.join(timeout=3)  # puts the desktop vibrance back
        paused.intersection_update(resume(paused))
        restore_priority(boosted)
        restore_priority(focus)
        mouse(mouse_off)
        mode_changed(ON_MODE[0], None, wait=True)
        save(STATE, {**load(STATE, {}), "paused": sorted(paused), "profile": None, "daemon_pid": None,
                     "boosted": {str(k): v for k, v in {**boosted, **focus}.items()}})


GAME_MODES = ("Gaming", "Baseline")


def game_mode(name, profile):
    """A work trigger alone should never activate game restrictions."""
    return name in GAME_MODES or bool(profile.get("auto_games") or profile.get("measure"))


def current_game(triggers, names, front, previous):
    """Follow the foreground game. Keep it through Alt+Tab until it exits."""
    matches = [name for name in triggers if name in names]
    return next((name for name in matches if front in names[name]),
                previous if previous in matches else next(iter(matches), None))


def loop(running, paused, boosted, focus, app_rules=None, studio_rules=None):
    global ACTIVE
    applied_rule=None
    applied_app = None
    cur = None  # name of the profile currently in effect
    state = load(STATE, {})
    pending_tweaks = state.get("tweaks") or {}
    sess, last = None, state.get("last")  # before/after record of the current and the last profile run
    calmed = {}  # pid -> priority class before calm_cpu lowered it
    purged = [0.0]  # when standby memory was last cleared

    def close_session():
        """Undo the profile's Windows tweaks and calmed priorities; return the finished record (also logged).
        Each part is tried on its own: one that fails must not stop the others or make the undo run again."""
        nonlocal pending_tweaks
        pending_tweaks = {}
        try:
            left = list(tweaks.undo(sess.get("tweaks"), pending_tweaks) or [])
        except Exception as e:
            pending_tweaks = sess.get("tweaks") or {}
            left = ["Windows settings"]
            log(f"undo: {e!r}")
        if left:
            log("not put back: " + ", ".join(left))
        restore_priority(calmed)
        if sess.get("measuring"):
            try:
                sess["fps"] = tweaks.fps_stop()
            except Exception as e:
                sess["fps"] = None
                log(f"fps stop: {e!r}")
            sess.pop("measuring", None)
        done = {**sess, "end": time.time(), "ram_after": round(psutil.virtual_memory().available / GB, 1),
                "not_restored": left}
        # A crash during the next mode switch (or a failed dashboard tick) must
        # not replay successful restores. Keep only outstanding work in both files.
        # Keep the profile name until mode_changed runs. Crash recovery uses it for RGB.
        try:
            save(STATE, {**load(STATE, {}), "session": None, "last": done,
                         "paused": sorted(paused), "tweaks": pending_tweaks or None,
                         "calmed": {str(k): v for k, v in calmed.items()},
                         "boosted": {str(k): v for k, v in {**boosted, **focus}.items()}})
        except OSError as e:
            log(f"restore record not saved: {e!r}")
        try:
            store.add_session(done)
        except Exception as e:
            log(f"session not saved: {e!r}")
        return done

    fails = 0
    next_mouse_retry = time.monotonic() + 5

    while not STOP.is_set():
        try:
            keep_watched()
            if time.monotonic() >= next_mouse_retry:
                next_mouse_retry = time.monotonic() + 5
                _retry_mouse()
            stats = load(STATS, {}) if running else None
            manual = active = ACTIVE
            legacy = studio = names = None
            studio_enabled = studio_rules is not None and studio_rules.enabled()
            rules_enabled = app_rules is not None and not active and app_rules.enabled()
            profs = profiles() if active or rules_enabled or studio_enabled else {}
            if studio_enabled or rules_enabled:
                snapshot = cache(_rules210_snapshot) if studio_enabled else _rules210_snapshot
            if studio_enabled:
                studio, names = studio_rules.match(profs, snapshot, manual=bool(manual))
            if app_rules is not None:
                if rules_enabled and not studio:
                    legacy, names = app_rules.match(profs, snapshot)
                else:
                    app_rules.clear()
            automatic = bool(legacy or studio)
            app = None
            if studio:
                app, active = studio.app, studio.mode
            elif legacy:
                app, active = legacy
            snapshot_failed = bool(legacy and names is None)
            if manual or names is None:
                names = by_name() if profs.get(active) and not snapshot_failed else {}
            prof = profs.get(active) if active else None
            trig = [app] if app else [t.lower() for t in prof.get("trigger", [])] if prof else []
            gaming = bool(prof and game_mode(active, prof))
            previous = sess.get("game") if sess and active == cur else None
            front = front_pid() if gaming else None
            rule = None
            if prof and active == "Gaming":
                import graphics_pref
                if automatic and snapshot_failed:
                    rule = applied_rule if app == previous else None
                else:
                    rule = graphics_pref.match({app: names.get(app, [])} if app else names, front, previous)
                if rule and not app:
                    trig.insert(0, Path(rule[0]).name.lower())
            if not app and prof and prof.get("auto_games"):
                trig += [g for g in auto_games() if g not in trig]  # never paused or calmed either
            waits = bool(trig) or bool(prof and prof.get("auto_games"))  # off until a game runs
            want = active if prof and (automatic or not waits or any(t in names for t in trig)) else None

            target = (app or current_game(trig, names, front, previous)) if gaming else None
            if rule:
                if Path(rule[0]).name.lower() == target:
                    profs = dict(profs, Gaming=graphics_pref.tune(prof, rule[1]))
                else:
                    rule = None  # the rule belongs to a game in the background

            alive = []
            for job in running:
                procs = job_tree(job, tracking=True)
                if procs is None:
                    alive.append(job)
                    continue
                if not procs:
                    _JOB_PROCS.pop(job["id"], None)
                    stats[job["kind"]] = round(max(stats.get(job["kind"], 0), job["peak_gb"]), 2)
                    save(STATS, stats)
                    print(f"done  {job['id']} {job['kind']} peak {job['peak_gb']:.1f} GB")
                    continue
                job["rss_gb"] = tree_gb(procs)
                job["peak_gb"] = max(job["peak_gb"], job["rss_gb"])
                alive.append(job)
            running = alive

            if not cur:
                if paused:
                    paused.intersection_update(resume(paused))
                if boosted:
                    restore_priority(boosted)
                if calmed:
                    restore_priority(calmed)
            guard = app_rules.transition(legacy) if app_rules is not None else nullcontext(True)
            studio_guard = studio_rules.transition(studio) if studio_rules is not None else nullcontext(True)
            automatic_session = (app, active) if automatic else None
            with guard as current, studio_guard as studio_current:
                if not current or not studio_current or ACTIVE != manual:
                    # A rule was edited or a manual selection arrived during this scan.
                    # Re-evaluate before changing Windows settings.
                    continue
                if want != cur or rule != applied_rule or target != previous or applied_app != automatic_session:
                    applied_rule=rule
                    if cur:
                        print(f"{cur} OFF: resuming")
                        paused.intersection_update(resume(paused))
                        restore_priority(boosted)
                        mouse(mouse_off)
                        last, sess = close_session(), None
                        p_cur = profs.get(cur, {})
                        if not applied_app and not want and ONE_MATCH and ACTIVE == cur and (p_cur.get("trigger") or p_cur.get("auto_games")):
                            ACTIVE = None  # the game closed: switch off until the next Activate
                    if cur!=want:
                        mode_changed(cur, want)
                    applied_app = automatic_session
                    cur = want
                    if cur:
                        print(f"{cur} ON")
                        sess = {"profile": cur, "start": time.time(), "paused": {}, "boosted": {}, "calmed": {},
                                "freed": 0.0, "ram_before": round(psutil.virtual_memory().available / GB, 1),
                                "mouse": bool(profs[cur].get("rawaccel")), "peak": {"cpu": 0, "gpu": 0, "ram_gb": 0}}
                        sess["game"] = target
                        sess["gaming"] = gaming
                        if rule:
                            sess["game_rule"]=rule[1]
                        sess["tweaks"] = {}

                        def keep(s=sess):  # each Windows change is on disk before it is made
                            save(STATE, {**load(STATE, {}), "t": time.time(), "tweaks": s["tweaks"]})
                        try:
                            if pending_tweaks:  # what the last mode couldn't put back: try once more
                                sess["tweaks"] = dict(pending_tweaks)
                                still = {}
                                tweaks.undo(pending_tweaks, still)
                                sess["tweaks"] = pending_tweaks = still
                                keep()
                            tweaks.apply(tweaks.without(profs[cur], sess["tweaks"]), sess["tweaks"], keep)
                        except Exception as e:  # what was changed so far is on record and will be undone
                            log(f"tweaks: {e!r}")
                        if profs[cur].get("measure") and sess["game"]:
                            save(STATE, {**load(STATE, {}), "session": dict(sess, measuring=True)})
                            why = tweaks.fps_start(sess["game"])
                            sess["measuring"] = why is None
                            sess["fps_why"] = why
                        curve = game_mouse(sess["game"]) or profs[cur].get("rawaccel")  # a game's own curve wins
                        if curve:
                            sess["mouse"] = True
                            save(STATE, {**load(STATE, {}), "session": sess})
                            mouse(mouse_on, curve)
                        if profs[cur].get("free_ram"):  # once, as the profile starts; never the apps it boosts
                            # in the background: trimming 600 apps takes many seconds when memory is tight,
                            # and the mode must show as on (and pause things) at once
                            keep_apps = profs[cur].get("boost", []) + ([app] if app else [])
                            def trim_all(s=sess, keep=named_pids(names, keep_apps)):
                                if not ram_short():  # trimming when RAM is plentiful only makes apps reload later
                                    s["ram_plenty"] = True
                                    print("RAM plentiful: not trimmed")
                                    return
                                s["freed"] = round(free_ram(keep), 1)
                                print(f"freed {s['freed']:.1f} GB")
                            threading.Thread(target=trim_all, daemon=True).start()
                    if studio_rules is not None:
                        studio_rules.mode_changed()
                    low = bool(profs.get(cur, {}).get("pause_heavy_jobs")) if cur else False
                    for job in running:
                        set_priority(job, low, boosted)  # only a gaming-style profile slows other Lanes jobs
            on = profs.get(cur, {}) if cur else {}
            if cur:  # every tick, so an app opened mid-session is caught too
                targets = named_pids(names, on.get("pause", []) + (net_pause() if on.get("limit_net") else []))
                if on.get("pause_heavy_jobs"):
                    targets |= {p.pid for j in running if j["heavy"] for p in job_tree(j)}
                todo = targets - paused
                if automatic:
                    todo.difference_update(names.get(app, ()))
                newly = pause(todo, skip=[*trig, *CLOUD_SYNC])
                paused.update(newly)
                sess["paused"].update({str(pid): {"name": n, "before_gb": gb} for pid, (n, gb) in newly.items()})
                raise_priorities(named_pids(names, on.get("boost", [])) - paused, boosted)
                for pid in set(boosted) - set(map(int, sess["boosted"])):
                    try:
                        sess["boosted"][str(pid)] = psutil.Process(pid).name()
                    except psutil.Error:
                        pass
                for pid, rec in sess["paused"].items():  # RAM it holds now, for the "after" column
                    try:
                        rec["now_gb"] = round(psutil.Process(int(pid)).memory_info().rss / GB, 2)
                    except psutil.Error:
                        rec["now_gb"] = 0.0
                if on.get("calm_cpu"):
                    keep = paused | set(boosted) | {front_pid()} | {p.pid for j in running for p in job_tree(j)}
                    if automatic:
                        keep.update(names.get(app, ()))
                    calm(calmed, keep, trig)
                    for pid in set(calmed) - set(map(int, sess["calmed"])):
                        try:
                            sess["calmed"][str(pid)] = psutil.Process(pid).name()
                        except psutil.Error:
                            pass
                if on.get("purge_standby") and time.time() - purged[0] > 300 and tweaks.standby_low():
                    purged[0] = time.time()  # like ISLC: clear cached memory only when free memory runs low
                    sess["purges"] = sess.get("purges", 0) + 1
                    threading.Thread(target=tweaks.admin, args=("purge", 5), daemon=True).start()
                pk, gn = sess["peak"], gpu_now()  # session report: the highest load seen
                pk["cpu"] = max(pk["cpu"], round(psutil.cpu_percent(None)))
                pk["gpu"] = max(pk["gpu"], (gn or {}).get("load") or 0)
                track_heat(sess, gn, time.time())
                pk["ram_gb"] = max(pk["ram_gb"], round(psutil.virtual_memory().used / GB, 1))

            front = front_pid()  # every tick: remembers which app is in front for when Lanes' own window is
            fg = front if FOCUS.is_set() or on.get("focus") else None
            if fg not in focus:
                restore_priority(focus)
                if fg and fg not in paused and fg not in boosted:
                    raise_priority(fg, focus)

            if cur and sess and ((sess.get("tweaks") or {}).get("updates") or {}).get("asked") \
                    and time.time() - sess.get("upd_t", sess.get("start", 0)) > 300:
                sess["upd_t"] = time.time()
                try:
                    tweaks.admin("updates_off", wait=0)  # queued, not waited for
                except Exception as e:
                    log(f"updates: {e!r}")

            # a just-started job hasn't grown yet: count its expected growth as already used
            pending = sum(max(0.0, estimate(j, stats) - j["rss_gb"]) for j in running)
            avail = psutil.virtual_memory().available / GB - pending

            queued = queue_read()
            job = None
            if queued:
                if stats is None:
                    stats = load(STATS, {})
                job = pick(queued, avail, bool(cur), stats, float(on.get("reserve_gb", 0)),
                           bool(on.get("pause_heavy_jobs")), video_reservations(running))
            game = bool(on.get("pause_heavy_jobs"))
            if job:
                try:
                    (QUEUE / f"{job['id']}.json").unlink()
                except FileNotFoundError:  # cancelled after queue_read
                    queued.remove(job)
                    job = None
            if job:
                try:
                    job["pid"] = launch(job)
                except (OSError, ValueError) as e:  # not found, not allowed: kept in queue\failed, with why
                    log(f"job {job['id']} couldn't start: {e!r}")
                    queued.remove(job)
                    try:
                        (QUEUE / "failed").mkdir(exist_ok=True)
                        save(QUEUE / "failed" / f"{job['id']}.json", {**job, "error": repr(e)[:300]})
                    except OSError:
                        pass
                else:
                    job.update(rss_gb=0.0, peak_gb=0.0, started=time.time())
                    job_tree(job, tracking=True)
                    running.append(job)
                    if game:
                        set_priority(job, True, boosted)
                    print(f"start {job['id']} {job['kind']} (~{estimate(job, stats):.1f} GB) pid {job['pid']}")
                    queued.remove(job)

            tracked = paused | boosted.keys() | calmed.keys() | focus.keys()
            for pid in list(_MODE_IDS):
                if int(pid) not in tracked:
                    _MODE_IDS.pop(pid)
            save(STATE, {"daemon_pid": os.getpid(), "t": time.time(), "profile": cur, "avail_gb": round(avail, 1), "paused": sorted(paused),
                         "running": running, "queued": sorted(queued, key=lambda j: j["created"]),
                         "session": sess, "last": last, "vibrance": VIB_NOW,
                         "tweaks": sess.get("tweaks") if sess else pending_tweaks or None, "calmed": {str(k): v for k, v in calmed.items()},
                         "boosted": {str(k): v for k, v in {**boosted, **focus}.items()}})
            fails = 0
        except Exception as e:  # one bad tick (a typo in profiles.json, an odd process) must not stop Lanes
            fails += 1
            log(f"tick error: {e!r}")
            if fails == 5:  # ten seconds of nothing working: a broken engine must not sit on frozen apps
                log("the engine keeps failing: paused apps resumed and priorities put back")
                paused.intersection_update(resume(paused))
                for d in (boosted, calmed, focus):
                    restore_priority(d)
        STOP.wait(TICK)
    if sess:  # Quit or Stop mid-profile. Apps first: undoing the Windows tweaks can wait on the admin helper
        paused.intersection_update(resume(paused))
        restore_priority(boosted)
        close_session()


def submit(cmd, cwd=None, kind=None, heavy=False, mem_gb=None, video_gb=None, adapter=None):
    QUEUE.mkdir(parents=True, exist_ok=True)
    job = {"id": uuid.uuid4().hex[:6], "cmd": cmd, "cwd": cwd and str(Path(cwd).resolve()),
           "kind": kind or Path(cmd[0]).stem.lower(), "heavy": heavy,
           "mem_gb": mem_gb, "video_gb":video_gb, "adapter":adapter, "created": time.time()}
    save(QUEUE / f"{job['id']}.json", job)
    print(f"queued {job['id']} ({job['kind']})")
    state = load(STATE, {})
    if not (state.get("daemon_pid") and _lanes_alive(state["daemon_pid"], state)):
        print("note: the daemon isn't running. Start it with: py lanes.py daemon")


def claude(repo, branch=None, extra=()):
    repo = Path(repo).resolve()
    branch = branch or time.strftime("lanes-%m%d-%H%M%S")
    wt = repo.parent / f"{repo.name}.lanes" / branch
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-b", branch, str(wt)], check=True, timeout=120)
    submit(["claude", *extra], cwd=wt, kind="claude")


def status():
    s = load(STATE, {})
    up = s.get("daemon_pid") and _lanes_alive(s["daemon_pid"], s)
    print(f"daemon: {'running' if up else 'NOT running'}   profile: {s.get('profile') or 'off'}"
          f"   usable free RAM: {s.get('avail_gb', '?')} GB   paused processes: {len(s.get('paused', []))}")
    for j in s.get("running", []):
        print(f"  run   {j['id']}  {j['kind']:<10} {j['rss_gb']:.1f} GB  pid {j['pid']}{'  heavy' if j['heavy'] else ''}")
    for j in sorted(queue_read(), key=lambda j: j["created"]):
        print(f"  wait  {j['id']}  {j['kind']:<10} {' '.join(j['cmd'])}")


def cancel(job_id):
    if not re.fullmatch(r"[\w-]{1,64}", str(job_id)):  # a name in the queue folder, never a path
        return print(f"{job_id} isn't a job")
    f = QUEUE / f"{job_id}.json"
    if f.exists():
        f.unlink()
        print(f"cancelled {job_id}")
    else:
        print(f"{job_id} isn't queued (already started? close its window to stop it)")


def selftest():
    j = lambda i, kind, heavy=False, mem=None: {"id": i, "kind": kind, "heavy": heavy, "mem_gb": mem, "created": i}
    q = [j(1, "blender", heavy=True), j(2, "claude")]
    assert pick(q, 100, False, {})["id"] == 1                  # FIFO
    assert pick(q, 100, True, {})["id"] == 2                   # heavy skipped in game mode
    assert pick(q, RESERVE_GB + 3.9, False, {}) is None        # blender needs 4 GB: wait, don't jump the queue
    assert pick(q, RESERVE_GB + 4, False, {})["id"] == 1
    assert pick([j(3, "x", mem=10)], RESERVE_GB + 9, False, {}) is None   # --mem overrides
    assert pick([j(4, "blender")], RESERVE_GB + 3, False, {"blender": 2.5})["id"] == 4  # learned size
    assert pick([j(2, "claude")], RESERVE_GB + 1, True, {}) is None       # game reserve applies
    assert pick(q, 100, True, {}, 0, hold_heavy=False)["id"] == 1         # Rendering-style profile runs heavy jobs
    assert pick([j(2, "claude")], RESERVE_GB + 1, True, {}, 0)["id"] == 2  # profile with no extra reserve
    print("selftest ok")


def main(argv):
    if not argv:
        sys.exit(__doc__)
    cmd, rest = argv[0], argv[1:]
    if cmd == "daemon":
        global ONE_MATCH, ACTIVE
        ONE_MATCH = False
        ACTIVE = "Gaming"
        daemon()
    elif cmd == "run":
        if "--" not in rest:
            sys.exit("usage: lanes run [--heavy] [--mem GB] [--kind NAME] [--cwd DIR] -- <command...>")
        i = rest.index("--")
        opts, prog = rest[:i], rest[i + 1:]
        if not prog:
            sys.exit("nothing to run after --")
        val = lambda name: opts[opts.index(name) + 1] if name in opts else None
        mem = val("--mem")
        submit(prog, cwd=val("--cwd"), kind=val("--kind"), heavy="--heavy" in opts,
               mem_gb=float(mem) if mem else None)
    elif cmd == "claude":
        extra = rest[rest.index("--") + 1:] if "--" in rest else []
        pos = rest[:rest.index("--")] if "--" in rest else rest
        if not pos:
            sys.exit("usage: lanes claude <repo> [branch] [-- <claude args...>]")
        claude(pos[0], pos[1] if len(pos) > 1 else None, extra)
    elif cmd == "status":
        status()
    elif cmd == "cancel" and rest:
        cancel(rest[0])
    elif cmd == "selftest":
        selftest()
    elif cmd == "watch" and rest:  # started by daemon(); not for people
        watch(int(rest[0]))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
