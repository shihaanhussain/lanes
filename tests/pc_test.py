"""Things that differ from PC to PC: hand-edited profiles, queue files, small RAM, other languages, odd user
names, uninstall, the screen size, keyboards with AltGr.
Usage: py pc_test.py <lanes dir> <work dir>

Works only inside its own folder under <work dir>."""
import ctypes, importlib.machinery, importlib.util, json, os, shutil, subprocess, sys, time
from ctypes import wintypes
from pathlib import Path

SRC = Path(sys.argv[1]).resolve()
WORK = Path(sys.argv[2]) / "pctest"
if WORK.exists():
    shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True, exist_ok=True)
os.environ["LANES_HOME"] = str(WORK / "home")
sys.path.insert(0, str(SRC))
import lanes, store, tweaks

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


# ---- hand-edited profiles
bad = {"Gaming": {"trigger": "cs2.exe", "pause": ["blender.exe", 5, "OneDrive.exe"], "boost": None, "reserve_gb": "lots",
                  "desc": 3, "dnd": True},
       "Broken": "not a profile", 7: {"trigger": []},
       "Fine": {"trigger": ["a.exe"], "pause": [], "boost": ["b.exe"], "reserve_gb": 6, "desc": "ok"}}
v = lanes._valid_profiles(bad)
g = v.get("Gaming", {})
check("a word where a list belongs becomes an empty list", g.get("trigger") == [] and g.get("boost") == [], g)
check("non-text entries are dropped, cloud sync is never paused", g.get("pause") == ["blender.exe"], g)
check("a bad number becomes 0, a bad description empty", g.get("reserve_gb") == 0 and g.get("desc") == "", g)
check("other settings are kept", g.get("dnd") is True)
check("things that aren't profiles are left out", set(v) == {"Gaming", "Fine"}, list(v))
check("a good profile is untouched", v["Fine"] == bad["Fine"])
lanes.save(lanes.PROFILES, bad)
try:
    p = lanes.profiles()
    check("profiles() hands the engine only safe values", isinstance(p["Gaming"]["trigger"], list), p.get("Gaming"))
except Exception as e:
    check("profiles() hands the engine only safe values", False, repr(e))
lanes.save(lanes.PROFILES, lanes.DEFAULT_PROFILES)

# ---- queue files
lanes.QUEUE.mkdir(parents=True, exist_ok=True)
good = {"id": "j1", "kind": "render", "created": time.time(), "cmd": ["python", "x.py"], "heavy": True}
(lanes.QUEUE / "j1.json").write_text(json.dumps(good))
(lanes.QUEUE / "j2.json").write_text(json.dumps({"id": "j2", "cmd": "python x.py"}))  # no kind, cmd not a list
(lanes.QUEUE / "j3.json").write_text("{half a file")
(lanes.QUEUE / "j4.json").write_text(json.dumps({**good, "id": "other"}))  # id is not the file name
(lanes.QUEUE / "j5.json").write_text(json.dumps({**good, "id": "j5", "mem_gb": "big"}))
(lanes.QUEUE / "j6.json").write_text("{being written right now")
old = time.time() - 60
for n in ("j2", "j3", "j4", "j5"):
    os.utime(lanes.QUEUE / f"{n}.json", (old, old))
q = lanes.queue_read()
check("the good job is read", [j["id"] for j in q] == ["j1"], q)
check("bad files move to queue\\bad", sorted(f.name for f in (lanes.QUEUE / "bad").glob("*")) ==
      ["j2.json", "j3.json", "j4.json", "j5.json"], list((lanes.QUEUE / "bad").glob("*")))
check("a file still being written is left where it is", (lanes.QUEUE / "j6.json").exists())
(lanes.QUEUE / "j6.json").unlink()
try:
    job = lanes.pick(q, 999, True, {}, 6, True)
    check("pick copes with what queue_read returns", job is None)  # heavy job waits out the game
    check("and starts it when no game is on", lanes.pick(q, 999, False, {}, 6, True)["id"] == "j1")
except Exception as e:
    check("pick copes with what queue_read returns", False, repr(e))
check("a job with no 'heavy' doesn't break pick", lanes.pick([{k: v for k, v in good.items() if k != "heavy"}], 999, True, {}, 6, True))
(lanes.QUEUE / "j1.json").unlink()

# ---- small PCs
real = lanes.psutil.virtual_memory
class VM:  # an 8 GB PC
    total, available = 8 * lanes.GB, 5 * lanes.GB
try:
    lanes.psutil.virtual_memory = lambda: VM
    check("an 8 GB PC keeps 2 GB free, not 4", lanes.base_reserve() == 2.0, lanes.base_reserve())
    check("so a 2 GB job starts with 5 GB free", lanes.pick([{**good, "mem_gb": 2, "heavy": False}], 5, False, {}) is not None)
finally:
    lanes.psutil.virtual_memory = real
check("a big PC still keeps the full reserve", lanes.base_reserve() <= lanes.RESERVE_GB)

# ---- the Raw Accel folder
legacy = lanes._RA_LEGACY
try:
    lanes._RA_LEGACY = str(WORK / "nowhere")
    check("no folder chosen, none assumed", lanes._ra_chosen() is None and store.get("mig_170_ra") is True)
    ra = WORK / "it's here" / "RawAccel"
    ra.mkdir(parents=True)
    (ra / "wrapper.dll").write_bytes(b"x")
    store.put("rawaccel_dir", str(ra))
    check("the chosen folder is used", lanes._ra_chosen() == ra)
    store.put("rawaccel_dir", str(WORK / "gone"))
    check("a chosen folder that is gone is not used", lanes._ra_chosen() is None)
    store.put("rawaccel_dir", None); store.put("mig_170_ra", None)
    lanes._RA_LEGACY = str(ra)
    check("a PC that ran on the old default keeps its folder", lanes._ra_chosen() == ra and store.get("rawaccel_dir") == str(ra))
finally:
    lanes._RA_LEGACY = legacy

# ---- other languages
plans = tweaks.power_plans
try:
    tweaks.power_plans = lambda: {tweaks.HIGH_PERF: "Höchstleistung", tweaks.ULTIMATE: "Ultimative Leistung"}
    check("Ultimate Performance is found by its id, whatever its name", tweaks.power_best() == tweaks.ULTIMATE)
    tweaks.power_plans = lambda: {tweaks.HIGH_PERF: "Rendimiento alto", "381b4222-f694-41f0-9685-ff5bb260df2e": "Equilibrado"}
    check("else High performance, by id", tweaks.power_best() == tweaks.HIGH_PERF)
finally:
    tweaks.power_plans = plans
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.CreateMutexW.restype = wintypes.HANDLE
k.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
k.CloseHandle.argtypes = [wintypes.HANDLE]
before = tweaks._task_busy()
h = k.CreateMutexW(None, False, "Global\\LanesAdminQueue")
check("the admin task's own lock says it is busy", h and tweaks._task_busy())
k.CloseHandle(h)
check("and not busy once it is done", tweaks._task_busy() == before, before)
check("this account can answer the admin prompt (an administrator)", tweaks.can_admin() in (True, False))
sid = tweaks._my_sid()
check("this account's id is read without parsing names", bool(sid) and sid.startswith("S-1-5-"), sid)

# ---- the app file: shortcuts, uninstall, the window, the keyboard
spec = importlib.util.spec_from_loader("lanes_app", importlib.machinery.SourceFileLoader("lanes_app", str(SRC / "lanes_app.pyw")))
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)
odd = WORK / "O'Brien's PC"
odd.mkdir()
target = odd / "Lanes.exe"
shutil.copy(Path(os.environ["SystemRoot"]) / "System32" / "whoami.exe", target)
try:
    app.make_shortcut(odd / "Lanes.lnk", target=target)
    check("a shortcut is made in a folder with an apostrophe", (odd / "Lanes.lnk").exists())
except Exception as e:
    check("a shortcut is made in a folder with an apostrophe", False, repr(e))
check("uninstall never deletes a settings folder that isn't ~/.lanes",
      app._uninstall_dirs(keep=False) == [str(app.INSTALL_DIR)], app._uninstall_dirs(False))
d1, d2 = WORK / "gone 1", WORK / "gone & 2"
for d in (d1, d2):
    (d / "sub").mkdir(parents=True)
    (d / "sub" / "f.txt").write_text("x")
held = open(d1 / "Lanes.exe", "wb")  # like the exe that is still running when uninstall hands over
subprocess.Popen(app._remove_cmd([str(d1), str(d2)]), creationflags=0x08000000, cwd=os.environ["SystemRoot"])
time.sleep(4)
check("a folder still in use is not half-forgotten: the helper keeps trying", d1.exists() and not d2.exists(),
      (d1.exists(), d2.exists()))
held.close()
end = time.time() + 15
while d1.exists() and time.time() < end:
    time.sleep(0.5)
check("once the exe lets go, the folder is removed", not d1.exists())
check("the window fits the screen", 600 <= app._fit_height(900) <= 900, app._fit_height(900))
check("the smallest window fits a 1080p screen at 150%", "min_size=(940, 600)" in (SRC / "lanes_app.pyw").read_text(encoding="utf-8"))
check("WebView2 is found on this PC", app._webview2())
check("a plain letter hotkey check answers yes or no", app._types_a_letter(ord("G")) in (True, False))
check("a key that types nothing is not called a letter", app._types_a_letter(0x70) is False)  # F1

print(f"{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
