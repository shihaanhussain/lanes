"""Database recovery in a throwaway profile. No cleanup of user history."""
import os, sqlite3, sys
from contextlib import closing
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import db_safety as safe,store
assert os.environ.get("LANES_HOME") and store.DB.parent==Path(os.environ["LANES_HOME"])
assert safe.before_upgrade() is None
from unittest.mock import patch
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
