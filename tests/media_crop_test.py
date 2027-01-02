"""Isolated generated video/GIF tests. No camera, device, download or user source."""
from pathlib import Path
import base64
import io
import os
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
from types import SimpleNamespace
from PIL import Image, ImageDraw


def make_examples(folder, tool):
    animation = folder / "synthetic & moving.gif"
    movie = folder / "synthetic video.mp4"
    frames = []
    for color in ("red", "lime", "blue"):
        im = Image.new("RGB",(360,240),"white")
        ImageDraw.Draw(im).rectangle((160, 0, 359, 239), fill=color)
        frames.append(im)
    frames[0].save(animation, save_all=True, append_images=frames[1:], duration=[300,400,500], loop=2)
    subprocess.run([tool, "-nostdin","-v","error","-n","-f","gif","-i",str(animation),
                    "-f","lavfi","-i","anullsrc=channel_layout=mono:sample_rate=44100",
                    "-t","1.2","-pix_fmt","yuv420p","-c:v","libx264","-c:a","aac",str(movie)],
                   timeout=15,check=True,creationflags=subprocess.CREATE_NO_WINDOW)
    return animation, movie


def wait():
    deadline = time.monotonic()+30
    while convert.state()["running"]:
        assert time.monotonic()<deadline
        time.sleep(.03)


def display_cases(folder, tool):
    """Read actual decoded pixels so rotation cannot silently target the wrong corner."""
    original = folder / "quadrants.png"
    quadrants = Image.new("RGB", (240, 160), "red")
    draw = ImageDraw.Draw(quadrants)
    draw.rectangle((120, 0, 239, 79), fill="lime")
    draw.rectangle((0, 80, 119, 159), fill="blue")
    draw.rectangle((120, 80, 239, 159), fill="yellow")
    quadrants.save(original)

    def ff(*args):
        return subprocess.run([tool, "-nostdin", "-v", "error", "-n", *args],
                              creationflags=subprocess.CREATE_NO_WINDOW, check=True,
                              capture_output=True, timeout=15).stdout

    def movie(name, codec, *options):
        target = folder / name
        ff("-loop", "1", "-framerate", "5", "-i", original, "-t", "1",
           "-pix_fmt", "yuv420p", "-threads", "1", "-c:v", codec, *options, target)
        return target

    def preview(path):
        convert.remove()
        assert not convert.add([path])
        ident = convert.state()["rows"][0]["id"]
        return ident, media_crop.preview(ident)

    def verify(path, angle, flip=None):
        before = path.read_bytes()
        ident, frame = preview(path)
        assert "error" not in frame, (path.name, frame.get("error"))
        expected = quadrants.rotate(angle, expand=True)
        if flip is not None:
            expected = expected.transpose(flip)
        assert (frame["width"], frame["height"]) == expected.size
        later = media_crop.preview(ident, 400, frame["tag"])
        assert "error" not in later, (path.name, later.get("error"))
        for sample in (frame, later):
            with Image.open(io.BytesIO(base64.b64decode(sample["image"].split(",")[1]))) as im:
                assert im.size == expected.size
                for xy in ((30, 24), (im.width-30, im.height-24)):
                    assert max(abs(x-y) for x,y in zip(im.getpixel(xy), expected.getpixel(xy))) <= 10
        # Non-square selection and asymmetric offset distinguish rotated pixels
        # from the encoded raster and expose any display matrix applied twice.
        assert not convert.start(media=(ident, frame["tag"], [10, 10, 64, 48]))
        wait()
        assert convert._row(ident)["state"] == "done", convert._row(ident)["error"]
        out = Path(convert.result(ident))
        assert out != path and path.read_bytes() == before
        assert convert._about(tool, out)["v"] == "h264"
        data = ff("-i", out, "-frames:v", "1", "-c:v", "png", "-f", "image2pipe", "pipe:1")
        with Image.open(io.BytesIO(data)) as im:
            assert im.size == (64, 48)
            assert max(abs(x-y) for x,y in zip(im.getpixel((30,15)), expected.getpixel((40,25)))) <= 10

    base = movie("ordinary.mp4", "libx264", "-vf", "setsar=1")
    # A later H.264 orientation SEI changes the selected corner without
    # changing frame size or adding any track display matrix.
    turned = folder / "turned.mp4"
    ff("-i", base, "-c", "copy", "-bsf:v", "h264_metadata=display_orientation=insert:rotate=180", turned)
    manifest = folder / "turn.txt"
    manifest.write_text("file 'ordinary.mp4'\nfile 'turned.mp4'\n", encoding="ascii")
    for ext in ("mp4", "ts"):
        changed = folder / ("midstream-turn." + ext)
        ff("-f", "concat", "-i", manifest, "-c", "copy", changed)
        before = changed.read_bytes()
        ident, intro = preview(changed)
        assert "tag" in intro, intro.get("error")
        assert not convert.start(media=(ident, intro["tag"], [10, 10, 64, 48]))
        wait()
        assert not convert.result(ident) and "orientation" in convert._row(ident)["error"], convert._row(ident)["error"]
        assert changed.read_bytes() == before and not list(folder.glob(".lanes-part-*"))
    record = b"media_type=video\n"
    turn = (b"displaymatrix=\n00000000: -65536 0 0\n00000001: 0 -65536 0\n"
            b"00000002: 0 0 1073741824\n\n")
    count = b"nb_read_frames=2\n"
    media_crop._check_frame_matrices(io.BytesIO((record + turn)*2 + count + turn))
    for bad in (b"", record + count, record*2, record*2 + count + turn,
                (record + turn)*2 + count, record + turn + record + count,
                record + turn*2 + record + turn + count + turn, record + turn[:-4]):
        try:
            media_crop._check_frame_matrices(io.BytesIO(bad))
        except ValueError as exc:
            assert "orientation" in str(exc)
        else:
            raise AssertionError("Unsafe frame matrix records accepted")
    print("PASS late 180 degree frame rotation rejected in MP4 and TS")
    for angle, ext in ((90, "mp4"), (180, "mp4"), (270, "mov")):
        path = folder / f"portrait-{angle}.{ext}"
        ff("-display_rotation:v:0", str(angle), "-i", base, "-map", "0", "-c", "copy", path)
        verify(path, angle)
    # Display matrices can also encode reflections after the rotation.
    for flag, flip in (("hflip", Image.Transpose.FLIP_LEFT_RIGHT), ("vflip", Image.Transpose.FLIP_TOP_BOTTOM)):
        path = folder / f"reflected-{flag}.mov"
        ff("-display_rotation:v:0", "90", "-display_"+flag+":v:0", "-i", base, "-map", "0", "-c", "copy", path)
        verify(path, 90, flip)
    print("PASS reflected and rotated MOV preview and crop pixels")

    # Oblique display matrices currently clip corners in FFmpeg's autorotate
    # filter. A ticket created for earlier code must not bypass the export check.
    angled = folder / "angled.mov"
    ff("-display_rotation:v:0", "45", "-i", base, "-c", "copy", angled)
    original_bytes = angled.read_bytes()
    ident, rejected = preview(angled)
    assert "orientation" in rejected.get("error",""), "Oblique rotation accepted"
    # Distorted matrix with a plausible rotation angle. Patch only the
    # generated track-header coefficients, preserving the MP4 byte lengths.
    import struct
    start = original_bytes.index(b"tkhd") + 44
    matrix = original_bytes[start:start+36]
    assert original_bytes[start-40] == 0 and original_bytes.count(matrix)==1
    skewed = folder/"shear.mov"
    skewed.write_bytes(original_bytes.replace(matrix,struct.pack(">9i",65536,0,0,1234,65536,0,0,0,1<<30)))
    assert "orientation" in preview(skewed)[1].get("error","")
    with patch.object(media_crop, "_check_orientation", return_value=None):
        ident, ticket = preview(angled)
    assert "tag" in ticket
    assert not convert.start(media=(ident,ticket["tag"],[0,0,64,48]))
    wait()
    assert not convert.result(ident) and "orientation" in convert._row(ident)["error"]
    assert angled.read_bytes()==original_bytes and not list(folder.glob(".lanes-part-*"))
    for first, second in ((base, angled), (angled, base)):
        pair = folder / ("orientation-" + first.name)
        ff("-i",first,"-i",second,"-map","0:v","-map","1:v","-c","copy",pair)
        if first == base:
            verify(pair, 0)
        else:
            assert "orientation" in preview(pair)[1].get("error","")
    print("PASS oblique and distorted matrices refused in the selected stream, including export")

    if "--extended" in sys.argv:
        # Portrait phone frames exceed the 960x540 preview bounds. Compare
        # scaled preview corners and a non-centred crop at source resolution.
        for codec in ("libx264","libx265"):
            source = folder / (codec+"-landscape.mp4")
            opts = ["-x265-params","pools=1:frame-threads=1:log-level=error"] if codec=="libx265" else []
            ff("-loop","1","-framerate","4","-i",original,"-f","lavfi","-i",
               "anullsrc=channel_layout=mono:sample_rate=44100","-t","1","-vf","scale=1920:1080,setsar=1",
               "-pix_fmt","yuv420p","-threads","2","-c:v",codec,"-preset","ultrafast",*opts,"-c:a","aac",source)
            for degrees in (-90,90):
                target = folder / f"phone-{codec}-{degrees}.mov"
                ff("-display_rotation:v:0",str(degrees),"-i",source,"-map","0","-c","copy",target)
                before = target.read_bytes()
                ident, intro = preview(target)
                assert (intro["width"],intro["height"]) == (1080,1920)
                reference = quadrants.resize((1920,1080)).rotate(degrees,expand=True)
                later = media_crop.preview(ident,500,intro["tag"])
                for sample in (intro,later):
                    with Image.open(io.BytesIO(base64.b64decode(sample["image"].split(",")[1]))) as image:
                        assert image.size == (304,540)
                        for x,y in ((15,15),(290,15),(15,525),(290,525)):
                            point = (round(x*1080/304),round(y*1920/540))
                            assert max(abs(a-b) for a,b in zip(image.getpixel((x,y)),reference.getpixel(point))) <= 10
                assert not convert.start(media=(ident,intro["tag"],[200,1240,784,468]))
                wait()
                assert convert.result(ident),convert._row(ident)["error"]
                result = Path(convert.result(ident))
                assert target.read_bytes()==before and target!=result
                assert convert._about(tool,result)["a"]=="aac"
                data = ff("-i",result,"-frames:v","1","-c:v","png","-f","image2pipe","pipe:1")
                with Image.open(io.BytesIO(data)) as image:
                    assert image.size == (784,468)
                    for x,y in ((20,20),(760,20),(20,445),(760,445)):
                        point = (x+200,y+1240)
                        assert max(abs(a-b) for a,b in zip(image.getpixel((x,y)),reference.getpixel(point))) <= 10
            print("PASS",codec,"phone portrait +/-90 degrees, scaled first and later frames, asymmetric crop and audio")

    shifted = folder/"translated.mov"
    shifted.write_bytes(original_bytes.replace(matrix,struct.pack(">9i",0,-65536,0,65536,0,0,0,240<<16,1<<30)))
    verify(shifted,90)
    for index, fields in enumerate(((65536,0,0,0,65536,0,1,0,1<<30),
                                    (65536,0,1,0,65536,0,0,0,1<<30),
                                    (32768,0,0,0,65536,0,0,0,1<<30))):
        altered = folder / f"altered-{index}.mov"
        altered.write_bytes(original_bytes.replace(matrix,struct.pack(">9i",*fields)))
        assert "orientation" in preview(altered)[1].get("error",""), fields
    ident, ticket = preview(base)
    with patch.object(media_crop, "_companion", side_effect=ValueError("Missing ffprobe.exe")) as probe:
        # The unchanged ticket allows scrubbing but never bypasses an export audit.
        assert "image" in media_crop.preview(ident,400,ticket["tag"])
        probe.assert_not_called()
        assert not convert.start(media=(ident,ticket["tag"],[0,0,64,48]))
        wait()
        assert not convert.result(ident) and "ffprobe" in convert._row(ident)["error"]
        assert "ffprobe" in preview(base)[1].get("error","")
        still = folder / "unrotated.gif"
        quadrants.save(still)
        assert "image" in preview(still)[1]
    for invalid in (b"", b"{}", b'{"streams":[]}', b'{"streams":[{"index":0},{"index":1}]}',
                    b'{"streams":[{"index":0,"side_data_list":[{"side_data_type":"Display Matrix"}]}]}',
                    b'{"streams":[{"index":0}]}' + b" "*65536):
        try:
            media_crop._check_orientation(io.BytesIO(invalid))
        except ValueError as exc:
            assert "orientation" in str(exc)
        else:
            raise AssertionError("Accepted malformed orientation records")
    print("PASS integer translation, invalid matrices, probe failure and GIF independence")

    # AVI previews still work with FFmpeg alone. Saving now also needs
    # the companion to check every decoded frame for orientation changes.
    avi = movie("no-companion.avi", "mpeg4")
    before = avi.read_bytes()
    with patch.object(media_crop, "_companion", side_effect=ValueError("Missing ffprobe.exe")) as probe:
        ident, intro = preview(avi)
        assert "tag" in intro, intro.get("error")
        assert "image" in media_crop.preview(ident, 400, intro["tag"])
        probe.assert_not_called()
        assert not convert.start(media=(ident, intro["tag"], [0, 0, 64, 48]))
        wait()
        probe.assert_called_once()
    assert not convert.result(ident) and "ffprobe" in convert._row(ident)["error"]
    assert avi.read_bytes() == before and not list(folder.glob(".lanes-part-*"))
    print("PASS AVI previews without ffprobe and clean export failure when missing")

    # An input-only seek in these transport streams can drop the reference
    # frames and silently return red from 5 s instead of blue from 400 ms.
    variants = ("ts", "mts", "m2ts", "ogv") if "--extended" in sys.argv else ("ts",)
    for ext in variants:
        path = folder / ("scrub." + ext)
        ff("-f", "lavfi", "-i", "color=red:size=160x100:rate=10:duration=14,"
           "drawbox=color=blue:t=fill:enable='between(t,0.4,0.9)',drawbox=color=lime:t=fill:enable='gte(t,12)'",
           "-threads", "1", "-pix_fmt", "yuv420p", "-c:v", "libtheora" if ext=="ogv" else "libx264",
           "-g", "50", "-f", "ogg" if ext=="ogv" else "mpegts",
           *(["-mpegts_m2ts_mode","1"] if ext=="m2ts" else []), path)
        before = path.read_bytes()
        ident, first = preview(path)
        assert "tag" in first, first.get("error")
        # Theora omits duplicate pictures. At 11.5 s it must still show
        # red instead of moving forward to the green scene at 12 s.
        for ms, channel in ((0,0), (400,2), (6000,0), (11500,0), (12000,1)):
            sample = media_crop.preview(ident, ms, first["tag"]) if ms else first
            assert "image" in sample, (path.name, ms, sample.get("error"))
            with Image.open(io.BytesIO(base64.b64decode(sample["image"].split(",")[1]))) as im:
                pixel = im.convert("RGB").getpixel((10,10))
                assert pixel[channel] > 230, (path.name, ms, pixel)
        assert not convert.start(media=(ident, first["tag"], [10,10,64,48]))
        wait()
        assert convert.result(ident), convert._row(ident)["error"]
        assert path.read_bytes() == before
        print("PASS", ext, "scrubbing across keyframes and H.264 export")

    if "--extended" in sys.argv:
        # trim rounds to the filter time base. At 1 fps a 250 ms interval
        # could collapse to zero or select the previous second instead.
        slow = folder / "one-fps.ogv"
        ff("-f", "lavfi", "-i", "color=red:size=160x100:rate=1:duration=6,"
           "drawbox=color=lime:t=fill:enable='gte(t,1)'", "-threads", "1",
           "-c:v", "libtheora", "-f", "ogg", slow)
        ident, first = preview(slow)
        assert "tag" in first, first.get("error")
        for ms in (300, 750):
            assert "error" in media_crop.preview(ident, ms, first["tag"]), ms
        for ms in (751, 850, 999, 1000):
            sample = media_crop.preview(ident, ms, first["tag"])
            assert "image" in sample, (ms, sample.get("error"))
            with Image.open(io.BytesIO(base64.b64decode(sample["image"].split(",")[1]))) as im:
                assert im.convert("RGB").getpixel((10,10))[1] > 230, ms
        print("PASS 1 fps Theora scrub interval and exact 250 ms boundary")

    # If the next keyframe is beyond the preroll range, never substitute
    # a picture from seconds after the requested time.
    sparse = folder / "long-gop.ts"
    ff("-f", "lavfi", "-i", "color=red:size=160x100:rate=10:duration=21,"
       "drawbox=color=lime:t=fill:enable='gte(t,20)'", "-threads", "1", "-c:v", "libx264",
       "-g", "200", "-sc_threshold", "0", "-f", "mpegts", sparse)
    ident, first = preview(sparse)
    sample = media_crop.preview(ident, 12000, first["tag"])
    if "image" in sample:  # Some demuxer versions can seek back to the first keyframe.
        with Image.open(io.BytesIO(base64.b64decode(sample["image"].split(",")[1]))) as im:
            assert im.convert("RGB").getpixel((10,10))[0] > 230
    else:
        assert sample.get("error")
    print("PASS no substitution of a much later keyframe")

    assert "square pixels" in preview(movie("wide.mp4", "libx264", "-vf", "setsar=4/3"))[1]["error"]
    # Write the transfer characteristic directly into the H.264 SPS. An encoder
    # option alone can be ignored by an RGB-to-YUV colour conversion.
    for trc in (16, 18):
        path = movie(f"transfer-{trc}.mp4", "libx264", "-bsf:v",
                     f"h264_metadata=transfer_characteristics={trc}:colour_primaries=9:matrix_coefficients=9")
        assert "HDR" in preview(path)[1]["error"]
    # Crop always maps 0:V:0. Only the selected stream's decoded transfer
    # is relevant, even if a different track carries HDR.
    for first, second in ((base, path), (path, base)):
        dual = folder / ("dual-" + first.name)
        ff("-i", first, "-i", second, "-map", "0:v", "-map", "1:v", "-c", "copy", dual)
        if first == base:
            verify(dual, 0)
        else:
            assert "HDR" in preview(dual)[1]["error"]

    # A later segment can change transfer function without changing dimensions.
    # Repackage successive H.264 sequences as one track with increasing PTS.
    ts = folder / "two-colours.ts"
    with ts.open("wb") as stream:
        for i in range(2):
            extra = ["-bsf:v", "h264_metadata=transfer_characteristics=16:colour_primaries=9:matrix_coefficients=9"] if i else []
            stream.write(ff("-f", "lavfi", "-i", "color=red:size=160x100:rate=10",
                            "-t", "1", "-threads", "1", "-c:v", "libx264", "-bf", "0",
                            *extra, "-output_ts_offset", str(i), "-f", "mpegts", "pipe:1"))
    mixed = folder / "mixed.mkv"
    ff("-i", ts, "-map", "0:v", "-c", "copy", mixed)
    before = mixed.read_bytes()
    ident, intro = preview(mixed)
    assert "tag" in intro
    assert "HDR" in media_crop.preview(ident, 1400, intro["tag"])["error"]
    assert convert.start(media=(ident, intro["tag"], [0, 0, 64, 48]))
    # Even when the user never scrubs into the HDR segment, export must fail.
    ident, intro = preview(mixed)
    assert not convert.start(media=(ident, intro["tag"], [0, 0, 64, 48]))
    wait()
    assert not convert.result(ident) and "HDR" in convert._row(ident)["error"]
    assert mixed.read_bytes() == before and not list(folder.glob(".lanes-part-*"))
    print("PASS selected track HDR checks, later HDR transition, ticket expiry and no partial output")

    # The TS demuxer's initial SAR can override a new sequence's decoded SAR
    # in FFmpeg's filter graph without changing dimensions or the stream ID.
    for n, sar in enumerate(("1/1", "4/3")):
        ff("-f", "lavfi", "-i", "color=red:size=160x100:rate=10",
           "-t", "1", "-threads", "1", "-c:v", "libx264", "-bf", "0",
           "-vf", "setsar=" + sar, folder / f"clip{n}.ts")
    manifest = folder / "local-clips.txt"
    for index in (1, 0):
        source = folder / f"aspect-{index}.ts"
        manifest.write_text(f"file 'clip0.ts'\nfile 'clip{index}.ts'\n", encoding="ascii")
        ff("-f", "concat", "-i", manifest, "-map", "0:v", "-c", "copy", source)
        before = source.read_bytes()
        ident, intro = preview(source)
        assert "tag" in intro, intro.get("error")
        assert not convert.start(media=(ident, intro["tag"], [0, 0, 64, 48]))
        wait()
        if index:
            assert not convert.result(ident) and "square pixels" in convert._row(ident)["error"]
        else:
            assert convert.result(ident), convert._row(ident)["error"]
        assert source.read_bytes() == before and not list(folder.glob(".lanes-part-*"))
    dual_ts = folder / "two-aspects.ts"
    ff("-i", source, "-i", folder / "clip1.ts", "-map", "0:v", "-map", "1:v",
       "-c", "copy", "-f", "mpegts", dual_ts)
    ident, intro = preview(dual_ts)
    assert not convert.start(media=(ident, intro["tag"], [0, 0, 64, 48]))
    wait()
    assert convert.result(ident), convert._row(ident)["error"]
    print("PASS mixed 1:1 to 4:3 transport stream rejected and stable 1:1 accepted")

    # Resolve the companion from the chosen binary, never from another
    # folder on PATH or the input folder. No actual program is run here.
    assert Path(media_crop._companion(tool)).parent == Path(tool).resolve().parent
    missing = folder / "ffmpeg.exe"
    missing.touch()
    try:
        media_crop._companion(missing)
    except ValueError as e:
        assert "ffprobe.exe" in str(e)
    else:
        raise AssertionError("Accepted unrelated companion")
    ident, intro = preview(source)
    with patch.object(media_crop, "_companion", side_effect=ValueError("Missing ffprobe.exe")):
        assert not convert.start(media=(ident, intro["tag"], [0, 0, 64, 48]))
        wait()
    assert not convert.result(ident) and "ffprobe" in convert._row(ident)["error"]
    assert not list(folder.glob(".lanes-part-*"))

    # Stop during the audit. The encoder must never publish a result.
    ident, intro = preview(source)
    audit_sar = media_crop._check_aspects
    def cancel_probe(pipe):
        convert.stop()
        audit_sar(pipe)
    with patch.object(media_crop, "_check_aspects", side_effect=cancel_probe) as stopped:
        assert not convert.start(media=(ident, intro["tag"], [0, 0, 64, 48]))
        wait()
        stopped.assert_called_once()
    assert convert._row(ident)["state"] == "stopped" and not convert.result(ident)
    assert not convert._S["procs"] and not list(folder.glob(".lanes-part-*"))
    line = b"sample_aspect_ratio=1:1\r\n"
    for bad in (b"", line, line + b"nb_read_frames=2\n", b"a"*128,
                line + b"nb_read_frames=1\n" + line,
                line + b"nb_read_frames=1\nnb_read_frames=1\n",
                b"sample_aspect_ratio=N/A\nnb_read_frames=1\n"):
        try:
            media_crop._check_aspects(io.BytesIO(bad))
        except ValueError:
            pass
        else:
            raise AssertionError("Incomplete or ambiguous pixel shape accepted")
    print("PASS local FFmpeg companion, audit cancellation and incomplete frame records")

    # An audit over the old log cap remains bounded and still catches a late
    # HDR frame. Missing colour records and overlong lines must fail closed.
    prefix = b"[Parsed_showinfo_0 @ abc] "
    frame = prefix + b"n: 0 pts: 0 sar:1/1\n"
    colour = prefix + b"color_range:tv color_trc:bt709\n"
    lines = (frame + colour) * 15000
    assert len(lines) > 1 << 20
    media_crop._check_transfers(io.BytesIO(lines))
    for tail in (frame, colour, frame + frame + colour + colour, b"x"*65537,
                 frame.replace(b"1/1", b"4/3") + colour,
                 frame + colour.replace(b"bt709", b"arib-std-b67")):
        try:
            media_crop._check_transfers(io.BytesIO(lines + tail))
        except ValueError:
            pass
        else:
            raise AssertionError("Unsafe or incomplete transfer log accepted")
    # Exercise cancellation after FFmpeg started and the audit reader joined.
    ident, intro = preview(base)
    audit = media_crop._check_transfers
    def cancel(pipe):
        convert.stop()
        audit(pipe)
    with patch.object(media_crop, "_check_transfers", side_effect=cancel) as interrupted:
        assert not convert.start(media=(ident, intro["tag"], [0, 0, 64, 48]))
        wait()
        interrupted.assert_called_once()
    assert convert._row(ident)["state"] == "stopped" and not convert.result(ident)
    assert not convert._S["procs"] and not list(folder.glob(".lanes-part-*"))
    print("PASS bounded transfer audit, invalid logs and active video cancellation")

    # File names and titles are also present in FFmpeg diagnostics.
    verify(movie("smpte2084.mp4", "libx264", "-metadata", "title=arib-std-b67"), 0)
    print("PASS rotated MP4/MOV previews and output pixels, SDR name, PQ, HLG and non-square rejection")

    if "--extended" in sys.argv:
        for name, codec, options in (
            ("hevc.mp4", "libx265", ["-x265-params", "pools=1:frame-threads=1:log-level=error"]),
            ("vp9.webm", "libvpx-vp9", []),
            ("av1.mkv", "libaom-av1", ["-cpu-used", "8"]),
            ("mpeg4.avi", "mpeg4", []),
            ("wmv.wmv", "wmv2", []),
            ("flash.flv", "flv", []),
            ("mpeg.mpg", "mpeg2video", ["-r","25"]),
            ("dvd.vob", "mpeg2video", ["-r","25","-f","vob"]),
            ("phone.3gp", "mpeg4", []),
            ("vp8.webm", "libvpx", []),
            ("prores.mov", "prores_ks", ["-pix_fmt","yuv422p10le"]),
            ("h264.m4v", "libx264", []),
            ("rgb.mp4", "libx264rgb", ["-pix_fmt","rgb24"]),
        ):
            verify(movie(name, codec, *options), 0)
            print("PASS", name, "preview and H.264 export pixels")
    convert.remove()


def late_exit(folder):
    # A process can finish between the poll and wait timeout. A zero exit
    # code must not authorize publication after the common export deadline.
    class Child:
        stdout = io.BytesIO(b"sample_aspect_ratio=1:1\nnb_read_frames=1\n")
        stderr = io.BytesIO()
        returncode = None

        def poll(self):
            return self.returncode

        def wait(self, timeout):
            self.returncode = 0
            self.waited = timeout
            clock.now = 1.15

    clock = SimpleNamespace(now=.92, monotonic=lambda: clock.now)
    child = Child()
    with patch.object(media_crop, "time", clock), \
            patch.object(media_crop.subprocess, "Popen", return_value=child), \
            patch("speech_dictation._guard_worker", return_value=lambda: None):
        try:
            media_crop._run(["fake"], "mpegts", folder/"out", {}, 0, 1., aspect=True)
        except ValueError as exc:
            assert "too long" in str(exc)
        else:
            raise AssertionError("Late probe accepted")
        assert 0 < child.waited <= .081 and child not in convert._S["procs"]


def exercise(folder):
    late_exit(folder)
    tool=recorder.ffmpeg()
    if not tool:
        print("SKIP media cropping needs ffmpeg")
        return
    display_cases(folder, tool)
    a,b=make_examples(folder, tool)
    originals={p:p.read_bytes() for p in (a,b)}
    assert convert.add([a,b])==""
    rows=convert.state()["rows"]
    assert len(rows)==2
    for i,r in enumerate(rows):
        ident=r["id"]
        spawn=subprocess.Popen
        with patch.dict(os.environ, FFREPORT=""), patch.object(subprocess, "Popen", wraps=spawn) as launched:
            frame=media_crop.preview(ident)
            assert "FFREPORT" not in launched.call_args.kwargs["env"]
        assert frame.get("width")==360 and frame["height"]==240,frame.get("error")
        tag=frame["tag"]
        assert "error" in media_crop.preview(ident,-1,tag)
        assert "error" in media_crop.preview(ident,100,"invalid")
        assert media_crop.preview(ident,450,tag)["image"] != frame["image"]
        valid=[200,20,80,84]
        assert convert.start(media=(ident,"invalid",valid))
        for bad in ([1,0,20,20],[0,True,20,20],[0,0,16.0,20],[0,0,20,10],[300,100,80,20],[],None):
            assert convert.start(media=(ident,tag,bad))
        if i==0:
            for ms,channel in [(100,0),(299,0),(300,1),(450,1),(699,1),(700,2),(900,2),(1100,2)]:
                data=media_crop.preview(ident,ms,tag)["image"].split(",")[1]
                with Image.open(io.BytesIO(base64.b64decode(data))) as sample:
                    assert sample.getpixel((250,80))[channel]>230, ms
            convert.busy[0]=lambda:True
            try:
                assert "error" in media_crop.preview(ident)
                assert not convert.start(media=(ident,tag,valid))
                assert convert.state()["waiting"]
                convert.stop()
            finally:
                convert.busy[0]=lambda:False
            wait()
            assert convert._row(ident)["state"]=="stopped"
            assert not convert.result(ident)
            tag=media_crop.preview(ident)["tag"]
        assert not convert.start(media=(ident,tag,valid))
        wait()
        assert convert._row(ident)["state"]=="done",convert._row(ident)["error"]
        out=Path(convert.result(ident))
        assert out not in originals and out.exists()
        assert all(p.read_bytes()==content for p,content in originals.items())
        if i==0:
            assert convert.state()["rows"][1]["state"]=="ready"
            with Image.open(out) as im:
                assert im.size==(80,84) and im.n_frames==3 and im.info["loop"]==2
                for n,delay in enumerate((300,400,500)):
                    im.seek(n)
                    assert im.info["duration"]==delay
                    assert im.convert("RGB").getpixel((40,40))[n]>230
        else:
            info=recorder.info(tool,out)
            assert (info["w"],info["h"])==(80,84)
            assert convert._about(tool,out)["a"]=="aac"
            first=Image.open(io.BytesIO(recorder.frame(tool,out,0,"png")))
            red,green,blue=first.convert("RGB").getpixel((40,40))
            assert red>180 and green<30 and blue<30
    convert.remove()
    assert not convert.add([b])
    ident=convert.state()["rows"][0]["id"]
    tag=media_crop.preview(ident)["tag"]
    with patch("media_crop.shutil.disk_usage",return_value=SimpleNamespace(free=0)):
        assert not convert.start(media=(ident,tag,valid))
        wait()
    assert "space" in convert._row(ident)["error"]
    tag=media_crop.preview(ident)["tag"]
    b.write_bytes(b"changed")
    assert not convert.start(media=(ident,tag,valid))
    wait()
    assert not convert.result(ident) and "changed" in convert._row(ident)["error"]
    assert "error" in media_crop.preview(ident)
    convert.remove()
    assert not convert.add([a])
    ident=convert.state()["rows"][0]["id"]
    tag=media_crop.preview(ident)["tag"]
    old=a.stat()
    data=a.read_bytes()
    offset=data.index(bytes([255,0,0]))
    a.write_bytes(data[:offset]+bytes([0,255,255])+data[offset+3:])
    os.utime(a, ns=(old.st_atime_ns,old.st_mtime_ns))
    assert not convert.start(media=(ident,tag,valid))
    wait()
    assert not convert.result(ident) and "changed" in convert._row(ident)["error"]
    # A size change midstream cannot clamp the selection onto different pixels.
    convert.remove()
    ts=folder/"changes.ts"
    with ts.open("wb") as stream:
        for i,width in enumerate((360,240)):
            subprocess.run([tool,"-nostdin","-v","error","-f","lavfi","-i",
                            f"testsrc2=size={width}x240:rate=15:duration=1","-c:v","libx264",
                            "-pix_fmt","yuv420p","-bf","0","-output_ts_offset",str(i),"-muxdelay","0",
                            "-f","mpegts","pipe:1"],stdout=stream,timeout=10,check=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)
    assert not convert.add([ts])
    ident=convert.state()["rows"][0]["id"]
    frame=media_crop.preview(ident)
    assert frame["width"]==360
    assert not convert.start(media=(ident,frame["tag"],[260,20,80,84]))
    wait()
    assert convert._row(ident)["state"]=="failed" and not convert.result(ident)
    assert not list(folder.glob(".lanes-part-*"))
    print("PASS real video and GIF offsets, dimensions, audio, timing, loop, cancellation, game wait, disk and stale inputs")


if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    with tempfile.TemporaryDirectory() as home:
        os.environ.pop("FFREPORT", None)
        os.environ.update(LANES_HOME=home,LANES_DB=str(Path(home)/"db"))
        import convert, recorder, media_crop
        exercise(Path(home))
