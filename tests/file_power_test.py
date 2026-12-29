"""Exercise disposable copies, interrupted writes and the OS lock query."""
from pathlib import Path
import os
import sys
import time
from unittest.mock import patch

sys.path.insert(0, sys.argv[1])
work = Path(sys.argv[2]).resolve()
work.mkdir(parents=True, exist_ok=True)
os.environ["LANES_HOME"] = str(work / "profile")
os.environ["LANES_DB"] = str(work / "profile/lanes.db")
import file_power as fp


def finish():
    deadline = time.monotonic() + 20
    while fp.busy():
        assert time.monotonic() < deadline
        time.sleep(.01)
    return fp.state()


def run(src, dest, hourly=False):
    state = fp.start(str(src), str(dest), hourly)
    assert not state.get("error"), state
    return finish()


src, dest = work / "photos", work / "backup"
src.mkdir()
dest.mkdir()
(src / "empty").mkdir()
p = src / "a.txt"
p.write_bytes(b"alpha")
assert not fp.state()["hourly"] and fp._timer is None
assert fp.start(src, src).get("error")
assert fp.start(src, src / "empty").get("error")
assert fp.start(src, work).get("error")
r = run(src, dest, True)
assert r.get("copied") == 1 and r["hourly"], r
assert (dest / "photos/empty").is_dir()
fp.pause()
assert not fp.state()["hourly"] and fp._timer is None
assert run(src, dest)["unchanged"] == 1
p.write_bytes(b"beta")
assert run(src, dest)["copied"] == 1
assert run(src, dest)["unchanged"] == 1
assert sorted(i.read_bytes() for i in (dest / "photos").glob("*.txt")) == [b"alpha", b"beta"]
assert (dest / "photos/a.txt").read_bytes() == b"alpha"

big = src / "big.bin"
big.write_bytes(os.urandom(2 * fp.BLOCK + 512))
original = fp._space


def interrupt(folder, remaining):
    original(folder, remaining)
    if fp._job["done"] >= fp.BLOCK:
        fp._stop.set()


with patch.object(fp, "_space", interrupt):
    paused = run(big, dest)
assert paused["state"] == "Paused" and not (dest / big.name).exists(), paused
part = Path(paused["partial"])
assert part.stat().st_size > 0
r = run(big, dest)
assert r["resumed"] > 0 and r["copied"] == 1, r
assert big.read_bytes() == (dest / big.name).read_bytes()
assert not part.exists()

small = src / "small.bin"
small.write_bytes(b"secret")
with patch.object(fp, "RESERVE", 10**20):
    assert run(small, dest)["state"] == "Stopped"
assert not (dest / small.name).exists()
with small.open("rb") as opened:
    info = fp.lockers(str(small))
    assert "apps" in info, info
    assert any(a["pid"] == os.getpid() for a in info["apps"]), info
assert fp.lockers(str(src)).get("error")
# Never publish a tampered partial. Keep it available for manual recovery.
other = src / "other.bin"
other.write_bytes(big.read_bytes())
with patch.object(fp, "_space", interrupt):
    paused = run(other, dest)
partial = Path(paused["partial"])
with partial.open("r+b") as f:
    value = f.read(1)
    f.seek(0)
    f.write(bytes([value[0] ^ 255]))
r = run(other, dest)
assert r["state"] == "Stopped" and not (dest / other.name).exists(), r
assert partial.is_file()

# The origination marker must survive the copy.
with open(str(small) + ":Zone.Identifier", "wb") as f:
    f.write(b"[ZoneTransfer]\r\nZoneId=3")
assert run(small, dest)["copied"] == 1
assert fp._zone(small) == fp._zone(dest / small.name)

# A swapped backup volume must not receive any files.
plan = fp._pair(src, dest)
plan["folder_id"][1] += 1
try:
    fp._sync(plan, {})
    raise AssertionError("accepted a different destination")
except ValueError as exc:
    assert "replaced" in str(exc)
print("PASS File Power")
