"""The window in the tray: it is told it is hidden, sleeps, closes when eligible at 9:55, and always comes back.
Run: py tests/rest_test.py <source> <scratch>    (--real also uses a real window of its own, off the screen)"""
import itertools, os, random, re, sys, threading, time
from pathlib import Path
from unittest.mock import patch
SRC, TMP = Path(sys.argv[1]), Path(sys.argv[2])
TMP.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(SRC))
import tray_page as wr
bad = []
def check(name, ok, got=""):
    print(("ok   " if ok else "FAIL ") + name, "" if ok else got)
    if not ok: bad.append(name)

# the decision, over every combination
for phase, away, waiting, keep, can in itertools.product(("shown", "hidden", "asleep", "closed"), (0, 2, 3, 594.99, 595, 599, 600, 9e9), (0, 1), (0, 1), (0, 1)):
    step = wr.next_step(phase, away, waiting, keep, can)
    if (step == "close" and (keep or waiting or away < wr.CLOSE_AFTER or phase in ("shown", "closed"))
            or step == "sleep" and (waiting or phase != "hidden" or not can or away < 3)
            or phase in ("shown", "closed") and step or phase == "asleep" and step == "sleep"):
        check("the rules hold", False, (phase, away, waiting, keep, can, step)); break
else:
    check("the rules hold", True)
check("it closes in the end", wr.next_step("asleep", 595, 0, 0) == "close" and wr.next_step("hidden", 595, 0, 0, False) == "close")

# the steps, with a stand-in window
class Ev:
    def __init__(s): s.on = True
    def is_set(s): return s.on
    def clear(s): s.on = False
    def wait(s, timeout): return s.on
class Win:
    def __init__(s):
        s.said, s.did, s.events = {"waiting": False, "keep": False}, [], type("E", (), {k: Ev() for k in ("loaded", "before_load", "_pywebviewready")})()
    def hide(s): s.did.append("hide")
    def show(s): s.did.append("show")
    def restore(s): pass
    def destroy(s): s.did.append("destroy")
    def evaluate_js(s, js):
        s.did.append("ask" if js == wr.ASK else "ready" if js == wr.READY else js)
        return s.said if js == wr.ASK else True
def page(broken=(), **k):
    w = Win()
    p = wr.TrayPage(w, k.get("busy", lambda: False), lambda *args: w.did.append("log"), auto=False)
    p._ask = lambda: w.evaluate_js(wr.ASK)
    def step(n):
        def go(*a):
            if n in broken: raise RuntimeError(n)
            w.did.append(n + (str(a[0]) if a else ""))
        return go
    for n in ("_visible", "_sleep", "_wake", "_close", "_open"): setattr(p, n, step(n))
    return p, w
p, w = page(); p.hide(); t = p.since
check("hiding tells the page", w.did == ["_visibleFalse", "hide"], w.did)
p.tick(t + 4); p.tick(t + 300); check("it sleeps, and stays asleep", p.phase == "asleep" and w.did.count("_sleep") == 1, w.did)
p.tick(t + 601); check("then it closes", p.phase == "closed", w.did)
p.send("hello()"); check("a closed page opens before it is spoken to", w.did[-3:] == ["_open", "show", "hello()"], w.did)
p, w = page(); p.hide(); p.tick(p.since + 4); w.did.clear(); p.show()
check("a sleeping page wakes before it is shown", w.did == ["_wake", "show"], w.did)
p, w = page(); p.hide(); w.said["waiting"] = True; p.tick(p.since + 9999); check("a page waiting for an answer stays awake", p.phase == "hidden")
p, w = page(); p.hide(); w.said["keep"] = True; p.tick(p.since + 4); p.tick(p.since + 9999); check("typed words and open questions are kept", p.phase == "asleep")
p, w = page(busy=lambda: True); p.hide(); p.tick(p.since + 4); p.tick(p.since + 9999); check("a recording or transfer keeps the page", p.phase == "asleep")
p, w = page(broken=("_visible", "_sleep", "_wake")); p.hide(); p.tick(p.since + 4); p.show(); p.hide(); p.tick(p.since + 4)
check("without the handle Lanes works as before, and says so once each", p.phase == "hidden" and w.did.count("log") == 3 and "show" in w.did, w.did)
broken = {"_sleep"}
p, w = page(broken=broken); p.hide(); t = p.since
p.tick(t + 4)
check("failed sleep stays hidden", p.phase == "hidden")
broken.clear(); p.tick(t + 9)
check("transient sleep failure retries without reopening", p.phase == "asleep" and w.did.count("log") == 1, w.did)
p, w = page(broken=("_sleep",)); p.hide(); t = p.since
p.tick(t + 4); p.tick(t + 9); p.tick(t + 601)
check("repeated failures log once and still allow release", p.phase == "closed" and w.did.count("log") == 1, w.did)
p, w = page(); p.hide(); slow = w.evaluate_js
def late(js): p.show(); return slow(js)
w.evaluate_js = late; p.tick(p.since + 4); check("shown while it was asking: it stays shown", p.phase == "shown" and "_sleep" not in w.did, w.did)

p, w = page(); p.hide(); p.tick(p.since + 4); p.show(); w.did.clear()
def query(script):
    assert script == wr.QUIT_BRIDGE and p.stopped and not p.allow_close
    waiting = clock.return_value < 4
    w.did.append(waiting)
    return waiting
def advance(_):
    clock.return_value += 1
p._start_query = query
p._query_result = lambda task, timeout: task
with patch.object(wr.time, "monotonic", return_value=0) as clock, patch.object(wr.time, "sleep", advance):
    p.stop()
    check("quit seals the bridge before service cleanup", w.did == [True], w.did)
    p.destroy()
check("quit after wake waits beyond three seconds for pending replies", p.allow_close and w.did ==
      [True, "_visibleFalse", "hide", True, True, True, True, False, False, "destroy"], w.did)

p, w = page(); p.hide()
p._start_query = lambda script: True
with patch.object(wr, "QUIT_DRAIN", 0):
    try:
        p.destroy()
    except TimeoutError:
        pass
    else:
        check("a stalled bridge reports timeout", False)
check("quit never destroys a window with unresolved replies", not p.allow_close and "destroy" not in w.did, w.did)

p, w = page(); p.hide()
p._start_query = lambda script: None
p._query_result = lambda task, timeout: None
with patch.object(wr, "QUIT_DRAIN", .02):
    try:
        p.destroy()
    except TimeoutError:
        pass
check("unknown bridge state cannot authorize disposal", "destroy" not in w.did, w.did)

p, w = page(); p.hide(); p.tick(p.since + 4); p.tick(p.since + 601); w.did.clear()
p.destroy()
check("quit skips the bridge after the browser has been released", w.did == ["destroy"], w.did)

# any order of hiding, showing and waiting ends with a window that opens
rnd = random.Random(170); wrong = None
for _ in range(400):
    p, w = page(); alive, now = "shown", 0
    for _ in range(25):
        do = rnd.choice(("hide", "show", "tick", "send", "keep"))
        if do == "tick": now += rnd.choice((1, 5, 700)); p.tick((p.since or 0) + now)
        elif do == "keep": w.said["keep"] = rnd.random() < .5
        else:
            if do == "hide" and p.phase == "shown": now = 0
            getattr(p, do)(*(["x()"] if do == "send" else []))
        opens, closes = w.did.count("_open"), w.did.count("_close")
        if opens > closes or p.phase == "shown" and opens != closes: wrong = w.did[-12:]
check("any order of steps leaves a page that opens", not wrong, wrong)

# one door: nothing else may show, hide or speak to Lanes' own window
direct = []
for f in [*SRC.glob("*.py"), SRC / "lanes_app.pyw"]:
    if f.name == "tray_page.py": continue
    text = f.read_text(encoding="utf8").split("\ndef selftest")[0]
    direct += [f"{f.name}:{i}" for i, l in enumerate(text.splitlines(), 1) if re.search(r"_window(\"?,None\))?\.(evaluate_js|run_js|show|hide|restore)\(", l) or re.search(r"\bw\.(show|hide)\(\)", l)]
check("only tray_page speaks to Lanes' window", not direct, direct)

if "--real" in sys.argv:
    import socket, webview
    with socket.socket() as s: s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]  # Lanes itself may be open on its usual one
    (TMP / "i.html").write_text("""<title>t</title><textarea id=n></textarea><script>let api=null;window.loads=Number(localStorage.n||0)+1;localStorage.n=loads;
window.ticks=0;setInterval(()=>ticks++,50);addEventListener("pywebviewready",()=>{api=window.pywebview.api});window.asked=[];window.typedLeft=()=>!!document.getElementById("n").value;window.ask=q=>asked.push(q)</script>""", encoding="utf8")
    class Api:
        def slow(self): time.sleep(2); return 7
    def work(win):
        try:
            win.events.loaded.wait(20); p = wr.TrayPage(win, lambda: False, print, auto=False)
            js = win.evaluate_js
            p.hide(); check("real: the page knows it is hidden", js("document.hidden") is True, p._told)
            p.tick(p.since + 4); time.sleep(1.5)
            check("real: it sleeps", p.phase == "asleep" and p._ui(lambda f: f.webview.CoreWebView2.IsSuspended), p._told)
            t = time.monotonic(); n = p.send("ask('a');[document.hidden,asked[0],loads]"); check("real: it wakes and answers", n == [False, "a", 1], n); print("     woke in %.2f s" % (time.monotonic() - t))
            js("window.late=0;api.slow().then(v=>late=v);0"); p.hide(); p.tick(p.since + 4); check("real: an unanswered call keeps it awake", p.phase == "hidden")
            time.sleep(2.5); check("real: and the answer arrives", js("late") == 7)
            p.tick(p.since + 4); p.tick(p.since + 601); time.sleep(1); check("real: it closes", p.phase == "closed", p._told)
            t = time.monotonic(); n = p.send("ask('b');[document.hidden,asked[0],loads]"); check("real: it opens again and answers", n == [False, "b", 2], n); print("     opened in %.2f s" % (time.monotonic() - t))
            js("document.getElementById('n').value='half a note';0"); p.hide(); p.tick(p.since + 4); p.tick(p.since + 601); check("real: half-typed words are kept", p.phase == "asleep"); p.show()
            check("real: and still there", js("document.getElementById('n').value") == "half a note")
            js("document.getElementById('n').value='';0")
            for _ in range(3): p.hide(); p.tick(p.since + 4); p.tick(p.since + 601); p.send("0")
            p.hide(); p.tick(p.since + 4); p.tick(p.since + 601); p.show(); p.hide(); p.show()  # away again before the page is back
            check("real: three more rounds", p.send("loads") == 6, p._told)
        except Exception as e: check("real window", False, repr(e))
        finally: win.destroy()
    win = webview.create_window("Lanes rest test", str(TMP / "i.html"), js_api=Api(), width=600, height=400, x=-3000, y=0, focus=False)
    threading.Timer(80, lambda: os._exit(3)).start()
    webview.start(work, (win,), storage_path=str(TMP / "prof"), private_mode=False, http_port=port)
print("failed:" if bad else "all passed", *bad); sys.stdout.flush(); os._exit(bool(bad))
