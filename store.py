"""lanes.db: the one file that remembers what matters, kept in ~/.lanes whichever Lanes.exe runs.

  settings  your modes, vibrance levels, theme, Raw Accel folder and saved mouse curves (key -> JSON)
  sessions  every mode session: what was paused, peaks, and the frame-rate results the Smoothness tab compares

Runtime hand-offs between Lanes' own processes (state.json, the queue, the admin task's command and result files,
live frame times) stay as small files in ~/.lanes: they change every second and are not worth remembering.
SQLite in WAL mode, a fresh connection per call, so the window, the engine thread and the watcher can share it.
"""
import errno, heapq, json, math, os, re, sqlite3, stat, sys, threading, time
from collections import Counter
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


from contextlib import contextmanager, closing, ExitStack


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
        row = con.execute("SELECT CASE WHEN typeof(updated) IN ('integer','real') THEN updated ELSE 0 END "
                          "FROM settings WHERE key=?", (key,)).fetchone()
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


# Serialize approved workspace actions with database restore. The epoch also
# invalidates prompts open during a restore of identical workspace rows.
_workspace_restore_lock = threading.RLock()
_workspace_restore_epoch = 0
WORKSPACE210_APPROVAL = "workspace210_local_approval"
WORKSPACE210_LIMIT = 2 * 1024 * 1024  # Includes escaped paths and device identifiers in Workspace Plus.


def workspace210_snapshot(con=None):
    if con is None:
        with _db() as db:
            return workspace210_snapshot(db)
    # Limit the text inside SQLite before copying it into Python or decoding JSON.
    rows = con.execute("""
        SELECT key, CASE WHEN octet_length(value) <=
            CASE WHEN key='workspace210' THEN ? ELSE 64 END THEN value END
        FROM settings WHERE key IN ('workspace210', ?) LIMIT 3""", (WORKSPACE210_LIMIT, WORKSPACE210_APPROVAL)).fetchall()
    if len(rows) != len(dict(rows)) or any(not isinstance(value, str) for _, value in rows):
        raise ValueError("The saved workspaces could not be read.")
    return dict(rows)


def workspace210_write(expected, rows):
    data = json.dumps(rows)
    if len(data) > WORKSPACE210_LIMIT:
        raise ValueError("The saved workspaces are too large.")
    with _db() as con:
        con.execute("BEGIN IMMEDIATE")
        if expected != workspace210_snapshot(con):
            raise ValueError("Saved workspaces changed. Refresh and try again.")
        con.execute("INSERT OR REPLACE INTO settings VALUES ('workspace210',?,?)", (data, time.time()))
    WRITES[0] += 1


PERFORMANCE220_RELEASE = "performance220_release_early"
KEEP_ON_RESTORE = ("local_startup_signin","local_startup_delays",PERFORMANCE220_RELEASE,"profiles220_local_approval","alerts220_state","app_mode_rules210","drive_health_alerts","file_power_plan","file_power_folders","file_power_part","file_power_last","rawaccel_dir","sound_restore","audio_manual","rate_undo","saver_undo",
                   "slot_restore","desktop_mouse_restore","res_on","mon_before","mon_ramp_before","mon_look_on","mode_look_prev","mon_layer",
                   "tidy","tidy_seen","tidy_log","cli","phone","ai_on","ai_apps","proxies","proxy_use","proxy_undo",
                   "input_previous","onboard_previous","tone_restore","nv_fan_override","store_removed",
                   "removed_services","apo_config_backup","onboard_last_backup","replace220_local","recovery220_last",
                   "automation_studio220", "automation_studio220_clock")  # which folder's DLL Lanes loads is never taken from a backup file


def _stays(key):
    """This PC's own notes, such as what Undo puts back: a backup neither removes nor replaces them."""
    return key in KEEP_ON_RESTORE or key.endswith("_undo")


def backup(dest):
    """Copy every setting and all history into one .db file (SQLite's own online backup: safe while Lanes runs)."""
    with _db() as src, closing(sqlite3.connect(dest)) as out:
        src.backup(out)
    return Path(dest)


_RECOVERY_NAME = re.compile(r"lanes-[0-9]{8}-[0-9]{6}-[a-z0-9_]{8}\.db")
_RECOVERY_ERROR = "Could not read that automatic backup. Nothing changed."
_RECOVERY_ROWS = 20_000
_RECOVERY_BYTES = 8 * 1024 * 1024


def _recovery_file(folder, name):
    if not isinstance(name, str) or not _RECOVERY_NAME.fullmatch(name):
        raise ValueError(_RECOVERY_ERROR)
    path = folder / name
    info = path.lstat()
    if (_recovery_reparse(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or not 0 < info.st_size <= 128 * 1024 * 1024):
        raise ValueError(_RECOVERY_ERROR)
    return path


def _recovery_reparse(info):
    return getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


def _recovery_folder():
    folder = DB.parent.resolve() / "backups"
    info = folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or _recovery_reparse(info):
        raise ValueError(_RECOVERY_ERROR)
    return folder


def history_backups():
    """Offer the latest 25 eligible automatic snapshots by filename timestamp."""
    names = []
    try:
        folder = _recovery_folder()
        with os.scandir(folder) as entries:
            for entry in entries:
                if not _RECOVERY_NAME.fullmatch(entry.name):
                    continue
                try:
                    _recovery_file(folder, entry.name)
                except (OSError, ValueError):
                    continue
                if len(names) < 25:
                    heapq.heappush(names, entry.name)
                elif entry.name > names[0]:
                    heapq.heapreplace(names, entry.name)
    except FileNotFoundError:
        return []
    return sorted(names, reverse=True)[:25]


def _recovery_game(value):
    # The Games view uses the lowercased name in a file path and a settings lookup.
    return value is None or isinstance(value, str) and (
        not value or len(value) <= 100 and ".." not in value
        and re.fullmatch(r"[\w .()+'\-]+", value.lower()) is not None
    )


def _recovery_number(value):
    return type(value) in (int, float) and abs(value) <= 1e15


def _check_recovery_session(row):
    start, end, profile, game, data = row
    if not isinstance(data, str):
        raise ValueError(_RECOVERY_ERROR)
    size = len(data.encode("utf-8"))
    if size > 65_536:
        raise ValueError(_RECOVERY_ERROR)
    record = json.loads(data)
    if not isinstance(record, dict):
        raise ValueError(_RECOVERY_ERROR)
    for value in (start, end, record.get("start"), record.get("end")):
        if value is not None and not _recovery_number(value):
            raise ValueError(_RECOVERY_ERROR)
    for value in (profile, record.get("profile")):
        if value is not None and (not isinstance(value, str) or len(value) > 256):
            raise ValueError(_RECOVERY_ERROR)
    fps = record.get("fps")
    peak = record.get("peak")
    heat = record.get("heat")
    if any(value is not None and not isinstance(value, dict) for value in (fps, peak, heat)):
        raise ValueError(_RECOVERY_ERROR)
    if not all(_recovery_game(value) for value in (game, record.get("game"), (fps or {}).get("game"))):
        raise ValueError(_RECOVERY_ERROR)
    for column, actual in ((start, record.get("start")), (end, record.get("end")),
                           (profile, record.get("profile")), (game, (fps or {}).get("game") or record.get("game"))):
        if actual is not None and actual != column:
            raise ValueError(_RECOVERY_ERROR)
    if fps:
        for key in ("frames", "seconds", "duration_ms", "low1", "low01"):
            if key in fps and not _recovery_number(fps[key]):
                raise ValueError(_RECOVERY_ERROR)
        if fps.get("frames") and not (
            fps["frames"] > 0 and fps.get("game") and isinstance(record.get("profile"), str)
            and "low1" in fps and "low01" in fps
        ):
            raise ValueError(_RECOVERY_ERROR)
    if any(not _recovery_number(value) for value in
           ((heat or {}).get(key, 0) for key in ("gpu_slow_s", "cpu_slow_s"))):
        raise ValueError(_RECOVERY_ERROR)
    pending = [(record, 0)]
    while pending:
        value, depth = pending.pop()
        if depth > 16 or isinstance(value, float) and not math.isfinite(value):
            raise ValueError(_RECOVERY_ERROR)
        if isinstance(value, (dict, list)):
            pending.extend((child, depth + 1) for child in (value.values() if isinstance(value, dict) else value))
    return size, json.dumps(record, sort_keys=True, separators=(",", ":"))


@contextmanager
def _open_snapshot(name):
    """Hold the directory chain and file against replacement until SQLite closes."""
    from tobin import _pin_keep_component
    folder = _recovery_folder()
    with ExitStack() as pins:
        for directory in (*reversed(folder.parents), folder):
            if directory == directory.parent:
                continue
            _pin_keep_component(pins, str(directory))
            if _recovery_reparse(directory.lstat()):
                raise ValueError(_RECOVERY_ERROR)
        path = _recovery_file(folder, name)
        _pin_keep_component(pins, str(path))
        _recovery_file(folder, name)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as source:
            yield source


_recovery_lock = threading.Lock()


def recover_history(name):
    """Add missing rows from a local automatic backup in one transaction."""
    columns = "start, end, profile, game, data"
    incoming = Counter()
    originals = {}
    try:
        deadline = time.monotonic() + 10
        # Automatic snapshots are standalone. Ignore any sidecar files beside them.
        with _open_snapshot(name) as source:
            source.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 70_000)
            source.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
            source.execute("PRAGMA trusted_schema=OFF")
            db_safety.check_version(source)
            tables = {row[1]: row[2] for row in source.execute("PRAGMA main.table_list")}
            if any(tables.get(table) != "table" for table in ("settings", "sessions")):
                raise ValueError(_RECOVERY_ERROR)
            size = 0
            for index, row in enumerate(source.execute(f"SELECT {columns} FROM main.sessions")):
                if index == _RECOVERY_ROWS or time.monotonic() > deadline:
                    raise ValueError(_RECOVERY_ERROR)
                length, canonical = _check_recovery_session(row)
                size += length
                if size > _RECOVERY_BYTES:
                    raise ValueError(_RECOVERY_ERROR)
                key = (*row[:4], canonical)
                incoming[key] += 1
                originals.setdefault(key, row)
    except (OSError, sqlite3.Error, ValueError, RecursionError):
        raise ValueError(_RECOVERY_ERROR) from None

    if not incoming:
        return 0
    # Serialize recoveries only. A deferred transaction leaves writers free
    # during comparison. A concurrent WAL change refuses the upgrade safely.
    with _recovery_lock, _db() as con:
        con.execute("BEGIN")
        keys = {row[:4] for row in incoming}
        con.set_progress_handler(lambda: time.monotonic() > deadline, 1000)
        try:
            for row in con.execute(f"SELECT {columns} FROM sessions"):
                if time.monotonic() > deadline:
                    raise ValueError(_RECOVERY_ERROR)
                if row[:4] not in keys:
                    continue
                canonical = json.dumps(json.loads(row[4]), sort_keys=True, separators=(",", ":"))
                key = (*row[:4], canonical)
                if key in incoming:
                    incoming[key] -= 1
                    if not incoming[key]:
                        del incoming[key]
                    if not incoming:
                        return 0
            added = sum(incoming.values())
            limit = _limit(con)
            if limit and con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] + added > limit:
                raise ValueError("Recovery would exceed your session history limit. Choose Keep all and try again.")
            con.executemany(f"INSERT INTO sessions ({columns}) VALUES (?,?,?,?,?)",
                            (originals[key] for key in incoming.elements()))
        finally:
            con.set_progress_handler(None, 0)
    return added


class RestoreError(ValueError):
    """A restore failure that can be shown without disclosing database contents."""


def _before_restore(size):
    from file_power import _pin_folder
    directory = DB.parent / "backups"
    with ExitStack() as pins:
        for parent in reversed(directory.parents):
            pins.enter_context(_pin_folder(parent))
        directory.mkdir(exist_ok=True)
        pins.enter_context(_pin_folder(directory))
        saved = db_safety.before_upgrade(DB, restore_size=size)
        if not saved or not saved.is_file():
            raise RestoreError("Could not verify a safety copy. Restore stopped.")
        return saved


def restore(src):
    """Restore a consistent snapshot and return the verified pre-restore copy."""
    global _workspace_restore_epoch
    saved = None
    try:
        if DB.exists() and Path(src).samefile(DB):
            raise RestoreError("Choose a backup file instead of the active Lanes database.")
        with _workspace_restore_lock, closing(sqlite3.connect(Path(src).resolve().as_uri()+"?mode=ro", uri=True)) as other:
            other.execute("PRAGMA trusted_schema=OFF")
            other.execute("BEGIN")
            db_safety.check_version(other)
            tables = {r[0] for r in other.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"settings", "sessions"} <= tables or other.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("not a Lanes backup")
            size = other.execute("PRAGMA page_count").fetchone()[0] * other.execute("PRAGMA page_size").fetchone()[0]

            # Reject oversized definitions before the streaming restore fetches their values.
            workspace210_snapshot(other)

            def settings():
                for key, value, when in other.execute(
                    "SELECT key, value, CASE WHEN typeof(updated) IN ('integer','real') THEN updated END FROM settings"
                ):
                    if not isinstance(key, str) or not isinstance(value, str):
                        raise ValueError("not a Lanes backup")
                    # Restore workspace definitions, with fresh local picks required.
                    if key == WORKSPACE210_APPROVAL:
                        continue
                    if _stays(key) or key == "history_limit":  # require fresh consent after restoring history
                        continue
                    if key == "workspace210":
                        from workspace210_data import clean_rows
                        value = json.dumps(clean_rows(json.loads(value), restored=True))
                        if len(value) > WORKSPACE210_LIMIT:
                            raise ValueError("Oversized workspaces")
                    else:
                        json.loads(value)
                    yield key, value, float(when or 0)

            def sessions():
                for start, end, profile, game, data in other.execute("SELECT start, end, profile, game, data FROM sessions"):
                    if not isinstance(json.loads(data), dict):
                        raise ValueError("not a Lanes backup")
                    yield start, end, None if profile is None else str(profile), None if game is None else str(game), data

            # Validate before making a permanent copy. Both passes stream the same read transaction.
            for rows in (settings(), sessions()):
                for _ in rows:
                    pass
            with _db() as con:
                # Exclude other writers from snapshot through commit. SQLite rolls back on failure.
                con.execute("BEGIN IMMEDIATE")
                try:
                    saved = _before_restore(size)
                except (ValueError, OSError, sqlite3.Error) as exc:
                    if getattr(exc, "errno", None) == errno.ENOSPC:
                        raise RestoreError("Not enough space for a safe restore. Free space and try again.") from exc
                    raise RestoreError("Could not verify a safety copy. Check the backups folder and free space.") from exc
                from profiles220 import restore_rows
                restored = restore_rows(con, other, settings())
                old = [(k,) for k, in con.execute("SELECT key FROM settings").fetchall() if not _stays(k)]
                con.executemany("DELETE FROM settings WHERE key=?", old)
                con.execute("DELETE FROM sessions")
                con.executemany("INSERT INTO settings VALUES (?,?,?)", restored)
                con.executemany("INSERT INTO sessions (start, end, profile, game, data) VALUES (?,?,?,?,?)", sessions())
            _workspace_restore_epoch += 1
    except RestoreError:
        raise
    except (ValueError, TypeError, OSError, sqlite3.Error, RecursionError, OverflowError) as exc:
        if saved:
            raise RestoreError(f"Restore failed. Changes rolled back. Safety copy in backups: {saved.name}") from exc
        raise RestoreError("Restore stopped. Check that the backup is readable and compatible with this version of Lanes.") from exc
    WRITES[0] += 1
    return saved
