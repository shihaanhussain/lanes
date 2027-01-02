"""What must go back, goes back: Riot protection by folder, restores that check the process is still the same
one, panel pauses that survive a crash, the undo record saved before each Windows change.
Usage: py recover_test.py <lanes dir> <work dir>

Only stand-ins this test starts are touched (a copy of Python renamed lanes_rectest.exe)."""
import json, os, shutil, subprocess, sys, time
from pathlib import Path

WORK = Path(sys.argv[2]).resolve() / "rectest"
if WORK.exists():
    shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True, exist_ok=True)
os.environ["LANES_HOME"] = str(WORK / "home")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import psutil
import lanes, tweaks
psutil.Process().nice(psutil.NORMAL_PRIORITY_CLASS)  # stand-ins start at normal priority, whatever this shell runs at

NAME = "lanes_rectest.exe"
results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


children = []


def start():
    base = Path(sys.base_prefix)
    if not (WORK / NAME).exists():
        shutil.copy(base / "python.exe", WORK / NAME)
    for dll in list(base.glob("python3*.dll")) + list(base.glob("vcruntime140*.dll")):
        if not (WORK / dll.name).exists():
            shutil.copy(dll, WORK / dll.name)
    ready = WORK / "ready"
    ready.unlink(missing_ok=True)
    # Started through cmd, so it isn't Lanes' own child: Lanes never pauses those.
    (WORK / "standin.py").write_text("import os,sys,time; t=sys.argv[1]; open(t+'.new','w').write(str(os.getpid())); os.replace(t+'.new',t); time.sleep(600)")
    subprocess.run(["cmd", "/c", "start", "", "/b", str(WORK / NAME), "-B", str(WORK / "standin.py"), str(ready)],
                   env={**os.environ, "PYTHONHOME": str(base)}, creationflags=subprocess.CREATE_NO_WINDOW)
    end = time.monotonic() + 30
    while not ready.exists():
        if time.monotonic() > end:
            raise RuntimeError("stand-in didn't start")
        time.sleep(0.1)
    children.append(psutil.Process(int(ready.read_text())))
    return children[-1]


def frozen(p, want=True):
    """Is the process suspended? Windows takes a moment to show it either way."""
    end = time.monotonic() + 3
    while time.monotonic() < end:
        if (p.status() == psutil.STATUS_STOPPED) == want:
            return want
        time.sleep(0.1)
    return not want


def fresh(code):
    """Run code in a new Python with the same Lanes home: a Lanes that starts after a crash."""
    r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, r'{Path(sys.argv[1]).resolve()}')\n"
                        f"import lanes\n{code}"], env=os.environ, capture_output=True, text=True, timeout=60)
    return r.stdout + r.stderr


try:
    # ---- Riot, Vanguard and Valorant are protected by the folder they run from
    snap = lanes._snapshot()
    fake = dict(snap)
    lanes._IMG[999999] = ("EpicWebHelper.exe", r"\device\harddiskvolume3\riot games\valorant\live\engine\epicwebhelper.exe")
    lanes._IMG[999998] = ("EpicWebHelper.exe", r"\device\harddiskvolume3\program files\epic games\launcher\epicwebhelper.exe")
    lanes._IMG[999997] = ("log-uploader.exe", r"\device\harddiskvolume3\program files\riot vanguard\log-uploader.exe")
    for pid in (999999, 999998, 999997):
        fake[pid] = (lanes._IMG[pid][0], 0, 0)
    riot = lanes.riot_pids(fake)
    check("a helper inside Valorant's folder is protected", 999999 in riot)
    check("Vanguard's log-uploader.exe is protected", 999997 in riot)
    check("the same exe name in Epic's own folder is not", 999998 not in riot)
    check("vgm.exe is protected by name", lanes.protected(lanes._Named(-1, "vgm.exe")))
    check("protected() says yes for a Riot-folder pid", lanes.protected(lanes._Named(999999, "EpicWebHelper.exe")))
    check("the exe path is read without opening the process", bool(lanes._image_path(os.getpid())))
    lanes.riot_pids(lanes._snapshot())

    # ---- a restore never touches a pid that now belongs to another program
    a = start()
    check("a process changed just now is still 'ours'", lanes._ours(a.pid, time.time() + 1) is not None)
    check("a process that started after the change is not", lanes._ours(a.pid, a.create_time() - 60) is None)
    a.suspend()
    if not frozen(a):
        raise RuntimeError("the stand-in was never suspended")
    lanes.resume([a.pid], a.create_time() - 60)  # "paused" recorded before this process existed: a reused number
    check("resume leaves a reused process number alone", frozen(a))
    lanes.resume([a.pid], time.time())
    check("resume works for the real one", not frozen(a, False))
    a.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    lanes.restore_priority({a.pid: psutil.NORMAL_PRIORITY_CLASS}, a.create_time() - 60)
    check("priority restore leaves a reused process number alone", a.nice() == psutil.BELOW_NORMAL_PRIORITY_CLASS)
    lanes.restore_priority({a.pid: psutil.NORMAL_PRIORITY_CLASS}, time.time())
    check("priority restore works for the real one", a.nice() == psutil.NORMAL_PRIORITY_CLASS)

    # ---- panel Pause and Ease survive a crash
    check("pause from the panel", lanes.hold(NAME) == 1 and frozen(a))
    check("the pause is on disk", str(a.pid) in json.loads(lanes.PANEL.read_text()).get("held", {}))
    lanes.HELD.clear()  # Lanes "crashes": its memory is gone, the app is still frozen
    out = fresh("lanes.recover_panel()")
    check("the next Lanes resumes it", not frozen(a, False), out)
    check("and clears the record", not lanes.PANEL.exists())
    check("ease from the panel", lanes.ease(NAME) == 1 and a.nice() == psutil.BELOW_NORMAL_PRIORITY_CLASS)
    lanes.EASED.clear()
    out = fresh("lanes.recover_panel()")
    check("the next Lanes puts the priority back", a.nice() == psutil.NORMAL_PRIORITY_CLASS, out)
    lanes.job_hold([a.pid], True); a.suspend(); lanes.JOBS_HELD.clear()
    out = fresh("lanes.recover_panel()")
    check("a queue job paused by hand is resumed too", not frozen(a, False), out)
    lanes.hold(NAME)
    lanes.recover_panel()
    check("a living Lanes doesn't undo its own pauses", frozen(a))
    lanes.release()
    check("release clears the record", not frozen(a, False) and not lanes.PANEL.exists())

    # ---- ease during a mode records what the app had before the mode
    calmed = {}
    lanes._MODE_PRIO[a.pid] = psutil.NORMAL_PRIORITY_CLASS; calmed[a.pid] = psutil.NORMAL_PRIORITY_CLASS
    a.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)  # as a mode's calm leaves it
    lanes.ease(NAME)
    check("ease records the priority from before the mode", lanes.EASED[a.pid][0] == psutil.NORMAL_PRIORITY_CLASS)
    lanes.restore_priority(calmed); lanes.release()
    check("after mode end and undo it is back to normal", a.nice() == psutil.NORMAL_PRIORITY_CLASS)

    # ---- crash recovery from the state file: paused, calmed and boosted
    a.suspend()
    lanes.recover({"t": time.time(), "paused": [a.pid], "calmed": {}, "boosted": {}})
    check("recover resumes a mode's paused app", not frozen(a, False))
    a.nice(psutil.ABOVE_NORMAL_PRIORITY_CLASS)
    lanes.recover({"t": time.time(), "boosted": {str(a.pid): psutil.NORMAL_PRIORITY_CLASS}})
    check("recover puts a boosted app's priority back", a.nice() == psutil.NORMAL_PRIORITY_CLASS)
    lanes.recover({"t": "junk", "paused": ["x"], "calmed": "nope"})
    lanes.recover(None)
    check("recover shrugs off a damaged state file", True)

    # ---- "already running" is decided by more than a process number
    me = psutil.Process()
    check("this process counts as a running Lanes", lanes._lanes_alive(me.pid, {"t": time.time()}))
    check("a number reused after the state was written does not", not lanes._lanes_alive(me.pid, {"t": me.create_time() - 60}))
    check("another program with that number does not", not lanes._lanes_alive(a.pid, {"t": time.time()}))
    check("a dead number does not", not lanes._lanes_alive(999999, {"t": time.time()}))
finally:
    for child in children:
        try:
            child.resume()
            child.kill()
            child.wait(5)
        except psutil.Error:
            pass

# ---- the undo record is saved before each Windows change, and undo respects the user's own changes
log, world = [], {"power": "old-plan", "dnd": 0}
tweaks.power_get = lambda: (world["power"], "Balanced")
tweaks.power_best = lambda: "best-plan"
tweaks.power_plans = lambda: {"best-plan": "Ultimate"}
tweaks.power_set = lambda g: (log.append(("set power", g)), world.update(power=g), True)[2]
tweaks.dnd_get = lambda: world["dnd"]
tweaks.dnd_set = lambda v: (log.append(("set dnd", v)), world.update(dnd=v), True)[2]
rec = {}
tweaks.apply({"power": True, "dnd": True}, rec, lambda: log.append(("saved", json.dumps(rec, sort_keys=True))))
order = [x[0] for x in log]
check("power: recorded and saved before it is changed",
      order.index("saved") < order.index("set power") and '"power"' in log[order.index("set power") - 1][1], order)
check("DND: recorded and saved before it is changed", '"dnd"' in log[order.index("set dnd") - 1][1], order)
check("the record names what Lanes set", rec["power"]["new"] == "best-plan" and rec["dnd"] == {"old": 0})
tweaks.undo(rec)
check("undo puts both back", world == {"power": "old-plan", "dnd": 0}, world)
world.update(power="best-plan", dnd=2)
world["power"] = "my-own-plan"; world["dnd"] = 1  # the user changed both while the mode was on
tweaks.undo(rec)
check("undo leaves a plan and DND the user chose mid-mode", world == {"power": "my-own-plan", "dnd": 1}, world)
tweaks.power_set = lambda g: False
rec2 = tweaks.apply({"power": True}, {}, None)
check("a change Windows refused leaves no record", "power" not in rec2, rec2)

# ---- a crash watcher that was ended is started again
note = lanes.HOME / "watcher.json"
note.unlink(missing_ok=True)
# Track every watcher by its own launch handle. The note alone cannot identify
# workers that are still importing Lanes or that lost a race to publish their PID.
from unittest.mock import patch

workers = []
popen = subprocess.Popen
worker_code = """
import sys, lanes, psutil
owner = int(sys.argv[1])
# Exercise real registration and parent wait. Never enter desktop recovery.
def wait_only(path, default):
    assert path == lanes.STATE
    lanes.load = lambda *_: sys.exit()
    return {"daemon_pid": owner}
lanes.load = wait_only
lanes.watch(owner)
"""


def launch(line, **kwargs):
    assert f'"watch" "{os.getpid()}"' in line
    worker = popen([sys.executable, "-B", "-c", worker_code, str(os.getpid())],
                   cwd=str(Path(sys.argv[1]).resolve()), **kwargs)
    workers.append(worker)
    return worker


def watcher(but=None):
    end = time.monotonic() + 30
    while time.monotonic() < end:
        lanes.keep_watched()
        w = lanes.load(note, {})
        for worker in workers:
            if (worker is not but and w.get("of") == os.getpid() and w.get("pid") == worker.pid
                    and worker.poll() is None and lanes._watched()):
                return worker
        time.sleep(0.1)


try:
    with patch.object(lanes, "WATCH_EVERY", 1.5), patch.object(subprocess, "Popen", launch):
        lanes.keep_watched()
        assert not note.exists()
        lanes.spawn_watcher()
        first = watcher()
        check("the crash watcher notes itself", first is not None)
        if first:
            end = time.monotonic() + 4
            while time.monotonic() < end:
                time.sleep(.2)
                lanes.keep_watched()
            check("a living watcher is left alone", len(workers) == 1 and watcher() is first)
            first.kill()
            first.wait(5)
            check("a lost watcher is started again", watcher(but=first) is not None)
finally:
    for worker in workers:
        if worker.poll() is None:
            worker.kill()
    for worker in workers:
        worker.wait(5)

print(f"{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
