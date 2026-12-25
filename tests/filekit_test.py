"""Rename many, zip, unzip, join, take pages, details, checksum and compare, on made-up files.
Usage: py filekit_test.py <lanes dir> <work dir>"""
import hashlib, os, shutil, sys, time, zipfile
from pathlib import Path

WORK = Path(sys.argv[2]).resolve() / "filekittest"
shutil.rmtree(WORK, ignore_errors=True)
os.environ["LANES_HOME"] = str(WORK / "home")
os.environ["LANES_DB"] = str(WORK / "home" / "lanes.db")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import tobin
tobin.APP_TREES = ("AppData/Local/Programs", "AppData/Roaming/Microsoft", "AppData/Local/Microsoft")
import filekit, filer
from PIL import Image
import pypdf

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info != "" and not ok else ""), flush=True)


def wait(why, limit=30):
    if why:
        return {"error": why, "said": ""}
    end = time.time() + limit
    while filer._JOB["running"] and time.time() < end:
        time.sleep(.01)
    return filer.job()


D = WORK / "in"
D.mkdir(parents=True)
for i, n in enumerate(("IMG_7.jpg", "IMG_8.jpg", "IMG_9.jpeg")):
    Image.new("RGB", (60 + i, 40), "teal").save(D / n)
ps = [str(D / n) for n in ("IMG_7.jpg", "IMG_8.jpg", "IMG_9.jpeg")]

# ---- rename many
plan = filekit.rename_plan(ps, "number", "Lisbon")
check("a new name with numbers", [r[1] for r in plan] == ["Lisbon 01.jpg", "Lisbon 02.jpg", "Lisbon 03.jpeg"], plan)
check("replace leaves the ending alone", [r[1] for r in filekit.rename_plan(ps, "replace", "img_", "a\\1")][0] == "a\\17.jpg" and filekit.rename_plan(ps, "replace", "jpg", "png")[0][1] == "IMG_7.jpg")
check("a name Windows can't have is told", filekit.rename_plan(ps, "replace", "img_", "a\\1")[0][2] != "")
(D / "Lisbon 02.jpg").write_text("mine")
r = filekit.rename_many(ps, "number", "Lisbon")
check("one taken name stops them all", r["done"] == 0 and "taken" in r["error"] and all(Path(p).exists() for p in ps), r)
(D / "Lisbon 02.jpg").unlink()
check("two with one name are refused", any("Two" in r[2] for r in filekit.rename_plan([str(D / "IMG_7.jpg"), str(D / "IMG_8.jpg")], "replace", "7", "8") + filekit.rename_plan([str(D / "IMG_7.jpg")] * 2, "add", "x")))
filer.tag([ps[0]], "To do", True)
r = filekit.rename_many(ps, "number", "Lisbon")
check("they are renamed and the tag goes along", r == {"done": 3, "error": ""} and (D / "Lisbon 03.jpeg").exists() and filer.with_tag("To do")["items"][0]["name"] == "Lisbon 01.jpg", r)
check("undo puts every old name back", filer.undo() == "" and all(Path(p).exists() for p in ps))

# ---- zip and unzip
(D / "Trip" / "sub").mkdir(parents=True)
(D / "Trip" / "empty").mkdir()
(D / "Trip" / "sub" / "caf\u00e9.txt").write_text("hello " * 1000, encoding="utf-8")
(D / "Trip" / "a.bin").write_bytes(os.urandom(3_000_000))
j = wait(filekit.zip_up([str(D / "Trip")]))
check("a folder becomes a ZIP", (D / "Trip.zip").exists() and "Trip.zip is ready" in j["said"], j)
with zipfile.ZipFile(D / "Trip.zip") as z:
    check("with everything in it, also the empty folder", z.testzip() is None and {"Trip/a.bin", "Trip/sub/caf\u00e9.txt", "Trip/empty/"} <= set(z.namelist()), z.namelist())
check("a look inside without unzipping", "2 files inside" in filekit.peek(str(D / "Trip.zip")) and "Trip/a.bin" in filekit.peek(str(D / "Trip.zip")))
j = wait(filekit.zip_up([ps[0], str(D / "Trip")]))
check("several things take the folder's name", (D / "IMG_7.zip").exists() or (D / "in.zip").exists(), j)
with open(str(D / "Trip.zip") + ":Zone.Identifier", "w") as f:
    f.write("[ZoneTransfer]\nZoneId=3\n")
j = wait(filekit.unzip(str(D / "Trip.zip")))
out = D / "Trip (2)"
check("it is unzipped into a new folder, over nothing", (out / "Trip" / "a.bin").read_bytes() == (D / "Trip" / "a.bin").read_bytes() and (out / "Trip" / "empty").is_dir(), j)
check("files from the internet keep that mark", "ZoneId=3" in open(str(out / "Trip" / "a.bin") + ":Zone.Identifier").read())
with zipfile.ZipFile(D / "bad.zip", "w") as z:
    for n in ("../escaped.txt", "C:/escaped.txt", "/abs/ok.txt", "con.txt", "fine.txt", "fine.txt:stream"):
        z.writestr(n, "x")
    link = zipfile.ZipInfo("link")
    link.external_attr = 0o120777 << 16
    z.writestr(link, "C:\\Windows")
j = wait(filekit.unzip(str(D / "bad.zip")))
got = sorted(p.relative_to(D / "bad").as_posix() for p in (D / "bad").rglob("*") if p.is_file())
check("nothing gets out of its folder", got == ["abs/ok.txt", "fine.txt"] and not list(WORK.rglob("escaped.txt")) and "5 left out" in j["said"], (got, j))
raw = bytearray((D / "Trip.zip").read_bytes())
raw[200:400] = b"\0" * 200
(D / "torn.zip").write_bytes(raw)
j = wait(filekit.unzip(str(D / "torn.zip")))
check("a damaged ZIP leaves nothing behind", j["error"] and not (D / "torn").exists(), j)
(D / "no.zip").write_text("not a zip")
check("something else says so", "ZIP" in wait(filekit.unzip(str(D / "no.zip")))["error"] and filekit.peek(str(D / "no.zip")) == "")
filekit.zip_up([str(D / "Trip")])
filer.stop()

end = time.time() + 10
while filer._JOB["running"] and time.time() < end:
    time.sleep(.01)
check("Stop leaves nothing half-made", not [p for p in D.iterdir() if "lanes-part" in p.name], filer.job())

# ---- PDF
for n in (1, 2):
    w = pypdf.PdfWriter()
    for i in range(3):
        w.add_blank_page(width=100 * n + i, height=200)
    w.write(str(D / f"doc{n}.pdf"))
wides = lambda p: [round(float(x.mediabox.width)) for x in pypdf.PdfReader(str(p)).pages]
j = wait(filekit.join([str(D / "doc2.pdf"), ps[0], str(D / "doc1.pdf")]))
check("PDFs and pictures join in order", len(wides(D / "Joined.pdf")) == 7 and wides(D / "Joined.pdf")[:3] == [200, 201, 202] and wides(D / "Joined.pdf")[4:] == [100, 101, 102], (j, wides(D / "Joined.pdf")))
check("one file can't be joined", filekit.join([ps[0]]) != "" and filekit.join([ps[0], str(D / "Trip.zip")]) != "")
j = wait(filekit.take(str(D / "doc1.pdf"), "3, 1-2"))
check("pages come out in the order typed", wides(D / "doc1 pages.pdf") == [102, 100, 101], j)
j = wait(filekit.take(str(D / "doc1.pdf"), "", True))
check("or each on its own", sorted(p.name for p in (D / "doc1 pages").iterdir()) == ["Page 01.pdf", "Page 02.pdf", "Page 03.pdf"], j)
check("wrong pages are told", "3 pages" in filekit.take(str(D / "doc1.pdf"), "2-9") and "Type pages" in filekit.take(str(D / "doc1.pdf"), "two"))

# ---- what it is
shutil.copy(ps[0], D / "sneaky.txt")
(D / "setup.pdf").write_bytes(b"MZ" + b"\0" * 200)
(D / "notes.txt").write_text("just words")
d = {n: filekit.details(str(D / n)) for n in ("IMG_7.jpg", "sneaky.txt", "setup.pdf", "notes.txt", "Trip.zip", "Trip", "doc1.pdf")}
check("a wrong name is caught", d["sneaky.txt"]["odd"] and d["setup.pdf"]["odd"] and "program" in d["setup.pdf"]["really"], d)
check("right names are left alone", not any(d[n]["odd"] for n in ("IMG_7.jpg", "notes.txt", "Trip.zip", "Trip", "doc1.pdf")), d)
check("the checksum is right", filekit.checksum(ps[0]) == hashlib.sha256(Path(ps[0]).read_bytes()).hexdigest())
shutil.copy(ps[0], D / "twin.jpg")
check("two files are compared", "exactly the same" in filekit.same(ps[0], str(D / "twin.jpg")) and "different" in filekit.same(ps[0], ps[1]))
real = filer._allowed
filer._allowed = lambda p: "Lanes leaves that alone." if "twin" in str(p) else real(p)
check("files Lanes leaves alone stay alone", all("alone" in str(x) for x in (filekit.zip_up([str(D / "twin.jpg")]), filekit.same(ps[0], str(D / "twin.jpg")), filekit.details(str(D / "twin.jpg")), filekit.rename_plan([str(D / "twin.jpg")], "add", "x"))))
filer._allowed = real
print(f"{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
