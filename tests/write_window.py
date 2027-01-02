"""Opt-in Write WebView probe using the disposable idle harness. No microphone."""
import json
from pathlib import Path
import sys


def exercise_write(page, until, app):
    def click(selector):
        element = f"document.querySelector({json.dumps(selector)})"
        until(lambda: page.send(f"!!{element} && !{element}.disabled && !!{element}.getClientRects().length"))
        page.send(f"{element}.click(); true")

    def draft(value):
        page.send("""(() => {
            const input = document.querySelector('#lw-text');
            input.value = %s;
            input.dispatchEvent(new Event('input', {bubbles:true}));
        })()""" % json.dumps(value))
        assert current() == value

    def current():
        return page.send("document.querySelector('#lw-text').value")

    def cards():
        return page.send("document.querySelectorAll('.lw-card').length")

    def layout(mode):
        page.send("""(() => {
            const select = document.querySelector('#lw-layout');
            select.value = %s;
            select.dispatchEvent(new Event('change', {bubbles:true}));
        })()""" % json.dumps(mode))
        until(lambda: page.send("document.querySelector('#lw-root').dataset.layout") == mode)

    def open_write():
        page.send("shellGo('toolbox'); true")
        click("#open-write")
        until(lambda: page.send("!!document.querySelector('#lw-text')?.getClientRects().length"))

    open_write()
    assert not page.send("document.querySelector('#lw-spoken').checked")
    draft("We have went to a appointment near the harbor.")
    layout("compare")
    page.send("document.querySelector('#lw-region').value='ca'; true")
    click("#lw-check")
    until(lambda: cards() == 3)
    assert current() == "We have went to a appointment near the harbor."
    assert page.send("document.querySelector('#lw-preview p').textContent") == "We have gone to an appointment near the harbour."
    click("#lw-clear")
    original = "Please cash the check and renew my fishing license. Check the tire pressure."
    draft(original)
    click("#lw-check")
    until(lambda: cards() == 2)
    assert current() == original
    assert page.send("document.querySelector('#lw-preview p').textContent") == "Please cash the cheque and renew my fishing licence. Check the tire pressure."
    click("#lw-clear")
    page.send("document.querySelector('#lw-region').value='keep'; true")
    print("PASS Canadian nouns and unchanged draft", flush=True)
    print("PASS Write regional spelling, participles and articles with unchanged original", flush=True)
    original = "Please confirm my absense. I look forward to hear from you."
    draft(original)
    click("#lw-check")
    until(lambda: cards() == 2)
    assert current() == original
    assert page.send("document.querySelector('#lw-preview p').textContent") == (
        "Please confirm my absence. I look forward to hearing from you.")
    layout("review")
    click(".lw-card .lw-accept")
    until(lambda: current() == original.replace("absense", "absence") and cards() == 1)
    click(".lw-card .lw-accept")
    until(lambda: current() == "Please confirm my absence. I look forward to hearing from you.")
    click("#lw-undo")
    until(lambda: current() == original.replace("absense", "absence"))
    click("#lw-clear")
    print("PASS correspondence grammar, spelling, sequential approval and Undo", flush=True)
    original = "we we sent teh file."
    draft(original)
    layout("review")
    click("#lw-check")
    until(lambda: cards() == 3)
    assert current() == original
    click(".lw-card .lw-accept")
    until(lambda: current() == "We we sent teh file." and cards() == 2)
    click("#lw-undo")
    until(lambda: current() == original)

    draft("We sent teh file.")
    click("#lw-check")
    until(lambda: cards() == 1)
    click(".lw-card .lw-ignore")
    until(lambda: cards() == 0)
    assert current() == "We sent teh file."
    print("PASS Write review, individual accept, undo and ignore", flush=True)

    click("#lw-spoken")
    assert page.send("document.querySelector('#lw-spoken').checked")
    draft("Um, Hello.")
    click("#lw-check")
    until(lambda: cards() == 1)
    click(".lw-card .lw-accept")
    until(lambda: current() == "Hello.")
    click("#lw-spoken")
    print("PASS Write spoken cleanup from typed text", flush=True)

    markup = '<em id="lw-literal-probe">Example</em>\n👋 We sent teh note.'
    revised = markup.replace("teh", "the")
    for mode in ("inline", "compare"):
        layout(mode)
        draft(markup)
        click("#lw-check")
        until(lambda: cards() == 1)
        assert current() == markup and page.send("!document.getElementById('lw-literal-probe')")
        if mode == "inline":
            assert page.send("document.querySelector('#lw-inline').textContent") == markup
            assert page.send("document.querySelector('#lw-inline .lw-original').textContent") == "teh"
        else:
            assert page.send("document.querySelector('#lw-preview p').textContent") == revised
    click(".lw-card .lw-accept")
    until(lambda: current() == revised)
    assert page.send("!document.getElementById('lw-literal-probe')")
    print("PASS Write layouts, literal markup and Unicode offsets", flush=True)

    click("#open-write")
    page.send("shellGo('overview'); true")
    assert page.send("window.lanesWriteBusy && !window.lanesCanRest()")
    app["hide_window"]()
    until(lambda: page.phase == "asleep")
    # Advance only the tray policy clock. A draft must outlive the release deadline.
    assert page.keep
    page.tick(now=page.since + page.seconds + 1)
    assert page.phase == "asleep"
    app["ACTIONS"].put(("show", None))
    until(lambda: page.phase == "shown")
    open_write()
    assert current() == revised
    click("#lw-clear")
    until(lambda: not current() and cards() == 0)
    assert page.send("!window.lanesWriteBusy && document.querySelector('#lw-undo').disabled")
    # Replace the recognizer itself before exercising the bridge. Never open a microphone.
    from unittest.mock import patch
    import threading
    released = threading.Event()
    assert page.send("document.querySelector('#lw-region').value='nz';true")
    phrase = dict(ok=True, text="We sent teh file.", error="", recognizer="en-US")
    with patch.object(app["API"]._dictation, "_capture", return_value=phrase) as capture:
        click("#lw-mic")
        until(lambda: current() == phrase["text"] and cards() == 1)
        capture.assert_called_once_with(None,"en-NZ")
        until(lambda: page.send("document.querySelector('#lw-status').textContent.includes('en-US')"))
        capture.side_effect = lambda *_: (released.wait(5), phrase)[1]
        try:
            click("#lw-mic")
            until(lambda: capture.call_count == 2)
            click("#lw-mic")
            until(lambda: page.send("document.querySelector('#lw-status').textContent==='Dictation cancelled.'"))
        finally:
            released.set()
        assert current() == phrase["text"] and cards() == 1
        click(".lw-accept")
        until(lambda: current() == "We sent the file.")
        click("#lw-clear")
        until(lambda: page.send("window.lanesCanRest()"))
        assert current() == ""
    print("PASS synthetic dictation, cancellation and late reply suppression", flush=True)
    click("#open-write")
    page.send("shellGo('overview'); true")
    until(lambda: page.send("window.lanesCanRest()"))
    print("PASS Write draft survived tray suspension and Clear released the guard", flush=True)


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    harness = root / "tests/idle_laptop.py"
    sys.argv = [str(harness), str(root), "--quick"]
    script = harness.read_text(encoding="utf-8")
    # This is a tool exercise, independent of the initial navigation state.
    # Keep the real tray transition and shutdown checks after exercising Write.
    start = script.index("        time.sleep(15)")
    end = script.index("        g[\"hide_window\"]()", start)
    script = script[:start] + """        until(lambda: page.send("typeof S !== 'undefined' && !!S && !document.hidden"))
        exercise_write(page, until, g)
""" + script[end:]
    exec(compile(script, str(harness), "exec"))
