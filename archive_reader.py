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

from archive_policy import MAX_PARTS

_MAX_ENTRIES = 200_000
_MAX_NAMES = 16 * 1024 * 1024
_CHUNK = 128 * 1024
_UNAVAILABLE = "This version of Windows lacks the required 7z and RAR reader."
_PTR = c.c_void_p
_READ = c.CFUNCTYPE(c.c_ssize_t, _PTR, _PTR, c.POINTER(_PTR))
_SKIP = c.CFUNCTYPE(c.c_int64, _PTR, _PTR, c.c_int64)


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
        if hasattr(dll, "archive_read_open2"):
            bind("read_open2", c.c_int, _PTR, _PTR, _PTR, _READ, _SKIP, _PTR)
        if hasattr(dll, "archive_read_open_memory"):
            bind("read_open_memory", c.c_int, _PTR, _PTR, c.c_size_t)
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
        if not ch or (shift == 63 and ch[0] > 1):
            raise ValueError(_BAD)
        value |= (ch[0] & 127) << shift
        if ch[0] < 128:
            return value
    raise ValueError(_BAD)


def _rar5(source, stored=None):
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
        # Optional records occupy the tail of this header. Required fields
        # (especially the filename) must fit entirely before those records.
        extra = _vint(h)
        if extra > n - h.tell():
            raise ValueError(_BAD)
        h = io.BytesIO(h.read(n - h.tell() - extra))
    packed = _vint(h) if flags & 2 else 0
    if kind == 4:
        raise ValueError(_ENCRYPTED)
    if kind == 1:
        main = _vint(h)
        number = _vint(h) if main & 2 else 0
        if stored is not None:
            # The compatibility snapshot supports only simple volume headers.
            # Leave other documented features to the ordinary Windows path.
            if not main & 1:
                raise ValueError(_BAD)
            if flags or main not in (1, 3):
                return "skip", packed, None
            if h.read(1):
                raise ValueError(_BAD)
        return "main", packed, number
    if kind == 5:
        end_flags = _vint(h)
        if stored is not None:
            if flags not in (0, 4) or end_flags not in (0, 1):
                return "skip", packed, None
            if h.read(1):
                raise ValueError(_BAD)
        return "end", packed, bool(end_flags & 1)
    if kind == 2:
        file_flags = _vint(h)
        size = _vint(h)
        attrs = _vint(h)
        mtime = _uint(h.read(4), 0, 4) if file_flags & 2 else None
        crc = _uint(h.read(4), 0, 4) if file_flags & 4 else None
        method, host, length = _vint(h), _vint(h), _vint(h)
        if not 0 < length <= n:
            raise ValueError(_BAD)
        name = h.read(length)
        # The native reader returns a NUL-terminated path and would silently
        # discard the suffix of a name with an embedded zero byte.
        if len(name) != length or b"\0" in name:
            raise ValueError(_BAD)
        if (stored is not None and flags in (10, 18, 26) and file_flags in (4, 6)
                and attrs in (0, 32) and method == host == 0 and length <= 4096):
            if h.read(1):
                raise ValueError(_BAD)
            stored.append((size, name, attrs, mtime))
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


def _short_split(paths, crcs, check):
    """Supply Windows read-ahead only AFTER all RAR5 end markers.

    Some Windows builds reject an intact short final volume while crossing
    to it. Only use this for a single stored file with independently verified
    bytes. Never extend the input files or guess any missing archive bytes.
    """
    if len(paths) < 2 or crcs is None or len(crcs) != 1 or crcs[0] is None:
        return None
    limit = 2 * 1024 * 1024
    if os.path.getsize(paths[-1]) >= 512:
        return None
    remaining = limit - 512
    pieces, stored = [], []
    size = crc = 0
    for index, path in enumerate(paths):
        check()
        continues = index + 1 < len(paths)
        bound = remaining if continues else 511
        expected = os.path.getsize(path)
        if expected > bound:
            return None
        with open(path, "rb") as f:
            raw = f.read(expected + 1)
        if len(raw) != expected:
            raise ValueError(_BAD)
        remaining -= len(raw)
        pieces.append(raw)
        source = io.BytesIO(raw)
        if source.read(8) != b"Rar!\x1a\x07\x01\x00" or _rar5(source, stored) != ("main", 0, index):
            return None
        kind, packed, info = _rar5(source, stored)
        if kind != "file" or not packed or len(stored) != index + 1:
            return None
        before, after, checksum = info
        if (before, after) != (bool(index), continues):
            return None
        data = source.read(min(packed, bound))
        if len(data) != packed:
            raise ValueError(_BAD)
        size += packed
        crc = zlib.crc32(data, crc)
        # Every non-final volume has its own packed CRC, including middle parts.
        if (zlib.crc32(data) if continues else crc) != checksum:
            raise ValueError(_CRC)
        if _rar5(source, stored) != ("end", 0, continues) or source.read(1):
            return None
    if any(item != stored[0] for item in stored) or size != stored[0][0] or crc != crcs[0]:
        raise ValueError(_BAD)
    return b"".join(pieces) + bytes(512)


def _large_split_tail(paths, crcs, check, verify):
    """Validate a short stored RAR5 tail without making a full archive snapshot."""
    if (len(paths) < 2 or not crcs or len(crcs) != 1 or crcs[0] is None
            or os.path.getsize(paths[-1]) >= 512
            or sum(map(os.path.getsize, paths[:-1])) <= 2 * 1024 * 1024 - 512):
        return None
    total = crc = 0
    first = None
    for index, path in enumerate(paths):
        check()
        more = index + 1 < len(paths)
        stored = []
        with open(path, "rb") as file:
            if more:
                source = file
            else:
                tail = file.read(512)
                if len(tail) >= 512:
                    raise ValueError(_BAD)
                source = io.BytesIO(tail)
            if (source.read(8) != b"Rar!\x1a\x07\x01\x00"
                    or _rar5(source, stored) != ("main", 0, index)):
                return None
            kind, packed, info = _rar5(source, stored)
            if kind != "file" or not packed or len(stored) != 1:
                return None
            before, after, checksum = info
            if (before, after) != (bool(index), more):
                return None
            if index == 0:
                first = stored[0]
            total += packed
            if stored[0] != first or total > first[0]:
                raise ValueError(_BAD)
            if verify:
                part_crc = 0
                while packed:
                    check()
                    data = source.read(min(_CHUNK, packed))
                    if not data:
                        raise ValueError(_BAD)
                    packed -= len(data)
                    crc = zlib.crc32(data, crc)
                    part_crc = zlib.crc32(data, part_crc)
                if (part_crc if more else crc) != checksum:
                    raise ValueError(_CRC)
            else:
                source.seek(packed, os.SEEK_CUR)
            if _rar5(source, stored) != ("end", 0, more) or source.read(1):
                return None
    if total != first[0]:
        raise ValueError(_BAD)
    return tail + bytes(512)


class _VolumeInput:
    """Expose consecutive volumes and a verified in-memory tail to Windows.

    The callbacks and buffer must outlive archive_read_free. Never propagate
    a Python exception through the native callback boundary.
    """
    def __init__(self, paths, tail, check):
        self.parts = iter([*paths[:-1], None])
        self.tail = tail
        self.check = check
        self.buffer = c.create_string_buffer(_CHUNK)
        self.file = self.error = None

    def close(self):
        if self.file is not None:
            self.file.close()
            self.file = None

    def ready(self):
        if self.error is not None:
            raise self.error
        self.check()
        if self.file is None:
            path = next(self.parts, False)
            if path is False:
                return False
            self.file = io.BytesIO(self.tail) if path is None else open(path, "rb")
            self.remaining = len(self.tail) if path is None else os.fstat(self.file.fileno()).st_size
        return True

    def read(self, _reader, _context, address):
        try:
            if not self.ready():
                return 0
            count = self.file.readinto(self.buffer)
            if not count or count > self.remaining:
                raise ValueError(_BAD)
            address[0] = c.addressof(self.buffer)
            self.remaining -= count
            if not self.remaining:
                self.close()
            return count
        except BaseException as exc:
            self.error = exc
            return -1

    def skip(self, _reader, _context, amount):
        try:
            if amount <= 0 or not self.ready():
                return 0
            count = min(self.remaining, amount)
            self.file.seek(count, os.SEEK_CUR)
            self.remaining -= count
            if not self.remaining:
                self.close()
            return count
        except BaseException as exc:
            self.error = exc
            # Windows retries a negative skip indefinitely. Zero requests
            # ordinary reads, which propagate the saved failure instead.
            return 0


def _read(parts, begin, write, end, check):
    if isinstance(parts, (str, os.PathLike)):
        parts = (parts,)
    paths = [os.path.abspath(p) for p in parts]
    if not paths or len(paths) > MAX_PARTS or len(set(map(os.path.normcase, paths))) != len(paths):
        raise ValueError("Choose one complete set of archive parts.")
    for path in paths:
        check()
        if not Path(path).is_file():
            raise ValueError("One or more archive parts are missing.")
    crcs = _audit(paths, check)
    dll = _library()
    volumes = None
    reader = dll.archive_read_new()
    if not reader:
        raise ValueError("Windows could not allocate the archive reader.")

    def ok(result):
        if volumes is not None and volumes.error is not None:
            raise volumes.error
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
        # Keep the immutable buffer alive through archive_read_free.
        snapshot = _short_split(paths, crcs, check) if hasattr(dll, "archive_read_open_memory") else None
        if snapshot is None:
            tail = (_large_split_tail(paths, crcs, check, verify=write is not None)
                    if hasattr(dll, "archive_read_open2") else None)
            if tail is None:
                names = (c.c_wchar_p * (len(paths) + 1))(*paths, None)
                ok(dll.archive_read_open_filenames_w(reader, names, _CHUNK))
            else:
                volumes = _VolumeInput(paths, tail, check)
                read_cb, skip_cb = _READ(volumes.read), _SKIP(volumes.skip)
                ok(dll.archive_read_open2(reader, None, None, read_cb, skip_cb, None))
        else:
            ok(dll.archive_read_open_memory(reader, snapshot, len(snapshot)))
        header = _PTR()
        buffer = c.create_string_buffer(_CHUNK)
        chars = 0
        for index in range(_MAX_ENTRIES + 1):
            check()
            status = dll.archive_read_next_header(reader, c.byref(header))
            if status == 1:  # ARCHIVE_EOF
                ok(0)  # A callback may have failed during a native look-ahead.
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
                ok(n if n < 0 else 0)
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
        try:
            dll.archive_read_free(reader)
        finally:
            if volumes is not None:
                volumes.close()


def scan(parts, check=lambda: None):
    rows = []
    _read(parts, lambda _, entry: rows.append(entry), None, None, check)
    return rows


def stream(parts, begin, write, end, check):
    _read(parts, begin, write, end, check)

