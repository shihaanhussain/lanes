"""The real engine, twice, passing files over this PC's own address. Run by name, with LANES_TOR=the engine's folder:
nothing leaves the PC and nothing is installed."""
import hashlib, http.server, json, os, random, shutil, subprocess, sys, threading, time
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, sys.argv[1])
import torrents as t

KIT, root = Path(os.environ["LANES_TOR"]), Path(sys.argv[2]).resolve() / f"real{os.getpid()}"
t.engine = lambda: str(KIT / "python.exe")
t.LISTEN[:] = ["127.0.0.1:0"]
t.tobin.move = lambda p: (binned.append(Path(p)), shutil.move(p, root / f"bin{len(binned)}"))[0] and ""
t.fetch.prefs = lambda: dict(limit=0, game=game[0])
binned, game, ok, bad = [], ["slow"], 0, 0


def check(name, good, info=""):
    global ok, bad
    ok, bad = ok + bool(good), bad + (not good)
    print("PASS" if good else "FAIL", name, "" if good else info, flush=True)


def wait(test, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(.05)
    return False


def row(i):
    return next((j for j in t.list() if j["id"] == i), {})


peers = {}


class Tracker(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        q = dict(x.split("=", 1) for x in urlsplit(self.path).query.split("&") if "=" in x)
        group = peers.setdefault(q["info_hash"], {})
        group[q["peer_id"]] = b"\x7f\0\0\1" + int(q["port"]).to_bytes(2, "big")
        others = b"".join(v for k, v in list(group.items())[:1] if k != q["peer_id"])  # the seeder: one address holds one peer
        body = b"d8:intervali2e12:min intervali1e5:peers%d:%be" % (len(others), others)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Tracker)
threading.Thread(target=web.serve_forever, daemon=True).start()
rnd, made = random.Random(7), {}
for kind in ("v1", "v2", "both"):
    for name, size in (("Notes.txt", 70001), ("Film/Big part.bin", 9_000_000), ("Film/Small.srt", 5), ("Setup.exe", 90000), ("Empty.nfo", 0)):
        p = root / "seed" / kind / f"Pack {kind}" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        data = rnd.randbytes(size)
        p.write_bytes(data)
        made[f"Pack {kind}/{name}"] = hashlib.sha256(data).hexdigest()
seeder = subprocess.Popen([t.engine(), "-B", str(Path(__file__).with_name("torrent_seeder.py")), str(root / "seed"), f"http://127.0.0.1:{web.server_port}/announce", "3500000"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=0x08000000)
links = json.loads(seeder.stdout.readline())
save = root / "Downloads"
save.mkdir()
digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
right = lambda base, names: all(digest(base / n) == made[n] for n in names)
try:
    t.agree()
    t.set_limits(upload=0, ratio=1.0)
    for kind in ("v1", "v2", "both"):
        a = t.add(root / "seed" / f"{kind}.torrent", save)
        rows = t.files(a["id"])["files"]
        check(f"{kind}: files listed before anything runs", not a["error"] and len(rows) == 5 and (kind != "v1" or t._helper is None) and sum(f["risk"] for f in rows) == 1, (a, rows))
        pick = [f["index"] for f in rows if not f["risk"]]
        check(f"{kind}: chosen", t.choose(a["id"], pick) == "", t.list())
        partly = wait(lambda: 0 < row(a["id"])["completed"] < row(a["id"])["size"])
        j = row(a["id"])
        check(f"{kind}: pieces, speed and people while it runs", partly and wait(lambda: row(a["id"])["down"] > 0 and row(a["id"])["people"] == 1 and "1" in row(a["id"])["cells"]), j)
        check(f"{kind}: nothing in Downloads until it is whole", not (save / f"Pack {kind}").exists() or row(a["id"])["here"])
        check(f"{kind}: shared once whole", wait(lambda: row(a["id"])["state"] == "sharing"), row(a["id"]))
        names = [f["path"] for f in rows if not f["risk"]]
        check(f"{kind}: every chosen file is right, the unticked one isn't there", right(save, names) and not (save / f"Pack {kind}" / "Setup.exe").exists())
        check(f"{kind}: Windows is told it is a download", "ZoneId=3" in Path(str(save / names[1]) + ":Zone.Identifier").read_text())
        made[kind] = a["id"]
    one, two, three = (made[k] for k in ("v1", "v2", "both"))
    check("only the pack is in sight", sorted(p.name for p in save.iterdir() if not p.stat().st_file_attributes & 2) == ["Pack both", "Pack v1", "Pack v2"], [p.name for p in save.iterdir()])
    f = save / "Pack v1/Notes.txt"
    with f.open("rb") as h:
        check("a shared file opens", len(h.read()) == 70001)
    f.write_bytes(b"my own words")
    check("changing a shared file ends its sharing", wait(lambda: row(one)["state"] == "done", 15), row(one))
    check("the change is kept", f.read_bytes() == b"my own words")
    os.rename(save / "Pack v2/Film/Big part.bin", save / "moved.bin")
    check("moving a shared file ends its sharing", wait(lambda: row(two)["state"] == "done", 15) and digest(save / "moved.bin") == made["Pack v2/Film/Big part.bin"], row(two))
    t.stop()
    t._jobs = None
    t.start()
    check("sharing goes on after a restart", wait(lambda: row(three)["state"] == "sharing" and three in t._live), row(three))
    t.stop()
    (save / "Pack both/Notes.txt").write_bytes(b"edited while Lanes was closed")
    t._jobs = None
    t.start()
    check("an edit made meanwhile is never written over", wait(lambda: row(three)["state"] == "done") and (save / "Pack both/Notes.txt").read_bytes() == b"edited while Lanes was closed", row(three))
    check("engine closed when nothing is left", wait(lambda: t._helper is None))
    check("removing leaves the files", t.remove(three) == "" and (save / "Pack both/Film/Small.srt").exists() and not binned)

    other = root / "Other"
    other.mkdir()
    for kind in ("v1", "v2"):
        m = t.add(links[kind] + "&tr=" + f"http%3A%2F%2F127.0.0.1%3A{web.server_port}%2Fannounce", other)
        check(f"{kind} magnet: its files come first", not m["error"] and wait(lambda: row(m["id"])["state"] == "choose") and len(t.files(m["id"])["files"]) == 5, (m, row(m["id"])))
        big = next(f for f in t.files(m["id"])["files"] if "Big" in f["path"])
        t.choose(m["id"], [big["index"]])
        check(f"{kind} magnet: starts", wait(lambda: 0 < row(m["id"])["completed"] < big["size"]), row(m["id"]))
        if kind == "v1":
            check("pause", t.pause(m["id"]) == "" and row(m["id"])["state"] == "paused")
            had = row(m["id"])["completed"]
            t.stop()
            t._jobs = None
            check("resume carries on from there", had and t.resume(m["id"]) == "" and wait(lambda: row(m["id"])["completed"] >= had * .8, 5), (had, row(m["id"])))
        else:
            t._helper.proc.kill()
            check("an engine that dies is told", wait(lambda: row(m["id"])["state"] == "failed" and row(m["id"])["error"] == t.STOPPED), row(m["id"]))
            time.sleep(4)  # the seeder must notice first: one address holds one peer, and a refused one is tried again after a minute
            check("and it can go on", t.resume(m["id"]) == "")
        check(f"{kind} magnet: finished right", wait(lambda: row(m["id"])["state"] == "sharing") and right(other, [big["path"]]), row(m["id"]))
        check(f"{kind} magnet: stop sharing", t.finish(m["id"]) == "" and row(m["id"])["state"] == "done" and not list(other.glob(".lanes*")) and right(other, [big["path"]]))
    check("removing with its files recycles only those", t.remove(m["id"], True) == "" and [p.name for p in binned] == ["Big part.bin"], binned)

    a = t.add(root / "seed/v1.torrent", other)
    check("a file already there is never replaced", t.choose(a["id"], [big["index"]]) == t.EXISTS and right(other, ["Pack v1/Film/Big part.bin"]))
    srt = next(f["index"] for f in t.files(a["id"])["files"] if f["path"].endswith("Small.srt"))
    t.fetch.busy[0], game[0] = (lambda: True), "pause"
    t.choose(a["id"], [srt])
    time.sleep(1.5)
    check("waits while a game is on", row(a["id"])["state"] == "waiting" and t._helper is None)
    late = other / "Pack v1/Film/Small.srt"
    late.write_bytes(b"mine")
    t.fetch.busy[0] = lambda: False
    check("nor one that turned up later", wait(lambda: row(a["id"])["state"] == "failed") and row(a["id"])["error"] == t.EXISTS and late.read_bytes() == b"mine", row(a["id"]))
finally:
    t.stop()
    seeder.stdin.close()
    seeder.wait(10)
print(f"{ok}/{ok + bad} passed")
sys.exit(bool(bad))
