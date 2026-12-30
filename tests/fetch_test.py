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
check("without ffmpeg nothing needs joining or converting", all("+" not in o(k, bare)["format"] and "postprocessors" not in o(k, bare) and "merge_output_format" not in o(k, bare) for k in fetch.KINDS - {"file"}))
every = [o(k, t, f) for k in fetch.KINDS - {"file"} for t in (full, bare) for f in fetch.formats(k, t['ffmpeg'])]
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
if j["do"] == "page": say(ok=True, url=u, title="P", items=[] if "none" in u else [{"url": u + "/a.pdf", "title": "a.pdf", "type": "Documents"}], total=1); sys.exit()
if j["do"] == "same": say(ok=True, same="other" not in u); sys.exit()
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
check("a page on this PC is refused", "error" in fetch.page("file:///c:/x"))
check("a link is looked up", fetch.probe(B + "v")["title"] == "T" and "error" in fetch.probe("file:///c:/x"))
for n in ("one", "two", "crash", "fail", "outside"):
    fetch.add(B + n, "best")
fetch.add(B + "later", "best", at=time.time() + 3600)  # not due yet, so it can't finish before the next line
check("the same download isn't queued twice", fetch.add(B + "later", "best") != "" and fetch.add(B + "one", "4k") != "")
fetch.cancel(job(B + "later")["id"])
fetch.tools, keep = lambda: bare, fetch.tools
check("a format this PC can't make is refused", "ffmpeg" in fetch.add(B + "z", "sound", "", "mp3-320") and fetch.add(B + "z", "best", "", "exe") == "Pick a format.")
check("odd subtitle languages are refused", all(fetch.add(B + "z", "best", "", "", s) for s in (".*", "en,es", "all;", "a" * 40)))
fetch.tools = keep
check("the queue runs to its end", wait(idle, 40))
check("finished files get free names", sorted(p.name for p in D.iterdir() if p.is_file()) == ["clip (2).mp4", "clip.mp4"], list(D.iterdir()))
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
check("cancel ends the helper it started and clears part files", wait(lambda: not psutil.pid_exists(pid)) and wait(lambda: not (D / f".lanes-{job(B + 'slow')['id']}").exists()))
child.unlink()
for n in ("slow1", "slow2", "slow3", "slow4"):
    fetch.add(B + n, "best")
wait(lambda: sum(j["state"] == "running" for j in fetch.state()["jobs"]) == 3); time.sleep(0.5)
check("three run at once, the fourth waits", [job(B + n)["state"] for n in ("slow1", "slow2", "slow3", "slow4")] == ["running"] * 3 + ["waiting"])
for n in ("slow4", "slow1", "slow2", "slow3"):
    fetch.cancel(job(B + n)["id"])
check("each is cancelled on its own", wait(idle) and wait(lambda: not fetch._RUN["procs"]))
wait(lambda: not fetch._RUN["manager"])  # a round that is already going has asked about games
fetch.busy[0] = lambda: True
fetch.add(B + "held", "best"); time.sleep(0.6)
check("a new download waits for the game to end", fetch.state()["held"] and job(B + "held")["state"] == "waiting")
fetch.busy[0] = lambda: False
fetch.cancel(job(B + "held")["id"])
fetch._WAKE.set(); wait(lambda: not fetch._RUN["manager"])


def again():
    """Lanes closes and opens again."""
    fetch.stop()
    fetch.JOBS.clear(); fetch._RUN.update(loaded=False)
    fetch.start()


sent = lambda: list(fetch._RUN["sent"].values())
parts = lambda u: (D / f".lanes-{job(u)['id']}").exists()
S1 = B + "slow-p"
fetch.add(S1, "best"); wait(lambda: job(S1)["pct"] == 50)
check("pause stops it and keeps what it has", fetch.pause(job(S1)["id"]) and wait(lambda: not fetch._RUN["threads"]) and job(S1)["state"] == "paused" and parts(S1) and job(S1)["pct"] == 50)
again()
check("a paused one stays paused after Lanes opens again", job(S1)["state"] == "paused" and parts(S1) and not fetch._RUN["threads"])
check("resume carries on", fetch.resume(job(S1)["id"]) and wait(lambda: job(S1)["state"] == "running" and fetch._RUN["procs"]))
again()
check("a running one carries on after Lanes opens again", wait(lambda: job(S1)["state"] == "running" and parts(S1)))
check("the same link isn't added twice while one is live", "already" in fetch.add(S1, "best"))
wait(lambda: fetch._RUN["procs"])
check("limits are checked", fetch.set_prefs(5, "slow") and not fetch.set_prefs(3, "slow") and not fetch.set_prefs(5, "x"))
check("the speed limit reaches it", wait(lambda: sent() == [5_000_000]), sent())
fetch.add(S1 + "2", "best")
check("two downloads share the limit", wait(lambda: sent() == [2_500_000] * 2), sent())
fetch.busy[0] = lambda: True
check("a game slows them", wait(lambda: sent() == [500_000] * 2) and fetch.state()["held"], sent())
fetch.set_prefs(0, "pause")
check("or stops them until it ends", wait(lambda: not fetch._RUN["threads"]) and job(S1)["state"] == "waiting" and parts(S1))
fetch.busy[0] = lambda: False
check("and then they carry on", wait(lambda: len(fetch._RUN["procs"]) == 2))
fetch.set_prefs(0, "off"); fetch.busy[0] = lambda: True
fetch.add(B + "in-game", "best")
check("or a game changes nothing", wait(lambda: job(B + "in-game")["state"] == "done") and not fetch.state()["held"])
fetch.busy[0] = lambda: False
for u in (S1, S1 + "2"):
    fetch.cancel(job(u)["id"])
check("cancel clears the part files", wait(lambda: not fetch._RUN["threads"]) and not parts(S1) and not parts(S1 + "2"))
fetch.add(S1 + "3", "best"); wait(lambda: job(S1 + "3")["pct"]); fetch.pause(job(S1 + "3")["id"]); wait(lambda: not fetch._RUN["threads"])
check("so does cancelling a paused one", fetch.cancel(job(S1 + "3")["id"]) and not parts(S1 + "3"))
fetch.add(B + "later", "best", at=time.time() + 3600); time.sleep(0.4)
check("a later one waits for its time", job(B + "later")["state"] == "waiting" and "week" in fetch.add(B + "z", "best", at=time.time() + 9e6) and "week" in fetch.add(B + "z", "best", at=5))
again()
check("its time is kept", job(B + "later")["at"] > time.time() + 3000)
check("start now works", fetch.resume(job(B + "later")["id"]) and wait(lambda: job(B + "later")["state"] == "done"))
check("a failed one keeps its part files to carry on", parts(B + "fail") and fetch.resume(job(B + "fail")["id"]) and wait(lambda: job(B + "fail")["state"] == "failed"))
x = job(B + "fail")["id"]; fetch.forget(x)
check("removing it clears them", not (D / f".lanes-{x}").exists())
rows = fetch.store.get("dl_jobs"); good = rows[0]
fetch.stop()
fetch.store.put("dl_jobs", [5, {}, None, {**good, "id": "../../x"}, {**good, "kind": "calc"}, {**good, "folder": "x"}, {**good, "url": "file:///c:/x"}, {**good, "fmt": "--exec"}, {**good, "state": "x"}, good])
fetch.JOBS.clear(); fetch._RUN.update(loaded=False); fetch.start()
check("a damaged list keeps only what is sound", [j["id"] for j in fetch.JOBS] == [good["id"]])
fetch.stop(); fetch.store.put("dl_jobs", rows); fetch.JOBS.clear(); fetch._RUN.update(loaded=False); fetch.start()
fetch.set_prefs(0, "slow")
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
# after the last download, and the extras on a finished or stopped one
import hashlib
fetch._start = fake
fetch.busy[0], fetch.GRACE = (lambda: False), 0.6
down, shown, told = [], [], []
fetch.power[0], fetch.warn[0], fetch.can_sleep = (lambda w: down.append(w) or "It said no."), (lambda: shown.append(1)), (lambda: False)
for j in list(fetch.JOBS):
    fetch.cancel(j["id"]); fetch.forget(j["id"])
wait(lambda: not fetch._RUN["threads"])
check("only what this PC can do is offered", not fetch.set_after("sleep") and not fetch.set_after("format") and fetch.set_after("off") and not fetch.state()["sleep"])
fetch.add(B + "p1"); fetch.add(B + "slowp")
wait(lambda: job(B + "p1")["state"] == "done"); time.sleep(0.9)
check("it waits for every download", not down and fetch.state()["after"] == "off")
fetch.cancel(job(B + "slowp")["id"]); wait(lambda: not fetch._RUN["threads"]); time.sleep(0.9)
check("cancelling the last one doesn't turn the PC off", not down and not shown)
fetch.add(B + "p2")
check("a countdown shows first", wait(lambda: fetch.state()["power"]) and fetch.state()["power"]["what"] == "off" and shown and not down)
fetch.stay_on(); time.sleep(0.9)
check("Cancel keeps the PC on, and it is asked for each time", not down and not fetch.state()["power"] and fetch.state()["after"] == "")
fetch.set_after("off"); fetch.add(B + "p3"); wait(lambda: fetch.state()["power"]); fetch.add(B + "slowq"); time.sleep(1)
check("a download added meanwhile keeps it on", not down)
fetch.cancel(job(B + "slowq")["id"]); wait(lambda: not fetch._RUN["threads"])
fetch.set_after("off"); fetch.add(B + "p4"); wait(lambda: fetch.state()["power"]); fetch.busy[0] = lambda: True; time.sleep(1)
check("so does a game", not down)
fetch.busy[0] = lambda: False
fetch.set_after("off"); fetch.add(B + "p5")
check("otherwise it happens, once, and a refusal is told", wait(lambda: down == ["off"], 5) and wait(lambda: told.append(fetch.state()["why"]) or any(told)) and [t for t in told if t] == ["It said no."] and fetch.state()["why"] == "", (down, told))
d = job(B + "p5")
sums = [hashlib.new(n, Path(d["file"]).read_bytes()).hexdigest() for n in ("md5", "sha1", "sha256", "sha384", "sha512")]
check("every usual checksum is understood", all(fetch.verify(d["id"], f"  {s.upper()} *{Path(d['file']).name}")["ok"] for s in sums), sums)
check("a wrong one, no checksum and a missing file are told", "not match" in fetch.verify(d["id"], "0" * 64)["said"] and "isn't a checksum" in fetch.verify(d["id"], "hello")["said"]
      and "any more" in fetch.verify("0" * 12, sums[2])["said"])
pages = [fetch.page(x) for x in (B + "docs", B + "none")]
check("a page's files are asked for", pages[0].get("items") and "error" in pages[1], pages)
fetch.add(B + "slowfile", "file"); wait(lambda: job(B + "slowfile")["pct"] == 50)
f = job(B + "slowfile")["id"]
check("a new link needs a stopped download", "Pause" in fetch.relink(f, B + "slownew"))
fetch.pause(f); wait(lambda: not fetch._RUN["threads"])
check("a link to another file is refused and changes nothing", "saved bytes" in fetch.relink(f, B + "other") and job(B + "slowfile")["state"] == "paused")
check("the right one carries on in the same part files", fetch.relink(f, B + "slownew") == "" and job(B + "slownew")["id"] == f and wait(lambda: job(B + "slownew")["state"] == "running") and (D / f".lanes-{f}").is_dir())
fetch.cancel(f); wait(lambda: not fetch._RUN["threads"])
fetch.add(B + "slowvid"); v = job(B + "slowvid")["id"]; fetch.pause(v)
check("a video has no new link", "Pause" in fetch.relink(v, B + "x"))
fetch.cancel(v)
for j in list(fetch.JOBS):
    fetch.forget(j["id"])
fetch._start = real
check("the bundled yt-dlp has a version", fetch.version())
check("yt-dlp starts in its own process", fetch._ask({"do": "trial", "lib": ""}, 60).get("version"))
fetch.road[0] = lambda: {"NO_PROXY": "*"}
blocked = fetch._ask({"do": "page", "url": L}, 15)
check("a real direct worker refuses the loopback fixture", "public websites" in blocked.get("error", ""), blocked)
# Enable the fixture server only in this scratch worker, leaving the shipped code untouched.
launch = WORK / "local_worker.py"
launch.write_text(f"import sys; sys.path.insert(0, {sys.argv[1]!r}); import fetch; "
                  "fetch._public_address = lambda ip: ip == '127.0.0.1'; fetch.worker_main()", encoding="utf8")
fetch.__file__ = str(launch)
fetch.tools = lambda: bare  # the same on every PC
got = fetch.probe(L)
check("a link to a sound file can be saved as it is or as sound", got.get("file") and got["media"] and got["size"] == os.path.getsize(WORK / "www" / "tone.wav"), got)
fetch.add(L, "file")
wait(idle, 40)
f = next(j for j in fetch.state()["jobs"] if j["url"] == L and j["kind"] == "file")
check("an ordinary file is saved", f["state"] == "done" and Path(f["file"]).read_bytes() == (WORK / "www" / "tone.wav").read_bytes(), f)
try:
    mark = Path(f["file"] + ":Zone.Identifier").read_text()
except OSError:
    mark = "ZoneId=3" if not os.path.splitdrive(f["file"])[0] else ""
check("it carries Windows' mark for files from the internet", "ZoneId=3" in mark, mark)
fetch.forget(f["id"])
fetch.add(L + "?a", "best", auto=True)
wait(idle, 40)
check("in a list of links, a plain file is saved as it is", job(L + "?a")["state"] == "done" and job(L + "?a")["title"] == "tone.wav" and job(L + "?a")["kind"] == "file", job(L + "?a"))
fetch.add(L, "sound")
wait(idle, 40)
check("yt-dlp saves it", job(L)["state"] == "done" and os.path.getsize(job(L)["file"]) == os.path.getsize(WORK / "www" / "tone.wav"), job(L))
check("the media file carries the internet mark too", "ZoneId=3" in Path(job(L)["file"] + ":Zone.Identifier").read_text())
check("a missing page is told in plain words", "error" in fetch.probe(L + "x"))
srv.shutdown()
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
