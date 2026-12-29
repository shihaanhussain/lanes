"""Exercise a real WebView2 without touching the installed app, profile or server."""
import sys, tempfile, time, threading, traceback
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import webview
from tray_page import TrayPage

errors = []
busy = [False]
def log(*args):
    errors.append(str(args))
    print(*args, flush=True)

def until(test):
    end=time.monotonic()+9
    while not test():
        if errors or time.monotonic()>end:
            raise AssertionError("timeout")
        time.sleep(.05)

def run():
    try:
        until(w.events.loaded.is_set)
        page.send("window.edited = true")
        page.hide()
        time.sleep(.7)
        assert page.phase == "asleep" and not page.closed
        page.show()
        page.send("window.edited = false")
        busy[0]=True
        page.hide()
        time.sleep(.7)
        assert not page.closed and page.phase == "asleep"
        page.show()
        busy[0]=False
        assert page.send("window.lanesCanRest()")
        page.hide()
        until(lambda:page.asleep is not None and page.asleep.IsCompleted)
        assert page.asleep.Result
        start=time.monotonic()
        page.show()
        assert page.send("window.edited===false")
        print("wake",time.monotonic()-start,flush=True)
        for _ in range(3):
            page.hide()
            until(lambda:page.closed)
            start=time.monotonic()
            page.show()
            assert page.send("window.edited===undefined && window.lanesCanRest()")
            print("reopen",time.monotonic()-start,flush=True)
        page.hide()
        until(lambda:page.closed)
    except Exception:
        log(traceback.format_exc())
    finally:
        page.stop()
        w.destroy()

if __name__=="__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        p=Path(tmp)/"index.html"
        p.write_text("<html><body>Tray test<script>window.lanesCanRest=()=>!window.edited</script></body></html>")
        w=webview.create_window("Lanes tray test",str(p),width=360,height=200)
        page=TrayPage(w, lambda:busy[0], log, seconds=1.6, delay=.25)
        import socket
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
        webview.start(run,private_mode=False,storage_path=str(Path(tmp)/"profile"),http_port=port)
        assert not errors, errors
