"""Bounded AcroForm filling and visible typed marks. No keys, paths or remote resources."""
import io

from pypdf import PdfReader, PdfWriter, PageObject
from pypdf.generic import (ArrayObject, BooleanObject, DictionaryObject as Dict,
                           NameObject as Name, NumberObject, FloatObject, TextStringObject as Text,
                           DecodedStreamObject, StreamObject, RectangleObject)

from toolbox_pdf import LIMIT, MAX_PAGES, LimitedBuffer

_MAX_FIELDS = 200
_UNSAFE = {
    "/OpenAction", "/AA", "/A", "/JS", "/JavaScript", "/XFA", "/Perms", "/ByteRange",
    "/EmbeddedFiles", "/EF", "/AF", "/RichMediaContent", "/Collection",
    "/Launch", "/SubmitForm", "/ImportData", "/GoToR", "/GoToE", "/URI", "/Sound",
}


class _Refusal(ValueError):
    """Only controlled explanations can be passed to the UI."""


def _require(ok, message="Unsupported or malformed PDF form."):
    if not ok:
        raise _Refusal(message)


def _validate_tree(root):
    # Check every reachable dictionary, including indirect actions and form
    # resources. Traverse iteratively and visit cyclic page links only once.
    todo, seen = [root], set()
    budget = 150000
    while todo:
        obj = todo.pop().get_object()
        if not isinstance(obj, (ArrayObject, Dict)) or id(obj) in seen:
            continue
        seen.add(id(obj))
        budget -= len(obj) + 1
        _require(budget >= 0, "This document is too complex.")
        if isinstance(obj, Dict):
            _require(not _UNSAFE.intersection(obj) and
                     ("/Type" not in obj or obj["/Type"] not in ("/Action", "/Sig", "/DocTimeStamp", "/Filespec")) and
                     ("/FT" not in obj or obj["/FT"] != "/Sig") and
                     ("/Subtype" not in obj or obj["/Subtype"] not in ("/FileAttachment", "/RichMedia")),
                     "Use an unsigned PDF without actions, embedded files or XFA.")
            todo.extend(obj.values())
        else:
            todo.extend(obj)


def _box(rect):
    _require(isinstance(rect, ArrayObject) and len(rect) == 4 and
             all(isinstance(v, (FloatObject, NumberObject)) and abs(v) <= 100000 for v in rect))
    l, b, r, t = map(float, rect)
    _require(l < r and b < t)
    return l, b, r, t


def _page(page):
    ml, mb, mr, mt = _box(page.mediabox)
    l, b, r, t = _box(page.cropbox)
    _require(ml <= l < r <= mr and mb <= b < t <= mt and
             1 <= r-l <= 14400 and 1 <= t-b <= 14400 and page.user_unit == 1,
             "Unsupported page size or crop box.")
    rotation = page.get("/Rotate", 0)
    _require(isinstance(rotation, int) and rotation % 90 == 0)
    transform = ((1, 0, 0, 1, l, b), (0, 1, -1, 0, r, b),
                 (-1, 0, 0, -1, r, t), (0, -1, 1, 0, l, t))[rotation % 360 // 90]
    return (t-b, r-l, transform) if rotation % 180 else (r-l, t-b, transform)


def _rect(page, rect):
    width, height, (a, b, c, d, e, f) = _page(page)
    l, bottom, r, top = _box(rect)
    # Inverse of the visual-to-PDF rotation, followed by a top-left origin.
    def point(x, y):
        return (a*(x-e)+b*(y-f))/width, 1-(c*(x-e)+d*(y-f))/height
    x1, y1 = point(l, bottom)
    x2, y2 = point(r, top)
    _require(0 <= min(x1, x2) < max(x1, x2) <= 1 and 0 <= min(y1, y2) < max(y1, y2) <= 1)
    return dict(x=min(x1,x2), y=min(y1,y2), w=abs(x2-x1), h=abs(y2-y1))


def _printable(value, limit):
    return isinstance(value, str) and len(value) <= limit and all(" " <= c <= "~" for c in value)


def _choices(field):
    """Return parallel values and labels. Export values stay inside the PDF worker."""
    options = field["/Opt"]
    _require(isinstance(options, ArrayObject) and 1 <= len(options) <= 100)
    exports, labels = [], []
    for ref in options:
        entry = ref.get_object()
        if isinstance(entry, ArrayObject):
            _require(len(entry) == 2)
            export, label = (part.get_object() for part in entry)
        else:
            export = label = entry
        _require(all(isinstance(v, Text) and _printable(v, 128) for v in (export, label)))
        _require(label.strip() or (label == export == ""))
        exports.append(str(export))
        labels.append(str(label))
    # HTML collapses whitespace in option text. Do not offer two indistinguishable choices.
    displayed = {" ".join(label.split()) or "(Blank)" for label in labels}
    _require(len(set(exports)) == len(displayed) == len(labels),
             "Use a list with distinct option labels and values.")
    return exports, labels


def _field_text(value, limit, multiline):
    _require(type(value) is str and len(value) <= 2*limit)
    if multiline:
        value = value.replace("\r\n", "\n").replace("\r", "\n")
    _require(_printable(value.replace("\n", " ") if multiline else value, limit),
             "Use printable English text within the field limit.")
    return value


def _widget_info(field, widget, page, index, ident):
    name = field["/T"]
    label = field["/TU"] if "/TU" in field else name
    _require(all(isinstance(s, Text) and 0 < len(s) <= 256 and s.isprintable() for s in (name, label)))
    flags = field.get("/Ff", 0)
    _require(isinstance(flags, int) and flags >= 0 and not flags & 1 and
             not widget.get("/F", 0) & (1|2|32|64|256))
    if "/MK" in widget:
        _require(not widget["/MK"].get("/R", 0))
    return dict(id=ident, label=str(label), page=index, **_rect(page, widget["/Rect"]))


def _radio_group(field, doc, widgets, ident, bounds):
    # Inspect the complete group before accepting any edit. The parent owns /V,
    # each child owns its own /AS, and one field ID is used across all views.
    _require(not {"/Opt", "/AS", "/AP", "/Subtype"}.intersection(field)
             and not field["/Ff"] & ~(2 | 4 | (1<<14) | (1<<15)),
             "Use radio buttons with distinct choices and no custom export list.")
    kids = field["/Kids"]
    _require(isinstance(kids, ArrayObject) and 2 <= len(kids) <= 100)
    selected = field["/V"] if "/V" in field else Name("/Off")
    _require(isinstance(selected, Name))
    options, rows, labels = {}, [], {"off"}
    for ref in kids:
        widget = ref.get_object()
        _require(isinstance(widget.get("/F", 0), int) and 0 <= widget.get("/F", 0) <= 1023)
        _require(widget["/Parent"] is field and id(widget) in widgets and
                 not {"/FT", "/T", "/V", "/Ff", "/Kids", "/Opt", "/DV"}.intersection(widget))
        index = widgets.pop(id(widget))
        _require(not rows or rows[0]["page"] == index, "Radio buttons must share a page.")
        page = doc.pages[index]
        if "/P" in widget:
            _require(widget["/P"].indirect_reference == page.indirect_reference)
        row = _widget_info(field, widget, page, index, ident)
        _require(row["label"].strip())
        # Direct editing positions widgets over the page. Check against every
        # control in source coordinates, including fields already inspected.
        l,b,r,t = bounds[index][id(widget)]
        _require(all(other == id(widget) or r <= left or l >= right or t <= bottom or b >= top
                     for other,(left,bottom,right,top) in bounds[index].items()),
                 "Radio buttons must not overlap another form control.")
        states = widget["/AP"]["/N"]
        _require(isinstance(states, Dict) and not isinstance(states, StreamObject)
                 and len(states) == 2 and "/Off" in states)
        for key in states:
            stream = states[key]
            _require(isinstance(stream, StreamObject) and stream.get("/Subtype") == "/Form")
            _box(stream["/BBox"])
        on = next(k for k in states if k != "/Off")
        _require(states[on] is not states["/Off"],
                 "The selected and unselected appearances must be distinct.")
        option = str(on)[1:]
        normalized = " ".join(option.split()).casefold()
        _require(isinstance(on, Name) and on.startswith("/") and _printable(option,128)
                 and option.strip() and normalized not in labels,
                 "Radio button labels must be distinct and readable.")
        labels.add(normalized)
        _require(isinstance(widget["/AS"], Name) and widget["/AS"] == (on if selected == on else "/Off"),
                 "The radio selection and displayed buttons disagree.")
        options[option] = (widget, on)
        row.update(type="radio", option=option, value="" if selected == "/Off" else str(selected)[1:])
        rows.append(row)
    _require(selected == "/Off" or str(selected)[1:] in options)
    return rows, options


def _list_rows(width, height, labels, indices):
    def measure(lines):
        pitch = min(16., height/len(lines))
        return pitch, min(12., .72*pitch, width*.94/(.6*max(map(len,lines))))
    lines = [label or "(Blank)" for label in labels]
    pitch, size = measure(lines)
    if size >= 4:
        return lines, set(indices), pitch, size
    # Short list boxes can show the selected labels while keeping all options
    # interactive. Never draw a partial selection or lose the export codes.
    visible = [lines[i] for i in indices] or ["(No selection)"]
    pitch, size = measure(visible)
    if not indices and size < 4:
        # Clearing a selection must not require room for a placeholder.
        visible = [" "]
        pitch, size = measure(visible)
    _require(size >= 4, "Too little space to display all selected items in this list.")
    return visible, set(range(len(indices))), pitch, size


def _multiple(field, widget, value):
    _require(not field["/Ff"] & ((1<<17) | (1<<18)),
             "Multiple selections require a list, not an editable dropdown.")
    exports, labels = _choices(field)
    if value is None:
        values = []
    elif isinstance(value, Text):
        values = [value]
    else:
        _require(isinstance(value, ArrayObject) and len(value) <= len(exports))
        values = [v.get_object() for v in value]
    _require(all(isinstance(v, Text) and v in exports for v in values)
             and len(set(values)) == len(values), "Check the PDF list selections.")
    indices = sorted(exports.index(v) for v in values)
    if "/I" in field:
        saved = field["/I"]
        _require(isinstance(saved, ArrayObject) and len(saved) == len(indices)
                 and all(isinstance(v, NumberObject) and v == i for v,i in zip(saved,indices)),
                 "The saved list indexes disagree with the field values.")
    l,b,r,t = _box(widget["/Rect"])
    _list_rows(r-l,t-b,labels,indices)
    return dict(type="choice", multiple=True, options=labels, value=[labels[i] for i in indices])


def _field(field, widget, page, index, ident):
    info = _widget_info(field, widget, page, index, ident)
    flags = field.get("/Ff", 0)
    kind = field["/FT"]
    value = field["/V"] if "/V" in field else None
    if kind == "/Btn":
        _require(not flags & (1<<15 | 1<<16))
        states = widget["/AP"]["/N"]
        _require(isinstance(states, Dict) and not isinstance(states, StreamObject)
                 and len(states) == 2 and "/Off" in states
                 and all(isinstance(states[k], StreamObject) for k in states))
        current = value if value is not None else widget.get("/AS", "/Off")
        _require(current in states and widget.get("/AS", current) == current)
        info.update(type="checkbox", value=current != "/Off")
    elif kind == "/Ch" and flags & (1<<21):
        info.update(_multiple(field, widget, value))
    else:
        _require(kind in ("/Tx", "/Ch") and (value is None or isinstance(value, Text)))
        value = str(value or "")
        if kind == "/Tx":
            _require(not flags & (1<<13 | 1<<20 | 1<<24 | 1<<25) and "/RV" not in field,
                     "Use plain text fields without passwords, comb formatting or file selection.")
            limit = field.get("/MaxLen", 512)
            _require(isinstance(limit, int) and limit > 0)
            multiline = bool(flags & (1<<12))
            limit = min(limit,512)
            info.update(type="text", value=_field_text(value, limit, multiline),
                        maxLength=limit, multiline=multiline)
        else:
            _require(not flags & (1<<18 | 1<<21))
            exports, labels = _choices(field)
            _require(not value or value in exports)
            selected = "/V" in field and value in exports
            info.update(type="choice", unselected=not selected, options=labels,
                        value=labels[exports.index(value)] if selected else "")
    return info


def _inspect(doc):
    root = doc.root_object
    _require(1 <= len(doc.pages) <= MAX_PAGES, "Use a PDF with 1 to 400 pages.")
    pages, widgets, bounds = [], {}, []
    for index, page in enumerate(doc.pages):
        width, height, _ = _page(page)
        pages.append(dict(width=width, height=height))
        annots = page["/Annots"] if "/Annots" in page else ArrayObject()
        _require(isinstance(annots, ArrayObject))
        bounds.append({})
        for ref in annots:
            widget = ref.get_object()
            _require(widget.get("/Subtype") == "/Widget" and id(widget) not in widgets,
                     "Use visible form widgets without links or other annotations.")
            widgets[id(widget)] = index
            bounds[index][id(widget)] = _box(widget["/Rect"])
            _require(len(widgets) <= _MAX_FIELDS, "Use up to 200 form controls.")
    form = root["/AcroForm"] if "/AcroForm" in root else None
    fields, targets, names = [], {}, set()
    if form is not None:
        _require(not form.get("/SigFlags", 0), "Signed documents are not supported.")
        _require("/CO" not in form or not form["/CO"], "Calculated fields are not supported.")
        entries = form["/Fields"]
        _require(isinstance(entries, ArrayObject) and len(entries) <= _MAX_FIELDS)
        for i, ref in enumerate(entries):
            field = ref.get_object()
            _require("/Parent" not in field and field["/T"] not in names)
            names.add(field["/T"])
            ident = f"f{i}"
            if field["/FT"] == "/Btn" and field.get("/Ff",0) & (1<<15):
                rows, options = _radio_group(field, doc, widgets, ident, bounds)
                fields.extend(rows)
                targets[ident] = field, options, rows[0]
                continue
            widget = field
            if "/Kids" in field:
                kids = field["/Kids"]
                _require(isinstance(kids, ArrayObject) and len(kids) == 1)
                widget = kids[0].get_object()
                if field["/FT"] == "/Ch":
                    _require(not {"/Opt","/I","/TI","/DV"}.intersection(widget),
                             "List settings must belong to the parent field.")
                _require(widget["/Parent"] is field and not {"/FT","/T","/V","/Ff","/Kids"}.intersection(widget))
            _require(id(widget) in widgets)
            index = widgets.pop(id(widget))
            info = _field(field, widget, doc.pages[index], index, ident)
            fields.append(info)
            targets[ident] = field, widget, info
    _require(not widgets)
    return dict(pages=pages, fields=fields), targets


def _reader(data):
    _require(type(data) is bytes and len(data) <= LIMIT and data.startswith(b"%PDF-"),
             "Choose a PDF up to 8 MiB.")
    reader = PdfReader(io.BytesIO(data), strict=True)
    _require(not reader.is_encrypted, "Encrypted PDFs are not supported.")
    _validate_tree(reader.root_object)
    return reader


def inspect_pdf(data):
    try:
        return _inspect(_reader(data))[0]
    except _Refusal:
        raise
    except Exception:
        raise ValueError("Unsupported or malformed PDF form.") from None


def _wrap_lines(text, columns):
    # Keep explicit blank lines and all spaces. Soft wraps affect only the appearance.
    for part in text.split("\n"):
        start = 0
        while len(part)-start > columns:
            end = start+columns
            # Spaces at the right edge have no ink. Keep them with the preceding
            # word so a full-width word does not force the next one to split.
            if part[end] == " ":
                while end < len(part) and part[end] == " ":
                    end += 1
                yield part[start:end]
                start = end
                if start == len(part):
                    break
                continue
            space = part.rfind(" ", start+1, end)
            stop = space+1 if space >= 0 else end
            yield part[start:stop]
            start = stop
        else:
            yield part[start:]


def _fit_lines(width, height, text):
    for size in range(12, 3, -1):
        columns = int(width*.94 / (.6*size))
        if columns < 1:
            continue
        lines = list(_wrap_lines(text, columns))
        if 1.25*size*len(lines) <= height*.96:
            return size, lines
    raise _Refusal("Multiline text does not fit. Shorten it or remove extra line breaks.")


def _appearance(width, height, signature=False):
    font = Dict({Name("/Type"): Name("/Font"), Name("/Subtype"): Name("/Type1"),
                 Name("/BaseFont"): Name("/Courier-Oblique" if signature else "/Courier"),
                 Name("/Encoding"): Name("/WinAnsiEncoding")})
    resources = Dict({Name("/Font"): Dict({Name("/LanesText"): font})})
    stream = DecodedStreamObject()
    stream.update({Name("/Type"): Name("/XObject"), Name("/Subtype"): Name("/Form"),
                   Name("/BBox"): RectangleObject([0,0,width,height]), Name("/Resources"): resources})
    return stream


def _apply_list(writer, field, widget, value, changed):
    exports, labels = _choices(field)
    _require(type(value) is list and len(value) <= len(labels)
             and all(type(label) is str and label in labels for label in value)
             and len(set(value)) == len(value), "Choose distinct options from the list.")
    indices = sorted(labels.index(label) for label in value)
    if changed or (indices and isinstance(field["/V"], ArrayObject)):
        if indices:
            field[Name("/V")] = ArrayObject([Text(exports[i]) for i in indices])
        else:
            field.pop("/V", None)
    if indices:
        field[Name("/I")] = ArrayObject([NumberObject(i) for i in indices])
    else:
        field.pop("/I", None)
    field.pop("/TI", None)
    left, bottom, right, top = _box(widget["/Rect"])
    width, height = right-left, top-bottom
    lines, selected, pitch, size = _list_rows(width, height, labels, indices)
    stream = _appearance(width, height)
    commands = [f"q 1 g 0 0 {width:.4f} {height:.4f} re f"]
    for i, label in enumerate(lines):
        y = height-(i+1)*pitch
        if i in selected:
            commands.append(f"0.08 0.25 0.58 rg 0 {y:.4f} {width:.4f} {pitch:.4f} re f 1 g")
        else:
            commands.append("0 g")
        baseline = y+(pitch-size*.55)/2
        commands.append(f"BT /LanesText {size:.4f} Tf {width*.03:.4f} {baseline:.4f} Td "
                        f"<{label.encode('ascii').hex()}> Tj ET")
    commands.append("Q")
    stream.set_data(" ".join(commands).encode("ascii"))
    widget[Name("/AP")] = Dict({Name("/N"): writer._add_object(stream)})
    widget.pop("/AS", None)


def _text_stream(width, height, text, signature=False, *, multiline=False):
    # A fixed-width standard PDF font allows a conservative fit without
    # executing original appearance instructions or guessing font metrics.
    size = min(36 if signature else 12, height*.72, width*.94/(.6*max(len(text),1)))
    _require(multiline or not text or size >= 4, "The text does not fit. Use shorter text or a larger box.")
    stream = _appearance(width, height, signature)
    x, y = width*.03, (height-size*.55)/2
    lines = [text]
    if multiline and text:
        size, lines = _fit_lines(width, height, text)
        y = height*.98 - size*.9
    commands = [f"q BT /LanesText {size:.4f} Tf 0 g {x:.4f} {y:.4f} Td"]
    for i, line in enumerate(lines):
        if i:
            commands.append(f"0 {-1.25*size:.4f} Td")
        commands.append(f"<{line.encode('ascii').hex()}> Tj")
    commands.append("ET Q")
    stream.set_data(" ".join(commands).encode("ascii"))
    return stream


def _apply(writer, field, widget, info, value, *, changed):
    if info["type"] == "radio":
        if changed:
            options = widget
            _require(type(value) is str and value in options, "Select one listed radio button.")
            field[Name("/V")] = options[value][1]
            for option, (child, on) in options.items():
                child[Name("/AS")] = on if option == value else Name("/Off")
        return
    if info["type"] == "checkbox":
        _require(type(value) is bool, "A checkbox must be true or false.")
        states = widget["/AP"]["/N"]
        state = next(k for k in states if k != "/Off") if value else Name("/Off")
        field[Name("/V")] = state
        widget[Name("/AS")] = state
        return
    if info.get("multiple"):
        return _apply_list(writer, field, widget, value, changed)
    multiline = info.get("multiline", False)
    value = _field_text(value, info.get("maxLength",512), multiline)
    stored = value.replace("\n", "\r") if multiline else value
    if info["type"] == "choice":
        if not changed and info["unselected"]:
            # An unselected list need not have a blank option. A stale
            # selection index must not make it display a value anyway.
            field.pop("/I", None)
        else:
            _require(value in info["options"], "Select a listed option.")
            exports, labels = _choices(field)
            index = labels.index(value)
            stored = exports[index]
            field[Name("/I")] = ArrayObject([NumberObject(index)])
    if changed:
        field[Name("/V")] = Text(stored)
    l, b, r, t = _box(widget["/Rect"])
    appearance = _text_stream(r-l, t-b, value, multiline=multiline)
    # Replace only this widget's appearance. A source stream may be shared.
    widget[Name("/AP")] = Dict({Name("/N"): writer._add_object(appearance)})
    widget.pop("/AS", None)


def _mark(writer, mark, fields):
    _require(isinstance(mark, dict) and set(mark) == {"page","x","y","w","h","text"})
    index, text = mark["page"], mark["text"]
    _require(type(index) is int and 0 <= index < len(writer.pages))
    _require(_printable(text, 80) and text.strip(), "Enter 1 to 80 printable English characters.")
    x, y, w, h = (mark[k] for k in ("x","y","w","h"))
    _require(all(type(n) in (float, int) and 0 <= n <= 1 for n in (x,y,w,h))
             and w >= .02 and h >= .01 and x+w <= 1 and y+h <= 1,
             "Place the whole signature box on the page.")
    for field in fields:
        if field["page"] == index:
            _require(x+w <= field["x"] or x >= field["x"]+field["w"] or
                     y+h <= field["y"] or y >= field["y"]+field["h"],
                     "Place the typed mark outside form fields.")
    page = writer.pages[index]
    width, height, (a,b,c,d,e,f) = _page(page)
    left, bottom = x*width, (1-y-h)*height
    layer = PageObject.create_blank_page(width=w*width, height=h*height)
    stream = _text_stream(w*width, h*height, text, True)
    layer[Name("/Resources")] = stream["/Resources"]
    layer[Name("/Contents")] = stream
    page.merge_transformed_page(layer, (a,b,c,d,e+a*left+c*bottom,f+b*left+d*bottom))


def fill_pdf(data, values, mark=None):
    """Write a new PDF with interactive fields and an optional visual mark only."""
    try:
        return _fill(data, values, mark)
    except _Refusal:
        raise
    except Exception:
        raise ValueError("Cannot write this PDF. Check the form and the 8 MiB limit.") from None


def _fill(data, values, mark):
    reader = _reader(data)
    source, _ = _inspect(reader)
    _require(type(values) is dict and len(values) <= _MAX_FIELDS)
    writer = PdfWriter(clone_from=reader)
    info, targets = _inspect(writer)
    _require(info == source and values.keys() <= targets.keys(), "Check the selected form fields.")
    if targets:
        form = writer.root_object["/AcroForm"]
        # The source appearance is not evidence of the field's current value.
        # Rebuild every text and choice widget, even blanks and untouched fields.
        for ident, (field, widget, item) in targets.items():
            if item["type"] == "checkbox" and ident not in values:
                continue
            _apply(writer, field, widget, item, values.get(ident, item["value"]), changed=ident in values)
        form[Name("/NeedAppearances")] = BooleanObject(False)
        writer.compress_identical_objects(remove_duplicates=False, remove_unreferenced=True)
    if mark is not None:
        _mark(writer, mark, info["fields"])
    result = LimitedBuffer()
    writer.write(result)
    return result.getvalue()
