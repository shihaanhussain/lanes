"""The recorder without recording anything: the ways it can record, its settings, and stills from made-up videos.
Usage: py recorder_test.py <lanes dir> <work dir>"""
import io, os, shutil, subprocess, sys, time
from pathlib import Path

WORK = Path(sys.argv[2]) / "recordertest"
shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True)
os.environ["LANES_HOME"] = str(WORK / "home")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import recorder, shots
from PIL import Image

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info != "" and not ok else ""))


shots.folder = lambda: WORK / "Lanes"
screen = (0, 0, 3840, 2160)
w = recorder.ways((100, 50, 741, 411), screen, (0, 1, False), 60)
check("the graphics card's own encoder comes first", next(iter(w)) == "card nvenc" and "output_idx=1" in w["card nvenc"][5])
check("sizes are even", "video_size=640x360" in w["card nvenc"][5], w["card nvenc"][5])
check("a way that works on any PC comes last", list(w)[-1] == "plain x264")
check("an area over two screens, a turned screen or an unknown card use the plain way",
      all(all(k.startswith("plain") for k in recorder.ways(b, screen, o, 60)) for b, o in (((3800, 0, 3900, 100), (0, 0, False)), ((0, 0, 100, 100), (0, 0, True)), ((0, 0, 100, 100), None))))
check("settings start sensibly", recorder.options() == {"kind": "mp4", "sound": True, "mic": False, "fps": 60})
check("a wrong setting is refused", recorder.set_option("fps", 999) and recorder.set_option("nope", 1) and recorder.options()["fps"] == 60)
recorder.set_option("kind", "gif")
check("a setting is kept", recorder.options()["kind"] == "gif")
shots.busy[0] = lambda: True
check("nothing records during a game", "game" in recorder.start("area") and "game" in recorder.every_scene() if recorder._FILM["path"] else "game" in recorder.start("area"))
shots.busy[0] = lambda: False
real, recorder.ffmpeg = recorder.ffmpeg, lambda: ""
check("without ffmpeg it says so", "ffmpeg" in recorder.start("screen") and not recorder.state()["ready"] and "ffmpeg" in recorder.film("x.mp4")["error"])
recorder.ffmpeg = real
check("the sharpest moment of each scene", recorder.scenes([(0, 0, 5), (.25, 1, 3), (.5, 40, 9), (.75, 2, 0), (1, 1, 4)]) == [.25, 1])
check("a black scene gives nothing", recorder.scenes([(0, 0, 0), (.25, 0, 0)]) == [])
check("stop with nothing under way", recorder.stop() is False)

tool = recorder.ffmpeg()
if not tool:
    print("SKIP stills: ffmpeg isn't on this PC")
else:
    v = WORK / "three scenes.mp4"
    make = lambda *a: subprocess.run([tool, "-v", "error", "-y", *a], check=True, creationflags=0x08000000)
    make("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=2", "-f", "lavfi", "-i", "mandelbrot=s=1280x720:r=30", "-f", "lavfi", "-i", "smptehdbars=s=1280x720:r=30:d=2",
         "-filter_complex", "[1]trim=duration=2,setpts=PTS-STARTPTS[m];[0][m][2]concat=n=3", "-pix_fmt", "yuv420p", str(v))
    f = recorder.film(str(v))
    check("a video opens", (f["w"], f["h"], f["fps"], f["hdr"], round(f["secs"])) == (1280, 720, 30.0, False, 6), f)
    name, why = recorder.save_still(3)
    im = Image.open(shots.folder() / name) if name else None
    check("a still is full size", im and im.size == (1280, 720) and shots.NAME.match(name), why)
    check("the very end still has a picture", recorder.save_still(99)[0])
    one, two = recorder.look(1), recorder.look(1 + 1 / 30)
    check("the next frame is another frame", one.startswith("data:image/jpeg") and one != two)
    check("a small copy for the list", recorder.still_jpeg(str(v), 0, 300)[:2] == b"\xff\xd8")
    check("every scene starts", recorder.every_scene() == "")
    end = time.time() + 40
    while recorder.film()["busy"] and time.time() < end:
        time.sleep(.1)
    f = recorder.film()
    check("one still per scene", len(f["saved"]) == 3 and not f["error"], f)
    hdr = WORK / "hdr.mkv"
    make("-f", "lavfi", "-i", "testsrc2=s=640x360:r=24:d=1", "-vf", "format=yuv444p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv,zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt2020:t=smpte2084:m=bt2020nc:r=tv,format=yuv420p10le", "-c:v", "libx265", "-x265-params", "log-level=none",
         "-color_primaries", "bt2020", "-color_trc", "smpte2084", "-colorspace", "bt2020nc", str(hdr))
    f = recorder.film(str(hdr))
    name, why = recorder.save_still(.5) if f["name"] else ("", f["error"])
    check("HDR becomes normal colours", f.get("hdr") and name and max(hi for _, hi in Image.open(shots.folder() / name).convert("RGB").getextrema()) > 120, why)
    bad = WORK / "not a video.mp4"
    bad.write_bytes(b"MZ" * 500)
    check("something that isn't a video is refused", recorder.film(str(bad))["error"] and recorder.save_still(0)[1])
    class Made:  # a finished sound file; Lanes started listening half a second before the first picture
        t0 = 100.0
        path = ""

        def stop(self, when):
            return True
    take = recorder.Take({"ffmpeg": tool, "out": str(WORK / "both.mp4"), "box": [0, 0, 640, 360], "kind": "mp4"})
    take.work.mkdir()
    make("-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=2", str(take.work / "picture.mkv"))
    for n, hz in (("sound", 440), ("mic", 880)):
        s = Made()
        s.path = str(take.work / f"{n}.mka")
        make("-f", "lavfi", "-i", f"sine=f={hz}:d=4", "-ac", "2", "-c:a", "flac", s.path)
        take.sounds.append(s)
    take.t0, take.proc = 100.5, subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE, text=True, creationflags=0x08000000)
    why = take.finish()
    take.clean()
    loud = lambda hz: float(subprocess.run([tool, "-hide_banner", "-i", str(take.out), "-af", f"bandpass=f={hz}:w=60,volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr.split("max_volume: ")[1].split()[0])
    check("PC sound and microphone end up in one video", not why and abs(recorder.info(tool, take.out)["secs"] - 2) < .1 and loud(440) > -30 and loud(880) > -30 and loud(3000) < -40, why)
    check("nothing is left behind", not take.work.exists())
print(f"{sum(results)}/{len(results)}")
sys.exit(not all(results))
