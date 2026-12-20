"""Raw Accel built into Lanes. Stand-in driver files only; the one real call is a read of this PC's driver
settings through Lanes' own copy (nothing is applied, nothing is installed).
Usage: py rawaccel_built_in_test.py <lanes dir> <work dir>"""
import importlib.machinery, importlib.util, json, os, shutil, sys, types
from pathlib import Path

WORK = Path(sys.argv[2]) / "rabuiltin"
shutil.rmtree(WORK, ignore_errors=True)
os.environ["LANES_HOME"] = str(WORK / "home")
SRC = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(SRC))
import lanes, store

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


REAL_SYS = lanes.RA_SYS
check("Lanes carries every Raw Accel file", all((lanes.RA_BUNDLE / f).exists() for f in lanes.RA_FILES))
check("Raw Accel's licence is carried", "MIT License" in (lanes.RA_BUNDLE / "LICENSE").read_text())
own = lanes.ra_bundle()
check("its own copy is made in Lanes' folder", own == lanes.HOME / "rawaccel-1.6.1" and (own / "wrapper.dll").exists())
check("the copy is the same, byte for byte", all(lanes._same_file(lanes.RA_BUNDLE / f, own / f) for f in lanes.RA_FILES))
(own / "wrapper.dll").write_bytes(b"changed")
lanes.ra_bundle()
check("a changed file is put back", lanes._same_file(lanes.RA_BUNDLE / "wrapper.dll", own / "wrapper.dll"))

# the driver: stand-in files in place of System32\drivers\rawaccel.sys
fake = WORK / "drivers" / "rawaccel.sys"
lanes.RA_SYS = fake
check("no driver: missing", lanes.driver_state() == "missing")
fake.parent.mkdir(parents=True)
fake.write_bytes((lanes.RA_BUNDLE / "driver" / "rawaccel.sys").read_bytes())
check("the version Lanes carries: same", lanes.driver_state() == "same")
fake.write_bytes(b"another version")
check("another version: other", lanes.driver_state() == "other")

# which wrapper is used
mine = WORK / "MyRawAccel"
mine.mkdir()
(mine / "wrapper.dll").write_bytes(b"x")
store.put("mig_170_ra", True)
check("nothing chosen: Lanes' own copy", lanes.ra_dir() == own)
store.put("rawaccel_dir", str(mine))
fake.write_bytes((lanes.RA_BUNDLE / "driver" / "rawaccel.sys").read_bytes())
check("same driver: Lanes' own copy even with a folder chosen", lanes.ra_dir() == own)
fake.write_bytes(b"another version")
check("another driver version: the chosen folder (its wrapper matches)", lanes.ra_dir() == mine)
store.put("rawaccel_dir", None)
check("another version and nothing chosen: Lanes' own copy", lanes.ra_dir() == own)

fake.unlink()
lanes.faceit_running = lambda: False
try:
    lanes.ra("apply", WORK / "x.json")
    check("no driver: nothing is applied", False)
except RuntimeError as e:
    check("no driver: nothing is applied", "isn't installed" in str(e), e)

# the Api; the installer is never really started
spec = importlib.util.spec_from_loader("lanes_app", importlib.machinery.SourceFileLoader("lanes_app", str(SRC / "lanes_app.pyw")))
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)
api = app.Api()
m = api.mouse()
check("the Mouse tab is told the driver is missing", m["driver"] == "missing" and m["own"] and m["spec"] is None, m.get("error"))
started = []
shell = types.SimpleNamespace(ShellExecuteW=lambda h, verb, f, a, d, show: (started.append((verb, Path(f).name, d)), 42)[1])
app.ctypes = types.SimpleNamespace(windll=types.SimpleNamespace(shell32=shell))
r = api.ra_install()
check("Install runs Raw Accel's own installer, with Windows' prompt", r["ok"] and started == [("runas", "installer.exe", str(own))], (r, started))
check("then the tab says to restart", api.mouse()["installing"])
shell.ShellExecuteW = lambda *a: 5
api._RA_INSTALL[0] = 0
check("a declined prompt is said plainly", "declined" in api.ra_install()["msg"])
fake.write_bytes((lanes.RA_BUNDLE / "driver" / "rawaccel.sys").read_bytes())
started.clear()
shell.ShellExecuteW = lambda *a: (started.append(a), 42)[1]
check("an installed driver is not installed again", not api.ra_install()["ok"] and not started)
fake.write_bytes(b"another version")
check("another driver version is replaced by Lanes' own", api.ra_install()["ok"] and len(started) == 1)

# real, read-only: this PC's driver through Lanes' own copy
lanes.RA_SYS = REAL_SYS
if lanes.driver_state() == "same":
    cfg = json.loads(lanes.ra("read"))
    check("this PC's driver answers Lanes' own copy (read only)", "profiles" in cfg or "Profiles" in json.dumps(cfg)[:200], str(cfg)[:120])
else:
    print("SKIP real read: this PC has", lanes.driver_state())

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
