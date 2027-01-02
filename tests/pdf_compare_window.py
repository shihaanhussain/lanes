"""Exercise the real Windows renderer and WebView in an isolated Lanes profile."""
from pathlib import Path
import sys
import threading
from unittest.mock import patch
from pdf_compare_test import fixture as pdf_pair


# Synthetic ToUnicode mappings exercise real extraction without depending on installed fonts.
# Each tuple contains the prefix, removed grapheme, inserted grapheme and suffix.
EDITS = (
    ("你的文件已", "上", "下", "传完成"),
    ("REF0123456789", "X", "Y", "9876543210END"),
    ("caf", "e\u0301", "e\u0300", "ine"),
    ("job", "👩\u200d💻", "👨\u200d💻", "team"),
)


def unicode_pdf(revised):
    from io import BytesIO
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject
    from pdf_compare_test import text_pdf

    # Map four glyphs to four words. Unchanged sentinels keep the edits separate.
    letters = "EFGH" if revised else "ABCD"
    reader = PdfReader(BytesIO(text_pdf(" sep ".join(letters))))
    writer = PdfWriter()
    page = writer.add_page(reader.pages[0])
    cmap = DecodedStreamObject()
    pairs = [f"<{ord(c):02X}> <{ord(c):04X}>" for c in " sep"]
    for letter, (prefix, old, new, suffix) in zip(letters, EDITS):
        word = prefix + (new if revised else old) + suffix
        pairs.append(f"<{ord(letter):02X}> <{word.encode('utf-16-be').hex()}>")
    cmap.set_data(("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
                   "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
                   "/CMapName /Fixture def\n/CMapType 2 def\n"
                   "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
                   f"{len(pairs)} beginbfchar\n" + "\n".join(pairs) + "\nendbfchar\nendcmap\n"
                   "CMapName currentdict /CMap defineresource pop\nend\nend").encode("ascii"))
    page["/Resources"]["/Font"]["/F1"][NameObject("/ToUnicode")] = writer._add_object(cmap)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def cancel_picker(window, clicked, finished):
    """Click IDCANCEL only inside our disposable window's active Open dialog."""
    import ctypes as ct
    from ctypes import wintypes as wt
    import os
    import time

    user = ct.WinDLL("user32")
    owner = window.native.Handle.ToInt64()
    user.GetLastActivePopup.argtypes = [wt.HWND]
    user.GetLastActivePopup.restype = wt.HWND
    user.GetWindowThreadProcessId.argtypes = [wt.HWND, ct.POINTER(wt.DWORD)]
    user.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ct.c_int]
    user.GetDlgItem.argtypes = [wt.HWND, ct.c_int]
    user.GetDlgItem.restype = wt.HWND
    user.IsWindowVisible.argtypes = [wt.HWND]
    user.IsWindowEnabled.argtypes = [wt.HWND]
    user.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    deadline = time.monotonic() + 12
    while not finished.wait(.1) and time.monotonic() < deadline + 3:
        popup = user.GetLastActivePopup(owner)
        pid = wt.DWORD()
        kind = ct.create_unicode_buffer(64)
        if (not popup or popup == owner or not user.IsWindowVisible(popup)
                or not user.GetWindowThreadProcessId(popup, ct.byref(pid))
                or pid.value != os.getpid()
                or not user.GetClassNameW(popup, kind, len(kind)) or kind.value != "#32770"):
            continue
        if time.monotonic() > deadline:
            clicked.clear()  # A fallback close cannot count as a Cancel click.
            user.PostMessageW(popup, 0x10, 0, 0)
            continue
        button = user.GetDlgItem(popup, 2)
        if (not clicked.is_set() and button and user.GetDlgItem(popup, 1)
                and user.IsWindowVisible(button) and user.IsWindowEnabled(button)
                and user.GetLastActivePopup(owner) == popup
                and user.PostMessageW(button, 0xF5, 0, 0)):  # BM_CLICK
            clicked.set()


def picker(window, a, b, cancelled=None):
    targets = iter((a, b, None))
    native = window.create_file_dialog
    def open_next(*args, **kwargs):
        target = next(targets)
        if not use_native:
            return None if target is None else (str(target),)
        from recording_window import choose
        done = threading.Event()
        clicked = threading.Event()
        action, arg = (cancel_picker, clicked) if target is None else (choose, target)
        worker = threading.Thread(target=action, args=(window, arg, done), daemon=True)
        worker.start()
        try:
            kwargs["directory"] = str(a.parent)
            result = native(*args, **kwargs)
            if target is None:
                done.set()
                worker.join(2)
                assert not worker.is_alive() and clicked.is_set() and not result, "Native Cancel missing"
                cancelled.set()
                return result
            # Never let an unrelated file reach the worker.
            if result and len(result) == 1 and Path(result[0]) == target:
                print("PASS Windows selected", target.name, flush=True)
                return result
            raise AssertionError("Native chooser did not return the generated input")
        finally:
            done.set()
            worker.join(2)
    return patch.object(window, "create_file_dialog", side_effect=open_next)


use_native = "--native-picker" in sys.argv


def compare_window(page, wait, bridge, folder):
    send = page.send
    def click(id):
        elem = f"document.getElementById('{id}')"
        wait(lambda: send(f"!!{elem}?.getClientRects().length && !{elem}.disabled"))
        send(f"{elem}.click();true")

    def layout(value):
        send(f"document.getElementById('pc-layout').value='{value}';document.getElementById('pc-layout').onchange();true")

    def ready(expected):
        wait(lambda: send("!document.getElementById('pc-before').disabled"), 60)
        result = send("document.getElementById('pc-status').textContent")
        assert expected in result, result

    a,b = folder/"Original.pdf",folder/"Revised & reviewed.pdf"
    a.write_bytes(pdf_pair(False))
    b.write_bytes(pdf_pair(True))
    send("shellGo('toolbox');true")
    click("open-pdf-compare")
    cancelled = threading.Event()
    with picker(bridge._window, a, b, cancelled):
        click("pc-before")
        ready("other PDF")
        assert send("window.lanesPdfCompareBusy && !window.lanesCanRest()")
        click("pc-after")
        ready("1 changed area")
        assert send("document.querySelectorAll('.pc-facing img').length===2 && document.querySelectorAll('.pc-box').length===2")
        state = """[document.getElementById('pc-name0').textContent,
                    document.getElementById('pc-name1').textContent,
                    document.querySelectorAll('.pc-facing img').length,
                    document.querySelectorAll('.pc-box').length]"""
        before = send(state)
        assert before[0].startswith(a.name) and before[1].startswith(b.name) and before[2:] == [2, 2], before
        click("pc-before")
        ready("Selection cancelled. Previous comparison retained.")
        assert send(state) == before
        if use_native:
            assert cancelled.is_set(), "No confirmed Windows picker cancellation"
            print("PASS Windows Cancel retained both PDFs and comparison", flush=True)
    layout("swipe")
    assert send("(()=>{const r=document.querySelector('.pc-slider');r.value=32;r.oninput();return document.querySelector('.pc-line').style.left==='32%'})()")
    click("pc-mark")
    assert send("!document.querySelector('.pc-box').getClientRects().length")
    layout("list")
    assert send("document.querySelectorAll('.pc-crops canvas').length===2 && !!document.querySelector('.pc-changes button[aria-pressed=true]')")
    click("pc-next")
    ready("No visible pixel")
    click("pc-next")
    ready("size changed")
    click("pc-next")
    ready("added")
    assert send("document.getElementById('pc-next').disabled")
    click("pc-prev")
    click("pc-clear")
    wait(lambda: send("!window.lanesPdfCompareBusy"), 60)
    assert send("!window.lanesPdfCompareBusy && !document.querySelector('#pc-stage img') && !document.getElementById('pc-name1').textContent")
    from pdf_compare_test import text_pdf
    first, second = folder/"First.pdf", folder/"Second.pdf"
    first.write_bytes(text_pdf("Amount 125 due"))
    second.write_bytes(text_pdf("Amount 175 due"))
    with picker(bridge._window, first, second):
        click("pc-before")
        ready("other PDF")
        click("pc-after")
        ready("changed area")
    click("pc-text")
    wait(lambda: send("!document.getElementById('pc-text').disabled"), 60)
    for style in ("list","swipe","facing"):
        layout(style)
        assert send("document.querySelector('#pc-text-result del')?.textContent==='125' && document.querySelector('#pc-text-result ins')?.textContent==='175'"), send("document.getElementById('pc-text-result').textContent")
    click("pc-clear")
    assert send("!document.getElementById('pc-text-result').textContent")
    print("PASS extracted amount in all three layouts and clear", flush=True)
    original, revision = folder/"Original words.pdf", folder/"Revised words.pdf"
    original.write_bytes(unicode_pdf(False))
    revision.write_bytes(unicode_pdf(True))
    with picker(bridge._window, original, revision):
        click("pc-before")
        ready("other PDF")
        click("pc-after")
        ready("changed area")
    click("pc-text")
    wait(lambda: send("!document.getElementById('pc-text').disabled"), 60)
    rows = send("""Array.from(document.querySelectorAll('#pc-text-result .pc-text-row'), row => [
        Array.from(row.querySelectorAll('del'), tag => tag.innerText),
        Array.from(row.querySelectorAll('ins'), tag => tag.innerText),
        row.innerText
    ])""")
    assert len(rows) == len(EDITS), ascii(rows)
    for (removed, added, visible), (prefix, old, new, suffix) in zip(rows, EDITS):
        assert removed == [old] and added == [new], ascii((removed, added))
        assert prefix[-2:] in visible and suffix[:2] in visible, ascii(visible)
    click("pc-clear")
    assert send("!document.getElementById('pc-text-result').textContent")
    print("PASS inline Chinese, long ID, combining accent and joined emoji with context", flush=True)
    send("shellGo('overview');true")
    assert a.read_bytes() == pdf_pair(False) and b.read_bytes() == pdf_pair(True)
    print("PASS PDF WebView, Windows rendering, three layouts, cancellation, page sizes, missing pages and clear", flush=True)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    harness = root/"tests/idle_laptop.py"
    sys.argv = [str(harness),str(root),"--quick"]
    script = harness.read_text(encoding="utf8")
    start = script.index("        time.sleep(15)")
    end = script.index('        g["hide_window"]()',start)
    script = script[:start]+"""        until(lambda:page.send("typeof S !== 'undefined' && !!S && !document.hidden"))
        compare_window(page,until,api,Path(tmp))
"""+script[end:]
    exec(compile(script,str(harness),"exec"))
