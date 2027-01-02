"""Read-only checks shared by archive preview and extraction.

Only a decoder can tell whether the last volume is missing. The writer must
also enforce the actual byte limit, free space and containment at write time.
"""
import os
import re
import stat
import unicodedata
from pathlib import Path

MAX_ENTRIES = 100_000
MAX_BYTES = 100 * 1024 ** 3
MAX_DEPTH = 32
MAX_PARTS = 4096

_PART_RAR = re.compile(r"(.+)\.part([0-9]+)\.rar", re.I | re.ASCII)
_PART_7Z = re.compile(r"(.+)\.7z\.([0-9]{3,})", re.I | re.ASCII)
_OLD_RAR = re.compile(r"(.+)\.(rar|[r-z][0-9]{2})", re.I | re.ASCII)
_DEVICE = re.compile(r"CON|AUX|PRN|NUL|CLOCK\$|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]", re.I)
_SHORT = re.compile(r"[^.]{0,6}~[0-9]+(?:\..*)?", re.ASCII)
_BAD = re.compile(r'[\x00-\x1f<>:"/\\|?*\ud800-\udfff]')


def _valid_component(name):
    if not name or name.endswith((" ", ".")) or _BAD.search(name):
        return False
    base = name.partition(".")[0].rstrip(" ")
    return (not _DEVICE.fullmatch(base) and not _SHORT.fullmatch(name)
            and len(name.encode("utf-16-le")) <= 480)


def _regular(path):
    try:
        info = os.stat(path, follow_symlinks=False)
    except OSError as exc:
        raise ValueError(f"Cannot read archive part {path.name}.") from exc
    if (not stat.S_ISREG(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f"Select a regular local file. {path.name} is a folder or a link.")


def resolve_parts(path):
    """Return ordered paths and a safe output stem, even from a later part."""
    raw = os.fspath(path)
    if not isinstance(raw, str) or raw.replace("\\", "/").startswith("//") or "\0" in raw:
        raise ValueError("Choose an archive on a local drive.")
    source = Path(raw).absolute()
    name = source.name
    if not _valid_component(name):
        raise ValueError("Choose an archive with a valid Windows file name.")
    _regular(source)
    for pattern in (_PART_7Z, _PART_RAR, _OLD_RAR):
        match = pattern.fullmatch(name)
        if match:
            stem = match[1]
            break
    else:
        if name.lower().endswith(".7z") and _valid_component(name[:-3]):
            return [str(source)], name[:-3]
        raise ValueError("Choose a 7z or RAR archive.")
    if not _valid_component(stem):
        raise ValueError("The archive needs a safe output folder name.")

    parts = {}
    try:
        with os.scandir(source.parent) as entries:
            for entry in entries:
                m = pattern.fullmatch(entry.name)
                if not m or os.path.normcase(m[1]) != os.path.normcase(stem):
                    continue
                digits = m[2].lower()
                if pattern is _OLD_RAR:
                    n = 1 if digits == "rar" else 2 + (ord(digits[0]) - ord("r")) * 100 + int(digits[1:])
                else:
                    n = int(digits)
                if n > MAX_PARTS:
                    raise ValueError(f"Archive volume numbers cannot exceed {MAX_PARTS}.")
                if n < 1 or n in parts:
                    raise ValueError(f"Invalid or duplicate volume number in {entry.name}.")
                parts[n] = Path(entry.path)
    except OSError as exc:
        raise ValueError("Cannot check the archive's folder for other parts.") from exc

    if not parts or source not in parts.values():
        raise ValueError("The archive changed. Select it again.")
    width = len(pattern.fullmatch(parts.get(1, source).name)[2])
    ordered = []
    for n in range(1, max(parts) + 1):
        if pattern is _OLD_RAR:
            suffix = ".rar" if n == 1 else f".{chr(ord('r') + (n-2)//100)}{(n-2)%100:02d}"
        elif pattern is _PART_7Z:
            suffix = f".7z.{n:0{width}d}"
        else:
            suffix = f".part{n:0{width}d}.rar"
        if n not in parts:
            raise ValueError(f"Missing {stem}{suffix}. Put all parts in the same folder.")
        part = parts[n]
        if part.name[len(stem):].lower() != suffix:
            raise ValueError(f"Inconsistent part numbering. Expected {stem}{suffix}.")
        _regular(part)
        ordered.append(str(part))
    return ordered, stem


def validate(rows):
    """Keep entry indices stable. A blocked name is for display only, never a path."""
    result, explicit, folders = [], set(), set()
    total = name_bytes = 0
    for row in rows:
        if len(result) >= MAX_ENTRIES:
            raise ValueError("An archive can contain at most 100,000 entries.")
        size = row.get("size")
        if type(size) is not int or size < 0:
            raise ValueError("An entry has no reliable uncompressed size.")
        total += size
        if total > MAX_BYTES:
            raise ValueError("The archive exceeds the 100 GiB extraction limit.")
        raw, kind = row.get("name"), row.get("kind")
        name = raw.replace("\\", "/") if isinstance(raw, str) else ""
        if kind == "dir":
            name = name.removesuffix("/")
        name_bytes += len(name.encode("utf-8", "surrogatepass"))
        if name_bytes > 32 * 1024 ** 2:
            raise ValueError("The archive has too much file name data.")
        if name.count("/") >= MAX_DEPTH or len(name) > 4096:
            raise ValueError("An archive path is too long or too deeply nested.")
        pieces = name.split("/")
        record = {"name": name, "size": size, "kind": "blocked"}
        result.append(record)
        if (kind not in ("dir", "file") or (kind == "dir" and size)
                or not all(map(_valid_component, pieces))):
            continue
        # A child can imply a directory before the directory's own record.
        # Check every parent before reserving any names for this entry.
        key = unicodedata.normalize("NFC", name).casefold().upper()
        if key in explicit or (key in folders and kind == "file"):
            continue
        parents = [key[:i] for i, c in enumerate(key) if c == "/"]
        if any(p in explicit and p not in folders for p in parents):
            continue
        explicit.add(key)
        folders.update(parents)
        if kind == "dir":
            folders.add(key)
        if len(folders) > MAX_ENTRIES:
            raise ValueError("The archive would create too many folders.")
        record["kind"] = kind
    return result

