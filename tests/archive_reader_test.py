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
    plain = b"Lanestest"
    crc = zlib.crc32(plain).to_bytes(4, "little")
    main = b"Rar!\x1a\x07\x01\x00" + header(b"\x01\x00\x00")
    record = header(bytes([2, 2, len(plain), 4, len(plain), 0]) + crc + b"\x00\x00\x05a.txt")
    end = header(b"\x05\x04\x00")
    rar = root / "test.rar"
    rar.write_bytes(main + record + plain + end)
    assert unpack([rar]) == plain
    rar.write_bytes(main + record + plain[:-1] + b"x" + end)
    refuses(lambda: unpack([rar]))
    rar.write_bytes(main + record + plain)
    refuses(lambda: reader.scan([rar]))
    rar.write_bytes(main + header(b"\x04\x00\x00") + end)
    refuses(lambda: reader.scan([rar]))
    print("PASS RAR5 stored data, corruption, encryption and missing end marker")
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


