"""Local reader checks, no network or installations. Standard run_checks arguments."""
import os
from pathlib import Path

import subprocess
import sys
import tempfile

sys.path.insert(0, sys.argv[1])
import archive_reader as reader


def refuses(action):
    try:
        action()
    except ValueError:
        return
    raise AssertionError("Invalid input accepted")


def unpack(paths):
    chunks, headers, ends = [], [], []
    def begin(i, row):
        assert i == len(headers)
        headers.append(row)
        return True
    reader.stream(paths, begin, chunks.append, lambda: ends.append(True), lambda: None)
    assert headers == reader.scan(paths)
    assert len(ends) == sum(h["kind"] == "file" for h in headers)
    assert all(0 < len(chunk) <= 128 * 1024 for chunk in chunks)
    return b"".join(chunks)


refuses(lambda: reader.scan([]))
try:
    reader._library()
except ValueError:
    print("SKIP Windows archive library unavailable")
    raise SystemExit(0)

with tempfile.TemporaryDirectory() as scratch:
    root = Path(scratch)
    bad = root / "broken.7z"
    bad.write_bytes(b"wrong")
    refuses(lambda: reader.scan([bad]))
    refuses(lambda: reader.scan([bad, bad]))
    # Artificial RAR5 stored block fixture, assembled from documented header fields.
    import zlib
    def header(type_and_fields):
        body = bytes([len(type_and_fields)]) + type_and_fields
        return zlib.crc32(body).to_bytes(4, "little") + body
    import io
    assert reader._vint(io.BytesIO(b"\xff"*9 + b"\x01")) == (1 << 64)-1
    refuses(lambda: reader._vint(io.BytesIO(b"\x80"*9 + b"\x02")))
    def framed(extra, suffix=b""):
        fields = bytes([2, 1, extra, 0, 0, 0, 0, 0, 5]) + b"a.txt" + suffix
        return reader._rar5(io.BytesIO(header(fields)))
    assert framed(4, b"\x03\x01\x00\x00")[0] == "file"
    refuses(lambda: framed(4))
    refuses(lambda: framed(50))
    plain = b"Lanestest"
    crc = zlib.crc32(plain).to_bytes(4, "little")
    main = b"Rar!\x1a\x07\x01\x00" + header(b"\x01\x00\x00")
    record = header(bytes([2, 2, len(plain), 4, len(plain), 0]) + crc + b"\x00\x00\x05a.txt")
    end = header(b"\x05\x04\x00")
    rar = root / "test.rar"
    rar.write_bytes(main + record + plain + end)
    assert unpack([rar]) == plain
    nul_record = header(bytes([2, 2, len(plain), 4, len(plain), 0]) + crc + b"\x00\x00\x05a\0txt")
    rar.write_bytes(main + nul_record + plain + end)
    refuses(lambda: reader.scan([rar]))
    rar.write_bytes(main + record + plain[:-1] + b"x" + end)
    refuses(lambda: unpack([rar]))
    rar.write_bytes(main + record + plain)
    refuses(lambda: reader.scan([rar]))
    rar.write_bytes(main + header(b"\x04\x00\x00") + end)
    refuses(lambda: reader.scan([rar]))
    print("PASS RAR5 stored data, corruption, encryption and missing end marker")
    # Two real volume headers, not just an ordinary archive cut in half.
    # Each file header records the full length, but only its own packed length.
    # Use enough actual data for the Windows reader's next-volume lookahead.
    def two_byte_size(n):
        assert 128 <= n < 16384
        return bytes([128 | (n & 127), n >> 7])

    payload = b"lanes-" * 240
    chunks = [payload[:800], payload[800:]]
    volumes = [root / "demo.part01.rar", root / "demo.part02.rar"]
    for i, (part, chunk) in enumerate(zip(volumes, chunks)):
        # First volume splits after, second continues from the previous volume.
        volume_main = header(b"\x01\x00\x01" if i == 0 else b"\x01\x00\x03\x01")
        flags = 2 | (16 if i == 0 else 8)
        checksum = zlib.crc32(chunk if i == 0 else payload).to_bytes(4, "little")
        entry = header(bytes([2, flags]) + two_byte_size(len(chunk)) + b"\x04"
                       + two_byte_size(len(payload)) + b"\x00" + checksum + b"\x00\x00\x05a.txt")
        marker = header(bytes([5, 4, 1 - i]))
        part.write_bytes(b"Rar!\x1a\x07\x01\x00" + volume_main + entry + chunk + marker)
    assert reader.scan(volumes) == [{"name": "a.txt", "size": len(payload), "kind": "file"}]
    assert unpack(volumes) == payload
    for invalid in (volumes[:1], volumes[1:], volumes[::-1], [volumes[0], volumes[0]]):
        refuses(lambda: reader.scan(invalid))
    for part, chunk in zip(volumes, chunks):
        original = part.read_bytes()
        part.write_bytes(original[:-1])
        refuses(lambda: reader.scan(volumes))
        damaged = bytearray(original)
        damaged[original.index(chunk) + len(chunk) // 2] ^= 1
        part.write_bytes(damaged)
        refuses(lambda: unpack(volumes))
        part.write_bytes(original)
    assert unpack(volumes) == payload
    print("PASS split RAR5 stored file, missing, reordered, repeated, truncated and corrupt volumes")

    # The Windows reader needs a full block of lookahead while crossing
    # a short final volume. Only the original file bytes may reach output.
    def tiny(left, right, *, names=(b"a.txt", b"a.txt"), declared=None, damage_first=False,
             attrs=(0, 0), times=(None, None), main_tail=b"", end_tail=b"", volume=True):
        payload = left + right
        for i, (part, chunk) in enumerate(zip(volumes, (left, right))):
            fields = bytes([1, 0, int(volume)]) if i == 0 else b"\x01\x00\x03\x01"
            volume_main = header(fields + main_tail)
            checksum = zlib.crc32(payload if i else chunk) ^ int(not i and damage_first)
            label = names[i]
            stamp = b"" if times[i] is None else times[i].to_bytes(4, "little")
            entry = header(bytes([2, 10 if i else 18, len(chunk), 6 if stamp else 4,
                                  declared or len(payload), attrs[i]]) + stamp
                           + checksum.to_bytes(4, "little") + bytes([0, 0, len(label)]) + label)
            marker = header(bytes([5, 4, 1 - i]) + end_tail)
            part.write_bytes(b"Rar!\x1a\x07\x01\x00" + volume_main + entry + chunk + marker)
        return [part.read_bytes() for part in volumes]

    for left, right in [(b"hello", b"test"), (b"x", b"\0"), (b"abc", b"\0"*64)]:
        original = tiny(left, right)
        assert unpack(volumes) == left + right
        assert [part.read_bytes() for part in volumes] == original
        for part, blob in zip(volumes, original):
            for cut in (1, 8, 9):
                part.write_bytes(blob[:-cut])
                refuses(lambda: reader.scan(volumes))
            broken = bytearray(blob)
            broken[-9] ^= 1
            part.write_bytes(broken)
            refuses(lambda: unpack(volumes))
            part.write_bytes(blob)
    tiny(b"hello", b"test", attrs=(32, 32), times=(1, 1))
    assert unpack(volumes) == b"hellotest"
    for changes in (dict(names=(b"a.txt", b"b.txt")), dict(declared=10), dict(damage_first=True),
                    dict(names=(b"a.txt\0.ext",)*2), dict(attrs=(0, 32)), dict(times=(1, 2)),
                    dict(times=(None, 0)), dict(volume=False), dict(main_tail=b"x"), dict(end_tail=b"x")):
        original = tiny(b"hello", b"test", **changes)
        refuses(lambda: reader.scan(volumes))
        written = []
        refuses(lambda: reader.stream(volumes, lambda *_: True, written.append,
                                       lambda: None, lambda: None))
        assert not written and [part.read_bytes() for part in volumes] == original
    original = tiny(b"hello", b"test")
    checksums = reader._audit(volumes, lambda: None)
    assert reader._short_split(volumes, checksums, lambda: None) == b"".join(original) + bytes(512)
    # Do not add read-ahead to archives with trailing records, a non-short
    # final part or an oversized first volume.
    for index, extra in ((1, b"x"), (1, bytes(512)), (0, bytes(2 * 1024 * 1024))):
        volumes[index].write_bytes(original[index] + extra)
        assert reader._short_split(volumes, checksums, lambda: None) is None
        volumes[index].write_bytes(original[index])
    # Every truncated prefix must fail before an output byte is provided.
    for index, blob in enumerate(original):
        for i in range(len(blob)):
            volumes[index].write_bytes(blob[:i])
            written = []
            refuses(lambda: reader.stream(volumes, lambda *_: True, written.append,
                                           lambda: None, lambda: None))
            assert not written
        volumes[index].write_bytes(blob)
    print("PASS short split RAR5, unmodified inputs, no truncated, mismatched or corrupt data")

    # A middle volume has both continuation flags. Its checksum covers
    # just its packed bytes, whereas the final CRC covers the whole file.
    def vint(value):
        if value < 128:
            return bytes([value])
        return bytes([128 | (value & 127)]) + vint(value >> 7)

    def multi(chunks, wrong_crc=None, wrong_name=None):
        payload = b"".join(chunks)
        parts = []
        for i, chunk in enumerate(chunks):
            after = i + 1 < len(chunks)
            main = header(b"\x01\x00\x03" + vint(i) if i else b"\x01\x00\x01")
            flags = 2 | (8 if i else 0) | (16 if after else 0)
            checksum = zlib.crc32(chunk if after else payload) ^ int(i == wrong_crc)
            label = b"b.txt" if i == wrong_name else b"a.txt"
            entry = header(bytes([2, flags]) + vint(len(chunk)) + b"\x04"
                           + vint(len(payload)) + b"\x00" + checksum.to_bytes(4, "little")
                           + b"\x00\x00\x05" + label)
            part = root / f"multi.part{i+1:03d}.rar"
            part.write_bytes(b"Rar!\x1a\x07\x01\x00" + main + entry + chunk
                             + header(bytes([5, 4, int(after)])))
            parts.append(part)
        return parts

    for chunks in ([b"one", b"two", b"three"], [bytes([i]) for i in range(130)],
                   [b"a"*140000, b"b"*140000, b"c"*140000, b"end"]):
        parts = multi(chunks)
        assert unpack(parts) == b"".join(chunks)
        refuses(lambda: reader.scan(parts[:1] + parts[2:]))
        refuses(lambda: reader.scan([parts[0], parts[2], parts[1], *parts[3:]]))
    ticks = []
    def cancel_middle():
        ticks.append(True)
        if len(ticks) == 2:
            raise InterruptedError
    try:
        reader._short_split(parts, reader._audit(parts, lambda: None), cancel_middle)
    except InterruptedError:
        assert len(ticks) == 2
    else:
        raise AssertionError("Cancellation between volumes was ignored")
    oversized = multi([bytes(1_050_000), bytes(1_050_000), b"last"])
    assert reader._short_split(oversized, reader._audit(oversized, lambda: None), lambda: None) is None
    # A short last part also occurs after very large volumes. Do not buffer
    # preceding volumes or patch any source files to satisfy library read-ahead.
    large_chunks = [b"A" * 1_050_000, b"B" * 1_050_000, b"last"]
    parts = multi(large_chunks)
    original = [p.read_bytes() for p in parts]
    assert unpack(parts) == b"".join(large_chunks)
    assert original == [p.read_bytes() for p in parts]
    from unittest.mock import patch
    # A failure inside the native reader must reach Python, even if the
    # library would have translated it into EOF. No handles may remain open.
    ready = reader._VolumeInput.ready
    visits = []
    def interrupt_volume(volume):
        visits.append(volume)
        if len(visits) == 3:
            raise InterruptedError("cancel volume")
        return ready(volume)
    with patch.object(reader._VolumeInput, "ready", interrupt_volume):
        try:
            unpack(parts)
        except InterruptedError as exc:
            assert str(exc) == "cancel volume"
        else:
            raise AssertionError("Lost cancellation from a native callback")
    assert visits and all(v.file is None for v in visits)
    assert unpack(parts) == b"".join(large_chunks)
    # A negative skip can hang the native scanner. Test cancellation in a
    # separate process with a deadline so regressions cannot wedge the suite.
    script = """
import sys
sys.path.insert(0, sys.argv[1])
import archive_reader as reader
original = reader._VolumeInput.skip
def interrupt(self, *args):
    def stop():
        raise InterruptedError("stop skip")
    self.check = stop
    return original(self, *args)
reader._VolumeInput.skip = interrupt
try:
    reader.scan(sys.argv[2:])
except InterruptedError as exc:
    assert str(exc) == "stop skip"
else:
    raise AssertionError("Scan ignored cancellation in skip")
"""
    subprocess.run([sys.executable, "-B", "-c", script, sys.argv[1], *parts],
                   check=True, timeout=10)
    # Reject a changed payload before calling the writer.
    changed = bytearray(original[1])
    changed[500000] ^= 1
    parts[1].write_bytes(changed)
    written = []
    refuses(lambda: reader.stream(parts, lambda *_: True, written.append,
                                  lambda: None, lambda: None))
    assert not written
    for problem in (dict(wrong_crc=1), dict(wrong_crc=2), dict(wrong_name=1)):
        parts = multi(large_chunks, **problem)
        refuses(lambda: unpack(parts))
    print("PASS large stored RAR5 short tail, data, checksums and names")
    for problem in (dict(wrong_crc=1), dict(wrong_crc=3), dict(wrong_name=2)):
        parts = multi(chunks, **problem)
        written = []
        refuses(lambda: reader.stream(parts, lambda *_: True, written.append,
                                       lambda: None, lambda: None))
        assert not written
    print("PASS RAR5 stored files across 3, 4 and 130 volumes and invalid middle headers")

    tar = Path(os.environ["SystemRoot"]) / "System32/tar.exe"
    data = os.urandom(390_000)
    (root / "sample.bin").write_bytes(data)
    archive = root / "Lanes_世界.7z"
    subprocess.run([str(tar), "-caf", "temp.7z", "sample.bin"], cwd=root, check=True, timeout=20)
    (root / "temp.7z").rename(archive)
    assert unpack([archive]) == data
    parts = []
    payload = archive.read_bytes()
    for i, offset in enumerate(range(0, len(payload), 110000), 1):
        part = root / f"part.7z.{i:03d}"
        part.write_bytes(payload[offset:offset + 110000])
        parts.append(part)
    assert unpack(parts) == data
    refuses(lambda: reader.scan(parts[:-1]))
    refuses(lambda: reader.scan([parts[0], *parts[2:]]))
    calls = []
    class Stop(Exception):
        pass
    def check():
        if calls:
            raise Stop
    try:
        reader.stream(parts, lambda i, e: True, calls.append, lambda: None, check)
    except Stop:
        assert len(calls) == 1
    else:
        raise AssertionError("Cancellation was ignored")
    print("PASS 7z, Unicode archive path, multiple volumes, missing parts, chunk bound and cancellation")


