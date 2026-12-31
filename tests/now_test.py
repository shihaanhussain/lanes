"""The "right now" chips by the tabs.
Usage: py now_test.py <lanes dir> <work dir>

Raw Accel, the monitors and the foreground window are stand-ins here: nothing on the PC is changed."""
import importlib.machinery, importlib.util, json, os, shutil, sys, time
from pathlib import Path

WORK = Path(sys.argv[2]) / "nowtest"
shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True, exist_ok=True)
os.environ["LANES_HOME"] = str(WORK / "home")
SRC = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(SRC))
import lanes, monitors, mousecurve, store

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


spec = importlib.util.spec_from_loader("lanes_app", importlib.machinery.SourceFileLoader("lanes_app", str(SRC / "lanes_app.pyw")))
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)

# the processor reading: the page asks from a new thread every time, and psutil keeps its last sample per thread
import collections, threading
import hw
clock, ticks = [100.0], [0.0, 0.0]  # idle, busy
real = hw.psutil.cpu_times, hw.time.monotonic
hw.psutil.cpu_times = lambda: collections.namedtuple("T", "idle user")(*ticks)
hw.time.monotonic = lambda: clock[0]
hw._cpu.update(t=0.0, times=None, pct=0.0)
seen = []
for idle, load in ((0, 0), (7, 3), (2, 8), (0, 10)):
    clock[0] += 1; ticks[0] += idle; ticks[1] += load
    t = threading.Thread(target=lambda: seen.append(hw.cpu())); t.start(); t.join()
check("the processor's load is right from a new thread each time", seen[1:] == [30.0, 80.0, 100.0], seen)
clock[0] += 0.05
check("asked again at once, it gives the last reading and not 0", hw.cpu() == 100.0)
hw.psutil.cpu_times, hw.time.monotonic = real
hw._cpu.update(t=0.0, times=None, pct=0.0)

# stand-ins
CFG = {"profiles": [{"name": "Natural", "Whole or horizontal accel parameters": {"mode": "natural", "acceleration": 0.005,
       "decayRate": 0.1, "limit": 4.0, "Gain": True}, "Sensitivity multiplier": 0.6}]}
applied = []
lanes.ra_dir = lambda: str(WORK)
def ra(cmd, file=None, extra=None):  # like the real one: no apply while FACEIT runs (mousecurve_test checks the real guard)
    if cmd == "read":
        return json.dumps(CFG)
    if cmd == "apply" and lanes.faceit_running():
        raise RuntimeError(lanes.FACEIT_NO)
    applied.append(cmd)
    return "ok"


lanes.ra = ra
lanes.faceit_running = lambda: False
lanes.foreground_pid = lambda: 1234
lanes.front_name = lambda pid: "valorant-win64-shipping.exe"
looked = []
monitors.list_monitors = lambda: [{"id": "a"}, {"id": "b"}]
monitors.apply_look = lambda mid, name: (looked.append((mid, name)), {"ok": mid == "a"})[1]

api = app.Api()
# Isolate unrelated live hardware and folder probes.
api._drives_level = api._sys_disk = api._net_total = lambda: None
app.battery.live = app.nextup.loose = lambda: None
from unittest.mock import patch
with patch.object(api, "_mouse_label", return_value="Example") as read, patch.object(lanes, "ra_dir", return_value="fixture") as discover:
    hidden = api.now(False, False)
    read.assert_not_called()
    discover.assert_not_called()
    check("hidden chips still provide Home and search data", hidden["game"] and "curves" in hidden and hidden["looks"])
    check("clipped chip skips the native read", api.now(True, False)["mouse"] is None)
    read.assert_not_called()
    check("visible chip reads current curve", api.now(True, True)["mouse"] == "Example")
    read.assert_called_once_with()
api._MOUSE_NOW[:] = [0.0, None, False]
n = api.now()
check("answers at once while the mouse is read in the background", n["mouse"] is None and n["mouse_set"])
time.sleep(1.5)
n = api.now()
check("mouse curve named from Raw Accel's settings", n["mouse"] and n["mouse"].startswith("Natural") and "0.6" in n["mouse"], n["mouse"])
check("the game in front is named", n["game"] == "valorant-win64-shipping.exe", n["game"])
lanes.front_name = lambda pid: "chrome.exe"
check("a program that isn't a game isn't named", api.now()["game"] is None)
check("vibrance shows its strength", isinstance(n["vib"]["pct"], int) and n["vib"]["on"] in (True, False), n["vib"])
check("every look is offered", n["looks"] == list(monitors.LOOKS))

mousecurve.save("Valorant", mousecurve.from_cfg(CFG))
check("a saved curve that matches is called by its name", api._spec_label(mousecurve.from_cfg(CFG)) == "Valorant")
check("saved curves are offered", api.now()["curves"] == ["Valorant"])
check("an unknown curve is refused", "isn't saved" in (api.now_curve("Nope") or ""))
before = len(applied)
lanes.faceit_running = lambda: True
err = api.now_curve("Valorant")
check("FACEIT holds a curve change", err and "apply" not in applied[before:], (err, applied[before:]))
lanes.faceit_running = lambda: False
before = len(applied)
err = api.now_curve("Valorant")
check("a saved curve is applied through Raw Accel", err is None and "apply" in applied[before:], (err, applied))
check("the chip names the curve just applied", api.now()["mouse"] == "Valorant")

r = api.now_look("Game")
check("a look goes to every screen", looked == [("a", "Game"), ("b", "Game")] and r == {"ok": 1, "of": 2}, (looked, r))
store.put("mon_look_on", {"a": "Game"})
check("one look on the screens is named", api.now()["look"] == "Game")
store.put("mon_look_on", {"a": "Game", "b": "Night"})
check("different looks read as Mixed", api.now()["look"] == "Mixed")
lanes.ra_dir = lambda: None
check("no Raw Accel: no mouse chip", api.now()["mouse_set"] is False)

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
