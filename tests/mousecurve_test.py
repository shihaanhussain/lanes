"""Mouse curves on a stand-in Raw Accel: checks, settings sent, the FACEIT hold, saved curves.
Usage: py mousecurve_test.py <lanes dir> <work dir>

No real driver is touched: lanes.ra is replaced by a stand-in that records every command."""
import importlib.machinery, importlib.util, json, os, shutil, sys
from pathlib import Path

SRC = Path(sys.argv[1]).resolve()
WORK = Path(sys.argv[2]) / "mctest"
shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True, exist_ok=True)
os.environ["LANES_HOME"] = str(WORK / "home")
sys.path.insert(0, str(SRC))
import lanes, mousecurve as mc

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


ACC = mc.ACC
BASE = {"version": "1.6.1", "profiles": [{"name": "default", "Whole/combined accel (set false for 'by component' mode)": True,
        "Sensitivity multiplier": 0.6, "Y/X sensitivity ratio (vertical sens multiplier)": 1.0, "Rotation": 3.0,
        ACC: {"mode": "natural", "Gain / Velocity": True, "decayRate": 0.1, "limit": 4.0, "inputOffset": 0.0,
              "acceleration": 0.005, "exponentClassic": 2.0, "Cap / Jump": {"x": 15.0, "y": 1.5}, "data": []},
        "Vertical accel parameters": {"mode": "noaccel"}}], "devices": [{"name": "mouse", "dpi": 1600}]}


# ---- checks before Raw Accel sees anything
def bad(spec):
    try:
        mc.clean(spec)
        return False
    except ValueError:
        return True


check("a drawn curve is sorted by speed", [p[0] for p in mc.clean({"kind": "drawn", "points": [[20, 2], [1, 1], [5, 1.2]]})["points"]] == [1, 5, 20])
check("one point is refused", bad({"kind": "drawn", "points": [[1, 1]]}))
check(f"more than {mc.LUT_MAX} points is refused", bad({"kind": "drawn", "points": [[i + 1, 1] for i in range(mc.LUT_MAX + 1)]}))
check(f"{mc.LUT_MAX} points is fine", not bad({"kind": "drawn", "points": [[i + 1, 1] for i in range(mc.LUT_MAX)]}))
check("two points at one speed are refused", bad({"kind": "drawn", "points": [[1, 1], [1, 2]]}))
check("text in a point is refused", bad({"kind": "drawn", "points": [[1, "x"], [2, 1]]}))
check("not-a-number is refused", bad({"kind": "formula", "mode": "classic", "params": {"acceleration": "nan"}}))
check("an unknown curve type is refused", bad({"kind": "formula", "mode": "evil"}))
check("nothing at all is refused", bad(None))
s = mc.clean({"kind": "formula", "mode": "classic", "sens": 999, "params": {"acceleration": -5, "exponentClassic": 99, "junk": 1}})
check("numbers are held in range and unknown keys dropped",
      s["sens"] == 20 and s["params"] == {"acceleration": 0.0, "exponentClassic": 10.0, "inputOffset": 0.0}, s)
check("every curve type's settings have a label and range",
      all(k in mc.P for _, _, keys in mc.MODES.values() for k in keys))

# ---- settings sent to Raw Accel
cfg = mc.to_cfg(BASE, mc.clean({"kind": "drawn", "sens": 0.8, "points": [[1, 1], [30, 2]]}))
a = cfg["profiles"][0][ACC]
check("a drawn curve goes as Raw Accel's lookup table", a["mode"] == "lut" and a["data"] == [1, 1, 30, 2] and a["Gain / Velocity"] is False, a)
check("only the curve and sensitivity change",
      cfg["devices"] == BASE["devices"] and cfg["profiles"][0]["Rotation"] == 3.0
      and cfg["profiles"][0]["Vertical accel parameters"] == {"mode": "noaccel"} and cfg["profiles"][0]["Sensitivity multiplier"] == 0.8)
check("the driver's settings given in are not changed", BASE["profiles"][0][ACC]["mode"] == "natural" and BASE["profiles"][0]["Sensitivity multiplier"] == 0.6)
j = mc.to_cfg(BASE, mc.clean({"kind": "formula", "mode": "jump", "params": {"jumpAt": 20, "jumpTo": 2}}))[ "profiles"][0][ACC]
check("jump goes in Raw Accel's Cap / Jump", j["mode"] == "jump" and j["Cap / Jump"] == {"x": 20.0, "y": 2.0}, j)
l = mc.to_cfg(BASE, mc.clean({"kind": "formula", "mode": "linear", "params": {}}))["profiles"][0][ACC]
check("linear is classic with exponent 2", l["mode"] == "classic" and l["exponentClassic"] == 2.0)
for m in mc.MODES:
    sp = mc.clean({"kind": "formula", "mode": m, "gain": False, "sens": 1.3, "params": {}})
    back = mc.from_cfg(mc.to_cfg(BASE, sp))
    back.pop("partly")
    if m == "classic":  # classic with exponent 2 reads back as linear, the same curve
        sp = {**sp, "mode": "linear", "params": {k: sp["params"][k] for k in ("acceleration", "inputOffset")}}
    check(f"{m} reads back as it was sent", back == sp, (back, sp))
d = mc.from_cfg(mc.to_cfg(BASE, mc.clean({"kind": "drawn", "sens": 1, "points": [[1, 1], [9, 3]]})))
check("a drawn curve reads back", d["points"] == [[1, 1], [9, 3]] and not d["partly"], d)
split = json.loads(json.dumps(BASE))
split["profiles"][0]["Whole/combined accel (set false for 'by component' mode)"] = False
check("a split left-right/up-down setup is marked", mc.from_cfg(split)["partly"] is True)

# ---- the stand-in Raw Accel and the Api
sent = []
store_cfg = [json.loads(json.dumps(BASE))]


def fake_run(args, **kw):
    cmd = args[args.index(str(lanes.RA_SCRIPT)) + 2]
    f = args[args.index(str(lanes.RA_SCRIPT)) + 3] if len(args) > args.index(str(lanes.RA_SCRIPT)) + 3 else None
    sent.append(cmd)

    class R:
        returncode, stderr = 0, ""
        stdout = ""
    r = R()
    if cmd == "read":
        r.stdout = json.dumps(store_cfg[0])
    elif cmd == "check":
        c = json.loads(Path(f).read_text())
        if c["profiles"][0][ACC].get("mode") == "lut" and len(c["profiles"][0][ACC]["data"]) > 2 * mc.LUT_MAX:
            r.returncode, r.stderr = 1, "too many points"
        else:
            r.stdout = "ok"
    elif cmd == "apply":
        store_cfg[0] = json.loads(Path(f).read_text())
        r.stdout = "applied"
    elif cmd == "curve":
        r.stdout = json.dumps([[float(x), 1.0] for x in args[-1].split(",")])
    return r


ra_dir = WORK / "ra"
ra_dir.mkdir()
lanes.ra_dir = lambda: ra_dir
lanes.driver_state = lambda: "same"  # a stand-in too: this PC may have no mouse driver
lanes.subprocess.run = fake_run
procs = [{1: ("explorer.exe", 1, 1)}]
lanes._snapshot = lambda family=False: procs[0]

spec = importlib.util.spec_from_loader("lanes_app", importlib.machinery.SourceFileLoader("lanes_app", str(SRC / "lanes_app.pyw")))
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)
api = app.Api()

m = api.mouse()
check("the Mouse tab gets the driver's curve", m["spec"] and m["spec"]["mode"] == "natural" and m["spec"]["sens"] == 0.6, m.get("error"))
check("the Mouse tab gets every curve type", list(m["modes"]) == list(mc.MODES) and m["lut_max"] == mc.LUT_MAX and m["faceit"] is False)
sent.clear()
g = api.mouse_curve({"kind": "formula", "mode": "power", "params": {}}, 60)
check("the graph comes from Raw Accel's maths, without touching the driver", "pts" in g and "apply" not in sent and g["pts"][-1][0] == 60, g)
check("a bad curve for the graph says why", "error" in api.mouse_curve({"kind": "drawn", "points": [[1, 1]]}))
sent.clear()
err = api.mouse_set({"kind": "drawn", "sens": 0.7, "points": [[1, 1], [40, 2]]})
check("Apply runs Raw Accel's checks first, then sends", err is None and sent[-2:] == ["check", "apply"], (err, sent))
check("the driver now has the drawn curve", store_cfg[0]["profiles"][0][ACC]["mode"] == "lut" and store_cfg[0]["profiles"][0]["Sensitivity multiplier"] == 0.7)
sent.clear()
err = api.mouse_set({"kind": "drawn", "points": [[1, 1]]})
check("a bad curve never reaches the driver", err and "apply" not in sent and "check" not in sent, (err, sent))

procs[0] = {4242: ("FACEIT.exe", 1, 1)}
before = json.dumps(store_cfg[0])
sent.clear()
err = api.mouse_set({"kind": "formula", "mode": "classic", "params": {}})
check("while FACEIT runs nothing is sent to the driver", err == lanes.FACEIT_NO and json.dumps(store_cfg[0]) == before, err)
check("the Mouse tab shows FACEIT is running", api.mouse()["faceit"] is True)
try:
    lanes.mouse_on(WORK / "x.json")
except Exception:
    pass
check("saved mode and game curves are held back too", "apply" not in sent, sent)
procs[0] = {4243: ("faceitservice.exe", 1, 1)}
check("FACEIT's service counts too", lanes.faceit_running())
procs[0] = {1: ("valorant.exe", 1, 1), 2: ("notfaceit.exe", 1, 1)}
check("other programs don't count", not lanes.faceit_running())

# ---- saved curves
r = api.mouse_curve_save("  Valorant   tight ", {"kind": "formula", "mode": "natural", "params": {"limit": 2}})
check("a curve is saved under a tidy name", r == {"name": "Valorant tight"} and "Valorant tight" in mc.saved(), r)
check("a bad curve isn't saved", "error" in api.mouse_curve_save("x", {"kind": "drawn", "points": []}))
check("a curve with no name isn't saved", "error" in api.mouse_curve_save("   ", {"kind": "formula", "mode": "noaccel"}))
check("a saved curve is removed", api.mouse_curve_del("Valorant tight") and "Valorant tight" not in mc.saved())
check("removing a missing curve is harmless", api.mouse_curve_del("nope") is False)

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
