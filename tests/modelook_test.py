"""A monitor look per mode. Stand-in screens only: no real monitor is changed.
Usage: py modelook_test.py <lanes dir> <work dir>"""
import importlib.machinery, importlib.util, os, shutil, sys, time
from pathlib import Path

WORK = Path(sys.argv[2]) / "modelooktest"
shutil.rmtree(WORK, ignore_errors=True)
os.environ["LANES_HOME"] = str(WORK / "home")
SRC = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(SRC))
import lanes, modelook, monitors, store

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


# stand-in screens: A takes every look, B has no "Night" look
SCREEN = {"A": None, "B": None}
log = []


def apply_look(mid, name):
    log.append(("look", mid, name))
    if mid == "B" and name == "Night":
        return {"ok": False}
    SCREEN[mid] = name
    store.put("mon_look_on", {**(store.get("mon_look_on") or {}), mid: name})
    return {"ok": True}


def restore(mid):
    log.append(("restore", mid))
    SCREEN[mid] = None
    on = store.get("mon_look_on") or {}
    on.pop(mid, None)  # as monitors.restore does
    store.put("mon_look_on", on)
    return {"ok": True}


monitors.list_monitors = lambda: [{"id": "A"}, {"id": "B"}]
monitors.apply_look, monitors.restore = apply_look, restore
monitors.LOOKS = {"Gaming": {}, "Night": {}, "Reading": {}}

check("no look set: the screens are left alone", modelook.switch(None, "Gaming") is None and not log)
modelook.put("Gaming", "Gaming")
modelook.put("Night work", "Night")
check("a look is saved per mode", modelook.get("Gaming") == "Gaming" and modelook.get("Coding") is None)

store.put("mon_look_on", {"A": "Reading"})  # A had a look; B had none
SCREEN["A"] = "Reading"
r = modelook.switch(None, "Gaming")
check("the mode's look goes on every screen", SCREEN == {"A": "Gaming", "B": "Gaming"} and r["screens"] == ["A", "B"], r)
check("the earlier looks are noted", store.get("mode_look_prev") == {"ids": ["A", "B"], "on": {"A": "Reading"}})
r = modelook.switch("Gaming", "Night work")
check("a screen without that look keeps the last one", SCREEN == {"A": "Night", "B": "Gaming"} and r["screens"] == ["A"], r)
check("switching modes keeps the first note", store.get("mode_look_prev")["on"] == {"A": "Reading"})
log.clear()
r = modelook.switch("Night work", None)
check("mode off: each screen gets its earlier look back", SCREEN == {"A": "Reading", "B": None}, SCREEN)
check("a screen with no earlier look is restored", ("restore", "B") in log and ("look", "A", "Reading") in log, log)
check("the note is cleared", store.get("mode_look_prev") is None)
log.clear()
check("off again: nothing happens", modelook.switch(None, None) is None and not log)

modelook.switch(None, "Gaming")
r = modelook.switch(None, None)  # Lanes starting after a crash mid-mode
check("after a crash the screens still go back", SCREEN == {"A": "Reading", "B": None} and r, r)

modelook.switch(None, "Gaming")
r = modelook.switch("Gaming", "Coding")  # a mode without a look
check("to a mode without a look: the screens go back", SCREEN["A"] == "Reading" and store.get("mode_look_prev") is None)
modelook.put("Gaming", None)
check("a look can be taken off a mode", modelook.get("Gaming") is None)

store.put("mon_looks", {"A": {"Late film": {"brightness": 20}, "Gaming": {"brightness": 90}}, "B": {"Old": "junk"},
                        monitors.PROFILE_GROUP: {"Desk profile": {}}})
check("the user's own looks can be picked", modelook.names() == ["Gaming", "Night", "Reading", "Late film"], modelook.names())

# the engine's hook runs off the loop's thread, and a failing hook does not stop the others
got = []
lanes.MODE_HOOKS[:] = [lambda o, n: 1 / 0, lambda o, n: got.append((o, n))]
lanes.mode_changed("Gaming", None)
for _ in range(50):
    if got:
        break
    time.sleep(0.02)
check("mode hooks run, even after one fails", got == [("Gaming", None)] and lanes.ON_MODE[0] is None, got)
got.clear()
lanes.mode_changed(None, "Coding", wait=True)
check("as Lanes stops the hook is waited for", got == [(None, "Coding")] and lanes.ON_MODE[0] == "Coding")

# the Api
lanes.MODE_HOOKS.clear()
spec = importlib.util.spec_from_loader("lanes_app", importlib.machinery.SourceFileLoader("lanes_app", str(SRC / "lanes_app.pyw")))
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)
api = app.Api()
from types import SimpleNamespace
from unittest.mock import patch, Mock
with patch.object(app.threading,"Thread") as thread, patch.object(lanes,"daemon", side_effect=lambda **kw: kw["startup"]()), patch.object(app.native_tray.RATE, "recover"), patch.object(lanes,"MODE_HOOKS",[]), \
        patch.object(app.temps,"start"), patch.object(app.fetch,"start"), patch.object(store,"get",return_value=None), \
        patch.object(app.proxies,"start",return_value=None), patch.object(app.torrents,"start"), patch.object(app.phone,"start"):
    api._daemon()
    api._daemon()
    app.native_tray.RATE.recover.assert_called_once()
    for target in (app.keep_index,app.keep_tidy):
        check("no duplicate "+target.__name__,sum(c.kwargs.get("target") == target for c in thread.call_args_list) <= 1)
def page_state():
    with patch.object(app.psutil, "virtual_memory", return_value=SimpleNamespace(percent=40, available=8 << 30, total=16 << 30)), \
         patch.object(app.psutil, "cpu_count", return_value=4), patch.object(app.hw, "cpu", return_value=0), \
         patch.object(app.hw, "gpu", return_value={}), patch.object(app.hw, "heat", return_value={}), \
         patch.object(app.hw, "vram_pressure", return_value={}), patch.object(app.tweaks, "admin_ready", return_value=False), \
         patch.object(app.tweaks, "can_admin", return_value=False), patch.object(app, "STARTUP_LNK", WORK / "stand-in.lnk"):
        return api.state()


with patch.object(lanes,"QUEUE",WORK/"queue"):
    lanes.QUEUE.mkdir(parents=True,exist_ok=True)
    (lanes.QUEUE/"broken.json").write_text('{"id":"broken"}')
    (lanes.QUEUE/"ok.json").write_text('{"id":"ok","created":1,"cmd":["app"],"kind":"app"}')
    try:
        check("only valid jobs reach the page", [j["id"] for j in page_state()["jobs"]] == ["ok"])
    except KeyError:
        check("only valid jobs reach the page",False)
with patch.object(app.finder,"roots",side_effect=[OSError("drive gone"),["example"]]), \
        patch.object(app.finder,"update") as update, patch.object(app,"in_game",return_value=False), \
        patch.object(app,"log_crash"), patch.object(app,"QUITTING",[False]), patch.object(app.time,"sleep") as sleep:
    def tick(seconds):
        app.QUITTING[0] = sleep.call_count >= 3
    sleep.side_effect = tick
    try:
        app.keep_index()
    except OSError:
        pass
    check("indexer survives a drive error",update.call_count == 1)

with patch.object(app,"CLEAN",dict(running=True)), patch.object(app.cleaner,"clean",return_value={}), \
        patch.object(app.tobin,"keep_list",return_value=[]), patch.object(app.store,"put",side_effect=OSError("disk full")), \
        patch.object(app,"log_crash"):
    try:
        app.clean_worker([])
    except OSError:
        pass
    check("cleanup unlocks after history write failure",not app.CLEAN["running"])

with patch.object(app.tweaks,"admin_old",return_value=False), patch.object(app.tweaks,"admin",return_value=dict(ok=False,t=1,why="busy")), \
        patch.object(app.time,"sleep",side_effect=AssertionError("unexpected wait")):
    try:
        result = app.admin_clean(["test"])
        check("rejected cleanup does not wait for a worker", bool(result["test"]["why"]))
    except AssertionError:
        check("rejected cleanup does not wait for a worker", False)
mode = next(iter(lanes.profiles()))
check("an unknown mode is refused", api.mode_look("No such mode", "Gaming") is False)
lanes.ON_MODE[0] = None
check("a mode gets its look", api.mode_look(mode, "Night") and modelook.get(mode) == "Night")
calls = []
lanes.mode_changed = lambda o, n, wait=False: calls.append((o, n))
lanes.ON_MODE[0] = mode
api.mode_look(mode, "Reading")
check("changing the look of the mode that is on puts it on now", calls == [(mode, mode)], calls)
check("the page sees each mode's look", any(m["look"] == "Reading" for m in page_state()["modes"]))
api._daemon.__func__  # the hook is added when the engine starts
check("the engine's hook is the look hook", "_look_hook" in (SRC / "lanes_app.pyw").read_text(encoding="utf-8"))

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
