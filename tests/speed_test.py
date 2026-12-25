"""The internet speed test against a stand-in server on this PC that sends and takes data at a known pace.
Usage: py speed_test.py <lanes dir> <work dir>"""
import http.client, http.server, os, shutil, sys, threading, time
from pathlib import Path

WORK = Path(sys.argv[2]) / "speedtest"
shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True)
os.environ["LANES_HOME"] = str(WORK / "home")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import speed

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


DOWN, UP = 80, 40  # megabits a second
answer, pace, hits = [200], {"t": 0.0}, []
cut, refuse_at = [0], [0.0]  # drop each connection after this many bytes; refuse new requests from this moment
lock = threading.Lock()


def wait_turn(n, mbit):  # one pace for all connections together
    with lock:
        pace["t"] = max(pace["t"], time.monotonic()) + n * 8 / mbit / 1e6
        until = pace["t"]
    time.sleep(max(0, until - time.monotonic()))


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    log_message = lambda *a: None

    def do_GET(self):
        n = int(self.path.split("bytes=")[1].split("&")[0]); hits.append(self.path)
        if refuse_at[0] and time.monotonic() > refuse_at[0]:
            self.send_response(429); self.send_header("Content-Length", 0); self.end_headers(); return
        full = n
        self.send_response(answer[0]); self.send_header("Content-Length", n if answer[0] == 200 else 0); self.end_headers()
        while n > 0 and answer[0] == 200:
            if cut[0] and full - n >= cut[0]:
                self.close_connection = True; return
            m = min(n, 32768); wait_turn(m, DOWN)
            try: self.wfile.write(bytes(m))
            except OSError: return
            n -= m

    def do_POST(self):
        n = int(self.headers["Content-Length"])
        while n > 0:
            m = min(n, 32768); wait_turn(m, UP)
            if not self.rfile.read(m): return
            n -= m
        self.send_response(200); self.send_header("Content-Length", 0); self.end_headers()


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    handle_error = lambda *a: None


srv = Server(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
speed.connect[0] = lambda: http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=5)
speed.LONGEST, speed.RAMP = {"down": 5, "up": 5}, 1.5


def finish(limit=25):
    end = time.time() + limit
    while speed.state()["running"] and time.time() < end:
        time.sleep(.05)
    return speed.state()


s = speed.state()
check("nothing is sent before the button is pressed", not s["running"] and s["log"] == [] and not hits)
check("it starts", speed.start() == "")
check("a second press is told", speed.start() != "")
time.sleep(2.5)
s = speed.state()
check("the number moves while it runs", s["running"] and s["phase"] == "down" and s["now"] > 0 and len(s["points"]) > 3, s)
s = finish()
r = s["log"][0] if s["log"] else {}
check("download is right within 15%", abs(r.get("down", 0) - DOWN) < DOWN * .15, r)
check("upload is right within 25%", abs(r.get("up", 0) - UP) < UP * .25, r)
check("the delay is measured, at rest and under load", 0 < r.get("ping", 0) < 100 and r.get("loaded", 0) > 0, r)
check("the data it used is told", r.get("used", 0) > 20, r)
check("no address or place is kept", set(r) == {"t", "down", "up", "ping", "loaded", "used"}, r)

speed.start(); time.sleep(1.2); speed.stop(); s = finish(5)
check("Stop ends it and keeps no half result", not s["running"] and len(s["log"]) == 1, s)
answer[0] = 429
speed.start(); s = finish()
check("a busy test server is told in plain words", not s["running"] and "few minutes" in s["error"] and len(s["log"]) == 1, s["error"])
answer[0], cut[0] = 200, 1_000_000
speed.start(); s = finish()
check("connections the server drops are opened again", not s["error"] and len(s["log"]) == 2 and abs(s["log"][0]["down"] - DOWN) < DOWN * .15, (s["error"], s["log"][:1]))
cut[0], refuse_at[0], speed.PIECE["down"] = 0, time.monotonic() + 4.2, 1_000_000
speed.start(); s = finish()
check("a number already measured is kept when the server has had enough", not s["error"] and len(s["log"]) == 3 and abs(s["log"][0]["down"] - DOWN) < DOWN * .15, (s["error"], s["log"][:1]))
refuse_at[0] = 0.0
speed.connect[0] = lambda: http.client.HTTPConnection("127.0.0.1", 1, timeout=1)
speed.start(); s = finish()
check("no internet is told in plain words", not s["running"] and "internet" in s["error"], s["error"])
speed.busy[0] = lambda: True
check("not while a game is on", "game" in speed.start())
check("the time left on a 4K film: words for the number", speed.words(3) != speed.words(40) != speed.words(300))
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(not all(results))
