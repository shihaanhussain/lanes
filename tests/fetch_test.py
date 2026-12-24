"""Downloads with a stand-in for yt-dlp, plus one real run against a web server this test starts on this PC. No website is used.
Usage: py fetch_test.py <lanes dir> <work dir>"""
import os, shutil, subprocess, sys, time
from pathlib import Path

WORK = Path(sys.argv[2]) / "fetchtest"
shutil.rmtree(WORK, ignore_errors=True)
os.environ["LANES_HOME"] = str(WORK / "home")
os.environ["LANES_DB"] = str(WORK / "home" / "lanes.db")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import fetch

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


def bad(u):
    try:
        fetch.check_url(u)
        return False
    except ValueError:
        return True


def wait(test, s=20):
    end = time.time() + s
    while time.time() < end and not test():
        time.sleep(0.05)
    return test()


D = WORK / "dl"
D.mkdir(parents=True)
check("links are checked", fetch.check_url(" https://example.com/v?a=1 ") == "https://example.com/v?a=1" and fetch.check_url("example.com/v") == "https://example.com/v")
check("other addresses are refused", all(map(bad, ("", None, "ftp://a.b/c", "file:///c:/x", "javascript:alert(1)", "http://localhost/x", "http://127.0.0.1/x",
      "http://192.168.1.1/x", "http://[::1]/x", "http://nas.local/x", "--exec calc", "https://a.b/c d", "https://a.b/" + "x" * 3000))))
check("the folder is kept", fetch.set_folder(str(D)) == "" and fetch.folder() == str(D) and fetch.set_folder("nope") != "" and fetch.folder() == str(D))

full, bare = {"ffmpeg": "C:/f/ffmpeg.exe", "js": {"node": "C:/n/node.exe"}}, {"ffmpeg": None, "js": {}}
o = lambda kind, t, fmt="": fetch.options({"kind": kind, "tools": t, "work": "W", "fmt": fmt or fetch.formats(kind, t["ffmpeg"])[0]}, print)
check("quality with ffmpeg", o("1080", full)["format"] == "bv*+ba/b" and o("1080", full)["format_sort"][0] == "res:1080" and o("best", full)["format_sort"][0] == "res")
check("each video format is asked for", all(o("best", full, f)["merge_output_format"] == f and o("best", full, f)["postprocessors"][0]["preferedformat"] == f for f in fetch.VIDEO))
check("each sound format is asked for", [o("sound", full, f)["postprocessors"][0]["preferredcodec"] for f in fetch.SOUND] == ["mp3", "mp3", "mp3", "m4a", "opus", "flac", "wav"]
      and o("sound", full, "mp3-320")["postprocessors"][0]["preferredquality"] == "320")
check("sound as the site has it is taken out, not converted", o("sound", full, "original")["postprocessors"][0]["preferredcodec"] == "best")
x = fetch.options({"kind": "best", "tools": full, "work": "W", "fmt": "mkv", "subs": "en", "tags": True}, print)
check("subtitles, tags and cover", x["subtitleslangs"] == ["en"] and [p["key"] for p in x["postprocessors"]] == ["FFmpegVideoRemuxer", "FFmpegEmbedSubtitle", "FFmpegMetadata", "FFmpegThumbnailsConvertor", "EmbedThumbnail"])
check("none of them unless asked", not {"writesubtitles", "writethumbnail"} & set(o("best", full)))
check("without ffmpeg nothing needs joining or converting", all("+" not in o(k, bare)["format"] and "postprocessors" not in o(k, bare) and "merge_output_format" not in o(k, bare) for k in fetch.KINDS))
every = [o(k, t, f) for k in fetch.KINDS for t in (full, bare) for f in fetch.formats(k, t['ffmpeg'])]
check("no logins, commands or loose certificates", not any(k in x for x in every for k in ("cookiefile", "cookiesfrombrowser", "username", "password", "usenetrc", "nocheckcertificate", "exec_cmd", "allow_unplayable_formats", "enable_file_urls")))
check("files stay in the job's own folder", all(x["paths"] == {"home": "W"} and x["noplaylist"] and x["windowsfilenames"] for x in every))
for msg, word in (("ERROR: [youtube] abc123XYZ_-: Private video. Sign in", "sign-in"), ("ERROR: Unsupported URL: https://x", "isn't supported"), ("This video is DRM protected", "copy-protected"),
                  ("[Errno 11001] getaddrinfo failed", "connection"), ("Requested format is not available", "quality"), ("[Errno 28] No space left on device", "full")):
    check("plain words: " + word, word in fetch.plain_error(msg), fetch.plain_error(msg))

# a stand-in worker
FAKE = WORK / "fake.py"
FAKE.write_text(r'''
import json, os, subprocess, sys, time
j = json.loads(sys.stdin.readline()); say = lambda **k: print(json.dumps(k), flush=True)
u = j["url"]
if j["do"] == "probe": say(ok=True, list=False, title="T"); sys.exit()
f = os.path.join(j["work"], "clip.mp4"); open(f, "wb").write(b"x" * 1000)
say(pct=50, speed=1, eta=1, size=1000)
if "slow" in u:
    c = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]); open(os.path.join(os.environ["LANES_HOME"], "child"), "w").write(str(c.pid)); time.sleep(60)
if "crash" in u: sys.exit(5)
if "fail" in u: say(ok=False, error="No luck."); sys.exit()
if "outside" in u: say(done=True, title="x", file=os.environ["LANES_HOME"] + "\\lanes.db"); sys.exit()
say(done=True, title="A clip", file=f)
''', encoding="utf-8")
real = fetch._start


def fake(job):
    import json
    p = subprocess.Popen([sys.executable, "-B", str(FAKE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8", creationflags=0x08000000)
    p.stdin.write(json.dumps(job) + "\n"); p.stdin.flush()
    return p


fetch._start = fake
job = lambda u: next(j for j in fetch.state()["jobs"] if j["url"] == u)
idle = lambda: all(j["state"] not in ("waiting", "running") for j in fetch.state()["jobs"])
B = "https://example.com/"
check("a link is looked up", fetch.probe(B + "v")["title"] == "T" and "error" in fetch.probe("file:///c:/x"))
for n in ("one", "two", "crash", "fail", "outside"):
    fetch.add(B + n, "best")
check("the same download isn't queued twice", fetch.add(B + "outside", "best") != "" and fetch.add(B + "one", "4k") != "")
fetch.tools, keep = lambda: bare, fetch.tools
check("a format this PC can't make is refused", "ffmpeg" in fetch.add(B + "z", "sound", "", "mp3-320") and fetch.add(B + "z", "best", "", "exe") == "Pick a format.")
check("odd subtitle languages are refused", all(fetch.add(B + "z", "best", "", "", s) for s in (".*", "en,es", "all;", "a" * 40)))
fetch.tools = keep
check("the queue runs to its end", wait(idle, 40))
check("finished files get free names", sorted(p.name for p in D.iterdir()) == ["clip (2).mp4", "clip.mp4"], list(D.iterdir()))
check("a crash and an error are told", job(B + "crash")["state"] == "failed" and job(B + "fail")["error"] == "No luck.")
check("a file outside the job's folder is never moved", job(B + "outside")["state"] == "failed" and Path(os.environ["LANES_DB"]).exists())
old = D / ".lanes-0123456789ab"; old.mkdir(); (old / "part").write_text("x"); os.utime(old, (1, 1))
mine = D / ".lanes-notes"; mine.mkdir(); os.utime(mine, (1, 1))
fetch.add(B + "slow", "best")
child = Path(os.environ["LANES_HOME"]) / "child"
wait(lambda: child.exists() and child.read_text())
check("old part files are cleared, other folders kept", not old.exists() and mine.exists())
import psutil
pid = int(child.read_text())
check("cancel works", fetch.cancel(job(B + "slow")["id"]) and wait(idle) and job(B + "slow")["state"] == "cancelled")
check("cancel ends the helper it started and clears part files", wait(lambda: not psutil.pid_exists(pid)) and wait(lambda: len(list(D.glob(".lanes-*"))) == 1))
child.unlink()
for n in ("slow1", "slow2", "slow3", "slow4"):
    fetch.add(B + n, "best")
wait(lambda: sum(j["state"] == "running" for j in fetch.state()["jobs"]) == 3); time.sleep(0.5)
check("three run at once, the fourth waits", [job(B + n)["state"] for n in ("slow1", "slow2", "slow3", "slow4")] == ["running"] * 3 + ["waiting"])
for n in ("slow4", "slow1", "slow2", "slow3"):
    fetch.cancel(job(B + n)["id"])
check("each is cancelled on its own", wait(idle) and wait(lambda: not fetch._RUN["procs"]))
fetch.busy[0] = lambda: True
fetch.add(B + "held", "best"); time.sleep(0.6)
check("a new download waits for the game to end", fetch.state()["held"] and job(B + "held")["state"] == "waiting")
check("closing Lanes ends the queue", fetch.stop() is None and idle())
fetch.busy[0] = lambda: False
fetch.forget(job(B + "one")["id"])
check("removing an entry keeps the file", (D / "clip.mp4").exists() and all(j["url"] != B + "one" for j in fetch.state()["jobs"]))

# the real yt-dlp process, against this PC only
import functools, http.server, threading, wave
(WORK / "www").mkdir()
with wave.open(str(WORK / "www" / "tone.wav"), "wb") as w:
    w.setparams((1, 2, 8000, 0, "NONE", "")); w.writeframes(b"\0\1" * 8000)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(WORK / "www")))
threading.Thread(target=srv.serve_forever, daemon=True).start()
fetch._start, fetch.check_url = real, lambda u: u
L = f"http://127.0.0.1:{srv.server_port}/tone.wav"
check("the bundled yt-dlp has a version", fetch.version())
check("yt-dlp looks up a real file", fetch.probe(L).get("title") == "tone", fetch.probe(L))
fetch.tools = lambda: bare  # the same on every PC
fetch.add(L, "sound")
wait(idle, 40)
check("yt-dlp saves it", job(L)["state"] == "done" and os.path.getsize(job(L)["file"]) == os.path.getsize(WORK / "www" / "tone.wav"), job(L))
check("a missing page is told in plain words", "error" in fetch.probe(L + "x"))
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
