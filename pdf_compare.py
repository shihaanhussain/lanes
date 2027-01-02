"""Read only a PDF explicitly picked in Lanes. No persistent file access."""
import base64
from contextlib import ExitStack
import msvcrt
import os
from pathlib import Path
import stat


def select(window, visible):
    import webview
    import file_power as fp
    import pdf_editor
    cancelled = {"cancelled": True}
    try:
        if not visible():
            return cancelled
        files = window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=False, file_types=("PDF (*.pdf)",))
        if not visible() or not isinstance(files, (list, tuple)) or len(files) != 1:
            return cancelled
        path = Path(files[0])
        if path.suffix.lower() != ".pdf":
            return {"error": "Choose a PDF file."}
        # Do not follow links, remote shares, or offline placeholders. Keep
        # the selected file and its ancestors pinned while taking the copy.
        blocked = fp._UNSUPPORTED_ATTRIBUTES | stat.FILE_ATTRIBUTE_OFFLINE | 0x40000 | 0x400000
        with ExitStack() as stack:
            source = fp._checked_path(path, stack, extended=True)
            original = os.lstat(fp.filer._long(source))
            if not stat.S_ISREG(original.st_mode) or original.st_file_attributes & blocked:
                raise ValueError
            with fp._file_stream(source, fp._READ, 1, fp._OPEN_EXISTING, "rb") as stream:
                info = os.fstat(stream.fileno())
                if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                        or fp._stamp(info) != fp._stamp(original)
                        or fp._attributes(msvcrt.get_osfhandle(stream.fileno())) & blocked):
                    raise ValueError
                if not 0 < info.st_size <= pdf_editor.LIMIT:
                    return {"error": "Choose a nonempty PDF up to 8 MiB."}
                data = stream.read(pdf_editor.LIMIT + 1)
                if len(data) != info.st_size or fp._stamp(os.fstat(stream.fileno())) != fp._stamp(info):
                    raise ValueError
        if not visible():
            return cancelled
        payload = base64.b64encode(data).decode("ascii")
        info = pdf_editor.run("inspect", {}, payload)
        if not visible():
            return cancelled
        if "error" in info:
            return {"error": info["error"]}
        for page in info["pages"]:
            width, height = page["width"], page["height"]
            if max(width, height) > 10 * min(width, height):
                return {"error": "Choose a PDF with page proportions up to 10:1 in either direction."}
        # Keep only in the trusted editor page. No backend file tokens,
        # history or source paths, and no ability to re-open the original.
        return {"name": source.name, "pages": info["pages"], "data": payload}
    except Exception:
        return {"error": "Choose a readable local PDF without links, encryption or cloud placeholders."}
