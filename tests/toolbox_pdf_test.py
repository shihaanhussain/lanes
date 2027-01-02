"""Tiny synthetic PDFs. No disk access outside the test source."""
import base64
import io
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from toolbox_pdf import run

def sample():
    w = PdfWriter()
    for i in range(3):
        page = w.add_blank_page(500+i, 700)
        stream = DecodedStreamObject()
        stream.set_data(b"q Q\n"*1000)
        page[NameObject("/Contents")] = w._add_object(stream)
    f = io.BytesIO()
    w.write(f)
    return base64.b64encode(f.getvalue()).decode()

source = sample()
assert "3 pages" in run("inspect", "", source)["text"]
for action, opt, widths in [
    ("rotate","90",[500,501,502]), ("select","3-1,2",[502,501,500,501]),
    ("exclude","2",[500,502]), ("reverse","",[502,501,500]),
    ("odd","",[500,502]), ("even","",[501]), ("duplicate","2",[500,501,501,502]),
    ("compress","",[500,501,502]), ("numbers","",[500,501,502]),
    ("watermark","Draft (copy)",[500,501,502])
]:
    r = run(action,opt,source)
    assert "encoded" in r,(action,r)
    reader = PdfReader(io.BytesIO(base64.b64decode(r["encoded"])),strict=True)
    assert [p.cropbox.width for p in reader.pages] == widths
    if action=="rotate": assert all(p.rotation==90 for p in reader.pages)
    if action=="numbers": assert "3 / 3" in reader.pages[2].extract_text()
    if action=="watermark": assert opt in reader.pages[0].extract_text()
    if action=="compress": assert len(r["encoded"])<len(source)
for a,o in [("exclude","1-3"),("select",""),("select","4"),("rotate","45"),("watermark",""),("unlisted","")]:
    assert "error" in run(a,o,source)
assert "error" in run("inspect","","not a PDF")
from pypdf.generic import ArrayObject
def cropped(left, annotated=False):
    w = PdfWriter()
    p = w.add_blank_page(400, 600)
    p.cropbox.lower_left = (left, 0)
    p[NameObject("/Annots")] = w._add_object(ArrayObject([NameObject("/Link")] if annotated else []))
    buf = io.BytesIO()
    w.write(buf)
    return run("booklet", "", base64.b64encode(buf.getvalue()).decode())


assert "encoded" in cropped(20)
assert "crop box" in cropped(-200)["error"] and "crop box" in cropped(400)["error"]
assert "annotations" in cropped(20, True)["error"]


def booklet(count, paper):
    w = PdfWriter()
    for i in range(count):
        page = w.add_blank_page(400, 600)
        if i % 2:
            page.rotate(90)
        page.cropbox.lower_left = (12, 16)
    f = io.BytesIO()
    w.write(f)
    numbered = run("numbers", "", base64.b64encode(f.getvalue()).decode())["encoded"]
    result = run("booklet", paper, numbered)
    assert "encoded" in result, result
    return PdfReader(io.BytesIO(base64.b64decode(result["encoded"])), strict=True)


for count, expected in [(1, [[1], []]), (4, [[4, 1], [2, 3]]),
                        (5, [[1], [2], [3], [4, 5]]), (8, [[8, 1], [2, 7], [6, 3], [4, 5]])]:
    pages = booklet(count, "Letter").pages
    assert all(p.cropbox.width == 792 and p.cropbox.height == 612 for p in pages)
    import re
    assert [[int(n) for n in re.findall(r"(\d+) / ", p.extract_text())] for p in pages] == expected
assert round(booklet(3, "").pages[0].cropbox.width) == 842
assert "error" in run("booklet", "A0", source)
rotated = run("rotate", "90", source)
assert "encoded" in run("booklet", "A4", rotated["encoded"])
print("PASS 12 PDF operations, booklet imposition and invalid input checks")
