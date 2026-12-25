"""Every kind Convert offers for pictures, sound and video, size limits and hidden details, on files made here.
Usage: py kinds_test.py <lanes dir> <work dir>"""
import os, shutil, subprocess, sys, time
from pathlib import Path

WORK = Path(sys.argv[2]).resolve() / "kindstest"
shutil.rmtree(WORK, ignore_errors=True)
os.environ["LANES_HOME"] = str(WORK / "home")
os.environ["LANES_DB"] = str(WORK / "home" / "lanes.db")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import tobin
tobin.APP_TREES = ("AppData/Local/Programs", "AppData/Roaming/Microsoft", "AppData/Local/Microsoft")
import convert, recorder
from PIL import Image

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info != "" and not ok else ""), flush=True)


def go(path, to):
    convert.remove()
    convert.add([str(path)])
    convert.set_to(convert.state()["rows"][0]["id"], to)
    why = convert.start()
    end = time.time() + 40
    while convert._S["running"] and time.time() < end:
        time.sleep(.02)
    return {**convert.state()["rows"][0], "why": why}


D = WORK / "in"
D.mkdir(parents=True)
im = Image.linear_gradient("L").resize((600, 300)).convert("RGB")
ex = Image.Exif()
ex[0x010F] = "Made-up camera"
im.save(D / "photo.jpg", exif=ex)
for to in convert.OUT["image"]:
    r = go(D / "photo.jpg", to)
    ok = r["state"] == "done"
    if ok and to != "PDF":
        with Image.open(r["out"]) as o:
            o.load()
            ok = o.size == ((256, 256) if to == "ICO" else (600, 300))
    check(f"picture to {to}", ok, r)
check("hidden details stay by default", Image.open(go(D / "photo.jpg", "WebP")["out"]).getexif().get(0x010F) == "Made-up camera")
convert.set_option("clean", True)
check("and go when asked", not len(Image.open(go(D / "photo.jpg", "WebP")["out"]).getexif()) and not len(Image.open(go(D / "photo.jpg", "JPG")["out"]).getexif()))
convert.set_option("clean", False)
Image.new("RGB", (3000, 1000), "teal").save(D / "wide.png")
convert.set_option("side", 1280)
check("a size limit keeps the shape", Image.open(go(D / "wide.png", "JPG")["out"]).size == (1280, 427))
check("and leaves smaller ones", Image.open(go(D / "photo.jpg", "PNG")["out"]).size == (600, 300))
convert.set_option("side", 0)
check("a made-up size is refused", convert.set_option("side", 77) != "" and convert.options()["side"] == 0)

tool = recorder.ffmpeg()
if tool:
    subprocess.run([tool, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1440x810:r=24:d=1", "-f", "lavfi", "-i", "sine=440:d=1", "-metadata", "title=Secret title", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(D / "film.mp4")], check=True)
    for to in convert.OUT["video"]:
        r = go(D / "film.mp4", to)
        i = convert._about(tool, r["out"]) if r["out"] else {}
        check(f"film to {to}", r["state"] == "done" and (to in convert.SOUNDS or i["v"]) and (to == "GIF" or i["a"]) and (to in convert.SOUNDS) == (not i["v"]), (r, i))
    wav = go(D / "film.mp4", "WAV")["out"]
    for to in convert.OUT["audio"]:
        r = go(wav, to)
        check(f"sound to {to}", r["state"] == "done" and convert._about(tool, r["out"])["a"], r)
    convert.set_option("side", 1280)
    convert.set_option("clean", True)
    r = go(D / "film.mp4", "MP4")
    said = subprocess.run([tool, "-hide_banner", "-i", r["out"]], stderr=subprocess.PIPE).stderr.decode("utf-8", "replace")
    check("a film gets the size limit and loses its details", "1280x720" in said and "Secret title" not in said, said[-900:])
else:
    print("SKIP no ffmpeg on this PC")
check("nothing half-made is left", not list(D.glob("*lanes-part*")))
print(f"{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
