"""Use real local files with a simulated chooser and the existing PDF worker."""
import base64
import io
from pathlib import Path
import sys
import tempfile
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pypdf import PdfWriter
from pypdf.generic import NameObject, DecodedStreamObject, DictionaryObject
import pdf_editor
import pdf_compare


def fixture(revised):
    writer = PdfWriter()
    page = writer.add_blank_page(360, 480)
    obj = DecodedStreamObject()
    obj.set_data(b"0 0 0 rg 70 220 110 35 re f" + (b" 50 410 30 10 re f" if revised else b""))
    page[NameObject("/Contents")] = writer._add_object(obj)
    writer.add_blank_page(360, 480)
    writer.add_blank_page(180 if revised else 360, 240 if revised else 480)
    if revised:
        writer.add_blank_page(360, 480)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def text_pdf(text):
    """Single-page synthetic PDF. Hex strings keep literal markup out of PDF syntax."""
    writer = PdfWriter()
    page = writer.add_blank_page(612, 792)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
        NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})
    })
    stream = DecodedStreamObject()
    payload = text.encode("cp1252").hex().encode("ascii")
    stream.set_data(b"BT /F1 12 Tf 40 740 Td <" + payload + b"> Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def exercise_text():
    def extract(data, page=0):
        return pdf_editor.run("text", {"page": page}, base64.b64encode(data).decode("ascii"))

    for text in ("Total $99.50", "Total $99.51", "<img src=x onerror=alert(1)> & markup",
                 "Caf\u00e9 costs \u20ac7", "\u00e9" * 12000):
        reply = extract(text_pdf(text))
        assert reply == {"text": text}, (text[:50], reply.get("error", "unexpected text"))
    pages = PdfWriter()
    pages.append(io.BytesIO(text_pdf("First")))
    pages.append(io.BytesIO(text_pdf("Second")))
    combined = io.BytesIO()
    pages.write(combined)
    assert extract(combined.getvalue(), 1) == {"text": "Second"}
    assert extract(fixture(False), 0) == {"text": ""}  # shapes, no text layer
    assert extract(fixture(False), 1) == {"text": ""}  # blank page
    print("PASS PDF text, changed amounts, literal markup, Unicode, blank and graphics pages")

    writer = PdfWriter()
    writer.add_blank_page(300, 400)
    writer.encrypt("synthetic-password")
    encrypted = io.BytesIO()
    writer.write(encrypted)
    for data in (text_pdf("X" * 12001), encrypted.getvalue(), b"%PDF-broken"):
        result = extract(data)
        assert result.get("error") and "text" not in result
    data = text_pdf("Fixture")
    for page in (True, -1, 1, "0", None, 0.0):
        result = extract(data, page)
        assert result.get("error") and "text" not in result, page
    print("PASS over-limit text, encrypted, broken and invalid page requests refused")


def exercise(folder):
    pdf = folder / "A & B.pdf"
    data = fixture(False)
    pdf.write_bytes(data)
    window = Mock()
    choose = window.create_file_dialog
    choose.return_value = (str(pdf),)
    pick = lambda: pdf_compare.select(window, lambda: True)
    assert pdf_compare.select(window, lambda: False) == {"cancelled": True}
    choose.assert_not_called()
    assert pdf_compare.select(window, Mock(side_effect=[True,False])) == {"cancelled":True}
    result = pick()
    assert set(result) == {"name","pages","data"}, result.get("error")
    assert len(result["pages"]) == 3 and result["name"] == pdf.name
    assert base64.b64decode(result["data"]) == data == pdf.read_bytes()
    alias = folder / "alias.pdf"
    alias.hardlink_to(pdf)
    assert "error" in pick()
    alias.unlink()
    for content in (b"", b"broken", bytes(8*1024*1024+1)):
        pdf.write_bytes(content)
        assert "error" in pick()
    for dims in ((1,14400), (14400,1)):
        writer = PdfWriter()
        writer.add_blank_page(*dims)
        writer.write(str(pdf))
        assert "10:1" in pick()["error"]
    for invalid in (None, (), ("A.pdf","B.pdf")):
        choose.return_value = invalid
        assert pick() == {"cancelled": True}
    choose.return_value = (str(folder / "file.txt"),)
    assert "error" in pick()
    print("PASS PDF comparison local file selection, inspection, cancellation, visibility and invalid inputs")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        exercise(Path(folder))
    exercise_text()
