"""Measure the speed client separately from the loopback server."""
import http.client, http.server, json, multiprocessing, os, sys, threading, time
from pathlib import Path


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    data = bytes(1 << 20)
    log_message = lambda *a: None

    def reply(self, n):
        self.send_response(200)
        self.send_header("Content-Length", str(n))
        self.end_headers()

    def do_GET(self):
        n = int(self.path.split("=")[-1])
        self.reply(n)
        while n:
            k = min(n, len(self.data))
            self.wfile.write(self.data[:k])
            n -= k

    def do_POST(self):
        n = int(self.headers["Content-Length"])
        buf = bytearray(1 << 20)
        while n:
            got = self.rfile.readinto(memoryview(buf)[:n])
            if not got:
                return
            n -= got
        self.reply(0)


def serve(pipe):
    class Server(http.server.ThreadingHTTPServer):
        request_queue_size = 64
        handle_error = lambda *a: None
    with Server(("127.0.0.1", 0), Handler) as srv:
        pipe.send(srv.server_port)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        pipe.recv()
        srv.shutdown()


if __name__ == "__main__":
    sys.path.insert(0, sys.argv[1])
    import speed
    parent, child = multiprocessing.Pipe()
    server = multiprocessing.Process(target=serve, args=(child,), daemon=True)
    server.start()
    port = parent.recv()
    speed.connect[0] = lambda: http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    speed.STUN = ("127.0.0.1", port)
    report = {}
    r = dict(caution=False, cpu_limit=[])
    try:
        for way in ("down", "up"):
            speed._update(phase=way)
            start, cpu = time.monotonic(), time.process_time()
            moved = speed._phase(way, 4, False, 50_000_000_000, r, None, {})
            wall = time.monotonic() - start
            report[way] = dict(Gbps=r[way]/1000, cores=round((time.process_time()-cpu)/wall, 3),
                               seconds=round(wall, 3), MB=moved/1e6, streams=r[way+"_lines"],
                               limited=way in r["cpu_limit"])
            assert r[way] > 0
        if os.getenv("LANES_SPEED_REPORT"):
            Path(os.environ["LANES_SPEED_REPORT"]).write_text(json.dumps(report, indent=2))
        print(report)
    finally:
        parent.send("stop")
        server.join(5)
