"""Opt-in Windows crash test. Run python -B tests/copy_interruption.py."""
from contextlib import contextmanager
import ctypes
import hashlib
import multiprocessing
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch


def marker(path):
    return Path(str(path) + ":Zone.Identifier")


def worker(root, phase, ready=None):
    # Import store only in fresh children, after isolating their profile.
    profile = root / "profile"
    os.environ.update(LANES_HOME=str(profile), LANES_DB=str(profile / "lanes.db"))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import file_power as fp
    import file_power_journal as journal

    src, dst = root / "source", root / "backup"
    if phase == "interrupt":
        original = fp._file_stream

        @contextmanager
        def barrier(path, access, share, disposition, mode):
            with original(path, access, share, disposition, mode) as stream:
                if Path(path).suffix == ".part" and mode == "r+b":
                    write = stream.write

                    def first_block(data):
                        written = write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                        assert written == fp.BLOCK
                        ready.set()
                        # The parent terminates this process while the file is open.
                        time.sleep(45)
                        raise TimeoutError("Parent did not interrupt copy")

                    stream.write = first_block
                yield stream

        with patch.object(fp, "_file_stream", barrier):
            state = fp.start(src, dst, hourly=True)
            assert not state.get("error"), state
            while fp.busy():
                time.sleep(.02)
            raise AssertionError(fp.state())

    plan = fp.store.get(fp.PLAN)
    assert plan["source"] == str(src) and plan["folder"] == str(dst)
    source, target = src / "sample.bin", dst / src.name / "sample.bin"
    stamp = fp._stamp(source.stat())
    pending = journal.lookup(source, target, stamp)
    assert fp.state()["state"] == ("Interrupted" if phase == "replaced" else "Stopped")
    assert pending
    if phase == "resume":
        assert pending["name"] == next((dst / src.name).glob("*.part")).name
    # Fire the next scheduled job immediately, using only the saved pair.
    fp._tick()
    try:
        deadline = time.monotonic() + 20
        while fp.busy():
            assert time.monotonic() < deadline
            time.sleep(.02)
        state = fp.state()
        assert fp.store.get(fp.PLAN) == plan
        if phase == "resume":
            assert state["state"] == "Finished" and state["copied"] == 1, state
            assert state["resumed"] == fp.BLOCK, state
            assert not journal.lookup(source, target, stamp)
        else:
            assert state["state"] == "Stopped" and "replaced" in state["error"], state
            assert not state["copied"] and journal.lookup(source, target, stamp) == pending
    finally:
        fp.shutdown()


def run_child(root, phase):
    ctx = multiprocessing.get_context("spawn")
    ready = ctx.Event() if phase == "interrupt" else None
    proc = ctx.Process(target=worker, args=(root, phase, ready))
    proc.start()
    try:
        if ready:
            deadline = time.monotonic() + 25
            while not ready.wait(.1):
                assert proc.is_alive() and time.monotonic() < deadline, "Missing first flushed block"
            assert proc.is_alive()
            proc.kill()
            proc.join(10)
            assert proc.exitcode not in (None, 0)
        else:
            proc.join(35)
            assert proc.exitcode == 0, (phase, proc.exitcode)
    finally:
        if proc.is_alive():
            proc.kill()
            proc.join(10)
        proc.close()


def main():
    if sys.platform != "win32" or not __debug__:
        raise SystemExit("Requires Windows and enabled Python assertions")
    temp = Path(tempfile.gettempdir()).resolve()
    if ctypes.windll.kernel32.GetDriveTypeW(temp.anchor) != 3:
        raise SystemExit("This test requires a fixed local temporary drive")
    with tempfile.TemporaryDirectory(dir=temp, prefix="lanes-copy-") as folder:
        root = Path(folder)
        src, dst = root / "source", root / "backup"
        src.mkdir()
        dst.mkdir()
        source = src / "sample.bin"
        target = dst / src.name / source.name
        data = os.urandom(3 * 1024 * 1024 + 137)
        digest = hashlib.sha256(data).digest()
        zone = b"[ZoneTransfer]\r\nZoneId=3\r\n"
        source.write_bytes(data)
        marker(source).write_bytes(zone)
        run_child(root, "interrupt")
        partial, = target.parent.glob("*.part")
        prefix = partial.read_bytes()
        assert len(prefix) == 1024 * 1024 and prefix == data[:len(prefix)] and not target.exists()
        print("PASS terminated synthetic copier after one flushed MiB with no published target")
        original = root / "original"
        dst.rename(original)
        dst.mkdir()
        run_child(root, "replaced")
        assert not list(dst.iterdir())
        assert (original / src.name / partial.name).read_bytes() == prefix
        print("PASS replacement destination rejected with original plan and partial intact")
        dst.rmdir()
        original.rename(dst)
        run_child(root, "resume")
        assert set(target.parent.iterdir()) == {target}
        for path in (source, target):
            contents = path.read_bytes()
            assert contents == data and hashlib.sha256(contents).digest() == digest
            assert marker(path).read_bytes() == zone
        print("PASS fresh process resumed exactly one MiB, bytes, SHA-256 and Zone.Identifier match")


if __name__ == "__main__":
    main()
