"""Open the site: a stand-in page played in a real hidden window, served from this PC only.
Usage: py siteview_test.py <lanes dir> <work dir>"""
import http.server, json, os, shutil, sys, threading, time
from pathlib import Path

WORK = Path(sys.argv[2]) / "siteviewtest"
shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True)
os.environ["LANES_HOME"] = str(WORK / "home")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import fetch, siteview, store

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


A = "https://cdn.example.com/"
seen = {"title": " My clip ", "url": "https://site.example.com/v/1", "found": [A + "ad.mp4?x=1", A + "ad.mp4?x=2", A + "v/master.m3u8?t=9", A + "v/seg-12.mp4", A + "v/chunk/3.m4a", A + "p.js", "http://192.168.0.1/cam.mp4"]}
got = siteview.pick(seen)
check("whole streams come first, each file once", [x["url"] for x in got][:2] == [A + "v/master.m3u8?t=9", A + "ad.mp4?x=1"], got)
check("pieces of a stream and other files are left out", len(got) == 3, got)
check("one file gets the page's title", siteview.pick({"title": " My clip ", "found": [A + "a.mp4"]})[0]["title"] == "My clip")
check("without a window it says so", "window" in fetch.watch("https://site.example.com/v/1")["error"])
siteview.opener[0] = lambda u: seen
r = fetch.watch("https://site.example.com/v/1")
check("the page's own files are listed, never the home network's", len(r["items"]) == 2 and r["ref"] == seen["url"], r)
siteview.opener[0] = lambda u: {"title": "", "url": u, "found": []}
check("a page that played nothing says what to do", "play the video" in fetch.watch("https://site.example.com/v/1")["error"])

store.put("dl_folder", str(WORK))
fetch._manage = lambda: None
check("the page goes with the download", fetch.add(A + "a.mp4", "best", "t", ref="https://site.example.com/v/1") == "" and fetch.JOBS[0]["ref"] == "https://site.example.com/v/1")
check("a made-up page is refused", fetch.add(A + "b.mp4", ref="file:///c:/x") != "" and len(fetch.JOBS) == 1)
o = fetch.options({"tools": {"ffmpeg": None, "js": {}}, "kind": "best", "work": ".", "ref": "https://site.example.com/v/1"}, None)
check("the site is told which page it was", o["http_headers"] == {"Referer": "https://site.example.com/v/1"})
rows = store.get("dl_jobs")
rows[0].pop("ref")  # as an older Lanes saved it
store.put("dl_jobs", rows)
fetch.JOBS.clear()
fetch._RUN["loaded"] = False
fetch._load()
check("the list from an older Lanes still loads", len(fetch.JOBS) == 1 and fetch.JOBS[0]["ref"] == "", fetch.JOBS)


played = threading.Event()


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if "index.m3u8" in self.path:
            played.set()
        self.send_response(200)
        self.send_header("Content-Type", "text/html" if self.path == "/" else "application/octet-stream")
        self.end_headers()
        self.wfile.write(b"<title>Played here</title><script>setTimeout(()=>fetch('/live/index.m3u8?key=1'),900)</script>" if self.path == "/" else b"x")


import webview
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
threading.Thread(target=srv.serve_forever, daemon=True).start()
home, out = webview.create_window("home", html="x", hidden=True), {}


def user():
    made = []
    go = siteview.window(lambda a: made.append(webview.create_window("site", a, hidden=True, focus=False)) or made[0])
    threading.Thread(target=lambda: (played.wait(40), time.sleep(3), made[0].destroy()), daemon=True).start()  # the user closes it after watching
    t = time.monotonic()
    out.update(go(f"http://127.0.0.1:{srv.server_port}/"), took=time.monotonic() - t)
    home.destroy()


threading.Timer(80, lambda: os._exit(1)).start()
webview.start(user, private_mode=True)
check("a real window sees what the page played, until it is closed", out.get("title") == "Played here" and any("/live/index.m3u8?key=1" in u for u in out["found"]) and out["took"] < 45, out)
print(f"\n{sum(results)}/{len(results)} passed")
sys.stdout.flush()
os._exit(0 if all(results) else 1)
