"""End-to-end test of Lanes' profile loop with stand-in programs. Usage: py e2e.py <lanes dir> <work dir> [child]
Uses its own LANES_HOME, so the real ~/.lanes is never touched. Do Not Disturb really flips on and back off."""
import json, os, shutil, subprocess, sys, threading, time
from pathlib import Path

LANES, WORK = Path(sys.argv[1]), Path(sys.argv[2])
H = WORK / "home"
os.environ["LANES_HOME"] = str(H)  # before importing lanes: every path, and the watcher, use the test folder
sys.path.insert(0, str(LANES))
import lanes, psutil, tweaks

lanes.TICK = 0.5
psutil.Process().nice(psutil.NORMAL_PRIORITY_CLASS)  # stand-ins start at normal priority, whatever this shell runs at
lanes.CALM_PCT = 2  # one busy core on this PC is ~4% of the whole CPU
GAME, HEAVY = WORK / "lanesfakegame.exe", WORK / "lanesfakeheavy.exe"
AUTO = WORK / "Steam" / "steamapps" / "common" / "Some Title" / "sometitle.exe"
AUTO.parent.mkdir(parents=True, exist_ok=True)
shutil.copy(r"C:\Windows\System32\PING.EXE", AUTO)
PROFS = {"Baseline": {"trigger": [], "pause": [], "boost": [], "auto_games": True},  # marks the file as migrated
         "TestGame": {"trigger": [GAME.name], "pause": [HEAVY.name], "boost": [], "reserve_gb": 6,
                      "pause_heavy_jobs": True, "free_ram": True, "dnd": True, "calm_cpu": True, "power": True},
         "TestCode": {"trigger": [], "pause": [], "boost": [HEAVY.name], "reserve_gb": 0, "pause_heavy_jobs": False,
                      "free_ram": True}}

if len(sys.argv) > 3:  # child: run the daemon with TestGame armed until killed
    lanes.ACTIVE = "TestGame"
    lanes.daemon()
    sys.exit()

results = []
def check(name, ok):
    results.append(ok); print(("PASS " if ok else "FAIL ") + name, flush=True)

def wait_for(cond, secs=8):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.25)
    return False

def working(secs=1.0):  # "working" = not suspended
    time.sleep(secs); return psutil.Process(heavy.pid).status() != psutil.STATUS_STOPPED

def state():
    return lanes.load(lanes.STATE, {})

def start_game():
    return subprocess.Popen([str(GAME), "-t", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000)

dnd_before = tweaks.dnd_get()
shutil.rmtree(H, ignore_errors=True); H.mkdir(parents=True)
lanes.save(lanes.PROFILES, PROFS)
for exe in (GAME, HEAVY):
    shutil.copy(r"C:\Windows\System32\PING.EXE", exe)
heavy = subprocess.Popen([str(HEAVY), "-t", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000)
# the CPU hog: a renamed Python busy loop started through `cmd /c start`, so it is a stand-alone program like a
# real app (Lanes never calms its own children) and its unique name keeps the user's real apps out of the checks
HOGX = H.parent / "e2e_hog" / "lanes_e2ehog.exe"
HOGX.parent.mkdir(parents=True, exist_ok=True)
_base = Path(sys.base_prefix)
if not HOGX.exists():
    shutil.copy(_base / "python.exe", HOGX)
for _dll in list(_base.glob("python3*.dll")) + list(_base.glob("vcruntime140*.dll")):
    if not (HOGX.parent / _dll.name).exists():
        shutil.copy(_dll, HOGX.parent / _dll.name)
subprocess.run(["cmd", "/c", "start", "", "/b", str(HOGX), "-c", "while True: pass"],
               env={**os.environ, "PYTHONHOME": str(_base)}, creationflags=0x08000000)
time.sleep(1)
hog = next(p for p in psutil.process_iter() if p.name().lower() == HOGX.name)
game = None
try:
    time.sleep(1.5)
    # 1. armed, game not running: nothing happens (a launcher open is not a match)
    lanes.ACTIVE, lanes.ONE_MATCH = "TestGame", True
    t = threading.Thread(target=lanes.daemon, daemon=True); t.start()
    time.sleep(2)
    check("armed but no game: profile stays off", state().get("profile") is None)
    check("armed but no game: heavy app keeps working", working())
    # 2. game starts
    game = start_game()
    check("game starts: profile turns on", wait_for(lambda: state().get("profile") == "TestGame", 15))
    check("game starts: heavy app paused", wait_for(lambda: heavy.pid in state().get("paused", [])))
    check("game starts: heavy app really frozen", not working())
    check("game itself never paused", game.pid not in state().get("paused", []))
    check("game starts: Do Not Disturb on", wait_for(lambda: tweaks.dnd_get() == 2))
    check("game starts: CPU hog lowered to below normal",
          wait_for(lambda: psutil.Process(hog.pid).nice() == psutil.BELOW_NORMAL_PRIORITY_CLASS, 10))
    check("game itself never calmed", psutil.Process(game.pid).nice() == psutil.NORMAL_PRIORITY_CLASS)
    check("before/after lists the paused app with its RAM",
          wait_for(lambda: any(r["name"] == HEAVY.name and "now_gb" in r
                               for r in ((state().get("session") or {}).get("paused") or {}).values())))
    check("before/after lists the calmed hog",
          wait_for(lambda: HOGX.name in ((state().get("session") or {}).get("calmed") or {}).values()))
    # 3. a bad edit to profiles.json mid-game must not stop Lanes
    bad = json.loads(json.dumps(PROFS)); bad["TestGame"]["reserve_gb"] = "oops"
    lanes.save(lanes.PROFILES, bad); time.sleep(2)
    check("typo in profiles.json: Lanes keeps running", t.is_alive())
    lanes.save(lanes.PROFILES, PROFS)
    # 4. game closes: everything back
    game.kill(); game.wait(); game = None
    check("game closes: profile turns off", wait_for(lambda: state().get("profile") is None))
    check("game closes: heavy app working again", working())
    check("game closes: Do Not Disturb back as it was", wait_for(lambda: tweaks.dnd_get() == dnd_before))
    check("game closes: CPU hog back to normal", psutil.Process(hog.pid).nice() == psutil.NORMAL_PRIORITY_CLASS)
    check("game closes: Activate switches itself off", lanes.ACTIVE is None)
    last = state().get("last") or {}
    check("session report: times, peaks and the resumed app",
          last.get("profile") == "TestGame" and last.get("end", 0) > last.get("start", 1)
          and last.get("peak", {}).get("cpu", 0) > 0 and last.get("peak", {}).get("ram_gb", 0) > 0
          and any(r["name"] == HEAVY.name for r in last.get("paused", {}).values()) and state().get("session") is None)
    import store; check("session report remembered in lanes.db", any(r.get("profile") == last.get("profile") for r in store.sessions()) and (H / "lanes.db").exists())
    # 5. a work mode: heavy app boosted, then restored
    lanes.ACTIVE = "TestCode"
    check("work mode: app raised to above normal",
          wait_for(lambda: psutil.Process(heavy.pid).nice() == psutil.ABOVE_NORMAL_PRIORITY_CLASS))
    check("work mode: app not paused", working())
    lanes.ACTIVE = None
    check("work mode off: priority back to normal",
          wait_for(lambda: psutil.Process(heavy.pid).nice() == psutil.NORMAL_PRIORITY_CLASS))
    # 6. Quit mid-game puts everything back
    lanes.ACTIVE = "TestGame"
    game = start_game()
    wait_for(lambda: heavy.pid in state().get("paused", []))
    lanes.STOP.set(); t.join(10)
    check("Quit mid-game: heavy app resumes", working())
    check("Quit mid-game: Do Not Disturb back", tweaks.dnd_get() == dnd_before)
    # 7. Lanes force-killed mid-game (Task Manager): the watcher cleans up, no reopen needed
    child = subprocess.Popen([sys.executable, __file__, str(LANES), str(WORK), "child"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    check("second Lanes: game mode on again", wait_for(lambda: heavy.pid in state().get("paused", []), 15)
          and wait_for(lambda: tweaks.dnd_get() == 2))
    child.kill(); child.wait()
    check("force-killed: watcher un-freezes the app", wait_for(lambda: working(0.3), 10))
    check("force-killed: watcher puts Do Not Disturb back", wait_for(lambda: tweaks.dnd_get() == dnd_before, 10))
    check("force-killed: watcher puts the hog's priority back",
          wait_for(lambda: psutil.Process(hog.pid).nice() == psutil.NORMAL_PRIORITY_CLASS, 10))
    # 8. auto-detect: a game not on any list, found by its Steam folder once it's in front
    lanes.GAME_MIN_GB, real_fg = 0, lanes.foreground_pid
    profs = dict(PROFS, TestAuto={"trigger": [], "auto_games": True, "pause": [HEAVY.name], "boost": []})
    lanes.save(lanes.PROFILES, profs)
    tool = AUTO.parent / "wallpaper64.exe"
    shutil.copy(r"C:\Windows\System32\PING.EXE", tool)
    lanes.ACTIVE, lanes.ONE_MATCH = "TestAuto", True
    t = threading.Thread(target=lanes.daemon, daemon=True); t.start()
    time.sleep(2)
    check("auto-detect armed, no game: stays off", state().get("profile") is None)
    tp = subprocess.Popen([str(tool), "-t", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000)
    lanes.foreground_pid = lambda: tp.pid
    time.sleep(2)
    check("auto-detect: tool in a game folder is not a game", state().get("profile") is None)
    ag = subprocess.Popen([str(AUTO), "-t", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000)
    lanes.foreground_pid = lambda: ag.pid
    check("auto-detect: unlisted Steam game turns Gaming on", wait_for(lambda: state().get("profile") == "TestAuto"))
    check("auto-detect: names the game in the report",
          (state().get("session") or {}).get("game") == AUTO.name)
    lanes.foreground_pid = real_fg  # alt-tab away: still a game while it runs
    time.sleep(1.5)
    check("auto-detect: alt-tab keeps it on", state().get("profile") == "TestAuto")
    check("auto-detect: the game is never paused", ag.pid not in state().get("paused", []))
    ag.kill(); ag.wait(); tp.kill(); tp.wait()
    check("auto-detect: game closed, mode off", wait_for(lambda: state().get("profile") is None))
    lanes.STOP.set(); t.join(10)
finally:
    for p in (game, heavy, hog):
        if p:
            try:
                psutil.Process(p.pid).resume()
            except psutil.Error:
                pass
            try:
                p.kill()
            except psutil.Error:
                pass
    if tweaks.dnd_get() != dnd_before:
        tweaks.dnd_set(dnd_before)
print(f"{sum(results)}/{len(results)} passed")
