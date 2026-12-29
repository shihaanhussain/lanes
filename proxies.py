"""Proxies: the user's own HTTP and SOCKS5 proxies, and what goes through each.

Windows can't sign in to a proxy by itself, and doesn't look names up through one. So a small relay runs inside Lanes, on
127.0.0.1 only: Windows and Lanes' downloads talk to the relay, and it goes on through the proxy with the name and password.
When the proxy doesn't answer nothing gets out. It never falls back to a direct connection.

Windows' own proxy setting is noted before it is changed, and put back when the user switches off, when Lanes closes, by the
crash watcher, at the next sign-in after a power cut, or at the next start, whichever comes first. If another program has
changed it since, it is left alone. Torrents go straight from their engine to a SOCKS5 proxy, without the relay.
"""
import base64, contextlib, ctypes, ipaddress, os, re, sqlite3, sys, threading, time
from ctypes import wintypes
from pathlib import Path
from urllib.parse import unquote, urlsplit

import store

USES = ("apps", "downloads", "torrents")
MOST = 20
# Home and this PC itself never go through a proxy.
HOME = ";".join(["<local>", "localhost", "127.*", "10.*", "192.168.*", "169.254.*", "[::1]",
                 *(f"172.{n}.*" for n in range(16, 32))])
WHERE = ("speed.cloudflare.com", 443, "/cdn-cgi/trace")  # the test asks here which address sites see, as Internet speed does
SILENT = "It didn't answer. Check the address and port."
SIGN_IN = "It didn't accept the name and password."
NOT_HTTP = "It didn't answer like an HTTP proxy. Try SOCKS5."
NOT_SOCKS = "It didn't answer like a SOCKS5 proxy. Try HTTP."
ELSEWHERE = "It answered, but couldn't reach the site."
LOCKED = "Type its password again. Windows couldn't unlock the saved one."


class Problem(Exception):
    """A reason in words for the page."""


# ---------- the list ----------
def _all():
    return [p for p in store.get("proxies") or [] if isinstance(p, dict) and p.get("kind") in ("http", "socks5")]


def _use():
    """Which proxy each thing goes through: an id, or "" for none."""
    saved = store.get("proxy_use") or {}
    return {u: saved.get(u) or "" for u in USES}


def _find(i):
    return next((p for p in _all() if p["id"] == i), None)


def _seal(raw, back=False):
    import phone
    return phone._seal(raw, back)


def _secret(p):
    if not p.get("secret"):
        return ""
    try:
        return _seal(base64.b64decode(p["secret"]), True).decode()
    except (OSError, ValueError):
        raise Problem(LOCKED) from None


def read_address(text):
    """What people paste: host:port, host:port:name:password, or socks5://name:password@host:port."""
    text, out = str(text or "").strip(), {}
    if "://" in text:
        kind = text.split("://", 1)[0].lower()
        if kind not in ("http", "socks5", "socks5h"):
            raise Problem("Lanes can use HTTP and SOCKS5 proxies.")
        out["kind"] = kind[:6]
        try:
            u = urlsplit(text)
            host, port, name, word = u.hostname, u.port, unquote(u.username or ""), unquote(u.password or "")
        except ValueError:
            raise Problem("Check the address and port.") from None
    else:
        m = re.fullmatch(r"(\[[0-9a-fA-F:.]+\]|[^:\s]+):(\d{1,5})(?::([^:\s]+):(\S+))?", text)
        if not m:
            raise Problem("Use the address and the port, like proxy.example.com:8080.")
        host, port, name, word = m[1].strip("[]"), int(m[2]), m[3] or "", m[4] or ""
    if not host or not port or not 1 <= port <= 65535 or not _host_ok(host):
        raise Problem("Check the address and port.")
    if name:
        out.update(user=name, word=word)
    return {**out, "host": host.lower(), "port": port}


def _local_tor(p):
    if p.get("kind") != "socks5" or str(p.get("port")) not in ("9050","9150"):
        return False
    host=p["host"].lower().rstrip(".")
    if host == "localhost":
        return True
    try:
        ip=ipaddress.ip_address(host)
        return ip.is_loopback or bool(getattr(ip,"ipv4_mapped",None) and ip.ipv4_mapped.is_loopback)
    except ValueError:
        return False


def _host_ok(host):
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return len(host) <= 253 and all(re.fullmatch(r"[A-Za-z0-9_]([A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?", x) for x in host.split("."))


def save(name, kind, address, user="", word="", i=""):
    """Add a proxy, or change one. word: None keeps the saved password. Returns {"id"} or {"error"}."""
    try:
        got = read_address(address)
        old = _find(i) if i else None
        if i and not old:
            raise Problem("That proxy isn't here any more.")
        if not old and len(_all()) >= MOST:
            raise Problem("Remove a proxy first.")
        kind, user = got.get("kind", kind), got.get("user", str(user or "").strip())
        word = got["word"] if "word" in got else word
        if kind not in ("http", "socks5"):
            raise Problem("Choose HTTP or SOCKS5.")
        if any(len(x.encode()) > 255 or not x.isprintable() for x in (user, word or "")):
            raise Problem("The name or password is too long.")
        if kind == "http" and ":" in user:
            raise Problem("The name can't have a colon in it.")
        name = " ".join(str(name or "").split())[:30]
        if not name.isprintable():
            raise Problem("Use another name.")
        if kind != "socks5" and i and _use()["torrents"] == i:
            raise Problem("Torrents use this one, and they need SOCKS5.")
        keep = (word is None and old and old.get("user") == user and old["kind"] == kind
                and old["host"] == got["host"] and old["port"] == got["port"])
        try:
            sealed = old.get("secret", "") if keep else base64.b64encode(_seal(word.encode())).decode() if word else ""
        except OSError:
            raise Problem("Windows couldn't lock the password away.") from None
    except Problem as e:
        return {"error": str(e)}
    row = {"id": i or os.urandom(6).hex(), "name": name or got["host"], "kind": kind, "host": got["host"], "port": got["port"],
           "user": user, "secret": sealed}
    with _LOCK:
        if i and _local_tor(row) and _use()["torrents"] == i:
            return {"error":"Disconnect the torrent route before choosing a local Tor port."}
        if i and (_find(i) != old or kind != "socks5" and _use()["torrents"] == i):
            return {"error": "That proxy changed. Try again."}
        if not i and len(_all()) >= MOST:
            return {"error": "Remove a proxy first."}
        with _reroute(i and i == _use()["torrents"] and {**old, "name": name} != row):
            store.put("proxies", [row if p["id"] == i else p for p in _all()] if old else [*_all(), row])
        _said.pop(row["id"], None)
        _trouble.pop(row["id"], None)
        _cut(row["id"])
    _changed()
    return {"id": row["id"]}


def remove(i):
    with _LOCK:
        use = {u: "" if x == i else x for u, x in _use().items()}
        why = _put(use)
        if why:
            return why
        store.put("proxies", [p for p in _all() if p["id"] != i])
        _said.pop(i, None)
        _trouble.pop(i, None)
        _cut(i)
    _changed()
    return ""


def choose(what, i):
    """Send one thing through a proxy, or "" for direct. Returns "" or why not."""
    with _LOCK:
        if what not in USES or i and not _find(i):
            return "That proxy isn't here any more."
        if what == "torrents" and i and _local_tor(_find(i)):
            return "Do not use local Tor ports for torrents."
        if what == "torrents" and i and _find(i)["kind"] != "socks5":
            return "Torrents need a SOCKS5 proxy."
        why = _put({**_use(), what: i}, what == "apps")
    _changed()
    return why


def _reroute(changing):
    if not changing:
        return contextlib.nullcontext()
    import torrents
    return torrents.reroute()


def _put(use, again=False):
    """A running worker inherited its route. Wait for it before saving a different one."""
    import fetch
    old = _use()
    switching = use["downloads"] != old["downloads"]
    with fetch._LOCK if switching else contextlib.nullcontext():
        if switching and (fetch._RUN["threads"] or fetch._checking):
            return "Pause downloads and wait for link checks to finish first."
        with _reroute(use["torrents"] != old["torrents"]):
            return _commit(use, again or use["apps"] != old["apps"], switching)


def _commit(use, windows, switching):
    if windows:
        try:
            with _guard():
                if use["apps"]:
                    _apply()
                else:
                    _undo()
                try:
                    store.put("proxy_use", use)
                except Exception:
                    if use["apps"]:
                        _undo()
                    raise
                _cut("apps")
        except (OSError, sqlite3.Error):
            return "Windows didn't let Lanes change its proxy setting."
    else:
        store.put("proxy_use", use)
    if switching:
        _cut("downloads")
    if not any(use[u] for u in ("apps", "downloads")):
        _trouble.clear()
        _relay.stop()
    return ""


def _changed():
    for f in changed:
        f()


changed = []  # told after every change: torrents start again on the new road
_LOCK = threading.RLock()
_said = {}  # what each proxy's last test said
_trouble = {}  # what is stuck, by proxy: (why, when)


@store.one()
def state():
    use = _use()
    now = time.monotonic()
    rows = [{"id": p["id"], "name": p["name"], "kind": p["kind"], "host": p["host"], "port": p["port"], "user": p.get("user", ""),
             "locked": bool(p.get("secret")), "said": _said.get(p["id"]),
             "stuck": t[0] if (t := _trouble.get(p["id"])) and now - t[1] < 60 else ""} for p in _all()]
    lost = bool(use["apps"]) and not _ours()
    other = False
    if not use["apps"]:
        try:
            was = WIN.read()
            other = bool(was["flags"] & 2 and was["server"] or was["flags"] & 4 and was["auto"])
        except OSError:
            pass
    return {"proxies": rows, "use": use, "lost": lost, "other": other}


# ---------- Windows' own proxy setting ----------
class _Value(ctypes.Union):
    _fields_ = [("n", wintypes.DWORD), ("text", ctypes.c_void_p), ("time", wintypes.FILETIME)]


class _Option(ctypes.Structure):
    _fields_ = [("what", wintypes.DWORD), ("value", _Value)]


class _List(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("connection", wintypes.LPWSTR), ("count", wintypes.DWORD), ("error", wintypes.DWORD),
                ("options", ctypes.POINTER(_Option))]


class Windows:
    """The setting under Settings, Network and internet, Proxy. flags: 1 direct, 2 a proxy, 4 a script, 8 look for one."""
    KEYS = (("flags", 1), ("server", 2), ("bypass", 3), ("auto", 4))

    @staticmethod
    def _net():
        net = ctypes.WinDLL("wininet", use_last_error=True)
        net.InternetSetOptionW.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        net.InternetQueryOptionW.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
        return net

    def _list(self):
        options = (_Option * 4)()
        for o, (_, n) in zip(options, self.KEYS):
            o.what = n
        return options, _List(ctypes.sizeof(_List), None, 4, 0, options)

    def read(self):
        options, ask = self._list()
        size = wintypes.DWORD(ctypes.sizeof(ask))
        if not self._net().InternetQueryOptionW(None, 75, ctypes.byref(ask), ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        out, free = {"flags": options[0].value.n}, ctypes.WinDLL("kernel32").GlobalFree
        free.argtypes = [ctypes.c_void_p]
        for o, (key, _) in list(zip(options, self.KEYS))[1:]:
            out[key] = ctypes.wstring_at(o.value.text) if o.value.text else ""
            if o.value.text:
                free(o.value.text)
        return out

    def write(self, new):
        options, ask = self._list()
        options[0].value.n = new["flags"]
        keep = [ctypes.create_unicode_buffer(new[key]) for key, _ in self.KEYS[1:]]
        for o, text, (key, _) in zip(list(options)[1:], keep, self.KEYS[1:]):
            o.value.text = ctypes.addressof(text) if new[key] else None
        net = self._net()
        if not net.InternetSetOptionW(None, 75, ctypes.byref(ask), ctypes.sizeof(ask)):
            raise ctypes.WinError(ctypes.get_last_error())
        net.InternetSetOptionW(None, 39, None, 0)  # programs that are open read it again
        net.InternetSetOptionW(None, 37, None, 0)

    def at_sign_in(self, on):
        """One line Windows runs at the next sign-in, in case a power cut leaves the setting behind."""
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\RunOnce", 0, winreg.KEY_WRITE) as key:
            if on:
                me = [sys.executable, "--proxy-undo"] if getattr(sys, "frozen", False) else \
                    [str(Path(sys.executable).with_name("pythonw.exe")), "-B", str(Path(__file__).resolve()), "--proxy-undo"]
                winreg.SetValueEx(key, "LanesProxy", 0, winreg.REG_SZ, " ".join(f'"{x}"' for x in me))
            else:
                with contextlib.suppress(FileNotFoundError):
                    winreg.DeleteValue(key, "LanesProxy")


WIN = Windows()


def _setting(server):
    return {"flags": 3, "server": server, "bypass": HOME, "auto": ""}


def _same(a, b):
    """Windows may add its own flags (direct, detect) when read back, so only what Lanes set is compared."""
    return a["flags"] & 6 == b["flags"] & 6 and all(a[k] == b[k] for k in ("server", "bypass", "auto"))


def _owns(note, now):
    return bool(note and _same(now, _setting(note.get("ours"))))


def _ours():
    note = store.get("proxy_undo")
    try:
        return bool(_relay.port and _relay.thread and _relay.thread.is_alive() and _owns(note, WIN.read()) and note["ours"] == f"127.0.0.1:{_relay.port}")
    except OSError:
        return False


def _alive(note):
    import psutil
    try:
        return psutil.Process(note["pid"]).create_time() == note["born"]
    except psutil.NoSuchProcess:
        return False
    except (psutil.Error, KeyError, TypeError, ValueError):
        raise OSError("Can't check which Lanes owns the proxy.") from None


@contextlib.contextmanager
def _guard():
    """Serialize the watcher, sign-in and the window. Windows releases the byte lock on exit."""
    import msvcrt
    with _LOCK:
        store.DB.parent.mkdir(parents=True, exist_ok=True)
        with store.DB.with_suffix(".proxy-lock").open("a+b") as f:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
            note = store.get("proxy_undo")
            if note and note.get("pid") != os.getpid() and _alive(note):
                raise OSError("Another Lanes is using the proxy.")
            yield note


def _write(setting):
    WIN.write(setting)
    if not _same(WIN.read(), setting):
        raise OSError("Windows didn't keep the proxy setting.")


def _apply():
    """Called under _guard. Save a durable way back before pointing Windows at the relay."""
    import psutil
    _relay.start()
    ours, now, note = f"127.0.0.1:{_relay.port}", WIN.read(), store.get("proxy_undo")
    was = note["was"] if _owns(note, now) else now
    if _owns(note, now) and note["ours"] == ours:
        return
    store.put("proxy_undo", {"was": was, "ours": ours, "pid": os.getpid(), "born": psutil.Process().create_time()})
    wanted = _setting(ours)
    try:
        WIN.at_sign_in(True)
        _write(wanted)
    except OSError:
        # WinINet may change only some fields before reporting failure.
        got = WIN.read()
        if got != now and all(got[k] in (now[k], wanted[k]) for k in wanted):
            _write(now)
        _undo()
        raise


def _undo():
    note = store.get("proxy_undo")
    if not note:
        return
    if _owns(note, WIN.read()):
        _write(note["was"])
    store.delete("proxy_undo")
    with contextlib.suppress(OSError):
        WIN.at_sign_in(False)


def undo():
    with _guard():
        _undo()


def recover():
    """The watcher and sign-in task both leave a live owner's setting alone."""
    with _LOCK:
        note = store.get("proxy_undo")
        if not note or _alive(note):
            return
        with _guard() as current:
            if current == note:
                _undo()


def start():
    """Recover first. Don't reclaim a setting another app edited after a crash."""
    try:
        with _guard() as note:
            changed_elsewhere = note and not _owns(note, WIN.read())
            _undo()
            if _use()["apps"] and not changed_elsewhere:
                _apply()
            elif _use()["downloads"]:
                _relay.start()
    except OSError as e:
        return f"proxies: {e!r}"
    return ""


def stop():
    with _LOCK:
        try:
            undo()
        except OSError:
            # Never remove a live owner's record, or the way back after a refused write.
            if store.get("proxy_undo", {}).get("pid") == os.getpid():
                raise
        finally:
            _relay.stop()


# ---------- for downloads and torrents ----------
def env():
    """What a download's own process is told. Python, yt-dlp and ffmpeg all read these."""
    use = _use()
    if use["downloads"]:
        if not _find(use["downloads"]):
            raise OSError("Choose an available download proxy.")
        _relay.start()
        road = f"http://{use['downloads']}:{_relay.key}@127.0.0.1:{_relay.port}"
        return {"LANES_PROXY": road, "HTTP_PROXY": road, "HTTPS_PROXY": road, "ALL_PROXY": road, "NO_PROXY": ""}
    if use["apps"]:  # direct was chosen for downloads, so not through the setting Lanes gave Windows
        return {"HTTP_PROXY": "", "HTTPS_PROXY": "", "ALL_PROXY": "", "NO_PROXY": "*"}
    return {}


def for_torrents():
    """{host, port, user, word} for the engine, None for direct. Raises Problem when the password can't be read."""
    i = _use()["torrents"]
    p = _find(i)
    if i and p and _local_tor(p):
        raise Problem("Do not use local Tor ports for torrents. Choose a different proxy.")
    if i and (not p or p["kind"] != "socks5" or not p.get("host")):
        raise Problem("Choose an available SOCKS5 proxy.")
    return {"host": p["host"], "port": p["port"], "user": p.get("user", ""), "word": _secret(p)} if p else None


# ---------- the way through a proxy ----------
async def _dial(p, host, port):
    """A connection to host:port through this proxy. The proxy looks the name up, so it isn't asked for here."""
    import asyncio
    word = _secret(p)
    try:
        r, w = await asyncio.wait_for(asyncio.open_connection(p["host"], p["port"]), 10)
    except (OSError, asyncio.TimeoutError):
        raise Problem(SILENT) from None
    try:
        await asyncio.wait_for((_http if p["kind"] == "http" else _socks)(r, w, p, word, host, port), 15)
        return r, w
    except BaseException as e:
        w.close()
        if isinstance(e, (OSError, EOFError, asyncio.TimeoutError, asyncio.LimitOverrunError)):
            raise Problem(NOT_HTTP if p["kind"] == "http" else NOT_SOCKS) from None
        raise


def _basic(p, word):
    return b"Proxy-Authorization: Basic " + base64.b64encode(f"{p['user']}:{word}".encode()) + b"\r\n" if p.get("user") else b""


async def _http(r, w, p, word, host, port):
    at = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    w.write(f"CONNECT {at} HTTP/1.1\r\nHost: {at}\r\n".encode() + _basic(p, word) + b"\r\n")
    m = re.match(rb"HTTP/1\.[01] (\d{3})", await r.readuntil(b"\r\n\r\n"))
    if not m:
        raise Problem(NOT_HTTP)
    if m[1] == b"407":
        raise Problem(SIGN_IN)
    if m[1][:1] != b"2":
        raise Problem(ELSEWHERE)


async def _socks(r, w, p, word, host, port):
    w.write(b"\x05\x02\x00\x02" if p.get("user") else b"\x05\x01\x00")
    ver, way = await r.readexactly(2)
    if ver != 5:
        raise Problem(NOT_SOCKS)
    if way == 2 and p.get("user"):
        user, key = p["user"].encode(), word.encode()
        w.write(bytes([1, len(user)]) + user + bytes([len(key)]) + key)
        if (await r.readexactly(2))[1]:
            raise Problem(SIGN_IN)
    elif way:
        raise Problem(SIGN_IN)
    try:
        ip = ipaddress.ip_address(host)
        to = (b"\x01" if ip.version == 4 else b"\x04") + ip.packed
    except ValueError:
        name = host.encode("idna")
        to = bytes([3, len(name)]) + name
    w.write(b"\x05\x01\x00" + to + port.to_bytes(2, "big"))
    _, said, _, kind = await r.readexactly(4)
    if said:
        raise Problem(SIGN_IN if said == 2 else ELSEWHERE)
    await r.readexactly({1: 4, 4: 16}.get(kind) or (await r.readexactly(1))[0] if kind in (1, 3, 4) else 0)
    await r.readexactly(2)


# ---------- the relay ----------
async def _pump(r, w, touch, n=None):
    while n is None or n:
        data = await r.read(65536 if n is None else min(n, 65536))
        if not data:
            if n:
                raise EOFError
            with contextlib.suppress(OSError, NotImplementedError):
                w.write_eof()
            return
        if n is not None:
            n -= len(data)
        touch()
        w.write(data)
        await w.drain()


def _heads(raw):
    """One unambiguous frame. Never let a hop-by-hop field change the next parser's view."""
    first, *rest = raw[:-4].split(b"\r\n")
    if len(rest) > 128 or re.search(rb"[\x00-\x1f\x7f]", first):
        raise ValueError
    fields, single, skip = [], {}, {b"proxy-authorization", b"proxy-connection", b"connection", b"keep-alive",
                                   b"proxy-authenticate", b"upgrade", b"te", b"trailer"}
    for h in rest:
        k, sep, v = h.partition(b":")
        if not sep or not re.fullmatch(rb"[!#$%&'*+.^_\x60|~\w-]+", k) or re.search(rb"[\x00-\x08\x0a-\x1f\x7f]", v):
            raise ValueError
        k, v = k.lower(), v.strip(b" \t")
        if k in (b"host", b"content-length", b"transfer-encoding", b"proxy-authorization", b"expect"):
            if k in single:
                raise ValueError
            single[k] = v
        if k == b"connection":
            skip.update(x.strip().lower() for x in v.split(b","))
        fields.append((k, h))
    size, coding = single.get(b"content-length"), single.get(b"transfer-encoding")
    if (skip.intersection((b"host", b"content-length", b"transfer-encoding"))
            or size is not None and not re.fullmatch(rb"[0-9]{1,19}", size)
            or coding is not None and (size is not None or coding.lower() != b"chunked")):
        raise ValueError
    return first, [h for k, h in fields if k not in skip], single, "chunks" if coding else int(size) if size else None


async def _body(r, w, frame, touch):
    if frame != "chunks":
        return await _pump(r, w, touch, frame)
    while True:
        line = await r.readuntil(b"\r\n")
        if len(line) > 4096 or not re.fullmatch(rb"[0-9a-fA-F]{1,16}(;[ -~]*)?\r\n", line):
            raise ValueError
        n = int(line.split(b";", 1)[0], 16)
        if not n:
            # Drop trailers. Never forward another header block as a new request.
            total = 0
            while (line := await r.readuntil(b"\r\n")) != b"\r\n":
                total += len(line)
                if total > 65536 or b":" not in line:
                    raise ValueError
            w.write(b"0\r\n\r\n")
            return await w.drain()
        w.write(b"%x\r\n" % n)
        await _pump(r, w, touch, n)
        if await r.readexactly(2) != b"\r\n":
            raise ValueError
        w.write(b"\r\n")


OPEN_MOST, IDLE_S = 512, 600  # several browsers at once; a quiet chat or game page stays open


class Relay:
    def __init__(self):
        self.starting = threading.Lock()
        self.port = 0
        self.key = os.urandom(16).hex()  # only Lanes' own downloads know it, so nothing else can choose a proxy by name
        self.loop = self.thread = None
        self.cancelled = threading.Event()
        self.open = {}  # task: (what asked, proxy id)

    def start(self):
        with self.starting:
            self._start()

    def _start(self):
        import asyncio
        if self.thread and self.thread.is_alive():
            if not self.port:
                raise OSError("The relay isn't ready.")
            return
        up, fail = threading.Event(), []
        self.cancelled.clear()
        self.loop = None

        async def main():
            try:
                self.end = asyncio.Event()
                server = await asyncio.start_server(self._client, "127.0.0.1", 0, limit=65536)
                self.loop, self.port = asyncio.get_running_loop(), server.sockets[0].getsockname()[1]
            except OSError as e:
                fail.append(e)
                return
            finally:
                up.set()
            if not self.cancelled.is_set():
                await self.end.wait()
            self.port = 0
            server.close()
            for t in list(self.open):
                t.cancel()
            await asyncio.gather(*self.open, return_exceptions=True)

        self.thread = threading.Thread(target=lambda: asyncio.run(main()), daemon=True, name="proxies")
        self.thread.start()
        if not up.wait(10) or fail:
            self._stop()
            raise fail[0] if fail else OSError("the relay didn't start")

    def stop(self):
        with self.starting:
            self._stop()

    def _stop(self):
        if self.thread and self.thread.is_alive():
            self.cancelled.set()
            if self.loop:
                with contextlib.suppress(RuntimeError):
                    self.loop.call_soon_threadsafe(self.end.set)
            self.thread.join(5)
            if self.thread.is_alive():
                self.port = 0
                return
        self.thread, self.port = None, 0

    def cut(self, who):
        """End what is open for "apps" or through one proxy, so nothing carries on along the old road."""
        if self.port and self.thread and self.thread.is_alive():
            self.loop.call_soon_threadsafe(lambda: [t.cancel() for t, x in list(self.open.items()) if who in x])

    async def _client(self, r, w):
        import asyncio
        me, up = asyncio.current_task(), None
        if len(self.open) >= OPEN_MOST:
            w.close()
            return
        self.open[me] = ("", "")
        try:
            raw = await asyncio.wait_for(r.readuntil(b"\r\n\r\n"), 30)
            try:
                first, heads, fields, frame = _heads(raw)
                m = re.fullmatch(rb"([A-Z]+) (\S+) HTTP/1\.[01]", first)
                if not m:
                    raise ValueError
                tunnel = m[1] == b"CONNECT"
                target = m[2].decode("ascii")
                u = urlsplit(("//" if tunnel else "") + target)
                host, port = u.hostname, u.port
                if not tunnel and port is None:
                    port = 80
                if (not host or not port or not _host_ok(host) or "%" in host or u.username is not None
                        or u.netloc.endswith(":") or "#" in target or "\\" in target
                        or tunnel and (target != u.netloc or frame is not None)):
                    raise ValueError
                if not tunnel and u.scheme != "http":
                    raise ValueError
                if b"host" in fields and fields[b"host"].lower() != u.netloc.lower().encode():
                    raise ValueError
                if b"host" not in fields:
                    heads.append(b"Host: " + u.netloc.encode())
                expect = fields.get(b"expect")
                if expect is not None:
                    if tunnel or expect.lower() != b"100-continue":
                        raise ValueError
                    heads = [h for h in heads if not h.lower().startswith(b"expect:")]
            except ValueError:
                return await self._say(w, 400, "Bad Request")
            use, i = self._who(raw)
            self.open[me] = (use, i)
            p = _find(i) if i else None
            if not p:
                return await self._say(w, 502, "No proxy chosen in Lanes")
            try:
                if tunnel:
                    ur, up = await _dial(p, host, port)
                    w.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
                    await self._both(r, w, ur, up)
                else:
                    if p["kind"] == "http":
                        word = _secret(p)
                        try:
                            ur, up = await asyncio.wait_for(asyncio.open_connection(p["host"], p["port"]), 10)
                        except (OSError, asyncio.TimeoutError):
                            raise Problem(SILENT) from None
                        heads.append(_basic(p, word)[:-2])
                    else:
                        ur, up = await _dial(p, host, port)
                        first = m[1] + b" " + (u.path or "/").encode() + (b"?" + u.query.encode() if u.query else b"") + b" HTTP/1.1"
                    up.write(b"\r\n".join([first, *filter(None, heads), b"Connection: close", b"", b""]))
                    if expect:
                        w.write(b"HTTP/1.1 100 Continue\r\n\r\n")
                    await self._both(r, w, ur, up, (m[1], frame or 0))
                _trouble.pop(i, None)
            except Problem as e:
                _trouble[i] = (str(e), time.monotonic())
                await self._say(w, 502, "The proxy did not answer")
        except (OSError, EOFError, ValueError, asyncio.TimeoutError, asyncio.LimitOverrunError):
            pass
        finally:
            for x in (up, w):
                if x:
                    x.close()
            self.open.pop(me, None)

    def _who(self, raw):
        """An invalid or stale download credential must never select the apps route."""
        use = _use()
        if not re.search(rb"\r\nproxy-authorization:", raw, re.I):
            return "apps", use["apps"]
        m = re.search(rb"\r\nproxy-authorization:[ \t]*basic[ \t]+(\S+)[ \t]*\r\n", raw, re.I)
        if m:
            with contextlib.suppress(ValueError):
                i, _, key = base64.b64decode(m[1], validate=True).decode("ascii").partition(":")
                if key == self.key and i == use["downloads"]:
                    return "downloads", i
        return "downloads", ""

    async def _both(self, r, w, ur, up, plain=None):
        import asyncio
        async def back():
            if not plain:
                return await _pump(ur, w, touch)
            for attempt in range(10):
                first, heads, _, frame = _heads(await ur.readuntil(b"\r\n\r\n"))
                status = re.fullmatch(rb"HTTP/1\.[01] (\d{3})(?: .*)?", first)
                if not status or status[1] == b"101":
                    raise ValueError
                code = int(status[1])
                if code == 407:
                    raise Problem(SIGN_IN)
                more = code < 200
                w.write(b"\r\n".join([first, *heads, *([] if more else [b"Connection: close"]), b"", b""]))
                await w.drain()
                if not more:
                    if plain[0] != b"HEAD" and code not in (204, 304):
                        await _body(ur, w, frame, touch)
                    return
            raise ValueError

        async with asyncio.timeout(None) as idle:
            def touch():
                idle.reschedule(asyncio.get_running_loop().time() + IDLE_S)
            touch()
            go = asyncio.create_task(_body(r, up, plain[1], touch) if plain else _pump(r, up, touch))
            come = asyncio.create_task(back())
            try:
                done, _ = await asyncio.wait((go, come), return_when=asyncio.FIRST_COMPLETED)
                if go in done:
                    await go
                await come
                if not plain:
                    await go
            finally:
                go.cancel()
                come.cancel()
                await asyncio.gather(go, come, return_exceptions=True)

    async def _say(self, w, code, text):
        w.write(f"HTTP/1.1 {code} {text}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
        await w.drain()


_relay = Relay()


def _cut(who):
    _relay.cut(who)


# ---------- the test ----------
async def _look(p):
    import asyncio, ssl
    host, port, path = WHERE
    r, w = await _dial(p, host, port)
    try:
        if port == 443:
            await asyncio.wait_for(w.start_tls(ssl.create_default_context(), server_hostname=host), 15)
        t = time.perf_counter()
        w.write(f"GET {path} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: Lanes\r\nConnection: close\r\n\r\n".encode())
        raw = await asyncio.wait_for(r.read(4096), 15)
        ms = round((time.perf_counter() - t) * 1000)
        with contextlib.suppress(asyncio.TimeoutError):
            raw += await asyncio.wait_for(r.read(4096), 5)
    except (OSError, EOFError, asyncio.TimeoutError):
        raise Problem(ELSEWHERE) from None
    finally:
        w.close()
    seen = dict(x.split("=", 1) for x in raw.decode("latin-1").split("\r\n\r\n", 1)[-1].split() if "=" in x)
    try:
        ip = str(ipaddress.ip_address(seen.get("ip", "")))
    except ValueError:
        raise Problem(ELSEWHERE) from None
    return {"ok": True, "ms": ms, "ip": ip, "land": seen["loc"] if re.fullmatch("[A-Z]{2}", seen.get("loc", "")) else ""}


def test(i):
    """How long a site takes to answer through this proxy, and which address it sees."""
    import asyncio
    p = _find(i)
    if not p:
        return {"ok": False, "why": "That proxy isn't here any more."}
    try:
        out = asyncio.run(_look(p))
    except Problem as e:
        out = {"ok": False, "why": str(e)}
    with _LOCK:
        if _find(i) != p:
            return {"ok": False, "why": "That proxy changed. Try again."}
        if out["ok"]:
            _trouble.pop(i, None)
        _said[i] = {**out, "at": time.time()}
        return _said[i]


if __name__ == "__main__" and sys.argv[1:] == ["--proxy-undo"]:  # the line at sign-in
    recover()
