"""Lanes on the phones in your home. Importing this opens nothing, and it stays off until the user turns it on.

A phone opens a page in its own browser, over HTTPS, from this PC. Files go straight across the home network, both ways.

What keeps it safe:
- It listens on one address only, on a network Windows calls private, and only answers devices on that same network.
- A phone joins with a code that is shown on the PC, works once and runs out, and then only after a yes on the PC.
- Each phone has its own key. Lanes keeps only the key's fingerprint. Remove the phone and the key is worthless.
- Every request names one of the actions below. There is no way to list folders, run anything or change Windows.
- A file from a phone needs a yes on the PC, unless that phone may send without asking. It never replaces a file, and it
  carries Windows' mark for files from elsewhere. A phone can only fetch what the user picked for it.
- Exact Host and Origin, no cookies, no keys in addresses, limits on size, time and number, no request log.
What it can't promise: someone already inside the home network and able to pose as this PC while a phone is being added.
"""
import base64, ctypes, hashlib, hmac, http, ipaddress, json, os, re, secrets, shutil, socket, socketserver, ssl
import tempfile, threading, time, winreg
from collections import deque
from ctypes import wintypes
from pathlib import Path
from urllib.parse import quote, urlsplit

import filedl, lanes, presentation, qr, store

PORT, CLIENTS = 47653, 24
HEAD, BODY, FILES, ROOM = 12288, 256 << 10, 500, 1 << 30  # ROOM: what a drive must keep free
IDLE, READ, ASK, STALL, CODE = 5, 15, 60, 40, 300
RIGHTS = ("state", "mode", "sound", "downloads", "files")  # files: may send without asking
NEEDS = {"slides": None, "now": None, "offer": None, "put": None, "ticket": None, "stop": None, "leave": None,
         "mode": "mode", "play": "sound", "pause": "sound", "volume": "sound", "add": "downloads", "hold": "downloads", "resume": "downloads"}
PRIVATE = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
PAGE = Path(__file__).resolve().parent / "web" / "onphone.html"
LOCK = threading.RLock()
_server, _why, _quit = None, "", threading.Event()
LIVE = {}  # files on their way now: row -> [bytes so far, connection]


# ---------- the network ----------
def _networks():
    import system_tools
    return system_tools.ps(r"""
$profiles = @(Get-NetConnectionProfile)
$rows = @(Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred -Type Unicast | ForEach-Object {
    $ip = $_
    $p = @($profiles | Where-Object { $_.InterfaceIndex -eq $ip.InterfaceIndex })
    $kind = if ($p.Count -eq 1) { [string]$p[0].NetworkCategory } else { 'Unknown' }
    [pscustomobject]@{ip=$ip.IPAddress; bits=$ip.PrefixLength; category=$kind}
})
ConvertTo-Json -InputObject $rows -Compress
""", timeout=20)


def _private(ip):
    return any(ip in block for block in PRIVATE)


def _outward():
    """The address this PC uses to reach others. Nothing is sent: a datagram socket only picks its way."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
    except OSError:
        return ""


def _lan():
    """The one home network to listen on, or ValueError with what to do."""
    rows = [r for r in _networks() if _private(ipaddress.IPv4Address(r["ip"]))]
    good = [r for r in rows if r["category"] == "Private" and sum(x["ip"] == r["ip"] for x in rows) == 1]
    if len(good) > 1:
        good = [r for r in good if r["ip"] == _outward()]
    if good:
        return ipaddress.IPv4Interface((good[0]["ip"], good[0]["bits"]))
    raise ValueError("public" if any(r["category"] == "Public" for r in rows) else "none")


def _signature():
    """Changes when an address does, or when Windows joins another network or changes what it calls one. Cheap to read."""
    import psutil
    out = [(n, a.address, a.netmask) for n, l in psutil.net_if_addrs().items() for a in l if a.family == socket.AF_INET]
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\NetworkList\Profiles", 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as top:
            for i in range(winreg.QueryInfoKey(top)[0]):
                name = winreg.EnumKey(top, i)
                with winreg.OpenKey(top, name) as k:
                    out.append((name, winreg.QueryValueEx(k, "Category")[0], winreg.QueryValueEx(k, "DateLastConnected")[0]))
    except OSError:
        pass
    return sorted(map(str, out))


# ---------- the certificate: made on this PC, kept for a year so a phone warns only once ----------
def _certificate(address):
    import system_tools
    return system_tools.ps(r"""
$p = [Security.Cryptography.CngKeyCreationParameters]::new()
$p.ExportPolicy = [Security.Cryptography.CngExportPolicies]::AllowPlaintextExport
$p.Parameters.Add([Security.Cryptography.CngProperty]::new("Length", [BitConverter]::GetBytes(2048), [Security.Cryptography.CngPropertyOptions]::None))
$k = [Security.Cryptography.CngKey]::Create([Security.Cryptography.CngAlgorithm]::Rsa, [NullString]::Value, $p)
$rsa = [Security.Cryptography.RSACng]::new($k)
$r = [Security.Cryptography.X509Certificates.CertificateRequest]::new('CN=Lanes on this PC', $rsa,
    [Security.Cryptography.HashAlgorithmName]::SHA256, [Security.Cryptography.RSASignaturePadding]::Pkcs1)
$san = [Security.Cryptography.X509Certificates.SubjectAlternativeNameBuilder]::new()
$san.AddIpAddress([Net.IPAddress]::Parse($env:LANES_PHONE_IP))
$r.CertificateExtensions.Add($san.Build())
$use = [Security.Cryptography.OidCollection]::new()
[void]$use.Add([Security.Cryptography.Oid]::new('1.3.6.1.5.5.7.3.1'))
$r.CertificateExtensions.Add([Security.Cryptography.X509Certificates.X509EnhancedKeyUsageExtension]::new($use, $false))
$now = [DateTimeOffset]::UtcNow
$c = $r.CreateSelfSigned($now.AddDays(-1), $now.AddDays(365))
$options = [Base64FormattingOptions]::InsertLineBreaks
$bytes = $k.Export([Security.Cryptography.CngKeyBlobFormat]::Pkcs8PrivateBlob)
[pscustomobject]@{cert=[Convert]::ToBase64String($c.RawData,$options); key=[Convert]::ToBase64String($bytes,$options)} |
    ConvertTo-Json -Compress
""", env={**os.environ, "LANES_PHONE_IP": address})


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def _seal(raw, back=False):
    """Windows' own lock for a user's secrets: only this Windows account on this PC can open it."""
    keep = ctypes.create_string_buffer(raw, len(raw))
    a, b = _Blob(len(raw), ctypes.cast(keep, ctypes.c_void_p).value), _Blob()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    if not (crypt.CryptUnprotectData if back else crypt.CryptProtectData)(ctypes.byref(a), None, None, None, None, 1, ctypes.byref(b)):
        raise OSError("Windows could not lock the phone page's key.")
    try:
        return ctypes.string_at(b.data, b.size)
    finally:
        free = ctypes.WinDLL("kernel32").LocalFree
        free.argtypes = [ctypes.c_void_p]
        free(b.data)


def _tls(address):
    home, kept = store.DB.parent, store.DB.parent / "phone-key.bin"
    pair = None
    try:
        got = json.loads(_seal(kept.read_bytes(), True))
        if got["ip"] == address and got["until"] > time.time() + 14 * 86400:
            pair = got
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if not pair:
        pair = {**_certificate(address), "ip": address, "until": time.time() + 365 * 86400}
        home.mkdir(parents=True, exist_ok=True)
        kept.write_bytes(_seal(json.dumps(pair).encode()))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    with tempfile.TemporaryDirectory(dir=home) as folder:  # Python only takes a key from a file: it exists for a moment
        f = Path(folder) / "tls.pem"
        f.write_text(f"-----BEGIN CERTIFICATE-----\n{pair['cert']}\n-----END CERTIFICATE-----\n-----BEGIN PRIVATE KEY-----\n{pair['key']}\n-----END PRIVATE KEY-----\n", encoding="ascii", newline="\n")
        ctx.load_cert_chain(f)
    return ctx


# ---------- phones and the list of files ----------
def _table(con):
    # Apart from the settings, so bringing back a backup can't let a phone in.
    con.execute("CREATE TABLE IF NOT EXISTS phones (id TEXT PRIMARY KEY, name TEXT, digest TEXT UNIQUE, rights TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS phone_files (id TEXT PRIMARY KEY, phone TEXT, way TEXT, name TEXT, size INTEGER, path TEXT, at REAL, state TEXT, identity TEXT)")
    if not any(r[1] == "identity" for r in con.execute("PRAGMA table_info(phone_files)")):
        import sqlite3
        try:
            con.execute("ALTER TABLE phone_files ADD COLUMN identity TEXT")
        except sqlite3.OperationalError:
            if not any(r[1] == "identity" for r in con.execute("PRAGMA table_info(phone_files)")):
                raise


def moving():
    """Include outbound transfers as well as incoming ones."""
    return bool(_sql("SELECT 1 FROM phone_files WHERE state='moving' LIMIT 1"))


def _sql(text, *args):
    with store._db() as con:
        _table(con)
        cur = con.execute(text, args)
        return cur.fetchall() if cur.description else cur.rowcount


def phones():
    """The phones that were let in. Never a key or its fingerprint."""
    return [{"id": i, "name": n, "rights": json.loads(r)} for i, n, r in _sql("SELECT id,name,rights FROM phones ORDER BY rowid")]


def _label(name):
    return isinstance(name, str) and 1 <= len(name) <= 40 and name == name.strip() and all(c.isalnum() or c in " -_().'’+" for c in name)


def _rights(rights):
    if not isinstance(rights, (tuple, list)) or not all(r in RIGHTS for r in rights):
        raise ValueError("Choose what this phone can do.")
    return [r for r in RIGHTS if r in rights]


def rename(i, name):
    name = str(name).strip()
    return bool(_label(name) and _sql("UPDATE phones SET name=? WHERE id=?", name, str(i)))


def allow(i, rights):
    if _server:
        _server.remote.stop(str(i))
    return bool(_sql("UPDATE phones SET rights=? WHERE id=?", json.dumps(_rights(rights)), str(i)))


def remove(i):
    """Its key stops working at once, and anything on its way stops."""
    if _server:
        _server.remote.stop(str(i))
    done = bool(_sql("DELETE FROM phones WHERE id=?", str(i)))
    if _server:
        _server.forget(str(i))
    for (row,) in _sql("SELECT id FROM phone_files WHERE phone=?", str(i)):
        halt(row)
    _sql("DELETE FROM phone_files WHERE phone=?", str(i))
    return done


def _row(i):
    keys = ("id", "phone", "way", "name", "size", "path", "at", "state", "identity")
    got = _sql("SELECT id,phone,way,name,size,path,at,state,identity FROM phone_files WHERE id=?", str(i))
    return dict(zip(keys, got[0])) if got else None


def files(way, n=30, phone=None):
    """The newest files sent ("out") or received ("in"), without where they are."""
    keys = ("id", "phone", "name", "size", "at", "state")
    rows = _sql("SELECT id,phone,name,size,at,state FROM phone_files WHERE way=? "
                "AND (? IS NULL OR (phone=? AND state IN ('waiting','moving'))) ORDER BY at DESC, rowid DESC LIMIT ?",
                way, phone, phone, n)
    out = [dict(zip(keys, r)) for r in rows]
    for r in out:
        if r["id"] in LIVE:
            r["done"] = LIVE[r["id"]][0]
    return out


def _identity(info):
    return json.dumps([info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns])


def send(i, paths):
    """Put files out for one phone. "" or why not. Nothing leaves until somebody presses Save on that phone."""
    if i not in [p["id"] for p in phones()]:
        return "Add a phone first."
    good = [Path(p) for p in list(paths)[:FILES] if isinstance(p, str)]
    if any(p.is_dir() for p in good):
        return "Lanes sends files, not folders. Zip the folder first, in Files."
    good = [p for p in good if p.is_file()]
    if not good:
        return "That file isn't there any more."
    now = time.time()
    with store._db() as con:
        _table(con)
        for path in good:
            dest = path.resolve(strict=True)
            info = dest.stat()
            con.execute("INSERT INTO phone_files VALUES (?,?,'out',?,?,?,?,'waiting',?)",
                        (secrets.token_hex(8), i, path.name, info.st_size, str(dest), now, _identity(info)))
        con.execute("DELETE FROM phone_files WHERE state NOT IN ('waiting','moving') AND id NOT IN (SELECT id FROM phone_files ORDER BY at DESC LIMIT 200)")
    return ""


def halt(i):
    """Stop one file, or take it back before the phone has saved it."""
    live = LIVE.get(str(i))
    if live and live[1]:
        _close(live[1])
    return bool(_sql("UPDATE phone_files SET state='stopped' WHERE id=? AND state IN ('waiting','moving')", str(i)) or live)


def where(i):
    r = _row(i)
    return r["path"] if r and r["path"] and os.path.isfile(r["path"]) else ""


def clear():
    _sql("DELETE FROM phone_files WHERE state NOT IN ('waiting','moving')")


# ---------- what a phone can ask for ----------
class _Refused(Exception):
    pass


def _require(ok, status=400):
    if not ok:
        raise _Refused(status)


def _digest(key):
    return hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()


def _modes():
    # The others need Windows' administrator rights, which a phone never gets.
    return [n for n, p in lanes.profiles().items() if not any(p.get(k) for k in ("pause_updates", "limit_net", "purge_standby", "measure", "auto_games", "rawaccel"))]


def _addresses(host):
    return [r[4][0] for r in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]


def _public_link(url):
    """A web address out on the internet, never one inside the home."""
    if not isinstance(url, str) or not 1 <= len(url) <= 2000 or not url.isascii() or "\\" in url or re.search(r"[\s\x00-\x1f\x7f]", url):
        return False
    parts = urlsplit(url)
    host = parts.hostname or ""
    if (parts.scheme != "https" or parts.username is not None or parts.port not in (None, 443)
            or not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,63}", host) or host.endswith((".local", ".lan", ".internal", ".localhost", ".home", ".arpa"))):
        return False
    try:
        import fetch
        with fetch.checking():
            if fetch.proxied():  # phone links need a local public-address check
                return False
            ips = [ipaddress.ip_address(ip) for ip in _addresses(host)]
    except OSError:
        return False
    return bool(ips) and all(ip.is_global and not ip.is_multicast for ip in ips)


def _title(j):
    t = str(j.get("title") or "")
    return t[:120] if t and t != j.get("url") and "://" not in t else "Download"  # a link can be private


class _Watch:
    """What is playing and how loud, read at most every two seconds however many phones ask."""
    def __init__(self):
        self.at, self.value, self.lock = 0, {}, threading.Lock()

    def read(self, api):
        with self.lock:
            if time.monotonic() - self.at > 2:
                out = {"volume": None, "title": "", "artist": "", "can": ""}
                try:
                    out["volume"] = api.home_controls().get("volume")
                    p = api.playback()
                    out.update(title=str(p.get("title") or "")[:120], artist=str(p.get("artist") or "")[:120], can=next((a for a in p.get("actions", []) if a in ("play", "pause")), "")) if p.get("available") else 0
                except Exception:
                    pass
                self.value, self.at = out, time.monotonic()
            return dict(self.value)


def _close(sock):
    try:
        socket.socket.shutdown(sock, socket.SHUT_RDWR)
    except OSError:
        pass


class _Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    block_on_close = False
    # A scheduler pause must not strand part of one supported burst in TCP
    # connect. The separate admission check still caps active TLS clients.
    request_queue_size = CLIENTS

    def __init__(self, net, port, context, api, in_game, show, folder):
        self.net, self.api, self.in_game, self.show, self.folder, self.context = net, api, in_game, show, folder, context
        self.lock, self.closed = threading.RLock(), threading.Event()
        self.checking, self.known = threading.Lock(), _signature()
        self.clients, self.tickets, self.failures = set(), {}, deque(maxlen=256)
        self.remote = presentation.Remote(lambda: not self.closed.is_set() and not self.in_game())
        self.receiving = {}
        self.pending, self.pin, self.quiet, self.seen, self.watch = None, None, {}, {}, _Watch()
        page = PAGE.read_bytes().replace(b"\r\n", b"\n")
        hashes = {t: " ".join("'sha256-" + base64.b64encode(hashlib.sha256(x).digest()).decode() + "'" for x in re.findall(rb"<" + t.encode() + rb">(.*?)</" + t.encode() + rb">", page, re.S)) for t in ("script", "style")}
        self.page = page
        self.policy = f"default-src 'none'; script-src {hashes['script']}; style-src {hashes['style']}; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'"
        super().__init__((str(net.ip), port), _Request)
        ip, port = self.server_address
        self.host = f"{ip}:{port}"
        self.origin = "https://" + self.host

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def near(self, address):
        peer = ipaddress.IPv4Address(address)
        return _private(peer) and peer in self.net.network

    def guard(self):
        """Still the same private network? Windows is asked again only when something about the network changed."""
        with self.checking:
            _require(not self.closed.is_set(), 403)
            now = _signature()
            if now != self.known:
                try:
                    same = _lan() == self.net
                except Exception:
                    same = False
                if not same:
                    self.stop()
                self.known = now
            _require(not self.closed.is_set(), 403)

    def process_request(self, request, address):
        with self.lock:
            if self.closed.is_set() or len(self.clients) >= CLIENTS or not self.near(address[0]):
                request.close()
                return
            request.settimeout(IDLE)
            tls = self.context.wrap_socket(request, server_side=True, do_handshake_on_connect=False)  # the greeting happens on its own thread
            self.clients.add(tls)
        super().process_request(tls, address)

    def shutdown_request(self, request):
        with self.lock:
            self.clients.discard(request)
        super().shutdown_request(request)

    def handle_error(self, request, client_address):
        pass  # an error's text may hold a key

    def stop(self):
        with self.lock:
            if self.closed.is_set():
                return
            self.closed.set()
            self.remote.stop()
            self.pin = None
            self.tickets.clear()
            if self.pending:
                self.pending["event"].set()
            for sock in self.clients:
                _close(sock)
        self.shutdown()
        self.server_close()

    def forget(self, i):
        with self.lock:
            self.tickets = {k: t for k, t in self.tickets.items() if t["phone"] != i}
            self.remote.stop(i)
            self.seen.pop(i, None)

    # joining
    def code(self):
        """One code: works once, for five minutes and five tries."""
        with self.lock:
            code = f"{secrets.randbelow(10**8):08d}"
            self.pin = [_digest(code), time.monotonic() + CODE, 5]
        return {"code": code, "address": self.origin, "qr": qr.path(f"{self.origin}/#{code}"), "seconds": CODE}

    def answer(self, i, choice):
        with self.lock:
            q = self.pending
            if not q or q["id"] != i or q["event"].is_set() or time.monotonic() >= q["until"]:
                return False
            q["choice"] = choice
            q["event"].set()
            return True

    def ask(self, kind, who, **details):
        """A question on the PC. Waits for its answer; no answer is a no."""
        with self.lock:
            _require(not self.closed.is_set() and not self.in_game(), 403)
            _require(not self.pending, 409)
            _require(time.monotonic() >= self.quiet.get(who, 0), 429)
            q = self.pending = {"id": secrets.token_hex(16), "until": time.monotonic() + ASK, "event": threading.Event(), "choice": False, "said": {"kind": kind, **details}}
        try:
            self.show()
            q["event"].wait(max(0, q["until"] - time.monotonic()))
            self.guard()
            return q["choice"] if not self.in_game() else False
        finally:
            with self.lock:
                if q["choice"] is False:
                    self.quiet[who] = time.monotonic() + 10
                self.pending = None

    def pair(self, peer, data):
        _require(data.keys() == {"name", "code"} and _label(data["name"]))
        code = data["code"]
        with self.lock:
            _require(self.pin and self.pin[1] > time.monotonic(), 403)
            _require(self.pin[2] > 0, 429)
            self.pin[2] -= 1
            _require(isinstance(code, str) and re.fullmatch("[0-9]{8}", code) and hmac.compare_digest(self.pin[0], _digest(code)), 403)
            self.pin = None  # spent before the question, even if the answer is no
        choice = self.ask("pair", peer, name=data["name"], address=peer)
        _require(isinstance(choice, (list, tuple)), 403)
        rights, i, key = _rights(choice), secrets.token_hex(12), secrets.token_hex(32)
        _require(not self.closed.is_set(), 403)
        _sql("INSERT INTO phones VALUES (?,?,?,?)", i, data["name"], _digest(key), json.dumps(rights))
        self.seen[i] = time.monotonic()
        return {"key": key}

    def who(self, peer, headers):
        """The phone behind this request, by its key."""
        m = re.fullmatch("Bearer ([a-f0-9]{64})", headers.get("authorization", ""))
        now = time.monotonic()
        with self.lock:
            while self.failures and now - self.failures[0][0] >= 60:
                self.failures.popleft()
            _require(sum(ip == peer for _, ip in self.failures) < 20, 429)
        got = _sql("SELECT id,name,rights FROM phones WHERE digest=?", _digest(m[1])) if m else []
        if not got:
            with self.lock:
                self.failures.append((now, peer))
            raise _Refused(401)
        self.seen[got[0][0]] = now
        return {"id": got[0][0], "name": got[0][1], "rights": json.loads(got[0][2])}

    # the page's one question, every few seconds while it is open
    def now(self, phone):
        api, has, game = self.api, phone["rights"], bool(self.in_game())
        s = api.state() if "state" in has or "mode" in has else None
        out = {"pc": socket.gethostname(), "name": phone["name"], "rights": has, "game": game,
               "inbox": [{"id": r["id"], "name": r["name"], "size": r["size"]} for r in files("out", 100, phone["id"])]}
        if "state" in has:
            k = s["kpi"]
            out["kpi"] = {"cpu": k["cpu"], "free": k.get("ram_free"), "gpu": (k.get("gpu") or {}).get("load")}
        if "mode" in has:
            out["mode"], out["modes"] = s["armed"], _modes()
        if "sound" in has:
            out["sound"] = self.watch.read(api)
        if "downloads" in has:
            out["jobs"] = [{"id": j["id"], "title": _title(j), "state": j["state"], "pct": j.get("pct")} for j in api.dl_state()["jobs"] if j["state"] in ("queued", "running", "paused")][:20]
        slides_view = self.remote.state(phone["id"])
        if slides_view:
            out["slides"] = slides_view
        return out

    def act(self, action, data):
        field = {"mode": "mode", "add": "url", "hold": "id", "resume": "id", "volume": "volume"}.get(action)
        _require(data.keys() == ({field} if field else set()))
        api, value = self.api, data.get(field)
        _require(not self.in_game() or action == "mode" and value is None, 423)
        if action == "mode":
            _require(value is None or value in _modes())
            api.activate(value)
        elif action == "add":
            import fetch
            if fetch.proxied():
                return {"why": "Downloads go through a proxy, so add this link on the PC."}
            _require(_public_link(value))
            why = api.dl_add(value, "best", auto=True)
            return {"why": str(why or "")[:200]}
        elif action in ("hold", "resume"):
            _require(isinstance(value, str) and re.fullmatch("[0-9a-f]{12}", value))
            _require((api.dl_pause if action == "hold" else api.dl_resume)(value) is not False, 409)
        elif action == "volume":
            _require(type(value) is int and 0 <= value <= 100)
            api.home_volume(value)
            self.watch.at = 0
        else:
            player = api.playback()
            _require(action in player.get("actions", []), 409)
            api.playback(action, player["source"])
            self.watch.at = 0
        return {}

    # phone to PC
    def offer(self, phone, data):
        """The names and sizes first. Then one ticket for each file, for this phone only."""
        given = data.get("files")
        _require(data.keys() == {"files"} and isinstance(given, list) and 0 < len(given) <= FILES)
        for f in given:
            _require(isinstance(f, dict) and f.keys() == {"name", "size"} and isinstance(f["name"], str) and len(f["name"]) <= 1000 and type(f["size"]) is int and 0 <= f["size"] < 1 << 42)
        _require(not self.in_game(), 423)
        batch, total, folder = [(_name(f["name"]), f["size"]) for f in given], sum(f["size"] for f in given), Path(self.folder())
        if "files" not in phone["rights"]:
            _require(self.ask("receive", phone["id"], name=phone["name"], files=len(batch), first=batch[0][0], size=total) is True, 403)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            folder = folder.resolve(strict=True)
        except OSError:
            raise _Refused(507)
        out, now = [], time.time()
        with self.lock:
            clock = time.monotonic()
            self.tickets = {k: t for k, t in self.tickets.items() if t["until"] > clock}
            _require(len(self.tickets) + len(batch) <= 4 * FILES, 429)
            promised = sum(t["size"] for t in self.tickets.values() if t["way"] == "in" and t["folder"].drive == folder.drive)
            promised += sum(t["size"] for t in self.receiving.values() if t["folder"].drive == folder.drive)
            _require(shutil.disk_usage(folder).free > total + promised + ROOM, 507)
            for name, size in batch:
                t = secrets.token_hex(24)
                self.tickets[_digest(t)] = {"phone": phone["id"], "way": "in", "automatic": "files" in phone["rights"], "name": name, "size": size, "folder": folder, "until": clock + 6 * 3600, "at": now}
                out.append(t)
        return {"tickets": out}

    def put(self, phone, headers, size, stream, sock):
        with self.lock:
            t = self.tickets.get(_digest(headers.get("x-ticket", "")))
            _require(t and t["way"] == "in" and t["phone"] == phone["id"] and t["until"] > time.monotonic() and t["size"] == size, 403)
            del self.tickets[_digest(headers["x-ticket"])]  # spent, even if the connection drops
            _require(not self.in_game(), 423)
            _require(t["folder"].resolve(strict=True) == t["folder"], 403)
            _require(shutil.disk_usage(t["folder"]).free > size + ROOM, 507)
            self.receiving[id(t)] = t
        try:
            return self._receive(t, phone, size, stream, sock)
        finally:
            with self.lock:
                self.receiving.pop(id(t), None)

    def _receive(self, t, phone, size, stream, sock):
        def allowed():
            rows = _sql("SELECT rights FROM phones WHERE id=?", phone["id"])
            _require(rows and (not t["automatic"] or "files" in json.loads(rows[0][0])), 403)

        allowed()
        deadline = time.monotonic() + 120 + size / 32768
        folder, row, left, tmp, state, path = t["folder"], secrets.token_hex(8), size, None, "failed", ""
        _sql("INSERT INTO phone_files VALUES (?,?,'in',?,?,'',?,'moving',NULL)", row, phone["id"], t["name"], size, time.time())
        LIVE[row] = [0, sock]
        try:
            fd, name = tempfile.mkstemp(".part", "lanes-", folder)
            tmp = Path(name)
            with open(fd, "wb") as f:
                while left:
                    chunk = stream.read1(min(left, 256 << 10))
                    _require(time.monotonic() < deadline, 408)
                    _require(chunk)
                    _require(f.write(chunk) == len(chunk), 507)
                    left -= len(chunk)
                    t["size"] = left  # only the unwritten part still needs reserving
                    LIVE[row][0] += len(chunk)
            _mark(tmp)
            self.guard()
            allowed()
            _require((_row(row) or {}).get("state") == "moving", 409)
            path = str(_place(tmp, folder / t["name"]))
            state = "done"
        finally:
            LIVE.pop(row, None)
            if tmp:
                tmp.unlink(missing_ok=True)
            _sql("UPDATE phone_files SET state=CASE WHEN state='stopped' AND ?<>'done' THEN state ELSE ? END, path=?, name=? WHERE id=?", state, state, path, Path(path).name if path else t["name"], row)
        return {}

    # PC to phone
    def ticket(self, phone, data, peer=None):
        """An address for one file, good for ten minutes: a phone's browser saves files from an address, and that can't carry a key."""
        _require(data.keys() == {"id"} and isinstance(data["id"], str))
        r = _row(data["id"])
        _require(r and r["way"] == "out" and r["phone"] == phone["id"] and r["state"] in ("waiting", "moving"), 404)
        _require(not self.in_game(), 423)
        t = secrets.token_hex(24)
        with self.lock:
            now = time.monotonic()
            self.tickets = {k: v for k, v in self.tickets.items() if v["until"] > now and v.get("row") != r["id"]}
            _require(len(self.tickets) < 4 * FILES, 429)
            self.tickets[_digest(t)] = {"phone": phone["id"], "way": "out", "peer": peer, "row": r["id"], "until": time.monotonic() + 600}
        return {"get": "/get/" + t}

    def get(self, token, sock, peer=None):
        with self.lock:
            t = self.tickets.get(_digest(token))
            # Good again for the same phone: some browsers ask a second time once Save is pressed.
            _require(t and t["way"] == "out" and t["peer"] == peer and t["until"] > time.monotonic(), 404)
        r = _row(t["row"])
        _require(not self.in_game(), 423)
        _require(r and r["phone"] == t["phone"] and r["way"] == "out" and r["state"] in ("waiting", "moving", "done"), 404)
        try:
            f = open(r["path"], "rb")
        except OSError:
            _sql("UPDATE phone_files SET state='gone' WHERE id=?", r["id"])
            raise _Refused(404)
        with f:
            info = os.fstat(f.fileno())
            if r["identity"] and _identity(info) != r["identity"]:
                _sql("UPDATE phone_files SET state='gone' WHERE id=?", r["id"])
                raise _Refused(404)
            size = info.st_size
            plain = re.sub(r"[^A-Za-z0-9 ._()-]", "_", r["name"])
            _sql("UPDATE phone_files SET state='moving' WHERE id=? AND state='waiting'", r["id"])
            live, whole = [0, sock], False
            LIVE[r["id"]] = live
            left = size
            try:
                sock.sendall(_head(200, "application/octet-stream", size, {"Content-Disposition": f"attachment; filename=\"{plain}\"; filename*=UTF-8''{quote(r['name'], safe='')}", "Accept-Ranges": "none", "Content-Security-Policy": "sandbox"}))
                while left:
                    block = f.read(min(left, 256 << 10))
                    if not block:
                        raise OSError("The file got shorter.")  # the answer has begun, so only a cut can say so
                    sock.sendall(block)
                    left -= len(block)
                    live[0] += len(block)
                whole = True
            finally:
                if LIVE.get(r["id"]) is live and live[1] is sock:
                    LIVE.pop(r["id"], None)
                    _sql("UPDATE phone_files SET state=?, at=CASE WHEN ? THEN ? ELSE at END WHERE id=? AND state='moving'", "done" if whole else "waiting", whole, time.time(), r["id"])


def _name(name):
    """A safe name. File Explorer acts on some files just by showing their folder, so those arrive with a harmless ending."""
    name = filedl.clean(name)
    if re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]", name.split(".")[0].rstrip().upper()):
        name = "_" + name
    return name + ".download" if name.lower() == "desktop.ini" or name.lower().endswith((".lnk", ".url", ".scf", ".library-ms", ".searchconnector-ms", ".theme", ".themepack")) else name


def _mark(path):
    try:
        Path(str(path) + ":Zone.Identifier").write_text("[ZoneTransfer]\nZoneId=3\n", encoding="ascii")  # Windows warns as for any download
    except OSError:
        pass  # a drive that can't carry the mark


def _place(tmp, to):
    """Give the finished file its name, or the next free one. Windows' rename never replaces a file."""
    for n in range(1, 10000):
        p = to if n == 1 else to.with_name(f"{to.stem} ({n}){to.suffix}")
        try:
            os.rename(tmp, p)
            return p
        except FileExistsError:
            continue
    raise _Refused(409)


def _object(raw):
    def unique(pairs):
        obj = dict(pairs)
        _require(len(obj) == len(pairs))
        return obj
    data = json.loads(raw.decode("utf8"), object_pairs_hook=unique)
    _require(isinstance(data, dict))
    return data


def _head(status, kind, size, more=None):
    lines = {"Content-Type": kind, "Content-Length": size, "Cache-Control": "no-store", "Connection": "close", "X-Content-Type-Options": "nosniff",
             "Referrer-Policy": "no-referrer", "Cross-Origin-Resource-Policy": "same-origin", **(more or {})}
    return (f"HTTP/1.1 {status} {http.HTTPStatus(status).phrase}\r\n" + "".join(f"{k}: {v}\r\n" for k, v in lines.items()) + "\r\n").encode("ascii")


class _Request(socketserver.BaseRequestHandler):
    """One HTTP request for each connection, with a limit on everything."""
    def handle(self):
        self.timer = threading.Timer(READ, _close, (self.request,))  # a trickle of bytes can't hold a place
        self.timer.daemon = True
        self.timer.start()
        self.sent = False
        try:
            with self.request.makefile("rb") as stream:
                status, data = 200, self.dispatch(stream)
        except _Refused as e:
            status, data = e.args[0], None
        except (ValueError, RecursionError, OverflowError):
            status, data = 400, None
        except OSError:
            return
        except Exception:
            status, data = 500, None
        finally:
            self.timer.cancel()
        if not self.sent:
            body = json.dumps(data or {}, allow_nan=False).encode()
            self.request.sendall(_head(status, "application/json", len(body)) + body)
            if status >= 400:
                # A refused POST may have its small body in the next TLS record.
                # On Windows, closing with unread bytes can reset the connection
                # before the phone receives the refusal. Never parse those bytes.
                try:
                    self.request.settimeout(0.15)
                    self.request.recv(16384)
                except OSError:
                    pass

    def dispatch(self, stream):
        s, peer = self.server, self.client_address[0]
        line = stream.readline(2049)
        _require(len(line) <= 2048, 414)
        m = re.fullmatch(rb"(GET|POST) (/[!-~]*) HTTP/1\.1\r\n", line)
        _require(m)
        method, path = m[1], m[2].decode("ascii")
        headers, left = {}, HEAD
        while True:
            line = stream.readline(left + 1)
            left -= len(line)
            _require(left >= 0 and len(headers) <= 48, 431)
            if line == b"\r\n":
                break
            m = re.fullmatch(rb"([a-zA-Z0-9-]+): *([ -~]*)\r\n", line)
            _require(m)
            k = m[1].decode().lower()
            _require(k not in headers)
            headers[k] = m[2].decode().strip()
        _require(headers.get("host") == s.host, 403)
        _require(not headers.keys() & {"transfer-encoding", "content-encoding", "expect", "upgrade"})
        if method == b"GET":
            _require(headers.get("origin", s.origin) == s.origin, 403)
            _require(headers.get("content-length", "0") == "0")
            s.guard()
            if path == "/":  # the page itself holds nothing private
                self.sent = True
                self.request.sendall(_head(200, "text/html; charset=utf-8", len(s.page), {"Content-Security-Policy": s.policy, "X-Frame-Options": "DENY"}) + s.page)
                return
            m = re.fullmatch("/get/([a-f0-9]{48})", path)
            _require(m, 404)
            _require(headers.get("sec-fetch-site", "none") in ("none", "same-origin"), 403)
            self.timer.cancel()
            self.request.settimeout(STALL)
            s.get(m[1], self.request, peer)
            self.sent = True
            return
        _require(headers.get("origin") == s.origin and headers.get("sec-fetch-site", "same-origin") == "same-origin", 403)
        length = headers.get("content-length", "")
        _require(re.fullmatch("[0-9]{1,13}", length))
        size, action = int(length), path[1:]
        if action == "put":
            s.guard()
            phone = s.who(peer, headers)
            self.timer.cancel()
            self.request.settimeout(STALL)
            return s.put(phone, headers, size, stream, self.request)
        _require(size <= BODY, 413)
        _require(headers.get("content-type", "").split(";")[0].strip().lower() == "application/json", 415)
        body = stream.read(size)
        _require(len(body) == size)
        data = _object(body)
        self.timer.cancel()
        s.guard()
        if action == "pair":
            return s.pair(peer, data)
        _require(action in NEEDS, 404)
        phone = s.who(peer, headers)
        _require(NEEDS[action] is None or NEEDS[action] in phone["rights"], 403)
        if action == "slides":
            _require(s.remote.command(phone["id"], data), 403)
            return {}
        if action == "now":
            return s.now(phone)
        if action == "offer":
            return s.offer(phone, data)
        if action == "ticket":
            return s.ticket(phone, data, peer)
        if action == "leave":
            remove(phone["id"])
            return {}
        if action == "stop":
            r = _row(data.get("id"))
            _require(r and r["phone"] == phone["id"], 404)
            halt(r["id"])
            return {}
        return s.act(action, data)


# ---------- on and off ----------
def wanted():
    return bool((store.get("phone") or {}).get("on"))


def _open(api, in_game, show, folder, port):
    global _server, _why
    with LOCK:
        if _server and not _server.closed.is_set():
            return True
        _server = None
        try:
            net = _lan()
            _server = _Server(net, port, _tls(str(net.ip)), api, in_game, show, folder)
            _why = ""
        except ValueError as e:
            _why = str(e) if str(e) in ("public", "none") else "failed"
            return
        except OSError as e:
            _why = "taken" if getattr(e, "winerror", 0) in (10048, 10013) else "failed"
            return
        except RuntimeError:
            _why = "failed"
            return
        threading.Thread(target=_server.serve_forever, args=(.5,), daemon=True, name="phone").start()
        return True


def _keep(*args):
    """While it is wanted: open it, close it when the network changes, and open it again on a home network."""
    tried, missed = None, None
    while not _quit.is_set() and wanted():
        s = _server
        if s and not s.closed.is_set():
            tried, missed = None, None  # when it closes, look again straight away
            try:
                s.guard()
            except _Refused:
                pass
        else:
            now = (_signature(), int(time.monotonic() // 120))
            if now != tried:
                # A successful listener can close before the next tick. Never
                # treat that success as a failed attempt on the same network.
                if _open(*args):
                    tried, missed = None, None
                elif missed != now:
                    # The adapter may have vanished during bind. Recheck the
                    # private network once next tick before normal backoff.
                    tried, missed = None, now
                else:
                    tried = now
        _quit.wait(5)


_keeper = [None]


def start(api, in_game, show, folder, port=PORT):
    """Open it if the user has turned it on. show(): a question is waiting. folder(): where files land."""
    with LOCK:
        if not wanted() or _keeper[0] and _keeper[0].is_alive() and not _quit.is_set():
            return
        _quit.clear()
        _sql("UPDATE phone_files SET state=CASE way WHEN 'out' THEN 'waiting' ELSE 'failed' END WHERE state='moving'")
        _keeper[0] = threading.Thread(target=_keep, args=(api, in_game, show, folder, port), daemon=True, name="phone network")
        _keeper[0].start()


def switch(on, *args):
    store.put("phone", {"on": bool(on)})
    if on:
        start(*args)
    else:
        stop()


def stop():
    """Close the page and everything on its way. The phones that were let in stay on the list."""
    global _server
    _quit.set()
    with LOCK:
        if _server:
            _server.stop()
            _server = None
    if _keeper[0] and _keeper[0] is not threading.current_thread():
        _keeper[0].join(8)


def code():
    s = _server
    return s.code() if s and not s.closed.is_set() else None


def answer(i, choice):
    s = _server
    return bool(s) and s.answer(str(i), choice)


def slides(action, owner, grant="", layout=""):
    """Desktop only. The phone endpoint cannot start a session or pick a layout."""
    s = _server
    if not s or s.closed.is_set() or not isinstance(owner, str):
        return {"why": "Turn on Phone first."}
    if action == "stop" and grant:
        return {"ok": s.remote.stop(owner, grant)}
    if (not any(p["id"] == owner for p in phones())
            or time.monotonic() - s.seen.get(owner, -99) >= 12):
        if grant:
            s.remote.stop(owner, grant)
        return {"why": "Open Lanes in that phone's browser first."}
    if action == "prepare":
        return s.remote.prepare(owner)
    if action == "approve" and s.remote.approve(owner, grant, layout):
        return {"ok": True}
    return {"why": "That request expired. Start again."}


def state():
    s = _server if _server and not _server.closed.is_set() else None
    now, seen = time.monotonic(), s.seen if s else {}
    ps = [{**p, "here": now - seen.get(p["id"], -99) < 12} for p in phones()]
    q = s.pending if s else None
    return {"slides": s.remote.state() if s else None, "on": wanted(), "ready": bool(s), "why": "" if s else _why, "address": s.origin if s else "", "phones": ps, "out": files("out"), "in": files("in"),
            "ask": {"id": q["id"], **q["said"]} if q and not q["event"].is_set() else None}
