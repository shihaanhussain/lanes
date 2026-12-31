"""Files on stand-in folders this test makes itself. Nothing goes to the real Recycle Bin and nothing is opened.
Usage: py filer_test.py <lanes dir> <work dir>"""
import ctypes, os, shutil, sys, time
from pathlib import Path
from unittest.mock import patch

WORK = Path(sys.argv[2]).resolve() / "filertest"
shutil.rmtree(WORK, ignore_errors=True)
os.environ["LANES_HOME"] = str(WORK / "home")
os.environ["LANES_DB"] = str(WORK / "home" / "lanes.db")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import cleaner, dupes, filer, finder, store, tobin

# the work folder may sit under AppData, which Lanes leaves alone: for this test only the real rules' trees move away
tobin.APP_TREES = ("AppData/Local/Programs", "AppData/Roaming/Microsoft", "AppData/Local/Microsoft")
real_refuse = tobin.refuse
tobin.refuse = lambda p, programs=False: "" if tobin.inside(tobin.norm(p), tobin.norm(D)) and not tobin.kept(p) else real_refuse(p, programs)
results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info != "" and not ok else ""))


def put(rel, data="x"):
    p = D / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data if isinstance(data, bytes) else data.encode())
    return p


def done(limit=30):
    end = time.time() + limit
    while filer.job()["running"] and time.time() < end:
        time.sleep(.02)
    return filer.job()


names = lambda p: [i["name"] for i in filer.look(p)["items"]]
D = WORK / "files"
D.mkdir(parents=True)
put("b10.txt"); put("b9.txt", "nine words here"); put("Zoo/inner.txt", "deep"); put("Zoo/more/deeper.txt", "deeper"); put("alpha/a.txt", "A" * 5000)
put("Riot Games/VALORANT/x.txt"); put("passwords.txt", "hunter2"); put(".env", "KEY"); put("run.exe", "MZ")
ctypes.windll.kernel32.SetFileAttributesW(str(put("hid.txt")), 2)

# looking
check("folders first, numbers in order, hidden and Riot left out", names(D) == ["alpha", "Zoo", ".env", "b9.txt", "b10.txt", "passwords.txt", "run.exe"], names(D))
check("odd places are refused", all(filer.look(p)["error"] for p in ("", "files", "\\\\server\\share", str(D) + "\\..\\x", str(D / "Riot Games"), str(D / "gone"))))
pl = filer.places()
check("the first column has folders, drives and tags", pl["home"] and any(d["path"][0].upper() == os.environ["SystemDrive"][0].upper() and d["total"] for d in pl["drives"]) and len(pl["tags"]) == 3)
check("find by name in a folder below", [i["name"] for i in filer.find(D, "deep")["items"]] == ["deeper.txt"] and filer.find(D, "")["items"] == [])
finder.add_root(str(D)); finder.build([str(D)], [], False)
hit = filer.find(D, "nine words")["items"]
check("find by the words inside, once Search has read them", [i["name"] for i in hit] == ["b9.txt"] and "\x02" in hit[0]["snippet"], hit)
check("and only in that folder", filer.find(D / "alpha", "nine")["items"] == [])

# preview
v = filer.preview(D / "b9.txt")
check("text shows in the preview", v["text"] == "nine words here" and v["size"] == 15 and not v["error"])
check("not from files that hold secrets", filer.preview(D / "passwords.txt")["text"] == "" and filer.preview(D / ".env")["text"] == "")
from PIL import Image
im = Image.new("RGB", (300, 200), (200, 30, 40)); ex = Image.Exif(); ex[0x0112] = 6
im.save(D / "pic.jpg", exif=ex)
v = filer.preview(D / "pic.jpg")
check("a picture has its size, turned the right way", (v["w"], v["h"]) == (200, 300), (v["w"], v["h"]))
check("and a small copy", v["picture"].startswith("data:image/webp") and filer.picture(D / "pic.jpg").startswith("data:"))
check("a damaged picture and a missing file are safe", filer.preview(put("bad.png", b"\x89PNGzz"))["error"] == "" and filer.preview(D / "none")["error"] and filer.picture(D / "none") == "")
check("a folder says how much is in it", filer.preview(D / "Zoo")["count"] == 2)

# opening
calls = []
os.startfile = lambda p: calls.append(p)
filer.show = lambda p: calls.append("show")
check("a program is shown, not run", filer.open_path(D / "run.exe") and calls == ["show"])
check("a document opens", filer.open_path(D / "b9.txt") == "" and calls[-1].endswith("b9.txt"))

# names
check("a new folder, once", filer.new_folder(D, "New one")["path"] and "already" in filer.new_folder(D, "New one")["error"])
check("bad names are refused", all(filer.rename(D / "b9.txt", n)["error"] for n in ("", "a/b", "..", "con", "com1.txt", "x.", "a:b", "a" * 300)))
check("a taken name is refused", "already" in filer.rename(D / "b9.txt", "b10.txt")["error"])
filer.tag([D / "b9.txt", D / "Zoo/inner.txt"], "Done", True)
r = filer.rename(D / "b9.txt", "nine.txt")
check("a rename works and the tag goes along", (D / "nine.txt").exists() and filer.preview(r["path"])["tags"] == ["Done"], r)
check("and can be undone", filer.undo() == "" and (D / "b9.txt").exists() and filer.preview(D / "b9.txt")["tags"] == ["Done"] and filer.undo())
check("only the capitals", filer.rename(D / "b9.txt", "B9.txt")["error"] == "" and "B9.txt" in os.listdir(D)); filer.rename(D / "B9.txt", "b9.txt")

# tags
check("everything with a tag", [i["name"] for i in filer.with_tag("Done")["items"]] == ["b9.txt", "inner.txt"])
check("a tag can be renamed", filer.tag_edit("Done", "Finished", "blue") == "" and filer.preview(D / "b9.txt")["tags"] == ["Finished"])
check("made, and not twice", filer.tag_edit("", "Tax", "amber") == "" and filer.tag_edit("", "tax", "amber") and filer.tag_edit("", "", "amber") and filer.tag_edit("", "z", "pink"))
check("and taken away, never the file", filer.tag_edit("Finished", "") == "" and filer.preview(D / "b9.txt")["tags"] == [] and (D / "b9.txt").exists())
check("an unknown tag can't be put on", filer.tag([D / "b9.txt"], "nope", True))

# copying
stream = str(D / "alpha/a.txt") + ":Zone.Identifier"
open(stream, "w").write("[ZoneTransfer]\nZoneId=3")
os.utime(D / "alpha/a.txt", (1e9, 1e9))
check("copy starts", filer.put([D / "alpha", D / "b10.txt"], D / "New one", False) == "")
j = done()
check("copies are whole, dates and the internet mark stay", (D / "New one/alpha/a.txt").read_text() == "A" * 5000 and (D / "New one/alpha/a.txt").stat().st_mtime == 1e9
      and "ZoneId=3" in open(str(D / "New one/alpha/a.txt") + ":Zone.Identifier").read() and (D / "alpha/a.txt").exists() and "Copied 2 items" in j["said"], j)
check("a taken name is counted first", filer.clashes([D / "alpha", D / "b9.txt"], D / "New one") == 1)
filer.put([D / "alpha", D / "b10.txt"], D / "New one", False); done()
check("both are kept, the second with a number", {"alpha (2)", "b10 (2).txt"} <= set(names(D / "New one")) and (D / "New one/b10.txt").read_text() == "x", names(D / "New one"))
filer.put([D / "b10.txt"], D / "New one", False, "skip"); j = done()
check("or it is skipped", "b10 (3).txt" not in names(D / "New one") and "1 left" in j["said"], j)
filer.put([D / "b10.txt"], D, False); done()
check("a copy in the same folder gets a number", (D / "b10 (2).txt").exists())
check("not into itself, nowhere odd", filer.put([D / "Zoo"], D / "Zoo/more", False) and filer.put([D / "Zoo"], D / "gone", False) and filer.put([D / "b9.txt"], os.environ["SystemRoot"], False)
      and filer.put([D / "b9.txt"], D / "Riot Games", False) and filer.put([D / "b9.txt"], os.path.expandvars(r"%ProgramFiles%"), False) and filer.put([os.environ["SystemDrive"] + "\\"], D, False))
check("system folders don't move", filer.put([os.environ["SystemRoot"] + "\\Fonts"], D, True) != "" and filer.rename(os.environ["SystemRoot"] + "\\Web", "Web2")["error"] != "")
import _winapi
_winapi.CreateJunction(str(D / "alpha"), str(D / "Zoo/link"))
filer.put([D / "Zoo"], D / "New one", False); j = done()
check("a link inside is left out and said", not os.path.lexists(D / "New one/Zoo/link") and "1 link left out" in j["said"], j)
check("a link itself is left", "link" in filer.put([D / "Zoo/link"], D / "New one", True))
os.rmdir(D / "Zoo/link")

# moving
filer.tag([D / "Zoo/inner.txt"], "Tax", True)
check("a move on one drive", filer.put([D / "Zoo", D / "b10.txt"], D / "alpha", True) == "" and "Moved 2" in done()["said"] and (D / "alpha/Zoo/more/deeper.txt").exists() and not (D / "Zoo").exists())
check("tags inside go along", [i["path"] for i in filer.with_tag("Tax")["items"]] == [str(D / "alpha/Zoo/inner.txt")])
check("the move is undone", filer.undo() == "" and (D / "Zoo/inner.txt").exists() and (D / "b10.txt").exists() and filer.with_tag("Tax")["items"][0]["path"] == str(D / "Zoo/inner.txt"))
check("already there", "already" in filer.put([D / "b10.txt"], D, True))
held = open(D / "b10.txt", "rb")
filer.put([D / "b10.txt"], D / "alpha", True); j = done(); held.close()
check("a file in use stays, and it's said", "using it" in j["error"] and (D / "b10.txt").exists(), j)
split, os.path.splitdrive = os.path.splitdrive, lambda p: ("Z:" if "alpha" in str(p) else "C:", str(p)[2:])  # as if alpha were another drive
filer.put([D / "Zoo", D / "b9.txt"], D / "alpha", True); j = done(); os.path.splitdrive = split
check("a move to another drive leaves nothing behind", not (D / "Zoo").exists() and not (D / "b9.txt").exists() and (D / "alpha/Zoo/more/deeper.txt").read_text() == "deeper" and j["files"] == 3, j)

# stopping
big = put("big.bin", b"\0" * (400 << 20))
filer.put([big], D / "New one", False)
filer.stop(); j = done()
check("stopping leaves nothing half-made", not (D / "New one/big.bin").exists() and big.exists() and "Stopped" in j["said"], j)
big.unlink()

# A drive can run out of room after the initial free-space check.
batch = [put(f"batch/{i}.txt") for i in range(7)]
real_one = filer._one
def interrupted(a, b, size, move):
    if Path(a).name == "0.txt":
        return real_one(a, b, size, move)
    raise ctypes.WinError(112 if Path(a).name == "4.txt" else 5)

with patch.object(filer, "_one", side_effect=interrupted):
    check("partial batch starts", filer.put(batch, D / "New one", False) == "")
    partial = done()
check("only finished selections count", partial["completed"] == 1 and partial["unattempted"] == 2
      and "Copied 1 item." in partial["said"] and "2 not started." in partial["said"], partial)
check("all failures available behind brief summary", [name for name, reason in partial["errors"]] ==
      ["1.txt", "2.txt", "3.txt", "4.txt"] and "4.txt" not in partial["error"] and "1 more" in partial["error"], partial)
(D / "empty").mkdir()
check("empty folder counts and previous errors clear", filer.put([D / "empty"], D / "New one", False) == ""
      and (empty := done())["completed"] == 1 and not empty["errors"] and "Copied 1 item." in empty["said"])

from contextlib import contextmanager
@contextmanager
def cancelled_scan(path):
    def entries():
        filer.stop()
        yield object()  # touching entry metadata after cancellation is a failure
    yield entries()

with patch.object(filer.os, "scandir", cancelled_scan), patch.dict(filer._JOB, stop=False):
    try:
        filer._tree(str(D / "batch"))
    except filer._Stopped:
        check("stop interrupts a flat directory scan", True)
    else:
        check("stop interrupts a flat directory scan", False)

# recycling
gone = []
dupes.to_recycle_bin = lambda p, ask=False: gone.append(p) or True
tobin.bin_refuses = lambda p, s: ""
r = filer.recycle([D / "b10.txt", os.environ["SystemRoot"], D / "Riot Games"])
check("the Recycle Bin gets what may go, and nothing else", r["done"] == 1 and len(r["errors"]) == 2 and gone == [str(D / "b10.txt")], r)
tobin.keep_add(str(D / "alpha"))
check("the keep list holds here too", filer.recycle([D / "alpha"])["done"] == 0 and filer.rename(D / "alpha", "beta")["error"])
# A single flat folder used to bypass the search deadline and the result cap.
for i in range(210):
    put(f"wide/match-{i}.txt")
with patch.object(finder, "search", side_effect=AssertionError("no index lookup after budget")):
    with patch.object(filer, "_row", wraps=filer._row) as make_row:
        batch = filer.find(D / "wide", "match")
        check("flat search stops after 200 rows", len(batch["items"]) == make_row.call_count == 200 and batch["more"])
    with patch.object(filer.time, "monotonic", side_effect=[0, 0, 0, filer.FIND_S + 1]):
        limited = filer.find(D / "wide", "match")
        check("flat search checks the deadline inside the folder", len(limited["items"]) == 1 and limited["more"])

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
