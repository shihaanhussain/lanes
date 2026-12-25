"""Documents in Convert through real Microsoft Office, where the PC has it. Files are made up; only copies are opened.
Usage: py office_test.py <lanes dir> <work dir>"""
import csv, hashlib, os, shutil, sys, time, zipfile
from pathlib import Path

WORK = Path(sys.argv[2]).resolve() / "officetest"
shutil.rmtree(WORK, ignore_errors=True)
os.environ["LANES_HOME"] = str(WORK / "home")
os.environ["LANES_DB"] = str(WORK / "home" / "lanes.db")
ROOT = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(ROOT))
import tobin
tobin.APP_TREES = ("AppData/Local/Programs", "AppData/Roaming/Microsoft", "AppData/Local/Microsoft")
import convert, papers, psutil

results = []
NAMES = {"winword.exe", "excel.exe", "powerpnt.exe"}
running = lambda: {p.pid for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() in NAMES}


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info != "" and not ok else ""), flush=True)


def go(path, to, limit=60):
    convert.remove()
    convert.add([str(path)])
    r = convert.state()["rows"][0]
    convert.set_to(r["id"], to)
    why = convert.start()
    end = time.time() + limit
    while convert._S["running"] and time.time() < end:
        time.sleep(.05)
    return {**convert.state()["rows"][0], "why": why}


def begins(r):
    return Path(r["out"]).read_bytes()[:8] if r["out"] else b""


have, D, open_before = papers.have(), WORK / "in", running()
D.mkdir(parents=True)
if have["Word"]:
    shutil.copy(ROOT / "tests/samples/old.doc", D / "letter.doc")
    with open(str(D / "letter.doc") + ":Zone.Identifier", "w") as f:  # as if it had been downloaded
        f.write("[ZoneTransfer]\nZoneId=3\n")
    mark = hashlib.sha256((D / "letter.doc").read_bytes()).hexdigest()
    words = papers.words(D / "letter.doc", "doc", convert._S).split()[0]
    r = go(D / "letter.doc", "PDF")
    check("Word to PDF", begins(r).startswith(b"%PDF") and words in papers.words(Path(r["out"]), "pdf", convert._S), r)
    r = go(D / "letter.doc", "DOCX")
    check("old Word to new Word", begins(r).startswith(b"PK") and words in papers.words(Path(r["out"]), "docx", convert._S), r)
    back = go(Path(go(D / "letter.doc", "PDF")["out"]), "DOCX")
    check("and that PDF back to Word", back["state"] == "done", back)
    r = go(Path(back["out"]), "RTF")
    check("Word can open the document Lanes made from a PDF", begins(r).startswith(b"{\\rtf"), r)
    check("the original is unchanged", hashlib.sha256((D / "letter.doc").read_bytes()).hexdigest() == mark)
if have["Excel"]:
    with open(D / "sums.csv", "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([["Name", "Sum"], ["Tea", 3], ["Cake", 4]])
    r = go(D / "sums.csv", "XLSX")
    check("a list becomes a spreadsheet", begins(r).startswith(b"PK"), r)
    if r["out"]:
        b = go(Path(r["out"]), "PDF")
        check("a spreadsheet becomes a PDF", begins(b).startswith(b"%PDF") and "Cake" in papers.words(Path(b["out"]), "pdf", convert._S), b)
if have["PowerPoint"] and (ROOT / "tests/samples/old.ppt").is_file():
    shutil.copy(ROOT / "tests/samples/old.ppt", D / "talk.ppt")
    r = go(D / "talk.ppt", "PDF")
    check("slides become a PDF", begins(r).startswith(b"%PDF"), r)
    r = go(D / "talk.ppt", "PPTX")
    check("old slides become new ones", begins(r).startswith(b"PK"), r)
if any(have[a] for a in ("Word", "Excel", "PowerPoint")):
    end = time.time() + 8
    while running() - open_before and time.time() < end:
        time.sleep(.3)
    check("no Office program is left running", not running() - open_before, running() - open_before)
else:
    print("SKIP this PC has no Office")
check("nothing half-made is left", not [p.name for p in WORK.rglob("*lanes-part*")])
print(f"{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
