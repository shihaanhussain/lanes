"""Task Manager features of All apps: logos, End task tree, Windows' own programs listed but locked.
Usage: py taskman_test.py <lanes dir> <work dir>

Everything ended here is a stand-in this test starts itself (copies of Python under test names, and the cmd and
ping they start). No real app on the PC is ended."""
import json, os, shutil, subprocess, sys, time
from pathlib import Path

os.environ.setdefault("LANES_HOME", str(Path(sys.argv[2]) / ("home-" + Path(__file__).stem)))
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import psutil
import lanes
psutil.Process().nice(psutil.NORMAL_PRIORITY_CLASS)  # stand-ins start at normal priority, whatever this shell runs at

WORK = Path(sys.argv[2]) / "tmtest"
NAME, KEEP = "standin_tmtest.exe", "rawaccel_tmtest.exe"  # KEEP: a name the protected list covers
results = []
SLEEP = "import time\nwhile True: time.sleep(1)"
PARENT = r"""
import json, subprocess, sys, time
here, out = sys.argv[1], sys.argv[2]
NW = 0x08000000
kid = subprocess.Popen([here + r"\standin_tmtest.exe", here + r"\kid.py", here], creationflags=NW)
keep = subprocess.Popen([here + r"\rawaccel_tmtest.exe", here + r"\sleep.py"], creationflags=NW)
json.dump({"kid": kid.pid, "keep": keep.pid}, open(out, "w"))
while True: time.sleep(1)
"""
KID = r"""
import json, subprocess, sys, time
p = subprocess.Popen(["cmd", "/c", "ping -t 127.0.0.1 >nul"], creationflags=0x08000000)
json.dump({"cmd": p.pid}, open(sys.argv[1] + r"\kid.json", "w"))
while True: time.sleep(1)
"""


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


def named(n):
    out = []
    for p in psutil.process_iter():
        try:
            if p.name().lower() == n:
                out.append(p)
        except psutil.Error:
            pass
    return out


def start(script, *args):
    seen = {p.pid for p in named(NAME)}
    subprocess.run(["cmd", "/c", "start", "", "/b", str(WORK / NAME), str(WORK / script), *map(str, args)],
                   env={**os.environ, "PYTHONHOME": sys.base_prefix}, creationflags=subprocess.CREATE_NO_WINDOW)
    end = time.time() + 10
    while time.time() < end:
        new = [p for p in named(NAME) if p.pid not in seen]
        if new:
            return min(new, key=lambda p: p.create_time())
        time.sleep(0.2)


def alive(pid):
    return psutil.pid_exists(pid) and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE


started = []
try:
    if WORK.exists():
        shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True, exist_ok=True)
    base = Path(sys.base_prefix)
    for n in (NAME, KEEP):
        shutil.copy(base / "python.exe", WORK / n)
    for dll in list(base.glob("python3*.dll")) + list(base.glob("vcruntime140*.dll")):
        shutil.copy(dll, WORK / dll.name)
    (WORK / "sleep.py").write_text(SLEEP)
    (WORK / "parent.py").write_text(PARENT)
    (WORK / "kid.py").write_text(KID)

    # ---- the list
    lone = start("sleep.py")
    started.append(lone.pid)
    listing = lanes.apps()
    sysn = {s["name"].lower() for s in listing["system"]}
    check("Windows' own programs are listed", {"svchost.exe", "csrss.exe"} <= sysn, len(sysn))
    check("they are marked as Windows", next(s for s in listing["system"] if s["name"].lower() == "svchost.exe")["why"] == "windows")
    check("locked rows carry nothing to act on", all("pids" not in s and "key" not in s for s in listing["system"]))
    check("anti-cheat and Riot are in neither list", not any(
        r["name"].lower().startswith(lanes.ANTICHEAT) for r in listing["system"]) and not any(
        r["name"].lower().startswith(("vgc", "vgk", "vgtray", "vgm")) for r in listing["apps"]))
    check("closable apps are not among the locked", NAME not in sysn and any(lone.pid in a["pids"] for a in listing["apps"]))
    check("the old 'hidden' count still works", listing["hidden"] > 10)
    sv = next(p for p in psutil.process_iter() if p.name().lower() == "svchost.exe")
    check("a Windows program can't be ended through the tree call", lanes._live("svchost.exe", [sv.pid]) == [] and
          lanes.app_tree("svchost.exe", [sv.pid])["n"] == 0)
    for k in lanes.POLITE_ONLY:
        if lanes._live(k, [os.getpid()]) != [] or lanes.end_tree(k, [1, 2, 3])["ended"] != 0:
            check("Valorant, Riot Client and Claude are never ended", False, k)
            break
    else:
        check("Valorant, Riot Client and Claude are never ended", True)

    # ---- logos
    mine = next(a for a in listing["apps"] if lone.pid in a["pids"])
    got = lanes.app_icons([mine["ico"]])
    png = got.get(mine["ico"], "")
    check("a listed app has a logo", bool(mine["ico"]) and png.startswith("data:image/png;base64,") and len(png) > 300, len(png))
    import base64, io
    from PIL import Image
    im = Image.open(io.BytesIO(base64.b64decode(png.split(",", 1)[1])))
    lo, hi = im.getchannel("A").getextrema()
    check("the logo is a real picture with see-through edges", im.size[0] >= 16 and hi == 255 and lo == 0, (im.size, lo, hi))
    check("Windows programs get logos too", any(s["ico"] for s in listing["system"]))
    check("the page can't ask for a file's logo by path", lanes.app_icons([r"C:\Windows\explorer.exe", "nope", None]) == {})
    lanes._IMG[999999] = ("VALORANT.exe", r"\device\harddiskvolume3\riot games\valorant\valorant.exe")
    lanes._IMG[999998] = ("helper.exe", r"\device\harddiskvolume3\riot games\x\helper.exe")
    lanes._RIOT[1] = frozenset(lanes._RIOT[1] | {999998})
    check("Riot's files are never read for a logo", lanes._ico(999999, "VALORANT.exe") == "" and lanes._ico(999998, "helper.exe") == "")
    del lanes._IMG[999999], lanes._IMG[999998]
    check("device paths become drive paths", lanes._dos_path(lanes._image_path(os.getpid())).lower() ==
          os.path.normcase(psutil.Process().exe()), lanes._dos_path(lanes._image_path(os.getpid())))
    hog = lanes.hogs(0.3)
    check("Busy now rows carry a logo id", all("ico" in r for r in hog))

    # ---- End task tree
    out = WORK / "parent.json"
    parent = start("parent.py", WORK, out)
    end = time.time() + 15
    while time.time() < end and not ((WORK / "kid.json").exists() and out.exists()):
        time.sleep(0.2)
    time.sleep(1.5)  # ping has started under cmd
    ids = {**json.loads(out.read_text()), **json.loads((WORK / "kid.json").read_text())}
    ping = [c.pid for c in psutil.Process(ids["cmd"]).children() if c.name().lower() == "ping.exe"]
    started += [parent.pid, ids["kid"], ids["keep"], ids["cmd"], *ping]
    check("stand-in family is running", all(alive(p) for p in started) and len(ping) == 1, started)

    t = lanes.app_tree(NAME, [parent.pid])
    low = [n.lower() for n in t["ends"]]
    check("the question names what would end", t["n"] == 1 and NAME in low and "cmd.exe" in low and "ping.exe" in low, t)
    check("and what would be left running", [n.lower() for n in t["kept"]] == [KEEP], t)
    check("asking ends nothing", all(alive(p) for p in started))
    check("another program's number is not accepted", lanes.end_tree("notepad.exe", [parent.pid])["ended"] == 0 and alive(parent.pid))

    res = lanes.end_tree(NAME, [parent.pid])
    time.sleep(1)
    gone = [parent.pid, ids["kid"], ids["cmd"], *ping]
    check("the program and everything it started are ended", not any(alive(p) for p in gone), [p for p in gone if alive(p)])
    check("the count is right", res["ended"] >= 3, res)
    check("a protected program it started is left running, and named", alive(ids["keep"]) and [n.lower() for n in res["kept"]] == [KEEP], res)
    check("an unrelated copy of the same program keeps running", alive(lone.pid))

    # ---- End task leaves children alone (Task Manager's End task)
    p2 = start("parent.py", WORK, WORK / "p2.json")
    end = time.time() + 15
    while time.time() < end and not (WORK / "p2.json").exists():
        time.sleep(0.2)
    time.sleep(1)
    ids2 = json.loads((WORK / "p2.json").read_text())
    started += [p2.pid, ids2["kid"], ids2["keep"]]
    res = lanes.close_app(NAME, [p2.pid], force=True)
    time.sleep(0.8)
    check("End task ends only that process", res["ended"] == 1 and not alive(p2.pid) and alive(ids2["kid"]), res)
    snap = lanes._snapshot(True)
    check("a reused parent number adopts no children", lanes._descendants([p2.pid], snap) == [])
finally:
    for n in (NAME, KEEP):
        for p in named(n):
            try:
                if p.exe().lower().startswith(str(WORK).lower()):
                    for c in p.children(recursive=True):
                        c.kill()
                    p.kill()
            except psutil.Error:
                pass
    for pid in started:
        try:
            p = psutil.Process(pid)
            if p.name().lower() in (NAME, KEEP, "cmd.exe", "ping.exe") and p.create_time() > time.time() - 600:
                p.kill()
        except psutil.Error:
            pass
    time.sleep(0.5)
    shutil.rmtree(WORK, ignore_errors=True)

print(f"{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
