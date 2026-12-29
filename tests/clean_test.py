"""End-to-end test of Lanes' disk cleanup on stand-in folders: nothing outside a scratch folder is touched.
Usage: py clean_test.py <lanes source folder> <scratch folder>
Checks the 24-hour rule for temp, junctions never followed, files in use skipped, read-only files removed,
anti-cheat paths left alone, closed-app rule, the admin job runner, and the app's clean worker and history."""
import json, os, shutil, subprocess, sys, time
from pathlib import Path

SRC, WORK = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(SRC))
os.environ["LANES_HOME"] = str(WORK / "home")
os.environ["LANES_DB"] = str(WORK / "home" / "lanes.db")
import cleaner  # noqa: E402

results = []


def check(name, ok, info=""):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info and not ok else ""))


def old(p, days=3):
    """Backdate a file or folder: modified, accessed and created."""
    import ctypes
    t = time.time() - days * 86400
    os.utime(p, (t, t))
    k = ctypes.windll.kernel32
    k.CreateFileW.restype = ctypes.c_void_p
    h = k.CreateFileW(str(p), 0x100, 7, None, 3, 0x02000000, None)  # FILE_WRITE_ATTRIBUTES, also for folders
    ft = ctypes.c_ulonglong(int((t + 11644473600) * 10_000_000))
    k.SetFileTime(ctypes.c_void_p(h), ctypes.byref(ft), None, None)
    k.CloseHandle(ctypes.c_void_p(h))


def old_modified_only(p, days=3):
    t = time.time() - days * 86400
    os.utime(p, (t, t))


def mk(p, size=1000, days=None):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x" * size)
    if days:
        old(p, days)
    return p


if WORK.exists():
    subprocess.run(["cmd", "/c", "rmdir", "/s", "/q", str(WORK)], capture_output=True)
WORK.mkdir(parents=True)
T, C, KEEP = WORK / "temp", WORK / "cache", WORK / "precious"

# --- temp: the 24-hour rule ---
mk(T / "old.tmp", 5000, days=3)
mk(T / "new.tmp", 7000)
mk(T / "olddir" / "a.bin", 3000, days=3); mk(T / "olddir" / "sub" / "b.bin", 2000, days=3)
old(T / "olddir" / "sub"); old(T / "olddir")
mk(T / "busydir" / "old.bin", 4000, days=3); mk(T / "busydir" / "fresh.log", 10)  # in use: stays whole
old(T / "busydir")
mk(T / "riotclient" / "x.log", 100, days=3); old(T / "riotclient")
ro = mk(T / "readonly.tmp", 600, days=3); os.chmod(ro, 0o444)
# just unzipped: an old modified date, but it arrived a moment ago
unz = mk(T / "unzipped.txt", 50); old_modified_only(unz)
# a Riot folder nested inside an innocent old folder: the whole item stays
mk(T / "Setup_old" / "Riot Vanguard" / "a.log", 70, days=3); mk(T / "Setup_old" / "other.bin", 90, days=3)
old(T / "Setup_old" / "Riot Vanguard"); old(T / "Setup_old")
# a name that merely contains "riot" is ordinary
mk(T / "Patriot" / "p.bin", 800, days=3); old(T / "Patriot")
# an old folder a running program still has a file open in: stays whole
lockf = mk(T / "lockdir" / "lib.bin", 700, days=3); mk(T / "lockdir" / "other.bin", 30, days=3); old(T / "lockdir")
# a junction inside an old folder, pointing at files that must never be touched
mk(KEEP / "keep.txt", 123)
(T / "linkdir").mkdir()
subprocess.run(["cmd", "/c", "mklink", "/J", str(T / "linkdir" / "j"), str(KEEP)], capture_output=True)
old(T / "linkdir")

# --- an app cache: no age rule, app must be closed, files in use skipped ---
mk(C / "Default" / "Cache" / "f1", 9000); mk(C / "Default" / "Cache" / "f2", 1000)
mk(C / "Profile 2" / "Code Cache" / "js" / "f3", 2000)
held = mk(C / "Default" / "Cache" / "held", 500)

cleaner.CATS.clear()
cleaner.CATS.update({
    "t_temp": dict(name="Test temp", group="Windows", paths=[str(T)], temp=True, on=True, note=""),
    "t_cache": dict(name="Test cache", group="Apps", paths=[str(C / "Default" / "Cache"), str(C / "Profile *" / "Code Cache")],
                    apps=["lanes-test-nothing.exe"], on=True, note=""),
    "t_blocked": dict(name="Test blocked", group="Apps", paths=[str(C)], apps=[Path(sys.executable).name], note=""),
    "t_admin": dict(name="Test admin", group="Windows", paths=[str(WORK / "admin")], admin=True, note=""),
    "t_missing": dict(name="Test missing", group="Apps", paths=[str(WORK / "nothere"), str(WORK / "no*")], note=""),
})
mk(WORK / "admin" / "dump.dmp", 4096, days=2)

# --- scan ---
s = cleaner.scan()
check("scan: temp counts only old, idle items", s["t_temp"]["bytes"] == 5000 + 3000 + 2000 + 600 + 800 + 730,
      s["t_temp"]["bytes"])
check("scan: cache counts every file", s["t_cache"]["bytes"] == 9000 + 1000 + 2000 + 500, s["t_cache"]["bytes"])
check("scan: running app blocks its cache", s["t_blocked"]["blocked"] == [Path(sys.executable).name.lower()],
      s["t_blocked"]["blocked"])
check("scan: missing folders are zero, not errors", s["t_missing"]["bytes"] == 0)
check("scan: node.exe running something else doesn't block", cleaner.running(["node.exe:lanes-nothing"]) == [])

# --- clean as a user ---
fh = open(held, "rb")  # in use
lk = open(lockf, "rb")
r = cleaner.clean(["t_temp", "t_cache", "t_blocked", "t_admin", "t_missing"])
fh.close(); lk.close()
check("temp: a just-unzipped file with an old date stays", unz.exists())
check("temp: a Riot folder nested in an old folder keeps the whole item",
      (T / "Setup_old" / "Riot Vanguard" / "a.log").exists() and (T / "Setup_old" / "other.bin").exists())
check("temp: a name that only contains 'riot' is cleaned", not (T / "Patriot").exists())
check("temp: a folder with a file open in a program stays whole",
      lockf.exists() and (T / "lockdir" / "other.bin").exists() and not (T / "lockdir.lanes-check").exists())
check("Riot rule is by whole name", cleaner._never(r"C:\T\riotclient\x") and cleaner._never(r"C:\Riot Games\x")
      and not cleaner._never(r"C:\Users\Patriot\AppData\Local\Temp") and not cleaner._never(r"C:\Call of Duty Vanguard\x"))
_t = os.environ.get("TEMP")
os.environ["TEMP"] = str(WORK)  # not a temp folder: must not be trusted
check("a %TEMP% that isn't a temp folder falls back to the standard one", cleaner._temp_dir() == str(cleaner.LOCAL / "Temp"))
os.environ["TEMP"] = str(T)
check("a real temp folder in %TEMP% is used", cleaner._temp_dir() == os.path.realpath(str(T)))
os.environ["TEMP"] = "relative\\temp"
check("a relative %TEMP% falls back", cleaner._temp_dir() == str(cleaner.LOCAL / "Temp"))
if _t is not None:
    os.environ["TEMP"] = _t
check("temp: old file gone", not (T / "old.tmp").exists())
check("temp: new file stays", (T / "new.tmp").exists())
check("temp: old folder gone", not (T / "olddir").exists())
check("temp: folder with a fresh file stays whole", (T / "busydir" / "old.bin").exists() and (T / "busydir" / "fresh.log").exists())
check("temp: anti-cheat path untouched", (T / "riotclient" / "x.log").exists())
check("temp: read-only old file removed", not ro.exists())
check("junction: files behind it survive", (KEEP / "keep.txt").exists())
check("junction: the link folder is gone", not (T / "linkdir").exists())
check("temp: freed matches what was found", r["t_temp"]["freed"] == 5000 + 3000 + 2000 + 600 + 800, r["t_temp"])
check("cache: unused files gone", not (C / "Default" / "Cache" / "f1").exists() and not (C / "Profile 2" / "Code Cache" / "js").exists())
check("cache: file in use skipped, counted", held.exists() and r["t_cache"]["skipped"] == 1, r["t_cache"])
check("cache: the cache folder itself stays", (C / "Default" / "Cache").is_dir())
check("blocked app: nothing deleted, says why", r["t_blocked"]["why"].startswith("close ") and held.exists())
check("admin place: left for the admin task", r["t_admin"]["why"] == "admin" and (WORK / "admin" / "dump.dmp").exists())
check("missing: no error", r["t_missing"]["why"] is None and r["t_missing"]["freed"] == 0)

# --- the elevated runner (run here as a user, on the stand-in admin folder) ---
home = WORK / "home"; home.mkdir(exist_ok=True)
(home / "clean-00000000000000000000000000000001.json").write_text(json.dumps({"t": 123.5, "ids": ["t_admin", "t_temp", "bogus"]}))
cleaner.run_job(home, "clean-00000000000000000000000000000001.json")
out = json.loads((home / "clean_result.json").read_text())
check("runner: only admin places from the job", set(out["result"]) == {"t_admin"}, out)
check("runner: admin place cleaned", not (WORK / "admin" / "dump.dmp").exists() and out["result"]["t_admin"]["freed"] == 4096)
check("runner: tagged with the job time", out["t"] == 123.5)

# --- the app's worker: user places, history kept in lanes.db ---
mk(T / "old2.tmp", 2500, days=5)
import importlib.util  # noqa: E402
spec = importlib.util.spec_from_file_location("lanes_app", SRC / "lanes_app.pyw")
app = importlib.util.module_from_spec(spec)
sys.argv = ["lanes_app.pyw", "--test-import"]
spec.loader.exec_module(app)
assert app.cleaner is cleaner  # same module: the test places are already in
api = app.Api()
app.tweaks.admin_ready = lambda: False  # the page scan without the admin task
sc = api.clean_scan()
check("app: scan lists every place", {c["id"] for c in sc["cats"]} == set(cleaner.CATS), sc["cats"])
check("app: scan gives drive space", sc["drives"] and all(d["size"] > d["free"] >= 0 for d in sc["drives"]))
check("app: scan lists what is left out", len(sc["left_out"]) >= 5)
st = api.clean_start(["t_temp", "nonsense"])
end = time.time() + 30
while api.clean_state()["running"] and time.time() < end:
    time.sleep(0.2)
st = api.clean_state()
check("app: clean finishes", not st["running"] and st["result"], st)
check("app: freed reported", st["result"]["freed"] == 2500 + 730, st["result"])
check("app: unknown ids ignored", "nonsense" not in st["result"]["result"])
check("app: last clean saved", app.store.get("clean:last")["freed"] == 2500 + 730)
check("app: total kept", app.store.get("clean:total") == 2500 + 730)

print(f"{sum(ok for _, ok in results)}/{len(results)} passed")
sys.exit(0 if all(ok for _, ok in results) else 1)
