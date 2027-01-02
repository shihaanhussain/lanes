"""Read list highlights and glyphs back from the real Windows PDF renderer."""
from base64 import b64decode
from io import BytesIO
from itertools import groupby

from PIL import Image
from pdf_forms_test import A, Box, I, N, T, sample
from pdf_forms import fill_pdf
from pdf_editor import _render


LABELS = ["H" * count for count in range(2, 7)]


def configure(writer, form, widgets):
    options = A([A([T(str(i)), T(label)]) for i, label in enumerate(LABELS)])
    widgets[2].get_object().update({
        N("/Ff"): I(1 << 21), N("/Rect"): Box([50, 230, 350, 440]), N("/Opt"): options,
    })


def render(data):
    png = b64decode(_render(data, 0).split(",", 1)[1], validate=True)
    with Image.open(BytesIO(png)) as image:
        # sample() has a 400 x 600 crop with origin (10,20).
        return image.convert("RGB").crop((round(image.width * 40/400), round(image.height * 180/600),
                                          round(image.width * 340/400), round(image.height * 390/600)))


def runs(values):
    return [list(group) for visible, group in groupby(range(len(values)), lambda i: bool(values[i])) if visible]


def check():
    first = fill_pdf(sample(tweak=configure), {"f2": LABELS[::2]})
    changed = fill_pdf(first, {"f2": LABELS[1::2]})
    cleared = fill_pdf(changed, {"f2": []})
    reference = render(cleared)
    # Locate rows from text on the cleared page, without assuming font size or pitch.
    ink = reference.convert("L").point(lambda v: 255 if v < 150 else 0)
    lines = runs(ink.getprojection()[1])
    assert len(lines) == len(LABELS), lines
    for image, expected in [(render(first), [0, 2, 4]), (render(changed), [1, 3]), (reference, [])]:
        selected = []
        for i, line in enumerate(lines):
            y = line[len(line)//2]
            bg = image.getpixel((image.width * 3//4, y))
            if bg[2] - bg[0] > 35:
                selected.append(i)
            else:
                assert min(bg) > 235, (i, bg)
            # Each H contributes a continuous run of ink when projected vertically.
            # Check foreground contrast on both selected and unselected rows.
            strip = [any(max(abs(a-b) for a,b in zip(image.getpixel((x,row)),bg)) > 60 for row in line)
                     for x in range(image.width//100, image.width//2)]
            assert len(runs(strip)) == len(LABELS[i]), (i, bg, runs(strip))
        assert selected == expected, (selected, expected)
        print("PASS Windows list labels and highlighted rows", selected)


def check_compact():
    def make(labels):
        def setup(writer, form, widgets):
            widgets[2].get_object().update({
                N("/Ff"): I(1<<21), N("/Rect"): Box([50,405,250,440]),
                N("/Opt"): A([T(label) for label in labels]),
            })
        return sample(tweak=setup)
    labels = ["H" * n for n in range(1,11)]
    chosen = [labels[1], labels[-1]]
    compact = fill_pdf(make(labels), {"f2":chosen})
    reference = fill_pdf(make(chosen), {"f2":chosen})
    image = render(compact)
    assert image.tobytes() == render(reference).tobytes()
    assert image.tobytes() != render(fill_pdf(compact, {"f2":[]})).tobytes()
    print("PASS short list shows both selected labels and redraws on clear")


if __name__ == "__main__":
    check()
    check_compact()
