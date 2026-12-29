"""Local, bounded first-frame viewer. Decode only when a view requests pixels."""
import base64
import io
import os
from pathlib import Path
import stat
import threading

import filer

_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
_FORMATS = ("JPEG", "PNG", "WEBP", "BMP", "TIFF", "GIF")
_MAX_BYTES = 32 * 1024 * 1024
_MAX_PIXELS = 24_000_000
_DECODE = threading.Lock()


def _check(path):
    if not isinstance(path, str) or "\0" in path or ":" in path[2:] or Path(path).suffix.lower() not in _EXTENSIONS:
        raise ValueError("Choose a local JPG, PNG, WebP, BMP, TIFF or GIF.")
    reason = filer._allowed(path)
    if reason:
        raise ValueError(reason)
    if not Path(path).drive or Path(path).drive.startswith("\\"):
        raise ValueError("Choose an image on this PC.")
    if os.path.realpath(path).startswith("\\\\"):
        raise ValueError("Network images are not available.")
    attrs = os.stat(path, follow_symlinks=False)
    if (not stat.S_ISREG(attrs.st_mode) or attrs.st_file_attributes &
            (filer.HIDDEN | filer.SYSTEM | filer.finder.CLOUD)):
        raise ValueError("Choose an available image on this PC.")
    if os.path.islink(path):
        raise ValueError("Choose the original image instead of a shortcut.")
    return attrs


def list_images(path):
    try:
        _check(path)
        path = os.path.abspath(path)
        rows = [path]
        more = False
        with os.scandir(os.path.dirname(path)) as entries:
            for count, item in enumerate(entries):
                if count >= 12000 or len(rows) >= 1000:
                    more = True
                    break
                if Path(item.name).suffix.lower() not in _EXTENSIONS or os.path.normcase(item.path) == os.path.normcase(path):
                    continue
                try:
                    attrs = item.stat(follow_symlinks=False)
                    if (stat.S_ISREG(attrs.st_mode) and not item.is_symlink() and
                            not attrs.st_file_attributes & (filer.HIDDEN | filer.SYSTEM | filer.finder.CLOUD)
                            and not filer.cleaner._never_name(item.name)):
                        rows.append(item.path)
                except OSError:
                    continue
        rows.sort(key=lambda p: os.path.basename(p).casefold())
        return {"items": rows, "at": rows.index(path), "more": more}
    except ValueError as e:
        return {"error": str(e)}
    except OSError:
        return {"error": "The folder or image is unavailable."}


def read_image(path, thumbnail=False):
    from PIL import Image, ImageOps
    try:
        with _DECODE:
            attrs = _check(path)
            if attrs.st_size > _MAX_BYTES:
                raise ValueError("This image exceeds the 32 MiB viewer limit.")
            with open(path, "rb") as src:
                current = os.fstat(src.fileno())
                if current.st_size > _MAX_BYTES or not stat.S_ISREG(current.st_mode):
                    raise ValueError("The file changed. Please reopen it.")
                with Image.open(src, formats=_FORMATS) as im:
                    w, h = im.size
                    if w * h > _MAX_PIXELS or max(w, h) > 32768:
                        raise ValueError("This image exceeds the 24 MP or 32,768 pixel viewer limit.")
                    orientation = im.getexif().get(274, 1)
                    if orientation in (5, 6, 7, 8):
                        w, h = h, w
                    info = {"format": im.format, "width": w, "height": h, "bytes": current.st_size,
                            "mode": im.mode, "first": bool(getattr(im, "is_animated", False))}
                    side = 208 if thumbnail else 2560
                    im.thumbnail((side, side), Image.Resampling.LANCZOS)
                    ImageOps.exif_transpose(im, in_place=True)
                    out = io.BytesIO()
                    im.save(out, "WEBP", quality=76 if thumbnail else 91, method=1)
                    info["src"] = "data:image/webp;base64," + base64.b64encode(out.getvalue()).decode("ascii")
                    info["sampled"] = im.size != (w, h)
                    return info
    except Image.DecompressionBombError:
        return {"error": "Too many pixels to preview safely."}
    except ValueError as e:
        return {"error": str(e)}
    except (OSError, SyntaxError, TypeError, EOFError, OverflowError, MemoryError):
        return {"error": "Unable to decode this image. It may be incomplete or damaged."}
