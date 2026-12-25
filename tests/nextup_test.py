"""The "do this next" facts, on a stand-in Downloads folder. Usage: py nextup_test.py <lanes dir> <work dir>"""
import os, shutil, sys, time
from pathlib import Path

WORK = Path(sys.argv[2]) / "nexttest"
shutil.rmtree(WORK, ignore_errors=True)
os.environ["LANES_HOME"] = str(WORK / "home")
os.environ["LANES_DB"] = str(WORK / "home" / "lanes.db")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import finder, nextup, store

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


D = WORK / "Downloads"
(D / "folder").mkdir(parents=True)
finder._known = lambda guid, name: str(D)
fresh = lambda: nextup._SEEN.update(at=0.0, n=0)
for i in range(59):
    (D / f"{i}.txt").touch()
check("a few files aren't worth a line", nextup.loose() == 0)
(D / "59.txt").touch()
check("counted once an hour at most", nextup.loose() == 0)
fresh()
check("a full folder is", nextup.loose() == 60)
store.put("tidy", {"mode": "auto"}); fresh()
check("not when Tidy does it by itself", nextup.loose() == 0)
check("nothing is sent away at first", nextup.later() == [])
nextup.not_now("loose")
check("a line can be sent away", nextup.later() == ["loose"])
store.put("next_later", {"loose": time.time() - 1, "disk": time.time() + 9, "x": "y"})
check("and comes back later", nextup.later() == ["disk"])
D.rename(WORK / "gone"); store.put("tidy", {"mode": "off"}); fresh()
check("no Downloads folder is fine", nextup.loose() == 0)
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
