"""Compare Windows-rendered pixels for generated AcroForm choices in memory."""
from base64 import b64decode, b64encode
from io import BytesIO
from hashlib import sha256

from PIL import Image, ImageChops
from pdf_forms_test import A, N, T, sample
from pdf_forms import fill_pdf, PdfReader
from pdf_editor import _render


def pixels(option, selected):
    def choices(writer, form, widgets):
        widgets[2].get_object()[N("/Opt")] = A([T("Basic"), option])
    output = fill_pdf(sample(tweak=choices), {"f2": selected})
    widget = PdfReader(BytesIO(output), strict=True).pages[0]["/Annots"][2].get_object()
    assert widget["/V"] == (option[0] if isinstance(option, A) else option)
    assert widget["/I"] == [1]
    drawing = widget["/AP"]["/N"].get_data()
    assert b"<"+selected.encode("ascii").hex().encode()+b"> Tj" in drawing
    png = b64decode(_render(output, 0).split(",", 1)[1], validate=True)
    with Image.open(BytesIO(png)) as image:
        rgb = image.convert("RGB")
        data = rgb.tobytes()
        ink = ImageChops.invert(rgb).getbbox()
        print("Windows choice preview", image.size, "ink", ink,
              "pixels", sha256(data).hexdigest(), "appearance", sha256(drawing).hexdigest(), flush=True)
        assert ink, "Missing text in generated choice fixture"
        return rgb, drawing


def compare(visible, internal, paired):
    sizes = (visible.size, internal.size, paired.size)
    assert len(set(sizes)) == 1, f"Choice preview dimensions differ {sizes}"
    # sample() has CropBox [10,20,410,620] and Plan Rect [50,450,250,470].
    w, h = visible.size
    widget = (round(w*40/400), round(h*150/600), round(w*240/400), round(h*170/600))
    delta = ImageChops.difference(paired, visible)
    label_diff = delta.getbbox()
    code_diff = ImageChops.difference(paired, internal).getbbox()
    print("Choice bounds", widget, "paired vs label", label_diff, "paired vs code", code_diff, flush=True)
    def ink_mask(image):
        return image.crop(widget).point(lambda value: 255 if value < 128 else 0)

    if label_diff:
        # Windows sometimes shades a few antialiased edges differently even
        # for identical appearance streams. Require identical ink at half
        # coverage, and less than one pixel of total absolute drift per channel.
        assert (widget[0] <= label_diff[0] and widget[1] <= label_diff[1]
                and widget[2] >= label_diff[2] and widget[3] >= label_diff[3]), "Drift outside Plan"
        for channel in delta.crop(label_diff).split():
            assert sum(i*n for i, n in enumerate(channel.histogram())) < 255, "Excess choice pixel drift"
        assert not ImageChops.difference(ink_mask(paired), ink_mask(visible)).getbbox(), (
            "Choice preview must match the display label ink")
    assert ImageChops.difference(ink_mask(paired), ink_mask(internal)).getbbox(), "Export code ink matches label"
    for image in (paired, internal):
        assert ImageChops.invert(image.crop(widget)).getbbox(), "Missing ink inside Plan"
    assert code_diff and (widget[0] <= code_diff[0] and widget[1] <= code_diff[1]
                          and widget[2] >= code_diff[2] and widget[3] >= code_diff[3]), (
        "The export code must differ from the display label only inside Plan", code_diff)

def check_comparison_limits():
    # Exercise the comparator itself with a deterministic 400 x 600 fixture.
    visible = Image.new("RGB", (400, 600), "white")
    visible.putpixel((50, 160), (127,) * 3)
    code = Image.new("RGB", visible.size, "white")
    code.putpixel((70, 160), (0,) * 3)
    shaded = visible.copy()
    shaded.putpixel((51, 160), (224,) * 3)
    compare(visible, code, shaded)
    for changes in (
        {(50, 160): 128},  # One level crosses half coverage.
        {(40, 149): 254},  # Outside the widget.
        {(x, 160): 170 for x in (51, 52, 53)},  # Exactly 255 levels in total.
        {(50, 160): 255, (70, 160): 0},  # The export code in place of the label.
    ):
        bad = visible.copy()
        for point, level in changes.items():
            bad.putpixel(point, (level,) * 3)
        try:
            compare(visible, code, bad)
        except AssertionError:
            continue
        raise AssertionError(f"Choice comparator accepted an invalid change {changes}")


if __name__ == "__main__":
    check_comparison_limits()
    label, code = "Family plan", "C07"
    frames = {}
    try:
        frames["visible"], label_drawing = pixels(T(label), label)
        frames["internal"], _ = pixels(T(code), code)
        frames["paired"], paired_drawing = pixels(A([T(code), T(label)]), label)
        assert paired_drawing == label_drawing, "Choice appearance must exactly match the display label"
        compare(**frames)
        print("PASS Windows choice pixels match the display label and differ from the export code")
    except Exception:
        # Only synthetic fixture pixels. Temporary package profiles are discarded.
        for name, image in frames.items():
            stream = BytesIO()
            image.save(stream, "PNG")
            print("Synthetic PNG", name, b64encode(stream.getvalue()).decode("ascii"), flush=True)
        raise
