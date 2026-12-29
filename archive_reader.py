"""Read-only archive adapter for Windows' own libarchive. No output paths here.

The caller supplies a validated sequence of volumes and owns all destination
policy. A listing reads metadata only. Checksum errors can arise later during
a stream, so do not publish output until stream() has returned successfully.
"""
import ctypes as c
from functools import lru_cache
import os
import io
import zlib
from pathlib import Path
import stat

_MAX_ENTRIES = 200_000
_MAX_NAMES = 16 * 1024 * 1024
_CHUNK = 128 * 1024
_UNAVAILABLE = "This version of Windows lacks the required 7z and RAR reader."
_PTR = c.c_void_p


@lru_cache(maxsize=1)
def _library():
    try:
        dll = c.CDLL("archiveint.dll", winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32
        def bind(name, result, *args):
            f = getattr(dll, "archive_" + name)
            f.argtypes, f.restype = args, result
        bind("read_new", _PTR)
        for method in ("read_support_format_7zip", "read_support_format_rar",
                       "read_support_format_rar5", "read_data_skip", "read_close", "read_free",
                       "entry_is_encrypted", "entry_size_is_set", "entry_sparse_count"):
            bind(method, c.c_int, _PTR)
        bind("read_open_filenames_w", c.c_int, _PTR, c.POINTER(c.c_wchar_p), c.c_size_t)
        bind("read_next_header", c.c_int, _PTR, c.POINTER(_PTR))
        bind("read_data", c.c_ssize_t, _PTR, _PTR, c.c_size_t)
        bind("entry_pathname_w", c.c_wchar_p, _PTR)
        bind("entry_filetype", c.c_uint, _PTR)
        bind("entry_size", c.c_int64, _PTR)
        for field in ("hardlink", "symlink", "hardlink_w", "symlink_w"):
            bind("entry_" + field, _PTR, _PTR)
        bind("error_string", c.c_char_p, _PTR)
        return dll
    except (OSError, AttributeError) as error:
        raise ValueError(_UNAVAILABLE) from error


def _entry(dll, header):
    if dll.archive_entry_is_encrypted(header):
        raise ValueError("Encrypted entries are not supported.")
    name = dll.archive_entry_pathname_w(header)
    if not name:
        raise ValueError("This archive contains an unreadable file name.")
    mode = dll.archive_entry_filetype(header)
    size = dll.archive_entry_size(header)
    kind = "blocked"
    if not (dll.archive_entry_hardlink(header) or dll.archive_entry_hardlink_w(header)
            or dll.archive_entry_symlink(header) or dll.archive_entry_symlink_w(header)
            or dll.archive_entry_sparse_count(header)):
        if stat.S_ISREG(mode) and dll.archive_entry_size_is_set(header) and size >= 0:
            kind = "file"
        elif stat.S_ISDIR(mode) and size == 0:
            kind = "dir"
    return {"name": name, "size": max(0, size), "kind": kind}


_BAD = "The archive is incomplete, damaged or missing one of its parts."
_ENCRYPTED = "Encrypted archives are not supported."
_CRC = "Archive checksum failed. Check the file and all its parts."


def _uint(data, offset, size):
    if offset + size > len(data):
        raise ValueError(_BAD)
    return int.from_bytes(data[offset:offset+size], "little")


def _vint(source):
    value = 0
    for shift in range(0, 64, 7):
        ch = source.read(1)
        if not ch:
            raise ValueError(_BAD)
        value |= (ch[0] & 127) << shift
        if ch[0] < 128:
            return value
    raise ValueError(_BAD)


def _rar5(source):
    # https://www.rarlab.com/technote.htm
    expected = _uint(source.read(4), 0, 4)
    start = source.tell()
    n = _vint(source)
    if not 2 <= n <= 2 * 1024 * 1024:
        raise ValueError(_BAD)
    length = source.tell() - start
    source.seek(start)
    header = source.read(length + n)
    if len(header) != length + n or zlib.crc32(header) != expected:
        raise ValueError(_CRC)
    h = io.BytesIO(header[length:])
    kind, flags = _vint(h), _vint(h)
    if flags & 1:
        _vint(h)  # extra area size
    packed = _vint(h) if flags & 2 else 0
    if kind == 4:
        raise ValueError(_ENCRYPTED)
    if kind == 1:
        main = _vint(h)
        return "main", packed, (_vint(h) if main & 2 else 0)
    if kind == 5:
        return "end", packed, bool(_vint(h) & 1)
    if kind == 2:
        file_flags = _vint(h)
        _vint(h)  # unpacked size
        _vint(h)  # attributes
        if file_flags & 2:
            h.read(4)
        crc = _uint(h.read(4), 0, 4) if file_flags & 4 else None
        return "file", packed, (bool(flags & 8), bool(flags & 16), crc)
    return "skip", packed, None


def _rar4(source):
    raw = source.read(7)
    length = _uint(raw, 5, 2)
    if length < 7:
        raise ValueError(_BAD)
    raw += source.read(length - 7)
    if len(raw) != length or zlib.crc32(raw[2:]) & 65535 != _uint(raw, 0, 2):
        raise ValueError(_CRC)
    kind, flags = raw[2], _uint(raw, 3, 2)
    packed = _uint(raw, 7, 4) if flags & 0x8000 else 0
    if kind == 0x73:
        if flags & 128:
            raise ValueError(_ENCRYPTED)
        return "main", packed, None
    if kind == 0x7b:
        return "end", packed, bool(flags & 1)
    if kind == 0x74:
        if flags & 4:
            raise ValueError(_ENCRYPTED)
        if flags & 256:
            packed += _uint(raw, 32, 4) << 32
        return "file", packed, (bool(flags & 1), bool(flags & 2), _uint(raw, 16, 4))
    return "skip", packed, None


def _audit(paths, check):
    # Some Windows libarchive builds return EOF on a missing final volume
    # or accept damaged stored RAR5 data. Audit framing and CRC independently.
    head = b""
    for path in paths:
        with open(path, "rb") as source:
            head += source.read(32 - len(head))
        if len(head) == 32:
            break
    if head.startswith(b"7z\xbc\xaf'\x1c"):
        size = 32 + _uint(head, 12, 8) + _uint(head, 20, 8)
        if size != sum(os.path.getsize(path) for path in paths):
            raise ValueError(_BAD)
        return None
    if head.startswith(b"Rar!\x1a\x07\x01\x00"):
        magic, parse = head[:8], _rar5
    elif head.startswith(b"Rar!\x1a\x07\x00"):
        magic, parse = head[:7], _rar4
    else:
        raise ValueError("Choose a 7z or RAR archive starting with its first part.")
    crcs = []
    partial = False
    budget = _MAX_ENTRIES * 2
    for volume, path in enumerate(paths):
        with open(path, "rb") as source:
            if source.read(len(magic)) != magic:
                raise ValueError(_BAD)
            first = True
            while True:
                check()
                budget -= 1
                if budget < 0:
                    raise ValueError("Too many archive headers.")
                kind, packed, info = parse(source)
                if first != (kind == "main") or packed > (1 << 62):
                    raise ValueError(_BAD)
                first = False
                if kind == "main" and info is not None and volume != info:
                    raise ValueError(_BAD)
                if kind == "file":
                    before, after, crc = info
                    if before != partial:
                        raise ValueError(_BAD)
                    partial = after
                    if not after:
                        crcs.append(crc)
                if kind == "end":
                    if info != (volume + 1 < len(paths)):
                        raise ValueError(_BAD)
                    break
                if packed:
                    source.seek(packed, os.SEEK_CUR)
    if partial:
        raise ValueError(_BAD)
    return crcs


def _read(parts, begin, write, end, check):
    if isinstance(parts, (str, os.PathLike)):
        parts = (parts,)
    paths = [os.path.abspath(p) for p in parts]
    if not paths or len(paths) > 4096 or len(set(map(os.path.normcase, paths))) != len(paths):
        raise ValueError("Choose one complete set of archive parts.")
    for path in paths:
        check()
        if not Path(path).is_file():
            raise ValueError("One or more archive parts are missing.")
    crcs = _audit(paths, check)
    names = (c.c_wchar_p * (len(paths) + 1))(*paths, None)
    dll = _library()
    reader = dll.archive_read_new()
    if not reader:
        raise ValueError("Windows could not allocate the archive reader.")

    def ok(result):
        if result != 0:  # Including WARN and RETRY. Never publish a partial file.
            detail = (dll.archive_error_string(reader) or b"").lower()
            if b"encrypt" in detail or b"passphrase" in detail:
                raise ValueError("Encrypted archives are not supported.")
            if b"crc" in detail or b"checksum" in detail:
                raise ValueError("Archive checksum failed. Check the file and all its parts.")
            raise ValueError("The archive is damaged, incomplete or not supported by this Windows reader.")

    try:
        ok(dll.archive_read_support_format_7zip(reader))
        ok(dll.archive_read_support_format_rar(reader))
        ok(dll.archive_read_support_format_rar5(reader))
        ok(dll.archive_read_open_filenames_w(reader, names, _CHUNK))
        header = _PTR()
        buffer = c.create_string_buffer(_CHUNK)
        chars = 0
        for index in range(_MAX_ENTRIES + 1):
            check()
            status = dll.archive_read_next_header(reader, c.byref(header))
            if status == 1:  # ARCHIVE_EOF
                if crcs is not None and len(crcs) != index:
                    raise ValueError(_BAD)
                break
            ok(status)
            if not header or index == _MAX_ENTRIES:
                raise ValueError("Too many archive entries, or an invalid header.")
            entry = _entry(dll, header)
            chars += len(entry["name"])
            if chars > _MAX_NAMES:
                raise ValueError("Archive names exceed the memory limit.")
            want = begin(index, entry)
            if not want or entry["kind"] != "file":
                ok(dll.archive_read_data_skip(reader))
                continue
            if crcs is not None and index >= len(crcs):
                raise ValueError(_BAD)
            crc = 0
            remaining = entry["size"]
            while True:
                check()
                n = dll.archive_read_data(reader, buffer, _CHUNK)
                if n < 0:
                    ok(n)
                if not n:
                    break
                if n > remaining or n > _CHUNK:
                    raise ValueError("The file exceeds its stated size.")
                data = buffer[:n]
                if crcs is not None:
                    crc = zlib.crc32(data, crc)
                write(data)
                remaining -= n
            if remaining:
                raise ValueError("File data is incomplete. Check all archive parts.")
            if crcs is not None:
                if crcs[index] is None and entry["size"]:
                    raise ValueError("This RAR uses an unsupported checksum.")
                if crcs[index] is not None and crc != crcs[index]:
                    raise ValueError(_CRC)
            check()
            end()
        ok(dll.archive_read_close(reader))
    finally:
        dll.archive_read_free(reader)


def scan(parts, check=lambda: None):
    rows = []
    _read(parts, lambda _, entry: rows.append(entry), None, None, check)
    return rows


def stream(parts, begin, write, end, check):
    _read(parts, begin, write, end, check)

