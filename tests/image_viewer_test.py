"""Image viewer bounds, local policy and generated images only."""
import base64
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image, ImageDraw

sys.path.insert(0, sys.argv[1])
import image_viewer as viewer


def decoded(result):
    assert not result.get("error"), result.get("error")
    prefix, data = result["src"].split(",")
    assert prefix == "data:image/webp;base64"
    with Image.open(io.BytesIO(base64.b64decode(data, validate=True))) as img:
        img.load()
        return img.size


with TemporaryDirectory() as scratch:
    root = Path(scratch)
    a = root / "A.jpg"
    b = root / "B_虹.png"
    with Image.new("RGB", (600, 400), "navy") as image:
        ImageDraw.Draw(image).ellipse((80, 55, 240, 215), fill="orange")
        exif = Image.Exif()
        exif[274] = 6
        image.save(a, exif=exif)
        image.save(b)
    (root / "ignored.svg").write_text("<svg/>")
    files = viewer.list_images(str(b))
    assert files == {"items": [str(a), str(b)], "at": 1, "more": False}, files
    assert decoded(viewer.read_image(str(b))) == (600, 400)
    assert max(decoded(viewer.read_image(str(b), True))) <= 208
    info = viewer.read_image(str(a))
    assert (info["width"], info["height"]) == (400, 600)
    assert decoded(info) == (400, 600)
    with Image.new("RGB", (3500, 100)) as img:
        img.save(b)
    scaled = viewer.read_image(str(b))
    assert scaled["sampled"] and decoded(scaled)[0] == 2560
    with patch.object(viewer, "_MAX_BYTES", 1):
        assert "32 MiB" in viewer.read_image(str(b))["error"]
    with patch.object(viewer, "_MAX_PIXELS", 5):
        assert "24 MP" in viewer.read_image(str(a))["error"]
    with patch.object(viewer.filer.finder, "CLOUD", 0xffffffff):
        assert "error" in viewer.read_image(str(b))
    b.write_bytes(b"broken")
    assert "error" in viewer.read_image(str(b))
    for p in [None, str(root / "missing.png"), str(root / "ignored.svg"),
              str(root / "Riot Games" / "foo.png"), str(b) + ":extra.png", r"\\server\share\foo.png"]:
        assert "error" in viewer.read_image(p)
        assert "error" in viewer.list_images(p)
    print("PASS generated viewer fixtures, rotation, navigation, thumbnail, memory limits, cloud and invalid images")

