"""The phone page over real HTTPS, on 127.0.0.1 only: joining, rights, files both ways, and what must be refused."""
import hashlib, http.client, json, os, socket, ssl, sys, threading, time
from pathlib import Path

ROOT, WORK = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
os.environ.setdefault("LANES_HOME", str(WORK / "home")); os.environ.setdefault("LANES_DB", str(WORK / "home" / "lanes.db"))
sys.path.insert(0, str(ROOT))
import ipaddress
import lanes, phone, qr, store

fails = 0


def check(name, ok, more=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name, "" if ok else more, flush=True)


JOB, D = "123abcdef012", WORK / "received"
D.mkdir(parents=True)


class App:
    calls, why = [], ""
    def state(self): return {"armed": "Music", "kpi": {"cpu": 7, "ram_free": 20.4, "gpu": {"name": "SECRET", "load": 5}}, "jobs": ["SECRET"]}
    def activate(self, n): self.calls.append(("mode", n))
    def dl_state(self): return {"jobs": [{"id": JOB, "state": "running", "pct": 5, "title": "https://x.example/SECRET", "url": "https://x.example/SECRET", "file": "C:/SECRET"}, {"id": "f" * 12, "state": "done", "pct": 100, "title": "Old", "url": "u"}]}
    def dl_add(self, url, kind, auto=False): self.calls.append(("add", url, kind, auto)); return self.why
    def dl_pause(self, i): self.calls.append(("hold", i)); return i == JOB
    def dl_resume(self, i): self.calls.append(("resume", i)); return i == JOB
    def playback(self, action=None, expected=None):
        if action: self.calls.append((action, expected))
        return {"available": True, "actions": ["next", "pause"], "source": "pc", "title": "Clair de lune", "artist": "Debussy"}
    def home_controls(self): return {"volume": 42}
    def home_volume(self, v): self.calls.append(("volume", v))


app, game, say, asked = App(), [False], [None], []
def show():
    q = phone.state()["ask"]; asked.append(q)
    if say[0] is not None: phone.answer(q["id"], say[0])


# nothing on by itself, and only on a private network
args = (app, lambda: game[0], show, lambda: D)
phone.start(*args)
check("off until it is turned on", phone._server is None and not phone.state()["on"])
real = phone._lan
row = {"ip": "192.168.1.7", "bits": 24, "category": "Public"}
phone._networks = lambda: [row]
def lan():
    try: return str(real())
    except ValueError as e: return str(e)
check("a network Windows calls public is refused, and named", lan() == "public")
row["category"] = "Private"
check("a private one is used", lan() == "192.168.1.7/24")
for ip in ("127.0.0.1", "8.8.8.8", "169.254.1.8", "100.64.1.1", "172.32.1.5"):
    row["ip"] = ip; check(f"never on {ip}", lan() == "none")
phone._networks = lambda: [{"ip": "10.1.1.1", "bits": 24, "category": "Private"}, {"ip": "10.2.2.2", "bits": 24, "category": "Private"}]
phone._outward = lambda: "10.2.2.2"
check("with two home networks, the one in use", lan() == "10.2.2.2/24")
phone._outward = lambda: ""
check("no guess between two", lan() == "none")

# An address can disappear and return before the first five-second
# watcher tick. Only failed opens should be throttled for that address.
from unittest.mock import patch
from types import SimpleNamespace

def rapid_return(opened):
    stop = threading.Event()
    attempts = []
    ticks = []
    def opening():
        attempts.append(1)
        if opened:
            phone._server = SimpleNamespace(closed=threading.Event())
        return opened
    def advance(_):
        ticks.append(1)
        if phone._server:
            phone._server.closed.set()
        if len(ticks) == 3:
            stop.set()
    with patch.object(phone, "_server", None), patch.object(phone, "_quit", stop), \
         patch.object(stop, "wait", advance), patch.object(phone, "wanted", return_value=True), \
         patch.object(phone, "_open", opening), patch.object(phone, "_signature", return_value=["home"]), \
         patch.object(phone.time, "monotonic", return_value=10):
        phone._keep()
    return len(attempts)

check("fast return to the same network reopens immediately", rapid_return(True) == 3)
check("a missed bind tries again next tick then backs off", rapid_return(False) == 2)

# the trial listens on this PC only
phone._lan = lambda: ipaddress.IPv4Interface("127.0.0.1/8")
phone._private = lambda ip: ip.is_loopback
# Before the accept loop gets a timeslice, one full supported burst must fit.
# Use a distinct loopback listener with no handlers or external traffic.
from contextlib import ExitStack
with ExitStack() as sockets:
    burst = phone._Server(phone._lan(), 0, None, None, None, None, None)
    sockets.callback(burst.server_close)
    for _ in range(phone.CLIENTS):
        sockets.enter_context(socket.create_connection(burst.server_address, timeout=3))
    check("the TCP queue holds a full phone burst", burst.request_queue_size >= phone.CLIENTS)

def enable():
    phone.switch(True, *args, 0)
    deadline = time.monotonic() + 40
    while not phone.state()["ready"] and time.monotonic() < deadline:
        time.sleep(.05)
    server = phone._server
    if not server or server.closed.is_set() or not phone._keeper[0].is_alive():
        raise RuntimeError("phone listener or network watcher unavailable")
    return server, *server.server_address

S, IP, PORT = enable()
check("it opens", phone.state()["ready"], phone._why)
check("only on that one address", IP == "127.0.0.1")
kept = (store.DB.parent / "phone-key.bin").read_bytes()
check("the certificate's key is locked by Windows, and no plain copy is left", b"PRIVATE" not in kept and b"cert" not in kept and not list(store.DB.parent.glob("tmp*")))
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE


def raw(text, body=b""):
    with ctx.wrap_socket(socket.create_connection((IP, PORT), 10)) as s:
        s.sendall(text.encode() + body); r = http.client.HTTPResponse(s); r.begin(); return r.status, dict(r.getheaders()), r.read()


def req(path, data=None, key="", method="POST", body=None, **more):
    c = http.client.HTTPSConnection(IP, PORT, context=ctx, timeout=20)
    h = {"Origin": S.origin, "Content-Type": "application/json", **({"Authorization": "Bearer " + key} if key else {}), **{k.replace("_", "-"): v for k, v in more.items()}}
    h = {k: v for k, v in h.items() if v is not None}
    c.request(method, path, json.dumps(data or {}) if body is None and method == "POST" else body, h)
    r = c.getresponse(); b = r.read(); hs = dict(r.getheaders()); c.close()
    return r.status, (json.loads(b) if "json" in hs.get("Content-Type", "") else b), hs


# the page
st, page, hs = req("/", method="GET", Origin=None, Content_Type=None)
csp = hs["Content-Security-Policy"]
check("the page opens", st == 200 and b"Send files to the PC" in page)
check("only its own script may run, nothing may frame it or be loaded from elsewhere", "default-src 'none'" in csp and "script-src 'sha256-" in csp and "unsafe" not in csp and "frame-ancestors 'none'" in csp and b"https://" not in page.replace(b"https://192", b""))
check("it isn't kept", hs["Cache-Control"] == "no-store" and "Access-Control-Allow-Origin" not in hs)
try:
    with socket.create_connection((IP, PORT), 5) as s: s.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n"); got = s.recv(50)
except OSError: got = b""
check("no plain HTTP", not got.startswith(b"HTTP"))
H = f"Host: {S.host}\r\nOrigin: {S.origin}\r\nContent-Type: application/json\r\n"
for name, text, want in (("another name for this PC", "GET / HTTP/1.1\r\nHost: evil.example\r\n\r\n", 403), ("a folder path", f"GET /../lanes.db HTTP/1.1\r\nHost: {S.host}\r\n\r\n", 404), ("a file of Lanes", f"GET /app.js HTTP/1.1\r\nHost: {S.host}\r\n\r\n", 404),
    ("another verb", f"PUT / HTTP/1.1\r\n{H}\r\n", 400), ("two lengths", f"POST /now HTTP/1.1\r\n{H}Content-Length: 2\r\nContent-Length: 3\r\n\r\n", 400), ("chunks", f"POST /now HTTP/1.1\r\n{H}Transfer-Encoding: chunked\r\n\r\n", 400),
    ("a huge question", f"POST /now HTTP/1.1\r\n{H}Content-Length: 9999999\r\n\r\n", 413), ("endless headers", "GET / HTTP/1.1\r\n" + "".join(f"A{i}: b\r\n" for i in range(60)) + "\r\n", 431), ("a long line", "GET /" + "a" * 3000 + " HTTP/1.1\r\n\r\n", 414)):
    try: got = raw(text)[0]
    except OSError: got = want  # cut off, which is a refusal too
    check("refuses " + name, got == want, got)
# Model a separate TLS record arriving just after the server rejects the headers.
with ctx.wrap_socket(socket.create_connection((IP, PORT), 10)) as split:
    split.sendall(f"POST /now HTTP/1.1\r\n{H}Sec-Fetch-Site: cross-site\r\nContent-Length: 2\r\n\r\n".encode())
    time.sleep(.03)
    split.sendall(b"{}")
    response = http.client.HTTPResponse(split)
    response.begin()
    check("late POST body preserves refusal", response.status == 403 and response.read() == b"{}")
check("refuses another site's page", req("/now", Origin="https://evil.example")[0] == 403 and req("/now", Origin=None)[0] == 403 and req("/now", Sec_Fetch_Site="cross-site")[0] == 403)
check("refuses a form post", req("/pair", body="code=1", Content_Type="text/plain")[0] == 415)

# joining
pair = lambda code, name="My phone": req("/pair", {"code": code, "name": name})
check("no code, no question", pair("00000000")[0] == 403 and not asked)
c = phone.code(); wrong = f"{(int(c['code']) + 1) % 10**8:08d}"
check("the picture holds the address and the code", c["qr"] == qr.path(f"{S.origin}/#{c['code']}"))
check("five tries, then even the right code is refused", all(pair(wrong)[0] == 403 for _ in range(5)) and pair(c["code"])[0] == 429 and not asked)
c = phone.code(); S.pin[1] = 0
check("a code runs out", pair(c["code"])[0] == 403)
check("a name can't carry markup", pair(phone.code()["code"], "<b>x</b>")[0] == 400)
say[0] = False; c = phone.code()
check("a no on the PC refuses, and spends the code", pair(c["code"])[0] == 403 and pair(c["code"])[0] == 403 and len(asked) == 1 and not phone.phones())
check("then it has to wait a moment", pair(phone.code()["code"])[0] == 429); S.quiet.clear()
say[0] = None; phone.ASK = .3
check("no answer is a no", pair(phone.code()["code"])[0] == 403 and not phone.phones()); phone.ASK = 20; S.quiet.clear()
game[0] = True; say[0] = list(phone.RIGHTS)
check("no questions during a game", pair(phone.code()["code"])[0] == 403); game[0] = False
c = phone.code(); got = []
ts = [threading.Thread(target=lambda: got.append(pair(c["code"]))) for _ in range(4)]; [t.start() for t in ts]; [t.join() for t in ts]
check("four at once with one code: one gets in", sorted(g[0] for g in got) == [200, 403, 403, 403] and len(phone.phones()) == 1, [g[0] for g in got])
A = next(g[1]["key"] for g in got if g[0] == 200); a = phone.phones()[0]["id"]
say[0] = ["sound"]; B = pair(phone.code()["code"], "Kitchen tablet")[1]["key"]; b = phone.phones()[1]["id"]
dump = str(phone._sql("SELECT * FROM phones"))
check("Lanes keeps no key", A not in dump and B not in dump and A not in str(phone.state()) and "digest" not in str(phone.state()))
check("both show as connected", all(p["here"] for p in phone.state()["phones"]))

# A remote is a separate one-show desktop grant, even for a fully trusted phone.
from contextlib import nullcontext
fake = SimpleNamespace(name="SECRET.pptx", count=3, slide=1)
fake.position = lambda: fake.slide
fake.jump = lambda i, allowed: allowed() and setattr(fake, "slide", i)
S.remote.source = lambda: nullcontext(fake)
check("no presentation by default", req("/slides", {"action": "prepare"}, key=A)[0] == 403)
consent = phone.slides("prepare", a)
check("only the desktop sees a pending consent", "slides" not in req("/now", key=A)[1])
check("desktop approves one phone", phone.slides("approve", a, consent["grant"], "pad").get("ok"))
def wait_slide(index):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        current = req("/now", key=A)[1].get("slides", {})
        if current.get("slide") == index:
            return current
        time.sleep(.02)
    raise AssertionError("remote did not synchronize")
current = wait_slide(1)
check("no name or notes shared in pad", "SECRET" not in str(current))
move = dict(grant=current["grant"], revision=current["revision"], target=2)
check("another phone cannot use the grant", "slides" not in req("/now", key=B)[1] and req("/slides", move, key=B)[0] == 403)
check("no arbitrary actions", req("/slides", dict(move, keys="Enter"), key=A)[0] == 403)
check("authorized slide changes once", req("/slides", move, key=A)[0] == 200 and wait_slide(2) and req("/slides", move, key=A)[0] == 403)
check("phone can revoke", req("/slides", {"grant":current["grant"], "stop":True}, key=A)[0] == 200 and "slides" not in req("/now", key=A)[1])

S.remote.worker.join(2)
consent = phone.slides("prepare", a)
assert phone.slides("approve", a, consent["grant"], "pad").get("ok")
wait_slide(2)
def revoke_during_sound(api):
    S.remote.stop(a)
    return {}
with patch.object(S.watch, "read", revoke_during_sound):
    check("revocation during status collection wins", "slides" not in req("/now", key=A)[1])

S.remote.worker.join(2)
consent = phone.slides("prepare", a)
assert phone.slides("approve", a, consent["grant"], "pad").get("ok")
wait_slide(2)
with patch.object(phone, "_sql", side_effect=RuntimeError("simulated database failure")):
    try:
        phone.remove(a)
    except RuntimeError:
        pass
    check("remote revoked even when removal fails", S.remote.state(a) is None)

# what each may see and do
st, n, _ = req("/now", key=A)
check("the first phone sees everything it may", st == 200 and n["mode"] == "Music" and n["sound"]["title"] == "Clair de lune" and n["sound"]["volume"] == 42 and n["kpi"]["cpu"] == 7 and [j["title"] for j in n["jobs"]] == ["Download"], n)
check("no links, paths or names of parts reach a phone", "SECRET" not in json.dumps(n))
st, n, _ = req("/now", key=B)
check("the second sees sound only", set(n) == {"pc", "name", "rights", "game", "inbox", "sound"}, list(n))
app.calls.clear()
check("and can do nothing else", all(req("/" + k, d, key=B)[0] == 403 for k, d in (("mode", {"mode": None}), ("add", {"url": "https://a.example/x"}), ("hold", {"id": JOB}))) and not app.calls)
check("volume and pause work", req("/volume", {"volume": 30}, key=B)[0] == 200 and req("/pause", key=B)[0] == 200 and app.calls == [("volume", 30), ("pause", "pc")], app.calls)
check("only what the player offers, and only real values", req("/play", key=B)[0] == 409 and req("/volume", {"volume": 101}, key=B)[0] == 400 and req("/volume", {"volume": True}, key=B)[0] == 400 and req("/volume", {"volume": 5, "x": 1}, key=B)[0] == 400)
modes = phone._modes(); admin = [m for m in lanes.profiles() if m not in modes]
app.calls.clear()
check("modes that need administrator rights aren't offered", "Gaming" in admin and "Music" in modes and req("/mode", {"mode": "Gaming"}, key=A)[0] == 400 and not app.calls, modes)
check("others are, and off", req("/mode", {"mode": "Music"}, key=A)[0] == 200 and req("/mode", {"mode": None}, key=A)[0] == 200 and app.calls == [("mode", "Music"), ("mode", None)])
phone._addresses = lambda h: {"good.example": ["93.184.216.34"], "inside.example": ["192.168.1.1"], "both.example": ["93.184.216.34", "10.0.0.1"]}.get(h, ["93.184.216.34"])
app.calls.clear()
check("a link is added", req("/add", {"url": "https://good.example/v"}, key=A)[0] == 200 and app.calls == [("add", "https://good.example/v", "best", True)], app.calls)
bad = ["http://good.example/", "file:///C:/x", "https://192.168.1.1/", "https://inside.example/", "https://both.example/", "https://u:p@good.example/", "https://good.example:8443/", "https://localhost/", "https://router.lan/", "--exec=calc", "https://good.example/\nx", 5]
app.calls.clear()
check("links into the home, files and tricks are refused", all(req("/add", {"url": u}, key=A)[0] == 400 for u in bad) and not app.calls)
app.why = "It's already in the list."; check("Lanes' own reason comes back", req("/add", {"url": "https://good.example/v"}, key=A)[1]["why"] == app.why); app.why = ""
check("downloads pause and resume", req("/hold", {"id": JOB}, key=A)[0] == 200 and req("/resume", {"id": JOB}, key=A)[0] == 200 and req("/hold", {"id": "../../x"}, key=A)[0] == 400)
check("unknown actions don't exist", all(req("/" + x, key=A)[0] == 404 for x in ("state", "files", "run", "activate", "__init__", "")))
game[0] = True; app.calls.clear()
check("in a game: look, and turn the mode off, nothing else", req("/now", key=A)[1]["game"] is True and req("/volume", {"volume": 5}, key=A)[0] == 423 and req("/offer", {"files": [{"name": "a", "size": 1}]}, key=A)[0] == 423 and req("/mode", {"mode": None}, key=A)[0] == 200 and app.calls == [("mode", None)])
game[0] = False

# phone to PC
def give(key, files, **more):
    st, r, _ = req("/offer", {"files": [{"name": n, "size": len(d)} for n, d in files]}, key=key)
    if st != 200: return st
    return [req("/put", key=key, body=d, X_Ticket=t, Content_Type="application/octet-stream", **more)[0] for (n, d), t in zip(files, r["tickets"])]
big = os.urandom(6_000_000); asked.clear(); say[0] = False
check("a phone that may send isn't asked about", give(A, [("Photo.jpg", big), ("Photo.jpg", b"two"), ("empty.txt", b"")]) == [200] * 3 and not asked)
check("the files are whole, and nothing is replaced", hashlib.sha256((D / "Photo.jpg").read_bytes()).digest() == hashlib.sha256(big).digest() and (D / "Photo (2).jpg").read_bytes() == b"two" and (D / "empty.txt").read_bytes() == b"")
check("they carry Windows' mark", "ZoneId=3" in Path(str(D / "Photo.jpg") + ":Zone.Identifier").read_text())
check("the other phone is asked about, and a no stops it", give(B, [("x.txt", b"x")]) == 403 and asked[-1]["kind"] == "receive" and asked[-1]["name"] == "Kitchen tablet" and asked[-1]["first"] == "x.txt" and not (D / "x.txt").exists(), asked)
S.quiet.clear(); say[0] = True
check("a yes lets it through", give(B, [("x.txt", b"x")]) == [200] and (D / "x.txt").exists())
before = set(WORK.rglob("*"))
check("names can't leave the folder or pretend", give(A, [("..\\..\\evil.txt", b"1"), ("C:\\Windows\\x.txt", b"2"), ("CON.txt", b"3"), ("a\u202egpj.exe", b"4"), ("x.txt:hidden", b"5"), ("", b"6")]) == [200] * 6 and all(p.parent == D for p in set(WORK.rglob("*")) - before if p.is_file() and p.suffix not in (".db", ".db-wal", ".db-shm")), sorted(p.name for p in D.iterdir()))
check("files that act by being seen arrive harmless", give(A, [("Desktop.ini", b"1"), ("Photo.LNK", b"2")]) == [200] * 2 and (D / "Desktop.ini.download").exists() and (D / "Photo.LNK.download").exists() and not (D / "Photo.LNK").exists())
st, r, _ = req("/offer", {"files": [{"name": "one.bin", "size": 4}]}, key=A); t = r["tickets"][0]
check("a ticket is for one phone, one size, one use", req("/put", key=B, body=b"abcd", X_Ticket=t)[0] == 403 and req("/put", key=A, body=b"abcde", X_Ticket=t)[0] == 403 and req("/put", key=A, body=b"abcd", X_Ticket=t)[0] == 200 and req("/put", key=A, body=b"abcd", X_Ticket=t)[0] == 403)
check("no ticket, no file", req("/put", key=A, body=b"abcd")[0] == 403 and req("/put", body=b"abcd", X_Ticket=t)[0] == 401)
check("sizes and counts have limits", all(req("/offer", {"files": f}, key=A)[0] == 400 for f in ([], [{"name": "a", "size": -1}], [{"name": "a", "size": True}], [{"name": "a", "size": 1, "path": "x"}], [{"name": "a", "size": 1}] * 501)) and req("/offer", {"files": [{"name": "a", "size": 1 << 41}]}, key=A)[0] == 507)
st, r, _ = req("/offer", {"files": [{"name": "cut.bin", "size": 1000}]}, key=A)
with ctx.wrap_socket(socket.create_connection((IP, PORT), 10)) as s:
    s.sendall(f"POST /put HTTP/1.1\r\n{H}Authorization: Bearer {A}\r\nX-Ticket: {r['tickets'][0]}\r\nContent-Length: 1000\r\n\r\n".encode() + b"x" * 100)
    end = time.time() + 5
    while time.time() < end and not (phone.LIVE and next(iter(phone.LIVE.values()))[0]): time.sleep(.02)
end = time.time() + 5
while time.time() < end and (phone.files("in")[0]["name"], phone.files("in")[0]["state"]) != ("cut.bin", "failed"): time.sleep(.05)
check("a dropped connection leaves nothing behind", phone.files("in")[0]["state"] == "failed" and not list(D.glob("cut*")) and not list(D.glob("*.part")) and not phone.LIVE, (phone.files("in")[0], list(D.glob("cut*")), list(D.glob("*.part")), phone.LIVE))
st, r, _ = req("/offer", {"files": [{"name": "stop.bin", "size": 1000}]}, key=A)
s = ctx.wrap_socket(socket.create_connection((IP, PORT), 10)); s.sendall(f"POST /put HTTP/1.1\r\n{H}Authorization: Bearer {A}\r\nX-Ticket: {r['tickets'][0]}\r\nContent-Length: 1000\r\n\r\n".encode() + b"x" * 100)
end = time.time() + 5
while time.time() < end and not (phone.LIVE and next(iter(phone.LIVE.values()))[0]): time.sleep(.02)
f = phone.files("in")[0]; check("the PC shows it arriving", f["state"] == "moving" and f["done"] == 100, f)
phone.halt(f["id"]); end = time.time() + 5
while time.time() < end and phone.LIVE: time.sleep(.02)
s.close()
check("and can stop it", phone.files("in")[0]["state"] == "stopped" and not list(D.glob("*.part")) and not phone.LIVE, phone.files("in")[0])
got = next(x for x in phone.files("in") if x["name"] == "Photo.jpg")
check("Show finds it, by its row only", phone.where(got["id"]) == str(D / "Photo.jpg") and phone.where("nope") == "" and "path" not in got)

# PC to phone
src = WORK / "Résumé 日本.pdf"; src.write_bytes(big)
check("folders and missing files are refused", phone.send(a, [str(D)]) and phone.send(a, [str(WORK / "no.txt")]) and phone.send("nobody", [str(src)]))
check("a file waits for its phone", phone.send(a, [str(src)]) == "" and req("/now", key=A)[1]["inbox"][0]["name"] == src.name and req("/now", key=B)[1]["inbox"] == [])
check("the phone isn't told where it is", str(WORK) not in json.dumps(req("/now", key=A)[1]))
i = phone.files("out")[0]["id"]
check("another phone can't ask for it", req("/ticket", {"id": i}, key=B)[0] == 404)
check("nor for a file that was received", req("/ticket", {"id": got["id"]}, key=A)[0] == 404)
at = req("/ticket", {"id": i}, key=A)[1]["get"]
st, body, hs = req(at, method="GET", Origin=None, Content_Type=None)
check("it arrives whole, to be saved and never opened as a page", st == 200 and body == big and hs["Content-Disposition"].startswith("attachment;") and "filename*=UTF-8''R%C3%A9sum%C3%A9" in hs["Content-Disposition"] and hs["Content-Type"] == "application/octet-stream" and hs["Content-Security-Policy"] == "sandbox")
end = time.time() + 5
while time.time() < end and phone.files("out")[0]["state"] != "done": time.sleep(.02)
check("then it leaves the phone's list", phone.files("out")[0]["state"] == "done" and req("/now", key=A)[1]["inbox"] == [])
check("a guess finds nothing", req("/get/" + "0" * 48, method="GET", Origin=None)[0] == 404 and req(at, method="GET", Origin=None, Sec_Fetch_Site="cross-site")[0] == 403)
phone.send(a, [str(src)]); i = phone.files("out")[0]["id"]; at = req("/ticket", {"id": i}, key=A)[1]["get"]; phone.halt(i)
check("taken back is gone, even with an address in hand", req(at, method="GET", Origin=None)[0] == 404 and req("/now", key=A)[1]["inbox"] == [])
gone = WORK / "gone.txt"; gone.write_text("x"); phone.send(a, [str(gone)]); i = phone.files("out")[0]["id"]; gone.unlink(); at = req("/ticket", {"id": i}, key=A)[1]["get"]
check("a deleted file says so", req(at, method="GET", Origin=None)[0] == 404 and phone.files("out")[0]["state"] == "gone")

# changing, removing, guessing
check("the PC can change what a phone may do, at once", phone.allow(b, []) and req("/pause", key=B)[0] == 403 and phone.rename(b, "Tablet") and not phone.rename(b, "<x>") and phone.phones()[1]["name"] == "Tablet")
phone.send(b, [str(src)]); at = req("/ticket", {"id": phone.files("out")[0]["id"]}, key=B)[1]["get"]
phone.remove(b)
check("a removed phone is out, with everything it held", req("/now", key=B)[0] == 401 and req(at, method="GET", Origin=None)[0] == 404 and len(phone.phones()) == 1)
check("guessing keys gets slower", [req("/now", key=os.urandom(32).hex())[0] for _ in range(22)][-1] == 429); S.failures.clear()
# Toggling the stored flag alone can retire the watcher but leave its
# listener up. Exercise the actual stop/start lifecycle around restore.
backup = store.backup(WORK / "b.db")
watcher = phone._keeper[0]
phone.switch(False)
check("listener and watcher both stopped", S.closed.is_set() and S.socket.fileno() == -1 and not watcher.is_alive())
store.restore(backup)
check("bringing back a backup can't turn it on", not phone.wanted() and not phone.state()["ready"])
S, IP, PORT = enable()
check("a fresh network watcher is running", phone._keeper[0] is not watcher)
H = f"Host: {S.host}\r\nOrigin: {S.origin}\r\nContent-Type: application/json\r\n"

# many at once, and slow ones
got = []; ts = [threading.Thread(target=lambda: got.append(req("/now", key=A)[0])) for _ in range(12)]; [t.start() for t in ts]; [t.join() for t in ts]
check("twelve questions at once", got == [200] * 12, got)
phone.READ = .5; t = time.time()
with ctx.wrap_socket(socket.create_connection((IP, PORT), 10)) as s:
    s.sendall(b"GET / HT"); s.settimeout(6)
    try: s.recv(10)
    except OSError: pass
check("a silent connection is cut", time.time() - t < 4); phone.READ = 15

# the network goes away, and comes back
sig = phone._signature
phone._signature = lambda: ["other"]
def away(): raise ValueError("public")
lan_ok, phone._lan = phone._lan, away
try: st = req("/now", key=A)[0]
except OSError: st = 403
check("on another network it closes at once", st == 403 and S.closed.is_set() and not phone.state()["ready"], st)
phone._lan, phone._signature = lan_ok, sig
end = time.time() + 15
while not phone.state()["ready"] and time.time() < end: time.sleep(.1)
if not phone.state()["ready"]:
    raise RuntimeError("phone did not reopen after returning to the private network")
S = phone._server; IP, PORT = S.server_address
check("back home it opens by itself, and the phone is still known", phone.state()["ready"] and req("/now", key=A)[0] == 200)
check("with the same certificate, so no new warning", (store.DB.parent / "phone-key.bin").read_bytes() == kept)
req("/leave", key=A)
check("a phone can forget the PC", not phone.phones() and req("/now", key=A)[0] == 401)
t = time.time(); phone.switch(False)
try: socket.create_connection((IP, PORT), 1).close(); shut = False
except OSError: shut = True
check("turning it off closes it", shut and not phone.state()["on"] and time.time() - t < 5)

# the code's squares, against known corners and size
m = qr.squares("https://192.168.1.20:47653/#12345678")
check("a code is 29 by 29 with its three corners", len(m) == 29 and all(len(r) == 29 for r in m) and all(m[r][c] and m[r + 6][c + 6] and not m[r + 1][c + 1] for r, c in ((0, 0), (0, 22), (22, 0))))
sys.exit(bool(fails))
