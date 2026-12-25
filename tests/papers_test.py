"""Documents in Convert, for what works on every PC: no Office needed. Everything is made up here.
Usage: py papers_test.py <lanes dir> <work dir>"""
import hashlib, os, shutil, sys, time, zipfile
from pathlib import Path

WORK = Path(sys.argv[2]).resolve() / "paperstest"
shutil.rmtree(WORK, ignore_errors=True)
os.environ["LANES_HOME"] = str(WORK / "home")
os.environ["LANES_DB"] = str(WORK / "home" / "lanes.db")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import tobin
tobin.APP_TREES = ("AppData/Local/Programs", "AppData/Roaming/Microsoft", "AppData/Local/Microsoft")
import convert, papers
from PIL import Image, ImageDraw, ImageFont

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info != "" and not ok else ""), flush=True)


def go(path, to, limit=60):
    convert.remove()
    said = convert.add([str(path)])
    rows = convert.state()["rows"]
    if not rows:
        return {"state": "refused", "error": said}
    convert.set_to(rows[0]["id"], to)
    if why := convert.start():
        return {"state": "refused", "error": why}
    end = time.time() + limit
    while convert._S["running"] and time.time() < end:
        time.sleep(.03)
    return convert.state()["rows"][0]


D = WORK / "in"
D.mkdir(parents=True)


def pdf(path, pages, extra=""):
    """A small PDF by hand: pages of (x, y, size, font, text)."""
    objs = ["<</Type/Catalog/Pages 2 0 R>>", "", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica-Bold>>"]
    kids = []
    for lines in pages:
        body = "BT " + " ".join(f"/{f} {s} Tf 1 0 0 1 {x} {y} Tm ({t}) Tj" for x, y, s, f, t in lines) + " ET"
        objs.append(f"<</Length {len(body)}>>stream\n{body}\nendstream")
        objs.append(f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents {len(objs)} 0 R/Resources<</Font<</F1 3 0 R/F2 4 0 R>>>>>>")
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<</Type/Pages/Count {len(kids)}/Kids[{' '.join(kids)}]>>"
    out, at = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += f"{i} 0 obj{o}endobj\n"
    path.write_bytes((out + f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{a:010d} 00000 n \n" for a in at) + f"trailer<</Size {len(objs) + 1}/Root 1 0 R>>\nstartxref\n{len(out)}\n%%EOF").encode("latin-1"))


long1, long2 = "The harbour opens at seven and the first boat leaves soon after, so be there with", "your ticket and a warm coat."
pdf(D / "guide.pdf", [[(72, 720, 24, "F2", "Harbour guide"), (72, 680, 11, "F1", long1), (72, 666, 11, "F1", long2), (72, 630, 11, "F1", "1. Buy a ticket"), (72, 616, 11, "F1", "2. Find the pier")], [(72, 720, 11, "F1", "Second page words")]])
pdf(D / "one.pdf", [[(72, 700, 14, "F1", "Only page")]])
with zipfile.ZipFile(D / "note.docx", "w") as z:
    z.writestr("word/document.xml", '<w:document xmlns:w="x"><w:body><w:p><w:r><w:t>First line</w:t></w:r></w:p><w:p><w:r><w:t>Tea &amp; caf\u00e9</w:t></w:r><w:r><w:t> together</w:t></w:r></w:p></w:body></w:document>')
with zipfile.ZipFile(D / "note.odt", "w") as z:
    z.writestr("content.xml", "<office:text><text:h>Title</text:h><text:p>One<text:line-break/>two</text:p></office:text>")
with zipfile.ZipFile(D / "book.epub", "w") as z:
    z.writestr("OEBPS/ch2.xhtml", "<html><body><p>Chapter two</p></body></html>")
    z.writestr("OEBPS/ch10.xhtml", "<html><body><p>Chapter ten</p></body></html>")
(D / "plain.txt").write_text("Caf\u00e9 list\n<b>not bold</b>\n" + "word " * 400, encoding="utf-8")
(D / "page.html").write_text("<h1>Big title</h1><p>Some <b>words</b></p><script>document.body.textContent='script ran'</script><img src='http://127.0.0.1:9/x.png'>", encoding="utf-8")
(D / "broken.pdf").write_bytes(b"%PDF-1.4 nothing here")
before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in D.iterdir()}

# ---- a PDF as a Word document
r = go(D / "guide.pdf", "DOCX")
check("a PDF becomes a Word document on its own", r["state"] == "done", r)
z = zipfile.ZipFile(r["out"])
xml = z.read("word/document.xml").decode()
from xml.dom.minidom import parseString
check("every part of it is sound XML", all(parseString(z.read(n)) for n in z.namelist() if n.endswith((".xml", ".rels"))))
paras = [papers._lines(p) for p in xml.split("</w:p>")]
check("lines of one paragraph are joined", f"{long1} {long2}" in paras, paras)
check("a numbered list stays a list", "1. Buy a ticket" in paras and "2. Find the pier" in paras, paras)
check("the heading keeps its size and is bold", '<w:b/><w:sz w:val="48"/></w:rPr><w:t xml:space="preserve">Harbour guide' in xml, xml[:900])
check("a new page starts where the PDF had one", xml.count('w:type="page"') == 1 and "Second page words" in xml)

# ---- pictures and scans
im = Image.new("RGB", (1240, 700), "white")
ImageDraw.Draw(im).text((80, 200), "Scanned receipt 42", fill="black", font=ImageFont.truetype("arial.ttf", 90))
im.save(D / "scan.pdf", resolution=150)
r = go(D / "scan.pdf", "DOCX")
z = zipfile.ZipFile(r["out"]) if r["state"] == "done" else None
got = z and z.read("word/document.xml").decode()
check("a scan becomes words, or its picture where Windows has no text reader", got and ("receipt" in got or "word/media/p1.jpeg" in z.namelist()), r)
r = go(D / "scan.pdf", "TXT")
check("a scan's words are read, or it is said that there are none", r["state"] == "done" and "receipt" in Path(r["out"]).read_text(encoding="utf-8") or "no words" in r["error"], r)
pic = Image.linear_gradient("L").resize((400, 300)).convert("RGB")
from pypdf import PdfReader, PdfWriter
pic.save(WORK / "pic.pdf", resolution=100)
w = PdfWriter()
page = w.add_page(PdfReader(str(D / "one.pdf")).pages[0])
page.merge_page(PdfReader(str(WORK / "pic.pdf")).pages[0])
w.write(str(D / "mixed.pdf"))
r = go(D / "mixed.pdf", "DOCX")
z = zipfile.ZipFile(r["out"]) if r["state"] == "done" else None
check("its pictures go along", z and "word/media/p1.jpeg" in z.namelist() and "Only page" in z.read("word/document.xml").decode(), r)

# ---- a PDF's pages as pictures
r = go(D / "guide.pdf", "JPG")
out = Path(r["out"]) if r["out"] else WORK
check("pages become pictures in a folder", r["state"] == "done" and sorted(p.name for p in out.iterdir()) == ["Page 01.jpg", "Page 02.jpg"], r)
with Image.open(out / "Page 01.jpg") as im:
    check("they are sharp enough to print", im.width == 2550 and im.convert("L").getextrema()[0] < 90, (im.size, im.convert("L").getextrema()))
r = go(D / "one.pdf", "PNG")
check("a single page is a single file", r["state"] == "done" and Path(r["out"]).name == "one.png" and Path(r["out"]).is_file(), r)

# ---- words
for name, want in (("guide.pdf", "Harbour guide"), ("note.docx", "First line\nTea & caf\u00e9 together"), ("note.odt", "Title\nOne\ntwo"), ("page.html", "Big title\nSome words")):
    r = go(D / name, "TXT")
    t = Path(r["out"]).read_text(encoding="utf-8") if r["out"] else ""
    check(f"the words of {name}", want in t and "script" not in t, (r, t[:200]))
r = go(D / "book.epub", "TXT")
t = Path(r["out"]).read_text(encoding="utf-8") if r["out"] else ""
check("a book's chapters stay in order", 0 <= t.find("Chapter two") < t.find("Chapter ten"), (r, t))

# ---- text and web pages as PDF
if papers.edge():
    r = go(D / "plain.txt", "PDF")
    t = papers.words(Path(r["out"]), "pdf", convert._S) if r["out"] else ""
    check("text becomes a PDF, as it was written", "Caf\u00e9 list" in t and "<b>not bold</b>" in t, (r, t[:200]))
    r = go(D / "page.html", "PDF")
    t = papers.words(Path(r["out"]), "pdf", convert._S) if r["out"] else ""
    check("a web page becomes a PDF and its scripts don't run", "Big title" in t and "script ran" not in t, (r, t[:200]))

# ---- when it can't
r = go(D / "broken.pdf", "DOCX")
check("a damaged PDF says so", r["state"] == "failed" and r["error"], r)
w = PdfWriter(clone_from=str(D / "one.pdf"))
w.encrypt("secret", algorithm="RC4-128")
w.write(str(WORK / "locked.pdf"))
check("a locked PDF says so", "password" in go(WORK / "locked.pdf", "DOCX")["error"])
real = papers.have
papers.have = lambda: {"Word": False, "Excel": False, "PowerPoint": False, "libre": False, "edge": True}
(D / "sums.xlsx").write_bytes(b"x")
convert.remove()
convert.add([str(D / "sums.xlsx"), str(D / "note.docx"), str(D / "one.pdf")])
rows = {x["name"]: x for x in convert.state()["rows"]}
check("without Office or LibreOffice only what works is offered", rows["note.docx"]["can"] == ["TXT"] and rows["note.docx"]["short"] and rows["one.pdf"]["can"] == papers.OUT["pdf"] and not rows["one.pdf"]["short"], rows)
check("and a file that needs one says which", "LibreOffice" in go(D / "sums.xlsx", "PDF")["error"])
(D / "sums.xlsx").unlink()

# ---- LibreOffice, by a stand-in
papers.have = lambda: {"Word": False, "Excel": False, "PowerPoint": False, "libre": True, "edge": True}
asked, was = [], papers._go


def stand_in(cmd, box, env=None, wait=0):
    asked.append(cmd)
    Path(cmd[cmd.index("--outdir") + 1], "note.odt").write_bytes(b"made")
    return 0, ""


papers._go, papers.libre = stand_in, lambda: "soffice.com"
r = go(D / "note.docx", "ODT")
check("LibreOffice is asked for the right kind, with its own settings folder", r["state"] == "done" and Path(r["out"]).read_bytes() == b"made" and any(a.startswith("-env:UserInstallation=file:///") for a in asked[0]) and "--headless" in asked[0], (r, asked))
papers._go, papers.have = was, real

check("no original was changed", all(hashlib.sha256((D / n).read_bytes()).hexdigest() == h for n, h in before.items()))
check("nothing half-made is left", not [p.name for p in D.rglob("*lanes-part*")])
print(f"{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
