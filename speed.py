"""How fast the internet is, as fast.com shows it: one press, one number.

It moves plain data to and from Cloudflare's public speed test (speed.cloudflare.com) over several connections at once, only
after the button is pressed. Cloudflare sees this connection's internet address, as every website does. Lanes keeps the
numbers on this PC, never the address or a place."""
import http.client, os, socket, statistics, threading, time
import store

HOST = "speed.cloudflare.com"
connect = [lambda: http.client.HTTPSConnection(HOST, timeout=10)]  # tests put their own server here
busy = [lambda: False]  # set by lanes_app: a game is on
LINES = 6
LONGEST = {"down": 10, "up": 8}  # seconds; it ends sooner once the number stands still
RAMP = 2.0      # a connection starts slowly; that part isn't counted
PIECE = {"down": 25_000_000, "up": 8_000_000}
KEEP = 10
_LOCK = threading.Lock()
_S = {"running": False, "phase": "", "now": 0.0, "points": [], "error": "", "ping": 0, "down": 0.0, "up": 0.0}
_STOP = threading.Event()


class _Told(Exception):
    pass


def state():
    log = store.get("speed_log", [])
    with _LOCK:
        return {**_S, "points": list(_S["points"]), "log": log, "words": words(log[0]["down"]) if log else ""}


def words(mbps):
    """What a download speed is good for. Netflix asks for 15 megabits a second for one 4K stream."""
    return ("Enough for web pages and music. Video may stop to load." if mbps < 5 else
            "Enough for one HD film at a time." if mbps < 25 else
            "Enough for 4K film and video calls." if mbps < 100 else
            "Enough for several 4K films and big downloads at once.")


def start():
    """"" when it started, else why not."""
    if busy[0]():
        return "A game is on. Test when you've finished playing, or it will lag."
    with _LOCK:
        if _S["running"]:
            return "A test is already running."
        _S.update(running=True, phase="ping", now=0.0, points=[], error="", ping=0, down=0.0, up=0.0)
    _STOP.clear()
    threading.Thread(target=_run, daemon=True, name="speed").start()
    return ""


def stop():
    _STOP.set()


def _run():
    error = ""
    try:
        ping = _ping(8)
        with _LOCK:
            _S["ping"] = ping
        down, moved, loaded = _phase("down")
        up, more, _ = _phase("up")
        if not _STOP.is_set():
            r = {"t": time.time(), "down": down, "up": up, "ping": ping, "loaded": loaded, "used": round((moved + more) / 1e6)}
            store.put("speed_log", [r, *store.get("speed_log", [])][:KEEP])
    except _Told as e:
        error = str(e)
    except (OSError, http.client.HTTPException):
        error = "Lanes couldn't reach the test server. Check that the internet works, then try again."
    with _LOCK:
        _S.update(running=False, phase="", error="" if _STOP.is_set() else error)


def _ping(times, gap=0.05):
    """The usual time for one trip there and back, in milliseconds."""
    c, seen = connect[0](), []
    addr = (c.host, c.port)
    for _ in range(times):
        if _STOP.is_set():
            break
        t = time.perf_counter()
        socket.create_connection(addr, timeout=5).close()
        seen.append((time.perf_counter() - t) * 1000)
        time.sleep(gap)
    return max(1, round(statistics.median(seen))) if seen else 0


def _phase(way):
    """(megabits a second, bytes moved, delay meanwhile) for one direction."""
    moved, end, faults, slow = [0] * LINES, threading.Event(), [], []

    def line(n):
        tries = 0
        while not end.is_set():
            had = moved[n]
            try:
                return carry(n)
            except _Told as e:
                return faults.append(e)
            except (OSError, http.client.HTTPException) as e:  # the server drops a connection now and then: open another
                if moved[n] > had:
                    tries = 0
                    continue
                tries += 1
                if tries >= 3:
                    return faults.append(e)
                end.wait(0.2)

    def carry(n):
        c, buf = connect[0](), bytearray(262144)
        try:
            while not end.is_set():
                if way == "down":
                    c.request("GET", f"/__down?bytes={PIECE['down']}")
                    r = c.getresponse()
                    if r.status != 200:
                        raise _Told(_why(r.status))
                    while not end.is_set() and (got := r.readinto(buf)):
                        moved[n] += got
                else:
                    c.putrequest("POST", "/__up")
                    c.putheader("Content-Type", "application/octet-stream")
                    c.putheader("Content-Length", str(PIECE["up"]))
                    c.endheaders()
                    piece, left = os.urandom(65536), PIECE["up"]  # random, so nothing on the way can shrink it
                    while left > 0 and not end.is_set():
                        c.send(piece[:left])
                        moved[n] += min(left, len(piece))
                        left -= len(piece)
                    if left > 0:
                        return
                    r = c.getresponse()
                    r.read()
                    if r.status != 200:
                        raise _Told(_why(r.status))
        finally:
            c.close()

    def delay():  # how long a trip takes while the line is full
        while not end.wait(0.4):
            try:
                slow.append(_ping(1, 0))
            except OSError:
                pass

    with _LOCK:
        _S.update(phase=way, now=0.0, points=[])
    lines = [threading.Thread(target=line, args=(n,), daemon=True) for n in range(LINES)]
    for t in lines + ([threading.Thread(target=delay, daemon=True)] if way == "down" else []):
        t.start()
    t0, seen, rate = time.monotonic(), [(0.0, 0)], 0.0
    try:
        while not _STOP.wait(0.1):
            at, total = time.monotonic() - t0, sum(moved)
            seen.append((at, total))
            if faults and rate and at >= RAMP + 1.5:  # refused, but the number is there
                break
            if not any(t.is_alive() for t in lines):  # every line failed
                raise faults[0] if faults else OSError("cut off")
            back = next(s for s in seen if s[0] >= at - 1.0)
            live = (total - back[1]) * 8 / 1e6 / max(0.1, at - back[0])
            begin = next((s for s in seen if s[0] >= RAMP), None)
            if begin and at - begin[0] >= 0.5:
                rate = (total - begin[1]) * 8 / 1e6 / (at - begin[0])
            with _LOCK:
                _S["now"] = round(rate or live, 1)
                _S["points"] = (_S["points"] + [round(live, 1)])[-120:]
            if at >= LONGEST[way] or at >= RAMP + 4 and _steady(seen, at):
                break
    finally:
        end.set()
    if not _STOP.is_set() and not rate:
        raise faults[0] if faults else OSError("nothing came through")
    with _LOCK:
        _S[way] = round(rate, 1)
    return round(rate, 1), sum(moved), round(statistics.median(slow)) if slow else 0


def _steady(seen, at):
    """The last two seconds went as fast as the two before."""
    a, b = (next(s for s in seen if s[0] >= at - back) for back in (4, 2))
    first, second = (b[1] - a[1]) / (b[0] - a[0]), (seen[-1][1] - b[1]) / (at - b[0])
    return first > 0 and abs(second - first) < 0.03 * first


def _why(status):
    return ("The test server asked for a break after several tests. Try again in a few minutes." if status in (403, 429) else
            f"The test server had a problem (it answered {status}). Try again later.")
