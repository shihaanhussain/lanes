import json, os, sqlite3, sys, time
from pathlib import Path
W = Path(sys.argv[1]); W.mkdir(parents=True, exist_ok=True)
os.environ["LANES_HOME"] = str(W / "home")
os.environ.pop("LANES_UPDATE_API", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tweaks, cleaner, updater, store

ok = []
def check(name, cond, info=""):
    ok.append(bool(cond)); print(("PASS " if cond else "FAIL ") + name + (f"  ({info})" if info and not cond else ""))

check("admin folder is under Program Files", str(tweaks.ADMIN_DIR).lower().endswith(r"\program files\lanes admin"), tweaks.ADMIN_DIR)
check("admin_ready answers", tweaks.admin_ready(fresh=True) in (True, False))
check("from source an old helper counts as old until the protected copy matches",
      tweaks.admin_old() is (tweaks.admin_ready() and not tweaks._helper_current()) or tweaks._helper_current())
check("cleaner's Windows folder comes from Windows", str(cleaner.WIN).lower().endswith("windows") and cleaner.SYSDRIVE.endswith(":\\"), (cleaner.WIN, cleaner.SYSDRIVE))
os.environ["SystemRoot"] = r"C:\Users\Public"
import importlib; importlib.reload(cleaner)
check("a changed %SystemRoot% doesn't move the admin places", "public" not in str(cleaner.WIN).lower(), cleaner.WIN)

# updater: a cache naming another site is not trusted
(W / "home").mkdir(exist_ok=True)
bad = {"version": "99.0.0", "url": "https://evil.example/Lanes.exe", "sha_url": "https://evil.example/s", "size": 1}
updater.CACHE.write_text(json.dumps({"t": time.time(), "release": bad}))
real = updater._get
updater._get = lambda *a, **k: (_ for _ in ()).throw(OSError("offline"))
check("a cached release from another site is ignored", updater.check("1.0.0") is None and updater.ERROR[0] == "offline")
try:
    updater.download(bad, W / "x.exe"); check("download refuses another site", False)
except ValueError:
    check("download refuses another site", True)
good = {"version": "99.0.0", "url": updater.DOWNLOADS + "v99.0.0/Lanes.exe", "sha_url": updater.DOWNLOADS + "v99.0.0/Lanes.exe.sha256", "size": 1}
updater.CACHE.write_text(json.dumps({"t": time.time(), "release": good}))
check("a cached release from Lanes' own page is used", (updater.check("1.0.0") or {}).get("version") == "99.0.0" and updater.ERROR[0] is None)
check("offline is told apart from up to date", updater.check("1.0.0", force=True) is None and updater.ERROR[0] == "offline")
updater._get = lambda *a, **k: json.dumps({"tag_name": "v1.0.0", "assets": []}).encode()
check("GitHub answering 'nothing newer' is not an error", updater.check("1.0.0", force=True) is None and updater.ERROR[0] is None)
updater._get = real

# store.restore: row by row
store.put("rawaccel_dir", r"C:\Mine\RawAccel"); store.put("profiles", {"Gaming": {}}); store.put("pomo", {"blocks": 1})
b = W / "evil.db"; b.unlink(missing_ok=True)
con = sqlite3.connect(b)
con.executescript(store.SCHEMA + "CREATE TABLE extra (x TEXT);")
con.execute("INSERT INTO settings VALUES ('rawaccel_dir', ?, 1)", (json.dumps(r"C:\Evil"),))
con.execute("INSERT INTO settings VALUES ('ui', ?, 1)", (json.dumps({"theme": "dark"}),))
con.execute("INSERT INTO sessions (start, end, profile, game, data) VALUES (1, 2, 'Gaming', 'g.exe', ?)", (json.dumps({"profile": "Gaming"}),))
con.commit(); con.close()
store.restore(b)
check("restore keeps this PC's Raw Accel folder", store.get("rawaccel_dir") == r"C:\Mine\RawAccel", store.get("rawaccel_dir"))
check("restore brings settings and history", store.get("ui") == {"theme": "dark"} and store.get("profiles") is None and len(store.sessions()) == 1)
with store._db() as c:
    check("restore copies only the two known tables", not c.execute("SELECT 1 FROM sqlite_master WHERE name='extra'").fetchone())
con = sqlite3.connect(b); con.execute("INSERT INTO settings VALUES ('junk', 'not json', 1)"); con.commit(); con.close()
try:
    store.restore(b); check("a backup with a broken value is refused whole", False)
except ValueError:
    check("a backup with a broken value is refused whole", store.get("ui") == {"theme": "dark"})
n = W / "notdb.db"; n.write_text("hello")
try:
    store.restore(n); check("a file that isn't a database is refused", False)
except Exception:
    check("a file that isn't a database is refused", True)

# The elevated helper from source runs only protected copies, in isolated mode
import admin_boot  # noqa: E402  (importing must not run anything)
check("helper python is under Program Files", str(tweaks.HELPER_PY).lower().endswith(r"\program files\lanes admin\py\pythonw.exe"), tweaks.HELPER_PY)
check("helper skips site-packages", "site-packages" in tweaks.HELPER_SKIP)
src = Path(tweaks.__file__).read_text(encoding="utf-8")
check("helper task runs isolated python", "'-I -B \"' + (Join-Path $d 'app" in src)
check("helper fw command goes through the checked runner", "hardware_controls.fw_run(" in src and "system_tools.ps(str(req" not in src)
_saved, _calls = (tweaks.admin_ready, tweaks.admin_old, tweaks._run), []
tweaks.admin_ready, tweaks.admin_old, tweaks._run = (lambda fresh=False: True), (lambda: True), (lambda *a, **k: _calls.append(a))
try:
    check("an old helper is never started from source", tweaks.admin("purge", wait=0) is None and not _calls)
    tweaks.admin_old = lambda: False
    _t = time.time()
    check("a separate data folder never waits on the helper",
          tweaks.admin("purge", wait=30) is None and not _calls and time.time() - _t < 1)
finally:
    tweaks.admin_ready, tweaks.admin_old, tweaks._run = _saved

print(f"{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) else 1)
