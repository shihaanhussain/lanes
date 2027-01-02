"""Generated in-memory AcroForms. No user files, renderer or signing keys."""
import io
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ArrayObject as A, DictionaryObject as D, NameObject as N,
                           NumberObject as I, TextStringObject as T, ContentStream,
                           RectangleObject as Box, DecodedStreamObject, BooleanObject)
from pdf_forms import inspect_pdf, fill_pdf, LIMIT


def sample(rotation=0, plain=False, tweak=None):
    writer = PdfWriter()
    page = writer.add_blank_page(420, 640)
    page.cropbox = Box([10,20,410,620])
    page.rotate(rotation)
    form = D({N("/Fields"): A()})
    widgets = A()
    def state(content):
        stream = DecodedStreamObject()
        stream.update({N("/Type"): N("/XObject"), N("/Subtype"): N("/Form"),
                       N("/BBox"): Box([0,0,20,20])})
        stream.set_data(content)
        return writer._add_object(stream)
    if not plain:
        page[N("/Annots")] = widgets
        writer.root_object[N("/AcroForm")] = writer._add_object(form)
        for i, (kind, label) in enumerate([("/Tx","Client"),("/Btn","Accept"),("/Ch","Plan")]):
            field = D({N("/FT"): N(kind), N("/T"): T(label)})
            ref = writer._add_object(field)
            form["/Fields"].append(ref)
            if kind == "/Tx":
                field[N("/MaxLen")] = I(18)
                widget = D({N("/Parent"): ref})
                ref = writer._add_object(widget)
                field[N("/Kids")] = A([ref])
            else:
                widget = field
            widgets.append(ref)
            widget.update({N("/Subtype"): N("/Widget"), N("/F"): I(4),
                           N("/Rect"): Box([50,530-40*i,70 if i == 1 else 250,550-40*i])})
            if kind == "/Btn":
                field[N("/AP")] = D({N("/N"): D({N("/Off"): state(b""),
                                       N("/On"): state(b"2 2 16 16 re f")})})
                field[N("/AS")] = field[N("/V")] = N("/Off")
            if kind == "/Ch":
                field[N("/Ff")] = I(1<<17)
                field[N("/Opt")] = A([T("Basic"), T("Plus")])
    if tweak:
        tweak(writer, form, widgets)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


MARK = dict(page=0, x=.20, y=.65, w=.40, h=.07, text="A (Test)")


def notes(value="", limit=512, rect=(50, 300, 350, 430), flags=0, rich=False):
    def configure(writer, form, widgets):
        widget = widgets[0].get_object()
        widget[N("/Rect")] = Box(rect)
        field = widget["/Parent"]
        field.update({N("/Ff"): I((1 << 12) | flags), N("/MaxLen"): I(limit), N("/V"): T(value)})
        if rich:
            field[N("/RV")] = T("Styled")
    return sample(tweak=configure)


def appearance_lines(data):
    # Read the generated horizontal text commands, independently of the field value.
    pdf = PdfReader(io.BytesIO(data), strict=True)
    stream = pdf.pages[0]["/Annots"][0].get_object()["/AP"]["/N"]
    lines = []
    y = leading = 0
    for args, op in ContentStream(stream, pdf).operations:
        if op == b"BT":
            y = 0
        elif op == b"Tm":
            y = float(args[5])
        elif op in (b"Td", b"TD"):
            y += float(args[1])
            if op == b"TD":
                leading = -float(args[1])
        elif op == b"TL":
            leading = float(args[0])
        elif op == b"T*":
            y -= leading
        elif op == b"Tj" and args[0]:
            lines.append((str(args[0]), y))
    return lines


def radio_sample(selected=None, options=("Day", "Night", "Auto"), tweak=None):
    def configure(writer, form, widgets):
        parent = D({N("/FT"): N("/Btn"), N("/T"): T("Schedule"),
                    N("/Ff"): I(1 << 15), N("/Kids"): A()})
        ref = writer._add_object(parent)
        form["/Fields"].append(ref)
        if selected is not None:
            parent[N("/V")] = N("/"+selected)
        # Reuse the sample checkbox's Form XObjects but give each widget its own states.
        states = widgets[1].get_object()["/AP"]["/N"]
        for i, option in enumerate(options):
            x, y = 40+32*(i%10), 390-28*(i//10)
            normal = D({N("/Off"): states.raw_get("/Off"), N("/"+option): states.raw_get("/On")})
            child = D({N("/Subtype"): N("/Widget"), N("/Parent"): ref, N("/F"): I(4),
                       N("/Rect"): Box([x,y,x+20,y+20]), N("/AP"): D({N("/N"): normal}),
                       N("/AS"): N("/"+option if option == selected else "/Off")})
            child_ref = writer._add_object(child)
            parent["/Kids"].append(child_ref)
            widgets.append(child_ref)
        if tweak:
            tweak(writer, parent, widgets)
    return sample(tweak=configure)


def multi_choice(value=None, indices=None, *, flags=0, options=None, rect=(50, 250, 350, 450)):
    def configure(writer, form, widgets):
        field = widgets[2].get_object()
        field[N("/Ff")] = I((1 << 21) | flags)
        field[N("/Rect")] = Box(rect)
        field[N("/Opt")] = options if options is not None else A([
            A([T("id-Z"), T("Standard")]), T("Trial"), A([T("id-A"), T("Premium")])])
        if value is not None:
            field[N("/V")] = value
        if indices is not None:
            field[N("/I")] = indices
    return sample(tweak=configure)


class MultipleChoice(unittest.TestCase):
    def test_read_and_edit(self):
        src = multi_choice(A([T("id-Z"), T("Trial")]), A([I(0), I(1)]))
        field = inspect_pdf(src)["fields"][2]
        self.assertEqual(field["type"], "choice")
        self.assertIs(field["multiple"], True)
        self.assertEqual(field["options"], ["Standard", "Trial", "Premium"])
        self.assertEqual(field["value"], ["Standard", "Trial"])
        self.assertNotIn("id-", repr(field))
        for edits, labels, codes, indices in (
            ({"f1": True}, ["Standard", "Trial"], ["id-Z", "Trial"], [0, 1]),
            ({"f2": ["Premium", "Standard"]}, ["Standard", "Premium"], ["id-Z", "id-A"], [0, 2]),
            ({"f2": ["Premium"]}, ["Premium"], ["id-A"], [2]),
            ({"f2": []}, [], [], []),
        ):
            with self.subTest(edits=edits):
                saved = fill_pdf(src, edits)
                widget = PdfReader(io.BytesIO(saved), strict=True).pages[0]["/Annots"][2].get_object()
                self.assertEqual(inspect_pdf(saved)["fields"][2]["value"], labels)
                self.assertEqual(widget["/Opt"], [["id-Z", "Standard"], "Trial", ["id-A", "Premium"]])
                if codes:
                    self.assertIsInstance(widget["/V"], A)
                    self.assertEqual(widget["/V"], codes)
                    self.assertEqual(widget["/I"], indices)
                else:
                    self.assertNotIn("/V", widget)
                    self.assertNotIn("/I", widget)
                self.assertEqual(inspect_pdf(fill_pdf(saved, {"f0": "Edit"}))["fields"][2]["value"], labels)
        self.assertEqual(inspect_pdf(src)["fields"][2]["value"], ["Standard", "Trial"])

    def test_missing_indices_and_optional_values(self):
        for raw, expected in ((None, []), (A(), []), (T("id-A"), ["Premium"]),
                              (A([T("Trial"), T("id-A")]), ["Trial", "Premium"])):
            with self.subTest(value=raw):
                source = multi_choice(raw)
                self.assertEqual(inspect_pdf(source)["fields"][2]["value"], expected)
                saved = fill_pdf(source, {"f0": "Other"})
                self.assertEqual(inspect_pdf(saved)["fields"][2]["value"], expected)

    def test_invalid_selection_payloads(self):
        source = multi_choice()
        for raw in ("Standard", None, True, 1, {"Trial": True}, ["id-Z"], ["Unknown"],
                    ["Trial", "Trial"], [1], [None], [[]], ["Standard", "Trial", "Premium", "Trial"]):
            with self.subTest(value=raw):
                self.assertRaises(ValueError, fill_pdf, source, {"f2": raw})
        self.assertRaises(ValueError, fill_pdf, sample(), {"f2": ["Basic"]})

    def test_contradictory_or_malformed_source(self):
        single = T("id-Z")
        pair = A([single, T("id-A")])
        for value, indices in (
            (None, A([I(1)])), (single, A([I(2)])), (pair, A([I(0)])),
            (pair, A([I(0), I(0)])), (pair, A([I(2), I(0)])),
            (pair, A([I(0), I(3)])), (single, A([I(-1)])), (single, I(0)),
            (single, A([T("0")])), (single, A([BooleanObject(False)])),
            (A([single, single]), None), (T("Standard"), None),
            (A([T("unknown")]), None), (A([I(1)]), None), (N("/Trial"), None),
        ):
            with self.subTest(value=value, indices=indices):
                source = multi_choice(value, indices)
                self.assertRaises(ValueError, inspect_pdf, source)
                self.assertRaises(ValueError, fill_pdf, source, {"f2": ["Trial"]})

    def test_clear_narrow_list(self):
        options = A([T(str(i)) for i in range(8)])
        source = multi_choice(T("1"), rect=(50,250,80,270), options=options)
        cleared = fill_pdf(source, {"f2":[]})
        field = PdfReader(io.BytesIO(cleared)).pages[0]["/Annots"][2].get_object()
        self.assertNotIn("/I",field)
        self.assertNotIn("/V",field)
        self.assertEqual(inspect_pdf(cleared)["fields"][2]["value"], [])
        restored = fill_pdf(cleared, {"f2":["1"]})
        self.assertEqual(inspect_pdf(restored)["fields"][2]["value"], ["1"])

    def test_short_list_and_order(self):
        opts = A([T(str(i)) for i in range(10)])
        source = multi_choice(A([T("9"), T("1")]), options=opts, rect=(50,250,250,285))
        updated = fill_pdf(source, {"f0":"Other"})
        choice = PdfReader(io.BytesIO(updated)).pages[0]["/Annots"][2].get_object()
        self.assertEqual(choice["/I"], [1,9])
        self.assertEqual(choice["/V"], ["1","9"])
        self.assertEqual(choice["/Opt"], opts)
        self.assertEqual(inspect_pdf(updated)["fields"][2]["value"], ["1","9"])
        self.assertEqual(inspect_pdf(fill_pdf(updated, {"f2":[]}))["fields"][2]["value"], [])
        self.assertRaises(ValueError, fill_pdf, source, {"f2":list(map(str,range(10)))})
        self.assertRaises(ValueError, inspect_pdf, multi_choice(rect=(50,250,51,251)))

    def test_split_list_owner(self):
        def split(writer, form, widgets):
            parent = widgets[2]
            field = parent.get_object()
            field[N("/Ff")] = I(1<<21)
            field[N("/Rect")] = Box([50,250,250,350])
            child = D({N("/Parent"):parent})
            for name in ("/Rect", "/F", "/Subtype"):
                child[N(name)] = field.pop(name)
            if conflict:
                child[N(conflict)] = A([T("Other")]) if conflict == "/Opt" else I(1)
            widgets[2] = writer._add_object(child)
            field[N("/Kids")] = A([widgets[2]])
        for conflict in (None, "/Opt", "/I", "/TI", "/DV"):
            data = sample(tweak=split)
            if conflict:
                self.assertRaises(ValueError, inspect_pdf, data)
            else:
                self.assertEqual(inspect_pdf(fill_pdf(data, {"f2":["Plus"]}))["fields"][2]["value"], ["Plus"])

    def test_flags_and_capacity(self):
        for source in (multi_choice(flags=1 << 17), multi_choice(flags=1 << 18),
                       multi_choice(options=A([T(str(i)) for i in range(101)])),
                       multi_choice(options=A([T("Trial"), A([T("x"), T("Trial")])])),
                       multi_choice(options=A([T("Trial"), A([T("Trial"), T("Other")])]))):
            self.assertRaises(ValueError, inspect_pdf, source)
            self.assertRaises(ValueError, fill_pdf, source, {})
        tiny = multi_choice(rect=(50, 250, 51, 251))
        self.assertRaises(ValueError, fill_pdf, tiny, {"f2": ["Standard", "Premium"]})


class RadioGroups(unittest.TestCase):
    def test_invisible_or_obscured_controls(self):
        def same_stream(w, parent, widgets):
            states = widgets[3].get_object()["/AP"]["/N"]
            states[N("/Day")] = states.raw_get("/Off")
        def overlap(w, parent, widgets):
            widgets[3].get_object()[N("/Rect")] = widgets[1].get_object()["/Rect"]
        for tweak in (same_stream, overlap):
            source = radio_sample(tweak=tweak)
            self.assertRaises(ValueError, inspect_pdf, source)
            self.assertRaises(ValueError, fill_pdf, source, {"f3":"Day"})
        def touching(w, parent, widgets):
            widgets[3].get_object()[N("/Rect")] = Box([70,490,90,510])
        self.assertEqual(inspect_pdf(radio_sample(tweak=touching))["fields"][3]["option"], "Day")

    def test_change_and_reopen(self):
        source = radio_sample("Day")
        for selected in ("Day", "Auto", "Night"):
            with self.subTest(selected=selected):
                result = fill_pdf(source, {"f3":selected, "f1":True})
                fields = inspect_pdf(result)["fields"]
                self.assertIs(fields[1]["value"], True)
                rows = fields[3:]
                self.assertEqual([r["option"] for r in rows], ["Day","Night","Auto"])
                self.assertEqual(len({r["x"] for r in rows}), 3)
                for row in rows:
                    self.assertEqual((row["type"], row["id"], row["label"], row["page"], row["value"]),
                                     ("radio", "f3", "Schedule", 0, selected))
                doc = PdfReader(io.BytesIO(result), strict=True)
                parent = doc.root_object["/AcroForm"]["/Fields"][3].get_object()
                self.assertIsInstance(parent["/V"], N)
                self.assertEqual(parent["/V"], "/"+selected)
                for option, ref in zip(("Day","Night","Auto"), parent["/Kids"], strict=True):
                    widget = ref.get_object()
                    self.assertIs(widget["/Parent"], parent)
                    self.assertNotIn("/V", widget)
                    self.assertIsInstance(widget["/AS"], N)
                    self.assertEqual(widget["/AS"], "/"+option if selected == option else "/Off")
                    self.assertEqual(set(widget["/AP"]["/N"]), {"/Off","/"+option})
                source = result

    def test_unselected(self):
        for initial in (None, "Off"):
            source = radio_sample(initial)
            untouched = fill_pdf(source, {"f0":"New"})
            self.assertEqual([r["value"] for r in inspect_pdf(untouched)["fields"][3:]], [""]*3)
            doc = PdfReader(io.BytesIO(untouched), strict=True)
            parent = doc.root_object["/AcroForm"]["/Fields"][3].get_object()
            self.assertEqual(parent.get("/V"), None if initial is None else "/Off")
            self.assertTrue(all(ref.get_object()["/AS"] == "/Off" for ref in parent["/Kids"]))
            edited = fill_pdf(untouched, {"f3":"Night"})
            self.assertEqual(inspect_pdf(edited)["fields"][3]["value"], "Night")

    def test_reject_invalid_edits_and_mark_on_any_widget(self):
        source = radio_sample("Night")
        for invalid in ("Unknown", "/Day", "Off", "", False, 1, None, ["Night"]):
            self.assertRaises(ValueError, fill_pdf, source, {"f3":invalid})
        for row in inspect_pdf(source)["fields"][3:]:
            self.assertRaises(ValueError, fill_pdf, source, {}, {**MARK,"x":row["x"],"y":row["y"]})

    def test_size_and_duplicate_states(self):
        for n in (2, 100):
            source = radio_sample(options=[f"Item{i}" for i in range(n)])
            self.assertEqual(len(inspect_pdf(source)["fields"]), 3+n)
        for options in ((), ("Day",), ("Day","Day"), ("Day","Off"), [f"Item{i}" for i in range(101)]):
            source = radio_sample(options=options)
            self.assertRaises(ValueError, inspect_pdf, source)
            self.assertRaises(ValueError, fill_pdf, source, {})

    def test_invalid_group(self):
        def mutate(key, val, child=False):
            def apply(writer, parent, widgets):
                obj = widgets[-1].get_object() if child else parent
                obj[N(key)] = val
            return apply
        def split_page(writer, parent, widgets):
            page = writer.add_blank_page(420, 640)
            page[N("/Annots")] = A([widgets.pop()])
        for tweak in (
            split_page, mutate("/Opt", A([T("A"),T("B"),T("C")])),
            mutate("/V", N("/Night")), mutate("/V", N("/Off")), mutate("/V", T("/Day")),
            mutate("/V", N("/Unknown")), mutate("/AS", N("/Auto"), True),
            mutate("/AS", T("/Off"), True), mutate("/F", I(2), True), mutate("/V", N("/Off"), True),
            mutate("/Ff", I((1<<15)|(1<<16))), mutate("/Ff", I((1<<15)|(1<<25))),
            lambda w,p,a: p.pop("/V"),
            lambda w,p,a: a[-1].get_object().pop("/AS"),
            lambda w,p,a: a[-1].get_object().update({N("/Parent"):a[1]}),
            lambda w,p,a: a[-1].get_object()["/AP"]["/N"].pop("/Off"),
            lambda w,p,a: a[-1].get_object()["/AP"]["/N"].update({N("/Auto"):T("wrong")}),
        ):
            with self.subTest(tweak=tweak):
                source = radio_sample("Day", tweak=tweak)
                self.assertRaises(ValueError, inspect_pdf, source)
                self.assertRaises(ValueError, fill_pdf, source, {})


class Forms(unittest.TestCase):
    def test_multiline_roundtrip(self):
        original = "First\r\nSecond\rThird\n"
        data = notes(original, limit=600)
        field = inspect_pdf(data)["fields"][0]
        self.assertEqual(field["type"], "text")
        self.assertTrue(field["multiline"])
        self.assertEqual(field["maxLength"], 512)
        self.assertEqual(field["value"], "First\nSecond\nThird\n")
        untouched = fill_pdf(data, {"f1": True, "f2": "Plus"})
        self.assertEqual(PdfReader(io.BytesIO(untouched)).get_fields()["Client"]["/V"], original)
        edited = fill_pdf(untouched, {"f0": "One\n\nTwo\nThree"})
        self.assertEqual(PdfReader(io.BytesIO(edited)).get_fields()["Client"]["/V"], "One\r\rTwo\rThree")
        self.assertEqual([f["value"] for f in inspect_pdf(edited)["fields"]], ["One\n\nTwo\nThree", True, "Plus"])
        lines = appearance_lines(edited)
        self.assertEqual([text for text, y in lines], ["One", "Two", "Three"])
        first, second, third = [y for text, y in lines]
        self.assertGreater(second, third)
        self.assertAlmostEqual(first - second, 2 * (second - third), delta=.01)
        cleared = fill_pdf(edited, {"f0": ""})
        self.assertEqual(inspect_pdf(cleared)["fields"][0]["value"], "")
        self.assertEqual(appearance_lines(cleared), [])

    def test_wrap_space_exactly_at_boundary(self):
        source = notes(rect=(50, 100, 63, 111))
        for text in ("Hello world", "Hello world ", "Hello  world"):
            filled = fill_pdf(source, {"f0": text})
            self.assertEqual([v.rstrip() for v,y in appearance_lines(filled)], ["Hello","world"])
            self.assertEqual(inspect_pdf(filled)["fields"][0]["value"], text)

    def test_multiline_wrap_without_truncation(self):
        data = notes(rect=(50, 100, 130, 430))
        word = "A(B)\\C" * 17
        filled = fill_pdf(data, {"f0": word})
        lines = appearance_lines(filled)
        self.assertGreater(len(lines), 1)
        self.assertEqual("".join(text for text, y in lines), word)
        self.assertTrue(all(a[1] > b[1] for a,b in zip(lines, lines[1:])))
        self.assertEqual(inspect_pdf(filled)["fields"][0]["value"], word)
        self.assertRaises(ValueError, fill_pdf, data, {"f0": "a\n" * 200})

    def test_multiline_limits(self):
        data = notes(limit=5)
        self.assertEqual(inspect_pdf(fill_pdf(data, {"f0": "ab\ncd"}))["fields"][0]["value"], "ab\ncd")
        for bad in ("ab\ncde", "a\tb", "a\x00b", "a\fb", "a\x7fb"):
            with self.subTest(value=bad):
                self.assertRaises(ValueError, fill_pdf, data, {"f0": bad})
                self.assertRaises(ValueError, inspect_pdf, notes(bad, limit=5))
        self.assertRaises(ValueError, fill_pdf, notes(limit=600), {"f0": "x"*513})
        self.assertRaises(ValueError, inspect_pdf, notes("x"*513, limit=600))
        for unsafe in (notes(flags=1<<13), notes(flags=1<<25), notes(rich=True)):
            self.assertRaises(ValueError, inspect_pdf, unsafe)
            self.assertRaises(ValueError, fill_pdf, unsafe, {"f0": "line\nline"})
        self.assertRaises(ValueError, fill_pdf, sample(), {"f0": "one\ntwo"})

    def test_roundtrip(self):
        data = sample()
        fields = inspect_pdf(data)["fields"]
        self.assertEqual([f["type"] for f in fields], ["text", "checkbox", "choice"])
        self.assertEqual(fields[0]["maxLength"], 18)
        self.assertEqual(fields[2]["options"], ["Basic","Plus"])
        self.assertAlmostEqual(fields[0]["x"], .1)
        self.assertAlmostEqual(fields[0]["y"], 70/600)
        values = dict(f0="A ) Tj ( B", f1=True, f2="Plus")
        output = fill_pdf(data, values, MARK)
        self.assertEqual([f["value"] for f in inspect_pdf(output)["fields"]], list(values.values()))
        reader = PdfReader(io.BytesIO(output), strict=True)
        widgets = [w.get_object() for w in reader.pages[0]["/Annots"]]
        self.assertIn(values["f0"].encode().hex().encode(), widgets[0]["/AP"]["/N"].get_data())
        self.assertEqual(widgets[1]["/AS"], "/On")
        self.assertEqual(widgets[2]["/I"], [1])
        self.assertIn(MARK["text"], reader.pages[0].extract_text())
        revised = fill_pdf(output, {"f1":False})
        self.assertEqual([f["value"] for f in inspect_pdf(revised)["fields"]], [values["f0"],False,"Plus"])
        self.assertFalse(inspect_pdf(data)["fields"][1]["value"])

    def test_choice_export_pairs(self):
        options = A([A([T("key-01"), T("Basic")]), T("Trial"), A([T("key-02"), T("Plus")])])
        def paired(writer, form, widgets):
            widgets[2].get_object().update({N("/Opt"): options, N("/V"): T("key-01"),
                                             N("/I"): A([I(2)])})  # stale index
        source = sample(tweak=paired)
        info = inspect_pdf(source)["fields"][2]
        self.assertEqual(info["value"], "Basic")
        self.assertEqual(info["options"], ["Basic", "Trial", "Plus"])
        self.assertNotIn("key-", repr(info))
        self.assertRaises(ValueError, fill_pdf, source, {"f2": "key-02"})
        for updates, export, label, index in (({"f1": True}, "key-01", "Basic", 0),
                                               ({"f2": "Trial"}, "Trial", "Trial", 1),
                                               ({"f2": "Plus"}, "key-02", "Plus", 2)):
            with self.subTest(label=label):
                result = fill_pdf(source, updates)
                doc = PdfReader(io.BytesIO(result), strict=True)
                widget = doc.pages[0]["/Annots"][2].get_object()
                self.assertEqual(widget["/Opt"], options)
                self.assertEqual(widget["/V"], export)
                self.assertEqual(widget["/I"], [index])
                appearance = widget["/AP"]["/N"].get_data()
                self.assertIn(b"<"+label.encode().hex().encode()+b"> Tj", appearance)
                self.assertNotIn(b"key-".hex().encode(), appearance)
                self.assertEqual(inspect_pdf(result)["fields"][2]["value"], label)

    def test_choice_pair_unselected(self):
        def paired(writer, form, widgets):
            widgets[2].get_object().update({N("/Opt"): A([A([T("key-01"), T("Basic")])]),
                                             N("/I"): A([I(0)])})
        source = sample(tweak=paired)
        self.assertEqual(inspect_pdf(source)["fields"][2]["value"], "")
        result = fill_pdf(source, {"f0": "Client"})
        widget = PdfReader(io.BytesIO(result), strict=True).pages[0]["/Annots"][2].get_object()
        self.assertNotIn("/V", widget)
        self.assertNotIn("/I", widget)
        self.assertIn(b"<> Tj", widget["/AP"]["/N"].get_data())

    def test_blank_and_absent_choice(self):
        for explicit in (False, True):
            def blank(writer, form, widgets):
                field = widgets[2].get_object()
                field[N("/Opt")] = A([A([T("one"), T("One")]), T("")])
                field[N("/I")] = A([I(0)])
                if explicit:
                    field[N("/V")] = T("")
            source = sample(tweak=blank)
            for updates in ({"f0":"Edit"}, {"f2":""}):
                selected = explicit or "f2" in updates
                output = fill_pdf(source, updates)
                choice = PdfReader(io.BytesIO(output)).pages[0]["/Annots"][2].get_object()
                self.assertEqual(choice.get("/I"), [1] if selected else None)
                self.assertEqual("/V" in choice, selected)
                self.assertEqual(inspect_pdf(output)["fields"][2]["unselected"], not selected)

    def test_empty_export_label_and_ambiguous_options(self):
        def source(options):
            return sample(tweak=lambda w,f,a: a[2].get_object().update({N("/Opt"): options}))
        data = source(A([T("Plus"), A([T(""), T("Default")])]))
        updated = fill_pdf(data, {"f2":"Default"})
        again = fill_pdf(updated, {"f0":"Edit"})
        self.assertEqual(inspect_pdf(again)["fields"][2]["value"], "Default")
        for options in (A([T("A B"), T("A  B")]), A([T(""), T("(Blank)")]),
                        A([A([T("X"), T("")])])):
            self.assertRaises(ValueError, inspect_pdf, source(options))

    def test_invalid_choice_pairs(self):
        valid = A([T("key"), T("Basic")])
        for bad in (A(), A([T("key2")]), A([T("key2"), T("Other"), T("extra")]),
                    A([I(1), T("Other")]), A([T("key2"), N("/Other")]),
                    A([T("key"), T("Other")]), A([T("key2"), T("Basic")]),
                    T("key"), T("Basic")):
            with self.subTest(bad=bad):
                source = sample(tweak=lambda w,f,a: a[2].get_object().update({N("/Opt"): A([valid, bad])}))
                self.assertRaises(ValueError, inspect_pdf, source)
                self.assertRaises(ValueError, fill_pdf, source, {})
        # The saved value must be an export key, even if it matches a visible label.
        source = sample(tweak=lambda w,f,a: a[2].get_object().update({N("/Opt"): A([valid]), N("/V"): T("Basic")}))
        self.assertRaises(ValueError, inspect_pdf, source)
        self.assertRaises(ValueError, fill_pdf, source, {})

    def test_stale_appearances(self):
        for populated in (True, False):
            for need in (True, False):
                def stale(writer, form, widgets):
                    form[N("/NeedAppearances")] = BooleanObject(need)
                    old = DecodedStreamObject()
                    old.set_data(b"BT (Obsolete) Tj ET")
                    ap = writer._add_object(D({N("/N"): writer._add_object(old)}))
                    for i in (0, 2):
                        widgets[i].get_object()[N("/AP")] = ap
                    widgets[2].get_object()[N("/I")] = A([I(0)])
                    if populated:
                        form["/Fields"][0].get_object()[N("/V")] = T("Valid")
                        widgets[2].get_object()[N("/V")] = T("Plus")
                data = fill_pdf(sample(tweak=stale), {"f1": True})
                self.assertNotIn(b"Obsolete", data)
                doc = PdfReader(io.BytesIO(data), strict=True)
                self.assertIs(doc.root_object["/AcroForm"]["/NeedAppearances"].value, False)
                annotations = doc.pages[0]["/Annots"]
                for i, value in ((0, "Valid"), (2, "Plus")):
                    expected = value if populated else ""
                    stream = annotations[i].get_object()["/AP"]["/N"].get_data()
                    self.assertIn(b"<"+expected.encode().hex().encode()+b"> Tj", stream)
                self.assertEqual(annotations[2].get_object().get("/I"), [1] if populated else None)

    def test_rotated_mark(self):
        for angle in (0,90,180,270):
            data = sample(angle, plain=True)
            self.assertEqual(inspect_pdf(data)["pages"][0]["width"], 600 if angle%180 else 400)
            output = fill_pdf(data, {}, MARK)
            page = PdfReader(io.BytesIO(output)).pages[0]
            self.assertEqual(page.rotation, angle)
            self.assertIn(MARK["text"], page.extract_text())
        info = inspect_pdf(sample(90))["fields"][0]
        self.assertAlmostEqual(info["x"], 510/600)
        self.assertAlmostEqual(info["y"], .1)
        self.assertAlmostEqual(info["h"], .5)

    def test_values(self):
        data = sample()
        for values in ({"unknown":"x"}, {"f0":"a"*19}, {"f0":"a\nb"}, {"f0":"☃"},
                       {"f1":1}, {"f1":"true"}, {"f2":"Other"}, []):
            self.assertRaises(ValueError, fill_pdf, data, values)
        for change in (dict(x=-1), dict(page=True), dict(page=1), dict(h=0), dict(text=" "),
                       dict(y=.12), dict(w=float("nan")), dict(x=.95), dict(text="x"*81)):
            self.assertRaises(ValueError, fill_pdf, data, {}, {**MARK, **change})

    def test_unsupported(self):
        for tweak in (
            lambda w,f,a: w.encrypt("test"),
            lambda w,f,a: f.update({N("/XFA"): T("private")}),
            lambda w,f,a: f.update({N("/SigFlags"): I(1)}),
            lambda w,f,a: a[1].get_object().update({N("/FT"): N("/Sig")}),
            lambda w,f,a: a[1].get_object().update({N("/AA"): w._add_object(D())}),
            lambda w,f,a: w.root_object.update({N("/OpenAction"): D()}),
            lambda w,f,a: f["/Fields"].pop(),
            lambda w,f,a: a.append(a[1]),
            lambda w,f,a: a[2].get_object().update({N("/Rect"): Box([-1,0,5,5])}),
        ):
            source = sample(tweak=tweak)
            self.assertRaises(ValueError, inspect_pdf, source)
            self.assertRaises(ValueError, fill_pdf, source, {})
        self.assertRaises(ValueError, inspect_pdf, b"%PDF-"+bytes(LIMIT))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
