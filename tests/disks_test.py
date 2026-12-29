"""Drive health. The drive list is read for real (read-only); the admin readings are stand-ins, and no request is
sent to the PC's admin task.
Usage: py disks_test.py <lanes dir> <work dir>"""
import importlib.machinery, importlib.util, os, shutil, sys, time
from pathlib import Path

WORK = Path(sys.argv[2]) / "diskstest"
shutil.rmtree(WORK, ignore_errors=True)
os.environ["LANES_HOME"] = str(WORK / "home")
SRC = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(SRC))
import disks, store, tweaks, cleaner

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


real = disks.drives()
check("drives are listed without admin", real and all(d["id"].isdigit() and d["health"] for d in real), real[:1])
check("the system drive is found", any("C:" in d["letters"] for d in real))

D = {"id": "1", "name": "SSD", "media": "SSD", "bus": "NVMe", "health": "Healthy", "status": ["OK"], "size": 1, "letters": ["C:"]}
H = {**D, "id": "0", "media": "HDD"}
check("a healthy new drive is good", disks.judge(D, {"wear": 3, "temp": 40}) == ("good", []))
check("no readings: Windows' verdict alone", disks.judge(D, None)[0] == "good")
check("Windows' warning is passed on", disks.judge({**D, "health": "Warning"}, None)[0] == "watch")
check("a failing drive says back up now", disks.judge({**D, "health": "Unhealthy"}, None)[0] == "bad"
      and "Back up" in disks.judge({**D, "health": "Unhealthy"}, None)[1][0])
check("an odd status is shown", "Degraded" in " ".join(disks.judge({**D, "status": ["Degraded"]}, None)[1]))
check("a worn SSD is watched", disks.judge(D, {"wear": 75})[0] == "watch")
check("an SSD near the end is flagged", disks.judge(D, {"wear": 95})[0] == "bad")
check("wear means nothing for a hard drive", disks.judge(H, {"wear": 95})[0] == "good")
check("a hot SSD is watched at 70 °C", disks.judge(D, {"temp": 70})[0] == "watch" and disks.judge(D, {"temp": 60})[0] == "good")
check("a hard drive is hot sooner", disks.judge(H, {"temp": 56})[0] == "watch")
check("uncorrected errors are flagged", disks.judge(D, {"read_err": 1})[0] == "watch" and disks.judge(D, {"write_err": 11})[0] == "bad")

raw = {"1": {"temp": 40, "wear": 3, "hours": 100, "evil": "x", "read_err": "rm -rf"}, "../x": {"temp": 1}, "2": "nope"}
c = disks.clean_counters(raw)
check("only known number readings pass", c == {"1": {"temp": 40, "temp_max": None, "wear": 3, "hours": 100, "read_err": None,
                                                    "write_err": None, "starts": None, "read_lat": None, "write_lat": None}}, c)

t0 = time.mktime((2025, 1, 15, 12, 0, 0, 0, 0, -1))  # Both readings on one local date.
disks.remember({"1": {"wear": 3, "hours": 10, "temp": 40}}, now=t0)
disks.remember({"1": {"wear": 4, "hours": 80, "temp": 41}}, now=t0 + 3600)
disks.remember({"1": {"wear": 5, "hours": 90, "temp": 42}}, now=t0 + 2 * 86400)
h = store.get("disk_hist")["1"]
check("one history point a day", len(h) == 2 and h[0][1] == 4 and h[1][1] == 5, h)
check("the last reading is kept", store.get("disk_last")["1"]["wear"] == 5)
for i in range(disks.HIST_MAX + 10):
    disks.remember({"1": {"wear": 5}}, now=t0 + (3 + i) * 86400)
check("history stays short", len(store.get("disk_hist")["1"]) == disks.HIST_MAX)

# the Api: stand-in admin task, nothing sent
spec = importlib.util.spec_from_loader("lanes_app", importlib.machinery.SourceFileLoader("lanes_app", str(SRC / "lanes_app.pyw")))
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)
api = app.Api()
asked = []
cleaner.is_admin = lambda: False
tweaks.admin_ready = lambda fresh=False: True
tweaks.can_admin = lambda: True
first = real[0]["id"]
tweaks.admin = lambda cmd, wait=15, **k: (asked.append(cmd), {"ok": True, "counters": {first: {"temp": 44, "wear": 2, "hours": 500}}})[1]
store.put("disk_last", {})
r = api.disk_health()
check("readings come from the admin task", asked == ["disk_health"] and next(d for d in r["drives"] if d["id"] == first)["c"]["temp"] == 44, r.get("why"))
api.disk_health()
check("not asked again within 6 hours", asked == ["disk_health"])
api.disk_health(True)
check("Read again asks again", asked == ["disk_health", "disk_health"])
tweaks.admin = lambda cmd, wait=15, **k: {"ok": False, "why": "unknown command"}
check("an old admin helper asks for an update", api.disk_health(True)["why"] == "update")
tweaks.admin = lambda cmd, wait=15, **k: None
check("no answer in time says so", api.disk_health(True)["why"] == "busy")
check("the last reading is still shown", next(d for d in api.disk_health(True)["drives"] if d["id"] == first)["c"]["temp"] == 44)
tweaks.admin_ready = lambda fresh=False: False
check("no admin tweaks: asks to turn them on", api.disk_health(True)["why"] == "admin")

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
