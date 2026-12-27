"""Folders with a leading dot, End right after a start, and boxes that leave when Lanes does.
Usage: py -B -X utf8 tests/engine_faults_test.py"""
import os, subprocess, sys, tempfile, time
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
WORK = Path(tempfile.mkdtemp()) / ".dotted"
HOME = WORK / "home"
WORK.mkdir(parents=True, exist_ok=True)
HOME.mkdir(parents=True, exist_ok=True)
os.environ["LANES_HOME"] = str(HOME)
os.environ["LANES_DB"] = str(HOME / "lanes.db")
sys.path.insert(0, str(SRC))

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info != "" and not ok else ""), flush=True)


import tidy, lanes, boxes, worker, psutil

dotted = WORK / "Other place"
dotted.mkdir(exist_ok=True)
tidy._system = lambda p: False
why = tidy.save_rule({"name": "Bills", "types": "pdf", "words": "bill", "to": str(dotted), "rename": "{year}-{month}-{day} {name}"})
check("a rule can send files to a folder under a dotted name", why == "", why)
check("a trailing dot is still refused", tidy.save_rule({"name": "Bad", "to": str(WORK / "no.")}) != "")
import junk
D = WORK / "Downloads"
D.mkdir(exist_ok=True)
junk.downloads = lambda: D
bill = D / "bill.PDF"
bill.write_bytes(b"bill")
tidy.FRESH_S = -1
planned = {i["name"]: i["folder"] for i in tidy.plan(str(D)).get("items", [])}
check("the plan keeps the dotted folder in the path", planned.get("bill.PDF") == str(dotted), planned)

child = subprocess.Popen([sys.executable, "-B", "-c", "import time; time.sleep(30)"], creationflags=0x08000000)
try:
    job = {"id": "noborn", "pid": child.pid}
    check("a job from before a restart, with no start time, is left alone", lanes.job_tree(job) == [])
    lanes._JOB_PROCS["noborn"] = child
    live = lanes.job_tree(job)
    check("End finds a job Lanes just started", bool(live) and live[0].pid == child.pid, live)
    del lanes._JOB_PROCS["noborn"]
    check("a reused number is left alone", lanes.job_tree(dict(job, born=1.0)) == [])
finally:
    child.kill()
    child.wait(5)

from types import SimpleNamespace
from unittest.mock import patch
niced, saves = [], []
many = {n: SimpleNamespace(pid=n, create_time=lambda: 5.0, nice=lambda *a, n=n: niced.append(n) if a else psutil.NORMAL_PRIORITY_CLASS) for n in range(900001, 900151)}
real_save = lanes.save
with patch.object(lanes.psutil, "Process", side_effect=lambda n: many[n]), patch.object(lanes, "protected", return_value=False), \
        patch.object(lanes, "save", side_effect=lambda *a: (saves.append(1), real_save(*a))):
    boosted = {}
    lanes.raise_priorities(list(many), boosted)
    lanes.raise_priorities(list(many), boosted)  # the next tick has nothing to do
check("150 programs are noted in one write, before any changes", len(saves) == 1 and len(niced) == len(boosted) == 150, (len(saves), len(niced)))
check("and all can be put back after a crash", len(lanes.load(lanes.STATE, {}).get("boosted", {})) == 150)

first = {"boxes": [{"id": "z", "kind": "clock", "title": "Clock", "pos": {}}]}
hung = 0
for i in range(4):
    p = boxes._spawn(first)
    time.sleep(0.2)  # Lanes can quit while the helper is still starting
    p.stdin.close()
    try:
        code = p.wait(30)  # stuck, not just slow
    except subprocess.TimeoutExpired:
        hung += 1
        try:
            worker.end(p)
        except Exception:
            pass
        code = "timeout"
    check(f"boxes quit when Lanes is gone during start ({i + 1})", code == 0, code)

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
