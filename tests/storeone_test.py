"""Settings read through one shared connection are never stale. Usage: py storeone_test.py <lanes dir> <work dir>"""
import os, sys, threading, time
from pathlib import Path
d = Path(sys.argv[2]); d.mkdir(parents=True, exist_ok=True)
os.environ["LANES_HOME"] = str(d); os.environ["LANES_DB"] = str(d / "lanes.db"); sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import store, lanes
store.put("a", 1)
with store.one():
    store.put("a", 2); got = []
    t = threading.Thread(target=lambda: got.append(store.get("a"))); t.start(); t.join()
    assert got == [2]                         # saved at once, seen by another thread
    t = threading.Thread(target=lambda: store.put("a", 3)); t.start(); t.join()
    assert store.get("a") == 3                # and the other way round: nothing stale
    with store.one(): assert store.get("a") == 3
    assert store.get("a") == 3
try:
    with store.one(): store.put("a", 4); raise KeyError
except KeyError: pass
assert store.get("a") == 4 and store._mine.con is None
a, b = d / "x", d / "y"; a.write_bytes(b"one"); b.write_bytes(b"one"); assert lanes._same_file(a, b) and lanes._same_file(a, b)
time.sleep(.05); b.write_bytes(b"two"); assert not lanes._same_file(a, b); b.unlink(); assert not lanes._same_file(a, b)
print("shared connection and file check: all right")
