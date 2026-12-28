"""The speed test on an awkward line: a crawling upload, and a network with no IPv4. All on 127.0.0.1 or stand-ins."""
import socket, sys, time
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
import speed

results = []
def check(name, ok, got=""):
    results.append(bool(ok))
    print("PASS" if ok else "FAIL", name, "" if ok else got, flush=True)

class Line:
    """An upload line that takes `rate` bytes a second, shared by nobody: the engine's own upload() writes to it."""
    def __init__(self, rate): self.rate, self.body = rate, 0
    def putrequest(self, *a): self.body = 0
    putheader = lambda self, *a: None
    endheaders = lambda self: None
    def send(self, part): self.body += len(part)

class Now:
    t = 0.0
def upload(rate, seconds=8, hint=5):
    """What is confirmed in time, on a pretend clock: each piece takes its size / rate."""
    Now.t = 0.0
    line, t = Line(rate), speed._Transfer("up", 10**9, hint)
    t.start = 0.0
    class Reply:
        def __enter__(self): Now.t += line.body / line.rate; return self
        def __exit__(self, *a): pass
        def read(self, n): return b""
    group = type("G", (), {"end": type("E", (), {"is_set": lambda self: Now.t >= seconds})()})()
    with patch.object(speed, "clock", lambda: Now.t), patch.object(speed, "_response", lambda c: Reply()):
        while Now.t < seconds and t.upload(group, 0, line):
            t.rate = t.confirmed * 8e-6 / max(.001, Now.t)
    done = [a for a in t.acks if a[0] <= seconds]
    return speed._upload(done, speed.RAMP), len(done)
for mbps in (.05, .1, .15, .4, 1, 5, 20):
    got, n = upload(mbps * 125000)
    check(f"an upload of {mbps} Mbps on one line is measured", n and abs(got - mbps) < mbps * .25, (round(got, 3), n))

tried = []
class Way:
    """A PC that only has IPv6."""
    def __init__(self, family, kind): self.family = family
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def connect(self, addr):
        tried.append(addr[0])
        if self.family == socket.AF_INET: raise OSError(10051, "unreachable")
with patch.object(speed.socket, "socket", Way):
    check("no way over IPv4: the IPv6 address is used", speed._reachable(["2001:db8::1", "192.0.2.1"]) == "2001:db8::1" and tried == ["192.0.2.1", "2001:db8::1"], tried)
    try: speed._reachable(["192.0.2.1"]); told = False
    except OSError: told = True
    check("no way at all is an error, not a wait", told)
class Both(Way):
    def connect(self, addr): pass
with patch.object(speed.socket, "socket", Both):
    check("a normal line keeps using IPv4, like the results before", speed._reachable(["2001:db8::1", "192.0.2.1"]) == "192.0.2.1")
check("the socket kind follows the address", (speed._family("192.0.2.1"), speed._family("2001:db8::1")) == (socket.AF_INET, socket.AF_INET6))
check("the home router is not guessed on IPv6", speed.route("2001:db8::1") == ("Unknown", None))
t0 = time.monotonic()
check("Windows' own lookup is read right", speed._resolve("localhost") in ("127.0.0.1", "::1"), "")
lists = []
with patch.object(speed, "_reachable", lambda found: lists.append(list(found)) or found[0]):
    speed._resolve("localhost")
want = {a[4][0] for a in socket.getaddrinfo("localhost", 443, type=socket.SOCK_STREAM)}
check("every address Windows gives is read, not just the first", lists and set(lists[0]) == want, (lists, want))
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
