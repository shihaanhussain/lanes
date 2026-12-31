"""Database recovery in a throwaway profile. No cleanup of user history."""
import os, sqlite3, json, sys
from contextlib import closing, nullcontext
from types import SimpleNamespace
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import db_safety as safe,store
assert os.environ.get("LANES_HOME") and store.DB.parent==Path(os.environ["LANES_HOME"])
assert safe.before_upgrade() is None
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

def check_history_recovery():
    with patch.object(store, "DB", store.DB.parent / "recovery" / "lanes.db"), patch.object(store, "_ready", False):
        assert store.history_backups() == []
        duplicate = {"start": 1, "profile": "Focus"}
        store.add_session(duplicate)
        store.add_session(duplicate)
        store.add_session({"start": 2, "profile": "Code"})
        store.put("profiles", {"Old": {}})
        store.put("rate_undo", 125)
        source = safe.before_upgrade(store.DB)
        assert store.history_backups() == [source.name]

        # A different live database can reuse the same numeric session IDs.
        with patch.object(store, "DB", store.DB.with_name("live.db")), patch.object(store, "_ready", False):
            store.add_session({"start": 3})
            store.add_session(duplicate)
            store.put("profiles", {"Current": {}})
            store.put("rate_undo", 500)
            store.set_history_limit(100)
            with store._db() as db:
                settings = db.execute("SELECT * FROM settings ORDER BY key").fetchall()
                live = db.execute("SELECT * FROM sessions ORDER BY id").fetchall()
            with ThreadPoolExecutor(max_workers=2) as pool:
                assert sorted(pool.map(store.recover_history, [source.name] * 2)) == [0, 2]
            assert [s["start"] for s in store.sessions()] == [1, 1, 2, 3]
            with store._db() as db:
                assert db.execute("SELECT * FROM settings ORDER BY key").fetchall() == settings
                assert db.execute("SELECT * FROM sessions ORDER BY id LIMIT 2").fetchall() == live

            for i in range(96):
                store.add_session({"start": 10 + i})
            larger = safe.before_upgrade(store.DB)
            with closing(sqlite3.connect(larger)) as backup, backup:
                backup.execute("INSERT INTO sessions (start,data) VALUES (?,?)", (108, '{"start":108}'))
            before = store.sessions()
            try:
                store.recover_history(larger.name)
            except ValueError as exc:
                assert "history limit" in str(exc)
            else:
                raise AssertionError("recovery exceeded the configured limit")
            assert store.sessions() == before and store.backup_status()["limit"] == 100

            store.set_history_limit(0)
            with closing(sqlite3.connect(larger)) as backup, backup:
                backup.execute("INSERT INTO sessions (data) VALUES (?)", ('{"game":"../outside.exe"}',))
            for name in (larger.name, "../" + source.name, str(source), source.name + ":x", None):
                try:
                    store.recover_history(name)
                except ValueError as exc:
                    assert str(exc) == store._RECOVERY_ERROR
                else:
                    raise AssertionError("invalid backup was accepted")
            assert store.sessions() == before
            with closing(sqlite3.connect(larger)) as backup, backup:
                backup.execute("DELETE FROM sessions WHERE start IS NULL")
            with patch.object(store, "_RECOVERY_ROWS", 1):
                try:
                    store.recover_history(larger.name)
                except ValueError:
                    pass
                else:
                    raise AssertionError("backup row limit was ignored")
            assert store.sessions() == before
            with closing(sqlite3.connect(larger)) as backup, backup:
                backup.execute("PRAGMA user_version=0")
            with store._db() as db:
                db.execute("""CREATE TRIGGER block_recovery BEFORE INSERT ON sessions
                              BEGIN SELECT RAISE(ABORT, 'disposable profile is read-only'); END""")
            try:
                store.recover_history(larger.name)
            except sqlite3.IntegrityError:
                pass
            else:
                raise AssertionError("failed recovery was reported as success")
            assert store.sessions() == before
            with store._db() as db:
                db.execute("DROP TRIGGER block_recovery")
            assert store.recover_history(larger.name) == 1
            assert store.sessions()[-1] == {"start": 108}


def check_recovery_edges():
    with patch.object(store, "DB", store.DB.parent / "edge" / "lanes.db"), patch.object(store, "_ready", False):
        item = {"start": 1, "profile": "Focus", "game": "Baldur's Gate 3.exe"}
        store.add_session(item)
        source = safe.before_upgrade(store.DB)
        entries = [SimpleNamespace(name="other")] * 4096 + [SimpleNamespace(name=source.name)]
        with patch.object(os, "scandir", return_value=nullcontext(entries)):
            assert store.history_backups() == [source.name]
        with store._db() as db:
            db.execute("UPDATE sessions SET data=?", (json.dumps(dict(reversed(list(item.items())))),))
        with store._open_snapshot(source.name) as snapshot:
            try:
                with source.open("r+b"):
                    raise AssertionError("backup file was writable during recovery")
            except PermissionError:
                pass
        # Acquiring a second write lock during the live comparison must not block.
        loads = json.loads
        comparisons = []
        def verify_writer(raw):
            if raw.startswith('{"game"'):
                with closing(sqlite3.connect(store.DB, timeout=0)) as writer:
                    writer.execute("BEGIN IMMEDIATE")
                    writer.rollback()
                    comparisons.append(True)
            return loads(raw)
        with patch.object(store.json, "loads", side_effect=verify_writer):
            assert store.recover_history(source.name) == 0
        assert comparisons and store.sessions() == [item]
        with patch.object(store.time, "monotonic", side_effect=[0, 1, 12]):
            try:
                store.recover_history(source.name)
            except ValueError:
                pass
            else:
                raise AssertionError("live scan exceeded the time budget")
        for invalid in ({"start":20}, {"heat":{"gpu_slow_s":{}}}, {"heat":{"cpu_slow_s":[]}}):
            try:
                store._check_recovery_session((1, 2, None, None, json.dumps(invalid)))
            except ValueError:
                pass
            else:
                raise AssertionError("invalid session accepted")
        with closing(sqlite3.connect(source)) as backup, backup:
            backup.execute("DELETE FROM sessions")
        with patch.object(store, "_db", side_effect=AssertionError("empty recovery scanned live history")):
            assert store.recover_history(source.name) == 0


def check_full_restore():
    with patch.object(store, "DB", store.DB.parent / "restore" / "lanes.db"), patch.object(store, "_ready", False):
        store.put("example", "incoming")
        store.add_session({"start": 1, "profile": "Focus"})
        source = safe.before_upgrade(store.DB)
        store.put("example", "original")
        store.put("rate_undo", 125)
        store.add_session({"start": 2, "profile": "Code"})
        directory = source.parent

        def refused(reason, path=source):
            try:
                store.restore(path)
            except store.RestoreError as exc:
                assert reason in str(exc), exc
            else:
                raise AssertionError("restore should have failed")
            assert store.get("example") == "original" and store.get("rate_undo") == 125
            assert store.backup_status()["count"] == 2

        refused("active Lanes database", store.DB)
        with patch.object(safe.shutil, "disk_usage", return_value=SimpleNamespace(free=1 << 30)):
            refused("Not enough space")
        with patch.object(safe, "before_upgrade", return_value=None):
            refused("safety copy")
        assert list(directory.iterdir()) == [source]
        with store._db() as db:
            db.execute("CREATE TRIGGER fail_restore BEFORE INSERT ON sessions BEGIN SELECT RAISE(ABORT, 'abort'); END")
        refused("rolled back")
        with store._db() as db:
            db.execute("DROP TRIGGER fail_restore")
            saved = store.restore(source)
        assert saved.parent == directory and saved.name.startswith("before-restore-")
        assert len(list(directory.glob("before-restore-*.db"))) == 2
        assert store.get("example") == "incoming" and store.get("rate_undo") == 125
        assert store.backup_status()["count"] == 1
        assert store.history_backups() == [source.name]
        store.restore(saved)
        assert store.get("example") == "original" and store.backup_status()["count"] == 2
        assert saved.exists()

check_full_restore()
check_recovery_edges()
check_history_recovery()
for i in range(105):
    store.add_session({"start":i, "profile":"Focus"})
assert store.backup_status() == dict(count=105, limit=0, backups=0)
for invalid in (True, -1, 1, "100"):
    try: store.set_history_limit(invalid)
    except ValueError: pass
    else: raise AssertionError("bad limit")
with patch.object(safe, "before_upgrade", side_effect=OSError("full")):
    try: store.set_history_limit(100)
    except OSError: pass
    else: raise AssertionError("unprotected history change")
assert store.backup_status()["count"] == 105
assert store.set_history_limit(100) == dict(count=100, limit=100, backups=1)
store.add_session({"start":105})
assert len(store.sessions()) == 100 and store.sessions()[0]["start"] == 6
store.restore(next((store.DB.parent/"backups").glob("*.db")))
assert store.backup_status()["count"] == 105 and store.backup_status()["limit"] == 0
with store._db() as db:
    db.execute("DELETE FROM sessions")
store.put("example", 10)
with closing(sqlite3.connect(store.DB)) as db:
    assert safe.check_version(db)==1
    db.execute("PRAGMA user_version=0")
    db.execute("INSERT INTO sessions (profile,data) VALUES ('Focus','{}')")
    db.commit()
    first=safe.before_upgrade()
    store._ready=False
    assert store.get("example")==10 and safe.check_version(db)==1
    second=safe.before_upgrade()
    assert first!=second
    with closing(sqlite3.connect(first)) as check:
        assert safe.check_version(check)==0
        assert check.execute("SELECT profile FROM sessions").fetchall()==[("Focus",)]
        assert check.execute("PRAGMA integrity_check").fetchone()==("ok",)
    store.put("example",20)
    store.restore(first)
    assert store.get("example")==10
    with closing(sqlite3.connect(second)) as future:
        future.execute("PRAGMA user_version=99")
    try: store.restore(second)
    except ValueError: pass
    else: raise AssertionError("newer schema accepted")
    db.execute("PRAGMA user_version=99")
    store._ready=False
    try: store.put("example",50)
    except ValueError: pass
    else: raise AssertionError("newer database modified")
    assert db.execute("SELECT value FROM settings WHERE key='example'").fetchone()[0]=="10"
    assert db.execute("SELECT count(*) FROM sessions").fetchone()[0]==1
print("Verified WAL snapshot, restore, preserved history and newer-schema refusal.")
