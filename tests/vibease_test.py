"""Vibrance: games only or the desktop too, and one-click adding. Stand-ins only; no screen level is changed.
Usage: py vibease_test.py <lanes dir> <work dir>"""
import importlib.machinery, importlib.util, os, shutil, sys
from pathlib import Path

WORK = Path(sys.argv[2]) / "vibease"
shutil.rmtree(WORK, ignore_errors=True)
os.environ["LANES_HOME"] = str(WORK / "home")
SRC = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(SRC))
import lanes, store

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


lanes.HOME.mkdir(parents=True, exist_ok=True)
lanes.save(lanes.VIBRANCE, {"enabled": True, "windows": 20, "apps": {"cs2.exe": 50}})
cfg = lanes.vib_cfg()
check("an older setup keeps its desktop level", cfg["desktop"] == "custom")
check("my level: the desktop gets it", lanes.vib_target(cfg, "notepad.exe", None, None, False)[0] == 20)
cfg["desktop"] = "normal"
check("normal colours: the desktop is the driver's normal", lanes.vib_target(cfg, "notepad.exe", None, None, False)[0] == 0)
check("normal colours: a game still gets its level", lanes.vib_target(cfg, "cs2.exe", None, None, True)[0] == 50)
lanes.save(lanes.VIBRANCE, {**cfg, "desktop": "bogus"})
check("an odd value falls back to my level", lanes.vib_cfg()["desktop"] == "custom")

spec = importlib.util.spec_from_loader("lanes_app", importlib.machinery.SourceFileLoader("lanes_app", str(SRC / "lanes_app.pyw")))
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)
api = app.Api()
check("the page can choose games only", api.vib_opts(desktop="normal")["desktop_mode"] == "normal")
check("and the desktop too", api.vib_opts(desktop="custom")["desktop_mode"] == "custom")
check("other choices are ignored", api.vib_opts(desktop="rm -rf")["desktop_mode"] == "custom")

# one-click list: played games first, then open programs; nothing already listed, no anti-cheat, no Riot
store.sessions = lambda: [{"game": "eldenring.exe"}, {"fps": {"game": "cs2.exe"}}, {"game": "vgc.exe"}, {"game": "riotclientservices.exe"}]
api.vib_running = lambda: ["eldenring.exe", "spotify.exe", "obs64.exe"]
s = api.vib_suggest()
check("games played with Lanes come first", s["played"][:1] == ["eldenring.exe"], s)
check("a game already listed isn't offered", "cs2.exe" not in s["played"] + s["running"], s)
check("Vanguard and Riot are never offered", not any(n.startswith(("vgc", "riot")) for n in s["played"] + s["running"]), s)
check("open programs follow, without repeats", s["running"] == ["spotify.exe", "obs64.exe"], s)
check("the long built-in game list isn't dumped in", len(s["played"]) <= 2, s)
v = api.vib_edit(app="eldenring.exe", pct=100)
check("one click adds the game at 100%", any(a["app"] == "eldenring.exe" and a["pct"] == 100 for a in v["apps"]), v["apps"])
check("then it's no longer offered", "eldenring.exe" not in api.vib_suggest()["played"])

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
