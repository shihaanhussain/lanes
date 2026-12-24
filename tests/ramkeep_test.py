"""Freeing RAM when it runs low, with stand-in memory figures. No program's memory is touched.
Usage: py ramkeep_test.py <lanes dir> <work dir>"""
import os, sys
from pathlib import Path
from types import SimpleNamespace as NS

WORK = Path(sys.argv[2]) / "ramkeeptest"
os.environ["LANES_HOME"] = str(WORK / "home")
os.environ["LANES_DB"] = str(WORK / "home" / "lanes.db")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import lanes, ramkeep

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


real, trimmed = lanes.free_ram, []
left, gain = [50], [2.0]
ramkeep.psutil = NS(virtual_memory=lambda: NS(available=left[0], total=100))
lanes.free_ram = lambda keep=(): trimmed.append(1) or gain[0]
lanes.ACTIVE = None

check("off until turned on", ramkeep.settings() == {"on": False, "pct": 10, "skip": []})
left[0] = 3
check("off: low RAM changes nothing", ramkeep.tick(1000) is None and not trimmed)
check("odd limits are refused", ramkeep.save(True, 50) != "" and not ramkeep.settings()["on"])
check("turned on", ramkeep.save(True, 15) == "" and ramkeep.settings()["on"] and ramkeep.settings()["pct"] == 15)
left[0] = 15
check("at the limit it does nothing", ramkeep.tick(1000) is None and not trimmed)
left[0] = 8
lanes.ACTIVE = "Gaming"
check("never while a mode is on", ramkeep.tick(1000) is None and not trimmed)
lanes.ACTIVE = None
check("low RAM is freed and told", ramkeep.tick(1000) == "RAM was low (8% left). Lanes freed 2.0 GB." and len(trimmed) == 1)
check("then it rests ten minutes", ramkeep.tick(1599) is None and len(trimmed) == 1)
gain[0] = 0.1
check("little gained: nothing said", ramkeep.tick(1601) is None and len(trimmed) == 2)
check("and it rests an hour", ramkeep.tick(5200) is None and len(trimmed) == 2 and ramkeep.tick(5202) is None and len(trimmed) == 3)
check("apps to leave alone are kept", ramkeep.save(skip="Blender.exe, chrome, blender.exe") == "" and ramkeep.settings()["skip"] == ["blender.exe", "chrome.exe"] and ramkeep.settings()["on"])
check("paths aren't names", ramkeep.save(skip=r"C:\x\y.exe") != "" and len(ramkeep.settings()["skip"]) == 2)

# the real loop, on stand-in programs
seen = []
procs = [NS(pid=n, name=lambda x=x: x, memory_info=lambda: NS(rss=1 << 30)) for n, x in ((101, "Chrome.exe"), (102, "notes.exe"), (103, "kept.exe"), (104, "front.exe"), (105, "vgc.exe"))]
was = lanes.psutil, lanes.trim, lanes.front_pid, lanes.protected
lanes.psutil = NS(process_iter=lambda: procs, Error=was[0].Error)
lanes.trim, lanes.front_pid, lanes.protected = seen.append, lambda: 104, lambda p, *a: p.name() == "vgc.exe"
real(keep={103})
lanes.psutil, lanes.trim, lanes.front_pid, lanes.protected = was
check("only free apps are trimmed", seen == [102], seen)
check("the button says what came of it", ramkeep.free() == "Freed 0.1 GB of RAM.")
gain[0] = 0
check("and when there was nothing", "no RAM to spare" in ramkeep.free())
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
