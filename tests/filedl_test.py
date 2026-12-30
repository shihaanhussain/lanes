"""Ordinary file downloads against a web server this test starts on this PC, and the helper installer with stand-ins.
Nothing outside this PC is contacted. Usage: py filedl_test.py <lanes dir> <work dir>"""
import hashlib, http.server, io, json, os, random, re, shutil, sys, threading, time, urllib.error, zipfile
from pathlib import Path

WORK = Path(sys.argv[2]) / "filedltest"
shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True)
os.environ["LANES_HOME"] = str(WORK / "home")
os.environ["LANES_DB"] = str(WORK / "home" / "lanes.db")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import dltools, fetch, filedl, store

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


DATA = random.Random(1).randbytes(5_300_000)
S = {"etag": '"one"', "seen": [], "drop": 0, "busy": 0, "now": 0, "most": 0, "slow": 0}
LK = threading.Lock()


class Site(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        path, rng = self.path, re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers.get("Range") or "")
        with LK:
            S["now"] += 1; S["most"] = max(S["most"], S["now"])
        try:
            if path == "/unexpected-target":
                S["redirect_target"] = True
            if path == "/moving.exe" and self.headers.get("If-Range"):
                self.send_response(302); self.send_header("Location", L + "/unexpected-target"); self.send_header("Content-Length", "0"); self.end_headers(); return
            if path == "/bracket":
                self.send_response(302); self.send_header("Location", L + "/file[1].exe?sig=a|b"); self.send_header("Content-Length", "0"); self.end_headers(); return
            if path == "/alias":
                self.send_response(302); self.send_header("Location", L + "/set.exe"); self.send_header("Content-Length", "0"); self.end_headers(); return
            if path == "/inside":
                self.send_response(302); self.send_header("Location", "http://192.168.1.1/admin"); self.send_header("Content-Length", "0"); self.end_headers(); return
            if path == "/gone":
                self.send_error(404); return
            if path == "/list/files.html":
                body = """<html><head><title> My  files </title><base href="/files/"></head><body><a href="a%20b.pdf#p2">A</a><a href="a%20b.pdf">again</a>
                    <a href="caf&eacute;.zip?x=1&amp;y=2">Z</a><img src="//example.com/pic.JPG"><a href="next.html">page</a><a href="javascript:alert(1)">j</a>
                    <a href="http://192.168.1.1/secret.pdf">router</a><a href="file:///c:/x.pdf">local</a><a href="https://example.com/set.exe">S</a><video><source src="https://example.com/v.mp4"></video>""".encode()
                self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
            if path == "/page":
                self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"hi"); return
            if path == "/plain.bin" or not rng:  # a site that can't send parts
                self.send_response(200); self.send_header("Content-Length", str(len(DATA))); self.end_headers(); self.wfile.write(DATA); return
            a, b = int(rng[1]), min(int(rng[2]), len(DATA) - 1)
            first = (a, b) == (0, 0)
            if not first:
                with LK:
                    S["seen"].append((a, b))
                    fail = S["busy"] > 0 and S["now"] > 1
                    S["busy"] -= fail
                    cut = S["drop"] > 0
                    S["drop"] -= cut
                if fail:
                    self.send_error(503); return
                if self.headers.get("If-Range") not in (None, S["etag"]):
                    self.send_response(200); self.send_header("Content-Length", str(len(DATA))); self.end_headers(); return
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {a}-{b}/{len(DATA)}")
            self.send_header("Content-Length", str(b - a + 1))
            if S["etag"]:
                self.send_header("ETag", S["etag"])
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''..%5C..%2Fcaf%C3%A9%20set%E2%80%AEup.exe")
            self.end_headers()
            if not first and cut:
                self.wfile.write(DATA[a:a + (b - a) // 2]); self.wfile.flush(); self.close_connection = True; return
            for k in range(a, b + 1, 65536):
                block = DATA[k:min(k + 65536, b + 1)]
                if path == "/set.exe?id=different" and not first and k == 0:
                    block = bytes([block[0] ^ 1]) + block[1:]
                self.wfile.write(block)
                time.sleep(S["slow"])
        except OSError:
            pass
        finally:
            with LK:
                S["now"] -= 1


class Server(http.server.ThreadingHTTPServer):
    def handle_error(self, *a):
        pass


srv = Server(("127.0.0.1", 0), Site)
threading.Thread(target=srv.serve_forever, daemon=True).start()
L = f"http://127.0.0.1:{srv.server_port}"
filedl.PIECE = 1 << 20
says = []


def run(path, name, pace=None):
    w = WORK / name
    w.mkdir(exist_ok=True)
    S.update(seen=[], most=0); says.clear()
    return filedl.run(L + path, str(w), lambda **k: says.append(k), pace or filedl.Pace())


def fails(fn, *a):
    try:
        fn(*a)
        return None
    except Exception as e:
        return e


same = lambda part: Path(part).read_bytes() == DATA
part, name = run("/set.exe", "a")
check("a file comes down whole, over several connections", same(part) and S["most"] > 1 and len(S["seen"]) == 6, (S["most"], len(S["seen"])))
check("no more connections than promised", S["most"] <= filedl.LINKS, S["most"])
check("the site's name for it is made safe", name == "café setup.exe" and says[0] == {"title": name, "resume": True}, name)
for raw, want in (("..\\..\\x.txt", "x.txt"), ("C:evil.exe", "Cevil.exe"), ("con.txt", "_con.txt"), ("a\u202egnp.exe", "agnp.exe"), ("", "download"), (" . ", "download"), ("a:b|c?.zip", "abc.zip"), ("file.txt:stream", "file.txtstream")):
    check(f"name {raw!r}", filedl.clean(raw) == want, filedl.clean(raw))
check("a very long name keeps its ending", filedl.clean("x" * 400 + ".zip").endswith("x.zip") and len(filedl.clean("x" * 400 + ".zip")) < 180)
S["drop"] = 3
check("dropped connections are picked up", same(run("/set.exe", "b")[0]))
S["busy"] = 4
check("a site that wants fewer connections gets fewer", same(run("/set.exe", "c")[0]))
part, name = run("/plain.bin", "d")
check("a site that can't send parts still works", same(part) and says[0]["resume"] is False and name == "plain.bin")
check("a missing file says so", fails(run, "/gone", "e").code == 404 and "isn't there" in fetch.plain_error(fails(run, "/gone", "e")))
check("being sent on to a home address is refused", isinstance(fails(filedl.sniff, L + "/inside"), ValueError))
real_check = fetch.check_url
fetch.check_url = lambda u: u if u.startswith(L) else real_check(u)  # the test's own server is on this PC
got = filedl.page_files(L + "/list/files.html")
fetch.check_url = real_check
check("a page's files are listed once, by type", [(i["title"], i["type"]) for i in got["items"]] == [("a b.pdf", "Documents"), ("café.zip", "Archives and apps"), ("pic.JPG", "Pictures"), ("set.exe", "Archives and apps"), ("v.mp4", "Video")] and got["title"] == "My files" and got["total"] == 5, got)
check("their addresses follow the page's base", got["items"][0]["url"] == L + "/files/a%20b.pdf" and got["items"][1]["url"] == L + "/files/caf%C3%A9.zip?x=1&y=2", got)
try:
    filedl.page_files(L + "/set.exe")
    said = ""
except ValueError as e:
    said = str(e)
check("a file isn't read as a page", "Look up" in said, said)
try:
    run("/page", "sentpage")
    said = ""
except ValueError as e:
    said = str(e)
check("a web page is never saved as if it were the file", "web page instead" in said, said)
check("no part yet means nothing to lose", filedl.continues(L + "/set.exe", str(WORK / "a-new-job")) is None)
w = WORK / "a"
fetch.check_url = lambda u: u if u.startswith(L + "/") else real_check(u)
try:
    check("a new link resolving to the original resource is recognised", filedl.continues(L + "/alias", w) is True)
    part, _ = run("/moving.exe", "moving")
    check("a piece sent elsewhere is never followed; the file comes whole instead", same(part) and not S.get("redirect_target"))
finally:
    fetch.check_url = real_check
check("a renewed link to the same version carries on", filedl.continues(L + "/set.exe?token=new", w) is True)
S["etag"] = '"else"'
check("a link to another version does not", filedl.continues(L + "/set.exe", w) is False)
S["etag"] = '"one"'
check("a web page is told apart from a file", filedl.sniff(L + "/page")["page"] and not filedl.sniff(L + "/set.exe")["page"])

# stop half way, then carry on
S["slow"] = 0.05
w = WORK / "f"; w.mkdir()
import subprocess
code = f"import sys; sys.path.insert(0, {str(Path(sys.argv[1]).resolve())!r}); import filedl; filedl.PIECE = 1 << 20; filedl.run({L + '/set.exe'!r}, {str(w)!r}, lambda **k: None, filedl.Pace(700_000))"
p = subprocess.Popen([sys.executable, "-B", "-c", code], creationflags=0x08000000)
end = time.time() + 20
def had():
    try:
        return sum(json.loads((w / "data.json").read_text())["got"])
    except (FileNotFoundError, PermissionError):  # not written yet, or being replaced this moment
        return 0
while time.time() < end and had() < 1_000_000:
    time.sleep(0.1)
p.kill(); p.wait()
S["slow"] = 0
kept = had()
run("/set.exe", "f")
asked = sum(b - a + 1 for a, b in S["seen"])
check("after being killed it carries on where it stopped", same(w / "data.part") and 1_000_000 <= kept < len(DATA) and asked == len(DATA) - kept, (kept, asked))
run("/set.exe", "f")
check("nothing is fetched twice", S["seen"] == [])
S["etag"] = '"two"'
checkpoint = w.joinpath("data.json").read_bytes()
check("a changed file leaves the checkpoint and bytes intact",
      isinstance(fails(run, "/set.exe", "f"), filedl.RecoveryBlocked)
      and w.joinpath("data.json").read_bytes() == checkpoint and same(w / "data.part") and not S["seen"])
check("a site that stops supporting ranges leaves the partial intact",
      isinstance(fails(run, "/plain.bin", "f"), filedl.RecoveryBlocked) and same(w / "data.part"))
for junk in ("{", "[]", "[" * 1500, " " * (filedl.NOTE_LIMIT + 1),
             json.dumps({"same": '"one"', "total": len(DATA), "piece": filedl.PIECE, "got": [5] * 6})):
    (w / "data.json").write_text(junk)
    check("an invalid or old checkpoint is preserved: " + junk[:12],
          isinstance(fails(run, "/set.exe", "f"), filedl.RecoveryBlocked)
          and (w / "data.json").read_text() == junk and same(w / "data.part") and not S["seen"])
(w / "data.json").unlink()
S["etag"] = '"one"'
part, _ = run("/set.exe", "f")
check("bytes no site can vouch for are simply fetched again", same(part) and len(S["seen"]) == 6)
(w / "data.json").write_bytes(checkpoint)
S["seen"].clear()
run("/set.exe?token=new", "f")
check("a renewed link revalidates stored bytes", len(S["seen"]) == 6 and same(w / "data.part"))
before = (w / "data.json").read_bytes()
check("a different resource reusing the validator and size cannot reuse our partial",
      isinstance(fails(run, "/set.exe?id=different", "f"), filedl.RecoveryBlocked)
      and same(w / "data.part") and (w / "data.json").read_bytes() == before)
target = WORK / "elsewhere.txt"
target.write_text("keep")
(w / "data.new").unlink(missing_ok=True)
os.link(target, w / "data.new")
run("/set.exe", "f")
check("the note is never written through a planted link", target.read_text() == "keep")
note = json.loads((w / "data.json").read_text())
damaged = bytearray((w / "data.part").read_bytes())
damaged[filedl.PIECE + 7] ^= 1
(w / "data.part").write_bytes(damaged)
S["seen"].clear()
part, _ = run("/set.exe", "f")
check("a piece damaged on the drive is fetched again, and only that one", same(part) and S["seen"] == [(filedl.PIECE, 2 * filedl.PIECE - 1)], S["seen"])
free = filedl.shutil.disk_usage
filedl.shutil.disk_usage = lambda d: type("U", (), {"free": 0})
(w / "data.json").write_text(json.dumps({**note, "got": [0] * 5 + note["got"][5:], "crc": [0] * 5 + note["crc"][5:]}))
part, _ = run("/set.exe", "f")
check("room the part file already has isn't asked for twice", same(part))
filedl.shutil.disk_usage = free
(w / "data.json").write_text(json.dumps({"same": '"one"', "total": len(DATA), "piece": filedl.PIECE, "got": note["got"]}))
S["seen"].clear()
run("/set.exe", "f")
check("a note from before 1.92 is compared with the server", len(S["seen"]) == 6)
(w / "data.json").write_text(json.dumps({**note, "crc": None}))
(w / "data.part").write_bytes(damaged)
check("damaged bytes with missing checksums cannot be published",
      isinstance(fails(run, "/set.exe", "f"), filedl.RecoveryBlocked)
      and (w / "data.part").read_bytes() == damaged)
(w / "data.part").write_bytes(DATA)
(w / "data.json").write_text(json.dumps({**note, "got": [5] * 6, "crc": None}))
part = (w / "data.part").read_bytes()
opened = filedl._open
def other(url, span=None, same=None):
    if same:
        S["etag"] = '"two"'  # it changes between the question and the pieces
    return opened(url, span, same)
filedl._open = other
said = fails(run, "/set.exe", "f")
filedl._open = opened
check("a file that changes under a resume offers a fresh copy", isinstance(said, filedl.RecoveryBlocked) and (w / "data.part").read_bytes() == part, said)
(w / "data.json").write_bytes(checkpoint)
(w / "data.part").write_bytes(DATA[:1000])
S["etag"] = '"one"'
check("a part file shorter than its note is preserved",
      isinstance(fails(run, "/set.exe", "f"), filedl.RecoveryBlocked) and (w / "data.part").read_bytes() == DATA[:1000])
for tag in ("", 'W/"one"', "unquoted"):
    S["etag"] = tag
    part, _ = run("/set.exe", "no-validator-" + str(len(tag)))
    check("with nothing to tell versions apart it comes whole, without a note",
          same(part) and not S["seen"] and says[0]["resume"] is False and not Path(part).with_name("data.json").exists())
part, _ = run("/set.exe", "no-validator-dropped")
Path(part).write_bytes(DATA[:3_000_000])
free, filedl.shutil.disk_usage = filedl.shutil.disk_usage, lambda d: type("U", (), {"free": len(DATA) + 1000 - Path(part).stat().st_size})
part, _ = run("/set.exe", "no-validator-dropped")
filedl.shutil.disk_usage = free
check("bytes of no use make room before the drive is measured", same(part))
S["etag"] = '"one"'
fetch.check_url = lambda u: u if u.startswith(L + "/") else real_check(u)
part, _ = run("/bracket", "bracket")
fetch.check_url = real_check
check("a redirect to an address with brackets works", same(part) and len(S["seen"]) == 6)
S["etag"] = '"one"'
keep, filedl.shutil.disk_usage = filedl.shutil.disk_usage, lambda d: type("U", (), {"free": 100})
check("a full drive is told before starting", "full" in fetch.plain_error(fails(run, "/set.exe", "h")) and S["seen"] == [])
filedl.shutil.disk_usage = keep
t = time.monotonic(); run("/set.exe", "i", filedl.Pace(4_000_000)); took = time.monotonic() - t
check("the speed limit holds over all connections", 1.0 < took < 4, took)
pace = filedl.Pace(1000); done = []
th = threading.Thread(target=lambda: (pace.take(60_000), done.append(1)), daemon=True); th.start(); time.sleep(0.3); pace.set(0); th.join(1)
check("a changed limit counts at once", done == [1])
srv.shutdown()

# the helpers, with stand-ins for PyPI and winget
def wheel(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, t in files.items():
            z.writestr(n, t)
    return b.getvalue()


V = ["2099.1.2"]
wheels = {"yt-dlp": wheel({"yt_dlp/__init__.py": "", "yt_dlp/version.py": "__version__ = '2099.01.02'"}), "yt-dlp-ejs": wheel({"yt_dlp_ejs/__init__.py": ""})}
sums = {k: hashlib.sha256(v).hexdigest() for k, v in wheels.items()}
extra = {}


def get(url, limit):
    n = "yt-dlp-ejs" if "ejs" in url else "yt-dlp"
    if url.startswith(dltools.FILES):
        return wheels[n]
    return json.dumps({"info": {"version": V[0] if n == "yt-dlp" else "0.9.0", "requires_python": ">=3.11", "requires_dist": ['yt-dlp-ejs==0.9.0; extra == "default"'], **extra},
                       "urls": [{"filename": f"{n}-1-py3-none-any.whl", "url": dltools.FILES + n, "digests": {"sha256": sums[n]}}]}).encode()


dltools._get = get
err = lambda: str(fails(dltools._ytdlp) or "")
good = wheels["yt-dlp"]
wheels["yt-dlp"] = good + b"x"
check("a download that doesn't match its checksum is refused", "checksum" in err() and dltools.newer() == ("", ""))
wheels["yt-dlp"] = wheel({"../../evil.py": "x"}); sums["yt-dlp"] = hashlib.sha256(wheels["yt-dlp"]).hexdigest()
check("a file outside its folder is refused", "unexpected" in err() and not (WORK / "evil.py").exists())
wheels["yt-dlp"] = wheel({"yt_dlp/__init__.py": "raise SystemError"}); sums["yt-dlp"] = hashlib.sha256(wheels["yt-dlp"]).hexdigest()
check("one that doesn't start is refused", "didn't start" in err() and dltools.newer() == ("", "") and not list(dltools.KIT.glob("*")), err())
wheels["yt-dlp"] = good; sums["yt-dlp"] = hashlib.sha256(good).hexdigest()
extra["requires_python"] = ">=9.1"
check("one for a newer Python is refused", "newer Lanes" in err())
extra.clear()
check("a good one is used", "now 2099.1.2" in dltools._ytdlp() and dltools.newer()[0] == "2099.1.2" == fetch.version() and Path(dltools.newer()[1], "yt_dlp").is_dir())
check("and then it is the newest", "newest" in dltools._ytdlp())
V[0] = "2099.2.1"; wheels["yt-dlp"] = wheel({"yt_dlp/__init__.py": "", "yt_dlp/version.py": "__version__ = '2099.02.01'"}); sums["yt-dlp"] = hashlib.sha256(wheels["yt-dlp"]).hexdigest()
dltools._ytdlp()
check("the one before it is cleared away", [p.name for p in dltools.KIT.iterdir()] == ["yt-dlp-2099.2.1"], list(dltools.KIT.iterdir()))
shutil.rmtree(dltools.KIT / "yt-dlp-2099.2.1")
check("a missing copy falls back to the one inside Lanes", fetch.version() == dltools.bundled() != "")
store.put("dl_ytdlp", "../../x")
check("a damaged setting is ignored", dltools.newer() == ("", ""))

ran, code, there = [], [0], [None]
dltools.subprocess = type("P", (), {"run": staticmethod(lambda cmd, **k: ran.append(cmd) or type("R", (), {"returncode": code[0]})), "TimeoutExpired": subprocess.TimeoutExpired, "SubprocessError": subprocess.SubprocessError})
dltools.shutil = type("S", (), {"which": staticmethod(lambda n: "C:/winget.exe" if n == "winget" else there[0])})
there[0] = "C:/x/ffmpeg.exe"
check("winget is asked for exactly one known package", dltools._winget("ffmpeg") == "ffmpeg is ready." and ran[0][:5] == ["C:/winget.exe", "install", "--id", "Gyan.FFmpeg.Essentials", "--exact"])
code[0] = 5
check("a failed install is told", "couldn't install" in str(fails(dltools._winget, "deno")))
keep, dltools.runs, code[0] = dltools.runs, lambda p: False, 0
check("a blocked ffmpeg is told", "blocks it" in str(fails(dltools._winget, "ffmpeg")))
dltools.runs = keep
dltools.shutil.which = staticmethod(lambda n: None)
check("a PC without winget is told", "App Installer" in str(fails(dltools._winget, "deno")))
check("nothing else can be fetched", dltools.get("calc") != "" and dltools.get("Gyan.FFmpeg") != "")
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
