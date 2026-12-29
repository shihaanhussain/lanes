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
        page[NameObject("/Contents")] = stream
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
print("PASS 11 PDF operations and invalid input checks")
