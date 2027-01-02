"""The safe app killer (All apps): what is listed, what is hidden, polite close, force close.
Usage: py apps_test.py <lanes dir> <work dir>

Every close request targets a private copy of Python started by a short-lived helper.
The helper exits so that the stand-in isn't part of Lanes' own process tree."""
import os, shutil, subprocess, sys, time, uuid
from pathlib import Path

os.environ.setdefault("LANES_HOME", str(Path(sys.argv[2]) / ("home-" + Path(__file__).stem)))
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import psutil
import lanes
psutil.Process().nice(psutil.NORMAL_PRIORITY_CLASS)  # stand-ins start at normal priority, whatever this shell runs at

RUN = uuid.uuid4().hex[:12]
WORK = Path(sys.argv[2]) / ("apptest-" + RUN)
NAME = f"apptest_{RUN}.exe"
children = []
results = []

WINDOW = """
import tkinter as tk
r = tk.Tk(); r.title("Lanes test window")
if {refuse}: r.protocol("WM_DELETE_WINDOW", lambda: None)  # like an app asking to save: it stays open
r.mainloop()
"""


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


def start(code, *, background=False):
    WORK.mkdir(parents=True, exist_ok=True)
    base = Path(sys.base_prefix)
    if not (WORK / NAME).exists():
        shutil.copy(base / "python.exe", WORK / NAME)
    for dll in list(base.glob("python3*.dll")) + list(base.glob("vcruntime140*.dll")):
        if not (WORK / dll.name).exists():
            shutil.copy(dll, WORK / dll.name)
    script = WORK / f"s{time.time_ns()}.py"
    script.write_text(code)
    helper = ("import subprocess as s, sys; "
              "print(s.Popen(sys.argv[1:], stdin=s.DEVNULL, stdout=s.DEVNULL, stderr=s.DEVNULL, "
              "creationflags=s.CREATE_NO_WINDOW).pid)")
    child = subprocess.run([sys.executable, "-B", "-c", helper, str(WORK / NAME), "-B", str(script)],
                           env={**os.environ, "PYTHONHOME": str(base)}, creationflags=subprocess.CREATE_NO_WINDOW,
                           stdout=subprocess.PIPE, check=True, timeout=15)
    process = psutil.Process(int(child.stdout))
    if Path(process.exe()) != WORK / NAME:
        raise RuntimeError("Unexpected stand-in executable")
    children.append(process)
    if background:
        return process
    # A busy desktop can take more than ten seconds to map Tk's window.
    # Never return a windowless PID to a visibility or close assertion.
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if not process.is_running():
            raise RuntimeError("Stand-in exited before its window was ready")
        if lanes._windows_by_pid().get(process.pid):
            return process
        time.sleep(0.1)
    raise TimeoutError("Stand-in window did not appear in 30 seconds")


def row(pid):
    entry = next((a for a in lanes.apps()["apps"] if pid in a["pids"]), None)
    if entry and (entry["key"] != NAME or not set(entry["pids"]) <= {p.pid for p in children if p.is_running()}):
        raise RuntimeError("Unexpected process in stand-in group")
    return entry


try:
    # what counts as safe
    win = os.environ.get("SystemRoot", r"C:\Windows")
    check("Windows' own programs are never safe", not lanes.safe_to_close("notepad.exe", win + r"\System32\notepad.exe")
          and not lanes.safe_to_close("explorer.exe", win + r"\explorer.exe"))
    for n in ("nvcontainer.exe", "MsMpEng.exe", "DefenderSessionHelper.exe", "vgc.exe", "RiotClientServices.exe",
              "EasyAntiCheat.exe", "msedgewebview2.exe", "RtkAudUService64.exe", "lghub_agent.exe", "claude.exe",
              "Lanes.exe", "ArmouryCrate.Service.exe"):
        check(f"{n} is never safe", not lanes.safe_to_close(n, r"C:\Program Files\Vendor\x\\" + n))
    check("an ordinary app is safe", lanes.safe_to_close("Spotify.exe", r"C:\Users\x\AppData\Roaming\Spotify\Spotify.exe"))
    check("a program Lanes can't read is never safe", not lanes.safe_to_close("mystery.exe", None))
    check("scripts are labelled by what they run",
          lanes._script(["python", "-m", "headroom.cli", "serve"]) == "headroom.cli"
          and lanes._script(["node", r"C:\x\server.mjs"]) == "server.mjs"
          and lanes._script(["uvx", "--from", "C:/src", "mcp-for-blender"]) == "mcp-for-blender")

    t = time.time(); listing = lanes.apps(); took = time.time() - t
    names = {a["name"].lower() for a in listing["apps"]}
    check("the list is quick", took < 3, f"{took:.1f} s")
    check("no Windows, driver, security or anti-cheat program is listed",
          not names & {"explorer.exe", "svchost.exe", "dwm.exe", "csrss.exe", "msmpeng.exe", "nvcontainer.exe",
                       "vgc.exe", "audiodg.exe", "msedgewebview2.exe", "lanes.exe"}, names)
    check("Riot, Valorant and Claude are only ever listed as polite-only windows",
          all(a["polite"] and a["kind"] == "window" for a in listing["apps"]
              if a["name"].lower().startswith(("riot", "valorant", "claude"))))
    check("hidden programs are counted", listing["hidden"] > 10, listing["hidden"])
    check("Lanes' own process is never listed", not any(os.getpid() in a["pids"] for a in listing["apps"]))

    # polite close: a window that closes when asked
    w = start(WINDOW.format(refuse=False))
    r = row(w.pid) if w else None
    check("a windowed stand-in is listed as a window", r and r["kind"] == "window", r)
    res = lanes.close_app(r["key"], r["pids"]) if r else {}
    check("Close asks its window first", res.get("asked", 0) >= 1 and res.get("ended") == 0, res)
    time.sleep(2)
    check("the app closed itself", w and not w.is_running())

    # an app that won't close (asking to save): polite close leaves it, force ends it
    s = start(WINDOW.format(refuse=True))
    r = row(s.pid) if s else None
    lanes.close_app(r["key"], r["pids"]) if r else None
    time.sleep(2)
    check("an app that wants to save stays open after Close", s and s.is_running())
    res = lanes.close_app(r["key"], r["pids"], force=True) if r else {}
    time.sleep(1)
    check("Force close ends it", res.get("ended") == 1 and not s.is_running(), res)

    # a background helper has no window: End ends it
    b = start("import time\nwhile True: time.sleep(1)", background=True)
    r = row(b.pid) if b else None
    check("a windowless stand-in is listed as background", r and r["kind"] == "background", r)
    # Simulate a stale executable name against our own helper, never Explorer.
    res = lanes.close_app("stale_" + NAME, [b.pid], force=True)
    check("a pid that changed hands is never closed", not res["asked"] and not res["ended"] and b.is_running(), res)
    res = lanes.close_app(r["key"], r["pids"]) if r else {}
    time.sleep(1)
    check("End ends a background helper", res.get("ended") == 1 and not b.is_running(), res)

    # polite-only apps (Valorant, Riot Client, Claude): listed by their windows, closed only like the X button
    check("Valorant, Riot Client and Claude are polite-only",
          {"valorant.exe", "valorant-win64-shipping.exe", "riotclientservices.exe", "claude.exe"} <= set(lanes.POLITE_ONLY))
    check("Vanguard is never polite-only, so never listed",
          not any(n.startswith(("vgc", "vgk", "vgtray", "vanguard")) for n in lanes.POLITE_ONLY))
    saved = lanes.POLITE_ONLY
    lanes.POLITE_ONLY = saved + (NAME,)  # the stand-in plays Valorant here
    try:
        bg = start("import time\nwhile True: time.sleep(1)", background=True)
        check("a polite-only app's windowless parts are not listed", bg and row(bg.pid) is None)
        st = start(WINDOW.format(refuse=True))
        r = row(st.pid) if st else None
        check("a polite-only window is listed as polite", r and r["polite"] and r["kind"] == "window", r)
        res = lanes.close_app(r["key"], r["pids"], force=True) if r else {}
        time.sleep(1.5)
        check("force on a polite-only app only asks, never ends it",
              res.get("ended") == 0 and res.get("asked", 0) >= 1 and st.is_running(), res)
        res = lanes.close_app(NAME, [bg.pid], force=True) if bg else {}
        check("a polite-only app with no window is never ended", not res["asked"] and not res["ended"] and bg.is_running(), res)
        ok = start(WINDOW.format(refuse=False))
        r = row(ok.pid) if ok else None
        lanes.close_app(r["key"], r["pids"]) if r else None
        time.sleep(2)
        check("a polite-only app that accepts the X closes", ok and not ok.is_running())
    finally:
        lanes.POLITE_ONLY = saved
finally:
    for p in children:
        try:
            if p.is_running() and Path(p.exe()) == WORK / NAME:
                p.kill()
                p.wait(5)
        except psutil.Error:
            pass
    time.sleep(0.5)
    shutil.rmtree(WORK, ignore_errors=True)

print(f"{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
