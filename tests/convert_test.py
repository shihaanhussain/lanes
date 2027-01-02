"""Convert on pictures, sound and video this test makes itself. Sound and video parts are skipped without ffmpeg.
Usage: py convert_test.py <lanes dir> <work dir>"""
import os, shutil, subprocess, sys, threading, time
from pathlib import Path
from unittest.mock import patch

WORK = Path(sys.argv[2]).resolve() / "converttest"
shutil.rmtree(WORK, ignore_errors=True)
os.environ["LANES_HOME"] = str(WORK / "home")
os.environ["LANES_DB"] = str(WORK / "home" / "lanes.db")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import tobin
tobin.APP_TREES = ("AppData/Local/Programs", "AppData/Roaming/Microsoft", "AppData/Local/Microsoft")  # the work folder may sit under AppData
import convert, recorder
from PIL import Image

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info != "" and not ok else ""))


def wait_until(ready, seconds):
    deadline = time.monotonic() + seconds
    while not ready():
        if time.monotonic() >= deadline:
            return False
        time.sleep(.03)
    return True


def go(paths, limit=60, **to):
    """Convert these and give back {name: row}."""
    convert.remove()
    convert.add([str(p) for p in paths])
    for r in convert.state()["rows"]:
        if r["kind"] in to:
            convert.set_to(r["id"], to[r["kind"]])
    why = convert.start()
    end = time.time() + limit
    while convert._S["running"] and time.time() < end:
        time.sleep(.03)
    return {r["name"]: r for r in convert.state()["rows"]} if not why else why


D = WORK / "in"
D.mkdir(parents=True)
photo = Image.linear_gradient("L").resize((320, 200)).convert("RGB")
ex = Image.Exif(); ex[0x0112] = 6; ex[0x010F] = "Testcam"
photo.save(D / "turned.jpg", exif=ex, quality=95)
glass = Image.new("RGBA", (64, 64), (255, 0, 0, 255)); glass.paste((0, 0, 0, 0), (0, 0, 32, 64)); glass.save(D / "glass.png")
Image.new("CMYK", (40, 40), (0, 255, 255, 0)).save(D / "print.jpg")
Image.new("I;16", (30, 30), 32768).save(D / "deep.png")
Image.new("P", (20, 20)).save(D / "old.bmp")
frames = [Image.new("RGB", (32, 32), c) for c in ("red", "green", "blue")]
frames[0].save(D / "moving.gif", save_all=True, append_images=frames[1:], duration=100)
(D / "broken.png").write_bytes(b"\x89PNG\r\n\x1a\nnonsense")
(D / "words.xyz").write_text("x")
before = {p.name: p.read_bytes() for p in D.iterdir()}

# Use a tiny limit to exercise Pillow's hard stop without a giant fixture.
part = WORK / "preview.png"
with patch.object(Image, "MAX_IMAGE_PIXELS", 1000):
    try:
        convert._picture(D / "glass.png", part, "PNG", "high")
    except ValueError as error:
        check("oversized image explained", "too big" in str(error))
    else:
        check("oversized image rejected", False)
    check("failed conversion keeps Pillow protection", Image.MAX_IMAGE_PIXELS == 1000 and not part.exists())

for limit in (64, 816, 8192, 0, 160):
    check(f"custom setting {limit}", not convert.set_option("side",limit) and convert.options()["side"]==limit)
for bad in (True, False, None, 160.0, 63, 65, 8194, -2, "1280", "0,scale=4", []):
    check(f"invalid setting {bad!r}", bool(convert.set_option("side",bad)) and convert.options()["side"]==160)
convert.set_option("side",0)
for side, expected in ((160, (100, 160)), (1280, (200, 320))):
    convert._picture(D / "turned.jpg", part, "PNG", "high", side=side)
    with Image.open(part) as preview:
        check(f"longest side {side} respects orientation and never enlarges", preview.size == expected, preview.size)

strip = WORK / "strip.png"
Image.new("RGB", (1, 4096), "red").save(strip)
icon = WORK / "strip.ico"
with patch.object(Image, "new", wraps=Image.new) as created:
    convert._picture(strip, icon, "ICO", "high")
    check("icon padding is bounded", not any(call.args[1] == (4096, 4096) for call in created.call_args_list))
with Image.open(icon) as result:
    check("very narrow icon centered and visible", result.size == (256, 256) and result.getbbox() == (127, 0, 128, 256))

convert._picture(strip, icon, "ICO", "high", side=96)
with Image.open(icon) as result:
    check("icon respects limit",max(result.size)<=96)
large=[Image.new("RGB",(100,200),color) for color in ("red","green","blue")]
large[0].save(WORK/"large.gif",save_all=True,append_images=large[1:],duration=[110,120,130],loop=2)
convert._picture(WORK/"large.gif",WORK/"small.gif","GIF","high",side=100)
with Image.open(WORK/"small.gif") as result:
    check("animated size, frames and loop",result.size==(50,100) and result.n_frames==3 and result.info["loop"]==2)
    result.seek(1)
    check("animated frame timing",result.info["duration"]==120)
transparent = [Image.new("RGBA",(200,200)) for _ in range(2)]
transparent[0].paste("red",(10,20,50,60))
transparent[1].paste("blue",(150,20,190,60))
transparent[0].save(WORK/"transparent.gif",save_all=True,append_images=transparent[1:],duration=100,disposal=2)
convert._picture(WORK/"transparent.gif",WORK/"transparent-small.gif","GIF","high",side=100)
with Image.open(WORK/"transparent-small.gif") as result:
    result.seek(1)
    pixels=result.convert("RGBA")
    check("animated transparent areas do not retain previous frame",
          pixels.getpixel((15,20))[3]==0 and pixels.getpixel((85,20))[3]==255)
for limit in (0, 256):
    convert._picture(WORK/"transparent.gif",WORK/"transparent-full.gif","GIF","high",side=limit)
    with Image.open(WORK/"transparent-full.gif") as result:
        result.seek(1)
        pixels=result.convert("RGBA")
        check(f"untouched GIF dimensions {limit} preserve transparent frame",
              pixels.size==(200,200) and pixels.getpixel((30,40))[3]==0 and pixels.getpixel((170,40))[3]==255)
with patch.object(convert, "_communicate", return_value=("oversize", b"")), \
        patch.object(convert.subprocess, "Popen") as launch, patch.object(Image, "MAX_IMAGE_PIXELS", 1000):
    try:
        convert._by_windows(strip, WORK / "intermediate.png")
    except ValueError as error:
        check("Windows preflight explains oversize", "too big" in str(error))
    else:
        check("Windows preflight rejects oversized bitmap", False)
    check("Windows checks before bitmap allocation", launch.call_args.kwargs["env"]["LANES_PIXEL_LIMIT"] == "2000"
          and convert.WIN_PS.index("LANES_PIXEL_LIMIT") < convert.WIN_PS.index("GetSoftwareBitmapAsync"))

with patch.object(Image, "MAX_IMAGE_PIXELS", 1000):
    target = WORK / "refused.png"
    try:
        convert._by_windows(D / "glass.png", target)
    except ValueError as error:
        check("Windows refuses before writing pixels", "too big" in str(error) and target.stat().st_size == 0)
    else:
        check("Windows rejects before decoding", False)
convert._by_windows(D / "glass.png", WORK / "accepted.png")
with Image.open(WORK / "accepted.png") as accepted:
    check("Windows accepts a small picture under normal limits", accepted.size == (64, 64))

# Center crop is a single request. Include EXIF orientation, no enlargement and a changed queue.
crop_dir = WORK / "crop"
crop_dir.mkdir()
bands = Image.new("RGB", (400, 200), "red")
bands.paste("green", (100, 0, 300, 200))
bands.save(crop_dir / "bands.png")
shutil.copyfile(D / "turned.jpg", crop_dir / "turned.jpg")
shutil.copyfile(WORK / "large.gif", crop_dir / "animated.gif")
shutil.copyfile(D / "glass.png", crop_dir / "small.png")
sources = {p: p.read_bytes() for p in crop_dir.iterdir()}
convert.add([str(crop_dir)])
convert.set_to(None, "PNG")
ids = [r["id"] for r in convert.state()["rows"]]
for bad in ([], [True,128], [128.0,128], ["128",128], [0,128], [63,128], [65,128],
            [128,8194], [8192,8192], [128,128,128], {"width":128}):
    check("bad crop rejected "+repr(bad), bool(convert.start(bad, ids)) and not convert._S["running"])
check("changed batch cannot inherit crop", bool(convert.start([128,128], ids[:-1])))
convert.set_to(ids[0], "ICO")
check("icons excluded from crop", bool(convert.start([128,128], ids)))
convert.set_to(None, "PNG")
convert.set_option("side", 64)
with patch.object(convert, "busy", [lambda: True]):
    request = [128,128]
    check("crop started", not convert.start(request, ids))
    request[0] = 256
    waiting = convert.state()
    check("waiting batch retains exact crop", waiting["waiting"] and waiting["crop"]==[128,128])
check("finished batch clears crop", wait_until(lambda:not convert._S["running"],20) and convert.state()["crop"] is None)
cropped = {r["name"]:r for r in convert.state()["rows"]}
for name in ("animated.gif","small.png"):
    row = cropped[name]
    check("crop refuses "+name, row["state"]=="failed" and row["error"] and not row["out"], row)
with Image.open(cropped["bands.png"]["out"]) as img:
    check("center pixels, no stretched edges", img.size==(128,128) and
          all(img.getpixel((x,64))==(0,128,0) for x in (5,64,122)))
with Image.open(cropped["turned.jpg"]["out"]) as img:
    check("crop after orientation", img.size==(128,128) and img.getpixel((5,64))[0]>img.getpixel((122,64))[0])
check("crop preserves originals and saved size", all(p.read_bytes()==data for p,data in sources.items())
      and convert.options()["side"]==64 and "crop" not in convert.options())
convert.remove()
convert.set_option("side",0)
convert.add([str(crop_dir / "bands.png")])
convert.set_to(None,"JPG")
convert.remove()

check("nothing to do is said", convert.start() != "")
check("other kinds are left out and said", "1 file left out" in convert.add([str(D / "words.xyz")]) and convert.state()["rows"] == [])
convert.add([str(D)])
check("a folder gives its pictures, once each", len(convert.state()["rows"]) == 7 and convert.add([str(D / "glass.png")]) == "" and len(convert.state()["rows"]) == 7)
check("a file's own kind comes last and isn't picked for it", all(r["can"][-1] == "PNG" and r["to"] != "PNG" for r in convert.state()["rows"] if r["name"] == "glass.png") and all(r["to"] in r["can"] for r in convert.state()["rows"]))

every = [D / n for n in ("turned.jpg", "glass.png", "print.jpg", "deep.png", "old.bmp", "moving.gif", "broken.png")]
r = go(every, image="WebP")
check("WebP, all but the damaged one", all(v["state"] == "done" for n, v in r.items() if n != "broken.png") and r["broken.png"]["state"] == "failed" and r["broken.png"]["error"], r)
w = Image.open(D / "turned.webp")
check("the photo is the right way up and keeps its notes", w.size == (200, 320) and w.getexif().get(0x010F) == "Testcam" and w.getexif().get(0x0112, 1) == 1, (w.size, dict(w.getexif())))
check("see-through stays, movement stays", Image.open(D / "glass.webp").convert("RGBA").getpixel((5, 5))[3] == 0 and Image.open(D / "moving.webp").n_frames == 3)
check("print colours and deep greys come out right", Image.open(D / "print.webp").convert("RGB").getpixel((9, 9))[0] > 180 and 120 < Image.open(D / "deep.webp").convert("L").getpixel((9, 9)) < 136,
      (Image.open(D / "print.webp").convert("RGB").getpixel((9, 9)), Image.open(D / "deep.webp").convert("L").getpixel((9, 9))))
r = go([D / "glass.png", D / "old.bmp"], image="JPG")
check("JPG shows white where it was see-through", Image.open(D / "glass.jpg").getpixel((5, 5))[0] > 245, r)
r = go([D / "glass.png"], image="JPG")
check("a taken name gets a number", r["glass.png"]["out"].endswith("glass (2).jpg"), r)
r = go([D / "turned.jpg", D / "glass.png"], image="AVIF")
check("AVIF", all(v["state"] == "done" for v in r.values()) and Image.open(D / "turned.avif").size == (200, 320), r)
r = go([D / "turned.jpg", D / "glass.png"], image="PDF")
check("PDF", (D / "turned.pdf").read_bytes()[:4] == b"%PDF" and (D / "glass.pdf").exists(), r)
r = go([D / "turned.jpg"], image="PNG")
check("PNG", Image.open(D / "turned.png").size == (200, 320), r)
sizes = {}
for q in convert.QUALITY:
    convert.set_option("quality", q)
    sizes[q] = go([D / "turned.jpg"], image="WebP")["turned.jpg"]["after"]
check("less quality, smaller file", sizes["high"] > sizes["medium"] > sizes["small"], sizes)
convert.set_option("quality", "high")
(WORK / "out").mkdir()
check("a folder of its own", convert.set_option("folder", str(WORK / "out")) == "" and go([D / "glass.png"], image="WebP") and (WORK / "out/glass.webp").exists())
check("not a system folder", convert.set_option("folder", os.environ["SystemRoot"]) != "" and convert.set_option("nope", 1) != "")
convert.set_option("folder", "")

# Stop after the result is complete but before the destination name is known.
# The conversion must discard its temporary result, even after a name collision.
existing_outputs = set(D.iterdir())
free_name = convert.filer.free_name


def stop_during_name_search(*args):
    name = free_name(*args)
    convert.stop()
    return name


with patch.object(convert.filer, "free_name", stop_during_name_search):
    stopped = go([D / "glass.png"], image="JPG")["glass.png"]
check("stop during output naming prevents publication",
      stopped["state"] == "stopped" and not stopped["out"] and set(D.iterdir()) == existing_outputs, stopped)

# The final rename can block on a slow drive. Stop must still signal every
# other worker, and a rename already committed must finish as a completed row.
entered, release, expired = threading.Event(), threading.Event(), threading.Event()
rename = os.rename


def stalled_rename(source, target):
    entered.set()
    if not release.wait(5):
        expired.set()  # Break a deadlock in the old implementation.
    return rename(source, target)


class OtherWorker:
    def kill(self):
        self.signalled = convert._S["stop"] and not expired.is_set()


helper = OtherWorker()
helper.signalled = False
convert.remove()
convert.add([str(D / "glass.png")])
convert.set_to(None, "JPG")
with patch.object(convert.os, "rename", stalled_rename):
    why = convert.start()
    if why or not entered.wait(10):
        release.set()
        raise AssertionError(why or "The conversion never attempted publication")
    convert._S["procs"].add(helper)
    try:
        convert.stop()
    finally:
        release.set()
        convert._S["procs"].discard(helper)
    finished = wait_until(lambda: not convert._S["running"], 10)
committed = convert.state()["rows"][0]
check("Stop signals helpers while an in-flight rename is stalled",
      helper.signalled and not expired.is_set() and finished and committed["state"] == "done"
      and Path(committed["out"]).is_file() and not list(D.glob(".lanes-part-*")), committed)

def stop_during_collision(source, target):
    convert.stop()
    raise FileExistsError(target)


with patch.object(convert.os, "rename", side_effect=stop_during_collision) as attempt:
    collided = go([D / "glass.png"], image="JPG")["glass.png"]
check("Stop prevents a second publication attempt after a collision",
      collided["state"] == "stopped" and attempt.call_count == 1 and not collided["out"], collided)

convert.busy[0] = lambda: True
convert.remove(); convert.add([str(D / "glass.png")]); convert.start(); time.sleep(.3)
check("it waits while a game is on", convert.state()["waiting"] and convert.state()["rows"][0]["state"] == "waiting")
convert.stop()
wait_until(lambda: not convert._S["running"], 15)
convert.busy[0] = lambda: False
check("and can be stopped", not convert.state()["running"] and convert.state()["rows"][0]["state"] == "stopped")

# a HEIC photo, where this Windows can make and read one
heic = D / "phone.heic"
mk = convert.WIN_PS.replace("PngEncoderId", "HeifEncoderId")
import system_tools
heic.touch()
made = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", mk],
                      env={**system_tools.ps_env(), "LANES_FROM": str(D / "turned.jpg"), "LANES_TO": str(heic),
                           "LANES_PIXEL_LIMIT": str(convert.PIXELS)},
                      capture_output=True, creationflags=0x08000000, timeout=60)
check("HEIC fixture passes the pixel preflight", b"oversize" not in made.stdout)
if heic.stat().st_size > 100:
    r = go([heic], image="JPG")["phone.heic"]
    check("HEIC to JPG through Windows", r["state"] == "done" and Image.open(r["out"]).size == (200, 320), r)
else:
    print("SKIP HEIC: this Windows can't make one to test with")
heic.write_bytes(b"not a photo")
r = go([heic], image="JPG")["phone.heic"]
check("a HEIC Windows can't read is said plainly", r["state"] == "failed" and "HEIF" in r["error"], r)
heic.unlink()

tool = recorder.ffmpeg()
if tool:
    def make(name, *a):
        subprocess.run([tool, "-v", "error", "-y", *a, str(D / name)], check=True, creationflags=0x08000000)
    make("clip.mkv", "-f", "lavfi", "-i", "testsrc=s=321x241:r=25:d=2", "-f", "lavfi", "-i", "sine=f=440:d=2", "-c:v", "ffv1", "-c:a", "flac")
    make("film.mov", "-f", "lavfi", "-i", "testsrc=s=320x240:r=25:d=2", "-f", "lavfi", "-i", "sine=f=440:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac")
    make("silent.mp4", "-f", "lavfi", "-i", "testsrc=s=320x240:r=25:d=1", "-c:v", "libx264", "-pix_fmt", "yuv420p")
    make("song.flac", "-f", "lavfi", "-i", "sine=f=440:d=2", "-i", str(D / "glass.png"), "-map", "0", "-map", "1", "-c:v", "png", "-disposition:v", "attached_pic", "-metadata", "title=Tune", "-ac", "2")
    (D / "fake.mp4").write_text("#EXTM3U\n#EXTINF:1,\nhttp://127.0.0.1:9/x.ts\n")
    before |= {n: (D / n).read_bytes() for n in ("clip.mkv", "film.mov", "silent.mp4", "song.flac")}
    streams = lambda p: convert._about(tool, p)
    r = go([D / "clip.mkv", D / "film.mov", D / "fake.mp4"], video="MP4")
    a = streams(r["clip.mkv"]["out"])
    check("MP4, odd sizes too, with sound", a["v"] == "h264" and a["a"] == "aac" and a["pix"] and 1.9 < a["secs"] < 2.2, (r, a))
    check("a film that only needs a new wrapper isn't made again", abs(r["film.mov"]["after"] - r["film.mov"]["size"]) < 4000 and r["film.mov"]["state"] == "done", r["film.mov"])
    check("a playlist dressed as a film goes nowhere", "fake.mp4" in r and r["fake.mp4"]["state"] in ("failed", "ready"), r.get("fake.mp4"))
    r = go([D / "film.mov"], video="WebM")["film.mov"]; a = streams(r["out"])
    check("WebM", (a["v"], a["a"]) == ("vp9", "opus"), (r, a))
    convert.set_option("side",160)
    r = go([D / "film.mov", D / "silent.mp4"], video="GIF")
    convert.set_option("side",0)
    check("video GIF respects custom size",Image.open(r["film.mov"]["out"]).size==(160,120))
    check("GIF", Image.open(r["film.mov"]["out"]).n_frames > 20, r)
    r = go([D / "film.mov", D / "silent.mp4"], video="MP3")
    check("only the sound; a film without any says so", streams(r["film.mov"]["out"])["a"] == "mp3" and "no sound" in r["silent.mp4"]["error"], r)
    for to, codec in (("MP3", "mp3"), ("M4A", "aac"), ("WAV", "pcm_s16le"), ("Opus", "opus")):
        r = go([D / "song.flac"], audio=to)["song.flac"]; a = streams(r["out"])
        check(f"sound to {to}" + (", with its cover" if to in ("MP3", "M4A") else ""), a["a"] == codec and (a["cover"] or to in ("WAV", "Opus")), (r, a))
    convert.remove(); convert.add([str(D / "song.flac"), str(D / "glass.png")])
    recorder_ffmpeg, recorder.ffmpeg = recorder.ffmpeg, lambda: ""
    r = go([D / "song.flac", D / "glass.png"], audio="WAV", image="WebP")
    check("without ffmpeg pictures still work and sound says what it needs", r["glass.png"]["state"] == "done" and "ffmpeg" in r["song.flac"]["error"] and "ffmpeg" in go([D / "song.flac"], audio="WAV"), r)
    recorder.ffmpeg = recorder_ffmpeg
    make("long.mkv", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=40", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv444p")
    convert.remove(); convert.add([str(D / "long.mkv")]); convert.set_to(None, "WebM")
    why = convert.start()

    def encoding():
        # The metadata probe also runs ffmpeg and sets "working" before encoding.
        return any("-progress" in p.args and p.poll() is None for p in list(convert._S["procs"]))

    ready = not why and wait_until(lambda: encoding() or not convert._S["running"], 30) and encoding()
    mid = convert.state()["rows"][0]
    convert.stop()
    finished = wait_until(lambda: not convert._S["running"], 20)
    final = convert.state()
    check("a long film can be stopped and leaves nothing",
          ready and mid["state"] == "working" and finished and final["rows"][0]["state"] == "stopped"
          and not convert._S["procs"] and not (D / "long.webm").exists(),
          (why, ready, mid, final))
else:
    print("SKIP sound and video: no ffmpeg on this PC")
check("no working files left", not [p.name for p in D.iterdir() if "lanes-part" in p.name])
check("every original is as it was", all((D / n).read_bytes() == b for n, b in before.items()))
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
