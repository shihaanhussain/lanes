"""On-demand Cloudflare speed test. Only measurements go into local history."""
import csv, http.client, json, os, queue, re, select, socket, ssl, statistics, threading, time
from contextlib import contextmanager
from statistics import median
from time import monotonic as clock
import store

HOST = "speed.cloudflare.com"
STUN = ("stun.cloudflare.com", 3478)
UDP_COUNT = 200
LONGEST = {"down": 8, "up": 8}
RAMP = 1.2
PIECE = {"down": 50_000_000, "up": 24_000_000}
KEEP = 200
busy = [lambda: False]
_LOCK = threading.RLock()
_STOP = threading.Event()
_GAME = "A game is on. Test after you finish playing."
_OFFLINE = "Can't reach the test server. Check your internet connection and try again."
_EMPTY = dict(running=False, phase="", now=0, points=[], error="", stopped=False,
              progress=0, seconds=8, lag=False, profile={}, link="Unknown", protocol="HTTP/1.1")
_S = _EMPTY.copy()


class _Told(Exception):
    pass


def _history():
    return store.get("speed_log", [])[:KEEP]


def state():
    with _LOCK:
        log = _history()
        return {**_S, "log": log, "words": words(log[0]["down"]) if log else ""}


def delete(stamp):
    with _LOCK:
        rows = _history()
        for i, row in enumerate(rows):
            if row["t"] == stamp:
                del rows[i]
                store.put("speed_log", rows)
                return True
    return False


def export(path, kind):
    rows = _history()
    with open(path, "w", encoding="utf-8", newline="") as f:
        if kind == "json":
            json.dump(rows, f, indent=2, ensure_ascii=False)
        else:
            writer = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
            writer.writeheader()
            for row in rows:
                writer.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v
                                 for k, v in row.items()})
    return len(rows)


def words(mbps):
    return ("Enough for web pages and music. Video may stop to load." if mbps < 5 else
            "Enough for one HD film at a time." if mbps < 25 else
            "Enough for 4K film and video calls." if mbps < 100 else
            "Enough for several 4K films and big downloads at once.")


def start(seconds=None, lag=False, private=True, limit=0):
    if busy[0]():
        return _GAME
    seconds = 12 if lag else LONGEST["down"] if seconds is None else seconds
    if type(seconds) is not int or seconds not in (4, 8, 12) or type(limit) is not int or not 0 <= limit <= 10000:
        return "Choose 4, 8 or 12 seconds and a whole number of MB up to 10000."
    with _LOCK:
        if _S["running"]:
            return "A test is already running."
        _STOP.clear()
        _S.clear()
        _S.update(_EMPTY, running=True, phase="ping", seconds=seconds, lag=lag)
        threading.Thread(target=_run, args=(seconds, lag, private is not False, limit),
                         daemon=True, name="speed").start()
    return ""


def stop():
    _STOP.set()


def _update(**values):
    with _LOCK:
        _S.update(values)


def _check():
    if _STOP.is_set():
        raise _Told("")
    if busy[0]():
        raise _Told(_GAME)


def _family(ip):
    return socket.AF_INET6 if ":" in ip else socket.AF_INET


def _reachable(ips):
    """The first address this PC has a way to, IPv4 first. Connecting a UDP socket only looks up the way: nothing is sent."""
    for ip in sorted(ips, key=lambda ip: ":" in ip):
        with socket.socket(_family(ip), socket.SOCK_DGRAM) as s:
            try:
                s.connect((ip, 443))
                return ip
            except OSError:
                pass
    raise OSError()


def _resolve(host):
    """Cancellable lookup on Windows. A blocking lookup can outlast Stop."""
    if os.name != "nt":
        return _reachable([x[4][0] for x in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)])
    import ctypes as ct
    from ctypes import wintypes as wt
    ws = ct.WinDLL("ws2_32")

    class Address(ct.Structure):
        _fields_ = [("flags", ct.c_int), ("family", ct.c_int), ("type", ct.c_int),
                    ("protocol", ct.c_int), ("length", ct.c_size_t), ("name", ct.c_void_p),
                    ("addr", ct.c_void_p), ("blob", ct.c_void_p), ("blob_size", ct.c_size_t),
                    ("provider", ct.c_void_p), ("next", ct.c_void_p)]

    class Overlapped(ct.Structure):
        _fields_ = [("internal", ct.c_size_t), ("high", ct.c_size_t),
                    ("offset", wt.DWORD * 2), ("event", wt.HANDLE)]

    ws.WSACreateEvent.restype = wt.HANDLE
    event = wt.HANDLE(ws.WSACreateEvent())
    if not event:
        raise OSError()
    op = Overlapped(event=event)
    hints = Address(family=socket.AF_UNSPEC)
    result, cancel = ct.POINTER(Address)(), wt.HANDLE()
    try:
        code = ws.GetAddrInfoExW(host, None, 0, None, ct.byref(hints), ct.byref(result),
                                None, ct.byref(op), None, ct.byref(cancel))
        if code == 997:  # WSA_IO_PENDING
            deadline = clock() + 5
            while ws.WSAWaitForMultipleEvents(1, ct.byref(event), False, 100, False) == 258:
                if _STOP.is_set() or clock() >= deadline or busy[0]():
                    ws.GetAddrInfoExCancel(ct.byref(cancel))
                    ws.WSAWaitForMultipleEvents(1, ct.byref(event), False, -1, False)
                    break
            code = ws.GetAddrInfoExOverlappedResult(ct.byref(op))
        _check()
        if code or not result:
            raise OSError()
        ips, entry = [], result
        while entry:
            family = entry.contents.family
            if family in (socket.AF_INET, socket.AF_INET6):
                at, size = (4, 4) if family == socket.AF_INET else (8, 16)
                ips.append(socket.inet_ntop(family, ct.string_at(entry.contents.addr + at, size)))
            entry = ct.cast(entry.contents.next, ct.POINTER(Address))
        return _reachable(ips)
    finally:
        if result:
            ws.FreeAddrInfoExW(result)
        ws.WSACloseEvent(event)


def _https():
    return http.client.HTTPSConnection(HOST, timeout=5, context=_tls)


connect = [_https]  # stand-ins replace both endpoints
_tls = None


class _Workers:
    """One phase owns its sockets. Interrupt blocking reads and writes before joining."""
    def __init__(self):
        self.end = threading.Event()
        self.threads = []
        self.sockets = set()
        self.lock = threading.Lock()
        self.errors = []

    def launch(self, fn, *args):
        def work():
            try:
                fn(*args)
            except Exception as e:
                if not self.end.is_set():
                    self.errors.append(e)
        t = threading.Thread(target=work, daemon=True, name="speed-" + fn.__name__)
        self.threads.append(t)
        t.start()
        return t

    @contextmanager
    def connection(self):
        c = connect[0]()
        with self.lock:
            if self.end.is_set():
                raise OSError()
            self.sockets.add(c)
        try:
            if isinstance(c, http.client.HTTPSConnection):
                # Make the socket visible to Stop before connect and the TLS handshake.
                c.sock = socket.socket(_family(_server), socket.SOCK_STREAM)
                c.sock.settimeout(5)
                c.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                c.sock.connect((_server, c.port))
                c.sock = _tls.wrap_socket(c.sock, server_hostname=c.host, do_handshake_on_connect=False)
                c.sock.do_handshake()
            yield c
        finally:
            with self.lock:
                self.sockets.discard(c)
            c.close()

    def wait(self, seconds):
        until = clock() + seconds
        while True:
            _check()
            if self.errors:
                raise self.errors[0]
            left = until - clock()
            if left <= 0:
                return
            _STOP.wait(min(.1, left))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.end.set()
        while any(t.is_alive() for t in self.threads):
            with self.lock:
                for c in self.sockets:
                    sock = c.sock
                    if sock:
                        try:
                            sock.shutdown(socket.SHUT_RDWR)
                            if os.name == "nt" and sock.fileno() >= 0:
                                socket.close(sock.detach())
                        except (OSError, ValueError):
                            pass
            for t in self.threads:
                if t.is_alive():
                    t.join(.01)


def _response(c):
    r = c.getresponse()
    if r.status != 200:
        r.close()
        raise _Told("The test server asked for a break. Try again in a few minutes."
                    if r.status in (403, 429) else f"The test server answered {r.status}. Try again later.")
    return r


def _probe(c):
    before = clock()
    c.request("GET", "/__down?bytes=0", headers={"Cache-Control": "no-cache"})
    with _response(c) as r:
        r.read(4096)
        ms = (clock() - before) * 1000
        timing = re.search(r"\bcfRequestDuration\s*;\s*dur=([\d.]+)", r.getheader("Server-Timing", ""), re.I)
        return max(0, ms - (float(timing[1]) if timing else 0))


def _idle(group, result, private):
    with group.connection() as c:
        _probe(c)
        if c.sock and isinstance(c.sock, ssl.SSLSocket):
            _update(protocol="HTTP/1.1 · " + c.sock.version())
        samples = []
        for i in range(16):
            before = clock()
            if group.end.is_set():
                return
            samples.append(_probe(c))
            time.sleep(max(0, .05 - (clock() - before)))
        result.update(ping=round(median(samples), 1),
                      jitter=round(statistics.mean(abs(a-b) for a, b in zip(samples, samples[1:])), 1))
        _update(**result)
        if not private and not group.end.is_set():
            try:
                c.request("GET", "/meta")
                with _response(c) as r:
                    data = json.loads(r.read(16384))
                _update(profile=dict(provider=data.get("asOrganization"), ip=data.get("clientIp"),
                                     place=", ".join(data[k] for k in ("city", "region", "country") if data.get(k))))
            except (OSError, http.client.HTTPException, _Told, ValueError, TypeError, AttributeError):
                pass


def _loss(group, result, key, count, gap, start, finished=None):
    result[key] = None
    pending = set()
    try:
        host, port = STUN
        if host == "stun.cloudflare.com":
            if connect[0] is not _https:
                return
            host = _resolve(host)
            start = max(start, clock())
        with socket.socket(_family(host), socket.SOCK_DGRAM) as s:
            s.connect((host, port))
            s.setblocking(False)
            sent = 0
            while not group.end.is_set():
                now = clock()
                if finished and finished.is_set() and sent < count:
                    count = sent
                if sent < count and now >= start + sent * gap:
                    token = os.urandom(12)
                    pending.add(token)
                    s.send(b"\x00\x01\x00\x00\x21\x12\xa4\x42" + token)
                    sent += 1
                if sent == count and (not pending or now >= start + count * gap + 1):
                    break
                due = start + sent * gap if sent < count else now + .05
                if select.select([s], [], [], max(0, min(.05, due - now)))[0]:
                    msg = s.recv(2048)
                    if len(msg) >= 20 and msg[:2] == b"\x01\x01" and msg[4:8] == b"\x21\x12\xa4\x42":
                        pending.discard(msg[8:20])
            if sent > len(pending):
                result[key] = round(100 * len(pending) / sent, 2)
    except OSError:
        pass


def route(ip):
    """Ask Windows for the route to the actual server. Keep the gateway address local."""
    if os.name != "nt" or not ip or ":" in ip:  # this Windows call only knows IPv4
        return "Unknown", None
    import ctypes as ct
    api = ct.WinDLL("iphlpapi")
    row = (ct.c_uint32 * 14)()
    if api.GetBestRoute(int.from_bytes(socket.inet_aton(ip), "little"), 0, row):
        return "Unknown", None
    interface = (ct.c_uint32 * 256)()
    interface[128] = row[4]  # MIB_IFROW starts with 256 WCHARs, then index and type
    link = "Unknown"
    if not api.GetIfEntry(interface):
        link = {6: "Ethernet", 71: "Wi-Fi", 23: "PPP", 131: "Tunnel"}.get(interface[129], "Other")
    gateway = row[3]

    def ping():
        api.IcmpCreateFile.restype = ct.c_void_p
        handle = ct.c_void_p(api.IcmpCreateFile())
        if handle.value == ct.c_void_p(-1).value:
            return None
        try:
            reply = (ct.c_uint32 * 32)()
            if api.IcmpSendEcho(handle, gateway, None, 0, None, reply, ct.sizeof(reply), 450) and not reply[1]:
                return reply[2]
        finally:
            api.IcmpCloseHandle(handle)

    return link, ping if gateway else None


def _gateway(group, ping, values, start, end, finished=None):
    while not group.end.wait(max(0, start - clock())) and clock() < end:
        if finished and finished.is_set():
            return
        value = ping()
        if value is not None:
            values.append(value)
        start = max(start + .25, clock() + .05)


def _hint(lag, local):
    if lag < 30:
        return "Clean"
    if local is None:
        return "Unknown"
    if local >= 30 and (lag - local < 30 or local >= lag * .7):
        return "Home"
    return "Provider" if local < 15 else "Both"


# Blip M3. Lower bounds for speed, strict upper bounds for delay and jitter.
_LIMITS = {
    "4K": {"down": (25, 10), "loss": (1, 3)},
    "Calls": {"down": (5, 2), "up": (3, 1), "ping": (150, 250), "lag": (60, 150),
              "jitter": (25, 50), "loss": (1, 2.5)},
    "Games": {"down": (5, 2), "up": (1, .5), "ping": (50, 90), "lag": (30, 60),
              "p95": (60, 120), "jitter": (15, 30), "loss": (0, 1)},
    "Remote": {"ping": (100, 200), "lag": (30, 80), "p95": (60, 150),
               "jitter": (20, 40), "loss": (.5, 1.5)}
}


def _rating(name, values):
    worst, reason = 0, ""
    for key, limits in _LIMITS[name].items():
        value = values.get(key)
        if value is None:
            continue
        if key in ("down", "up"):
            level = sum(value < bound for bound in limits)
            unit = "Mbps"
        elif key == "loss":
            level = sum(value > bound if name == "4K" or bound == 0 else value >= bound for bound in limits)
            unit = "%"
        else:
            level = sum(value >= bound for bound in limits)
            unit = "ms"
        if level > worst:
            worst, reason = level, f"{key} {value:g} {unit}"
    return ["Good", "Fair", "Poor"][worst], reason


def _score(r, gateways):
    for way, field in (("down", "loaded"), ("up", "up_loaded")):
        if r[field] is None:
            r["hint"] = "Unknown"
            r["caution"] = True
            return
        r[way + "_lag"] = round(max(0, r[field] - r["ping"]), 1)
    lag = max(r["down_lag"], r["up_lag"])
    tail = round(max(0, max(r["down_p95"], r["up_p95"]) - r["ping"]), 1)
    r["grade"] = ("A+", "A", "B", "C", "D", "F")[sum(lag >= x for x in (5, 30, 60, 200, 400))]
    r["tail_spike"] = tail >= 60 and tail > max(2.5 * lag, lag + 40)
    way = "up" if r["up_lag"] > r["down_lag"] else "down"
    local = None
    if gateways["ping"] and gateways[way]:
        local = max(0, median(gateways[way]) - median(gateways["ping"]))
    r["home_lag"] = local
    r["hint"] = _hint(lag, local)
    values = {**r, "lag": lag, "p95": tail}
    r["ratings"] = {name: _rating(name, values) for name in _LIMITS}


def _streams(mbps):
    return (2, 4, 6, 8, 12, 16)[sum(mbps >= n for n in (8, 100, 500, 1500, 3000))]


def _trimmed(rates):
    rates = sorted(rates)
    trim = len(rates) // 10
    return statistics.mean(rates[trim:len(rates)-trim]) if rates else 0


def _upload(acks, warm):
    """Slope of cumulative bytes confirmed by HTTP 200. Never count queued writes."""
    if not acks:
        return 0
    steady = [(t, n) for t, n in acks if t >= warm]
    if len(steady) < 4 or steady[-1][0] - steady[0][0] < .5:
        return acks[-1][1] * 8e-6 / max(.001, acks[-1][0])
    center = statistics.mean(t for t, n in steady)
    base = statistics.mean(n for t, n in steady)
    return sum((t-center)*(n-base) for t, n in steady) * 8e-6 / sum((t-center)**2 for t, n in steady)


def _summary(samples):
    if not samples:
        return None, None, None
    ordered = sorted(samples)
    pos = .95 * (len(ordered) - 1)
    i = int(pos)
    p95 = ordered[i] + (ordered[min(i+1, len(ordered)-1)] - ordered[i]) * (pos-i)
    return tuple(round(v, 1) for v in (median(ordered), p95, ordered[-1]))


def _loaded(group, tasks, samples, ready):
    # A slow answer occupies just one of six connections. Missed beats count as timeouts.
    warmed = False
    while not group.end.is_set():
        try:
            with group.connection() as c:
                _probe(c)
                warmed = True
                ready.set()
                while not group.end.is_set():
                    try:
                        slot = tasks.get(timeout=.05)
                    except queue.Empty:
                        continue
                    try:
                        samples[slot] = _probe(c)
                    finally:
                        tasks.task_done()
        except (_Told, OSError, http.client.HTTPException):
            if not warmed:
                ready.set()
                return
            if group.end.wait(.1):
                return


class _Transfer:
    def __init__(self, way, cap, hint):
        self.way, self.cap = way, cap
        self.lock = threading.Lock()
        self.wire = [0] * 16
        self.sent = self.confirmed = 0
        self.acks, self.faults = [], []
        self.rate = (100 if hint >= 2000 else 30) if way == "up" and hint >= 500 else 0
        self.payload = memoryview(os.urandom(1 << 20)) if way == "up" else None
        self.cpu = 0
        self.took = {}

    def line(self, group, index):
        tries, cpu = 0, time.thread_time()
        buf = bytearray(262144) if self.way == "down" else None
        try:
            while not group.end.is_set():
                before = self.wire[index]
                try:
                    with group.connection() as c:
                        while not group.end.is_set():
                            if self.way == "down":
                                if not self.download(group, index, c, buf):
                                    return
                            elif not self.upload(group, index, c):
                                return
                except _Told as e:
                    self.faults.append(e)
                    return
                except (OSError, http.client.HTTPException) as e:
                    tries = tries + 1 if before == self.wire[index] else 0
                    if tries >= 3:
                        self.faults.append(e)
                        return
                    if tries:
                        group.end.wait(.15)
        finally:
            with self.lock:
                self.cpu += time.thread_time() - cpu

    def reserve(self, size):
        with self.lock:
            n = min(size, self.cap - self.sent)
            self.sent += n
            return n

    def download(self, group, index, c, buf):
        factor = 5 if self.rate >= 1500 else 2 if self.rate >= 500 else 1
        size = self.reserve(PIECE["down"] * factor)
        if not size:
            return False
        c.request("GET", f"/__down?bytes={size}")
        left = size
        try:
            with _response(c) as r:
                while left and not group.end.is_set():
                    block = 8192 if self.rate < 8 else 65536 if self.rate < 100 else len(buf)
                    n = r.readinto(memoryview(buf)[:min(block, left)])
                    if not n:
                        raise OSError("short download")
                    self.wire[index] += n
                    left -= n
        finally:
            with self.lock:
                self.sent -= left
        return True

    def upload(self, group, index, c):
        tier = sum(self.rate >= n for n in (8, 30, 100, 300, 700, 1500, 3000))
        size = (128, 256, 512, 1024, 4096, 8192, 16384, 24576)[tier] * 1024
        # A slow line needs small pieces, or none is confirmed before the time is up. Each line starts small to show its pace.
        if self.took.get(index, 0 if self.rate else 9) > 2:
            size = 16384
        began = clock()
        size = self.reserve(min(PIECE["up"], size if index % 2 == 0 else size * 3 // 4))
        if not size:
            return False
        c.putrequest("POST", "/__up")
        c.putheader("Content-Type", "application/octet-stream")
        c.putheader("Content-Length", str(size))
        c.endheaders()
        left = size
        while left and not group.end.is_set():
            part = self.payload[:left]
            c.send(part)
            self.wire[index] += len(part)
            left -= len(part)
        if left:
            return False
        with _response(c) as r:
            r.read(65536)
            with self.lock:
                self.confirmed += size
                self.acks.append((clock() - self.start, self.confirmed))
                self.took[index] = clock() - began
        return True


def _phase(way, seconds, lag, limit, r, ping, gateways):
    up = way == "up"
    cap = {4: 500, 8: 1000, 12: 2000}[seconds] * 1_000_000 // (2 if up else 1)
    transfer = _Transfer(way, limit or cap, r.get("down", 0))
    beat = .1 if lag else .15
    tasks, samples, lines = queue.Queue(), [], []
    ticks, rates = [(0, 0)], []
    stages = ([.7, 1.8] + ([3] if seconds >= 8 else [])) if up else [.6, 1.6]
    warm = RAMP
    launches = []
    _update(phase=way, now=0, points=[], elapsed=0)
    with _Workers() as probes, _Workers() as traffic:
        ready = [threading.Event() for _ in range(6)]
        for event in ready:
            probes.launch(_loaded, probes, tasks, samples, event)
        transfer.start = clock()
        for i in range(4 if up and transfer.rate else 2):
            lines.append(traffic.launch(transfer.line, traffic, i))
        loss = None
        next_probe = RAMP
        while True:
            traffic.wait(max(0, min(ticks[-1][0] + .1, next_probe, seconds) - (clock() - transfer.start)))
            at = clock() - transfer.start
            while at >= next_probe and next_probe < seconds:
                samples.append(5000.)
                launches.append(next_probe)
                if tasks.empty() and any(e.is_set() for e in ready):
                    tasks.put(len(samples)-1)
                next_probe += beat
            if at < seconds and at - ticks[-1][0] < .095:
                continue
            total = transfer.confirmed if up else sum(transfer.wire)
            last, previous = ticks[-1]
            since, base = ticks[max(0, len(ticks)-8)]
            live = (total - base) * 8e-6 / max(.001, at - since)
            if last >= warm and at - last > .03:
                rates.append((total - previous) * 8e-6 / (at - last))
            ticks.append((at, total))
            if live:
                transfer.rate = live
            if not limit and live >= 1000:
                transfer.cap = 10_000_000_000
            if stages and at >= stages[0]:
                stage = stages.pop(0)
                count = _streams(live)
                if count > len(lines):
                    warm = max(warm, stage + .6)
                    rates.clear()
                    for i in range(len(lines), count):
                        lines.append(traffic.launch(transfer.line, traffic, i))
            if at >= RAMP and loss is None:
                loss = probes.launch(_loss, probes, r, way + "_loss", int((seconds-RAMP)*40), .025, clock(), traffic.end)
                if ping:
                    probes.launch(_gateway, probes, ping, gateways[way], clock(), transfer.start + seconds, traffic.end)
            recent = [x for x in samples if x != 5000]
            _update(now=round(live, 2), points=(_S["points"] + [round(live, 2)])[-120:],
                    elapsed=round(at, 1), progress=min(99, round((52 if up else 6) + 46*at/seconds)),
                    **{way + "_live": round(median(recent), 1) if recent else None})
            if at >= seconds or not any(t.is_alive() for t in lines):
                break
        traffic.close()
        until = clock() + 5
        while (tasks.unfinished_tasks or (loss and loss.is_alive())) and clock() < until:
            probes.wait(.025)
    samples = [v for t, v in zip(launches, samples) if t >= warm]
    if samples and all(v == 5000 for v in samples):
        samples.clear()
    rate = _upload(transfer.acks, warm) if up else _trimmed(rates)
    if not rate and total and not up:
        rate = total * 8e-6 / at
        r["caution"] = True
    if not rate:
        if transfer.faults:
            raise transfer.faults[0]
        raise _Told("The server didn't confirm any upload. Try again." if up else _OFFLINE)
    split = len(rates) * 3 // 4
    if at - warm < 2.5 or transfer.faults or (split and median(rates[split:]) > 1.4 * median(rates[:split])):
        r["caution"] = True
    # One core of client work is a caution, not a calibrated line rate.
    if transfer.cpu / at >= .9:
        r["cpu_limit"].append(way)
    loaded, tail, worst = _summary(samples)
    r.update({way: round(rate, 2), way + "_mb": round(total/1e6, 2), way + "_lines": len(lines),
              "up_loaded" if up else "loaded": loaded, way + "_p95": tail, way + "_max": worst})
    _update(**r)
    return sum(transfer.wire)


def _run(seconds, lag, private, limit):
    global _tls, _server
    error = ""
    try:
        _check()
        _server = None
        if connect[0] is _https:
            _server = _resolve(HOST)
            _tls = ssl.create_default_context()
        _check()
        link, ping = route(_server)
        _update(link=link)
        gateways = {key: [] for key in ("ping", "down", "up")}
        r = dict(seconds=seconds, lag=lag, caution=False, cpu_limit=[])
        count, gap = (2*UDP_COUNT, .015) if lag else (UDP_COUNT, .02)
        with _Workers() as group:
            idle = group.launch(_idle, group, r, private)
            udp = group.launch(_loss, group, r, "loss", count, gap, clock())
            if lag and ping:
                group.launch(_gateway, group, ping, gateways["ping"], clock(), clock()+count*gap)
            while idle.is_alive() or udp.is_alive():
                group.wait(.05)
            group.wait(0)
        moved = _phase("down", seconds, lag, limit * 500000, r, ping if lag else None, gateways)
        _check()
        moved += _phase("up", seconds, lag, limit * 500000, r, ping if lag else None, gateways)
        _score(r, gateways)
        r.update(t=time.time(), used=round(moved/1e6, 2))
        with _LOCK:
            _check()
            store.put("speed_log", [r, *_history()][:KEEP])
    except _Told as e:
        error = str(e)
    except (OSError, http.client.HTTPException):
        error = _OFFLINE
    except Exception:
        error = "Lanes couldn't finish or save the test. Try again."
    finally:
        _tls = None
        _update(running=False, phase="", stopped=_STOP.is_set(), error=error, progress=0 if error or _STOP.is_set() else 100)
