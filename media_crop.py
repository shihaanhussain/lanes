"""Bounded local frame selection and crop export for a single Convert row."""
import base64
import ctypes as ct
from ctypes import wintypes as wt
from contextlib import contextmanager, ExitStack
import json
import msvcrt
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import threading
import time

# Explicit demuxers only. Never auto-detect playlists or network protocols.
_FORMAT = dict(mp4="mov", mov="mov", m4v="mov", mkv="matroska", webm="matroska",
               avi="avi", wmv="asf", mpeg="mpeg", mpg="mpeg", vob="mpeg", ogv="ogg",
               ts="mpegts", m2ts="mpegts", mts="mpegts", flv="flv", gif="gif")
_FORMAT["3gp"] = "mov"
_PREVIEW = threading.Lock()
_STALE = "That file changed. Open Crop again."


def _change_time(f):
    # FileBasicInfo includes the Windows change time, distinct from the
    # last-write timestamp restored by many file sync and editing tools.
    class Basic(ct.Structure):
        _fields_ = [("creation", ct.c_longlong), ("access", ct.c_longlong),
                    ("write", ct.c_longlong), ("change", ct.c_longlong),
                    ("attributes", wt.DWORD)]

    read = ct.WinDLL("kernel32").GetFileInformationByHandleEx
    read.argtypes = [wt.HANDLE, ct.c_int, ct.c_void_p, wt.DWORD]
    read.restype = wt.BOOL
    info = Basic()
    if not read(msvcrt.get_osfhandle(f.fileno()), 0, ct.byref(info), ct.sizeof(info)) or not info.change:
        raise ValueError("This drive does not provide change tracking. Choose a local NTFS file.")
    return info.change


@contextmanager
def _local(path):
    import file_power as fp
    with ExitStack() as stack:
        src = fp._checked_path(path, stack, extended=True)
        before = os.lstat(fp.filer._long(src))
        bad = fp._UNSUPPORTED_ATTRIBUTES | stat.FILE_ATTRIBUTE_OFFLINE | 0x40000 | 0x400000
        if not stat.S_ISREG(before.st_mode) or before.st_file_attributes & bad:
            raise ValueError("Choose a local file without links or cloud placeholders.")
        with fp._file_stream(src, fp._READ, 1, fp._OPEN_EXISTING, "rb") as f:
            info = os.fstat(f.fileno())
            if (info.st_nlink != 1 or not info.st_size or fp._stamp(info) != fp._stamp(before)
                    or fp._attributes(msvcrt.get_osfhandle(f.fileno())) & bad):
                raise ValueError("Choose a readable local media file.")
            yield src, fp._stamp(info) + [_change_time(f)], f


_HDR = "HDR cropping is unavailable. Use an SDR copy."
_TRANSFER = re.compile(rb"^\[Parsed_showinfo_\d+ @ [^]]+\]\s+color_range:.*?\bcolor_trc:(\S+)", re.M)
_FRAME = re.compile(rb"^\[Parsed_showinfo_\d+ @ [^]]+\]\s+n:\s*\d+\b")
_UNVERIFIED = "Could not verify the colour of every frame. Use an SDR copy."


_PIXELS = "Choose a video with square pixels."
_ASPECT_ERROR = "Could not verify every frame's pixel shape. Choose a square-pixel video."


def _companion(tool):
    """Use only the probe installed alongside the resolved FFmpeg binary."""
    try:
        binary = Path(tool).resolve(strict=True)
        probe = binary.with_name("ffprobe.exe")
        if (binary.name.lower() == "ffmpeg.exe" and binary.is_file()
                and probe.is_file() and probe.resolve(strict=True) == probe):
            return str(probe)
    except (OSError, RuntimeError, ValueError):
        pass
    raise ValueError("Cropping this format needs ffprobe.exe beside ffmpeg.exe.")


_ORIENTATION_ERROR = "Could not verify the video orientation. Use an unscaled, right-angle video."


def _check_orientation(pipe):
    """Require a signed axis permutation, not just a rounded rotation angle."""
    data = pipe.read(65537)
    if len(data) > 65536:
        raise ValueError(_ORIENTATION_ERROR)
    try:
        info = json.loads(data)
        stream, = info["streams"]
        if type(stream["index"]) is not int or stream["index"] < 0:
            raise ValueError
        entries = stream.get("side_data_list", [])
        if not isinstance(entries, list):
            raise ValueError
        seen = False
        for entry in entries:
            if entry["side_data_type"] != "Display Matrix":
                if "displaymatrix" in entry or "rotation" in entry:
                    raise ValueError
                continue
            if seen:
                raise ValueError
            seen = True
            rows = entry["displaymatrix"].strip().splitlines()
            if len(rows) != 3:
                raise ValueError
            values = []
            for i,line in enumerate(rows):
                match = re.fullmatch(rf"{i:08d}:\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s*", line)
                if not match:
                    raise ValueError
                values.extend(map(int,match.groups()))
            a,b,u,c,d,v,x,y,w = values
            # MOV uses signed 16.16 except for the perspective column
            # (2.30). Camera tracks often offset a rotated image by a
            # whole frame. Translation alone does not alter its local axes.
            if (u or v or w != 1 << 30 or x % 65536 or y % 65536 or
                    sorted(map(abs,(a,b))) != [0,65536] or
                    sorted(map(abs,(c,d))) != [0,65536] or a*c+b*d != 0):
                raise ValueError
    except (TypeError, KeyError, ValueError, AttributeError, RecursionError):
        raise ValueError(_ORIENTATION_ERROR) from None


def _check_aspects(pipe):
    """Bounded companion probe output, including its independently reported count."""
    seen = 0
    complete = False
    while line := pipe.readline(128):
        if len(line) == 128:
            raise ValueError(_ASPECT_ERROR)
        line = line.rstrip(b"\r\n")
        if line == b"displaymatrix=":
            raise ValueError(_ORIENTATION_ERROR)
        if complete:
            raise ValueError(_ASPECT_ERROR)
        if match := re.fullmatch(rb"nb_read_frames=(\d+)", line):
            if not seen or seen != int(match[1]):
                raise ValueError(_ASPECT_ERROR)
            complete = True
            continue
        match = re.fullmatch(rb"sample_aspect_ratio=(\d+):([1-9]\d*)", line)
        if not match:
            raise ValueError(_ASPECT_ERROR)
        if int(match[1]) != int(match[2]):
            raise ValueError(_PIXELS)
        seen += 1
    if not complete:
        raise ValueError(_ASPECT_ERROR)


def _check_frame_matrices(pipe):
    """Compare each decoded matrix, including its absence, to the final track record."""
    seen = 0
    complete = False
    previous = current = None
    while line := pipe.readline(128):
        line = line.rstrip(b"\r\n")
        if line == b"displaymatrix=":
            if not seen or current is not None:
                raise ValueError(_ORIENTATION_ERROR)
            rows = []
            for i in range(3):
                row = pipe.readline(128)
                if not re.fullmatch(rb"0000000%d: +(-?\d+) +(-?\d+) +(-?\d+)\r?\n" % i, row):
                    raise ValueError(_ORIENTATION_ERROR)
                rows.append(row)
            if pipe.readline(128) not in (b"\n", b"\r\n"):
                raise ValueError(_ORIENTATION_ERROR)
            current = rows
            continue
        if complete or (seen > 1 and current != previous):
            raise ValueError(_ORIENTATION_ERROR)
        previous, current = current, None
        if line == b"media_type=video":
            seen += 1
        elif match := re.fullmatch(rb"nb_read_frames=(\d+)", line):
            if not seen or seen != int(match[1]):
                raise ValueError(_ORIENTATION_ERROR)
            complete = True
        else:
            raise ValueError(_ORIENTATION_ERROR)
    if not complete or current != previous:
        raise ValueError(_ORIENTATION_ERROR)


def _check_transfers(pipe):
    """Inspect the selected video stream without retaining a per-frame log."""
    saw_frame = pending = False
    while line := pipe.readline(65537):
        if len(line) > 65536:
            raise ValueError(_UNVERIFIED)
        if not line.startswith(b"[Parsed_showinfo_"):
            continue
        if _FRAME.match(line):
            if pending:
                raise ValueError(_UNVERIFIED)
            sar = re.search(rb"\bsar:(\d+)/([1-9]\d*)\b", line)
            if not sar:
                raise ValueError(_ASPECT_ERROR)
            if int(sar[1]) and int(sar[1]) != int(sar[2]):
                raise ValueError(_PIXELS)
            saw_frame = pending = True
        elif match := _TRANSFER.match(line):
            if match[1] in (b"smpte2084", b"arib-std-b67"):
                raise ValueError(_HDR)
            if not pending:
                raise ValueError(_UNVERIFIED)
            pending = False
    if not saw_frame or pending:
        raise ValueError(_UNVERIFIED)


def _execute(tool, src, args, *, seek=0, output=None, row=None, duration=0, checked=False):
    fmt = _FORMAT.get(src.suffix.lower()[1:])
    if not fmt:
        raise ValueError("That file type cannot be cropped.")
    deadline = time.monotonic() + (3600 if output else 12)
    if fmt in ("mov", "matroska") and (output or not checked):
        # Probe the same non-cover video track under the same file lock.
        # Subsequent scrubs reuse the ticket only after validating its stamp.
        check = [_companion(tool), "-v", "error", "-max_alloc", "134217728", "-threads", "2",
                 "-max_pixels", "16777216", "-protocol_whitelist", "file", "-f", fmt,
                 "-select_streams", "V:0", "-show_entries",
                 "stream=index:stream_side_data=side_data_type,displaymatrix,rotation",
                 "-of", "json", "-i", str(src)]
        _run(check, fmt, output, row, duration, deadline, orientation=True)
    if output and fmt != "gif":
        # Autorotation can consume a changing display matrix before showinfo.
        # Check decoded frames, including same-size flips and half-turns.
        # TS also needs original pixel aspects and has no track matrix.
        ts = fmt == "mpegts"
        fields = "sample_aspect_ratio" if ts else "media_type"
        entries = f"frame={fields}:frame_side_data=displaymatrix:stream=nb_read_frames"
        if not ts:
            entries += ":stream_side_data=displaymatrix"
        check = [_companion(tool), "-v", "error", "-max_alloc", "134217728", "-threads", "2",
                 "-max_pixels", "16777216", "-skip_idct", "all", "-skip_loop_filter", "all",
                 "-protocol_whitelist", "file", "-f", fmt, "-select_streams", "V:0",
                 "-count_frames", "-show_entries", entries,
                 "-of", "default=noprint_wrappers=1", "-i", str(src)]
        _run(check, fmt, output, row, duration, deadline, aspect=ts, matrices=not ts)
    cmd = [tool, "-nostdin", "-hide_banner", "-n", "-xerror", "-max_alloc", "134217728",
           "-filter_threads", "1", "-threads", "2", "-max_pixels", "16777216",
           "-protocol_whitelist", "file", "-f", fmt]
    if seek and fmt != "gif":
        cmd += ["-ss", f"{seek/1000:.3f}"]
    if fmt == "gif":
        cmd += ["-min_delay", "0"]
    cmd += ["-i", str(src)]
    cmd += ["-map", "0:V:0", "-sn", "-dn", "-threads", "2", *args]
    if output:
        cmd += ["-progress", "pipe:1", str(output)]
    return _run(cmd, fmt, output, row, duration, deadline)


def _run(cmd, fmt, output, row, duration, deadline, *, aspect=False, orientation=False, matrices=False):
    import convert
    from speech_dictation import _guard_worker
    if output and convert._S["stop"]:
        raise convert.Stopped()
    if time.monotonic() > deadline:
        raise ValueError("This media took too long to process.")
    p = subprocess.Popen(cmd, creationflags=convert.NOWIN | convert.GENTLE, stdin=subprocess.DEVNULL,
                         env={k:v for k,v in os.environ.items() if k.upper() != "FFREPORT"},
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    convert._S["procs"].add(p)
    out, err = bytearray(), bytearray()

    audit_errors = []
    probing = aspect or orientation or matrices
    failure = _ASPECT_ERROR if aspect else _ORIENTATION_ERROR if probing else _UNVERIFIED

    def read(pipe, buf, maximum):
        with pipe:
            audit = None
            if orientation and buf is out:
                audit = _check_orientation
            elif aspect and buf is out:
                audit = _check_aspects
            elif matrices and buf is out:
                audit = _check_frame_matrices
            elif not probing and output and fmt != "gif" and buf is err:
                audit = _check_transfers
            if audit:
                try:
                    audit(pipe)
                except Exception as exc:
                    audit_errors.append(str(exc) if isinstance(exc, ValueError) else failure)
                    if p.poll() is None:
                        p.kill()
                return
            while chunk := pipe.read1(65536):
                buf.extend(chunk)
                if output and buf is out:
                    while b"\n" in buf:
                        line, _, rest = buf.partition(b"\n")
                        buf[:] = rest
                        if duration and (m := re.fullmatch(rb"out_time_us=(\d{1,18})", line.strip())):
                            row["pct"] = min(99, int(m[1]) // (10 * duration))
                if len(buf) > maximum:
                    p.kill()
                    return

    readers = [threading.Thread(target=read, args=a, daemon=True)
               for a in ((p.stdout, out, 3 << 20), (p.stderr, err, 1 << 20))]
    release = None
    try:
        # Tie the helper to Lanes even if the app exits during a long export.
        release = _guard_worker(p)
        for reader in readers:
            reader.start()
        while p.poll() is None:
            if output and convert._S["stop"]:
                raise convert.Stopped()
            if output and shutil.disk_usage(output.parent).free < (512 << 20):
                raise ValueError("Free more drive space before cropping.")
            try:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ValueError("This media took too long to process.")
                p.wait(min(.2, remaining))
            except subprocess.TimeoutExpired:
                pass
    finally:
        try:
            if p.poll() is None:
                p.kill()
                p.wait(5)
            for reader in readers:
                if reader.ident:
                    reader.join(2)
        finally:
            convert._S["procs"].discard(p)
            if release:
                release()
            else:
                p.stdout.close()
                p.stderr.close()
    if output and convert._S["stop"]:
        raise convert.Stopped()
    if time.monotonic() > deadline:
        raise ValueError("This media took too long to process.")
    if audit_errors:
        raise ValueError(audit_errors[0])
    if probing and (p.returncode or err or any(t.is_alive() for t in readers)):
        raise ValueError(failure)
    if p.returncode or any(t.is_alive() for t in readers):
        raise ValueError("Could not process this frame. Try an earlier point or another local file.")
    return bytes(out), err.decode("utf8", "replace")


def preview(i, ms=0, tag=""):
    import convert
    if type(ms) is not int or not 0 <= ms <= 86400000 or type(i) is not int:
        return {"error": "Invalid frame."}
    if not _PREVIEW.acquire(False):
        return {"error": "A preview is still loading."}
    try:
        with convert._LOCK:
            row = convert._row(i)
            if (not row or row["ext"] not in _FORMAT or row["state"] == "done" or
                    convert._S["running"] or convert.busy[0]()):
                return {"error": "Pause your game or finish converting before opening Crop."}
            prior = row.get("_preview")
            if (tag or ms) and (not prior or prior["tag"] != tag):
                return {"error": _STALE}
        tool = convert.recorder.ffmpeg()
        if not tool:
            return {"error": "Crop needs ffmpeg. Get it from Convert first."}
        with _local(row["path"]) as (src, stamp, _):
            if tag and prior["stamp"] != stamp:
                return {"error": _STALE}
            args = ["-an", "-frames:v", "1", "-vf",
                    "scale='min(960,iw)':'min(540,ih)':force_original_aspect_ratio=decrease",
                    "-c:v", "mjpeg", "-q:v", "3", "-f", "image2pipe", "pipe:1"]
            # showinfo emits the decoded, autorotated dimensions. During GIF seeking
            # the filter must run after trimming to avoid a log entry for each frame.
            if ms and src.suffix.lower() == ".gif":
                args[4] = f"fps=100:round=up,trim=start_pts={ms//10},showinfo," + args[4]
                seek = 0
            elif ms and _FORMAT[row["ext"]] in ("mpegts", "ogg"):
                # TS seeks can skip a keyframe and sparse Theora may omit
                # duplicate frames. Decode up to ten seconds of preroll,
                # then trim by presentation time before logging any frames.
                # Refuse large gaps instead of previewing an unrelated scene.
                lead = min(ms, 10000)
                seek = ms - lead
                args[4] = f"trim=start={lead/1000:.3f}:end={(lead+250)/1000:.3f},showinfo," + args[4]
                if row["ext"] == "ogv":
                    # Restore held pictures at the declared cadence before
                    # trimming. Cap work on malformed frame-rate metadata.
                    # Use a microsecond time base so trim keeps its 250 ms
                    # interval even when a single frame lasts a whole second.
                    args[4] = "fps='clip(source_fps,1,240)':round=up,settb=AVTB," + args[4]
            else:
                args[4] = "showinfo," + args[4]
                seek = ms
            data, logs = _execute(tool, src, args, seek=seek, checked=bool(tag))
            frame = re.search(r"(?m)^\[Parsed_showinfo_\d+ @ [^]]+\]\s+n:\s*0 .*?sar:(\d+)/(\d+) s:(\d+)x(\d+)", logs)
            if not frame or not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
                raise ValueError("That frame is unavailable. Try an earlier point.")
            sar, base, w, h = map(int, frame.groups())
            if sar and sar != base:
                raise ValueError(_PIXELS)
            # Demuxer diagnostics include unselected streams and user metadata.
            # Only showinfo describes frames decoded by our 0:V:0 mapping.
            transfers = _TRANSFER.findall(logs.encode("utf8"))
            if any(t in (b"smpte2084", b"arib-std-b67") for t in transfers):
                with convert._LOCK:
                    if row.get("_preview") is prior:
                        row.pop("_preview", None)
                raise ValueError(_HDR)
            if not transfers:
                raise ValueError(_UNVERIFIED)
            if min(w,h) < 16 or max(w,h) > 8192 or w*h > 16_000_000 or max(w,h) > 10*min(w,h):
                raise ValueError("Use dimensions from 16 to 8192 px, up to 16 megapixels and 10:1.")
            d = re.search(r"Duration: (\d+):(\d+):([\d.]+)", logs)
            duration = int((int(d[1])*3600+int(d[2])*60+float(d[3]))*1000) if d else 0
            if tag and prior["size"] != (w,h):
                raise ValueError("The frame size changed. Use a fixed-size source.")
            ticket = dict(tag=tag or secrets.token_hex(16), stamp=stamp, size=(w,h), duration=duration)
        with convert._LOCK:
            if convert._row(i) is not row or convert._S["running"] or row.get("_preview") is not prior:
                return {"error": _STALE}
            row["_preview"] = ticket
        return dict(tag=ticket["tag"], width=w, height=h, duration=min(duration,86400000),
                    image="data:image/jpeg;base64,"+base64.b64encode(data).decode("ascii"))
    except ValueError as e:
        return {"error": str(e)}
    except Exception:
        return {"error": "Choose a readable, supported local file."}
    finally:
        _PREVIEW.release()


def prepare(row, tag, box):
    p = row.get("_preview")
    if not p or not tag or p["tag"] != tag:
        raise ValueError(_STALE)
    if type(box) is not list or len(box) != 4 or not all(type(n) is int and n >= 0 and n%2 == 0 for n in box):
        raise ValueError("Use nonnegative, even pixel values.")
    x,y,w,h = box
    if min(w,h) < 16 or x+w > p["size"][0] or y+h > p["size"][1]:
        raise ValueError("Keep the crop inside the source frame, at least 16 px on each side.")
    return dict(stamp=p["stamp"], size=p["size"], box=tuple(box), duration=p["duration"])


def export(tool, path, part, row, quality):
    import convert
    plan = row["_media"]
    x,y,w,h = plan["box"]
    with _local(path) as (src, stamp, f):
        if stamp != plan["stamp"]:
            raise ValueError(_STALE)
        if shutil.disk_usage(part.parent).free < (512 << 20):
            raise ValueError("Free more drive space before cropping.")
        # FFmpeg normally clamps x/y after a midstream resolution change.
        # An invalid width rejects that segment before publishing a wrong crop.
        width, height = plan["size"]
        checked = f"'if(eq(iw,{width})*eq(ih,{height}),{w},0)'"
        args = ["-loglevel","error","-map_metadata","-1","-map_chapters","-1","-vf",f"crop={checked}:{h}:{x}:{y}:exact=1"]
        if src.suffix.lower() == ".gif":
            # A palette per frame avoids buffering an entire animation in RAM.
            args[-1] += ",split[a][b];[a]palettegen=stats_mode=single[p];[b][p]paletteuse=new=1"
            match = re.search(rb"\x21\xff\x0b(?:NETSCAPE2\.0|ANIMEXTS1\.0)\x03\x01(..)\x00", f.read(65536), re.S)
            loop = int.from_bytes(match[1], "little") if match else -1
            args += ["-an","-fps_mode","passthrough","-enc_time_base:v","1:100","-loop",str(loop)]
        else:
            # Re-check throughout the export. A later segment can carry a
            # different transfer characteristic without a resolution change.
            args[1] = "repeat+info"
            args[-1] = "showinfo=checksum=0," + args[-1]
            args += ["-nostats", "-map","0:a:0?","-pix_fmt","yuv420p","-c:v","libx264","-crf",str(convert.CRF[quality]),
                     "-c:a","aac","-b:a",str(convert.KBPS[quality])+"k","-movflags","+faststart"]
        _execute(tool,src,args,output=part,row=row,duration=plan["duration"])
