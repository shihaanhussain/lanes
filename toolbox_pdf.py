"""In-memory PDF transformations for the Toolbox. Accept bytes only, never paths."""
import base64
import io
import math
import re
import threading

LIMIT = 8 * 1024 * 1024
MAX_PAGES = 400
_BUSY = threading.Lock()
ACTIONS = {"inspect", "select", "exclude", "reverse", "odd", "even", "rotate",
           "compress", "numbers", "watermark", "duplicate", "booklet"}


class LimitedBuffer(io.BytesIO):
    def write(self, data):
        if self.tell() + len(data) > LIMIT:
            raise ValueError("The result exceeds the 8 MiB limit.")
        return super().write(data)


def _selection(expr, count):
    result = []
    for part in expr.split(","):
        m = re.fullmatch(r"\s*([0-9]{1,3})(?:\s*-\s*([0-9]{1,3}))?\s*", part)
        if not m:
            raise ValueError("Use page numbers and ranges, such as 3, 5-7, 2.")
        a, b = int(m[1]), int(m[2] or m[1])
        if not 1 <= a <= count or not 1 <= b <= count:
            raise ValueError(f"Choose pages from 1 to {count}.")
        step = 1 if b >= a else -1
        result.extend(range(a-1, b-1+step, step))
        if len(result) > MAX_PAGES:
            raise ValueError("Choose up to 400 pages.")
    return result


def _stamp(page, text, footer):
    from pypdf import PageObject
    from pypdf.generic import NameObject as N, DictionaryObject as D, DecodedStreamObject
    if page.rotation:
        page.transfer_rotation_to_content()
    box = page.cropbox
    w, h = float(box.width), float(box.height)
    if min(w, h) < 60 or not math.isfinite(w+h):
        raise ValueError("This page size is unsuitable for a stamp.")
    size = min(11 if footer else 48, .82*w/(len(text)*.6), h/6)
    if size < 4:
        raise ValueError("Use a shorter watermark.")
    x, y = (w - size*.6*len(text))/2, 12 if footer else h/2
    layer = PageObject.create_blank_page(width=w, height=h)
    font = D({N("/Type"): N("/Font"), N("/Subtype"): N("/Type1"), N("/BaseFont"): N("/Courier")})
    layer[N("/Resources")] = D({N("/Font"): D({N("/LanesPrint"): font})})
    stream = DecodedStreamObject()
    literal = text.encode("ascii").hex()
    stream.set_data(f"BT /LanesPrint {size:.2f} Tf 0.35 g {x:.2f} {y:.2f} Td <{literal}> Tj ET".encode())
    layer[N("/Contents")] = stream
    page.merge_translated_page(layer, float(box.left), float(box.bottom))


def _booklet(writer, reader, paper):
    """Two-up, left-bound saddle fold. Each pair of sides prints on one sheet."""
    from pypdf import Transformation, PdfWriter
    rotated_pages = PdfWriter()
    sizes = {"A4": (841.89, 595.28), "LETTER": (792, 612)}
    if paper not in sizes:
        raise ValueError("Enter A4 or Letter for the sheet size.")
    width, height = sizes[paper]
    count = len(reader.pages)
    padded = (count + 3) // 4 * 4
    expanded = 0
    for sheet in range(padded // 4):
        first = sheet * 2
        last = padded - first - 1
        for pair in ((last, first), (first + 1, last - 1)):
            side = writer.add_blank_page(width, height)
            for slot, pos in enumerate(pair):
                if pos >= count:
                    continue
                page = reader.pages[pos]
                if "/Annots" in page and page["/Annots"]:
                    raise ValueError("Use a flattened PDF without annotations or links for a booklet.")
                contents = page.get_contents()
                if contents is not None:
                    expanded += len(contents.get_data())
                    if expanded > LIMIT * 3:
                        raise ValueError("The PDF contains too much expanded page data.")
                # Prevent merging content lying outside the printed source page.
                media, crop = page.mediabox, page.cropbox
                if not (media.left <= crop.left < crop.right <= media.right and
                        media.bottom <= crop.bottom < crop.top <= media.top):
                    raise ValueError("A page has a crop box outside its paper size.")
                if page.rotation % 90:
                    raise ValueError("Unsupported page rotation.")
                if page.rotation:
                    page = rotated_pages.add_page(page)
                    page.transfer_rotation_to_content()
                box = page.cropbox
                left, bottom = float(box.left), float(box.bottom)
                w, h = float(box.width), float(box.height)
                if not (1 <= w <= 14400 and 1 <= h <= 14400 and
                        abs(left) <= 14400 and abs(bottom) <= 14400):
                    raise ValueError("Unsupported page dimensions for a booklet.")
                scale = min((width / 2 - 24) / w, (height - 24) / h)
                x = slot * width / 2 + (width / 2 - w * scale) / 2
                y = (height - h * scale) / 2
                placement = Transformation().translate(-left, -bottom).scale(scale).translate(x, y)
                side.merge_transformed_page(page, placement)


def transform(action, options, raw):
    import pypdf
    if action not in ACTIONS or not isinstance(options, str) or len(options) > 2048:
        raise ValueError("Check your PDF options.")
    if len(raw) > LIMIT or not raw.startswith(b"%PDF-"):
        raise ValueError("Choose a PDF up to 8 MiB.")
    reader = pypdf.PdfReader(io.BytesIO(raw), strict=True)
    if reader.is_encrypted:
        raise ValueError("Password-protected PDFs are not supported.")
    count = len(reader.pages)
    if not 1 <= count <= MAX_PAGES:
        raise ValueError("Choose a PDF with 1 to 400 pages.")
    if action == "inspect":
        lines = [reader.pdf_header.lstrip("%"), f"{count} pages", f"{len(raw):,} bytes"]
        for k, v in list((reader.metadata or {}).items())[:30]:
            lines.append(f"{str(k)[:64].lstrip('/')}: {str(v)[:250]}")
        for n, page in enumerate(reader.pages, 1):
            w, h = float(page.cropbox.width), float(page.cropbox.height)
            if page.rotation % 180:
                w, h = h, w
            unit = float(page.user_unit)
            lines.append(f"Page {n} · {w*unit:.1f} × {h*unit:.1f} pt · "
                         f"{'landscape' if w > h else 'portrait' if h > w else 'square'} · {page.rotation}°")
        return {"text": "\n".join(lines)}
    if reader.root_object.get("/AcroForm") or reader.root_object.get("/Perms"):
        raise ValueError("Use an unsigned, non-interactive PDF. Rewriting can break signatures and forms.")
    pages = list(range(count))
    opt = options.strip()
    if action == "select":
        pages = _selection(opt, count)
    elif action in ("exclude", "duplicate"):
        chosen = set(_selection(opt, count))
        pages = [i for i in pages for _ in range((2 if action == "duplicate" else 0) if i in chosen else 1)]
    elif action == "reverse":
        pages.reverse()
    elif action in ("odd", "even"):
        pages = pages[int(action == "even")::2]
    elif action == "rotate" and opt not in ("90", "180", "270"):
        raise ValueError("Enter 90, 180 or 270 degrees clockwise.")
    elif action == "watermark" and not re.fullmatch(r"[ -~]{1,60}", opt):
        raise ValueError("Use 1 to 60 printable ASCII characters.")
    if not 1 <= len(pages) <= MAX_PAGES:
        raise ValueError("The result must have 1 to 400 pages.")
    writer = pypdf.PdfWriter()
    if action == "booklet":
        _booklet(writer, reader, opt.upper() or "A4")
        pages = []
    processed = 0
    for index, n in enumerate(pages):
        page = writer.add_page(reader.pages[n])
        if action == "rotate":
            page.rotate(int(opt))
        elif action in ("compress", "numbers", "watermark"):
            contents = page.get_contents()
            if contents is not None:
                processed += len(contents.get_data())
                if processed > LIMIT * 3:
                    raise ValueError("The PDF contains too much expanded page data.")
            if action == "compress":
                page.compress_content_streams()
            else:
                _stamp(page, f"{index+1} / {count}" if action == "numbers" else opt, action == "numbers")
    output = LimitedBuffer()
    writer.write(output)
    if action == "compress" and output.tell() >= len(raw):
        raise ValueError("No size reduction was possible. Keep your original.")
    return {"encoded": base64.b64encode(output.getvalue()).decode("ascii"), "name": f"pages-{action}.pdf"}


def run(action, options, encoded):
    if not isinstance(encoded, str) or len(encoded) > 4*((LIMIT+2)//3):
        return {"error": "Choose a PDF up to 8 MiB."}
    if not _BUSY.acquire(blocking=False):
        return {"error": "Another PDF is still processing."}
    try:
        raw = base64.b64decode(encoded, validate=True)
        return transform(action, options, raw)
    except ValueError as exc:
        return {"error": str(exc)[:200]}
    except Exception:
        return {"error": "Cannot process this PDF. It may be damaged or unsupported."}
    finally:
        _BUSY.release()
