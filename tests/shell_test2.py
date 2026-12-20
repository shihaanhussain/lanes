"""Tray, hotkeys, hide/show and quit for the web window (lanes_app.pyw), test LANES_HOME. Usage: py shell_test2.py <lanes dir> <work dir>"""
import ctypes, os, sys, threading, time, importlib.util
from pathlib import Path

LANES, WORK = Path(sys.argv[1]), Path(sys.argv[2])
os.environ["LANES_HOME"] = str(WORK / "shellhome2")
sys.path.insert(0, str(LANES))
import lanes
lanes.HOME.mkdir(parents=True, exist_ok=True)
lanes.save(lanes.PROFILES, lanes.DEFAULT_PROFILES)
spec = importlib.util.spec_from_file_location("lanes_app", LANES / "lanes_app.pyw")
app = importlib.util.module_from_spec(spec); spec.loader.exec_module(app)
app.update_thread = lambda: None
results = []
def check(name, ok):
    results.append(bool(ok)); print(("PASS " if ok else "FAIL ") + name, flush=True)
visible = lambda: ctypes.windll.user32.IsWindowVisible(app.API._window.native.Handle.ToInt32())

def drive():
    while app.API._window is None: time.sleep(0.2)
    w = app.API._window
    for _ in range(80):  # the page can take a while to come up when the PC is busy
        time.sleep(0.25)
        try:
            if w.evaluate_js("!!window.pywebview && document.querySelectorAll('#tiles .tile').length > 0"):
                break
        except Exception:
            pass
    time.sleep(1)
    check("tray icon up", len(app.TRAY) == 1)
    check("hotkeys all registered", not app.HOTKEYS_TAKEN)
    check("page loaded with api", w.evaluate_js("!!window.pywebview && document.querySelectorAll('#tiles .tile').length === 10"))
    check("Lanes engine running", app.API.running())
    steps = [(("hotkey", "G"), lambda: lanes.ACTIVE == "Gaming", "Ctrl+Alt+G arms Gaming"),
             (("hotkey", "G"), lambda: lanes.ACTIVE is None, "Ctrl+Alt+G again turns it off"),
             (("mode", "Code"), lambda: lanes.ACTIVE == "Code", "tray Mode > Code"),
             (("hotkey", "O"), lambda: lanes.ACTIVE is None, "Ctrl+Alt+O turns any mode off")]
    for act, ok, name in steps:
        app.ACTIONS.put(act); time.sleep(0.8); check(name, ok())
    time.sleep(1.2)  # one page refresh after the tray and hotkey steps, as a person clicking would see
    end = time.time() + 10  # click the tile until the button offers Music (the page may be mid-refresh)
    while "Music" not in (w.evaluate_js("document.querySelector('#activate').textContent") or "") and time.time() < end:
        w.evaluate_js("document.querySelector('.tile[data-name=\"Music\"]').click()"); time.sleep(0.5)
    w.evaluate_js("document.querySelector('#activate').click()")
    end = time.time() + 10  # Music frees RAM first: slow on a busy PC
    while lanes.ACTIVE != "Music" and time.time() < end:
        time.sleep(0.25)
    check("Activate button in the page arms Music", lanes.ACTIVE == "Music")
    end = time.time() + 20  # the button stays busy until Music has freed RAM
    while w.evaluate_js("document.querySelector('#activate').disabled") and time.time() < end:
        time.sleep(0.25)
    w.evaluate_js("document.querySelector('#activate').click()")
    end = time.time() + 10  # turning a mode off puts everything back first
    while lanes.ACTIVE is not None and time.time() < end:
        time.sleep(0.25)
    check("Deactivate in the page turns it off", lanes.ACTIVE is None)
    app.hide_window(); time.sleep(1)
    check("X/Esc hides to the tray", not visible())
    app.ACTIONS.put(("hotkey", "L")); time.sleep(1.5)
    check("Ctrl+Alt+L brings it back", visible())
    w.evaluate_js("document.querySelector('#tabs [data-v=settings]').click()"); time.sleep(1)
    check("settings tab shows version", w.evaluate_js("document.querySelector('#s-ver').textContent") == f"Version {app.VERSION}")
    check("no script errors", w.evaluate_js("(window.__e||[]).length") == 0)
    app.ACTIONS.put(("quit", None))

threading.Thread(target=drive, daemon=True).start()
app.main()
check("Quit closes window and stops Lanes", not app.API.running())
print(f"{sum(results)}/{len(results)} passed")
