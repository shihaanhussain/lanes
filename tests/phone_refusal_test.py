"""Force a rejected POST's body to arrive in a second TLS record before server shutdown."""
import http.client
import ipaddress
import os
from pathlib import Path
import select
import socket
import ssl
import sys
import threading
import time
from unittest.mock import patch

sys.path.insert(0, sys.argv[1])
import phone
assert os.environ.get("LANES_HOME") and phone.store.DB.parent == Path(os.environ["LANES_HOME"])
net = ipaddress.IPv4Interface("127.0.0.1/8")
server = phone._Server(net, 0, phone._tls("127.0.0.1"), None, None, None, None)
server.near = lambda address: address == "127.0.0.1"
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
ctx.check_hostname = False
ctx.verify_mode = ssl.CERT_NONE
dispatch = phone._Request.dispatch
shutdown = server.shutdown_request
observed = []

def gated(self, stream):
    try:
        return dispatch(self, stream)
    except phone._Refused as e:
        assert e.args[0] == 403
        rejected.set()
        # Once headers have been refused, the client sends a separate TLS record.
        if i % 2 == 0:
            assert select.select([self.request], [], [], 3)[0]
        raise

def closing(request):
    # The client keeps its end open until this point, so readability means unread data.
    observed.append(bool(request.pending() or select.select([request], [], [], 0)[0]))
    shutdown(request)
    closed.set()

server.shutdown_request = closing
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
failures = []
try:
    with patch.object(phone._Request, "dispatch", gated):
        for i in range(50):
            rejected, closed = threading.Event(), threading.Event()
            with ctx.wrap_socket(socket.create_connection(server.server_address, 5)) as client:
                client.sendall((f"POST /now HTTP/1.1\r\nHost: {server.host}\r\nOrigin: {server.origin}\r\n"
                                "Sec-Fetch-Site: cross-site\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n").encode())
                assert rejected.wait(4)
                try:
                    if i % 2:
                        time.sleep(.02)
                    client.sendall(b"{}")
                    assert closed.wait(4)
                    r = http.client.HTTPResponse(client)
                    r.begin()
                    assert r.status == 403 and r.read() == b"{}"
                except (OSError, http.client.HTTPException) as e:
                    failures.append((i, type(e).__name__, getattr(e, "winerror", None)))
                assert closed.wait(4)
finally:
    server.shutdown()
    server.server_close()
print("50 consecutive requests, unread at close", sum(observed), "lost replies", len(failures), failures[:3])
assert len(observed) == 50 and not any(observed) and not failures
