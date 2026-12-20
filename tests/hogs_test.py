"""Free CPU & GPU: ease, pause, undo and close, on stand-in programs this test starts itself.
Usage: py hogs_test.py <lanes dir> <work dir>

The stand-in is a copy of Python renamed lanes_hogtest.exe, started through `cmd /c start` so it has no living
parent (Lanes never lists its own children). Its unique name means no real app on the PC is ever eased or paused."""
import ctypes, os, shutil, subprocess, sys, time
from pathlib import Path

os.environ.setdefault("LANES_HOME", str(Path(sys.argv[2]) / ("home-" + Path(__file__).stem)))
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import psutil
import lanes
psutil.Process().nice(psutil.NORMAL_PRIORITY_CLASS)  # stand-ins start at normal priority, whatever this shell runs at

WORK = Path(sys.argv[2]) / "hogtest"
NAME = "lanes_hogtest.exe"
results = []


def check(name, ok, info=""):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


def eco_on(pid):
    """Is EcoQoS (efficiency mode) set on this process?"""
    class Throttle(ctypes.Structure):
        _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong), ("StateMask", ctypes.c_ulong)]
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)
    try:
        t = Throttle(1, 0, 0)
        k.GetProcessInformation(h, 4, ctypes.byref(t), ctypes.sizeof(t))
        return bool(t.ControlMask & 1 and t.StateMask & 1)
    finally:
        k.CloseHandle(h)


def ours():
    """Running stand-ins, skipping any process that ends while being listed."""
    out = []
    for p in psutil.process_iter():
        try:
            if p.name().lower() == NAME:
                out.append(p)
        except psutil.Error:
            pass
    return out


def start(n):
    seen = {p.pid for p in ours()}
    WORK.mkdir(parents=True, exist_ok=True)
    base = Path(sys.base_prefix)
    if not (WORK / NAME).exists():
        shutil.copy(base / "python.exe", WORK / NAME)
    for dll in list(base.glob("python3*.dll")) + list(base.glob("vcruntime140*.dll")):
        if not (WORK / dll.name).exists():
            shutil.copy(dll, WORK / dll.name)
    env = {**os.environ, "PYTHONHOME": str(base)}
    for _ in range(n):
        subprocess.run(["cmd", "/c", "start", "", "/b", str(WORK / NAME), "-c", "while True: pass"], env=env,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    time.sleep(1.5)
    return [p for p in ours() if p.pid not in seen]


def row():
    return next((r for r in lanes.hogs() if r["name"].lower() == NAME), None)


procs = start(2)
try:
    check("two stand-ins running", len(procs) == 2, len(procs))
    t = time.time(); r = row(); took = time.time() - t
    check("busy stand-in listed with both processes", r and r["cpu"] > 1 and len(r["pids"]) == 2, r)
    check("a reading takes under 4 s", took < 4, f"{took:.1f} s")
    check("ease changes both processes", lanes.ease(NAME) == 2)
    check("CPU priority below normal", all(p.nice() == psutil.BELOW_NORMAL_PRIORITY_CLASS for p in procs))
    check("efficiency mode on", all(eco_on(p.pid) for p in procs))
    check("row shows eased", (row() or {}).get("eased"))
    check("easing twice changes nothing", lanes.ease(NAME) == 0)
    lanes.release(NAME)
    check("undo restores priority", all(p.nice() == psutil.NORMAL_PRIORITY_CLASS for p in procs) and not lanes.EASED)
    check("undo turns efficiency mode off", not any(eco_on(p.pid) for p in procs))
    check("pause suspends both", lanes.hold(NAME) == 2 and all(p.status() == psutil.STATUS_STOPPED for p in procs))
    check("row shows paused", (row() or {}).get("held"))
    lanes.release()
    check("undo all resumes", all(p.status() != psutil.STATUS_STOPPED for p in procs) and not lanes.HELD)
    check("audio engine never eased", lanes.ease("audiodg.exe") == 0)
    check("Riot, Vanguard and Valorant never touched",
          lanes.ease("RiotClientServices.exe") == 0 and lanes.hold("vgc.exe") == 0 and lanes.close("VALORANT.exe") == 0)
    check("Riot, Vanguard and Valorant never listed",
          not any(k in x["name"].lower() for x in lanes.hogs() for k in ("riot", "vgc", "vgtray", "valorant")))
    check("Lanes' own process never listed", not any(os.getpid() in x["pids"] for x in lanes.hogs()))
    lanes.hold(NAME)
    check("close ends both, even while paused", lanes.close(NAME) == 2)
    time.sleep(1)
    check("stand-ins gone, nothing left held", not any(p.is_running() for p in procs) and not lanes.HELD)
    # modes: calm() judges a program by all its processes together
    procs += start(4)  # six now: one program at about 6 x 4% of a 24-thread CPU
    lanes.CALM_PCT = 1  # the test checks the rule, not how loaded this PC is: a busy PC gives stand-ins little CPU
    live = [p for p in procs if p.is_running()]
    mine = {p.pid for p in live}
    others = lambda: {p.pid for p in psutil.process_iter()} - mine  # every real app on the PC: never calmed here

    def run(skip_pids=frozenset(), skip_names=()):
        saved = {}
        lanes._CALM_LAST[:] = [None, 0.0]
        lanes.calm(saved, others() | set(skip_pids), list(skip_names)); time.sleep(1.2)
        saved.clear()
        for p in live:  # a Lanes already running on this PC with a mode on may have calmed the stand-ins itself
            p.nice(psutil.NORMAL_PRIORITY_CLASS)
        lanes.calm(saved, others() | set(skip_pids), list(skip_names))
        return saved

    saved = run()
    check("calm lowers every process of a busy program", len(live) >= 4 and set(saved) == mine and
          all(p.nice() == psutil.BELOW_NORMAL_PRIORITY_CLASS for p in live), [p.nice() for p in live])
    lanes.restore_priority(saved)
    check("calm is undone at the end", all(p.nice() == psutil.NORMAL_PRIORITY_CLASS for p in live))
    saved = run(skip_names=[NAME])
    check("calm leaves the mode's trigger apps alone", not saved, saved)
    lanes.restore_priority(saved)
    saved = run(skip_pids={live[0].pid})
    check("calm leaves boosted and paused processes alone", live[0].pid not in saved and set(saved) == mine - {live[0].pid})
    check("calm never touches Riot, Vanguard or Valorant",
          all(lanes.protected(lanes._Named(-1, n)) for n in ("riotclientservices.exe", "vgc.exe", "valorant.exe")))
    lanes.restore_priority(saved)
finally:
    for p in procs + ours():  # ours() also catches stand-ins started just before a failure
        try:
            p.resume(); p.kill()
        except psutil.Error:
            pass
    time.sleep(0.5)
    shutil.rmtree(WORK, ignore_errors=True)

print(f"{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
