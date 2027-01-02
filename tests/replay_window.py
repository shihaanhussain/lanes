"""Opt-in WebView test. Only generated FFmpeg frames. Never capture a display."""
from pathlib import Path
import runpy
import sys
from unittest.mock import Mock


def probe(page, until, api, folder):
    g = api.replay_start.__globals__
    replay = g["replay"]
    send = page.send
    synthetic = "testsrc2=size=320x180:rate=15"
    spawn = replay._spawn

    def restricted(tool, args, *, saving=False):
        target = "pipe:0" if saving else synthetic
        if args.count("-i") != 1 or args[args.index("-i")+1] != target or "desktop" in args or "gdigrab" in args:
            raise ValueError("Real input refused")
        return spawn(tool, args, saving=saving)

    # Never restore the capability to start a capture in this disposable process.
    replay._spawn = restricted
    replay._source = lambda *args: ["-re", "-f", "lavfi", "-i", synthetic]
    replay._screen = lambda: ("fixture", 320, 180)
    replay._protected = lambda: False
    replay._folder = lambda: folder / "Test Clips"
    g["in_game"] = lambda: False
    class Dialog:
        def __getattr__(self, key):
            return getattr(real.windll.user32, key)
        MessageBoxW = Mock(side_effect=[7, 6])
    real = g["ctypes"]
    proxy = Mock(wraps=real)
    proxy.windll.user32 = Dialog()
    g["ctypes"] = proxy
    try:
        send("shellGo('record');true")
        until(lambda:send("!!document.querySelector('#rp-toggle')?.offsetWidth"))
        assert send("document.getElementById('rp-layout').value==='timeline'")
        assert send("""(()=>{const el=document.getElementById('rp-seconds');
            if(el.value!=='30')return false;
            el.value='120';el.onchange();
            return document.getElementById('rp-trim').max==='120' &&
                getComputedStyle(document.getElementById('rp-strip')).columnGap==='1px' &&
                document.querySelectorAll('#rp-strip i:not([hidden])').length===120})()""")
        for key in ("quick","performance","timeline"):
            assert send(f"""(()=>{{const el=document.getElementById('rp-layout');el.value='{key}';el.onchange();
                return document.getElementById('rp-budget').hidden===('{key}'!=='performance') &&
                       document.getElementById('rp-timeline').hidden===('{key}'!=='timeline')}})()""")
        click = lambda key: send(f"document.getElementById('rp-{key}').click();true")
        click("toggle")
        until(lambda:send("document.getElementById('rp-status').textContent.includes('cancel')"))
        assert not replay.busy()
        click("toggle")
        until(lambda:send("!document.getElementById('rp-save').disabled"),15)
        assert replay.status()["seconds"] == 120
        assert g["page_busy"]()
        assert send("!!document.getElementById('rp-live').offsetWidth")
        click("save")
        until(lambda:send("document.getElementById('rp-status').textContent.includes('Saved')"),10)
        assert len(list((folder/"Test Clips").glob("*.mp4"))) == 1
        send("shellGo('overview');true")
        assert send("!!document.getElementById('rp-live').offsetWidth")
        assert replay.active()
        g["hide_window"]()
        until(lambda:not replay.busy(),8)
        g["show_window"]()
        until(lambda:send("document.getElementById('rp-live').hidden"))
        assert Dialog.MessageBoxW.call_count == 2
        print("PASS all layouts, refusal, simulated consent, generated clip, navigation and tray stop",flush=True)
    finally:
        g["ctypes"] = real
        replay.shutdown()


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    script = root/"tests/idle_laptop.py"
    sys.argv = [str(script),str(root),"--quick"]
    runpy.run_path(str(script),init_globals={"window_probe":probe},run_name="__main__")
