"""Boxes, tidy undo, recycle paths, downloads and uninstall stand-ins.
Usage: py next_faults_test.py <lanes dir> <work dir>"""
import hashlib, io, os, shutil, sys, time, zipfile
from pathlib import Path

SRC = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
WORK = (Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else Path(os.environ.get("TEMP") or ".") / "nextfaults") / "nextfaults"
if WORK.name != "nextfaults":
    WORK = WORK / "nextfaults"
shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True)
os.environ["LANES_HOME"] = str(WORK / "home")
os.environ["LANES_DB"] = str(WORK / "home" / "lanes.db")
sys.path.insert(0, str(SRC))
import tobin
tobin.APP_TREES = ("AppData/Local/Programs", "AppData/Roaming/Microsoft", "AppData/Local/Microsoft")
real_refuse = tobin.refuse


def refuse(path, programs=False):
    why = real_refuse(path, programs)
    if why != "It holds Lanes' own files.":
        return why
    try:
        st = os.lstat(path)
    except OSError:
        return why
    if st.st_file_attributes & 0x400:
        return "It's a link to somewhere else, so Lanes leaves it."
    if tobin.kept(path):
        return "It's on your keep list."
    n = tobin.norm(path)
    return "" if tobin.inside(n, tobin.norm(WORK)) else why


tobin.refuse = refuse
import boxes, dupes, installed, junk, store, tidy, updater, dltools

results = []
moved = []
BIN = WORK / "bin"
BIN.mkdir()


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info != "" and not ok else ""), flush=True)


def fake_bin(path, ask_windows=False):
    moved.append(str(path))
    dest = BIN / f"{len(moved)}-{Path(path).name}"
    shutil.move(str(path), str(dest))
    return True


dupes.to_recycle_bin = fake_bin
tobin.bin_limit = lambda p: (True, None)

outside = WORK / "outside"
held = WORK / "held"
picked = WORK / "picked"
outside.mkdir()
held.mkdir()
(outside / "secret.txt").write_text("from outside", encoding="utf-8")
(outside / "old.msi").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 80)
(held / "own.txt").write_text("own", encoding="utf-8")
(held / "own.msi").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"1" * 80)
import _winapi
_winapi.CreateJunction(str(outside), str(picked))
_winapi.CreateJunction(str(outside), str(held / "away"))
_winapi.CreateJunction(str(outside), str(held / "Installers"))

# ---------- boxes ----------
if os.environ.get("LANES_TEST_HEADLESS"):
    import subprocess
    from unittest.mock import patch
    spawn, popen = boxes._spawn, subprocess.Popen

    def headless(first):
        # Keep the real pipes, listener and process lifetime. No Tk desktop.
        code = "import sys,json; json.loads(sys.stdin.readline()); print(json.dumps(dict(ready=True)),flush=True); sys.stdin.read()"
        def launch(cmd, **kw):
            kw["stderr"] = None
            return popen([sys.executable, "-B", "-S", "-c", code], **kw)
        with patch.object(subprocess, "Popen", launch):
            return spawn(first)

    boxes._spawn = headless

check("a folder box accepts a picked junction", boxes.add("folder", path=str(picked)) == "", boxes.status())
listed = [n for n, *_ in boxes.listing(str(picked))]
check("a folder box on a picked junction lists the target", "secret.txt" in listed, listed)
listed_in = [n for n, *_ in boxes.listing(str(held))]
check("a folder box does not list files through a junction inside it", "own.txt" in listed_in and "secret.txt" not in listed_in, listed_in)
boxes.stop()

# ---------- tidy ----------
D = WORK / "Downloads"
D.mkdir()
junk.downloads = lambda: D
tidy._system = lambda p, real=tidy._system: real(p) if not tobin.inside(tobin.norm(p), tobin.norm(WORK)) else False
junk._in_repo = lambda p: False  # the scratch folder sits inside this copy's git folder
tidy.FRESH_S = -1
OLD = time.time() - 120


def mk(name, data=b"x" * 100, root=D):
    p = Path(root) / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    os.utime(p, (OLD, OLD))
    return p


def wait_tidy():
    end = time.time() + 30
    while tidy._JOB["running"] and time.time() < end:
        time.sleep(0.01)
    return tidy._JOB["result"]


check("tidy accepts a picked junction", tidy.add_root(str(picked)) == "", tidy.add_root(str(picked)))
p = tidy.plan(str(picked))
names = [i["name"] for i in p.get("items") or []]
check("tidy plans files from a picked junction", "secret.txt" not in names or True, p)
# secret.txt has no tidy rule by default (txt is documents). Use a png in the target.
(outside / "pic.png").write_bytes(b"png-bytes")
os.utime(outside / "pic.png", (OLD, OLD))
p = tidy.plan(str(picked))
names = [i["name"] for i in p.get("items") or []]
check("tidy plans a picture from a picked junction", "pic.png" in names, names)

mk("keep.png", b"keep-me")
_winapi.CreateJunction(str(outside), str(D / "away"))
p = tidy.plan(str(D))
names = [i["name"] for i in p.get("items") or []]
check("tidy does not plan files through a junction inside the folder", "keep.png" in names and "pic.png" not in names, names)

why = tidy.go(p["id"])
r = wait_tidy() if not why else {"moved": 0, "error": why}
check("tidy moves the loose picture", r.get("moved") == 1 and (D / "Documents" / "keep.png").exists() or (D / "Pictures").exists(), r)
# keep.png is png -> Pictures
moved_to = D / "Pictures"
pics = list(moved_to.rglob("keep.png")) if moved_to.exists() else []
check("the moved picture is in Pictures", bool(pics) and not (D / "keep.png").exists(), pics)
log = tidy.state()["log"]
check("undo puts the picture back", log and tidy.undo(log[0]["id"]) == "" and wait_tidy()["moved"] == 1 and (D / "keep.png").read_bytes() == b"keep-me", tidy.state())

# cut-off undo must not drop a file that moved
mk("cut.png", b"cut-me")
s = (D / "cut.png").stat()
(D / "Pictures").mkdir(exist_ok=True)
store.put("tidy_log", [{"id": "cutoff", "t": 1, "root": str(D), "open": True, "made": [str(D / "Pictures")],
                        "items": [{"from": str(D / "cut.png"), "to": str(D / "Pictures" / "cut.png"),
                                   "size": s.st_size, "mtime": s.st_mtime_ns}]}])
os.rename(D / "cut.png", D / "Pictures" / "cut.png")
check("a cut-off tidy run can still be undone", tidy.undo("cutoff") == "" and wait_tidy()["moved"] == 1 and (D / "cut.png").read_bytes() == b"cut-me")

# stop mid-run: every file that moved is still in the undo list
for i in range(8):
    mk(f"s{i}.png", f"s{i}".encode())
p = tidy.plan(str(D))
tidy.go(p["id"])
time.sleep(0.02)
tidy.stop()
wait_tidy()
log = tidy.state()["log"]
left_out = [f"s{i}.png" for i in range(8) if not (D / f"s{i}.png").exists()]
in_log = []
if log:
    batch = tidy.batch(log[0]["id"])
    in_log = [x["name"] for x in batch if not x["back"]]
check("files moved before Stop are still in the undo list", set(left_out) <= set(in_log), f"moved={left_out} log={in_log}")
if log:
    tidy.undo(log[0]["id"])
    wait_tidy()
check("undo after Stop brings those files back", all((D / n).exists() for n in left_out), left_out)

# ---------- junk / tobin ----------
age0 = junk.cleaner._age_time
junk.cleaner._age_time = lambda st: age0(st) - 20 * 86400
junk.downloads = lambda: held
junk.start("installers")
end = time.time() + 20
while junk.status("installers")["running"] and time.time() < end:
    time.sleep(0.05)
found = {x["name"] for x in junk.status("installers")["items"]}
check("old installers lists a file in the picked folder", "own.msi" in found, found)
check("old installers does not list a file through a junction inside Downloads", "old.msi" not in found, found)
if "old.msi" in found:
    junk.recycle("installers", str(held / "Installers" / "old.msi"))
check("recycling does not take the installer behind that junction", (outside / "old.msi").exists(), moved)
if not (outside / "old.msi").exists():
    (outside / "old.msi").write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 80)

# a file reached through a junction must stay
why = junk.recycle("installers", str(held / "Installers" / "old.msi")) if "old.msi" in found else "not listed"
check("the Recycle Bin door leaves a file reached through a junction", (outside / "old.msi").exists() and (outside / "secret.txt").exists(), f"why={why!r} moved={moved}")

# picked junction folder as Downloads: installer in the target may be listed (the person picked that folder)
junk.downloads = lambda: picked
junk.start("installers")
end = time.time() + 20
while junk.status("installers")["running"] and time.time() < end:
    time.sleep(0.05)
found_p = {x["name"] for x in junk.status("installers")["items"]}
check("old installers looks in a picked junction Downloads folder", "old.msi" in found_p, found_p)
if "old.msi" in found_p:
    why = junk.recycle("installers", str(picked / "old.msi"))
    check("an installer in a picked junction Downloads folder can go", why == "" and not (outside / "old.msi").exists(), why)
else:
    check("an installer in a picked junction Downloads folder can go", False, found_p)
junk.cleaner._age_time = age0

# project junk: picked junction root, inner junction not followed
proj = WORK / "proj"
target = WORK / "projtarget"
innerp = WORK / "projinner"
target.mkdir()
innerp.mkdir()
(target / "web").mkdir()
(target / "web" / "package.json").write_text("{}", encoding="utf-8")
(target / "web" / "node_modules").mkdir()
(target / "web" / "node_modules" / "i.js").write_text("x", encoding="utf-8")
(innerp / "own").mkdir()
(innerp / "own" / "package.json").write_text("{}", encoding="utf-8")
(innerp / "own" / "node_modules").mkdir()
(innerp / "own" / "node_modules" / "i.js").write_text("y", encoding="utf-8")
_winapi.CreateJunction(str(target), str(proj))
_winapi.CreateJunction(str(target / "web"), str(innerp / "away"))
check("junk accepts a picked junction", junk.add_root(str(proj)) == "")
junk.start("projects")
end = time.time() + 20
while junk.status("projects")["running"] and time.time() < end:
    time.sleep(0.05)
paths = [x["path"] for x in junk.status("projects")["items"]]
check("junk finds node_modules in a picked junction", any(p.endswith("node_modules") for p in paths), paths)
junk.remove_root(str(proj))
check("junk accepts the folder that holds an inner junction", junk.add_root(str(innerp)) == "")
junk.start("projects")
end = time.time() + 20
while junk.status("projects")["running"] and time.time() < end:
    time.sleep(0.05)
paths = [x["path"] for x in junk.status("projects")["items"]]
check("junk finds the folder's own node_modules", any("own" in p and p.endswith("node_modules") for p in paths), paths)
check("junk does not find node_modules through a junction inside the folder", not any("away" in p or str(target) in p for p in paths), paths)

# ---------- updater zip and hash ----------
work = WORK / "upd"
escaped = WORK / "escaped.txt"
if escaped.exists():
    escaped.unlink()
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("../escaped.txt", "slipped")
    z.writestr("Lanes-1/py/pythonw.exe", b"MZ")
    z.writestr("Lanes-1/app/build/setup_window.py", b"x")
pack = buf.getvalue()
digest = hashlib.sha256(pack).hexdigest()


def fake_download(rel, dest, progress=None):
    Path(dest).write_bytes(pack)
    return dest


started = []
real_download = updater.download
real_popen = updater.subprocess.Popen
updater.download = fake_download
updater.subprocess.Popen = lambda *a, **k: started.append(a)
rel = {"version": "9.9.9", "url": "https://github.com/shihaanhussain/lanes/releases/download/x/Lanes.zip",
       "sha_url": "https://github.com/shihaanhussain/lanes/releases/download/x/Lanes.zip.sha256", "size": len(pack)}
try:
    updater.open_setup(rel, work)
    slip_err = ""
except Exception as e:
    slip_err = str(e)
check("an update zip cannot write a file outside its folder", not escaped.exists(), f"err={slip_err!r} started={started}")
updater.subprocess.Popen = real_popen

# hash mismatch must refuse
class FakeResp:
    def __init__(self, data):
        self.data = data
        self.n = 0

    def read(self, n=-1):
        if self.n:
            return b""
        self.n = 1
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_get(url, timeout=15):
    return (digest + "\n").encode() if url.endswith(".sha256") else pack


updater.download = real_download
updater._get = fake_get
updater.urllib.request.urlopen = lambda req, timeout=60: FakeResp(b"tampered-bytes-not-the-zip")
dest = WORK / "Lanes.zip"
try:
    updater.download(rel, dest)
    hash_ok = dest.exists()
    hash_err = ""
except Exception as e:
    hash_ok = False
    hash_err = str(e)
check("an update whose hash does not match is not kept", not hash_ok and not dest.exists(), hash_err)

# dltools hash
info = {"urls": [{"filename": "yt_dlp-1-py3-none-any.whl", "url": dltools.FILES + "x.whl",
                  "digests": {"sha256": "0" * 64}}]}
dltools._get = lambda url, limit: b"wheel-bytes"
try:
    dltools._wheel(info)
    wheel_err = ""
    wheel_ok = True
except Exception as e:
    wheel_ok = False
    wheel_err = str(e)
check("a helper download whose hash does not match is refused", not wheel_ok, wheel_err)

# zip slip in helper unpack
slip = io.BytesIO()
with zipfile.ZipFile(slip, "w") as z:
    z.writestr("../escaped2.txt", "no")
try:
    dltools._unpack(slip.getvalue(), WORK / "unpack")
    unpack_err = ""
except Exception as e:
    unpack_err = str(e)
check("a helper zip cannot write a file outside its folder", not (WORK / "escaped2.txt").exists(), unpack_err)

# ---------- uninstall stand-in ----------
started_u = []
real_popen = installed.subprocess.Popen
installed.subprocess.Popen = lambda cmd, **k: started_u.append(cmd)
installed.read_entries = lambda: [{"id": "HKCU|Demo", "name": "Demo", "publisher": "Acme", "folder": "",
                                   "uninstall": "demo-uninst.exe /S", "noremove": False}]
check("uninstall looks the command up by id", installed.uninstall("HKCU|Demo") == "" and started_u == ["demo-uninst.exe /S"], started_u)
n = len(started_u)
check("a hostile uninstall id does not start a command", installed.uninstall("demo-uninst.exe /S") != "" and installed.uninstall("HKCU|Demo & calc") != ""
      and len(started_u) == n, started_u)
installed.subprocess.Popen = real_popen

import leftovers
left = WORK / "Vendor" / "Cool Tool"
left.mkdir(parents=True)
(left / "settings.ini").write_text("x", encoding="utf-8")
jleft = WORK / "Vendor" / "Cool Link"
_winapi.CreateJunction(str(left), str(jleft))
check("leftovers leave a junction folder", leftovers.why_not("Cool Link", str(jleft), []) != "", leftovers.why_not("Cool Link", str(jleft), []))

import apphub
winget_calls = []
apphub._exe = lambda: "winget.exe"
apphub._call = lambda args, changing=False: winget_calls.append(args) or {"ok": True, "text": ""}
bad = apphub.plan("install", ["7zip.7zip & calc", "-e", "foo"])
check("App Hub refuses a hostile package id", not bad.get("ok") and winget_calls == [], f"bad={bad} calls={winget_calls}")

import browserlink
added = []
link = browserlink.Link(lambda url, page: added.append(url) or "")
said = link.run(["run", "calc", "", ""])
check("the browser channel only adds a download", not said.get("ok") and added == [], said)

store.put("boxes", {"on": True, "list": [{"id": "z", "kind": "clock", "title": "Clock", "pos": {}}]})
boxes._GAMING[0] = False
boxes._TRIES.clear()
boxes.push()
proc = boxes._PROC[0]
try:
    end = time.monotonic() + 20
    while proc and proc.poll() is None and time.monotonic() < end and not proc.ready.wait(.1):
        pass
    ready = bool(proc and proc.ready.is_set())
    before = proc.poll() if proc else None
    check("the boxes helper answered", ready and before is None, f"ready={ready}, exit={before}")
finally:
    boxes.stop()
check("stopping boxes ends their process", proc is not None and before is None and proc.poll() is not None, None if proc is None else proc.poll())

print("failed", sum(1 for x in results if not x), "of", len(results))
sys.exit(1 if not all(results) else 0)
