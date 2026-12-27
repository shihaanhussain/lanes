"""Fresh interpreter startup and one simulated idle minute. No Windows actions."""
import os, sys, time
from pathlib import Path

src = Path(sys.argv[1])
sys.path.insert(0, str(src))
home = os.environ["LANES_HOME"]


def startup(watcher):
    for name in ("APPDATA", "LOCALAPPDATA", "USERPROFILE"):
        os.environ[name] = home
    import builtins, runpy
    original = builtins.__import__
    costs, calls = {}, []
    def timed(name, *args, **kwargs):
        start = time.perf_counter()
        module = original(name, *args, **kwargs)
        if name == "lanes":
            module.watch = calls.append
        if sys._getframe(1).f_code.co_filename.endswith("lanes_app.pyw"):
            costs[name] = round((time.perf_counter()-start)*1000, 2)
        return module
    builtins.__import__ = timed
    sys.argv[1:] = ["--watch", "12345"] if watcher else []
    then = time.perf_counter()
    try:
        app = runpy.run_path(str(src/"lanes_app.pyw"), run_name="__main__" if watcher else "app")
    except SystemExit as e:
        assert watcher and not e.code
    finally:
        builtins.__import__ = original
    elapsed = (time.perf_counter()-then)*1000
    assert calls == ([12345] if watcher else [])
    import ctypes, json
    mem = (ctypes.c_size_t*10)()
    assert ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1), ctypes.byref(mem), ctypes.sizeof(mem))
    print(json.dumps([round(elapsed,1), round(mem[2]/1048576,2), len(costs), sorted(set(sys.modules) & {"phone","apphub","filekit","asyncio","winapps","dupes","storage","events"}),
                      dict(sorted(costs.items(),key=lambda pair:-pair[1])[:8])]))
    if not watcher:
        assert app["API"].apps_good()
        relay = app["proxies"].Relay()
        try:
            relay.start()
            assert relay.port
        finally:
            relay.stop()


def idle():
    from types import SimpleNamespace
    from unittest.mock import patch, Mock
    import lanes as l
    l.ACTIVE = None
    l.FOCUS.clear()
    l.profiles()
    stop = Mock()
    stop.is_set.side_effect = [False]*30+[True]
    with (patch.object(l,"STOP",stop), patch.object(l,"keep_watched") as watch,
          patch.object(l,"front_pid",return_value=None) as front,
          patch.object(l.psutil,"virtual_memory",return_value=SimpleNamespace(total=16*l.GB,available=8*l.GB)) as ram,
          patch.object(l,"load",wraps=l.load) as load, patch.object(l,"log") as log,
          patch.object(l.store.sqlite3,"connect", wraps=l.store.sqlite3.connect) as db,
          patch.object(l,"queue_read",wraps=l.queue_read) as queue):
        start, cpu = time.perf_counter(), time.process_time()
        l.loop([],set(),{},{})
        ms = round((time.perf_counter()-start)*1000,1)
        used = round((time.process_time()-cpu)*1000,1)
        assert not log.called, log.call_args
        assert watch.call_count == queue.call_count == front.call_count == 30
        return [ms,used,db.call_count, sum(c.args[0]==l.STATS for c in load.call_args_list),ram.call_count]


if len(sys.argv)==4:
    startup(sys.argv[-1]=="watch")
else:
    import json, subprocess
    def measure(role):
        return json.loads(subprocess.check_output([sys.executable,"-B",__file__,*sys.argv[1:],role]))
    results = {role:[measure(role) for _ in range(3)] for role in ("app","watch")}
    results["idle"] = [idle() for _ in range(3)]
    if os.environ.get("LANES_BENCH"):
        (Path(os.environ["TEMP"])/"light.json").write_text(json.dumps(results))
    assert all(set(row[3]) <= {"phone"} for row in results["app"]), results
    assert all(not row[3] for row in results["watch"]), results
    assert all(row[2:]==[0,0,30] for row in results["idle"]), results
