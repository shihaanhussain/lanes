"""Screenshot the Lanes window during and after a stand-in game. Usage: py uishot.py <lanes dir> <work dir> [--dark]"""
import shutil, subprocess, sys, time
from importlib.machinery import SourceFileLoader
from pathlib import Path

LANES, WORK = Path(sys.argv[1]), Path(sys.argv[2])
DARK = "--dark" in sys.argv
import os
os.environ["LANES_HOME"] = str(WORK / "uihome")
sys.path.insert(0, str(LANES))
import lanes
from PIL import ImageGrab

H = WORK / "uihome"
shutil.rmtree(H, ignore_errors=True); H.mkdir(parents=True)
lanes.HOME, lanes.QUEUE, lanes.STATE, lanes.STATS = H, H / "queue", H / "state.json", H / "stats.json"
lanes.PROFILES, lanes.MOUSE, lanes.VIBRANCE = H / "profiles.json", H / "mouse", H / "vib.json"
lanes.MOUSE_RESTORE = lanes.MOUSE / "_restore.json"
lanes.TICK = 0.5
GAME, HEAVY = WORK / "lanesfakegame.exe", WORK / "lanesfakeheavy.exe"
lanes.save(lanes.PROFILES, {**lanes.DEFAULT_PROFILES,
           "Gaming": {**lanes.DEFAULT_PROFILES["Gaming"], "trigger": [GAME.name], "pause": [HEAVY.name],
                      "auto_games": False}})
import json as _j
_runs = [("Gaming", 600, 212, 141, 98), ("Gaming", 900, 208, 137, 95), ("Baseline", 720, 203, 118, 71),
         ("Gaming", 200, 160, 110, 80)]
with open(H / "sessions.jsonl", "w") as _f:
    for i, (m, secs, avg, l1, l01) in enumerate(_runs):
        g = "valorant-win64-shipping.exe" if i < 3 else "cs2.exe"
        _f.write(_j.dumps({"profile": m, "start": 0, "end": secs, "fps": {"game": g, "frames": int(secs * avg),
                 "seconds": secs, "avg_fps": avg, "low1": l1, "low01": l01}}) + "\n")
lanes.save(lanes.VIBRANCE, {"enabled": False, "windows": 44, "apps": {"valorant-win64-shipping.exe": 63}})
ui = SourceFileLoader("lanes_ui", str(LANES / "lanes_ui.pyw")).load_module()
ui.P = ui.DARK if DARK else ui.LIGHT
ctypes_ = __import__("ctypes"); ctypes_.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Lanes.Test")
import tkinter as tk
import ctypes
ctypes.windll.shcore.SetProcessDpiAwareness(1)

heavy = subprocess.Popen([str(HEAVY), "-t", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000)
game = None
root = tk.Tk()
app = ui.App(root)
nb = lambda: root.winfo_children()[0].winfo_children()[-1]  # looked up fresh: the theme switch rebuilds it
tag = "dark" if DARK else "light"

def shot(name):
    root.update(); root.lift(); root.attributes("-topmost", True); root.update(); time.sleep(0.4)
    x, y = root.winfo_rootx(), root.winfo_rooty()
    ImageGrab.grab((x, y, x + root.winfo_width(), y + root.winfo_height()), all_screens=True).save(WORK / f"{tag}_{name}.png")

def step(i=0):
    global game
    if i == 0:
        lanes.ACTIVE = "Gaming"
        game = subprocess.Popen([str(GAME), "-t", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000)
        return root.after(11000, step, 1)
    if i == 1:
        shot("during")
        game.kill()
        return root.after(4000, step, 2)
    if i == 2:
        shot("after")
        for k, n in enumerate(("accel", "vibrance", "smooth")):
            nb().select(k + 1); shot(n)
        nb().select(0); app.switch_theme()
        return root.after(5000, step, 3)
    if i == 3:
        shot("switched")
        lanes.STOP.set(); app.thread.join(5)
        root.destroy()

root.after(1500, step)
try:
    root.mainloop()
finally:
    for p in (game, heavy):
        if p:
            p.kill()
