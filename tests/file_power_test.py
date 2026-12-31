"""Exercise disposable copies, interrupted writes and the OS lock query."""
from pathlib import Path
import errno
import os
import stat
import sys
import time
from unittest.mock import Mock, patch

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
# Never race a changed ancestor during path checks or the Windows query.
probe = work / "rename-test"
probe.mkdir()
leaf = probe / "locked.txt"
leaf.write_bytes(b"fixture")
def assert_pinned():
    moved = work / "renamed"
    try:
        probe.rename(moved)
    except PermissionError:
        return
    moved.rename(probe)
    raise AssertionError("A checked ancestor could be replaced")

lstat = os.lstat
def checked_stat(item, **kw):
    if item == leaf:
        assert_pinned()
    return lstat(item, **kw)

with patch.object(fp.os, "lstat", side_effect=checked_stat):
    assert fp._safe(leaf) == leaf
assert fp.state()["source_is_file"] is True

def report_apps(handle, needed, count, results, reasons):
    if results is None:
        needed._obj.value = 5
        return 234
    assert count._obj.value == len(results) == 5
    for index, (pid, name) in enumerate(((42, "<Test app>"), (42, "<Test app>"), (42, "Second service"), (51, ""), (os.getpid(), "Lanes"))):
        results[index].process.pid = pid
        results[index].name = name
    return 0


def report_count(total, code):
    def get_list(handle, needed, count, results, reasons):
        needed._obj.value = count._obj.value = total
        return code
    return get_list


rm = Mock(spec_set=["RmStartSession", "RmRegisterResources", "RmGetList", "RmEndSession"])
rm.RmStartSession.return_value = rm.RmRegisterResources.return_value = 0
with patch.object(fp.ct, "WinDLL", return_value=rm) as load, patch.object(
        fp.store, "put", side_effect=AssertionError("lock lookup wrote settings")), patch.object(
        fp.store, "delete", side_effect=AssertionError("lock lookup deleted settings")):
    for bad in (str(src), str(src / "missing"), str(small) + ":stream", r"X:\\a\\..\\b",
                "X" * 1025, None, {}, r"\\\\server\\share\\file", r"\\\\?\\C:\\file", "C:\\nul\\file",
                "C:\\a\x00b"):
        assert fp.lockers(bad).get("error"), bad
    load.assert_not_called()

    # Reject a mapped drive before resolving or reading any path on it.
    with patch.object(fp.ct.windll.kernel32, "GetDriveTypeW", return_value=4), patch.object(
            fp.filer, "_allowed", side_effect=AssertionError("resolved a remote path")), patch.object(
            fp.os, "lstat", side_effect=AssertionError("read a remote path")):
        assert "local disk" in fp.lockers(r"X:\\sample.txt")["error"]
    load.assert_not_called()

    with patch.object(fp.os, "lstat", side_effect=checked_stat):
        rm.RmGetList.side_effect = lambda *args: (assert_pinned(), 0)[1]
        assert fp.lockers(str(leaf)) == {"apps": []}
    def try_rename(*args):
        try:
            leaf.rename(probe / "moved")
        except PermissionError:
            return 0
        raise AssertionError("The selected file could be renamed during lookup")

    rm.RmRegisterResources.side_effect = rm.RmGetList.side_effect = rm.RmEndSession.side_effect = try_rename
    assert fp.lockers(str(leaf)) == {"apps": []}
    rm.RmRegisterResources.side_effect = rm.RmEndSession.side_effect = None
    leaf.rename(probe / "moved").rename(leaf)

    # Exclusive data access still permits a metadata-only check. If the owner
    # releases the file mid-query and it is replaced, discard the stale list.
    exclusive = fp._open_handle(leaf, fp._READ, 0, fp._OPEN_EXISTING)
    try:
        rm.RmGetList.side_effect = report_apps
        locked = fp.lockers(str(leaf))
        assert len(locked.get("apps", [])) == 3, locked
        def swap(*args):
            global exclusive
            fp._kernel.CloseHandle(exclusive)
            exclusive = None
            leaf.rename(probe / "original")
            leaf.write_bytes(b"other")
            return 0
        rm.RmGetList.side_effect = swap
        changed = fp.lockers(str(leaf))
        assert "changed" in changed.get("error", ""), changed
    finally:
        if exclusive:
            fp._kernel.CloseHandle(exclusive)
    probe.rename(work / "released")
    load.reset_mock()
    rm.reset_mock()
    # Stop at the first reparse point before following it.
    attrs = fp._attributes
    with patch.object(fp, "_attributes", side_effect=lambda h: attrs(h) | stat.FILE_ATTRIBUTE_REPARSE_POINT), patch.object(
            fp.os, "lstat", side_effect=AssertionError("read through a junction")):
        assert "junctions" in fp.lockers(str(leaf))["error"]
    load.assert_not_called()

    with fp._lock_query:
        assert "already running" in fp.lockers(str(small))["error"]
    load.assert_not_called()

    rm.RmGetList.side_effect = report_apps
    assert fp.lockers(str(small)) == {"apps": [{"pid": 42, "name": "<Test app>"}, {"pid": 42, "name": "Second service"}, {"pid": 51, "name": "Process"}]}
    load.assert_called_once_with("rstrtmgr.dll", winmode=0x800)
    handle, size, paths, app_count, app_ids, service_count, services = rm.RmRegisterResources.call_args.args
    assert (size, list(paths), app_count, app_ids, service_count, services) == (1, [str(small)], 0, None, 0, None)
    rm.RmEndSession.assert_called_once_with(handle)

    for count, code, expected in ((0, 0, {"apps": []}), (5, 0, "invalid"),
                                  (2**32 - 1, 234, "too many"), (1, 234, "list changed"),
                                  (0, 5, "denied")):
        rm.RmEndSession.reset_mock()
        rm.RmGetList.reset_mock(side_effect=True)
        rm.RmGetList.side_effect = report_count(count, code)
        result = fp.lockers(str(small))
        assert (expected == result if isinstance(expected, dict) else expected in result["error"]), result
        assert rm.RmGetList.call_count == (4 if expected == "list changed" else 1)
        rm.RmEndSession.assert_called_once()

    rm.RmEndSession.reset_mock()
    rm.RmGetList.reset_mock()
    rm.RmRegisterResources.return_value = 5
    assert "denied" in fp.lockers(str(small))["error"]
    rm.RmGetList.assert_not_called()
    rm.RmEndSession.assert_called_once()
    assert fp._timer is None and not fp.busy()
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

# Recover a selected historical version from a real File Power folder backup.
restored = work / "recovered"
restored.mkdir()
r = run(src, dest, True)
version = next((dest / "photos").glob("a (Lanes *).txt"))
backup = dest / "photos" / small.name
timer = fp._timer
with patch.object(fp.store, "put", side_effect=AssertionError("recovery wrote settings")):
    got = fp.recover(str(version), str(restored))
    assert got == {"message": "Recovered the selected file."}, got
    assert fp.recover(str(backup), str(restored)) == {"message": "Recovered the selected file."}
assert fp._timer is timer and fp.state()["hourly"] and not fp.busy()
fp.pause()
assert fp._timer is None
assert (restored / version.name).is_file(), list(restored.iterdir())
assert (restored / version.name).read_bytes() == b"beta"
assert (dest / "photos/a.txt").read_bytes() == b"alpha"
assert p.read_bytes() == b"beta"
assert fp._zone(restored / small.name) == fp._zone(backup)
assert (restored / small.name).stat().st_mtime_ns == backup.stat().st_mtime_ns

existing = restored / version.name
existing.write_bytes(b"keep this")
assert "already" in fp.recover(str(version), str(restored))["message"]
assert existing.read_bytes() == b"keep this"
original_backup = dest / "photos/a.txt"
(restored / "A.TXT").mkdir()
assert "already" in fp.recover(str(original_backup), str(restored))["message"]
assert (restored / "A.TXT").is_dir()

# Create and inspect extended paths even when Windows LongPathsEnabled is off.
# The UI supplies normal local paths, without the extended prefix.
deep = Path(*(["subfolder" * 5] * 6))
deep_src = dest / deep / "archive.bin"
deep_out = work / "deep-restore" / deep
deep_target = Path(fp.filer._long(deep_out / deep_src.name))
long_src = Path(fp.filer._long(deep_src))
long_out = Path(fp.filer._long(deep_out))
long_src.parent.mkdir(parents=True)
long_out.mkdir(parents=True)
try:
    long_src.write_bytes(b"backup")
    assert len(str(deep_out)) > 260
    assert fp.recover(str(deep_src), str(deep_out)) == {"message": "Recovered the selected file."}
    assert deep_target.read_bytes() == b"backup"
    deep_target.write_bytes(b"existing")
    assert "already" in fp.recover(str(deep_src), str(deep_out))["message"]
    assert deep_target.read_bytes() == b"existing" and long_src.read_bytes() == b"backup"
finally:
    import shutil
    shutil.rmtree(fp.filer._long(dest / deep.parts[0]))
    shutil.rmtree(fp.filer._long(work / "deep-restore"))

unused = work / "unused"
unused.mkdir()
publish = fp._publish_recovery


def race(handle, target):
    with target.open("xb") as competing:
        competing.write(b"concurrent")
    return publish(handle, target)


with patch.object(fp, "_publish_recovery", race):
    assert "already" in fp.recover(str(version), str(unused))["message"]
assert list(unused.iterdir()) == [unused / version.name]
assert (unused / version.name).read_bytes() == b"concurrent"

with patch.object(fp, "_digest", return_value="mismatch"):
    assert "verification" in fp.recover(str(original_backup), str(unused))["error"]
assert list(unused.iterdir()) == [unused / version.name]
assert original_backup.read_bytes() == b"alpha"
with patch.object(fp, "RESERVE", 10**20):
    assert "space" in fp.recover(str(original_backup), str(unused))["error"]
with patch.object(fp, "_worker", object()):
    assert "current copy" in fp.recover(str(original_backup), str(unused))["error"]
with patch.object(fp.filer, "_into", return_value="This folder is protected."):
    assert "protected" in fp.recover(str(original_backup), str(unused))["error"]

# An interrupted backup is never offered as a complete recovery source.
for bad in (str(partial), str(dest / "photos"), str(dest / "missing.txt"),
            str(original_backup) + ":Zone.Identifier", str(dest / ".." / "other"),
            "X" * 1025, None, {}, r"\\server\share\file"):
    assert fp.recover(bad, str(unused)).get("error"), bad
(dest / "photos/other").mkdir()
(dest / "documents").mkdir()
assert "whole drive" in fp.recover(str(original_backup), Path(work.anchor).as_posix())["error"]
for invalid in (original_backup.parent, original_backup.parent / "empty", dest / "photos/other", dest / "documents", work / "missing"):
    assert fp.recover(str(original_backup), str(invalid)).get("error"), invalid

other = work / "other backup"
other.mkdir()
run(small, other)  # a different copy ran last; the first backup is still known
assert "outside the backup" in fp.recover(str(original_backup), str(dest / "documents"))["error"]
assert "outside the backup" in fp.recover(str(original_backup), str(other))["error"]
assert "outside the backup" in fp.recover(str(other / small.name), str(dest / "documents"))["error"]
assert not (other / original_backup.name).exists() and not (dest / "documents" / small.name).exists()

# A remembered drive may be inaccessible. Keep its literal path protected without
# failing unrelated restores or losing other remembered backup roots.
resolve_path = Path.resolve


def inaccessible(path, *args, **kwargs):
    if path == other:
        raise PermissionError("Backup drive unavailable")
    return resolve_path(path, *args, **kwargs)


with patch.object(Path, "resolve", inaccessible):
    assert other in fp._backup_roots(original_backup)
    assert fp.recover(str(original_backup), str(unused)) == {"message": "Recovered the selected file."}
assert (unused / original_backup.name).read_bytes() == b"alpha"
(unused / original_backup.name).unlink()

# Recovering beside the backup, into the folder that holds it, is allowed.
assert fp.recover(str(original_backup), str(work)) == {"message": "Recovered the selected file."}
assert (work / "a.txt").read_bytes() == b"alpha"

# A name that only looks like a partial is a file like any other.
odd = dest / "photos/.lanes-notes.part"
odd.write_bytes(b"notes")
assert "message" in fp.recover(str(odd), str(unused)) and (unused / odd.name).read_bytes() == b"notes"
odd.unlink()
(unused / odd.name).unlink()

seen = {}
copying = fp._digest


def during(stream, check):
    stage = next(unused.glob(".lanes-*.part"))
    assert len(stage.name) <= 20
    for action in (lambda: stage.read_bytes(), lambda: unused.rename(work / "moved"), lambda: work.rename(str(work) + "x")):
        try:
            action()
        except PermissionError:
            continue
        raise AssertionError("the copy or its folder was open to change")
    seen["checked"] = True
    return copying(stream, check)


with patch.object(fp, "_digest", during):
    assert "message" in fp.recover(str(original_backup), str(unused))
assert seen and (unused / "a.txt").read_bytes() == b"alpha"
(unused / "a.txt").unlink()


def stopped(stream, check):
    fp.stop_recovery()
    return copying(stream, check)


with patch.object(fp, "_digest", stopped):
    assert "stopped" in fp.recover(str(original_backup), str(unused))["error"]
assert not list(unused.glob(".lanes-*")) and not (unused / "a.txt").exists()

# Drives that can't keep the marker, or a file that large.
marked = dest / "photos" / small.name
# A backup drive whose format has no marker names, and a folder near the old path limit.
real_open = open
def fat(path, *args):
    if str(path).endswith(":Zone.Identifier"):
        raise OSError(errno.EINVAL, "Invalid argument")
    return real_open(path, *args)
with patch.object(fp, "open", fat, create=True):
    assert fp.recover(str(original_backup), str(unused)) == {"message": "Recovered the selected file."}
(unused / "a.txt").unlink()
deep = unused / "d"
deep = deep.with_name("d" * (252 - len(str(unused))))
os.mkdir("\\\\?\\" + str(deep))
got = fp.recover(str(original_backup), str(deep))
assert got == {"message": "Recovered the selected file."}, got
with open("\\\\?\\" + str(deep / "a.txt"), "rb") as f:
    assert f.read() == b"alpha"
os.unlink("\\\\?\\" + str(deep / "a.txt"))
os.rmdir("\\\\?\\" + str(deep))
real_attributes, encrypted = fp._attributes, stat.FILE_ATTRIBUTE_ENCRYPTED
folder_only = lambda h: real_attributes(h) | (encrypted if real_attributes(h) & stat.FILE_ATTRIBUTE_DIRECTORY else 0)
with patch.object(fp, "_attributes", folder_only):  # the destination itself, as for a backup
    assert "encryption" in fp.recover(str(original_backup), str(unused))["error"]
with fp._pin_folder(unused), patch.object(fp, "_attributes", folder_only), fp._pin_folder(work):
    pass  # an encrypted folder further up is fine
with patch.object(fp, "_volume", return_value=("exFAT", False)):
    assert "can't keep Windows' download marker" in fp.recover(str(marked), str(unused))["message"]
assert (unused / small.name).read_bytes() == marked.read_bytes() and fp._zone(unused / small.name) is None
with patch.object(fp, "_written", return_value=1):  # FAT keeps even seconds only
    assert "can't keep the exact time" in fp.recover(str(original_backup), str(unused))["message"]
(unused / "a.txt").unlink()
before = set(unused.iterdir())
real_fd = fp.msvcrt.open_osfhandle
with patch.object(fp.msvcrt, "open_osfhandle", side_effect=lambda h, flags: real_fd(h, flags) if not flags & os.O_RDWR else (_ for _ in ()).throw(OSError(24, "Too many open files"))):
    assert fp.recover(str(original_backup), str(unused)).get("error")
assert set(unused.iterdir()) == before
huge = dest / "photos/huge.bin"
with huge.open("wb") as f:
    os.system(f'fsutil sparse setflag "{huge}" >nul')
    f.truncate(4 * 1024**3)
with patch.object(fp, "_volume", return_value=("FAT32", False)):
    assert "4 GB" in fp.recover(str(huge), str(unused))["error"]
huge.unlink()

link = unused / "link"
try:
    link.symlink_to(restored, target_is_directory=True)
except OSError:
    # Symbolic links require Developer Mode or a privilege on some test hosts.
    pass
else:
    assert fp.recover(str(original_backup), str(link)).get("error")

# A swapped backup volume must not receive any files.
plan = fp._pair(src, dest)
plan["folder_id"][1] += 1
try:
    fp._sync(plan, {})
    raise AssertionError("accepted a different destination")
except ValueError as exc:
    assert "replaced" in str(exc)
print("PASS File Power")
