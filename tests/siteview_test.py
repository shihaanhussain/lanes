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


def instagram_cases():
    """Run the real page probe against a synthetic DOM. Never launch a site or read browser state."""
    import subprocess
    from types import SimpleNamespace
    from unittest.mock import patch
    post = "https://www.instagram.com/p/Ab_12-X/"
    video = "https://scontent.example.cdninstagram.com/v/clip.mp4?key=example"
    for kind in ("p", "tv", "reel"):
        canonical = post.replace("/p/", f"/{kind}/")
        assert siteview.instagram_post(canonical.replace("www.", "m.").rstrip("/")+"?ref=private#part") == canonical
    for bad in (None, 1, post+"extra", post+"%XY", post.replace("www.", "user@"),
                post.replace(".com/", ".com.invalid/"), post.replace("https:", "http:"),
                post.replace("p/Ab_12-X", "accounts/login"), post.replace(".com/", ".com:81/")):
        assert not siteview.instagram_post(bad)
    assert siteview.instagram_video(video)
    assert siteview.instagram_video(video.replace("cdninstagram.com", "fbcdn.net"))
    for bad in (None, "blob:"+video, video.replace("https:", "http:"), video+"&byte%73tart=0",
                video+"&byteend=32", video+"&Range=4-9", video+"%XX", video+"z"*2000,
                video.replace("clip", "seg-4"), video.replace(".mp4", ".m3u8"),
                video.replace("scontent", "user@scontent"), video.replace(".com/", ".com.fake/")):
        assert not siteview.instagram_video(bad)
    assert not siteview.pick({"url":post, "found":[video]})
    script = r"""
      const {SEEN,POST_ONLY,post,video}=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
      const vm=require('node:vm'), assert=require('node:assert/strict');
      const other=post.replace('Ab_12-X','OTHER'), ad=video.replace('clip','ad');
      function article(url, videos, sponsored=false){
        return {matches:()=>sponsored,querySelector:()=>null,
          querySelectorAll:key=>key==="video"?videos:[{href:url}]};
      }
      const chosen=article(post,[{currentSrc:video}]), suggestion=article(other,[{currentSrc:ad}]);
      function read(articles, meta=[], canonical=post, page=post, probe=SEEN){
        const document={querySelectorAll(key){
          if(key==="article")return articles;
          if(key==="video")return articles.flatMap(a=>a.querySelectorAll("video"));
          if(key.includes("canonical"))return canonical?[{href:canonical}]:[];
          if(key.includes("og:video"))return meta.map(content=>({content}));
          throw Error("Unexpected selector");
        }};
        return JSON.parse(vm.runInNewContext(probe,{URL,location:new URL(page),document})).postVideo;
      }
      assert.equal(read([suggestion,chosen]),video);
      assert.equal(read([suggestion]),"");
      assert.equal(read([chosen,chosen]),"");
      assert.equal(read([article(post,[{src:video},{src:ad}])]),"");
      assert.equal(read([article(post,[{src:video,mediaKeys:{}}])],[video]),"");
      assert.equal(read([article(post,[{src:ad}],true)],[ad]),"");
      assert.equal(read([chosen],[],other),"");
      assert.equal(read([],[video,video]),video);
      assert.equal(read([],[video,ad]),"");
      assert.equal(read([],[video],null),"");
      assert.equal(read([],[video],post,"https://example.org/login",POST_ONLY),"");
      const generic=JSON.parse(vm.runInNewContext(SEEN,{location:new URL("https://example.org/"),
        document:{querySelectorAll:()=>[],title:"Demo"},performance:{getEntriesByType:()=>[{name:video}],
        setResourceTimingBufferSize(){}}}));
      assert.deepEqual(generic.found,[video]);
    """
    subprocess.run(["node", "-e", script], input=json.dumps(dict(
        SEEN=siteview.SEEN, POST_ONLY=siteview._POST_ONLY, post=post, video=video)),
        text=True, check=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)

    def observe(*samples):
        rows = list(samples)
        window = SimpleNamespace(events=SimpleNamespace(closed=SimpleNamespace(is_set=lambda: not rows)),
                                 evaluate_js=lambda _: json.dumps(rows.pop(0)))
        with patch.object(siteview.time,"sleep"):
            return siteview.window(lambda _: window)(post+"?ref=private")

    selected = {"url":post+"?ref=private", "postVideo":video}
    result = observe({"url":"https://www.instagram.com/accounts/login/"}, selected)
    assert result["url"] == post and siteview.pick(result)[0]["url"] == video
    for last in ({"url":post}, {"url":post.replace("Ab","ab"), "postVideo":video},
                 {"url":"https://example.org/login", "found":[video]}):
        assert not siteview.pick(observe(selected, last))
    class BeforeLoad:
        def __iadd__(self, callback):
            self.fire = callback
            return self

    def finish(action):
        events = SimpleNamespace(closed=threading.Event(), before_load=BeforeLoad())
        samples = [json.dumps(selected)]
        destroyed = []
        clock = [0]

        def evaluate(_):
            if samples:
                return samples.pop()
            if action == "timeout":
                clock[0] = siteview.WAIT
                return json.dumps(selected)
            if action == "navigation":
                events.before_load.fire()
                events.closed.set()
                return json.dumps(selected)  # stale response from the prior page
            if action == "close":
                events.closed.set()
                raise RuntimeError("Window was destroyed")
            if action == "error":
                raise RuntimeError("Page unavailable")
            return action

        sleeps = []
        def sleep(_):
            sleeps.append(None)
            if len(sleeps) == 3:
                events.closed.set()

        window = SimpleNamespace(events=events, evaluate_js=evaluate, destroy=lambda: destroyed.append(True))
        with patch.object(siteview.time, "sleep", sleep), patch.object(siteview.time, "monotonic", lambda: clock[0]):
            result = siteview.window(lambda _: window)(post)
        assert bool(destroyed) == (action == "timeout")
        return siteview.pick(result)

    for action in (None, "null", "{", "[]", "{}", "error", "navigation", "timeout"):
        assert not finish(action), action
    assert finish("close")[0]["url"] == video
    assert siteview.pick(observe(selected, None, selected))[0]["url"] == video
    check("Instagram stale reads, navigation and timeout discard the clip while explicit close retains it", True)
    check("Instagram selected post, canonical metadata, ambiguity, protected media and navigation", True)


instagram_cases()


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
