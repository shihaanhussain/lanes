"""Protections made on the laptop in the 1.49 days and lost since. Files are made in a scratch folder; Windows, screens,
sound and programs are stand-ins."""
import ast, json, os, sqlite3, stat, subprocess, sys, threading, time, types
from contextlib import contextmanager, nullcontext
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, call, patch

src, tmp = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
sys.path.insert(0, str(src))
tmp.mkdir(parents=True, exist_ok=True)
assert os.environ.get("LANES_HOME") and Path(os.environ["LANES_HOME"]) != Path.home() / ".lanes", "needs a scratch LANES_HOME"
import ai_manager, checkup, cleaner, disks, dupes, lanes, modelook, monitors, native_tray, sound_modes, storage, store, tweaks

results = []
def check(name, ok, got=""):
    results.append(bool(ok))
    print("PASS" if ok else "FAIL", name, "" if ok else got, flush=True)
def raises(kind, f, *a):
    try: f(*a)
    except kind: return True
    except Exception: pass
    return False

# --- names that are really paths
lanes.QUEUE.mkdir(parents=True, exist_ok=True)
outside = lanes.QUEUE.parent / "keepme.json"; outside.write_text("{}")
job = lanes.QUEUE / "abc123.json"; job.write_text("{}")
lanes.cancel("../keepme"); lanes.cancel(None); lanes.cancel("abc123")
check("cancelling a job never leaves the queue folder", outside.exists() and not job.exists())
with patch.object(lanes, "ra", return_value="{}"):
    bad = [n for n in ("../state", str(tmp / "settings"), "_restore", "x:stream", "", " ", "a.", None) if not raises(RuntimeError, lanes.mouse_save, n)]
    check("a curve's name can't be a path", not bad, bad)
    check("ordinary names still save", lanes.mouse_save("3D & Rendering").exists() and lanes.mouse_save("everyday").exists())

# --- profiles.json by hand
p = lanes._valid_profiles({"Mine": dict(pause_updates="false", power="No", pause_heavy_jobs="0", limit_net=""), "Yes": dict(power=True, limit_net="true")})
check("the word false isn't a yes", not any(p["Mine"][k] for k in ("pause_updates", "power", "pause_heavy_jobs", "limit_net")) and p["Yes"]["power"] and p["Yes"]["limit_net"])
engine = (src / "lanes.py").read_text(encoding="utf8")
check("a cloud drive's app started by a paused one is never frozen", "skip=[*trig, *CLOUD_SYNC]" in engine)

# --- the crash watcher and a new Lanes
dead = 4000000000
real_process = lanes.psutil.Process
with patch.object(lanes.psutil, "Process", side_effect=lambda pid=None: real_process(pid)), patch.object(lanes, "recover_panel"), \
     patch.dict(sys.modules, {k: Mock() for k in ("mode_eq", "mode_devices", "sound_modes", "modelook", "monitors", "gamescreen", "mouse_prog", "hardware_controls", "proxies")}):
    def restart(*a, **k):
        lanes.save(lanes.STATE, dict(daemon_pid=777, profile="Focus"))
        return []
    lanes.save(lanes.STATE, dict(daemon_pid=dead, t=20, profile="Code", tweaks={"dnd": {"old": 0}}))
    with patch.object(tweaks, "undo", side_effect=restart):
        lanes.watch(dead)
    check("cleaning up after a crash never wipes a new Lanes' notes", lanes.load(lanes.STATE, {}).get("daemon_pid") == 777, lanes.load(lanes.STATE, {}))

# --- the window's own calls, cut out of lanes_app.pyw
tree = ast.parse((src / "lanes_app.pyw").read_text(encoding="utf8"))
def cut(name):
    n = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)
    n.decorator_list = []
    env = dict(lanes=L, os=NS(startfile=opened.append), threading=threading, tray_refresh=lambda: None, time=time, json=json, tweaks=T, cleaner=cleaner, CLEAN={})
    exec(compile(ast.Module([n], []), name, "exec"), env)
    return env[name]
opened, killed = [], []
L = NS(ACTIVE="Focus", profiles=lambda: {"Focus": {}, "Code": {}}, JOBS_HELD={7: "demo"}, resume=Mock(return_value=set()), job_hold=Mock(), STOP=threading.Event(),
       cancel=Mock(), job_tree=lambda j: [NS(pid=7, kill=lambda: killed.append(7))], apply=lambda ps, f: [f(x) for x in ps])
T = NS(HOME=tmp, ADMIN_NOTES=tmp, admin_old=lambda: False, admin=lambda *a, **k: dict(t=1.0, ok=True))
link = cut("open_link")
for u in ("https://bad.example\\@github.com/", "https://github.com:1234/", "https://github.com@bad.example/", "http://github.com/", "https://user@github.com/"): link(None, u)
check("a trick address doesn't open", not opened, opened)
link(None, "https://github.com/shihaanhussain/lanes/releases?q=a%20b"); link(None, "ms-settings:privacy-webcam")
check("Lanes' own links still open", len(opened) == 2, opened)
me = NS(_activation_lock=threading.RLock(), _plug=NS(owned=True), _studio220=NS(clear=Mock()),
        running=lambda: True, _manual={"j"}, _thread=NS(join=lambda timeout: None), _job=lambda i: None)
act = cut("activate")
check("a mode that is gone doesn't replace the one that is on", act(me, "Removed") == "Focus" and act(me, ["x"]) == "Focus" and act(me, "Code") == "Code" and act(me, None) is None)
check("only valid manual mode changes clear the Studio selection", me._studio220.clear.call_args_list == [call(), call()])
cut("start_stop")(me)
check("stopping the engine lets go of jobs paused by hand", L.resume.call_args.args[0] == {7} and L.job_hold.call_args.args == ({7}, False) and not me._manual and L.STOP.is_set(), L.job_hold.call_args)
end = cut("end_job")
end(me, "w", True)
check("a waiting job leaves the queue", L.cancel.call_args.args == ("w",))
me._job = lambda i: dict(id=i)
check("a waiting job that has just started isn't ended", "left it running" in (end(me, "w", True) or "") and not killed)
end(me, "w"); check("a running job still ends", killed == [7])
(tmp / "clean_result.json").write_text(json.dumps(dict(t=1.0, result={"a": dict(freed=3), "b": dict(freed=100)})))
got = cut("admin_clean")(["a", "c"])
check("only the places asked for are counted", got["a"]["freed"] == 3 and "b" not in got and got["c"]["why"], got)

# --- cleaning, with real files in the scratch folder
box = tmp / "files"; box.mkdir()
real, cache = box / "Documents", box / "Cache"
real.mkdir(); (real / "letter.txt").write_text("mine")
made = subprocess.run(["cmd", "/c", "mklink", "/J", str(cache), str(real)], capture_output=True).returncode == 0
check("a link stands in for a cache folder", made)
check("a cache folder that is a link is left alone", cleaner._units(str(cache), {}, time.time() + 9) == [] and cleaner._remove(str(cache), True) == (0, 0, 1) and (real / "letter.txt").exists())
odd = box / "A[1]"; odd.mkdir()
with patch.object(cleaner, "_never", return_value=False):
    check("a folder with [ ] in its name is read as it is", cleaner._expand(dict(paths=[str(odd)])) == [str(odd)])
ro = box / "locked.bin"; ro.write_text("x"); os.chmod(ro, stat.S_IREAD)
with patch.object(cleaner.os, "remove", side_effect=PermissionError):
    check("a read-only file that won't go stays read-only", cleaner._remove(str(ro), False) == (0, 0, 1) and ro.stat().st_file_attributes & 1)
check("a read-only file that can go goes", cleaner._remove(str(ro), False)[1] == 1 and not ro.exists())
twin, other = box / "one.bin", box / "two.bin"; twin.write_text("x"); os.link(twin, other); os.chmod(twin, stat.S_IREAD)
with patch.object(cleaner.os, "remove", side_effect=PermissionError):
    cleaner._remove(str(twin), False)
check("a file with a second name keeps its settings", bool(other.stat().st_file_attributes & 1))
os.chmod(twin, stat.S_IWRITE)
run = lambda codes: patch.object(cleaner.subprocess, "run", side_effect=lambda a, **k: NS(**dict(zip(("returncode", "stdout"), codes(a)))))
with run(lambda a: (5, "")), patch.object(cleaner, "_expand") as walk:
    r = cleaner.clean(["wu_cache"], elevated=True)["wu_cache"]
    check("not knowing if updates are running isn't a go-ahead", r["why"] and not walk.called, r)
asked = []
def services(a):
    if a[0] == "sc":
        asked.append(a[2]); return (0, "RUNNING" if a[2] == "wuauserv" and asked.count("wuauserv") == 1 else "STOPPED")
    return (0, "")
with run(services), patch.object(cleaner, "_expand", return_value=[]):
    r = cleaner.clean(["wu_cache"], elevated=True)["wu_cache"]
    check("Windows Update that doesn't come back is said", "start again" in (r["why"] or ""), r)
with patch.dict(os.environ, SystemRoot=str(box)), patch.object(dupes.threading, "Thread") as t:
    check("duplicates never looks inside Windows", raises(ValueError, dupes.start, str(box)) and raises(ValueError, dupes.start, str(real)) and not t.called)
with patch.dict(storage._SCANS, {str(real): dict(tree=[str(real), 4, 1, {"letter.txt": ["letter.txt", 4, 1, None, ""]}, ""])}, clear=True), patch.object(subprocess, "Popen") as show:
    (box / "Documents2").mkdir(); (box / "Documents2" / "x.txt").write_text("x")
    check("Show in folder only for what was scanned", storage.reveal(real / "letter.txt") and not storage.reveal(box / "Documents2" / "x.txt") and not storage.reveal(str(real) + r"\..\one.bin") and show.call_count == 1)

# --- records
db = {}
start = time.mktime((2026, 6, 10, 1, 0, 0, 0, 0, -1))
with patch.object(disks.store, "get", db.get), patch.object(disks.store, "put", db.__setitem__):
    for i in range(12): disks.remember({"1": {"wear": i}}, now=start + i * 6 * 3600)
check("drive history gains a point each day, however often it is read", len(db["disk_hist"]["1"]) == 3, len(db["disk_hist"]["1"]))
def database():
    c = sqlite3.connect(":memory:"); c.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT, updated REAL)")
    c.execute("CREATE TABLE sessions (id INTEGER PRIMARY KEY, start REAL, end REAL, profile TEXT, game TEXT, data TEXT)"); return c
here, there = database(), database()
here.execute("INSERT INTO settings VALUES ('profiles', '{}', 1)"); there.execute("INSERT INTO settings VALUES ('profiles', ?, 2)", (b"bad",))
with patch.object(store, "_db", return_value=nullcontext(here)), patch.object(store.sqlite3, "connect", return_value=there):
    refused = raises(ValueError, store.restore, tmp / "fake.db")
check("a damaged backup replaces nothing", refused and here.execute("SELECT value FROM settings").fetchall() == [("{}",)])

# --- screens
db = {}
fake = patch.multiple(monitors.store, get=lambda k, d=None: json.loads(json.dumps(db.get(k, d))), put=lambda k, v: db.__setitem__(k, v))
with fake:
    a = NS(id="A", name="A", caps=lambda: "(vcp(10))", get=lambda c: (30, 100), set=lambda c, v: True, ramp_get=lambda: None, ramp_set=Mock(return_value=True))
    def shown(*ms, first=lambda: None):
        @contextmanager
        def enter(): first(); yield list(ms)
        return patch.object(monitors, "_open", enter)
    db["mon_layer"] = {"A": {"dim": 20}}
    with shown(a): monitors.reset_layer("A")
    check("a screen already put back keeps its calibration", not a.ramp_set.called and not db["mon_layer"])
    db.update(mon_before={"A": {"brightness": 70}}, mon_layer={})
    with shown(a): r = monitors.restore("A")
    check("a screen that ignores the change isn't called restored", r == dict(ok=False, left=["brightness"]) and db["mon_before"]["A"], r)
    for name, replies in (("answers late", [(30, 100), (30, 100), (70, 100)]), ("misses a reply", [(30, 100), None])):
        db["mon_before"] = {"A": {"brightness": 70}}
        put, late = [], list(replies)
        a.set = lambda c, v: put.append(v) or True
        a.get = lambda c: (late.pop(0) if len(late) > 1 else late[0]) if put else (30, 100)
        with shown(a): r = monitors.restore("A")
        check(f"a screen that takes it but {name} is restored", r == dict(ok=True, left=[]) and put == [70], r)
    a.set = lambda c, v: True
    db["mon_before"] = {"A": {"brightness": 70}}
    a.get = lambda c: (70, 100)
    with shown(a, first=lambda: db["mon_before"].update(B={"brightness": 40})): monitors.restore("A")
    check("another screen's change meanwhile is kept", db["mon_before"] == {"B": {"brightness": 40}}, db["mon_before"])
    db["mon_ramp_before"] = {"A": monitors.IDENTITY}
    with shown(a, first=lambda: db["mon_ramp_before"].update(B=monitors.IDENTITY)): monitors.release_layers()
    check("an unreadable restore keeps both screens' colour notes",
          db["mon_ramp_before"] == {"A": monitors.IDENTITY, "B": monitors.IDENTITY})
    db["mon_ramp_before"] = {"A": monitors.IDENTITY}
    a.ramp_set.reset_mock()
    a.ramp_get = lambda: a.ramp_set.call_args.args[0] if a.ramp_set.called else None
    with shown(a, first=lambda: db["mon_ramp_before"].update(B=monitors.IDENTITY)): monitors.release_layers()
    check("and so is its colour note", a.ramp_set.call_args_list == [call(monitors.IDENTITY)] and
          db["mon_ramp_before"] == {"B": monitors.IDENTITY})
    db["mon_layer"] = {"A": {"dim": 20}}; a.ramp_set.reset_mock(); a.ramp_get = lambda: monitors.IDENTITY
    with shown(a, first=lambda: db.update(mon_layer={})): monitors.keep_layers()
    check("a picture just reset doesn't come back", not a.ramp_set.called)
    db.clear(); db.update(mode_looks={"Code": "Reading", "Focus": "Night"}, mon_look_on={"B": "Film"})
    with patch.object(modelook, "monitors") as m:
        m.list_monitors.side_effect = [[{"id": "A"}], [{"id": "A"}, {"id": "B"}]]
        m.apply_look.return_value = m.restore.return_value = {"ok": True}
        modelook.switch(None, "Code"); modelook.switch("Code", "Focus"); modelook.switch("Focus", None)
        check("a screen plugged in during a mode gets its own look back", any(c.args == ("B", "Film") for c in m.apply_look.call_args_list), m.apply_look.call_args_list)

# --- Windows' answers
with patch.object(tweaks, "dnd_get", return_value=0), patch.object(tweaks, "dnd_set", return_value=True):
    check("Do Not Disturb that didn't stay is said", raises(RuntimeError, native_tray.dnd_control, True) and native_tray.dnd_control(False)["enabled"] is False)
now, kept = [[1, 0]], {}
def write_theme(theme, values=None): now[0] = values or [int(theme == "light")] * 2
with patch.object(native_tray, "_theme_values", lambda: list(now[0])), patch.object(native_tray, "_write_theme", write_theme), \
     patch.object(native_tray.store, "get", lambda k, d=None: kept.get(k, d)), patch.object(native_tray.store, "put", kept.__setitem__), patch.object(native_tray.store, "delete", kept.pop):
    native_tray.windows_theme("dark"); after = now[0]
    native_tray.windows_theme(undo=True)
    check("Dark works from a half-light Windows, and Undo brings the mix back", after == [0, 0] and now[0] == [1, 0], (after, now[0]))
with patch.object(tweaks, "dnd_get", return_value=2), patch.object(tweaks, "dnd_set", return_value=True):
    check("Do Not Disturb's other 'on' counts as on", native_tray.dnd_control(True)["enabled"] is True)
with patch.object(checkup.subprocess, "run", return_value=NS(stdout="", returncode=1)):
    check("no answer from Windows Update isn't 'no updates'", checkup.updates().get("error"))
with patch.object(tweaks, "_run", return_value=NS(stdout=f"Power Scheme GUID: {tweaks.HIGH_PERF}  (Work (AC) only) *\r\n")):
    check("a power plan's whole name", tweaks.power_plans() == {tweaks.HIGH_PERF: "Work (AC) only"}, tweaks.power_plans())
note, swap, tries = tmp / "admin.json", os.replace, []
def busy(a, b):
    tries.append(1)
    if len(tries) < 4: raise PermissionError
    swap(a, b)
with patch.object(tweaks, "ADMIN_STATE", note), patch.object(tweaks.os, "replace", busy), patch.object(tweaks.time, "sleep"):
    tweaks._save_admin(dict(stopped=["x"]))
check("the admin helper's notes wait for a reader", json.loads(note.read_text())["stopped"] == ["x"])

import quick
levels, active = {"original": 30, "other": 40}, ["original"]
def write(_, plan, group, key, value):
    levels[plan] = value; active[0] = "other"; return 0
with patch.object(quick, "guid", lambda t: t), patch.object(quick, "dc_value", levels.get), patch.object(quick, "ctypes") as c, patch.object(quick, "tweaks") as t, \
     patch.object(quick.store, "put"), patch.dict(sys.modules, power_policy=Mock()):
    t.power_get.side_effect = lambda: (active[0], "")
    c.windll.powrprof.PowerWriteDCValueIndex.side_effect = write
    refused = raises(RuntimeError, quick.set_saver, 80)
    check("a power plan that changes mid-click keeps its own battery level", refused and levels == {"original": 30, "other": 40} and not t.power_set.called, levels)

# --- sound and AI
import http.server
hits = []
class Sender(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        hits.append(self.path)
        self.send_response(302 if self.path == "/a" else 200)
        self.send_header("Location", "/b"); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"{}")
server = http.server.HTTPServer(("127.0.0.1", 0), Sender)
threading.Thread(target=server.serve_forever, daemon=True).start()
check("a local AI app can't send Lanes to another address", raises(OSError, ai_manager._local_json, f"http://127.0.0.1:{server.server_port}/a") and hits == ["/a"], hits)
server.shutdown()
gone, live = Mock(), Mock()
gone.GetMasterVolume.side_effect = OSError("closed"); live.GetMasterVolume.return_value = .45
with patch.object(sound_modes, "audio", return_value=nullcontext(None)), patch.object(sound_modes, "sessions", return_value=[("1", "one.exe", gone), ("2", "two.exe", live)]):
    check("an app that closes doesn't take the mixer with it", sound_modes.session_levels()["current"] == {"two.exe": 45})
levels = {"app_levels": {"Code": {"one.exe": 20, "two.exe": 35}}}
gone.GetMasterVolume.side_effect = [OSError("closed"), .7, .2]; live.GetMasterVolume.side_effect = [.8, .35]
with patch.object(sound_modes.store, "get", lambda k, d=None: levels.get(k, d)), patch.object(sound_modes.store, "put", levels.__setitem__), \
     patch.object(sound_modes, "sessions", return_value=[("1", "one.exe", gone), ("2", "two.exe", live)]):
    seen = set(); sound_modes.mix(None, "Code", seen); first = set(seen); sound_modes.mix(None, "Code", seen)
check("the other apps still get their level, and it is tried again", first == {"2"} and gone.SetMasterVolume.call_args.args[0] == .2 and live.SetMasterVolume.call_args.args[0] == .35)
api = Mock(); api.GetSpeakers.side_effect = OSError("unplugged"); api.CreateDevice.return_value = NS(volume_percent=31, EndpointVolume=NS(GetMute=lambda: False))
with patch.object(sound_modes, "audio", return_value=nullcontext(api)), patch.object(sound_modes, "devices", return_value=[]), patch.object(sound_modes, "default", side_effect=["speaker", "mic"]):
    r = sound_modes.status(); check("speakers unplugged: the microphone still shows", r["output"] is None and r["gain"] == 31, r)
with patch.object(ai_manager, "_local_json", side_effect=[{}, OSError("offline")]):
    check("a model isn't called unloaded when nobody answered", ai_manager.unload_ollama_model("demo:8b")["unloaded"] is False)
with patch.object(ai_manager.lanes, "video_free", return_value={"free": 2.5}):
    check("no layers when not even one fits", ai_manager.recommend_gguf_placement(80, 32, headroom_gb=1.5)["gpu_layers"] == 0)
print(f"\n{sum(results)}/{len(results)} passed")
sys.stdout.flush(); os._exit(0 if all(results) else 1)
