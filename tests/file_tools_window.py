"""Exercise both local file tools in a disposable Lanes profile with generated inputs."""
import base64
import io
import json
from pathlib import Path
import sys
from unittest.mock import patch
from PIL import Image
from pdf_editor_test import fixture as pdf_fixture, PdfReader


NATIVE_SAVE = "--native-save" in sys.argv


def native_save_test(window, target, click, until, send, *, cancel):
    """Accept only our own test window's Save As dialog. Never send keyboard input."""
    import ctypes as ct
    from ctypes import wintypes as wt
    import os
    import threading
    import time
    u = ct.WinDLL("user32", use_last_error=True)
    u.GetLastActivePopup.argtypes = [wt.HWND]
    u.GetLastActivePopup.restype = wt.HWND
    u.GetDlgItem.argtypes = [wt.HWND, ct.c_int]
    u.GetDlgItem.restype = wt.HWND
    u.GetWindowThreadProcessId.argtypes = [wt.HWND,ct.POINTER(wt.DWORD)]
    u.GetClassNameW.argtypes = [wt.HWND,wt.LPWSTR,ct.c_int]
    u.PostMessageW.argtypes = [wt.HWND,wt.UINT,wt.WPARAM,wt.LPARAM]
    owner = window.native.Handle.ToInt64()
    original = window.create_file_dialog
    entered, done = threading.Event(), threading.Event()
    accepted = []
    button_id = 2 if cancel else 1  # IDCANCEL / IDOK
    clicked = threading.Event()
    timed_out = threading.Event()
    before = {f: (f.stat().st_ino, f.read_bytes()) for f in target.parent.iterdir()}

    def picker(*args, **kwargs):
        import webview
        assert (args[0] if args else kwargs["dialog_type"]) == webview.FileDialog.SAVE
        assert kwargs["save_filename"] == "filled-copy.pdf" and not target.exists()
        kwargs.update(directory=str(target.parent),save_filename=str(target))
        try:
            entered.set()
            answer = original(*args, **kwargs)
            if cancel:
                assert not answer, "Save As returned a destination after Cancel"
                accepted.append(True)
                return answer
            if answer and Path(answer[0]) == target:
                accepted.append(True)
                return answer
            return None
        finally:
            done.set()

    def confirm():
        if not entered.wait(8):
            return
        deadline = time.monotonic() + 12
        sent = False
        while not done.wait(.1):
            popup = u.GetLastActivePopup(owner)
            pid = wt.DWORD()
            name = ct.create_unicode_buffer(64)
            if popup and popup != owner and u.GetWindowThreadProcessId(popup, ct.byref(pid)) and pid.value == os.getpid():
                u.GetClassNameW(popup, name, len(name))
                if name.value == "#32770":
                    button = u.GetDlgItem(popup, button_id)
                    if time.monotonic() > deadline:
                        timed_out.set()
                        u.PostMessageW(popup, 0x0010, 0, 0)
                    elif button and not sent:
                        if done.wait(.6):
                            return
                        if (popup == u.GetLastActivePopup(owner)
                                and u.GetWindowThreadProcessId(popup, ct.byref(pid)) and pid.value == os.getpid()
                                and u.GetDlgItem(popup, button_id) == button
                                and u.PostMessageW(button, 0x00F5, 0, 0)):  # BM_CLICK
                            clicked.set()
                            sent = True
            if time.monotonic() > deadline+3:
                return

    with patch.object(window,"create_file_dialog",side_effect=picker):
        worker = threading.Thread(target=confirm,daemon=True)
        worker.start()
        try:
            click("#lf-save")
            assert done.wait(17) and accepted, "Unexpected Save As result"
            assert clicked.wait(1) and not timed_out.is_set(), "No confirmed native button click"
            expected = "Save cancelled" if cancel else "Copy saved"
            until(lambda: send(f"!document.getElementById('lf-save').disabled && document.getElementById('lf-status').textContent.includes('{expected}')"))
        finally:
            done.set()
            worker.join(2)
    if cancel:
        assert before == {f: (f.stat().st_ino, f.read_bytes()) for f in target.parent.iterdir()}
        assert not target.exists()
        assert send("document.getElementById('lf-save').textContent==='Save prepared copy' && window.lanesPDFBusy")
        assert send("document.querySelector('#lf-root [data-field]').value==='Test Person'")
        print("PASS Windows Save As Cancel retained draft and left destination untouched", flush=True)
        return
    saved = PdfReader(io.BytesIO(target.read_bytes()))
    assert saved.get_fields()["Participant"]["/V"]=="Test Person"
    assert saved.get_fields()["Plan"]["/V"]=="C07"
    assert saved.get_fields()["Notes"]["/V"]=="One\r\rThree"
    assert saved.get_fields()["Extras"]["/V"]==["X01","X03"]
    assert saved.get_fields()["Delivery"]["/V"]=="/Pickup"
    assert "Visible mark" in saved.pages[0].extract_text()
    print("PASS actual Windows Save As and independent disk readback",flush=True)


def exercise_files(page, until):
    send=page.send
    def click(selector):
        node=f"document.querySelector({json.dumps(selector)})"
        until(lambda: send(f"!!{node} && !{node}.disabled && !!{node}.getClientRects().length"))
        send(f"{node}.click(); true")
    def upload(selector, name, mime, data):
        args=json.dumps([selector,name,mime,base64.b64encode(data).decode()])
        send("""((s,n,t,b)=>{
          const input=document.querySelector(s), transfer=new DataTransfer();
          transfer.items.add(new File([Uint8Array.from(atob(b),c=>c.charCodeAt(0))],n,{type:t}));
          input.files=transfer.files;input.dispatchEvent(new Event('change',{bubbles:true}));return true
        })(..."""+args+")")
    def set_value(selector, value):
        send("""((s,v)=>{const input=document.querySelector(s);input.value=v;
        for(const type of ['input','change'])input.dispatchEvent(new Event(type,{bubbles:true}));return true
        })(..."""+json.dumps([selector,value])+")")
    # The generated source and all converted files stay inside the disposable profile.
    source=Path(tmp)/"custom-size.png"
    Image.new("RGB",(400,200),"orange").save(source)
    original=source.read_bytes()
    send("shellGo('convert'); true")
    until(lambda:send("typeof cvAdd==='function'"))
    send("cvAdd("+json.dumps([str(source)])+"); true")
    def custom(value):
        click("#cv-more")
        click('.pop [data-i="5"]')
        set_value('.modal [data-f="0"]',value)
        click('.modal [data-ok]')
    custom('81')
    assert send("CV.s.options.side===0")
    custom('160')
    until(lambda:send("CV.s.options.side===160 && document.getElementById('cv-more').textContent.includes('160 px')"))
    click("#cv-start")
    until(lambda:send("CV.s.rows[0]?.state==='done'"))
    output=Path(send("CV.s.rows[0].out")).resolve()
    assert output.parent==source.parent.resolve() and source.read_bytes()==original
    with Image.open(output) as result:
        assert result.size==(160,80),result.size
    print("PASS custom conversion limit, odd value refused, 400x200 to 160x80, original intact",flush=True)
    click("#cv-clear")
    until(lambda:send("CV.s.rows.length===0"))
    send("cvAdd("+json.dumps([str(source)])+"); true")
    until(lambda:send("CV.s.rows.length===1 && CV.s.rows[0].state==='ready'"))
    def exact(w,h):
        click("#cv-more")
        click('.pop [data-i="6"]')
        set_value('.modal [data-f="0"]',str(w))
        set_value('.modal [data-f="1"]',str(h))
        click('.modal [data-ok]')
    exact(129,96)
    assert send("!CV.crop")
    exact(192,96)
    until(lambda:send("document.getElementById('cv-more').textContent.includes('192 × 96')"))
    import convert
    # Start binds the current game detector on demand. Simulate a game at
    # that boundary and require the real bridge to wire it into conversion.
    detector = g["in_game"]
    with patch.object(convert, "busy", [lambda: False]):
        try:
            g["in_game"] = lambda: True
            click("#cv-start")
            until(lambda:send("CV.s.running && CV.s.waiting && !CV.crop"))
            assert send("document.getElementById('cv-more').textContent.includes('192 × 96')")
        finally:
            g["in_game"] = detector
    until(lambda:send("CV.s.rows[0]?.state==='done' && !CV.s.running && !CV.crop"))
    assert send("document.getElementById('cv-more').textContent.includes('160 px')")
    with Image.open(send("CV.s.rows[0].out")) as result:
        assert result.size==(192,96), result.size
    assert send("CV.s.options.side===160") and source.read_bytes()==original
    print("PASS exact crop dimensions, odd value refused, previous limit and original preserved",flush=True)
    send("shellGo('toolbox'); true")
    click("#open-compare")
    until(lambda:send("!!document.querySelector('#lc-before')"))
    for side,color in zip(("before","after"),("red","blue")):
        buffer=io.BytesIO()
        Image.new("RGB",(60,40),color).save(buffer,"PNG")
        upload("#lc-"+side,side+".png","image/png",buffer.getvalue())
    until(lambda:send("!document.getElementById('lc-stage').hidden"))
    assert send("document.getElementById('lc-root').dataset.layout==='pair' && window.lanesCompareBusy && !window.lanesCanRest()")
    until(lambda:send("""['left','right'].every((id,k)=>{
      const c=document.getElementById('lc-'+id);
      return c.width>1 && c.getContext('2d').getImageData(c.width/2,c.height/2,1,1).data[2*k]===255})"""))
    click('[data-lc-layout="split"]')
    set_value("#lc-wipe",35)
    set_value("#lc-zoom",2)
    until(lambda:send("document.getElementById('lc-factor').textContent==='2×'"))
    click('[data-lc-layout="overlay"]')
    set_value("#lc-blend",35)
    assert send("document.getElementById('lc-root').dataset.layout==='overlay'")
    click("#lc-reset")
    assert send("!window.lanesCompareBusy && document.getElementById('lc-stage').hidden")
    print("PASS real image pixels, side by side, split, linked zoom, overlay and reset",flush=True)
    click("#open-forms")
    until(lambda:send("!!document.querySelector('#lf-file')"))
    upload("#lf-file","sample.pdf","application/pdf",pdf_fixture())
    until(lambda:send("!!document.querySelector('#lf-root [data-field]') && !document.getElementById('lf-save').disabled"))
    assert send("document.getElementById('lf-layout').value==='panel' && window.lanesPDFBusy && !window.lanesCanRest()")
    choice = "#lf-root select[data-field]"
    initial = send("document.querySelector('#lf-root select[data-field]').value")
    assert initial and send("document.querySelector('#lf-root select[data-field]').selectedIndex===0")
    set_value(choice, 'Family plan')
    set_value(choice, initial)
    click("#lf-save")
    assert send("document.getElementById('lf-status').textContent.includes('Edit a field')")
    set_value(choice, 'Family plan')
    assert send("""(()=>{const buttons=document.querySelectorAll('#lf-fields input[type=radio]');
        if(buttons.length!==2 || !buttons[0].checked || buttons[1].checked)return false;
        buttons[1].click();
        return true;
    })()""")
    assert send("""(()=>{const box=document.querySelector('#lf-root select[multiple]');
        if(!box || box.selectedOptions.length!==1 || box.selectedOptions[0].textContent!=='Milk')return false;
        Array.from(box.options).forEach((o,i)=>o.selected=i!==1);
        box.dispatchEvent(new Event("change",{bubbles:true}));return true;
    })()""")
    notes = "#lf-root textarea[data-field]"
    assert send("document.querySelector('#lf-root textarea[data-field]').value==='First\\nSecond'")
    assert send("""(()=>{const box=document.querySelector('#lf-root textarea[data-field]');
        const data=new DataTransfer(); data.setData('text/plain','x'.repeat(513));
        const before=box.value; box.select();
        const event=new ClipboardEvent('paste',{cancelable:true,clipboardData:data});
        return !box.dispatchEvent(event) && box.value===before &&
            document.getElementById('lf-status').textContent.includes('Paste cancelled');
    })()""")
    print("PASS over-limit synthetic paste cancelled without changing draft",flush=True)
    set_value(notes, "One\n\nThree")
    set_value('#lf-root [data-field]', 'Test Person')
    for mode in ("page","steps","panel"):
        set_value("#lf-layout",mode)
        assert send("document.querySelector('#lf-root [data-field]').value==='Test Person'")
    assert send("document.querySelector('#lf-root select[data-field]').value==='Family plan'")
    assert send("document.querySelector('#lf-root textarea[data-field]').value==='One\\n\\nThree'")
    assert send("Array.from(document.querySelectorAll('#lf-fields input[type=radio]'),e=>e.checked)")==[False,True]
    assert send("Array.from(document.querySelector('#lf-root select[multiple]').selectedOptions,o=>o.textContent)")==["Tea","Coffee"]
    set_value("#lf-mark","Visible mark")
    click("#lf-place")
    click("#lf-target")
    # Only the native picker is simulated. Every request goes through the real
    # WebView bridge, filesystem and exclusive publication path.
    import webview
    assert send("typeof window.pywebview.api.pdf_save_copy==='function'")
    folder=Path(tmp)/"pdf destinations"
    folder.mkdir()
    existing,empty,fresh=(folder/name for name in ("occupied.pdf","empty.pdf","saved copy.pdf"))
    existing.write_bytes(b"Keep this file")
    empty.touch()
    original_ids={p:p.stat().st_ino for p in (existing,empty)}
    responses=[None,(str(existing),),(str(empty),),(str(fresh),)]
    with patch.object(api._window,"create_file_dialog",side_effect=responses) as picker:
        for count,expected in enumerate(("Save cancelled","not replace","not replace","Copy saved"),1):
            click("#lf-save")
            until(lambda:picker.call_count>=count and send("!document.getElementById('lf-save').disabled"))
            assert picker.call_count==count
            args,options=picker.call_args
            assert (args[0] if args else options["dialog_type"])==webview.FileDialog.SAVE
            status=send("document.getElementById('lf-status').textContent")
            assert expected in status,status
            assert existing.read_bytes()==b"Keep this file" and empty.read_bytes()==b""
            assert all(p.stat().st_ino==inode for p,inode in original_ids.items())
            if count<4:
                assert set(folder.iterdir())=={existing,empty}
                assert send("document.getElementById('lf-save').textContent==='Save prepared copy' && window.lanesPDFBusy")
                assert send("document.querySelector('#lf-root [data-field]').value==='Test Person'")
    assert set(folder.iterdir())=={existing,empty,fresh}
    out=PdfReader(io.BytesIO(fresh.read_bytes()))
    assert out.get_fields()['Participant']['/V']=='Test Person'
    assert out.get_fields()['Plan']['/V']=='C07'
    print("PASS paired choice reset, retained label and saved export value",flush=True)
    assert out.get_fields()["Notes"]["/V"]=="One\r\rThree"
    print("PASS multiline edit, layout changes and blank line on disk",flush=True)
    assert out.get_fields()["Extras"]["/V"]==["X01","X03"]
    assert out.pages[0]["/Annots"][3].get_object()["/I"]==[0,2]
    print("PASS list selections across layouts and export codes on disk",flush=True)
    assert out.get_fields()["Delivery"]["/V"]=="/Pickup"
    assert [w.get_object()["/AS"] for w in out.pages[0]["/Annots"][-2:]]==["/Off","/Pickup"]
    print("PASS radio group changed across layouts and verified on disk",flush=True)
    assert 'Visible mark' in out.pages[0].extract_text()
    if NATIVE_SAVE:
        for cancel in (True, False):
            native_save_test(api._window, folder/"native copy.pdf", click, until, send, cancel=cancel)
    click("#lf-clear")
    assert send("!window.lanesPDFBusy")
    send("shellGo('overview');true")
    print("PASS PDF native preview, three layouts, field persistence, visual mark, cancel, populated and empty file refusal, retry and disk reread",flush=True)


if __name__=="__main__":
    root=Path(__file__).resolve().parents[1]
    harness=root/"tests/idle_laptop.py"
    sys.argv=[str(harness),str(root),"--quick"]
    script=harness.read_text(encoding="utf8")
    start=script.index("        time.sleep(15)")
    end=script.index('        g["hide_window"]()',start)
    script=script[:start]+"""        until(lambda:page.send("typeof S !== 'undefined' && !!S && !document.hidden"))
        exercise_files(page,until)
"""+script[end:]
    exec(compile(script,str(harness),"exec"))
