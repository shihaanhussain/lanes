"""Save a new PDF to a local Windows folder without replacing existing files."""
from contextlib import ExitStack
import msvcrt
import os
from pathlib import Path
import uuid

import file_power as fp


def publish(path, raw: bytes) -> None:
    """Publish verified bytes by handle. The suggested file must not already exist."""
    if type(raw) is not bytes or not raw.startswith(b"%PDF-") or len(raw) > 8 * 1024**2:
        raise ValueError("Choose a PDF of at most 8 MiB.")
    if not isinstance(path, (str, Path)):
        raise ValueError("Choose a local PDF file.")
    name = str(path).replace("/", "\\")
    if (not name.lower().endswith(".pdf") or "." in name.split("\\")
            or any(0xD800 <= ord(c) <= 0xDFFF for c in name)):
        raise ValueError("Choose a valid local PDF filename.")
    target = fp._recovery_path(name)
    if target.suffix.lower() != ".pdf" or fp.cleaner._never(target):
        raise ValueError("Choose a new PDF outside protected folders.")

    with ExitStack() as parents:
        for folder in reversed(target.parents):
            parents.enter_context(fp._pin_folder(folder, fp._UNSUPPORTED_ATTRIBUTES))
        if why := fp.filer._into(target.parent, extended=True):
            raise ValueError(why)
        if os.path.lexists(fp.filer._long(target)):
            raise FileExistsError("Choose another filename. The destination is occupied.")

        # CREATE_NEW with exclusive sharing. Neither cleanup nor finalization
        # reopens a pathname that another process might have replaced.
        stage = target.with_name(".lanes-" + uuid.uuid4().hex + ".part")
        with fp._file_stream(stage, fp._READ | fp._WRITE | fp._DELETE, 0, fp._CREATE_NEW, "r+b") as out:
            handle = msvcrt.get_osfhandle(out.fileno())
            published = False
            try:
                if out.write(raw) != len(raw):
                    raise OSError("Incomplete PDF write.")
                out.flush()
                os.fsync(out.fileno())
                out.seek(0)
                if out.read(len(raw) + 1) != raw:
                    raise OSError("Could not verify the written PDF.")
                published = fp._publish_recovery(handle, target)
                if not published:
                    raise FileExistsError("Choose another filename. The destination is occupied.")
            finally:
                if not published and not fp._discard(handle):
                    raise OSError("Windows could not remove the temporary PDF.")
