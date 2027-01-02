"""Convert: pictures, sound, video and documents into another kind, on this PC. Nothing is uploaded and the originals are never changed.

Pictures go through Pillow, and HEIC and camera raw photos through Windows' own reader where the PC has it. Sound and video
go through ffmpeg, which the user gets on this page or Downloads. Documents are in papers.py. A result is written under a working name and only takes its
real one when it is whole, so a stopped or failed file leaves nothing half-made. A name that is taken gets a number. New files
wait while a game's mode is on."""
import os, re, shutil, subprocess, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import filer, papers, recorder

NOWIN, GENTLE = 0x08000000, 0x4000  # no window; below normal, so the PC stays quick
MOST = 1000
PIXELS = 400_000_000  # a bigger picture than this would fill the memory
PILLOW = set("jpg jpeg jfif jpe png webp avif bmp tif tiff gif ico tga psd".split())
WINDOWS = set("heic heif hif jxl jxr dng cr2 cr3 nef arw raf orf rw2 pef srw".split())
SOUND = set("mp3 wav flac m4a aac ogg opus wma aiff aif ac3 mka".split())
VIDEO = {e[1:] for e in recorder.FILMS} - {"gif"} | {"mts", "vob", "ogv"}
SOUNDS = ["MP3", "M4A", "WAV", "FLAC", "Opus", "OGG", "AAC", "AIFF", "WMA"]
OUT = {"image": ["JPG", "PNG", "WebP", "AVIF", "PDF", "GIF", "TIFF", "BMP", "ICO"], "audio": SOUNDS, "video": ["MP4", "MKV", "MOV", "WebM", "AVI", "WMV", "GIF", *SOUNDS], **papers.OUT}
ALIAS = {"jpeg": "jpg", "jfif": "jpg", "jpe": "jpg", "tif": "tiff", "aif": "aiff", "htm": "html"}
QUALITY = ("high", "medium", "small")
JPEG, WEBP, AVIF = {"high": 92, "medium": 82, "small": 68}, {"high": 90, "medium": 80, "small": 62}, {"high": 78, "medium": 62, "small": 45}
CRF, VP9, KBPS = {"high": 18, "medium": 23, "small": 28}, {"high": 24, "medium": 32, "small": 38}, {"high": 256, "medium": 160, "small": 96}
_LOCK = threading.RLock()
_ROWS = []
_S = {"running": False, "crop": None, "stop": False, "next": 1, "procs": set()}
busy = [lambda: False]  # set by lanes_app: a game is on


def kind_of(path):
    e = str(path).rpartition(".")[2].lower()
    return "image" if e in PILLOW | WINDOWS else "audio" if e in SOUND else "video" if e in VIDEO else papers.kind_of(e)


def can(kind, ext):
    """What a file can become here, and whether Office or LibreOffice would add to it."""
    return papers.can(kind, ext) if kind in papers.OUT else (sorted(OUT[kind], key=lambda t: t.lower() == ALIAS.get(ext, ext)), False)  # its own kind comes last: only useful to make it smaller


def valid_side(value):
    # The same limit applies to video, whose encoder may require even dimensions.
    return type(value) is int and (value == 0 or 64 <= value <= 8192 and value % 2 == 0)


def options():
    import store
    o = store.get("convert")
    o = o if isinstance(o, dict) else {}
    folder = o.get("folder") if isinstance(o.get("folder"), str) and os.path.isdir(o["folder"]) else ""
    last = o.get("last") if isinstance(o.get("last"), dict) else {}
    return {"quality": o.get("quality") if o.get("quality") in QUALITY else "high", "folder": folder, "side": o.get("side") if valid_side(o.get("side")) else 0, "clean": bool(o.get("clean")),
            "last": {k: last.get(k) if last.get(k) in OUT[k] else OUT[k][0] for k in OUT}}


def set_option(name, value):
    import store
    if name == "quality" and value in QUALITY:
        store.put("convert", {**options(), "quality": value})
    elif (name == "side" and valid_side(value)) or name == "clean":
        store.put("convert", {**options(), name: value if name == "side" else bool(value)})
    elif name == "folder" and not value:
        store.put("convert", {**options(), "folder": ""})
    elif name == "folder":
        if why := filer._into(value):
            return why
        store.put("convert", {**options(), "folder": os.path.abspath(str(value))})
    else:
        return "That isn't a setting Lanes knows."
    return ""


def state():
    with _LOCK:
        rows = [{k: r[k] for k in ("id", "name", "kind", "size", "to", "state", "pct", "out", "after", "error")} | dict(zip(("can", "short"), can(r["kind"], r["ext"])), media_box=r.get("_media", {}).get("box")) for r in _ROWS]
        running = _S["running"]
        crop = list(_S["crop"]) if _S["crop"] else None
    return {"rows": rows, "running": running, "crop": crop, "waiting": running and bool(busy[0]()),
            "ffmpeg": bool(recorder.ffmpeg()), "options": options()}


def add(paths):
    """Put files on the list; a folder gives the files right inside it. "" or what was left out."""
    left, last = 0, options()["last"]
    todo = []
    for p in list(paths)[:MOST]:
        p = os.path.abspath(str(p))
        if filer._allowed(p):
            left += 1
        elif os.path.isdir(p):
            todo += [i["path"] for i in filer.look(p)["items"] if not i["dir"] and kind_of(i["path"])]
        else:
            todo.append(p)
    with _LOCK:
        have = {os.path.normcase(r["path"]) for r in _ROWS if r["state"] in ("ready", "waiting", "working")}
        for p in todo:
            k = kind_of(p)
            if not k or not os.path.isfile(p):
                left += 1
                continue
            if os.path.normcase(p) in have:
                continue
            if len(_ROWS) >= MOST:
                left += 1
                continue
            ext = p.rpartition(".")[2].lower()
            to = last[k] if last[k] in (ways := can(k, ext)[0]) and last[k].lower() != ALIAS.get(ext, ext) else ways[0]
            _ROWS.append({"id": _S["next"], "path": p, "name": os.path.basename(p), "ext": ext, "kind": k, "size": os.path.getsize(p), "to": to, "state": "ready", "pct": 0, "out": "", "after": 0, "error": ""})
            _S["next"] += 1
            have.add(os.path.normcase(p))
    return f"{left} file{'s' * (left != 1)} left out: Lanes doesn't convert that kind." if left else ""


def _row(i):
    return next((r for r in _ROWS if r["id"] == i), None)


def set_to(i, to):
    """What a file should become. i=None sets every waiting file of the kinds that can."""
    import store
    with _LOCK:
        for r in _ROWS if i is None else [_row(i)]:
            if r and r["state"] not in ("waiting", "working") and to in can(r["kind"], r["ext"])[0]:
                r.pop("_media", None)
                r.update(to=to, state="ready", error="", out="", after=0, pct=0)
                o = options()
                store.put("convert", {**o, "last": {**o["last"], r["kind"]: to}})


def remove(i=None):
    """Take a file off the list (never off the disk). i=None clears everything that isn't being worked on."""
    with _LOCK:
        _ROWS[:] = [r for r in _ROWS if r["state"] == "working" or i is not None and r["id"] != i]


def source(i):
    r = _row(i)
    return r["path"] if r else ""


def result(i):
    r = _row(i)
    return r["out"] if r and r["out"] and os.path.exists(r["out"]) else ""


# ---------- doing it ----------
def start(crop=None, crop_ids=None, *, media=None):
    """"" when under way, else why not."""
    with _LOCK:
        todo = [r for r in _ROWS if r["state"] in ("ready", "failed", "stopped")]
        if _S["running"]:
            return "Lanes is converting already."
        if media is not None:
            import media_crop
            ident, tag, box = media
            todo = [r for r in todo if type(ident) is int and r["id"] == ident]
            if not todo:
                return "Open Crop again on a pending file."
            try:
                plan = media_crop.prepare(todo[0], tag, box)
            except ValueError as error:
                return str(error)
        if not todo:
            return "Add some files first."
        if crop is not None:
            if (type(crop) is not list or len(crop) != 2 or
                    not all(valid_side(n) and n for n in crop) or crop[0]*crop[1] > 16_000_000):
                return "Use even crop dimensions from 64 to 8192 pixels, up to 16 megapixels."
            if crop_ids != [r["id"] for r in todo]:
                return "The batch changed. Choose the crop again or switch to a longest-side limit."
            if any(r.get("_media") or r["kind"] != "image" or r["ext"] in WINDOWS or r["ext"] == "ico"
                   or r["to"] == "ICO" for r in todo):
                return "Exact crop needs still pictures only. Convert camera files and icons to PNG first."
        tool = recorder.ffmpeg()
        if not tool and (media is not None or any(r.get("_media") for r in todo)):
            return "Media cropping needs ffmpeg. Get it on this page first."
        if not tool and all(r["kind"] in ("audio", "video") for r in todo):
            return "Sound and video need ffmpeg. Get it on this page first."
        o = options()
        if crop is not None:
            # One immutable batch only. Never carry a destructive framing choice into defaults.
            o.update(side=0, crop=tuple(crop))
        if o["folder"] and (why := filer._into(o["folder"])):
            return why
        if media is not None:
            row = todo[0]
            row.pop("_preview", None)
            row.update(_media=plan, to="GIF" if row["ext"] == "gif" else "MP4")
        for r in todo:
            r.update(state="waiting", pct=0, error="", out="", after=0)
        _S.update(running=True, stop=False, crop=o.get("crop"))
    try:
        threading.Thread(target=_run, args=(todo, tool, o), daemon=True, name="convert").start()
    except (RuntimeError, OSError):
        with _LOCK:
            for r in todo:
                r["state"] = "ready"
            _S.update(running=False, crop=None)
        return "The conversion couldn't start. Try again."
    return ""


def stop():
    # Quit also calls this. Signal first, without waiting for destination I/O.
    _S["stop"] = True
    for p in list(_S["procs"]):
        try:
            p.kill()
        except OSError:
            pass


class Stopped(Exception):
    pass


def _run(todo, tool, o):
    films = [r for r in todo if r["kind"] != "image" or r.get("_media")]
    try:
        with ThreadPoolExecutor(max(1, min(4, (os.cpu_count() or 2) // 2))) as many:  # pictures side by side, films one at a time: ffmpeg uses every core itself
            work = [many.submit(_one, r, tool, o) for r in todo if r["kind"] == "image" and not r.get("_media")]
            for r in films:
                _one(r, tool, o)
            for f in work:
                f.result()
    finally:
        with _LOCK:
            _S.update(running=False, crop=None)


def _one(r, tool, o):
    while busy[0]() and not _S["stop"]:
        time.sleep(1)
    if _S["stop"]:
        r["state"] = "stopped"
        return
    r["state"] = "working"
    work = None
    try:
        src = Path(r["path"])
        folder = Path(o["folder"] or src.parent)
        if why := filer._into(folder):
            raise ValueError(why)
        ext = {"Opus": "opus"}.get(r["to"], r["to"].lower())
        pages = r["kind"] == "pdf" and r["to"] in OUT["image"]  # a folder with a picture of every page
        work = Path(tempfile.mkdtemp(dir=folder, prefix=".lanes-part-"))
        part = work / ("pages" if pages else f"result.{ext}")
        if r.get("_media"):
            import media_crop
            media_crop.export(tool, src, part, r, o["quality"])
        elif r["kind"] == "image":
            _picture(src, part, r["to"], o["quality"], o["side"], o["clean"], o.get("crop"))
        elif r["kind"] in papers.OUT:
            papers.convert(src, part, r["kind"], r["to"], o["quality"], _S, lambda pct: r.update(pct=min(99, pct)))
        else:
            if not tool:
                raise ValueError("Needs ffmpeg. Get it on this page first.")
            _film(tool, src, part, r, o["quality"], o["side"], o["clean"])
        if _S["stop"]:
            raise Stopped
        whole = part
        if pages and len(one := list(part.iterdir())) == 1:  # a single page needs no folder
            whole, pages = one[0], False
        if not whole.exists() or not (any(whole.iterdir()) if pages else whole.stat().st_size):
            raise ValueError("It didn't work, and nothing was saved.")
        for _ in range(50):
            out = folder / filer.free_name(str(folder), src.stem if pages else f"{src.stem}.{ext}")
            try:
                source, target = filer._long(str(whole)), filer._long(str(out))
                # Passing this final check commits one rename attempt. Stop cannot
                # retract an in-flight move, but a name collision needs a new check.
                if _S["stop"]:
                    raise Stopped
                os.rename(source, target)  # Windows refuses a name taken meanwhile
                break
            except FileExistsError:
                if _S["stop"]:
                    raise Stopped
                continue
        else:
            raise ValueError("Every name Lanes tried is taken.")
        r.update(out=str(out), after=sum(f.stat().st_size for f in out.iterdir()) if pages else out.stat().st_size, pct=100, state="done")
    except Stopped:
        r["state"] = "stopped"
    except MemoryError:
        r.update(state="failed", error="That's too big for this PC's memory.")
    except ValueError as e:
        r.update(state="stopped" if _S["stop"] else "failed", error="" if _S["stop"] else str(e))
    except OSError as e:
        r.update(state="stopped" if _S["stop"] else "failed", error="" if _S["stop"] else filer._said(e) if getattr(e, "winerror", None) else "There isn't enough room on that drive." if e.errno == 28 else "Lanes couldn't read that file.")
    except Exception:
        r.update(state="failed", error="That file is damaged, or not a kind Lanes can read.")
    finally:
        if work:
            shutil.rmtree(work, ignore_errors=True)


# HEIC and raw photos, read by Windows and handed over as a PNG, the right way up and in normal colours
WIN_PS = r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapEncoder,Windows.Graphics,ContentType=WindowsRuntime]
$x=[System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1}
$m=($x|?{$_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0];$n=($x|?{$_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction'})[0]
function Await($o,$t){$k=$m.MakeGenericMethod($t).Invoke($null,@($o));$null=$k.Wait(-1);$k.Result}
$f=Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:LANES_FROM)) ([Windows.Storage.StorageFile])
$s=Await ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$d=Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder])
if ([decimal]$d.PixelWidth * [decimal]$d.PixelHeight -gt [decimal]$env:LANES_PIXEL_LIMIT) {
    $s.Dispose()
    'oversize'
    exit
}
$b=Await ($d.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,[Windows.Graphics.Imaging.BitmapAlphaMode]::Straight,[Windows.Graphics.Imaging.BitmapTransform]::new(),[Windows.Graphics.Imaging.ExifOrientationMode]::RespectExifOrientation,[Windows.Graphics.Imaging.ColorManagementMode]::ColorManageToSRgb)) ([Windows.Graphics.Imaging.SoftwareBitmap])
$g=Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:LANES_TO)) ([Windows.Storage.StorageFile])
$w=Await ($g.OpenAsync([Windows.Storage.FileAccessMode]::ReadWrite)) ([Windows.Storage.Streams.IRandomAccessStream])
$e=Await ([Windows.Graphics.Imaging.BitmapEncoder]::CreateAsync([Windows.Graphics.Imaging.BitmapEncoder]::PngEncoderId,$w)) ([Windows.Graphics.Imaging.BitmapEncoder])
$e.SetSoftwareBitmap($b);$null=$n.Invoke($null,@($e.FlushAsync())).Wait(-1);$w.Dispose();$s.Dispose();'ok'
"""


def _communicate(p, timeout):
    import worker
    _S["procs"].add(p)
    try:
        if _S["stop"]:
            worker.end(p)
            raise Stopped
        return p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        worker.end(p)
        return "", b""
    finally:
        _S["procs"].discard(p)


def _by_windows(src, to):
    import system_tools
    from PIL import Image
    limit = PIXELS if Image.MAX_IMAGE_PIXELS is None else min(PIXELS, 2 * Image.MAX_IMAGE_PIXELS)
    ps = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    to.touch()
    p = subprocess.Popen([str(ps), "-NoProfile", "-NonInteractive", "-Command", WIN_PS], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                         creationflags=NOWIN | GENTLE, env={**system_tools.ps_env(), "LANES_FROM": str(src), "LANES_TO": str(to),
                                                         "LANES_PIXEL_LIMIT": str(limit)})
    said = _communicate(p, 180)[0]
    if _S["stop"]:
        raise Stopped
    if (said or "").strip() == "oversize":
        raise ValueError("That picture is too big to open safely. Try a smaller copy.")
    if (said or "").strip() != "ok":
        raise ValueError("Windows on this PC can't read that kind of photo." + (" The free HEIF Image Extensions from the Microsoft Store add it." if src.suffix.lower() in (".heic", ".heif", ".hif") else ""))


def _picture(src, part, to, quality, side=0, clean=False, crop=None):
    from PIL import Image, ImageOps
    mid = None
    try:
        if src.suffix[1:].lower() in WINDOWS:
            mid = part.with_name(part.name + ".png")
            _by_windows(src, mid)
        with Image.open(mid or src) as im:
            if im.width * im.height > PIXELS:
                raise ValueError("That picture is too big for Lanes: over 400 million dots.")
            if crop and (getattr(im, "n_frames", 1) != 1 or im.format == "ICO" or to == "ICO"):
                raise ValueError("Exact crop needs a single still picture. Choose a longest-side limit instead.")
            moving = getattr(im, "n_frames", 1) > 1 and im.format in ("GIF", "WEBP", "PNG", "AVIF")
            if moving and to in ("WebP", "AVIF", "GIF"):
                if side and max(im.size)>side:
                    if im.n_frames > 300 or im.width*im.height*im.n_frames > 24_000_000:
                        raise ValueError("Animation too large to resize safely. Choose Full size.")
                    frames, delays = [], []
                    loop = im.info.get("loop")
                    for frame in range(im.n_frames):
                        im.seek(frame)
                        img = im.convert("RGBA")
                        img.thumbnail((side,side),Image.LANCZOS)
                        frames.append(img)
                        delays.append(im.info.get("duration",100))
                    opts = {} if loop is None else {"loop":loop}
                    if to == "GIF":
                        # Each frame is a complete composited canvas. Clear previous pixels
                        # before drawing transparent areas of the next canvas.
                        opts["disposal"] = 2
                    else:
                        opts["quality"] = WEBP[quality] if to == "WebP" else AVIF[quality]
                    frames[0].save(part,to.upper(),save_all=True,append_images=frames[1:],duration=delays,**opts)
                    return
                im.save(part, to.upper(), save_all=True, disposal=2) if to == "GIF" else im.save(part, to.upper(), save_all=True, quality=WEBP[quality] if to == "WebP" else AVIF[quality])
                return
            if not moving:
                im.seek(0)
            keep = {"icc_profile": im.info["icc_profile"]} if im.info.get("icc_profile") and im.mode in ("RGB", "RGBA", "L") else {}
            im = ImageOps.exif_transpose(im)
            exif = im.getexif()
            if im.mode == "CMYK" or im.mode in ("YCbCr", "LAB", "HSV"):
                im = _to_srgb(im)
                keep = {}
            elif im.mode.startswith("I") or im.mode == "F":  # 16-bit greys: brought down to 8, not cut off
                low, high = im.getextrema()
                top = 255 / 65535 if high > 255 else 1
                im = im.convert("F").point(lambda v: v * top + 0).convert("L")
            clear = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
            im = im.convert("RGBA" if clear else "L" if im.mode in ("1", "L") else "RGB")
            if clear and to in ("JPG", "PDF", "BMP"):  # these can't be see-through: white shows instead
                back = Image.new("RGB", im.size, "white")
                back.paste(im, mask=im.getchannel("A"))
                im = back
            if crop:
                if im.width < crop[0] or im.height < crop[1]:
                    raise ValueError("This picture is smaller than the crop. Choose a smaller size.")
                im = ImageOps.fit(im, crop, method=Image.LANCZOS)
            elif side and max(im.size) > side:
                im.thumbnail((side, side), Image.LANCZOS)
            if len(exif) and to != "PDF" and not clean:
                keep["exif"] = exif.tobytes()
            if to == "JPG":
                im.save(part, "JPEG", quality=JPEG[quality], subsampling=0 if quality == "high" else 2, optimize=True, **keep)
            elif to == "PNG":
                im.save(part, "PNG", **keep)
            elif to == "WebP":
                if max(im.size) > 16383:
                    raise ValueError("WebP can't hold a picture over 16,383 dots wide or tall. Pick another kind.")
                im.save(part, "WEBP", quality=WEBP[quality], method=4, **keep)
            elif to == "AVIF":
                im.save(part, "AVIF", quality=AVIF[quality], **keep)
            elif to == "ICO":
                # Fit first. Padding a very narrow source at its original height
                # would allocate a square far larger than the decoded image.
                side = min(256, side or 256)
                ratio = side / max(im.size)
                im = im.convert("RGBA").resize(tuple(max(1, round(n * ratio)) for n in im.size), Image.LANCZOS)
                square = Image.new("RGBA", (side, side))
                square.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
                square.save(part, "ICO", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256) if s <= side])
            elif to == "TIFF":
                im.save(part, "TIFF", compression="tiff_lzw", **{k: v for k, v in keep.items() if k == "icc_profile"})
            elif to in ("GIF", "BMP"):
                im.save(part, to)
            else:
                im.save(part, "PDF", resolution=150, quality=JPEG[quality])
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise ValueError("That picture is too big to open safely. Try a smaller copy.") from error
    finally:
        if mid and mid.exists():
            mid.unlink()


def _to_srgb(im):
    import io
    from PIL import ImageCms
    icc = im.info.get("icc_profile")
    if icc:
        try:
            return ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile("sRGB"), outputMode="RGB")
        except (ImageCms.PyCMSError, OSError, ValueError):
            pass
    return im.convert("RGB")


def _about(tool, src):
    """{"secs", "v", "a", "cover", "hdr", "pix"} from what ffmpeg says about a file."""
    p = subprocess.Popen([tool, "-hide_banner", "-nostdin", "-protocol_whitelist", "file,pipe", "-i", str(src)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=NOWIN)
    t = _communicate(p, 60)[1].decode("utf-8", "replace")
    if _S["stop"]:
        raise Stopped
    d = re.search(r"Duration: (\d+):(\d+):([\d.]+)", t)
    vs = re.findall(r"Stream #.*?Video: (.*)", t)
    film = [v for v in vs if "attached pic" not in v]
    a = re.search(r"Stream #.*?Audio: (\w+)", t)
    return {"secs": int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3]) if d else 0, "v": film[0].split()[0].strip(",") if film else "", "a": a[1] if a else "", "cover": any("attached pic" in v for v in vs),
            "hdr": bool(film) and ("smpte2084" in film[0] or "arib-std-b67" in film[0]), "pix": "yuv420p" if film and re.search(r"\byuvj?420p\b", film[0]) else ""}


def ways(i, to, q, sound_file, side=0):
    """ffmpeg's arguments for a job, best first; the next is tried when one fails."""
    a = {"MP3": ["-c:a", "libmp3lame", "-b:a", f"{min(320, KBPS[q] + (64 if q == 'high' else 0))}k"], "M4A": ["-c:a", "aac", "-b:a", f"{KBPS[q]}k"], "WAV": ["-c:a", "pcm_s16le"], "FLAC": ["-c:a", "flac"],
         "Opus": ["-c:a", "libopus", "-b:a", f"{KBPS[q] * 5 // 8}k"],
         "OGG": ["-c:a", "libvorbis", "-q:a", {"high": "7", "medium": "5", "small": "2"}[q]], "AAC": ["-c:a", "aac", "-b:a", f"{KBPS[q]}k"], "AIFF": ["-c:a", "pcm_s16be"], "WMA": ["-c:a", "wmav2", "-b:a", f"{min(192, KBPS[q])}k"]}
    if to in a:
        one = ["-map", "0:a:0", "-vn", "-map_metadata", "0", *(["-id3v2_version", "3"] if to == "MP3" else []), *a[to]]
        out = [one]
        if sound_file and i["cover"] and to in ("MP3", "M4A", "FLAC"):  # the cover goes along
            out.insert(0, ["-map", "0:a:0", "-map", "0:v:0", "-c:v", "copy", "-disposition:v:0", "attached_pic", *one[3:]])
        if to == "M4A" and i["a"] == "aac" and q == "high":
            out.insert(0, ["-map", "0:a:0", "-vn", "-map_metadata", "0", "-c:a", "copy"])
        return out
    look = recorder._colours(i["hdr"])
    even = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
    if side:
        even = f"scale='if(gte(iw,ih),min({side},iw),-2)':'if(gte(iw,ih),-2,min({side},ih))'," + even
    if to == "GIF":
        fps, width = {"high": (15, 720), "medium": (12, 480), "small": (10, 320)}[q]
        scale = f"scale='min({width},iw)':-2:flags=lanczos"
        if side:
            scale = f"scale='min({min(width,side)},iw)':'min({side},ih)':force_original_aspect_ratio=decrease:flags=lanczos"
        return [["-an", "-filter_complex", ",".join([*look, f"fps={fps}", scale, "split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4"])]]
    streams = ["-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "0", "-vf", ",".join([*look, even]), "-pix_fmt", "yuv420p"]
    if to == "WebM":
        return [[*streams, "-c:v", "libvpx-vp9", "-crf", str(VP9[q]), "-b:v", "0", "-row-mt", "1", "-deadline", "good", "-cpu-used", "4", "-c:a", "libopus", "-b:a", f"{KBPS[q] * 5 // 8}k"]]
    if to == "AVI":
        return [[*streams, "-c:v", "mpeg4", "-q:v", {"high": "2", "medium": "4", "small": "8"}[q], "-c:a", "libmp3lame", "-b:a", f"{KBPS[q]}k"]]
    if to == "WMV":
        return [[*streams, "-c:v", "wmv2", "-q:v", {"high": "2", "medium": "4", "small": "8"}[q], "-c:a", "wmav2", "-b:a", f"{min(192, KBPS[q])}k"]]
    if to == "MKV" and q == "high" and not side:  # it holds nearly anything, so the film goes across as it is
        return [["-map", "0:v:0", "-map", "0:a?", "-map_metadata", "0", "-c", "copy"], *ways(i, "MP4", q, sound_file, side)]
    sound = ["-c:a", "copy"] if i["a"] == "aac" and q == "high" else ["-c:a", "aac", "-b:a", f"{KBPS[q]}k"]
    out = [[*streams, "-c:v", "libx264", "-preset", "medium", "-crf", str(CRF[q]), *sound, "-movflags", "+faststart"],
           [*streams, "-c:v", "h264_mf", "-rate_control", "quality", "-quality", {"high": "85", "medium": "70", "small": "50"}[q], *sound, "-movflags", "+faststart"]]
    if q == "high" and i["v"] == "h264" and i["pix"] and not side:  # it only needs another wrapper: quick, and not one dot changes
        out.insert(0, ["-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "0", "-c:v", "copy", *sound, "-movflags", "+faststart"])
    return out


def _film(tool, src, part, r, q, side=0, clean=False):
    i = _about(tool, src)
    if _S["stop"]:
        raise Stopped
    sound = r["to"] in OUT["audio"]
    if not (i["a"] if sound else i["v"]):
        raise ValueError("There is no sound in that file." if sound and i["v"] else "That file is damaged, or not a kind Lanes can read.")
    said = ""
    for args in ways(i, r["to"], q, r["kind"] == "audio", side):
        if clean:
            args = [("-1" if a == "0" and args[n - 1] == "-map_metadata" else a) for n, a in enumerate(args)]
        r["pct"] = 0
        p = subprocess.Popen([tool, "-v", "error", "-nostdin", "-y", "-protocol_whitelist", "file,pipe", "-i", str(src), *args, "-progress", "pipe:1", "-stats_period", "0.5", str(part)],
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NOWIN | GENTLE)
        _S["procs"].add(p)
        errs = bytearray()
        def drain(pipe=p.stderr, tail=errs):
            while block := pipe.read(65536):
                tail.extend(block)
                del tail[:-3000]
        t = threading.Thread(target=drain, daemon=True)
        try:
            t.start()
            if _S["stop"]:
                p.kill()
            for line in p.stdout:
                m = re.match(rb"out_time_us=(\d+)", line)
                if m and i["secs"]:
                    r["pct"] = min(99, int(int(m[1]) / i["secs"] / 10000))
                if _S["stop"]:
                    p.kill()
            try:
                p.wait(5)  # no more progress output
            except subprocess.TimeoutExpired:
                import worker
                worker.end(p)
            t.join(5)
        finally:
            _S["procs"].discard(p)
        if _S["stop"]:
            raise Stopped
        if p.returncode == 0:
            return
        said = errs.decode("utf-8", "replace")
        if "No space left" in said:
            raise ValueError("There isn't enough room on that drive.")
    raise ValueError("ffmpeg couldn't convert that file, and nothing was saved.")
