"""Proxies with stand-ins: a pretend Windows setting, and an HTTP and a SOCKS5 proxy on 127.0.0.1. Windows' real setting is
never read or changed, and nothing leaves this PC."""
import base64, http.server, json, os, socket, socketserver, subprocess, sys, threading, time
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import fetch, filedl, store
import proxies as px

ok = bad = 0


def check(name, good, info=""):
    global ok, bad
    ok, bad = ok + bool(good), bad + (not good)
    print("PASS" if good else "FAIL", name, "" if good else info, flush=True)


class Pretend:
    def __init__(self):
        self.now, self.line, self.fail = {"flags": 9, "server": "", "bypass": "", "auto": ""}, False, False

    def read(self):
        return dict(self.now)

    def write(self, new):
        if self.fail:
            raise OSError("no")
        self.now = dict(new)

    def at_sign_in(self, on):
        self.line = on


win = px.WIN = Pretend()
first = win.read()


# ---------- a site, and two proxies that note what they were asked ----------
class Site(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        asked.append((self.path, dict(self.headers)))
        body = b"fl=1\nip=203.0.113.9\nloc=GB\n" if "trace" in self.path else b"x" * 300000
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body[::-1])


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def handle_error(self, *a):
        pass


asked, seen = [], []
site = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
SITE = site.server_address[1]


def join(a, b):
    def one(x, y):
        try:
            while d := x.recv(65536):
                y.sendall(d)
            y.shutdown(socket.SHUT_WR)
        except OSError:
            pass
    t = threading.Thread(target=one, args=(a, b), daemon=True)
    t.start()
    one(b, a)
    t.join()


def to_site():  # every name leads to the stand-in site, so a name that reached the proxy was never looked up here
    return socket.create_connection(("127.0.0.1", SITE))


class HttpProxy(socketserver.BaseRequestHandler):
    def handle(self):
        raw = b""
        while b"\r\n\r\n" not in raw:
            d = self.request.recv(4096)
            if not d:
                return
            raw += d
        head, rest = raw.split(b"\r\n\r\n", 1)
        lines = head.decode().split("\r\n")
        seen.append(("http", lines[0], lines[1:]))
        want = "Proxy-Authorization: Basic " + base64.b64encode(b"ann:s3cret").decode()
        if want not in lines:
            return self.request.sendall(b"HTTP/1.1 407 Sign in\r\nProxy-Authenticate: Basic\r\nContent-Length: 0\r\n\r\n")
        method, target, _ = lines[0].split()
        if "nowhere" in target:
            return self.request.sendall(b"HTTP/1.1 502 No\r\n\r\n")
        with to_site() as up:
            if method == "CONNECT":
                self.request.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
            else:
                path = "/" + target.split("/", 3)[3]
                keep = [x for x in lines[1:] if not x.lower().startswith("proxy-")]
                up.sendall("\r\n".join([f"{method} {path} HTTP/1.1", *keep, "", ""]).encode() + rest)
            join(self.request, up)


class SocksProxy(socketserver.BaseRequestHandler):
    def take(self, n):
        out = b""
        while len(out) < n:
            d = self.request.recv(n - len(out))
            if not d:
                raise OSError
            out += d
        return out

    def handle(self):
        ways = self.take(self.take(2)[1])
        self.request.sendall(b"\x05\x02" if 2 in ways else b"\x05\xff")
        if 2 not in ways:
            return
        user = self.take(self.take(2)[1])
        word = self.take(self.take(1)[0])
        good = (user, word) == (b"ann", b"s3cret")
        self.request.sendall(b"\x01" + (b"\0" if good else b"\x01"))
        if not good:
            return
        kind = self.take(4)[3]
        host = self.take(4 if kind == 1 else 16) if kind != 3 else self.take(self.take(1)[0])
        port = int.from_bytes(self.take(2), "big")
        seen.append(("socks5", kind, host, port))
        if b"nowhere" in host:
            return self.request.sendall(b"\x05\x04\x00\x01" + b"\0" * 6)
        self.request.sendall(b"\x05\x00\x00\x01" + b"\0" * 6)
        with to_site() as up:
            join(self.request, up)


servers = [site, Server(("127.0.0.1", 0), HttpProxy), Server(("127.0.0.1", 0), SocksProxy)]
for s in servers:
    threading.Thread(target=s.serve_forever, daemon=True).start()
HTTP, SOCKS = servers[1].server_address[1], servers[2].server_address[1]
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    DEAD = s.getsockname()[1]


def raw(data, port=None):
    with socket.create_connection(("127.0.0.1", port or px._relay.port), 10) as c:
        c.settimeout(10)
        c.sendall(data)
        out = b""
        while d := c.recv(65536):
            out += d
        return out


def get(url):
    host = url.split("/")[2]
    return raw(f"GET {url} HTTP/1.1\r\nHost: {host}\r\nProxy-Connection: keep-alive\r\nConnection: keep-alive\r\n\r\n".encode())


def main():
    # ---------- adding ----------
    r = px.read_address
    check("host and port", r("Proxy.Example.com:8080") == {"host": "proxy.example.com", "port": 8080})
    check("four parts", r("1.2.3.4:80:ann:s3:cret") == {"host": "1.2.3.4", "port": 80, "user": "ann", "word": "s3:cret"})
    check("a whole link", r("socks5h://ann:p%40ss@[2001:db8::1]:1080") == {"kind": "socks5", "host": "2001:db8::1", "port": 1080, "user": "ann", "word": "p@ss"})
    refused = 0
    for x in ("", "host", "host:", "host:0", "host:70000", "https://a.b:443", "socks4://a.b:1080", "a b:80", "a/b:80", "-a.b:80", "http://a.b", "a.b:80\r\nX: y", None):
        try:
            r(x)
            print("took", repr(x))
        except px.Problem:
            refused += 1
    check("wrong addresses are refused", refused == 13)
    a = px.save("London", "http", f"127.0.0.1:{HTTP}", "ann", "s3cret")["id"]
    b = px.save("Madrid", "http", f"socks5://ann:s3cret@127.0.0.1:{SOCKS}")["id"]
    d = px.save("", "http", f"127.0.0.1:{DEAD}")["id"]
    rows = px.state()["proxies"]
    check("three, with the kind taken from the link", [p["kind"] for p in rows] == ["http", "socks5", "http"] and rows[2]["name"] == "127.0.0.1")
    check("no password on the page or in the file", "s3cret" not in json.dumps(px.state()) and "s3cret" not in json.dumps(store.get("proxies"))
          and base64.b64encode(b"s3cret").decode() not in json.dumps(store.get("proxies")))
    check("a wrong kind or name", all("error" in px.save("x", *v) for v in (("ftp", "a.b:1"), ("http", "a.b:1", "a:b"), ("http", "a.b:1", "x" * 300))))
    check("nothing has touched Windows", win.now == first and not px._relay.port and px.env() == {})

    # ---------- the test button ----------
    from unittest.mock import patch

    async def late(p):
        px.save("New", "http", f"127.0.0.1:{HTTP}", "ann", None, a)
        return {"ok": True, "ip": "old"}

    with patch.object(px, "_look", late):
        px._trouble[a] = ("old", time.monotonic())
        check("an old test cannot certify an edited proxy", not px.test(a)["ok"] and not px.state()["proxies"][0]["said"])
        check("no warning from the old address", not px.state()["proxies"][0]["stuck"])
    px.save("London", "http", f"127.0.0.1:{HTTP}", "ann", None, a)

    px.WHERE = ("where.example", 80, "/cdn-cgi/trace")
    for i, how in ((a, "HTTP"), (b, "SOCKS5")):
        t = px.test(i)
        check(f"{how}: the address sites see", t["ok"] and t["ip"] == "203.0.113.9" and t["land"] == "GB" and t["ms"] >= 0, t)
    check("the name was looked up by the proxy", ("socks5", 3, b"where.example", 80) in seen and any(x[1].startswith("CONNECT where.example:80") for x in seen))
    check("a proxy that isn't there", px.test(d)["why"] == px.SILENT)
    w = px.save("Wrong", "http", f"127.0.0.1:{HTTP}", "ann", "no")["id"]
    v = px.save("Wrong", "socks5", f"127.0.0.1:{SOCKS}", "ann", "no")["id"]
    check("a wrong password, both kinds", px.test(w)["why"] == px.test(v)["why"] == px.SIGN_IN)
    m = px.save("Mixed", "http", f"127.0.0.1:{SOCKS}")["id"]
    px.save("Mixed", "socks5", f"127.0.0.1:{HTTP}", i=m)
    check("the wrong kind says so", px.test(m)["why"] == px.NOT_SOCKS, px.test(m))
    px.WHERE = ("nowhere.example", 80, "/")
    check("a site it can't reach", px.test(a)["why"] == px.test(b)["why"] == px.ELSEWHERE)
    for i in (w, v, m):
        px.remove(i)

    # ---------- Windows' apps ----------
    check("on", px.choose("apps", a) == "" and win.now["server"] == f"127.0.0.1:{px._relay.port}" and win.now["flags"] == 3 and win.line and not px.state()["lost"])
    with patch.object(px._relay.thread, "is_alive", return_value=False):
        check("a dead relay is lost", px.state()["lost"])
    px.choose("apps", "")
    check("no listener when direct", not px._relay.port and not px._relay.thread)
    px.choose("apps", a)
    check("home stays direct", all(x in win.now["bypass"].split(";") for x in ("<local>", "127.*", "192.168.*", "172.31.*", "10.*")))
    asked.clear()
    out = get("http://news.example/a?b=1")
    head = out.split(b"\r\n\r\n")[0].lower()
    check("a plain page", out.startswith(b"HTTP/1.1 200") and len(out.split(b"\r\n\r\n", 1)[1]) == 300000 and head.count(b"connection: close") == 1, head)
    check("the site isn't told of the proxy", asked[-1][0] == "/a?b=1" and not any(k.lower().startswith("proxy") for k in asked[-1][1]))
    out = raw(b"POST http://news.example/form HTTP/1.1\r\nHost: news.example\r\nContent-Length: 5\r\n\r\nabcde")
    check("a form", out.endswith(b"edcba"), out[-200:])
    with socket.create_connection(("127.0.0.1", px._relay.port), 10) as c:
        c.settimeout(10)
        c.sendall(b"CONNECT safe.example:443 HTTP/1.1\r\nHost: safe.example:443\r\n\r\n")
        said = c.recv(4096)
        c.sendall(b"GET /t HTTP/1.1\r\nHost: safe.example\r\n\r\n")
        check("a tunnel, both ways", said == b"HTTP/1.1 200 Connection established\r\n\r\n" and c.recv(15) == b"HTTP/1.1 200 OK")
        px.choose("apps", b)
        c.settimeout(5)
        try:
            while c.recv(65536):
                pass
            gone = True
        except ConnectionError:
            gone = True
        except TimeoutError:
            gone = False
        check("a change ends what was open", gone)
    n = len(seen)
    out = get("http://news.example/s")
    check("a plain page through SOCKS5", out.startswith(b"HTTP/1.1 200") and seen[n][:3] == ("socks5", 3, b"news.example"), out[:100])
    bads = [raw(x) for x in (b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n", b"GET ftp://a.b/ HTTP/1.1\r\n\r\n", b"CONNECT a.b HTTP/1.1\r\n\r\n",
                             b"hello\r\n\r\n", b"GET http://[/ HTTP/1.1\r\n\r\n", b"CONNECT a.b:99999 HTTP/1.1\r\n\r\n")]
    check("anything else gets nothing", all(x.startswith(b"HTTP/1.1 400") for x in bads), [x[:30] for x in bads])
    n = len(asked)
    px.choose("apps", d)
    check("a dead proxy never goes direct", get("http://news.example/x").startswith(b"HTTP/1.1 502") and len(asked) == n
          and px.state()["proxies"][2]["stuck"] == px.SILENT)

    # ---------- downloads ----------
    direct = f"http://127.0.0.1:{SITE}/file.bin"
    check("downloads stay direct when only apps go through", px.env()["NO_PROXY"] == "*")

    def child(url):
        code = "import sys; sys.path.insert(0, sys.argv[1]); import filedl\nwith filedl._open(sys.argv[2]) as r: print(r.status, len(r.read()))"
        p = subprocess.run([sys.executable, "-B", "-c", code, sys.argv[1], url], capture_output=True, text=True, timeout=60, env={**os.environ, **px.env()})
        return p.stdout.strip() or p.stderr[-300:]
    check("a direct download", child(direct) == "200 300000", child(direct))
    px.choose("downloads", b)
    n = len(seen)
    got = child("http://files.example/file.bin")
    check("a download through its own proxy", got == "200 300000" and seen[n][:3] == ("socks5", 3, b"files.example"), got)
    px.choose("downloads", d)
    n = len(asked)
    check("and never direct when it is dead", "502" in child("http://files.example/file.bin") and len(asked) == n)
    key = px._relay.key
    fake = base64.b64encode(f"{a}:wrong".encode()).decode()
    n = len(seen)
    raw(f"GET http://x.example/ HTTP/1.1\r\nProxy-Authorization: Basic {fake}\r\n\r\n".encode())
    check("only Lanes' downloads can pick a proxy by name", len(seen) == n and key not in json.dumps(px.state()))
    try:
        import yt_dlp
    except ImportError:
        try:
            sys.path.insert(0, str(fetch.library()))
            import yt_dlp
        except Exception:
            yt_dlp = None
    if yt_dlp:
        px.choose("downloads", a)
        old = {k: os.environ.get(k) for k in px.env()}
        os.environ.update(px.env())
        try:
            with yt_dlp.YoutubeDL({"quiet": True}) as y:
                n = len(seen)
                size = len(y.urlopen("http://video.example/v").read())
                check("yt-dlp goes the same way", size == 300000 and "http://video.example/v" in seen[n][1], seen[n:])
            os.environ.update({"HTTP_PROXY": "", "HTTPS_PROXY": "", "ALL_PROXY": "", "NO_PROXY": "*"})
            with yt_dlp.YoutubeDL({"quiet": True}) as y:
                check("yt-dlp direct", len(y.urlopen(direct).read()) == 300000 and not y.proxies.get("http"))
        finally:
            for k, x in old.items():
                os.environ.pop(k, None) if x is None else os.environ.__setitem__(k, x)

    # ---------- torrents ----------
    check("torrents need SOCKS5", "SOCKS5" in px.choose("torrents", a) and px.for_torrents() is None)
    told = []
    px.changed[:] = [lambda: told.append(1)]
    px.choose("torrents", b)
    check("the engine's road", px.for_torrents() == {"host": "127.0.0.1", "port": SOCKS, "user": "ann", "word": "s3cret"} and told)
    check("its kind can't change under it", "error" in px.save("Madrid", "http", f"127.0.0.1:{SOCKS}", "ann", None, b))
    px.save("Madrid 2", "socks5", f"127.0.0.1:{SOCKS}", "ann", None, b)
    check("a new name keeps the password", px.for_torrents()["word"] == "s3cret" and px.state()["proxies"][1]["name"] == "Madrid 2")
    px.save("Madrid 2", "socks5", f"127.0.0.1:{SOCKS}", "bob", None, b)
    check("a new sign-in name doesn't", px.for_torrents()["word"] == "")
    store.put("proxies", [{**p, "secret": base64.b64encode(b"junk").decode()} if p["id"] == b else p for p in store.get("proxies")])
    try:
        px.for_torrents()
        check("a password from another PC", False)
    except px.Problem as e:
        check("a password from another PC", str(e) == px.LOCKED and px.test(b)["why"] == px.LOCKED)

    # ---------- putting Windows' setting back ----------
    px.choose("apps", a)
    win.now = {"flags": 3, "server": "other:1", "bypass": "", "auto": ""}
    check("another program changed it: said, not fought", px.state()["lost"])
    px.choose("downloads", "")
    check("other choices don't take it back", win.now["server"] == "other:1")
    px.stop()
    check("and closing leaves it alone", win.now["server"] == "other:1" and not store.get("proxy_undo"))
    win.now = dict(first)
    px.start()
    check("opening Lanes uses the choice again", px._ours() and store.get("proxy_undo")["was"] == first)
    px.recover()
    check("the crash watcher waits while Lanes is open", px._ours())
    note = store.get("proxy_undo")
    store.put("proxy_undo", {**note, "born": 1})
    px.recover()
    check("after a crash it is put back", win.now == first and not win.line and not store.get("proxy_undo"))
    px.choose("apps", a)
    px._relay.stop()  # as after a power cut: the setting is still there, the relay isn't
    px.start()
    check("a start after a power cut keeps the first setting", px._ours() and store.get("proxy_undo")["was"] == first)
    get("http://news.example/again")
    px.stop()
    check("closing puts it back", win.now == first and not win.line and px._relay.port == 0)
    px.start()
    check("removing a proxy goes back to direct", px.remove(a) == "" and win.now == first and px.state()["use"]["apps"] == "")
    c = px.save("London", "http", f"127.0.0.1:{HTTP}", "ann", "s3cret")["id"]
    win.fail = True
    check("Windows says no: nothing is saved", "Windows" in px.choose("apps", c) and px.state()["use"]["apps"] == "")
    win.fail = False
    win.now = {"flags": 5, "server": "", "bypass": "", "auto": "http://work.example/proxy.pac"}
    check("a setting of someone else's is mentioned", px.state()["other"])
    px.choose("apps", c)
    px.choose("apps", "")
    check("and comes back whole", win.now["auto"] == "http://work.example/proxy.pac" and win.now["flags"] == 5)
    keep = store.backup(Path(sys.argv[2]) / "copy.db") if Path(sys.argv[2]).mkdir(parents=True, exist_ok=True) is None else ""
    px.remove(c)
    store.restore(keep)
    check("a backup file can't bring a proxy in", c not in [p["id"] for p in px.state()["proxies"]])
    for x in list(px.state()["proxies"]):
        px.remove(x["id"])
    while "id" in px.save("x", "http", "a.b:1"):
        pass
    check("a sensible most", len(px.state()["proxies"]) == px.MOST)


try:
    main()
finally:
    px.stop()
    for s in servers:
        s.shutdown()
print(f"{ok}/{ok + bad} passed")
sys.exit(bad > 0)
