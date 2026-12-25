"""Per-game vibrance and resolution on stand-in screens: which screens get a game's level, fullscreen only, the
resolution switch and its way back, the running-programs list.
Usage: py vibrance_test.py <lanes dir> <work dir>

No real screen is changed: the vibrance driver calls and the resolution switch are replaced by stand-ins. The only
real Windows calls are reads and a resolution TEST (Windows checks a mode without switching to it)."""
import ctypes, importlib.machinery, importlib.util, json, os, shutil, sys, threading, time
from pathlib import Path

SRC = Path(sys.argv[1]).resolve()
WORK = Path(sys.argv[2]) / "vibtest"
shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True, exist_ok=True)
os.environ["LANES_HOME"] = str(WORK / "home")
sys.path.insert(0, str(SRC))
import lanes, store, vibrance, gamescreen

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


# ---- what goes where (pure)
base = {"windows": 20, "apps": {"game.exe": 63}, "res": {"game.exe": {"w": 1440, "h": 1080, "hz": 240}},
        "screens": "all", "fullscreen_only": False}
t = lanes.vib_target
check("a desktop app gets the desktop level everywhere", t(base, "chrome.exe", "D1", "D2", True) == (20, None, None, None))
check("a game gets its level on every screen and its resolution", t(base, "game.exe", "D1", "D2", False) == (63, None, base["res"]["game.exe"], "D1"))
check("the game's screen only", t({**base, "screens": "game"}, "game.exe", "D1", "D2", True)[1] == frozenset(["D1"]))
check("the main screen only", t({**base, "screens": "main"}, "game.exe", "D1", "D2", True)[1] == frozenset(["D2"]))
check("fullscreen only: a game in a window keeps the desktop", t({**base, "fullscreen_only": True}, "game.exe", "D1", "D2", False) == (20, None, None, None))
check("fullscreen only: a game filling its screen gets its level", t({**base, "fullscreen_only": True}, "game.exe", "D1", "D2", True)[0] == 63)
check("a game with only a resolution keeps the desktop level", t({**base, "apps": {}}, "game.exe", "D1", "D2", True)[:3] == (20, None, base["res"]["game.exe"]))

# ---- settings
cfg = lanes.vib_cfg()
check("new settings get every option", cfg["screens"] == "all" and cfg["fullscreen_only"] is False and cfg["res"] == {})
lanes.save(lanes.VIBRANCE, {"enabled": True, "windows": 5, "apps": {}, "screens": "evil", "res": "x"})
cfg = lanes.vib_cfg()
check("odd settings are made safe", cfg["screens"] == "all" and cfg["res"] == {})
for bad in ({"w": 100, "h": 100}, {"w": "x", "h": 2}, {"h": 1080}, {"w": 99999, "h": 1080}):
    try:
        gamescreen.clean_mode(bad)
        check(f"a bad resolution is refused {bad}", False)
    except ValueError:
        check(f"a bad resolution is refused {bad}", True)

# ---- real reads, nothing changed
scr = gamescreen.screens()
check("the screens are listed, main first", scr and scr[0]["primary"], scr)
dev = scr[0]["device"]
now = gamescreen.current(dev)
ms = gamescreen.modes(dev)


class DISPLAY_DEVICE(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_uint32), ("DeviceName", ctypes.c_wchar * 32), ("DeviceString", ctypes.c_wchar * 128),
                ("StateFlags", ctypes.c_uint32), ("DeviceID", ctypes.c_wchar * 128), ("DeviceKey", ctypes.c_wchar * 128)]


mon = DISPLAY_DEVICE()
mon.cb = ctypes.sizeof(mon)
# With the monitor off or unplugged, Windows keeps a placeholder screen whose current mode isn't in its own list.
attached = bool(ctypes.windll.user32.EnumDisplayDevicesW(dev, 0, ctypes.byref(mon), 0))
if not attached:
    print("SKIP the screen's real modes: no monitor is connected or switched on")
check("the screen's resolutions are listed", not attached or now and ms and any(m["w"] == now["w"] and m["h"] == now["h"] for m in ms))
try:
    gamescreen.apply(dev, {"w": 1234, "h": 777, "hz": 61})
    check("a resolution the screen doesn't list is refused before anything changes", False)
except OSError:
    check("a resolution the screen doesn't list is refused before anything changes", gamescreen.current(dev) == now and not store.get("res_on"))
dm = gamescreen._mode(dev, gamescreen.ENUM_CURRENT)
check("Windows accepts the current mode in a test (nothing switched)", not attached or
      gamescreen._u().ChangeDisplaySettingsExW(dev, ctypes.byref(dm), None, gamescreen.CDS_TEST, None) == 0 and gamescreen.current(dev) == now)
store.put("res_on", ["\\\\.\\LANESFAKE9"])
gamescreen.restore_all()
check("a left-over resolution is cleared after a crash", store.get("res_on") == [])

# ---- the loop, on stand-ins
calls = []
front = {"pid": 1, "screen": "\\\\.\\D1", "full": True}
vibrance.displays = lambda: [1, 2]
vibrance.set_all = lambda lv: calls.append(("all", lv))
vibrance.set_screens = lambda lv, only, rest: calls.append(("screens", lv, tuple(sorted(only)), rest))
gamescreen.window_screen = lambda hwnd=None: (front["screen"], front["screen"] == "\\\\.\\D2", front["full"])
gamescreen.primary = lambda: "\\\\.\\D2"
gamescreen.apply = lambda d, m: calls.append(("res", d, m["w"], m["h"]))
gamescreen.restore = lambda d: calls.append(("back", d)) or True
gamescreen.restore_all = lambda: calls.append(("back_all",))
lanes.foreground_pid = lambda: front["pid"]
procs = {1: ("chrome.exe", 0, 0), 2: ("Game.exe", 0, 0)}
opened = []
lanes._snapshot = lambda family=False: dict(procs)
real_proc = lanes.psutil.Process
lanes.psutil.Process = lambda *a, **k: opened.append(a) or real_proc(*a, **k)
lanes.save(lanes.VIBRANCE, {"enabled": True, "windows": 20, "apps": {"game.exe": 63},
                            "res": {"game.exe": {"w": 1440, "h": 1080, "hz": 240}}, "screens": "all"})
lanes.STOP.clear()
th = threading.Thread(target=lanes.vibrance_loop, daemon=True)
th.start()


def step(pid, screen="\\\\.\\D1", full=True, wait=0.9):
    calls.clear()
    front.update(pid=pid, screen=screen, full=full)
    time.sleep(wait)
    return list(calls)


c = step(1)
check("the desktop gets the desktop level", ("all", 20) in c, c)
c = step(2)
check("the game gets its level and its resolution on its screen", ("all", 63) in c and ("res", "\\\\.\\D1", 1440, 1080) in c, c)
c = step(2)
check("nothing is sent again while the game stays in front", c == [], c)
c = step(1)
check("leaving the game puts the resolution back and the desktop level", ("back", "\\\\.\\D1") in c and ("all", 20) in c, c)
cfg = lanes.vib_cfg(); cfg["screens"] = "game"; lanes.save(lanes.VIBRANCE, cfg)
c = step(2, "\\\\.\\D2")
check("the game's screen only: the other screen keeps the desktop", ("screens", 63, ("\\\\.\\D2",), 20) in c, c)
cfg = lanes.vib_cfg(); cfg["fullscreen_only"] = True; lanes.save(lanes.VIBRANCE, cfg)
c = step(2, "\\\\.\\D2", full=False)
check("fullscreen only: a windowed game gets the desktop and its resolution back", ("all", 20) in c and ("back", "\\\\.\\D2") in c, c)
cfg = lanes.vib_cfg(); cfg["fullscreen_only"] = False; cfg["screens"] = "all"; lanes.save(lanes.VIBRANCE, cfg)
step(2)
cfg = lanes.vib_cfg(); cfg["enabled"] = False; lanes.save(lanes.VIBRANCE, cfg)
c = step(2)
check("switching off puts the desktop and the resolution back", ("all", 20) in c and ("back", "\\\\.\\D1") in c, c)
cfg["enabled"] = True; lanes.save(lanes.VIBRANCE, cfg)
step(2)
calls.clear()
lanes.STOP.set()
th.join(5)
check("quitting puts the resolution and the desktop level back", ("back_all",) in calls and ("all", 20) in calls, calls)
check("no game process was ever opened", opened == [], opened)

# ---- the Api
spec = importlib.util.spec_from_loader("lanes_app", importlib.machinery.SourceFileLoader("lanes_app", str(SRC / "lanes_app.pyw")))
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)
api = app.Api()
procs.update({3: ("vgc.exe", 0, 0), 4: ("FACEIT.exe", 0, 0), 5: ("explorer.exe", 0, 0), 6: ("valorant-win64-shipping.exe", 0, 0)})
lanes._windows_by_pid = lambda: {1: [1], 2: [2], 3: [3], 4: [4], 5: [5], 6: [6]}
run = api.vib_running()
check("open programs are offered, known games first", run[0] == "valorant-win64-shipping.exe" and "chrome.exe" in run and "game.exe" in run, run)
check("anti-cheat and Windows' shell are never offered", not {"vgc.exe", "faceit.exe", "explorer.exe"} & set(run), run)
v = api.vib_res("Game.exe", {"w": 1280, "h": 960, "hz": 144})
check("a game's resolution is saved", v["apps"] and any(a["app"] == "game.exe" and a["res"] == {"w": 1280, "h": 960, "hz": 144} for a in v["apps"]), v["apps"])
check("a bad resolution says why", "error" in api.vib_res("game.exe", {"w": 1, "h": 1}))
v = api.vib_opts("main", True)
check("options are saved", v["screens"] == "main" and v["fullscreen_only"] is True)
check("an unknown option is ignored", api.vib_opts("evil")["screens"] == "main")
v = api.vib_edit(remove="game.exe")
check("removing a game removes its resolution too", not any(a["app"] == "game.exe" for a in v["apps"]) and "game.exe" not in lanes.vib_cfg()["res"])

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
