"""Convert on pictures, sound and video this test makes itself. Sound and video parts are skipped without ffmpeg.
Usage: py convert_test.py <lanes dir> <work dir>"""
import os, shutil, subprocess, sys, time
from pathlib import Path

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
convert.busy[0] = lambda: True
convert.remove(); convert.add([str(D / "glass.png")]); convert.start(); time.sleep(.3)
check("it waits while a game is on", convert.state()["waiting"] and convert.state()["rows"][0]["state"] == "waiting")
convert.stop(); time.sleep(1.3); convert.busy[0] = lambda: False
check("and can be stopped", not convert.state()["running"] and convert.state()["rows"][0]["state"] == "stopped")

# a HEIC photo, where this Windows can make and read one
heic = D / "phone.heic"
mk = convert.WIN_PS.replace("PngEncoderId", "HeifEncoderId")
import system_tools
heic.touch()
subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", mk], env={**system_tools.ps_env(), "LANES_FROM": str(D / "turned.jpg"), "LANES_TO": str(heic)}, capture_output=True, creationflags=0x08000000, timeout=60)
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
    r = go([D / "film.mov", D / "silent.mp4"], video="GIF")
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
    convert.remove(); convert.add([str(D / "long.mkv")]); convert.set_to(None, "WebM"); convert.start(); time.sleep(2.5)
    mid = convert.state()["rows"][0]
    convert.stop(); time.sleep(1)
    check("a long film can be stopped and leaves nothing", mid["state"] == "working" and convert.state()["rows"][0]["state"] == "stopped" and not convert.state()["running"] and not (D / "long.webm").exists(), (mid, convert.state()))
else:
    print("SKIP sound and video: no ffmpeg on this PC")
check("no working files left", not [p.name for p in D.iterdir() if "lanes-part" in p.name])
check("every original is as it was", all((D / n).read_bytes() == b for n, b in before.items()))
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
