"""Tray icon, hotkeys, hide/show and quit, in a real window with a test LANES_HOME. Usage: py shell_test.py <lanes dir> <work dir>"""
import os, sys, time
from importlib.machinery import SourceFileLoader
from pathlib import Path

LANES, WORK = Path(sys.argv[1]), Path(sys.argv[2])
os.environ["LANES_HOME"] = str(WORK / "shellhome")
sys.path.insert(0, str(LANES))
import lanes, tkinter as tk
lanes.HOME.mkdir(parents=True, exist_ok=True)
lanes.save(lanes.PROFILES, lanes.DEFAULT_PROFILES)
ui = SourceFileLoader("lanes_ui", str(LANES / "lanes_ui.pyw")).load_module()
ui.P = ui.LIGHT
import threading
results = []
def check(name, ok):
    results.append(ok); print(("PASS " if ok else "FAIL ") + name, flush=True)

root = tk.Tk()
app = ui.App(root)
threading.Thread(target=ui.hotkey_thread, daemon=True).start()
threading.Thread(target=ui.tray_thread, daemon=True).start()
ui.pump(root)
steps = []
def later(ms, fn):
    steps.append((ms, fn))

def run(i=0):
    if i < len(steps):
        ms, fn = steps[i]
        root.after(ms, lambda: (fn(), run(i + 1)))
later(2500, lambda: check("tray icon up", len(ui.TRAY) == 1))
later(0, lambda: check("hotkeys all registered", "In use" not in app.free_msg.cget("text")))
later(0, lambda: ui.ACTIONS.put(("hotkey", "G")))
later(600, lambda: check("Ctrl+Alt+G arms Gaming", lanes.ACTIVE == "Gaming"))
later(0, lambda: ui.ACTIONS.put(("hotkey", "G")))
later(600, lambda: check("Ctrl+Alt+G again turns it off", lanes.ACTIVE is None))
later(0, lambda: ui.ACTIONS.put(("mode", "Code")))
later(600, lambda: check("tray Mode > Code", lanes.ACTIVE == "Code"))
later(0, lambda: ui.ACTIONS.put(("hotkey", "O")))
later(600, lambda: check("Ctrl+Alt+O turns any mode off", lanes.ACTIVE is None))
later(0, app.hide)
later(600, lambda: check("X hides to the tray", root.state() == "withdrawn"))
later(0, lambda: ui.ACTIONS.put(("hotkey", "L")))
later(600, lambda: check("Ctrl+Alt+L brings it back", root.state() == "normal"))
later(0, lambda: ui.ACTIONS.put(("quit", None)))
run()
root.mainloop()
check("Quit closes window and Lanes", not app.running())
print(f"{sum(results)}/{len(results)} passed")
