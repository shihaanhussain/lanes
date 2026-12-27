"""Known rates and faults, entirely on loopback."""
import http.client, http.server, json, os, socket, sys, threading, time
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import speed, store

failed = []
def check(name, ok, info=""):
    if not ok:
        failed.append(name)
        print("FAIL", name, str(info)[:150])


DOWN, UP = 80, 40
pace = 0
lock = threading.Lock()
cut = refuse_at = ack_delay = 0
answer = 200
hits, probes = [], []
stall = threading.Event()
stall.set()


def wait_turn(n, mbit):
    global pace
    with lock:
        pace = max(pace, time.monotonic()) + n * 8 / mbit / 1e6
        until = pace
    time.sleep(max(0, until - time.monotonic()))


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    log_message = lambda *a: None

    def reply(self, n, status=200):
        self.send_response(status)
        self.send_header("Content-Length", str(n))
        self.send_header("Server-Timing", "edge;dur=3, cfRequestDuration;dur=20")
        self.end_headers()

    def do_GET(self):
        hits.append(self.path)
        if self.path == "/meta":
            body = b'{"asOrganization":"Example ISP","city":"Testville","clientIp":"192.0.2.1"}'
            self.reply(len(body))
            self.wfile.write(body)
            return
        n = int(self.path.split("bytes=")[1].split("&")[0])
        if answer != 200 or (refuse_at and time.monotonic() > refuse_at):
            self.reply(0, answer if answer != 200 else 429)
            return
        if not n:
            phase = speed._S["phase"]
            probes.append((phase, self.client_address, time.monotonic()))
            delay = {"ping": 12 + 6 * (len(probes) % 2), "down": 52, "up": 92}[phase]
            if phase == "down" and sum(p[0] == phase for p in probes) == 12:
                delay = 520
            stall.wait(3)
            time.sleep((delay + 20) / 1000)
        self.reply(n)
        full = n
        while n > 0:
            if cut and full - n >= cut:
                self.close_connection = True
                return
            m = min(n, 32768)
            wait_turn(m, DOWN)
            self.wfile.write(bytes(m))
            n -= m

    def do_POST(self):
        n = int(self.headers["Content-Length"])
        while n > 0:
            m = min(n, 32768)
            wait_turn(m, UP)
            if not self.rfile.read(m):
                return
            n -= m
        time.sleep(ack_delay)
        self.reply(0)


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 32
    daemon_threads = True
    handle_error = lambda *a: None


srv = Server(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
udp.bind(("127.0.0.1", 0))
udp.settimeout(.2)
blocked = False
done = threading.Event()


def stun():
    count = 0
    while not done.is_set():
        try:
            data, addr = udp.recvfrom(64)
        except TimeoutError:
            continue
        count += 1
        if not blocked and count % 5:
            udp.sendto(b"\x01\x01" + data[2:], addr)


threading.Thread(target=stun, daemon=True).start()
speed.connect[0] = lambda: http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=5)
speed.STUN = udp.getsockname()
speed.UDP_COUNT = 40
speed.LONGEST, speed.RAMP = {"down": 4, "up": 4}, 1.2
speed.route = lambda ip: ("Wi-Fi", lambda: {"ping": 3, "down": 5, "up": 65}[speed._S["phase"]])


def finish(limit=25):
    end = time.monotonic() + limit
    while speed.state()["running"] and time.monotonic() < end:
        time.sleep(.025)
    return speed.state()


s = speed.state()
check("nothing before Run", not s["running"] and s["log"] == [] and not hits)
check("it starts", speed.start() == "")
check("second press refused", speed.start() != "")
time.sleep(2.5)
s = speed.state()
check("live rate", s["running"] and s["phase"] == "down" and s["now"] > 0 and len(s["points"]) > 3, s)
s = finish()
r = s["log"][0] if s["log"] else {}
check("download within 15%", abs(r.get("down", 0) - DOWN) < DOWN * .15, r)
check("upload within 25%", abs(r.get("up", 0) - UP) < UP * .25, r)
check("data used", r.get("used", 0) > 20, r)
quiet = [p for p in probes if p[0] == "ping"]
check("one warm connection + 16 paced", len(quiet) == 17 and len({p[1] for p in quiet}) == 1
      and quiet[-1][2] - quiet[1][2] >= .73, len(quiet))
check("quiet 15 ms after server time", 12 <= r.get("ping", 0) <= 23, r.get("ping"))
check("jitter near 6 ms", 2 <= r.get("jitter", 0) <= 12, r.get("jitter"))
check("20% UDP loss", r.get("loss") == 20, r.get("loss"))
check("both directions", 50 <= r.get("loaded", 0) < 70 and 90 <= r.get("up_loaded", 0) < 110, r)
check("stalled probe retained", r.get("down_max", 0) >= 515 and 50 <= r.get("down_p95", 0), r)
check("score C", r.get("grade") == "C", r.get("grade"))
check("no private lookup", "/meta" not in hits)
speed.start()
time.sleep(.25)
speed.busy[0] = lambda: True
s = finish(.8)
check("game starting ends test", not s["running"] and "game" in s["error"], s["running"])
speed.stop()
finish()
check("game prevents start", "game" in speed.start())
speed.busy[0] = lambda: False
stall.clear()
speed.start()
time.sleep(1.3)
speed.stop()
s = finish(.9)
check("Stop ends work with no half result", not s["running"] and len(s["log"]) == 1 and
      not any(t.name.startswith("speed-") for t in threading.enumerate()), s)
stall.set()
answer = 429
speed.start()
s = finish()
check("busy server", "few minutes" in s["error"] and len(s["log"]) == 1, s["error"])
answer, cut, blocked = 200, 1_000_000, True
speed.start()
s = finish()
check("dropped lines reopened", not s["error"] and len(s["log"]) == 2 and abs(s["log"][0]["down"] - DOWN) < DOWN * .15, s["error"])
check("blocked UDP unknown", s["log"][0].get("loss", -1) is None)
cut, refuse_at, speed.PIECE["down"] = 0, time.monotonic() + 4.2, 1_000_000
speed.start()
s = finish()
check("late refusal keeps measured rate", not s["error"] and len(s["log"]) == 3 and abs(s["log"][0]["down"] - DOWN) < DOWN * .15, s["error"])
refuse_at = 0
ack_delay = 8
speed.start()
s = finish()
check("no upload without server confirmation", bool(s["error"]) and len(s["log"]) == 3, s["error"])
speed.connect[0] = lambda: http.client.HTTPConnection("127.0.0.1", 1, timeout=1)
speed.start()
s = finish()
check("offline", "internet" in s["error"], s["error"])
check("speed words", speed.words(3) != speed.words(40) != speed.words(300))
# Known boundaries and privacy.
check("grade limits", [speed._hint(75, v) for v in (None, 5, 35, 65)] == ["Unknown", "Provider", "Both", "Home"])
check("type 7 p95", speed._summary([1, 2, 3, 100]) == (2.5, 85.4, 100))
check("trim symmetric tails", speed._trimmed([0] + [10]*8 + [110]) == 10)
check("stream thresholds", [speed._streams(n) for n in (7, 8, 100, 500, 1500, 3000)] == [2, 4, 6, 8, 12, 16])
check("ack slope", abs(speed._upload([(n+.3, n*1000000) for n in range(1, 8)], 1.2) - 8) < .01)
for lag, grade in zip((4.9, 5, 30, 60, 200, 400), ("A+", "A", "B", "C", "D", "F")):
    row = dict(ping=10, jitter=0, loss=0, down=25, up=3, loaded=10, up_loaded=10+lag,
               down_p95=10, up_p95=110)
    speed._score(row, {"ping": [2], "up": [32], "down": [2]})
    check(f"grade {grade}", row["grade"] == grade, row)
    check("tail guard", row["tail_spike"] == (lag < 40))
    check("games p95", row["ratings"]["Games"][0] != "Good" and bool(row["ratings"]["Games"][1]))
check("4K inclusive", speed._rating("4K", {"down": 25, "loss": 1})[0] == "Good")
check("calls strict", speed._rating("Calls", {"loss": 1}) == ("Fair", "loss 1 %"))
check("remote strict", speed._rating("Remote", {"jitter": 40})[0] == "Poor")

speed.connect[0] = lambda: http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=5)
ack_delay = .1
legacy = dict(t=10, down=4, up=2, ping=30, loaded=50, used=9)
store.put("speed_log", [dict(legacy, t=i) for i in range(200)])
check("old rows load", speed.state()["log"][10] == legacy)
speed.start(4, False, False, 20)
s = finish()
check("opt-in only", s["profile"].get("provider") == "Example ISP" and hits.count("/meta") == 1, s["profile"])
check("byte cap", not s["error"] and s["log"][0]["used"] <= 20 and s["log"][0]["caution"], s["error"])
check("200 newest", len(s["log"]) == 200 and s["log"][-1]["t"] == 198)
check("delete exactly one", speed.delete(10) and not speed.delete(10) and len(speed.state()["log"]) == 199)
for kind in ("json", "csv"):
    file = Path(os.environ["LANES_HOME"]) / ("export." + kind)
    check("export count", speed.export(file, kind) == 199)
    data = file.read_text(encoding="utf-8")
    check("only measurements", all(x not in data for x in ("Testville", "Example ISP", "192.0.2", "profile")))
    if kind == "json":
        check("JSON round trip", json.loads(data) == speed.state()["log"])
    else:
        import csv
        check("CSV round trip", len(list(csv.DictReader(data.splitlines()))) == 199)

ack_delay = 0
blocked = False
speed.UDP_COUNT = 30
speed.start(4, True, True, 0)
s = finish(38)
row = s["log"][0]
check("12 second lag test", row.get("lag") and row.get("seconds")==12 and row.get("hint")=="Home", (s["error"],row))
check("matched gateway", row.get("home_lag")==62, row.get("home_lag"))
check("loss under load", all(abs((row.get(k) or 0)-20)<1.5 for k in ("down_loss","up_loss")), row)
check("no profile carried over", not s["profile"] and hits.count("/meta")==1)
check("no leftover work", not any(t.name.startswith("speed-") for t in threading.enumerate()))
# Stop under load, including when all upload workers are waiting on the server.
for stage in ("down","up"):
    before = len(speed.state()["log"])
    ack_delay = 3
    speed.start(4)
    deadline = time.monotonic() + 10
    while speed._S["phase"] != stage and time.monotonic() < deadline:
        time.sleep(.025)
    check("reached "+stage, speed._S["phase"] == stage)
    time.sleep(.5)
    start = time.monotonic()
    speed.stop()
    s = finish(.9)
    check("cancel "+stage, time.monotonic()-start < 1 and s["stopped"] and not s["running"] and
          len(s["log"]) == before and not any(t.name.startswith("speed-") for t in threading.enumerate()), s)
    finish()
done.set()
srv.shutdown()
sys.exit(bool(failed))
