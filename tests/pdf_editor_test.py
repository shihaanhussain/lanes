"""Offline integration tests for the PDF bridge. Only synthetic in-memory files."""
from pathlib import Path
import io, base64, sys
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pypdf import PdfWriter, PdfReader
from pypdf.generic import (NameObject as N, TextStringObject as T, DictionaryObject as D,
                          ArrayObject as A, RectangleObject as R, NumberObject as I, DecodedStreamObject)
import pdf_editor as editor


def fixture():
    writer=PdfWriter()
    page=writer.add_blank_page(612,792)
    field=D({N("/Type"):N("/Annot"),N("/Subtype"):N("/Widget"),N("/FT"):N("/Tx"),
             N("/T"):T("Participant"),N("/Rect"):R([65,620,345,650]),N("/V"):T("")})
    ref=writer._add_object(field)
    plan = D({N("/Type"):N("/Annot"), N("/Subtype"):N("/Widget"), N("/FT"):N("/Ch"),
              N("/T"):T("Plan"), N("/Rect"):R([65,520,345,550]),
              N("/Opt"):A([T("Individual"), A([T("C07"),T("Family plan")])])})
    notes = D({N("/Type"):N("/Annot"), N("/Subtype"):N("/Widget"), N("/FT"):N("/Tx"),
               N("/T"):T("Notes"), N("/Rect"):R([65,670,475,760]), N("/Ff"):I(1<<12),
               N("/V"):T("First\r\nSecond")})
    extras = D({N("/Type"):N("/Annot"), N("/Subtype"):N("/Widget"), N("/FT"):N("/Ch"),
                N("/T"):T("Extras"), N("/Rect"):R([380,490,540,570]), N("/Ff"):I(1<<21),
                N("/Opt"):A([A([T("X01"),T("Tea")]), T("Milk"), A([T("X03"),T("Coffee")])]),
                N("/V"):A([T("Milk")]), N("/I"):A([I(1)])})
    refs = [ref,writer._add_object(plan),writer._add_object(notes),writer._add_object(extras)]
    def appearance(on):
        stream = DecodedStreamObject()
        stream.update({N("/Type"):N("/XObject"), N("/Subtype"):N("/Form"),
                       N("/BBox"):R([0,0,20,20]), N("/Resources"):D()})
        stream.set_data(b"0 g 3 3 14 14 re f" if on else b"q Q")
        return writer._add_object(stream)
    radio = D({N("/FT"):N("/Btn"), N("/T"):T("Delivery"), N("/Ff"):I(1<<15),
               N("/V"):N("/Post"), N("/Kids"):A()})
    parent = writer._add_object(radio)
    for left, option in [(390,"/Post"),(450,"/Pickup")]:
        states = D({N("/Off"):appearance(False), N(option):appearance(True)})
        widget = D({N("/Type"):N("/Annot"), N("/Subtype"):N("/Widget"), N("/F"):I(4),
                    N("/Parent"):parent, N("/Rect"):R([left,620,left+20,640]),
                    N("/AS"):N("/Post" if option=="/Post" else "/Off"),
                    N("/AP"):D({N("/N"):states})})
        radio["/Kids"].append(writer._add_object(widget))
    page[N("/Annots")]=A(refs+list(radio["/Kids"]))
    refs.append(parent)
    writer.root_object[N("/AcroForm")]=D({N("/Fields"):A(refs)})
    result=io.BytesIO()
    writer.write(result)
    return result.getvalue()


if __name__=="__main__":
    encoded=base64.b64encode(fixture()).decode("ascii")
    form=editor.run("inspect",{},encoded)
    assert "fields" in form,form
    key=form["fields"][0]["id"]
    choice=form["fields"][1]
    assert choice["unselected"] and choice["options"]==["Individual","Family plan"] and "C07" not in repr(form)
    options={"values":{key:"Test Person",choice["id"]:"Family plan"},"mark":dict(page=0,x=.15,y=.75,w=.35,h=.1,text="Visible mark")}
    notes = form["fields"][2]
    assert notes["multiline"] and notes["value"]=="First\nSecond"
    options["values"][notes["id"]]="Line one\n\nLine three"
    extras=form["fields"][3]
    assert extras["multiple"] and extras["value"]==["Milk"] and extras["options"]==["Tea","Milk","Coffee"]
    options["values"][extras["id"]]=["Coffee","Tea"]
    group=form["fields"][4:]
    assert [x["option"] for x in group]==["Post","Pickup"]
    assert all(x["type"]=="radio" and x["value"]=="Post" and x["id"]==group[0]["id"] for x in group)
    options["values"][group[0]["id"]]="Pickup"
    reply=editor.run("fill",options,encoded)
    assert "data" in reply,reply
    raw=base64.b64decode(reply["data"])
    doc=PdfReader(io.BytesIO(raw))
    assert doc.get_fields()["Participant"]["/V"]=="Test Person"
    assert doc.get_fields()["Plan"]["/V"]=="C07"
    assert doc.get_fields()["Notes"]["/V"]=="Line one\r\rLine three"
    reopened=editor.run("inspect",{},reply["data"])["fields"]
    assert reopened[2]["value"]=="Line one\n\nLine three"
    print("PASS multiline field with blank line through PDF worker")
    assert doc.get_fields()["Delivery"]["/V"]=="/Pickup"
    assert [k.get_object()["/AS"] for k in doc.pages[0]["/Annots"][-2:]]==["/Off","/Pickup"]
    assert doc.get_fields()["Extras"]["/V"]==["X01","X03"]
    assert reopened[3]["value"]==["Tea","Coffee"]
    print("PASS multi-select worker values and label order")
    assert [x["value"] for x in reopened[4:]]==["Pickup","Pickup"]
    print("PASS radio group through worker and independent field and widget checks")
    edited=reopened[1]
    assert edited["value"]=="Family plan" and not edited["unselected"]
    print("PASS paired choice through PDF worker and reopened label")
    assert "Visible mark" in doc.pages[0].extract_text()
    assert PdfReader(io.BytesIO(fixture())).get_fields()["Participant"]["/V"]==""
    preview=editor.run("preview",{"page":0},reply["data"])
    assert preview.get("image","").startswith("data:image/png;base64,iVBOR"), str(preview)[:100]
    import struct
    size = struct.unpack(">II", base64.b64decode(preview["image"].split(",")[1])[16:24])
    assert 1390 <= max(size) <= 1410 and min(size) >= 136, size
    print("PASS Inspect, fill, visual mark, reparse and Windows page rendering")
    for action,opts,payload in (("other",{},encoded),("preview",{"page":-1},encoded),
                                ("preview",{"page":True},encoded),("inspect",{},"!"),
                                ("inspect",{},"A"*(12*1024*1024)),("fill",{"values":{"missing":"test"}},encoded)):
        assert "error" in editor.run(action,opts,payload)
    # An inner renderer timeout should be actionable, without echoing the raw document.
    from types import SimpleNamespace
    import json
    output=io.BytesIO()
    payload=json.dumps(["preview", {"page":0}, encoded]).encode()
    with patch.object(editor,"_limit_worker"), patch.object(editor,"_render",
            side_effect=editor.subprocess.TimeoutExpired("synthetic-secret",15)), \
            patch.object(editor.sys,"stdin",SimpleNamespace(buffer=io.BytesIO(payload))), \
            patch.object(editor.sys,"stdout",SimpleNamespace(buffer=output)):
        editor.worker_main()
    failure=json.loads(output.getvalue())
    assert "timed out" in failure["error"] and "synthetic-secret" not in str(failure), failure
    print("PASS isolated preview timeout is explained without displaying file details")
    with patch.object(editor.subprocess,"run",side_effect=editor.subprocess.TimeoutExpired("pdf",25)):
        assert "timed out" in editor.run("inspect",{},encoded)["error"]
    with editor._lock:
        assert "Another PDF" in editor.run("inspect",{},encoded)["error"]
    print("PASS invalid operations, payload, field and page limits, timeout and concurrent job")
