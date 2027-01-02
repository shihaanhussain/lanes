"""The refresh rate from the real button to the real engine, with Lanes killed halfway. Only the screen is a stand-in:
a file says which rate it shows. The page runs in a throwaway Edge profile and talks to the engine on 127.0.0.1."""
import base64, json, shutil, os, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

src, scratch = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(src))
assert os.environ.get("LANES_HOME") and Path(os.environ["LANES_HOME"]) != Path.home() / ".lanes", "needs a scratch LANES_HOME"
FILE = scratch / "screen.json"
WAIT = 6  # seconds to answer here, 15 in Lanes


def screen(**new):
    for _ in range(100):  # the other process may be writing it
        try:
            d = json.loads(FILE.read_text())
            if new:
                d.update(new)
                tmp = FILE.with_suffix(f".{os.getpid()}")
                tmp.write_text(json.dumps(d))
                os.replace(tmp, FILE)
            return d
        except (OSError, ValueError):
            time.sleep(0.02)
    raise RuntimeError("the stand-in screen can't be read")


def stand_in():
    import native_tray as nt
    def query():
        d = screen()
        return dict(width=2560, height=1440, current=d["now"], rates=d["rates"]) if d["rates"] else None
    def change(hz, save=True):
        if screen()["refuse"]:
            raise ValueError(f"Display rejected {hz} Hz at the current resolution.")
        time.sleep(0.3)  # a screen takes a moment
        screen(now=hz, **({"saved": hz} if save else {}))
    nt._display_query, nt._display_set_hz = query, change
    nt._get_overlay_guid = lambda: nt.POWER_OVERLAYS["balanced"]
    nt._theme_values = lambda: [0, 0]
    nt.tweaks.dnd_get = lambda: 0
    nt.RATE.wait = WAIT
    return nt


if len(sys.argv) > 3 and sys.argv[3] == "watch":  # Lanes' own crash watcher, on the stand-in screen
    import types
    stand_in()
    sys.modules["monitors"] = types.SimpleNamespace(release_layers=lambda: None)
    sys.modules["proxies"] = types.SimpleNamespace(recover=lambda: None)
    import lanes
    lanes.recover_panel = lambda: None
    lanes.watch(int(sys.argv[4]))
    sys.exit()

if len(sys.argv) > 3 and sys.argv[3] == "serve":  # Lanes itself: the page's files, and its real calls
    nt = stand_in()
    import controls, lanes
    def spawn():
        subprocess.Popen([sys.executable, "-B", __file__, str(src), str(scratch), "watch", str(os.getpid())],
                         creationflags=subprocess.CREATE_NO_WINDOW, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    lanes.spawn_watcher = spawn
    api = controls.Controls.__new__(controls.Controls)
    class Door(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def answer(self, body, kind):
            self.send_response(200); self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            name = self.path.split("?")[0].lstrip("/") or "page.html"
            f = scratch / name if name == "page.html" else src / "web" / name
            if name not in ("page.html", "controls_v2.js", "style.css") or not f.is_file(): return self.send_error(404)
            self.answer(f.read_bytes(), {".css": "text/css", ".js": "text/javascript", ".html": "text/html; charset=utf-8"}.get(f.suffix, "application/octet-stream"))
        def do_POST(self):
            name, args = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            try: out = dict(ok=getattr(api, name)(*args)) if name in ("native_tray_state", "native_refresh_rate") else dict(error="not here")
            except Exception as e: out = dict(error=str(e))
            self.answer(json.dumps(out).encode(), "application/json")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Door)
    print(server.server_port, flush=True)
    server.serve_forever()

results = []
def check(name, ok, got=""):
    results.append(bool(ok))
    print("PASS" if ok else "FAIL", name, "" if ok else got, flush=True)

scratch.mkdir(parents=True, exist_ok=True)
shots = Path(os.environ.get("LANES_HZ_SHOTS", scratch / "shots")); shots.mkdir(parents=True, exist_ok=True)
index = (src / "web/index.html").read_text(encoding="utf8")
part = lambda a, z: index[index.index(a):index.index(z, index.index(a)) + len(z)]
(scratch / "page.html").write_text('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Lanes</title><link rel="stylesheet" href="style.css">'
    '<style>body{display:block;padding:32px;overflow:auto}section{max-width:860px;margin:auto}</style></head><body>'
    + part('<section id="q-native-v2">', "</section>") + part('<dialog class="modal" id="hz-dialog"', "</dialog>") +
    '<script>window.pywebview={api:new Proxy({},{get:(t,k)=>async(...a)=>{const r=await(await fetch("/api",{method:"POST",body:JSON.stringify([k,a])})).json();'
    'if(r.error)throw new Error(r.error);return r.ok;}})};</script><script src="controls_v2.js"></script></body></html>', encoding="utf8")
FILE.write_text(json.dumps(dict(now=60, saved=60, rates=[60, 120, 144], refuse=False)))

def lanes_up():
    p = subprocess.Popen([sys.executable, "-B", __file__, str(src), str(scratch), "serve"], stdout=subprocess.PIPE, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
    return p, int(p.stdout.readline())

edge = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft/Edge/Application/msedge.exe"
cmd = [str(edge), "--headless=new","--no-first-run","--disable-sync","--disable-extensions",
       "--disable-background-networking","--disable-component-update","--disable-default-apps",
       "--disable-breakpad","--disable-gpu","--no-default-browser-check","--disable-crash-reporter",
       "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1","--no-proxy-server",
       f"--user-data-dir={scratch/'edge'}", "--remote-debugging-port=0", "--remote-debugging-address=127.0.0.1", "about:blank"]
seq=0
def rpc(method,params=None,sid=None):
    global seq
    seq+=1
    req=dict(id=seq,method=method,params=params or {})
    if sid: req["sessionId"]=sid
    transport.stdin.write(json.dumps(req).encode()+b"\n")
    transport.stdin.flush()
    msg=json.loads(transport.stdout.readline())
    assert msg["id"]==seq and "error" not in msg, str(msg)[:300]
    return msg["result"]

# Edge can relaunch without inheriting the pipe handles. Use the disposable
# profile's loopback socket, as in page_walk.mjs. CI provides Node 24.
node = shutil.which("node")
if not node:
    raise RuntimeError("The refresh page test needs Node 22 or newer.")
js_bridge = """
const sock=new WebSocket(process.argv[1])
sock.onopen=()=>require('readline').createInterface({input:process.stdin}).on('line',l=>sock.send(l))
sock.onmessage=e=>{if(JSON.parse(e.data).id)console.log(e.data)}
sock.onclose=()=>process.exit()
"""
browser=subprocess.Popen(cmd,creationflags=subprocess.CREATE_NO_WINDOW,stderr=subprocess.DEVNULL)
portfile=scratch/"edge"/"DevToolsActivePort"
for _ in range(200):
    time.sleep(.1)
    if portfile.exists() and len(portfile.read_text().splitlines()) >= 2:
        break
else:
    if browser.poll() is None:
        browser.terminate()
    raise TimeoutError("Edge did not start the refresh test browser.")
port,path=portfile.read_text().splitlines()[:2]
assert port.isdigit() and path.startswith("/devtools/browser/")
transport=subprocess.Popen([node,"-e",js_bridge,"ws://127.0.0.1:"+port+path],stdin=subprocess.PIPE,stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
guard = threading.Timer(120, transport.terminate); guard.daemon = True; guard.start()
lanes_p = None
try:
    sid = rpc("Target.attachToTarget", {"targetId": rpc("Target.createTarget", {"url": "about:blank"})["targetId"], "flatten": True})["sessionId"]
    rpc("Emulation.setDeviceMetricsOverride", dict(width=960, height=460, deviceScaleFactor=1.5, mobile=False), sid)
    def js(e):
        a = rpc("Runtime.evaluate", {"expression": e, "awaitPromise": True, "returnByValue": True}, sid)
        assert "exceptionDetails" not in a, str(a)[:400]
        return a["result"].get("value")
    def until(e, secs=15):
        end = time.monotonic() + secs
        while time.monotonic() < end:
            if js(e): return True
            time.sleep(0.05)
        return False
    def shot(name):
        js("Promise.all(document.getAnimations().filter(a=>a.effect.getTiming().iterations===1).map(a=>a.finished)).then(()=>true)")
        (shots / f"{name}.png").write_bytes(base64.b64decode(rpc("Page.captureScreenshot", {"format": "png"}, sid)["data"]))
    def key(k, code):
        for t in ("keyDown", "keyUp"): rpc("Input.dispatchKeyEvent", {"type": t, "key": k, "code": k, "windowsVirtualKeyCode": code, **({"text": "\r"} if k == "Enter" and t == "keyDown" else {})}, sid)
    def show(theme="light"):
        rpc("Page.navigate", {"url": f"http://127.0.0.1:{port}/"}, sid)
        assert until("document.readyState==='complete' && !!window.ControlsV2 || typeof ControlsV2!=='undefined'")
        js(f"document.documentElement.dataset.theme='{theme}'")
    def load():
        js("ControlsV2.loadNativeTray().then(()=>true)")
    text = lambda i: js(f"document.getElementById('{i}').textContent")
    opened = "document.getElementById('hz-dialog').open"
    def pick(hz):
        js(f"(()=>{{const s=document.getElementById('q-hz-select');s.value='{hz}';s.onchange();document.getElementById('q-hz-apply').click()}})()")
    shows = lambda now, saved=None: screen()["now"] == now and (saved is None or screen()["saved"] == saved)

    def came_to(hz, secs=3):  # well before the time runs out, so it was the answer and not the clock
        end = time.monotonic() + secs
        while time.monotonic() < end and not shows(hz, hz): time.sleep(0.02)
        return shows(hz, hz)

    lanes_p, port = lanes_up()
    show(); check("before the answer it says it is reading", "Reading" in text("q-hz-note") and js("document.getElementById('q-hz-apply').disabled")); shot("1-loading")
    load(); check("the rate now is shown and can't be tried again", js("document.getElementById('q-hz-select').selectedOptions[0].textContent") == "60 Hz (now)" and js("document.getElementById('q-hz-apply').disabled")); shot("2-ready")
    pick(144); check("while it switches it says so", until("document.getElementById('q-hz-note').textContent==='Switching…'", 2))
    check("then it asks", until(opened) and text("hz-title") == "Keep 144 Hz?" and shows(144, 60), screen())
    check("the safe answer has the keyboard, and the count runs", js("document.activeElement.id") == "hz-back" and "Going back to 60 Hz" in text("hz-count")); shot("3-asking")
    key("Escape", 27); check("Esc goes back", until("!" + opened) and came_to(60) and until("document.getElementById('q-hz-note').textContent===''"), screen())
    pick(144); until(opened); js("document.getElementById('hz-keep').focus()"); key("Enter", 13)
    check("Keep by keyboard keeps it", until("!" + opened) and shows(144, 144) and text("q-hz-undo") == "Undo, back to 60 Hz", screen()); shot("4-kept")
    js("document.getElementById('q-hz-undo').click()"); check("Undo gives the old rate back", until("document.getElementById('q-hz-undo').hidden") and shows(60, 60), screen())
    pick(120); until(opened); check("no answer: it goes back by itself and says so", until("!" + opened, WAIT + 8) and shows(60, 60) and until("document.getElementById('q-hz-note').textContent.startsWith('Nobody kept it')", 5), (screen(), text("q-hz-note"))); shot("5-by-itself")

    # The separate no-answer case has already exercised the timer. Require
    # evidence of the live watcher before starting the short crash trial.
    import psutil
    def watching():
        try:
            note = json.loads((Path(os.environ["LANES_HOME"]) / "watcher.json").read_text())
            return (note["of"] == lanes_p.pid and
                    psutil.Process(note["pid"]).create_time() == note["born"])
        except (KeyError, OSError, ValueError, psutil.Error):
            return False

    deadline = time.monotonic() + 10
    while not watching() and time.monotonic() < deadline:
        time.sleep(.05)
    assert watching(), "No live crash watcher for this test instance"
    pick(144)
    assert until(opened) and shows(144, 60), (screen(), text("q-hz-note"))
    before = screen(); t0 = time.monotonic(); lanes_p.kill(); lanes_p.wait()
    while screen()["now"] != 60 and time.monotonic() - t0 < 10: time.sleep(0.02)
    took = time.monotonic() - t0
    check("Lanes killed while it asks: the crash watcher gives the old rate back", before["now"] == 144 and shows(60, 60), (before, screen()))
    print(f"     {before['now']} Hz when killed, {screen()['now']} Hz {took:.2f} s later (nobody pressed anything)")
    lanes_p, port = lanes_up(); show("dark"); load()
    check("the next start has nothing left over", not js(opened) and js("document.getElementById('q-hz-undo').hidden") and js("document.getElementById('q-hz-select').value") == "60")
    pick(144); until(opened); shot("6-asking-dark"); js("document.getElementById('hz-back').click()"); until("!" + opened)
    screen(refuse=True); pick(144)
    check("a rate the screen refuses is told beside the button", until("document.getElementById('q-hz-note').textContent.includes('rejected 144')") and shows(60, 60) and not js(opened), text("q-hz-note")); shot("7-refused")
    screen(refuse=False, rates=[60]); load(); check("a screen with one rate says so", text("q-hz-note") == "This screen only has 60 Hz." and js("document.getElementById('q-hz-select').disabled"))
    screen(rates=[]); load(); check("no answer from Windows says so", "didn't say" in text("q-hz-note"))
    ms = js("(async()=>{const t=performance.now();await ControlsV2.loadNativeTray();return performance.now()-t})()")
    check("reading it stays under 300 ms", ms < 300, ms)
finally:
    if lanes_p: lanes_p.kill(); lanes_p.wait(5)
    try: rpc("Browser.close")
    except Exception: browser.terminate()
    guard.cancel(); transport.terminate(); transport.wait(5); browser.wait(10)
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
