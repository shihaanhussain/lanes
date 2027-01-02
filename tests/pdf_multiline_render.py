"""Check actual Windows-rendered ink for a generated multiline PDF form."""
from base64 import b64decode
from io import BytesIO
from itertools import groupby

from PIL import Image
from pdf_forms_test import Box, I, N, sample
from pdf_forms import fill_pdf
from pdf_editor import _render


def multiline(writer, form, widgets):
    widget = widgets[0].get_object()
    widget["/Parent"].update({N("/Ff"): I(1 << 12), N("/MaxLen"): I(512)})
    widget[N("/Rect")] = Box([60, 120, 210, 340])


def runs(ink):
    return [list(group) for visible, group in groupby(range(len(ink)), lambda i: bool(ink[i])) if visible]


def check_render():
    # Each H has continuous ink on both axes. Count glyphs on every rendered
    # line independently of the font size or line lengths picked by the writer.
    text = "HH\nHH\n\nHH\n" + "H" * 75 + "\nHH"
    output = fill_pdf(sample(tweak=multiline), {"f0": text})
    png = b64decode(_render(output, 0).split(",", 1)[1], validate=True)
    with Image.open(BytesIO(png)) as image:
        ink = image.convert("L").point(lambda v: 255 if v < 160 else 0)
    # The sample's crop box is [10,20,410,620]. Leave a margin inside the
    # widget so a clipped final glyph cannot count as a complete letter.
    left, top, right, bottom = ink.getbbox()
    assert left > ink.width * 50/400 and right < ink.width * 200/400
    assert top > ink.height * 280/600 and bottom < ink.height * 500/600
    lines = runs(ink.getprojection()[1])
    counts = []
    for line in lines:
        strip = ink.crop((0, line[0], ink.width, line[-1]+1))
        counts.append(len(runs(strip.getprojection()[0])))
    assert len(lines) >= 6 and counts[:3] == [2, 2, 2] and counts[-1] == 2, counts
    assert sum(counts[3:-1]) == 75, counts
    pitch = lines[1][0] - lines[0][0]
    assert abs(lines[2][0] - lines[1][0] - 2*pitch) <= 3, "Blank line lost"
    print("PASS Windows multiline PDF ink, blank line, wrapped token and field bounds", counts)


if __name__ == "__main__":
    check_render()
