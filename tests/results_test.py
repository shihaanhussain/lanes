"""What Lanes reports is what happened: "everything restored", cleanup results, the admin clean, the error log.
Usage: py results_test.py <lanes dir> <work dir>

Nothing real is cleaned, stopped or changed: Windows calls are replaced by stand-ins inside this test."""
import importlib.machinery, importlib.util, json, os, shutil, sys, time
from pathlib import Path

SRC = Path(sys.argv[1]).resolve()
WORK = Path(sys.argv[2]) / "resultstest"
if WORK.exists():
    shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True, exist_ok=True)
os.environ["LANES_HOME"] = str(WORK / "home")
sys.path.insert(0, str(SRC))
import lanes, store, tweaks, cleaner

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


# ---- undo says what it could not put back
world = {"power": "best", "dnd": 2, "power_ok": True, "dnd_ok": True, "admin": {"ok": True}}
tweaks.power_get = lambda: (world["power"], "x")
tweaks.power_set = lambda g: world["power_ok"] and (world.update(power=g) or True)
tweaks.dnd_get = lambda: world["dnd"]
tweaks.dnd_set = lambda v: world["dnd_ok"] and (world.update(dnd=v) or True)
tweaks.admin = lambda cmd, **k: world["admin"]
rec = {"power": {"old": "old", "new": "best"}, "dnd": {"old": 0}, "updates": {"stopped": ["wuauserv"], "asked": True},
       "net": {"apps": ["steam.exe"], "asked": True}}
check("all put back: nothing to report", tweaks.undo(rec) == [] and world["power"] == "old" and world["dnd"] == 0)
world.update(power="best", dnd=2, power_ok=False, dnd_ok=False, admin=None)
check("what Windows refused is named", tweaks.undo(rec) == ["power plan", "Do Not Disturb", "Windows Update", "upload limit"],
      tweaks.undo(rec))
check("nothing changed, nothing to report", tweaks.undo({}) == [] and tweaks.undo(None) == [])
check("a request that was only queued and changed nothing is not reported",
      tweaks.undo({"updates": {"stopped": [], "asked": True}}) == [])
import importlib
importlib.reload(tweaks)

# ---- a timed-out admin request is taken back
class R:
    stdout, stderr, returncode = "", "", 0
tweaks.admin_ready = lambda fresh=False: True
tweaks._run = lambda *a, **k: R
tweaks._task_busy = lambda: True
tweaks.admin_old = lambda: False
if tweaks.ADMIN_Q.resolve().is_relative_to((tweaks.Path.home() / ".lanes").resolve()):
    sys.exit("not isolated: the queue is the real one")
scratch_home, tweaks.HOME = tweaks.HOME, tweaks.Path.home() / ".lanes"  # only for admin()'s own-folder check
r = tweaks.admin("clean", wait=0.6, _cancel=True, ids=["x"])
check("no answer in time: the request is removed", r is None and not list(tweaks.ADMIN_Q.glob("*.json")), r)
r = tweaks.admin("updates_on", wait=0.3)
left = list(tweaks.ADMIN_Q.glob("*.json"))
check("a put-back request stays queued", r is None and len(left) == 1)
for f in left:
    f.unlink()
real_sleep = time.sleep
def claim(s):  # the task picks the request up while Lanes waits
    for f in tweaks.ADMIN_Q.glob("*.json"):
        f.unlink()
    real_sleep(s)
tweaks.time.sleep = claim
try:
    r = tweaks.admin("clean", wait=0.6, _cancel=True, ids=["x"])
finally:
    tweaks.time.sleep = real_sleep
    tweaks.HOME = scratch_home
check("already picked up: Lanes is told it started", isinstance(r, dict) and r.get("started") and r.get("t"), r)

# ---- cleanup: one failing place doesn't stop the rest; Windows Update always comes back on
junk = WORK / "junk"
junk.mkdir()
(junk / "a.tmp").write_bytes(b"x" * 500)
old = time.time() - 3 * 86400
os.utime(junk / "a.tmp", (old, old))
real_cats, real_units, real_run = dict(cleaner.CATS), cleaner._units, cleaner.subprocess.run
calls = []
state = {"wu": "RUNNING"}
def fake_run(cmd, **k):
    calls.append(list(cmd))
    class P:
        returncode, stderr = 0, ""
        stdout = "STATE : 1 STOPPED"
    if cmd[:2] == ["sc", "query"] and cmd[2] == "wuauserv":
        P.stdout = f"STATE : 4 {state['wu']}"
    if cmd[:2] == ["net", "stop"]:
        state["wu"] = "STOPPED"
    if cmd[:2] == ["net", "start"]:
        state["wu"] = "RUNNING"
    if cmd[0] == "dism.exe":
        P.returncode = 87
    return P
def units(root, cat, deadline):
    if cat.get("boom"):
        raise RuntimeError("disk fell over")
    return real_units(root, cat, deadline)
try:
    cleaner.CATS.clear()
    cleaner.CATS.update({
        "bad": dict(name="Bad", group="Windows", paths=[str(junk)], note="", boom=True),
        "wu": dict(name="WU", group="Windows", paths=[str(junk)], note="", how="wu_cache", boom=True),
        "dism": dict(name="DISM", group="Windows", note="", how="dism"),
        "good": dict(name="Good", group="Windows", paths=[str(junk / "*.tmp")], note=""),
    })
    cleaner._units = units
    cleaner.subprocess.run = fake_run
    res = cleaner.clean(["bad", "wu", "dism", "good"], elevated=True)
finally:
    cleaner.subprocess.run = real_run
    cleaner._units = real_units
    cleaner.CATS.clear(); cleaner.CATS.update(real_cats)
check("a place that fails says so", "disk fell over" in (res["bad"]["why"] or ""), res["bad"])
check("Windows Update is started again after a failure", ["net", "start", "wuauserv"] in calls and state["wu"] == "RUNNING", calls)
check("DISM's refusal is reported, not shown as a clean", "87" in (res["dism"]["why"] or ""), res["dism"])
check("the places after it are still cleaned", res["good"]["files"] == 1 and not (junk / "a.tmp").exists(), res["good"])

# ---- a scan that ran out of time never shows "0 MB"
r = cleaner.scan(ids=["thumbs"], budget=0)["thumbs"]
check("out of time: 'not measured', not zero", r["partial"] and (r["bytes"] > 0 or r["known"] is False), r)
r = cleaner.scan(ids=["thumbs"], budget=20)["thumbs"]
check("in time: a real number", r["known"] and not r["partial"], r)

# ---- the error log stays small; a shared report shows no private folder names
spec = importlib.util.spec_from_loader("lanes_app", importlib.machinery.SourceFileLoader("lanes_app", str(SRC / "lanes_app.pyw")))
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)
app.CRASH_LOG.parent.mkdir(parents=True, exist_ok=True)
with open(app.CRASH_LOG, "w", encoding="utf-8") as f:
    for i in range(6000):
        f.write(f"--- 2026-01-01 00:00:00 1.0 test\nline {i} " + "x" * 80 + "\n")
store.put("crash_seen", app.CRASH_LOG.stat().st_size)
app.log_crash("test", "the newest one")
text = app.CRASH_LOG.read_text(encoding="utf-8")
check("the log is cut to its newest part", app.CRASH_LOG.stat().st_size < 300 * 1024, app.CRASH_LOG.stat().st_size)
check("it still starts at a whole entry and ends with the newest", text.startswith("--- ") and text.rstrip().endswith("the newest one"))
check("the new error is still announced", app.Api().crash_notice() is True)
s = app.scrub('File "G:\\Clients\\Acme Corp\\secret project\\tool.py", line 3\n'
              'opened D:\\Work\\Taxes2026\\notes.txt and C:\\Windows\\System32\\kernel32.dll\n'
              'mail someone@example.com')
check("folder names on other drives are taken out", "Acme" not in s and "secret" not in s and "Taxes2026" not in s, s)
check("the drive and file name stay, for finding the bug", "tool.py" in s and "notes.txt" in s and "G:\\" in s, s)
check("Windows' own paths stay whole", "C:\\Windows\\System32\\kernel32.dll" in s, s)
check("email addresses are taken out", "someone@example.com" not in s and "<email>" in s, s)

print(f"{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
