"""Lanes' window always shows this version's own pages.

The window is a browser on a fixed local address, so it may keep the pages it was given. pywebview asks it not to, but
that request is lost on the way (the file's own reply replaces the headers), and after an update the window could show
the previous version's pages over the new engine."""
import shutil
from pathlib import Path


def classic_home(storage, known_user=False):
    """Read the previous version before fresh() writes this build's marker."""
    folder = Path(storage)
    try:
        major, minor, *_ = (folder / "lanes-pages.txt").read_text(encoding="utf-8").strip().split(".")
        return (int(major), int(minor)) < (1, 75)
    except (OSError, ValueError):
        return folder.is_dir() or bool(known_user)


def fresh(storage, version):
    """Call before the window starts. storage: the window's data folder; its saved theme and settings stay."""
    import webview.http as web
    if not getattr(web.bottle.static_file, "lanes", False):
        send = web.bottle.static_file

        def static_file(*a, **k):
            r = send(*a, **k)
            r.set_header("Cache-Control", "no-store")
            return r
        static_file.lanes = True
        web.bottle.static_file = static_file
    # what an earlier version left behind, once for each new version
    note = Path(storage) / "lanes-pages.txt"
    try:
        if note.read_text(encoding="utf-8") == version:
            return
    except (OSError, ValueError):
        pass
    kept = [Path(storage) / "EBWebView" / "Default" / n for n in ("Cache", "Code Cache")]
    for d in kept:
        shutil.rmtree(d, ignore_errors=True)
    if not any(d.exists() for d in kept):  # something still held a file: try again next time
        try:
            Path(storage).mkdir(parents=True, exist_ok=True)
            note.write_text(version, encoding="utf-8")
        except OSError:
            pass
