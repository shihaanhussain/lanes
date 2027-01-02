"""Verify the visible radio selection moves in a Windows-rendered PDF."""
from base64 import b64decode
from io import BytesIO

from PIL import Image
from pdf_editor_test import fixture, editor
from pdf_forms import fill_pdf, inspect_pdf


def selected_pixels(data):
    raw = b64decode(editor._render(data, 0).split(",", 1)[1], validate=True)
    with Image.open(BytesIO(raw)) as image:
        # Sample the centre of both 20-point buttons, away from edges.
        return [image.convert("L").getpixel((round(image.width*x/612),
                                             round(image.height*(792-630)/792))) for x in (400, 460)]


if __name__ == "__main__":
    original = fixture()
    key = inspect_pdf(original)["fields"][-1]["id"]
    edited = fill_pdf(original, {key: "Pickup"})
    restored = fill_pdf(edited, {key: "Post"})
    first, second, third = map(selected_pixels, (original, edited, restored))
    assert first[0] < 40 and first[1] > 215, first
    assert second[0] > 215 and second[1] < 40, second
    assert third == first, third
    print("PASS Windows radio pixels after two saves", first, second, third)
