"""Torrents without an engine: hostile torrents, consent, the queue and its files. torrents_real_test.py has the engine."""
import base64, hashlib, io, os, sys, time, zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, sys.argv[1])
import torrents as t

root = Path(sys.argv[2]).resolve() / f"torrent{os.getpid()}"
root.mkdir(parents=True)
ok = bad = 0


def check(name, good, info=""):
    global ok, bad
    ok, bad = ok + bool(good), bad + (not good)
    print("PASS" if good else "FAIL", name, "" if good else info)


def enc(x):
    if isinstance(x, int):
        return b"i%de" % x
    if isinstance(x, bytes):
        return str(len(x)).encode() + b":" + x
    if isinstance(x, list):
        return b"l" + b"".join(map(enc, x)) + b"e"
    return b"d" + b"".join(enc(k) + enc(v) for k, v in sorted(x.items())) + b"e"


def info(*names):
    return {b"name": b"bundle", b"files": [{b"path": [n], b"length": 2} for n in names], b"piece length": 16384, b"pieces": hashlib.sha1(b"xxab").digest()}


def wait(test):
    end = time.monotonic() + 8
    while time.monotonic() < end:
        if test():
            return True
        time.sleep(.02)
    return False


def row(i):
    return next(j for j in t.list() if j["id"] == i)


class Stub:
    """Answers like torhelper.py. say: what the next state is."""
    made, said, say = 0, [], {}

    def __init__(self):
        Stub.made += 1
        self.held = {}

    def call(self, do, wait=0, **a):
        Stub.said.append((do, a))
        if Stub.say.get("fail") and do == "add":
            raise t.Problem(t.FULL)
        if Stub.say.get("lost") and do == "state":
            raise t.Lost(t.STOPPED)
        if do == "add":
            self.held[a["key"]] = a
        elif do == "drop":
            self.held.pop(a["key"])
        elif do == "meta":
            Path(a["to"]).write_bytes(Stub.say["torrent"])
        elif do == "place":
            for n, to in a["to"].items():
                Path(to).parent.mkdir(exist_ok=True)
                Path(to).write_bytes(b"ab")
        elif do == "state":
            size = lambda k: sum((self.held[k].get("files") or {}).values())
            whole = Stub.say.get("whole", False)
            return {k: dict(done=size(k) if whole else 1, size=size(k), down=9, up=1, given=Stub.say.get("given", 0), people=2, checking=False, finished=whole,
                            error=Stub.say.get("error", ""), full=False, cells="10", info=bool(Stub.say.get("torrent"))) for k in self.held}

    def close(self):
        pass


binned = []
t.tobin.move = lambda p: binned.append(Path(p)) or ""
src = root / "example.torrent"
for name in ("..", ".", "/evil", "a/b", "a\\b", "C:evil", "file:ads", "CON.txt", "com1", "lpt².txt", "aux .cmd", "trailing.", "end ", "NUL", "A", "bad\0", "\\\\server", "a~1"):
    src.write_bytes(enc({b"info": info(b"a", name.encode())}))
    check(f"refused name {name!r}", t.add(src, root)["error"] == t.BAD)
for data in (b"l" * 200000, b"l" * 80 + b"e" * 80, b"d4:info99999999:ae", b"i0001e", b"x" * (t.MAX + 1), enc({b"info": info(b"x")}) + b"x", b"d4:infode4:infodee", b"d4:infoi-0ee", b""):
    src.write_bytes(data)
    check(f"refused data {data[:12]!r}", t.add(src, root)["error"] == t.BAD)
t.agree()
for link in ("abc", "1" * 39, "z" * 40, "1" * 40 + "&xt=urn:btih:" + "2" * 40, "1" * 40 + "&dn=%zz", "1" * 40 + "&tr=file:///c:/x"):
    check(f"refused link {link[:9]}…{link[-9:]}", t.add("magnet:?xt=urn:btih:" + link, root)["error"] == t.BAD)
t.store.put("torrent_agreed", None)
v2 = {b"name": b"bundle", b"piece length": 16384, b"meta version": 2, b"file tree": {b"x": {b"": {b"length": 2, b"pieces root": b"x" * 32}}}}
hybrid = {**v2, **info(b"x")}
check("new kinds are read too", t._torrent(enc({b"info": v2}))[1][0]["path"] == "bundle/x" and set(t._torrent(enc({b"info": hybrid}))[0]) == {"v1", "v2"})
for change in ({b"name.utf-8": b"../bad"}, {b"pieces": b"wrong"}, {b"file tree": {b"other": v2[b"file tree"][b"x"]}}, {b"files": [{b"length": 2, b"path": [b"x"], b"attr": b"l"}]}):
    src.write_bytes(enc({b"info": {**hybrid, **change}}))
    check(f"refused change {next(iter(change))}", t.add(src, root)["error"] == t.BAD)
padded = info(b"doc.txt")
padded[b"files"].append({b"path": [b".pad", b"9"], b"length": 9, b"attr": b"p"})
check("filler isn't shown", [f["path"] for f in t._torrent(enc({b"info": padded}))[1]] == ["bundle/doc.txt"])

good = enc({b"info": info(b"doc.txt", b"run.exe")})
src.write_bytes(good)
h = hashlib.sha1(enc(info(b"doc.txt", b"run.exe"))).hexdigest()
magnet = "magnet:?xt=urn:btih:" + h
hashes, link, name = t._magnet("magnet:?xt=urn:btih:" + base64.b32encode(bytes.fromhex(h)).decode() + "&amp;dn=My film: 4K&tr=http%3A%2F%2Fa.b%2Fannounce&x.pe=10.0.0.1:1&ws=http://evil&odd=1")
check("a link is cut down to what is needed", hashes["v1"] == h and link == magnet + "&tr=http%3A%2F%2Fa.b%2Fannounce" and name == "My film 4K", (link, name))
t.Helper = Stub
check("consent comes before a link is used", t.add(magnet, root)["error"] == t.PRIVACY and not Stub.made)
a = t.add(src, root)["id"]
work = root / (".lanes-" + a)
check("a file can be looked into before", a and [f["risk"] for f in t.files(a)["files"]] == [False, True] and work.stat().st_file_attributes & 2 and t.choose(a, [1]) == t.PRIVACY)
check("the same one isn't added twice", t.add(src, root) == {"id": a, "error": ""} and len(t.list()) == 1)
t.agree()
check("a wrong choice is refused", all(t.choose(a, x) for x in ([], [0], [3], ["1"], None, [True, 9])))
check("limits are checked", not t.set_limits(ratio=-1) and not t.set_limits(at_once=0) and not t.set_limits(nope=1) and not t.set_limits(download="9") and t.set_limits(download=2, upload=.5, at_once=1))
with patch.object(t.shutil, "disk_usage", return_value=type("U", (), {"free": 5})()):
    check("a full drive is said first", "enough room" in t.choose(a, [2]))
new = root / "elsewhere"
new.mkdir()
check("another folder", t.choose(a, [2], str(new)) == "" and not work.exists() and (new / work.name).is_dir())
check("runs", wait(lambda: row(a)["state"] == "running" and row(a)["down"] == 9))
do = dict(Stub.said)
check("only what was chosen is asked for", do["add"]["files"] == {"bundle/run.exe": 2} and do["add"]["folder"] == str(new / work.name / "data") and wait(lambda: ("limits", dict(down=2000000, up=500000, peers=60)) in Stub.said), do)
other = root / "two.torrent"
other.write_bytes(enc({b"info": info(b"x")}))
b = t.add(other, root)["id"]
t.choose(b, [1])
time.sleep(.3)
check("the next waits its turn", row(b)["state"] == "waiting")
Stub.say = {"whole": True}
target = new / "bundle/run.exe"
check("finished files are there while shared, and the next begins", wait(lambda: row(a)["state"] == "sharing" and target.exists() and row(b)["state"] in ("running", "sharing")))
check("Windows is told", "ZoneId=3" in Path(str(target) + ":Zone.Identifier").read_text())
check("where to look", t.where(a) == str(new / "bundle"))
t.stop()
t._jobs = None
check("kept over a restart", row(a)["state"] == "waiting" and row(b)["state"] in ("waiting", "sharing"))
t.start()
check("sharing again, without a word about writing", wait(lambda: row(a)["state"] == "sharing") and [x for x in Stub.said if x[0] == "add" and x[1]["key"] == a][-1][1]["placed"] == {"bundle/run.exe": str(target)})
Stub.say = {"whole": True, "given": 2}
check("stops once as much was given", wait(lambda: row(a)["state"] == row(b)["state"] == "done") and not (new / work.name).exists() and target.exists() and wait(lambda: t._thread is None))
target.write_bytes(b"changed by me")
check("a changed file is left alone", "changed" in t.remove(a, True) and target.exists() and not binned)
check("off the list, files stay", t.remove(a) == "" and target.exists() and len(t.list()) == 1)
check("with its files", t.remove(b, True) == "" and binned == [root / "bundle/x"])

Stub.say = {"torrent": good}
m = t.add(magnet, root)["id"]
check("a link's files come first", wait(lambda: row(m)["state"] == "choose") and len(t.files(m)["files"]) == 2 and row(m)["name"] == "bundle")
(root / "bundle").mkdir(exist_ok=True)
(root / "bundle/doc.txt").write_bytes(b"mine")
check("never over a file", t.choose(m, [1]) == t.EXISTS and (root / "bundle/doc.txt").read_bytes() == b"mine")
Stub.say = {"fail": True}
t.choose(m, [2])
check("trouble is told", wait(lambda: row(m)["state"] == "failed") and row(m)["error"] == t.FULL)
Stub.say = {"lost": True}
t.resume(m)
check("a lost engine is told", wait(lambda: row(m)["state"] == "failed") and row(m)["error"] == t.STOPPED)
Stub.say = {}
t.resume(m)
wait(lambda: row(m)["state"] == "running")
check("pause and go on", t.pause(m) == "" and row(m)["state"] == "paused" and t.resume(m) == "" and wait(lambda: row(m)["state"] == "running"))
t.fetch.set_prefs(0, "pause")
t.fetch.busy[0] = lambda: True
check("steps aside for a game", wait(lambda: row(m)["state"] == "waiting" and t._helper is None))
t.fetch.busy[0] = lambda: False
wait(lambda: row(m)["completed"] == 1)
check("what had arrived goes to the Recycle Bin", t.remove(m) == "" and binned[-1].name == ".lanes-" + m, binned)
Stub.say = {"torrent": good}
w = t.add("magnet:?xt=urn:btih:" + "0" * 40, root)["id"]
check("another torrent's files aren't taken for it", wait(lambda: row(w)["state"] == "failed") and row(w)["error"] == t.BAD)
t.stop()

t._queue.write_text("{broken", "utf8")
t._jobs = None
check("a damaged list is put aside", t.list() == [] and list(t._queue.parent.glob("torrents-damaged-*.json")))
check("no engine yet", not t.ready()["engine"] and not t.engine())


def pack(names):
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w") as z:
        for n in names:
            z.writestr(n, b"x")
    return f.getvalue()


blobs = [pack(p[2]) for p in t.PARTS]
with patch.object(t.dltools, "_get", side_effect=blobs * 3), patch.object(t, "runs", return_value=False) as runs:
    t.get()
    check("a wrong download isn't used", wait(lambda: not t.STATE["busy"]) and "checksum" in t.STATE["msg"] and not t.engine() and not runs.called)
    with patch.object(t, "PARTS", [(p[0], hashlib.sha256(d).hexdigest(), p[2]) for p, d in zip(t.PARTS, blobs)]):
        t.get()
        check("Windows says no", wait(lambda: not t.STATE["busy"]) and t.STATE["msg"] == t.BLOCKED and not t.engine() and not list(t.KIT.parent.iterdir()))
        runs.return_value = True
        t.get()
        check("fetched", wait(lambda: not t.STATE["busy"]) and t.STATE["ok"] and t.engine() == str(t.KIT / "python.exe") and len(list(t.KIT.parent.iterdir())) == 1)
print(f"{ok}/{ok + bad} passed")
sys.exit(bool(bad))
