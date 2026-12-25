"""More to do with files in Files: rename many at once, zip and unzip, join PDFs and pictures, take pages out of a PDF,
see what a file really is, its checksum, and whether two files are the same.

New files are always new: nothing here writes over a file. Long work runs as Files' one background job, with its progress,
Stop and refusals."""
import hashlib, os, re, shutil, stat, threading, time, zipfile
from pathlib import Path

import filer, tobin

MOST = 5000
UNZIP_FILES = 200_000
_HASH = [0]
SIGNS = [(b"\x89PNG", "PNG picture", "png"), (b"\xff\xd8\xff", "JPG picture", "jpg jpeg jfif jpe"), (b"GIF8", "GIF picture", "gif"), (b"BM", "BMP picture", "bmp dib"), (b"II*\0", "TIFF picture or camera photo", "tif tiff dng cr2 nef arw srw pef orf rw2"),
         (b"MM\0*", "TIFF picture or camera photo", "tif tiff dng nef arw pef"), (b"%PDF", "PDF", "pdf ai"), (b"MZ", "Windows program", "exe dll sys scr com ocx cpl drv mui efi pyd node ax tsp"), (b"\xd0\xcf\x11\xe0", "Older Office file or Windows installer", "doc xls ppt msi msg msp mst db vsd pub suo dot xlt pps"),
         (b"7z\xbc\xaf", "7-Zip archive", "7z"), (b"Rar!", "RAR archive", "rar cbr"), (b"\x1f\x8b", "GZip archive", "gz tgz svgz"), (b"fLaC", "FLAC sound", "flac"), (b"ID3", "MP3 sound", "mp3"), (b"OggS", "Ogg sound or video", "ogg oga ogv opus spx"),
         (b"\x1aE\xdf\xa3", "Matroska or WebM video", "mkv webm mka mks"), (b"SQLite format 3", "SQLite database", "db sqlite sqlite3 db3"), (b"L\0\0\0\x01\x14\x02", "Windows shortcut", "lnk"), (b"{\\rtf", "Rich text document", "rtf doc")]


def _start(what, work):
    """Run work() as Files' job. It gives back what to say, or raises with why."""
    with filer._LOCK:
        if filer._JOB["running"]:
            return "Lanes is still working on something. Wait until that's done."
        filer._JOB.update(running=True, what=what, done=0, total=0, files=0, name="", stop=False, error="", said="", id=filer._JOB["id"] + 1)

    def go():
        said = error = ""
        try:
            said = work()
        except filer._Stopped:
            said = "Stopped. Nothing half-made was kept."
        except ValueError as e:
            error = str(e)
        except OSError as e:
            error = filer._said(e) if getattr(e, "winerror", None) else "There isn't enough room on that drive." if e.errno == 28 else "Windows didn't let Lanes do that."
        except Exception:
            error = "One of those files is damaged, or not a kind Lanes can read."
        filer._JOB.update(said=said, error=error, running=False)
    try:
        threading.Thread(target=go, daemon=True, name="files").start()
    except (RuntimeError, OSError):
        filer._JOB["running"] = False
        return "The file job couldn't start. Try again."
    return ""


def _go_on():
    if filer._JOB["stop"]:
        raise filer._Stopped


def _place(part, folder, name, folder_like=False):
    """Give a finished working file its real name, or the next free one."""
    for _ in range(50):
        to = os.path.join(folder, filer.free_name(folder, name, folder_like))
        try:
            os.rename(filer._long(str(part)), filer._long(to))
            return to
        except FileExistsError:
            continue
    raise ValueError("Every name Lanes tried is taken.")


def _clear(part):
    try:
        shutil.rmtree(filer._long(str(part))) if os.path.isdir(filer._long(str(part))) else os.unlink(filer._long(str(part)))  # only ever Lanes' own working file
    except OSError:
        pass


def _part(folder, end=""):
    return os.path.join(folder, f".lanes-part {os.getpid()}-{time.monotonic_ns()}{end}")


def _reserve(folder, end=""):
    path = _part(folder, end)
    if end:
        with open(filer._long(path), "xb"):
            pass
    else:
        os.mkdir(filer._long(path))
    return path


def _checked(paths):
    out = []
    for p in list(paths)[:MOST]:
        if why := filer._allowed(p):
            raise ValueError(f"{os.path.basename(str(p))}: {why}")
        p = os.path.abspath(str(p))
        if not os.path.exists(filer._long(p)):
            raise ValueError(f"{os.path.basename(p)}: It isn't there any more.")
        out.append(p)
    if not out:
        raise ValueError("Pick a file first.")
    return out


# ---------- rename many ----------
def rename_plan(paths, how, a="", b=""):
    """[[old name, new name, why not]]: how = "number" (a = the new name), "replace" (a becomes b), "add" (a before, b after)."""
    rows, a, b = [], str(a or ""), str(b or "")
    names = [os.path.basename(str(p).rstrip("\\")) for p in list(paths)[:MOST]]
    wide = max(2, len(str(len(names))))
    for i, (p, n) in enumerate(zip(paths, names), 1):
        stem, dot, ext = (n, "", "") if os.path.isdir(p) or "." not in n[1:] else n.rpartition(".")
        if how == "number":
            stem = f"{a.strip()} {i:0{wide}d}".strip() if a.strip() else stem
        elif how == "replace":
            stem = re.sub(re.escape(a), lambda m: b, stem, flags=re.I) if a else stem
        elif how == "add":
            stem = f"{a}{stem}{b}"
        else:
            raise ValueError("Pick how to rename them.")
        rows.append([n, stem + dot + ext, ""])
    seen = {}
    for p, r in zip(paths, rows):
        if r[0] == r[1]:
            continue
        to = os.path.join(os.path.dirname(os.path.abspath(str(p))), r[1])
        key = tobin.norm(to)
        r[2] = filer._name_ok(r[1]) or filer._allowed(p) or tobin.refuse(p) or ("Two would get this name." if key in seen else "") or ("That name is taken." if os.path.lexists(filer._long(to)) and key != tobin.norm(str(p)) else "")
        seen[key] = 1
    return rows


def rename_many(paths, how, a="", b=""):
    """Rename them all, or none when one can't be. {"done": n, "error": why}. Undo puts the old names back."""
    paths = [os.path.abspath(str(p)) for p in list(paths)[:MOST]]
    rows = rename_plan(paths, how, a, b)
    if bad := next((r for r in rows if r[2]), None):
        return {"done": 0, "error": f"{bad[1] or bad[0]}: {bad[2]}"}
    if filer._JOB["running"]:
        return {"done": 0, "error": "Wait until Lanes is done with the last job."}
    undo, error = [], ""
    for p, (old, new, _) in zip(paths, rows):
        if old == new:
            continue
        to = os.path.join(os.path.dirname(p), new)
        try:
            os.rename(filer._long(p), filer._long(to))
        except OSError as e:
            error = f"{old}: {filer._said(e)}" + (" The ones before it have their new names." if undo else "")
            break
        filer._follow_tags(p, to)
        undo.append((to, p))
    if undo:
        filer._UNDO[:] = undo
    return {"done": len(undo), "error": error}


# ---------- zip ----------
def zip_up(paths):
    """Put files and folders into one new ZIP beside them."""
    try:
        paths = _checked(paths)
    except ValueError as e:
        return str(e)
    folder = os.path.dirname(paths[0])
    if why := filer._into(folder):
        return why

    def work():
        part, links, seen = None, 0, set()
        try:
            plan = []
            for p in paths:
                dirs, files, n = filer._tree(p)
                links += n
                top = os.path.basename(p)
                stem, ext = (top, "") if os.path.isdir(p) else os.path.splitext(top)
                n = 1
                while os.path.normcase(top) in seen:
                    n += 1
                    top = f"{stem} ({n}){ext}"
                seen.add(os.path.normcase(top))
                plan += [(d, top + d[len(p):], -1) for d in dirs] + [(f, top + f[len(p):], s) for f, s in files]
            filer._JOB["total"] = sum(max(0, s) for *_, s in plan)
            part = _reserve(folder, ".zip")
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, allowZip64=True, compresslevel=6, strict_timestamps=False) as z:
                for p, name, size in plan:
                    _go_on()
                    if size < 0:
                        z.writestr(name.replace("\\", "/") + "/", b"")
                        continue
                    filer._JOB["name"] = os.path.basename(p)
                    i = zipfile.ZipInfo.from_file(filer._long(p), name, strict_timestamps=False)
                    i.compress_type = zipfile.ZIP_STORED if name.rpartition(".")[2].lower() in ("jpg", "jpeg", "png", "webp", "mp4", "mkv", "mov", "mp3", "m4a", "zip", "7z", "rar", "docx", "xlsx", "pptx") else zipfile.ZIP_DEFLATED
                    with open(filer._long(p), "rb") as f, z.open(i, "w", force_zip64=size > 2_000_000_000) as out:
                        while block := f.read(1 << 20):
                            _go_on()
                            out.write(block)
                            filer._JOB["done"] += len(block)
            to = _place(part, folder, (os.path.basename(paths[0]) if os.path.isdir(paths[0]) else Path(paths[0]).stem if len(paths) == 1 else os.path.basename(folder.rstrip("\\")) or "Files") + ".zip")
            return f"{os.path.basename(to)} is ready." + (f" {links} link{'s' * (links != 1)} left out." if links else "")
        finally:
            if part:
                _clear(part)
    return _start("Zipping", work)


def _open_zip(path):
    try:
        return zipfile.ZipFile(filer._long(path))
    except (zipfile.BadZipFile, NotImplementedError):
        raise ValueError("That isn't a ZIP Lanes can open. It may be damaged.") from None


def peek(path, most=60):
    """What is inside a ZIP, as a few lines, without taking anything out."""
    try:
        with _open_zip(path) as z:
            rows = [i for i in z.infolist() if not i.is_dir()]
        return "\n".join([f"{len(rows):,} file{'s' * (len(rows) != 1)} inside", ""] + [i.filename for i in rows[:most]] + (["…"] if len(rows) > most else []))
    except (ValueError, OSError):
        return ""


def unzip(path):
    """Take everything out of a ZIP into a new folder beside it."""
    try:
        path = _checked([path])[0]
    except ValueError as e:
        return str(e)
    folder = os.path.dirname(path)
    if why := filer._into(folder):
        return why

    def work():
        part, left = _reserve(folder), 0
        try:
            with _open_zip(path) as z:
                rows = z.infolist()
                if len(rows) > UNZIP_FILES:
                    raise ValueError("That ZIP holds more files than Lanes takes out at once.")
                if any(i.flag_bits & 1 for i in rows):
                    raise ValueError("That ZIP is locked with a password. File Explorer can open it.")
                filer._JOB["total"] = total = sum(i.file_size for i in rows)
                if total > shutil.disk_usage(folder).free - 500_000_000:
                    raise ValueError("There isn't enough room on that drive.")
                try:
                    with open(path + ":Zone.Identifier", "rb") as f:  # came from the internet: so did what is inside
                        mark = f.read(4000)
                except OSError:
                    mark = b""
                for i in rows:
                    _go_on()
                    bits = [b for b in re.split(r"[\\/]", i.filename) if b]
                    if not bits or any(filer._name_ok(b) for b in bits) or stat.S_ISLNK(i.external_attr >> 16):  # "..", a drive, a link: never outside its own folder
                        left += 1
                        continue
                    to = os.path.join(part, *bits)
                    os.makedirs(filer._long(to if i.is_dir() else os.path.dirname(to)), exist_ok=True)
                    if i.is_dir():
                        continue
                    filer._JOB["name"] = bits[-1]
                    room = i.file_size
                    try:
                        with z.open(i) as f, open(filer._long(to), "xb") as out:
                            while block := f.read(1 << 20):
                                _go_on()
                                room -= len(block)
                                if room < 0:
                                    raise ValueError("That ZIP is damaged: it holds more than it says.")
                                out.write(block)
                                filer._JOB["done"] += len(block)
                    except FileExistsError:
                        left += 1
                        continue
                    except (zipfile.BadZipFile, NotImplementedError, RuntimeError):
                        raise ValueError(f"{bits[-1]} in that ZIP is damaged, or packed in a way Lanes can't read.") from None
                    if mark:
                        with open(filer._long(to) + ":Zone.Identifier", "wb") as f:
                            f.write(mark)
            to = _place(part, folder, Path(path).stem, True)
            return f"Unzipped into {os.path.basename(to)}." + (f" {left} left out: their names aren't safe here or came twice." if left else "")
        finally:
            _clear(part)
    return _start("Unzipping", work)


# ---------- PDF ----------
def join(paths):
    """PDFs and pictures, in this order, as one new PDF."""
    import convert, papers
    try:
        paths = _checked(paths)
        if len(paths) < 2 or any(convert.kind_of(p) not in ("pdf", "image") for p in paths):
            raise ValueError("Pick two or more PDFs or pictures.")
    except ValueError as e:
        return str(e)
    folder = os.path.dirname(paths[0])
    if why := filer._into(folder):
        return why

    def work():
        import pypdf
        out = pypdf.PdfWriter()
        part, mids = _reserve(folder, ".pdf"), []
        try:
            for p in paths:
                _go_on()
                filer._JOB["name"] = os.path.basename(p)
                if convert.kind_of(p) == "image":
                    mids.append(_reserve(folder, ".pdf"))
                    convert._picture(Path(p), Path(mids[-1]), "PDF", "high")
                    out.append(mids[-1])
                else:
                    try:
                        out.append(papers._open_pdf(p))
                    except ValueError as e:
                        raise ValueError(f"{os.path.basename(p)}: {e}") from None
            out.write(part)
            return f"{os.path.basename(_place(part, folder, 'Joined.pdf'))} is ready."
        finally:
            out.close()
            for p in [part, *mids]:
                _clear(p)
    return _start("Joining", work)


def pages_of(text, n):
    """Page numbers from "1-3, 5" for a document of n pages."""
    out = []
    for bit in filter(None, re.split(r"[,;\s]+", re.sub(r"\s*[-\u2013]\s*", "-", str(text or "").strip()))):
        m = re.fullmatch(r"(\d{1,6})(?:-(\d{1,6}))?", bit)
        if not m:
            raise ValueError('Type pages like "1-3, 5".')
        a, b = int(m[1]), int(m[2] or m[1])
        if not 1 <= min(a, b) <= max(a, b) <= n:
            raise ValueError(f"That PDF has {n} page{'s' * (n != 1)}.")
        out += range(a, b + 1) if a <= b else range(a, b - 1, -1)
    if not out or len(out) > 20000:
        raise ValueError('Type pages like "1-3, 5".')
    return out


def take(path, pages, each=False):
    """These pages as a new PDF, in the order they were typed, or each as a PDF of its own in a new folder."""
    import papers, pypdf
    try:
        path = _checked([path])[0]
        r = papers._open_pdf(path)
        want = pages_of(pages or f"1-{len(r.pages)}", len(r.pages))
    except ValueError as e:
        return str(e)
    except Exception:
        return "That PDF is damaged."
    folder, stem = os.path.dirname(path), Path(path).stem
    if why := filer._into(folder):
        return why

    def work():
        part = _reserve(folder, "" if each else ".pdf")
        try:
            if each:
                wide = max(2, len(str(len(r.pages))))
                for n in dict.fromkeys(want):
                    _go_on()
                    filer._JOB["name"] = f"Page {n}"
                    w = pypdf.PdfWriter()
                    w.append(r, pages=[n - 1])
                    w.write(os.path.join(part, f"Page {n:0{wide}d}.pdf"))
                    w.close()
            else:
                w = pypdf.PdfWriter()
                for n in want:
                    _go_on()
                    w.append(r, pages=[n - 1], import_outline=False)
                w.write(part)
                w.close()
            return f"{os.path.basename(_place(part, folder, f'{stem} pages' + ('' if each else '.pdf'), each))} is ready."
        finally:
            _clear(part)
    return _start("Taking pages", work)


# ---------- what it is ----------
def details(path):
    """{"path","really","odd","made","error"}: what a file is by its contents, and whether its name says something else."""
    try:
        path = _checked([path])[0]
        s = os.stat(filer._long(path))
        if os.path.isdir(path):
            return {"path": path, "really": "Folder", "odd": False, "made": s.st_birthtime, "error": ""}
        if s.st_file_attributes & 0x441000:
            return {"path": path, "really": "", "odd": False, "made": s.st_birthtime, "error": ""}  # only in the cloud: reading it would download it
        with open(filer._long(path), "rb") as f:
            head = f.read(4096)
    except ValueError as e:
        return {"error": str(e)}
    except OSError as e:
        return {"error": filer._said(e)}
    ext = path.rpartition(".")[2].lower() if "." in os.path.basename(path)[1:] else ""
    really, fits = next(((n, e.split()) for b, n, e in SIGNS if head.startswith(b)), ("", []))
    if head[:4] == b"PK\x03\x04":
        first = head[30:120]
        really = "Android app" if ext == "apk" else "ZIP file"
        if first.startswith((b"[Content_Types]", b"_rels", b"docProps", b"word/", b"xl/", b"ppt/")):
            really = "Office document"
        fits = [ext] if ext not in {x for _, _, e in SIGNS for x in e.split()} | {"txt"} else ["zip"]
    elif head[4:8] == b"ftyp":
        brand = head[8:12]
        really, fits = ("HEIC or AVIF picture", "heic heif hif avif".split()) if brand in (b"heic", b"heix", b"mif1", b"avif", b"hevc", b"msf1") else ("MP4 or QuickTime video or sound", "mp4 m4v m4a m4b mov 3gp qt cr3 f4v aac".split())
    elif head[:4] == b"RIFF":
        really, fits = {b"WAVE": ("WAV sound", ["wav"]), b"AVI ": ("AVI video", ["avi"]), b"WEBP": ("WebP picture", ["webp"])}.get(head[8:12], ("", []))
    elif not really and head and b"\0" not in head:
        try:
            head[:4000].decode("utf-8") if len(head) < 4096 else head.decode("utf-8", "ignore")
            really = "Text"
        except UnicodeDecodeError:
            pass
    return {"path": path, "really": really, "odd": bool(fits and ext and ext not in fits), "made": s.st_birthtime, "error": ""}


def checksum(path):
    """The SHA-256 of a file. Asking for another one ends this one: ""."""
    _HASH[0] = me = _HASH[0] + 1
    try:
        h = hashlib.sha256()
        with open(filer._long(_checked([path])[0]), "rb") as f:
            while block := f.read(1 << 20):
                if _HASH[0] != me:
                    return ""
                h.update(block)
        return h.hexdigest()
    except (OSError, ValueError):
        return ""


def same(a, b):
    """Whether two files hold exactly the same, in words."""
    try:
        a, b = _checked([a, b])
        if os.path.isdir(a) or os.path.isdir(b):
            return "Pick two files."
        x, y = os.path.getsize(filer._long(a)), os.path.getsize(filer._long(b))
        if x != y:
            return "They are different: one is bigger."
        _HASH[0] = me = _HASH[0] + 1
        with open(filer._long(a), "rb") as f, open(filer._long(b), "rb") as g:
            while block := f.read(1 << 20):
                if _HASH[0] != me:
                    return ""
                if block != g.read(1 << 20):
                    return "They are different, though the size is the same."
            if g.read(1):
                return "They are different: one is bigger."
        return "They are exactly the same."
    except ValueError as e:
        return str(e)
    except OSError as e:
        return filer._said(e)
