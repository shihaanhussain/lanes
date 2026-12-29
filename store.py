"""lanes.db: the one file that remembers what matters, kept in ~/.lanes whichever Lanes.exe runs.

  settings  your modes, vibrance levels, theme, Raw Accel folder and saved mouse curves (key -> JSON)
  sessions  every mode session: what was paused, peaks, and the frame-rate results the Smoothness tab compares

Runtime hand-offs between Lanes' own processes (state.json, the queue, the admin task's command and result files,
live frame times) stay as small files in ~/.lanes: they change every second and are not worth remembering.
SQLite in WAL mode, a fresh connection per call, so the window, the engine thread and the watcher can share it.
"""
import json, os, re, sqlite3, sys, threading, time
import db_safety
from pathlib import Path

HOME = Path(os.environ.get("LANES_HOME") or Path.home() / ".lanes")


def db_path():
    if os.environ.get("LANES_DB"):
        return Path(os.environ["LANES_DB"])
    return HOME / "lanes.db"  # one place for every copy of Lanes.exe: moving or installing the exe keeps settings


def _adopt_old_db(dest):
    """Before 1.7 the database sat next to Lanes.exe (a OneDrive Desktop folder for some). First run after:
    copy the newest of those into ~/.lanes. The old file is left where it is."""
    if dest.exists() or not getattr(sys, "frozen", False) or os.environ.get("LANES_HOME") or os.environ.get("LANES_DB"):
        return
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    olds = [f for f in (Path(sys.executable).resolve().with_name("lanes.db"), local / "Programs" / "Lanes" / "lanes.db")
            if f.exists()]
    if not olds:
        return
    old = max(olds, key=lambda f: f.stat().st_mtime)
    tmp = dest.with_suffix(".db.part")
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp.unlink(missing_ok=True)
        src = sqlite3.connect(old.resolve().as_uri()+"?mode=ro", uri=True, timeout=15)
        out = sqlite3.connect(tmp)
        try:
            src.backup(out)  # SQLite's own copy: includes what is still in the old file's write-ahead log
        finally:
            src.close(); out.close()
        os.replace(tmp, dest)
    except (OSError, sqlite3.Error):
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


DB = db_path()
_adopt_old_db(DB)
SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (id INTEGER PRIMARY KEY, start REAL, end REAL, profile TEXT, game TEXT,
                                     data TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS sessions_game ON sessions (game, profile);
"""
_ready = False
_init_lock = threading.Lock()


from contextlib import contextmanager, closing


_mine = threading.local()
WRITES = [0]  # goes up with every setting this process saves, so a loop can tell when to read again


@contextmanager
def one():
    """Every read and write inside shares one connection. Opening the file costs far more than reading from it, and
    the window asks for some thirty settings a second. Also works as a decorator: @store.one()."""
    if getattr(_mine, "con", None):
        yield
        return
    with _db() as con:
        _mine.con = con
        try:
            yield
        finally:
            _mine.con = None


@contextmanager
def _db():
    global _ready
    if getattr(_mine, "con", None):
        with _mine.con:  # still saved at once, not when the block ends
            yield _mine.con
        return
    DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB, timeout=15)) as con, con:
        if not _ready:
            with _init_lock:
                if not _ready:
                    version = db_safety.check_version(con)
                    con.execute("PRAGMA journal_mode=WAL")
                    con.executescript(SCHEMA)
                    _import_old_files(con)
                    if version == 0:
                        con.execute(f"PRAGMA user_version={db_safety.SCHEMA_VERSION}")
                    _ready = True
        yield con


def get(key, default=None):
    with _db() as con:
        row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    try:
        return json.loads(row[0]) if row else default
    except ValueError:  # damaged: the caller goes on with its default, and what was there is kept beside it
        try:
            kept = DB.with_name(f"damaged-{re.sub(r'[^a-z0-9_]', '', str(key).lower())}.txt")
            if not kept.exists():
                kept.write_text(str(row[0]), encoding="utf-8")
        except OSError:
            pass
        return default


def updated(key):
    with _db() as con:
        row = con.execute("SELECT updated FROM settings WHERE key=?", (key,)).fetchone()
    return row[0] if row else 0.0


def put(key, value):
    with _db() as con:
        con.execute("INSERT INTO settings VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, "
                    "updated=excluded.updated", (key, json.dumps(value), time.time()))
    WRITES[0] += 1


def delete(key):
    with _db() as con:
        con.execute("DELETE FROM settings WHERE key=?", (key,))
    WRITES[0] += 1


HISTORY_LIMITS = (0, 100, 500, 1000)


def _limit(con):
    row = con.execute("SELECT value FROM settings WHERE key='history_limit'").fetchone()
    return int(row[0]) if row and row[0] in ("100", "500", "1000") else 0


def _trim(con, limit):
    if limit:
        con.execute("DELETE FROM sessions WHERE id NOT IN "
                    "(SELECT id FROM sessions ORDER BY start DESC, id DESC LIMIT ?)", (limit,))


def backup_status():
    with _db() as con:
        count = con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
        limit = _limit(con)
    files = list((DB.parent / "backups").glob("lanes-*.db"))
    return dict(count=count, limit=limit, backups=len(files))


def set_history_limit(limit):
    if type(limit) is not int or limit not in HISTORY_LIMITS:
        raise ValueError("Choose a listed history limit.")
    with _db() as con:
        con.execute("BEGIN IMMEDIATE")
        if limit and con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] > limit:
            if not db_safety.before_upgrade(DB):
                raise RuntimeError("Could not back up history. Nothing changed.")
            _trim(con, limit)
        con.execute("INSERT OR REPLACE INTO settings VALUES ('history_limit',?,?)", (str(limit), time.time()))
    WRITES[0] += 1
    return backup_status()


def add_session(rec):
    fps = rec.get("fps") or {}
    with _db() as con:
        con.execute("INSERT INTO sessions (start, end, profile, game, data) VALUES (?,?,?,?,?)",
                    (rec.get("start"), rec.get("end"), rec.get("profile"), fps.get("game") or rec.get("game"),
                     json.dumps(rec)))
        _trim(con, _limit(con))


def sessions(limit=None):
    q = "SELECT data FROM sessions ORDER BY start" + (f" DESC LIMIT {int(limit)}" if limit else "")
    with _db() as con:
        rows = [json.loads(r[0]) for r in con.execute(q)]
    return rows[::-1] if limit else rows


def text_of(path):
    """A file a person may have edited: UTF-8 as Notepad saves it, or this PC's older encoding."""
    data = path.read_bytes()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return path.read_text()


def _import_old_files(con):
    """First run after 1.3: bring in the JSON files earlier versions kept in ~/.lanes. Nothing is deleted."""
    have = {r[0] for r in con.execute("SELECT key FROM settings")}
    for key, name in (("profiles", "profiles.json"), ("vibrance", "vibrance.json"), ("ui", "ui.json")):
        f = HOME / name
        if key not in have and f.exists():
            try:
                con.execute("INSERT INTO settings VALUES (?,?,?)", (key, json.dumps(json.loads(text_of(f))),
                                                                    f.stat().st_mtime))
            except (OSError, ValueError):
                pass
    f = HOME / "rawaccel_dir.txt"
    if "rawaccel_dir" not in have and f.exists():
        con.execute("INSERT INTO settings VALUES (?,?,?)", ("rawaccel_dir", json.dumps(text_of(f).strip()),
                                                            time.time()))
    f = HOME / "sessions.jsonl"
    if f.exists() and not con.execute("SELECT 1 FROM sessions LIMIT 1").fetchone():
        for line in f.read_bytes().splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue  # a half-written line from a crash
            if not isinstance(rec, dict):
                continue
            fps = rec.get("fps") if isinstance(rec.get("fps"), dict) else {}
            fields = (rec.get("start"), rec.get("end"), rec.get("profile"), fps.get("game") or rec.get("game"))
            if any(isinstance(v, (dict, list)) for v in fields):
                continue
            con.execute("INSERT INTO sessions (start, end, profile, game, data) VALUES (?,?,?,?,?)",
                        (*fields, json.dumps(rec)))
    con.commit()


def checkpoint():
    """Fold the WAL into lanes.db so the single file is complete (before moving it on uninstall)."""
    with _db() as con:
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")


KEEP_ON_RESTORE = ("drive_health_alerts","file_power_plan","file_power_part","file_power_last","rawaccel_dir","sound_restore","audio_manual","rate_undo","saver_undo",
                   "slot_restore","desktop_mouse_restore","res_on","mon_before","mon_ramp_before","mon_look_on","mode_look_prev","mon_layer",
                   "tidy","tidy_seen","tidy_log","cli","phone","ai_on","ai_apps","proxies","proxy_use","proxy_undo",
                   "input_previous","onboard_previous","tone_restore","nv_fan_override","store_removed",
                   "removed_services","apo_config_backup","onboard_last_backup")  # which folder's DLL Lanes loads is never taken from a backup file


def _stays(key):
    """This PC's own notes, such as what Undo puts back: a backup neither removes nor replaces them."""
    return key in KEEP_ON_RESTORE or key.endswith("_undo")


def backup(dest):
    """Copy every setting and all history into one .db file (SQLite's own online backup: safe while Lanes runs)."""
    with _db() as src, closing(sqlite3.connect(dest)) as out:
        src.backup(out)
    return Path(dest)


def restore(src):
    """Replace settings and history with a backup made by backup(). Refuses a file that isn't a Lanes backup."""
    other = sqlite3.connect(Path(src).resolve().as_uri()+"?mode=ro", uri=True)
    try:
        db_safety.check_version(other)
        tables = {r[0] for r in other.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"settings", "sessions"} <= tables:
            raise ValueError("not a Lanes backup")
        # Row by row, never the file as a whole: only the two known tables, every value must be JSON, and
        # settings that name a folder on the PC the backup came from stay as they are here.
        settings = []
        for key, value, when in other.execute("SELECT key, value, updated FROM settings"):
            if not isinstance(key, str) or not isinstance(value, str):
                raise ValueError("not a Lanes backup")  # damaged: nothing here is replaced
            if _stays(key) or key == "history_limit":  # require fresh consent after restoring history
                continue
            json.loads(value)
            settings.append((key, value, float(when or 0)))
        sessions = []
        for start, end, profile, game, data in other.execute("SELECT start, end, profile, game, data FROM sessions"):
            if not isinstance(json.loads(data), dict):
                raise ValueError("not a Lanes backup")
            sessions.append((start, end, None if profile is None else str(profile),
                             None if game is None else str(game), data))
    finally:
        other.close()
    with _db() as con:  # one transaction: all of it or none
        old = [(k,) for k, in con.execute("SELECT key FROM settings").fetchall() if not _stays(k)]
        con.executemany("DELETE FROM settings WHERE key=?", old)
        con.execute("DELETE FROM sessions")
        con.executemany("INSERT INTO settings VALUES (?,?,?)", settings)
        con.executemany("INSERT INTO sessions (start, end, profile, game, data) VALUES (?,?,?,?,?)", sessions)

