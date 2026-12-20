"""PC tab: temperature history, network use per app, Windows events in plain words, installed apps, duplicate files.
Stand-ins only: a scratch Lanes home, made-up readings and events, and a folder of test files this test creates.
Windows is only read (its data-usage records, event log and installed-apps list). Nothing is uninstalled, and the
Recycle Bin step is replaced so no test file lands in the real Recycle Bin.
Usage: py pctab_test.py <lanes dir> <work dir>"""
import os, shutil, sys, time
from pathlib import Path

WORK = Path(sys.argv[2]) / "pctab"
shutil.rmtree(WORK, ignore_errors=True)
os.environ["LANES_HOME"] = str(WORK / "home")
SRC = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(SRC))
import store, temps, netuse, events, installed, dupes

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


store.HOME.mkdir(parents=True, exist_ok=True)

# ---- temperatures ----
check("the history lives in the Lanes home", temps.FILE.parent == store.HOME)
now = time.time()
temps._STATE["loaded"] = True
temps._PTS.clear()
temps.add([now - 8 * 86400, 10, 50, 10, 100, None])  # older than 7 days: dropped once newer readings come
for i in range(600):
    t = now - (600 - i) * 60
    temps.add([round(t), 20, 85 if i in (100, 101, 102) else 60, 40, 70 if i < 30 else 100, None])
check("readings older than 7 days are dropped", all(p[0] >= now - temps.KEEP - 60 for p in temps._PTS))
h = temps.history(24, now=now, max_points=100)
check("the graph is averaged down", 0 < len(h["points"]) <= 100, len(h["points"]))
check("the peak is the hottest reading", h["peak_gpu"] and h["peak_gpu"][0] == 85)
check("minutes at the hot line are counted", h["hot_min"] == 3, h["hot_min"])
check("minutes Windows held the CPU back are counted", h["held_min"] == 30, h["held_min"])
check("a sensor the PC doesn't have is marked missing", h["has"]["zone"] is False and h["has"]["gpu"] is True)
h1 = temps.history(1, now=now)
check("one hour shows one hour", h1["span"] <= 3600 and len(h1["points"]) >= 55)
temps.save()
temps._PTS.clear(); temps._STATE["loaded"] = False
check("the history comes back after a restart", len(temps.history(24, now=now)["points"]) > 0)
p = temps.sample()
check("a real reading has a time and CPU load", isinstance(p[0], int) and 0 <= p[1] <= 100)

# ---- network use ----
dos = lambda d: d.replace("\\device\\harddiskvolume3\\", "C:\\")
rows = [{"id": "\\device\\harddiskvolume3\\program files\\app\\app.exe", "name": "", "down": 100, "up": 5},
        {"id": "\\device\\harddiskvolume3\\program files\\app\\app.exe", "name": "", "down": 50, "up": 5},
        {"id": "\\device\\harddiskvolume3\\riot games\\riot client\\riotclientservices.exe", "name": "", "down": 999, "up": 1},
        {"id": "\\device\\harddiskvolume3\\program files\\riot vanguard\\vgc.exe", "name": "", "down": 999, "up": 1},
        {"id": "\\device\\harddiskvolume3\\games\\x\\easyanticheat.exe", "name": "", "down": 999, "up": 1},
        {"id": "Microsoft.WindowsStore_8wekyb3d8bbwe", "name": "Microsoft Store", "down": 500, "up": 0},
        {"id": "", "name": "", "down": 1, "up": 1}]
t = netuse.tidy(rows, dos)
names = [r["name"] for r in t]
check("one row per program, its numbers added up", any(r["path"] == "C:\\program files\\app\\app.exe" and r["down"] == 150 and r["up"] == 10 for r in t))
check("Riot, Vanguard and anti-cheat aren't listed", not any("riot" in r["key"] or "vgc" in r["key"] or "easyanticheat" in r["key"] for r in t), names)
check("Store apps keep their name", "Microsoft Store" in names)
check("the biggest user comes first", t[0]["name"] == "Microsoft Store")
lt = time.localtime(netuse._start_of("today"))
check("today starts at midnight", (lt.tm_hour, lt.tm_min) == (0, 0))
real = netuse.usage("today")
check("Windows' records are read, or a plain reason is given", ("error" in real) or isinstance(real["apps"], list))
check("no Riot program in the real list", not any("riot" in (a["path"] + a["key"]).lower() or a["key"].lower().startswith("vg") for a in real.get("apps", [])))

# ---- events ----
T = 1_800_000_000
evs = [{"p": "Microsoft-Windows-Kernel-Power", "i": 41, "l": 1, "t": T, "m": "x", "d": []},
       {"p": "EventLog", "i": 6008, "l": 2, "t": T + 60, "m": "x", "d": []},
       {"p": "EventLog", "i": 6008, "l": 2, "t": T - 86400, "m": "x", "d": []},
       {"p": "Application Error", "i": 1000, "l": 2, "t": T, "m": "Faulting application name: game.exe", "d": ["game.exe", "1.0"]},
       {"p": "Application Error", "i": 1000, "l": 2, "t": T + 5, "m": "", "d": ["game.exe", "1.0"]},
       {"p": "Application Error", "i": 1000, "l": 2, "t": T + 9, "m": "", "d": ["other.exe", "1.0"]},
       {"p": "Service Control Manager", "i": 7031, "l": 2, "t": T, "m": "", "d": ["Microsoft Defender Antivirus Service"]},
       {"p": "Microsoft-Windows-DistributedCOM", "i": 10016, "l": 3, "t": T, "m": "", "d": []},
       {"p": "Application Error", "i": 1000, "l": 2, "t": T, "m": "", "d": ["vgc.exe"]},
       {"p": "vgk", "i": 1, "l": 2, "t": T, "m": "", "d": []},
       {"p": "SomeVendor", "i": 77, "l": 2, "t": T, "m": "First sentence. Second sentence.", "d": []}]
gs = events.group(evs)
by = {g["key"]: g for g in gs}
check("one unexpected shutdown is counted once", by["power"]["n"] == 2, by["power"]["n"])
check("each program's crashes are grouped by name", by["crash:game.exe"]["n"] == 2 and by["crash:game.exe"]["title"] == "game.exe crashed")
check("a different program is its own group", "crash:other.exe" in by)
check("a stopped service is named", by["svc_crash:microsoft defender antivirus service"]["title"].startswith("Microsoft Defender"))
check("Windows' permission notes are harmless", by["dcom"]["sev"] == events.HARMLESS)
check("nothing about Vanguard is listed", not any("vg" in g["key"] for g in gs) and "crash:vgc.exe" not in by)
check("an unknown event still gets its first sentence", by["other:somevendor:77"]["what"] == "First sentence.")
check("serious ones come first", gs[0]["sev"] == events.SERIOUS and gs[-1]["sev"] == events.HARMLESS)
rr = events.report("24h")
check("the real event log is read, or a plain reason is given", "error" in rr or isinstance(rr["groups"], list))

# ---- installed apps ----
check("Riot Client is Riot's", installed.is_riot("Riot Client", "Riot Games, Inc"))
check("VALORANT is Riot's", installed.is_riot("VALORANT", ""))
check("Patriot isn't Riot", not installed.is_riot("Patriot Viper RGB", "Patriot Memory"))
check("Vanguard is never listed", installed.hidden("Riot Vanguard", "Riot Games"))
check("anti-cheat is never listed", installed.hidden("EasyAntiCheat", "Epic Games"))
check("a quoted uninstaller with options", installed._split('"C:\\Program Files\\X Y\\un.exe" /S') == ("C:\\Program Files\\X Y\\un.exe", "/S"))
check("an unquoted path with spaces", installed._split("C:\\Program Files\\X\\un.exe /x") == ("C:\\Program Files\\X\\un.exe", "/x"))
check("MsiExec", installed._split("MsiExec.exe /X{1234}") == ("MsiExec.exe", "/X{1234}"))
lst = installed.listing()
check("this PC's apps are listed", len(lst["apps"]) > 0)
check("no Vanguard in the real list", not any("vanguard" in a["name"].lower() for a in lst["apps"]))
check("Riot's apps have nothing to press", all(not a["can_uninstall"] and not a["folder"] for a in lst["apps"] if a["riot"]))
real_read = installed.read_entries
installed.read_entries = lambda: [{"id": "HKCU|riot", "name": "Riot Client", "publisher": "Riot Games, Inc", "version": "",
                                   "date": "", "est": 0, "folder": "", "icon_raw": "", "uninstall": "x.exe", "noremove": False, "user": True}]
check("Lanes refuses to run Riot's uninstaller", "Riot" in installed.uninstall("HKCU|riot"))
check("an app Windows no longer lists", "any more" in installed.uninstall("HKCU|gone"))
installed.read_entries = real_read

# ---- duplicate files ----
D = WORK / "files"
(D / "a").mkdir(parents=True); (D / "b" / "c").mkdir(parents=True); (D / "Riot Games").mkdir()
big = os.urandom(3 << 20)
for f in (D / "a" / "one.bin", D / "b" / "two.bin", D / "b" / "c" / "three.bin", D / "Riot Games" / "four.bin"):
    f.write_bytes(big)
(D / "a" / "same_size.bin").write_bytes(os.urandom(3 << 20))           # same size, other content
(D / "a" / "head_same.bin").write_bytes(big[:-1] + bytes([big[-1] ^ 1]))  # same start, other end
(D / "a" / "small1.txt").write_bytes(b"tiny"); (D / "b" / "small2.txt").write_bytes(b"tiny")  # under the minimum
os.link(D / "a" / "one.bin", D / "a" / "one_link.bin")                    # a second name, not a copy
try:
    dupes.start(D / "Riot Games")
    check("a Riot folder is refused", False)
except ValueError:
    check("a Riot folder is refused", True)
dupes.start(D, 1 << 20)
for _ in range(200):
    if not dupes.status()["running"]:
        break
    time.sleep(0.1)
res = dupes.result()
paths = sorted(os.path.basename(f["path"]) for g in res["groups"] for f in g["files"])
check("the three real copies are found", len(res["groups"]) == 1 and len(res["groups"][0]["files"]) == 3, paths)
check("the file in Riot's folder isn't read", "four.bin" not in paths)
check("same size or same start isn't enough", "same_size.bin" not in paths and "head_same.bin" not in paths)
check("small files under the minimum aren't compared", "small1.txt" not in paths)
check("a hard link isn't a copy", not ("one.bin" in paths and "one_link.bin" in paths))
check("extra space is counted", dupes.status()["extra"] == 2 * (3 << 20))
moved = []
dupes.to_recycle_bin = lambda p: (moved.append(p), os.remove(p))[0] is None or True
g = res["groups"][0]["files"]
check("a file outside the search is refused", "last search" in dupes.recycle(str(D / "a" / "same_size.bin")))
(Path(g[0]["path"])).write_bytes(os.urandom(3 << 20))
check("a copy that changed since the search is left", "changed" in dupes.recycle(g[0]["path"]))
check("one copy goes to the Recycle Bin", dupes.recycle(g[1]["path"]) == "" and moved == [g[1]["path"]])
check("the last matching copy always stays", dupes.recycle(g[2]["path"]) != "" and len(moved) == 1)
r2 = dupes.result()
check("the moved copy shows as moved", r2["groups"] and sum(f["gone"] for f in r2["groups"][0]["files"]) == 1)
os.remove(g[0]["path"])
check("a set with one copy left drops off the list", dupes.result()["groups"] == [])

print(f"{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
