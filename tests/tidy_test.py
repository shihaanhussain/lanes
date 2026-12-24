"""Tidying a folder: rules, what is left alone, moves, undo, new files. Stand-in folders only.
Usage: py tidy_test.py <lanes source folder> <scratch folder>"""
import os, subprocess, sys, time
from pathlib import Path

SRC, WORK = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(SRC))
WORK.mkdir(parents=True, exist_ok=True)
WORK = Path(os.path.realpath(WORK))
import fetch, junk, store, tidy, tobin  # noqa: E402

fails = 0
D = WORK / "Downloads"
D.mkdir()
junk.downloads = lambda: D
tidy._system = lambda p, real=tidy._system: real(p) if not tobin.inside(tobin.norm(p), tobin.norm(WORK)) else False  # the scratch space sits in AppData
OLD = time.mktime((2026, 3, 9, 12, 0, 0, 0, 0, -1))
tidy.FRESH_S = -1  # files made a moment ago count as settled; the wait has its own check


def check(name, ok, info=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info != "" and not ok else ""))


def mk(name, data=b"x" * 100, when=OLD, root=D):
    p = root / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    os.utime(p, (when, when))
    return p


def tree(root=D):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def wait():
    end = time.time() + 60
    while tidy._JOB["running"] and time.time() < end:
        time.sleep(0.01)
    return tidy._JOB["result"]


def go(p, skip=()):
    why = tidy.go(p["id"], skip)
    return wait() if not why else why


def where(p):
    return {i["name"]: os.path.join(i["folder"], i["new"]) for i in p["items"]}


# ---------- what goes where, and what stays ----------
for n in ("a.png", "clip.mp4", "clip.en.srt", "lonely.srt", "bill.PDF", "pack.zip", "pack.7z.001", "src.tar.gz", "setup.exe", "song.mp3"):
    mk(n, n.encode())
stay = ["film.mkv.part", "film.mkv", "empty.png", "half.crdownload", "page.html", "app.js", "link.lnk", "Install VALORANT.exe", "scene.blend", "noext",
        ".secret.txt", "kept.png"]
for n in stay:
    mk(n, b"" if n == "empty.png" else n.encode())
mk("page_files/logo.png")
mk("My stuff/inside.png")
hidden = mk("hid.png")
subprocess.run(["attrib", "+h", str(hidden)], check=True)
store.put("keep_list", [str(D / "kept.png")])
before = tree()
p = tidy.plan(str(D))
w = where(p)
check("pictures and videos go by month", w.get("a.png") == r"Pictures\2026-03\a.png" and w.get("clip.mp4") == r"Videos\2026-03\clip.mp4", w)
check("other kinds go to their folder", w.get("bill.PDF") == r"Documents\bill.PDF" and w.get("pack.zip") == r"Zips\pack.zip" and w.get("setup.exe") == r"Installers\setup.exe"
      and w.get("song.mp3") == r"Audio\song.mp3" and w.get("src.tar.gz") == r"Zips\src.tar.gz" and w.get("pack.7z.001") == r"Zips\pack.7z.001", w)
check("subtitles go with their video", w.get("clip.en.srt") == r"Videos\2026-03\clip.en.srt" and "lonely.srt" not in w, w)
check("everything else stays", not set(w) & {*stay, "hid.png"} and len(w) == 9, set(w) & {*stay, "hid.png"} or len(w))
check("a project file is counted for the warning", p["projects"] == 1, p["projects"])
check("looking moves nothing", tree() == before)
mk("lib.dll")
check("a program next to its own files stays", "setup.exe" not in where(tidy.plan(str(D))))
(D / "lib.dll").unlink()

# ---------- moving ----------
mk("Zips/pack.zip", b"older one")
mk("changed.png", b"1")
p = tidy.plan(str(D))
mk("changed.png", b"22222")
busy = open(D / "song.mp3", "rb")
skip = [i["i"] for i in p["items"] if i["name"] == "bill.PDF"]
before = tree()
r = go(p, skip)
busy.close()
after = tree()
check("a name already taken gets a number", after.get(r"Zips\pack (2).zip") == b"pack.zip" and after[r"Zips\pack.zip"] == b"older one", r)
check("unticked, open and changed files stay", {"bill.PDF", "song.mp3", "changed.png"} <= set(after), r)
check("the result says why", dict(r["left"]) == {"Open in a program": 1, "Changed or gone since the list was made": 1}, r)
check("no file is lost or altered", sorted(before.values()) == sorted(after.values()))
check("dates are kept", abs((D / "Pictures/2026-03/a.png").stat().st_mtime - OLD) < 1)
check("a list works once", tidy.go(p["id"]) != "")

# ---------- undo ----------
log = tidy.state()["log"]
check("the move is in the history", len(log) == 1 and log[0]["count"] == r["moved"] == log[0]["left"], log)
b = tidy.batch(log[0]["id"])
one = next(x for x in b if x["name"] == "a.png")
check("one file goes back", tidy.undo(log[0]["id"], one["i"]) == "" and wait()["moved"] == 1 and (D / "a.png").exists())
mk("clip.mp4", b"a new clip with the old name")
mk("Installers/setup.exe", b"edited since", when=OLD + 9)
tidy.undo(log[0]["id"])
r = wait()
check("undo leaves changed files and taken names alone", (D / "clip.mp4").read_bytes() == b"a new clip with the old name" and (D / "Videos/2026-03/clip.mp4").read_bytes() == b"clip.mp4"
      and (D / "Installers/setup.exe").exists() and len(r["left"]) == 2, r)
check("the rest is back, and folders Lanes made are gone when empty", (D / "pack.zip").read_bytes() == b"pack.zip" and not (D / "Pictures").exists() and (D / "Zips/pack.zip").exists(), sorted(tree()))

# a run cut off by a power cut: the log was written first
mk("cut1.png"), mk("cut2.png")
s1 = (D / "cut1.png").stat()
(D / "Pictures").mkdir(exist_ok=True)
rows = [{"from": str(D / n), "to": str(D / "Pictures" / n), "size": s1.st_size, "mtime": s1.st_mtime_ns} for n in ("cut1.png", "cut2.png")]
store.put("tidy_log", [{"id": "cutoff", "t": 1, "root": str(D), "open": True, "made": [], "items": rows}])
os.rename(D / "cut1.png", D / "Pictures/cut1.png")
check("a cut-off run can be undone", tidy.state()["log"][0]["count"] == 1 and tidy.undo("cutoff") == "" and wait()["moved"] == 1 and (D / "cut1.png").exists())

# ---------- rules ----------
bad = [{"name": ""}, {"name": "a"}, {"name": "a", "to": r"..\up"}, {"name": "a", "to": r"C:\Windows\x"}, {"name": "a", "to": r"\\pc\share"}, {"name": "a", "to": "C:x"},
       {"name": "a", "to": "a:b"}, {"name": "a", "to": "{user}"}, {"name": "a", "rename": r"x\y"}, {"name": "a", "to": "x", "types": "p*f"}, {"name": "a", "to": "x", "min_mb": "big"},
       {"name": "a", "to": r"x\..\..\y"}, {"name": "a", "to": "x", "older": -1}, "no"]
check("bad rules are refused in words", all(tidy.save_rule(b) for b in bad) and len(tidy.rules()) == 6, [b for b in bad if not tidy.save_rule(b)])
other = WORK / "Other place"
other.mkdir()
check("a rule can send files elsewhere", tidy.save_rule({"name": "Bills", "types": "pdf", "words": "invoice, bill", "to": str(other), "rename": "{year}-{month}-{day} {name}"}) == "")
tidy.save_rule({"name": "Keep", "words": "*draft*", "stay": True})
tidy.save_rule({"name": "Big", "types": ["zips"], "min_mb": 1, "to": "Big zips"})
tidy.save_rule({"name": "Old", "types": "txt", "older": 365, "to": "Old notes"})
mk("my draft.pdf"), mk("big.zip", b"z" * 2 ** 21), mk("new.txt")
w = where(tidy.plan(str(D)))
check("words, kind, size and new name", w["bill.PDF"] == str(other / "2026-03-09 bill.PDF") and "my draft.pdf" not in w and w["big.zip"] == r"Big zips\big.zip" and w["pack.zip"] == r"Zips\pack (2).zip", w)
check("age counts from when the file arrived", w["new.txt"] == r"Documents\new.txt", w["new.txt"])
rid = next(r["id"] for r in tidy.rules() if r["name"] == "Zips")
for _ in range(9):
    tidy.raise_rule(rid)
check("the first rule that fits decides", tidy.rules()[0]["name"] == "Zips" and where(tidy.plan(str(D)))["big.zip"] == r"Zips\big.zip")
r = go(tidy.plan(str(D)))
check("moved outside the folder and back", (other / "2026-03-09 bill.PDF").read_bytes() == b"bill.PDF" and tidy.undo(r["id"]) == "" and wait()["left"] == [] and (D / "bill.PDF").exists())
tidy.reset_rules()
store.put("tidy_rules", [{"name": "evil", "to": r"C:\Windows\System32"}, {"name": "fine", "types": ["zip"], "to": "Z"}, 5])
check("rules from a backup are checked again", [r["name"] for r in tidy.rules()] == ["fine"])
tidy.reset_rules()
(D / "Audio").write_bytes(b"a file")
check("a file with the folder's name stops only that kind", "song.mp3" not in (w := where(tidy.plan(str(D)))) and "a.png" in w)
(D / "Audio").unlink()
if subprocess.run(["cmd", "/c", "mklink", "/J", str(D / "Audio"), str(other)], capture_output=True).returncode == 0:
    check("a linked folder is not followed", "song.mp3" not in where(tidy.plan(str(D))))
    os.rmdir(D / "Audio")

# rename in place happens once
tidy.save_rule({"name": "Stamp", "types": "txt", "rename": "{year} {name}"})
go(tidy.plan(str(D)))
check("a new name is given once", (D / "2026 new.txt").exists() and "2026 new.txt" not in where(tidy.plan(str(D))))
tidy.reset_rules()

# ---------- folders ----------
(WORK / "code/.git").mkdir(parents=True)
check("unsafe folders are refused", all(tidy.add_root(x) for x in (os.environ["WINDIR"], os.environ["SYSTEMDRIVE"] + "\\", str(Path.home()), str(WORK / "code"), r"\\pc\x", str(WORK / "none"), str(D))))
two = WORK / "Two"
two.mkdir()
check("a folder can be added, once", tidy.add_root(str(two)) == "" and tidy.add_root(str(two)) != "" and len(tidy.state()["roots"]) == 2)
tidy.save_rule({"name": "Loop", "types": "zip", "to": str(two)})
check("files don't go into another tidied folder", "pack.zip" not in where(tidy.plan(str(D))))
tidy.reset_rules()
tidy.remove_root(str(two))
check("only listed folders are read", "error" in tidy.plan(str(two)) and "error" in tidy.plan(r"C:\Windows"))

# ---------- new files ----------
tidy.FRESH_S = 0
mk("a.png")
check("files that were there are not new", tidy.state()["mode"] == "suggest" and tidy.tick() == "" and tidy._NEW[tobin.norm(D)] == 0)
now = time.time()
mk("fresh.png", b"new", when=now)
os.rename(D / "a.png", D / "renamed.png")
check("a file that arrives is offered, a renamed one isn't", "1 new file " in tidy.tick() and list(where(tidy.plan(str(D), True))) == ["fresh.png"], where(tidy.plan(str(D), True)))
check("Suggest moves nothing and says it once a day", (D / "fresh.png").exists() and tidy.tick() == "")
tidy.dismiss(str(D))
tidy.tick()
check("left where they are, they aren't offered again", tidy._NEW[tobin.norm(D)] == 0)
before = set(tree())
tidy.set_mode("auto")
mk("auto.png", b"auto", when=now), mk("auto.mp4.part", when=now)
tidy.FRESH_S = 5
check("Automatic waits until a file has settled", tidy.tick() == "" and (D / "auto.png").exists())
tidy.FRESH_S = 0
hold = open(D / "auto.png", "rb")
n = len(tidy.state()["log"])
check("an open file waits", tidy.tick() == "" and len(tidy.state()["log"]) == n)
hold.close()
check("nothing moves while a game is on", tidy.tick(True) == "" and (D / "auto.png").exists())
said = tidy.tick()
check("Automatic moves only what is new", "Tidied 1 new file " in said and not (D / "auto.png").exists() and before <= set(tree()) and (D / "auto.mp4.part").exists(), said)
b = tidy.state()["log"][0]
tidy.undo(b["id"])
wait()
check("put back by hand, it stays", b["auto"] and (D / "auto.png").exists() and tidy.tick() == "" and (D / "auto.png").exists())
tidy.AUTO_MAX = 3
for i in range(5):
    mk(f"many{i}.png", when=now)
tidy.tick()
check("a flood of files asks first", (D / "many0.png").exists() and tidy._NEW[tobin.norm(D)] == 5)
tidy.set_mode("off")
mk("whileoff.png", when=now)
tidy.set_mode("auto")
tidy.tick()
check("what came while it was off stays", (D / "whileoff.png").exists() and (D / "many0.png").exists())
gone = WORK / "Away"
os.rename(D, gone)
check("a missing drive is no trouble", tidy.tick() == "" and not tidy.state()["roots"][0]["here"] and "error" in tidy.plan(str(D)))
os.rename(gone, D)
tidy.tick()
check("and forgets nothing", (D / "many0.png").exists())
check("a wrong mode is refused", tidy.set_mode("x") != "")

# Lanes' own download list follows
fetch._RUN["loaded"] = True
fetch.JOBS.append({**{k: None for k in fetch.KEPT}, "id": "0" * 12, "state": "done", "file": str(D / "a.png"), "folder": str(D)})
fetch.moved({str(D / "a.png"): str(D / "Pictures/a.png")})
check("a finished download is still found", fetch.JOBS[-1]["file"] == str(D / "Pictures/a.png"))
check("a settings backup brings rules, not folders or history", {"tidy", "tidy_seen", "tidy_log"} <= set(store.KEEP_ON_RESTORE) and "tidy_rules" not in store.KEEP_ON_RESTORE)

# speed: a folder like a real, messy one
for i in range(1500):
    mk(f"p{i}.png", b"%d" % i)
t = time.perf_counter()
p = tidy.plan(str(D))
t1 = time.perf_counter() - t
r = go(p)
t2 = time.perf_counter() - t - t1
print(f"     1,500 files: look {t1:.2f} s, move {t2:.2f} s, moved {r['moved']}")
check("1,500 files take seconds", t1 < 5 and t2 < 60 and r["moved"] > 1500, (t1, t2, r))
tidy.undo(r["id"])
check("and all come back", wait()["left"] == [] and (D / "p1499.png").read_bytes() == b"1499")
print(f"{fails} failed")
sys.exit(bool(fails))
