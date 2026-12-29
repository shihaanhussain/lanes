"""The window's pages after an update, and the Update button's download, with stand-ins on this PC only.
Usage: py pages_test.py <lanes dir> <work dir>"""
import hashlib, http.server, io, os, shutil, sys, threading, urllib.request, zipfile
from pathlib import Path

WORK = Path(sys.argv[2]) / "pagestest"
shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True)
os.environ["LANES_HOME"] = str(WORK / "home")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import pagecache, updater
import webview.http as web

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


store = WORK / "store"
check("new install starts with sidebar", not pagecache.classic_home(store))
check("existing user without marker", pagecache.classic_home(store, True))
pagecache.fresh(store, "1.72.1")
check("legacy user keeps classic Home", pagecache.classic_home(store))
pagecache.fresh(store, "1.76.0")
check("new workspace stays on restart", not pagecache.classic_home(store, True))
old = store / "EBWebView" / "Default"
for d in ("Cache/Cache_Data", "Code Cache/js", "Local Storage"):
    (old / d).mkdir(parents=True)
    (old / d / "f").write_text("x")
pagecache.fresh(store, "2")
check("the pages kept from the last version go", not (old / "Cache").exists() and not (old / "Code Cache").exists())
check("the saved theme stays", (old / "Local Storage" / "f").exists())
(old / "Cache").mkdir()
pagecache.fresh(store, "2")
check("only once for each version", (old / "Cache").exists())
with open(old / "Cache" / "held", "w") as f:
    pagecache.fresh(store, "3")
    check("a file still in use doesn't stop Lanes", (old / "Cache" / "held").exists())
pagecache.fresh(store, "3")
check("and is tried again next time", not (old / "Cache").exists())
pagecache.fresh(WORK / "new pc", "3")
check("a first start is fine", (WORK / "new pc" / "lanes-pages.txt").exists())

(WORK / "www").mkdir()
(WORK / "www" / "index.html").write_text("hello")
free = __import__("socket").socket(); free.bind(("127.0.0.1", 0)); port = free.getsockname()[1]; free.close()
web.BottleServer.start_server([str(WORK / "www" / "index.html")], port)
for _ in range(50):
    try:
        r = urllib.request.urlopen(f"http://127.0.0.1:{port}/index.html", timeout=5)
        break
    except OSError:
        __import__("time").sleep(0.1)
check("the window is told not to keep pages", r.read() == b"hello" and r.headers.get("Cache-Control") == "no-store", dict(r.headers))


def pack(whole=True):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("Lanes-9.9.9-win64/app/build/setup_window.py", "")
        if whole:
            z.writestr("Lanes-9.9.9-win64/py/pythonw.exe", "")
    return b.getvalue()


FILES = {"/good.zip": pack(), "/half.zip": pack(False)}
FILES.update({k + ".sha256": hashlib.sha256(v).hexdigest().encode() for k, v in list(FILES.items())})
FILES["/bad.zip"], FILES["/bad.zip.sha256"] = b"changed on the way", FILES["/good.zip.sha256"]


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200); self.end_headers(); self.wfile.write(FILES[self.path])


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=srv.serve_forever, daemon=True).start()
L = f"http://127.0.0.1:{srv.server_port}"
rel = lambda n: {"version": "9.9.9", "url": f"{L}/{n}.zip", "sha_url": f"{L}/{n}.zip.sha256", "size": len(FILES[f"/{n}.zip"])}
ran = []
updater.subprocess = type("S", (), {"Popen": staticmethod(lambda a, **k: ran.append((a, k)))})


def go(n):
    try:
        updater.open_setup(rel(n), WORK / "up")
        return ""
    except ValueError as e:
        return str(e)


check("an address that isn't Lanes' own is refused", "address" in go("good") and not ran)
updater._TEST = True  # the stand-in site
updater._authenticate = lambda *args: None  # synthetic zip layout test; signatures tested separately
os.environ["PYTHONHOME"] = "x"
check("Setup opens through the Python inside the download", go("good") == "" and ran[0][0][0].endswith("pythonw.exe") and ran[0][0][-1].endswith("setup_window.py") and "PYTHONHOME" not in ran[0][1]["env"], ran)
check("the zip isn't left behind", not list((WORK / "up").glob("*.zip")))
ran.clear()
check("a changed download is refused", "checksum" in go("bad") and not ran)
check("so is one with parts missing", "complete" in go("half") and not ran)
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if all(results) else 1)
