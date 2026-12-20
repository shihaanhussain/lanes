"""Processes, Services and Performance views of the memory manager.
Usage: py taskman2_test.py <lanes dir> <work dir>

Everything ended here is a stand-in this test starts itself (copies of Python under test names). Services are only
read. No real app on the PC is ended."""
import importlib.machinery, importlib.util, os, shutil, subprocess, sys, time
from pathlib import Path

WORK = Path(sys.argv[2]) / "tm2test"
shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True, exist_ok=True)
os.environ["LANES_HOME"] = str(WORK / "home")
SRC = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(SRC))
import psutil
import lanes

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


py = Path(sys.base_prefix) / "python.exe"
(WORK / "sleep.py").write_text("import time\nwhile True: time.sleep(1)")
started = []


def stand_in(exe):
    dst = WORK / exe
    if not dst.exists():
        shutil.copy(py, dst)
    for dll in py.parent.glob("*.dll"):
        if not (WORK / dll.name).exists():
            shutil.copy(dll, WORK / dll.name)
    # started through a launcher that exits, so the stand-in isn't this test's own child (Lanes never offers to
    # end its own children)
    out = WORK / f"pid{len(started)}.txt"
    launch = ("import subprocess, sys; p = subprocess.Popen([sys.argv[1], sys.argv[2]], creationflags=0x08000208); "
              "open(sys.argv[3], 'w').write(str(p.pid))")
    subprocess.run([sys.executable, "-c", launch, str(dst), str(WORK / "sleep.py"), str(out)],
                   env={**os.environ, "PYTHONHOME": sys.base_prefix}, creationflags=0x08000000, timeout=30)
    p = psutil.Process(int(out.read_text()))
    started.append(p)
    return p


try:
    a = stand_in("standin_tm2.exe")
    b = stand_in("standin_tm2.exe")
    v = stand_in("vgc_tm2.exe")  # a name Vanguard's covers: must never be listed
    time.sleep(1.5)

    rows = lanes.processes()
    mine = {r["pid"]: r for r in rows if r["name"].lower() == "standin_tm2.exe"}
    check("each process has its own row", a.pid in mine and b.pid in mine, list(mine))
    check("a normal program can be ended", mine.get(a.pid, {}).get("can") == "end", mine.get(a.pid))
    check("a parent that has exited is not named (its number may belong to another program now)", mine.get(a.pid, {}).get("parent_name") == "", mine.get(a.pid))
    check("a living parent is named", any(r["parent_name"] and r["parent"] in {x["pid"] for x in rows} for r in rows))
    check("anti-cheat names are never listed", not any(r["pid"] == v.pid or r["name"].lower().startswith(("vgc", "vgk", "faceit")) for r in rows))
    sysrows = [r for r in rows if r["can"] is None]
    check("Windows' own processes are listed with nothing to press",
          any(r["name"].lower() == "csrss.exe" and r["why"] == "windows" for r in sysrows), [r["name"] for r in sysrows][:8])
    check("Lanes itself can't be ended from the list", all(r["can"] is None for r in rows if r["pid"] == os.getpid()))
    check("every row has numbers", all(isinstance(r["cpu"], float) and isinstance(r["ram"], float) for r in rows))

    spec = importlib.util.spec_from_loader("lanes_app", importlib.machinery.SourceFileLoader("lanes_app", str(SRC / "lanes_app.pyw")))
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)
    api = app.Api()
    r = api.proc_end(a.pid, "standin_tm2.exe")
    time.sleep(1)
    check("End task ends that one process", r.get("ended") == 1 and not a.is_running(), r)
    check("the other process of the same program keeps running", b.is_running())
    r = api.proc_end(b.pid, "notepad.exe")
    time.sleep(0.5)
    check("a pid that isn't the named program is left alone", not r.get("ended") and b.is_running(), r)
    r = api.proc_end(v.pid, "vgc_tm2.exe")
    time.sleep(0.5)
    check("an anti-cheat name is never ended", not r.get("ended") and v.is_running(), r)
    check("nonsense is refused", api.proc_end("x", None) == {"asked": 0, "ended": 0, "busy": 0, "denied": 0})

    s = api.services()
    names = {x["name"].lower() for x in s["list"]}
    check("services are listed", len(s["list"]) > 50 and "eventlog" in names, len(s["list"]))
    check("services have a state and a start type",
          all(x["state"] in lanes.SERVICE_STATES.values() and x["start"] for x in s["list"]))
    ev = next(x for x in s["list"] if x["name"].lower() == "eventlog")
    check("a running service shows its process", ev["state"] == "running" and ev["pid"] and psutil.pid_exists(ev["pid"]), ev)
    check("anti-cheat services are never listed", not any(n.startswith(("vgc", "vgk", "faceit", "easyanticheat", "beservice")) for n in names))
    check("running services come first", [x["state"] == "running" for x in s["list"]] == sorted([x["state"] == "running" for x in s["list"]], reverse=True))

    api.perf()
    time.sleep(1)
    p = api.perf()
    check("performance has CPU, each thread and memory", 0 <= p["cpu"] <= 100 and len(p["cores"]) == psutil.cpu_count() and 0 < p["ram"] <= p["ram_total"], p)
    check("performance has disk and network totals", (p["disk"] is None or len(p["disk"]) == 2) and (p["net"] is None or len(p["net"]) == 2))
    check("performance counts processes and uptime", p["procs"] > 10 and p["up"] > 0)
finally:
    for p in started:
        try:
            p.kill()
        except (OSError, psutil.Error):
            pass
    time.sleep(0.5)

left = [p.pid for p in started if p.is_running()]
check("no stand-in left running", not left, left)
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
