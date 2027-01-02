"""Replay tests. Never open a desktop device. The only allowed input is testsrc2."""
from contextlib import ExitStack
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import Mock, patch

sys.path.insert(0, sys.argv[1])
import dltools
import lanes
import recorder
import replay as r


def wait(check, seconds=6):
    end = time.monotonic() + seconds
    while not check():
        if time.monotonic() > end:
            raise AssertionError(r.status())
        time.sleep(.03)


# A blocked save must not hold up the capture kill path.
stalled = r._Session(15,lambda:True,"low")
stalled.process = Mock()
stalled.process.poll.return_value = None
killed = threading.Event()
stalled.process.kill.side_effect = killed.set
probe = threading.Thread(target=stalled.watchdog,daemon=True)
try:
    with r._lock:
        probe.start()
        assert killed.wait(2) and stalled.stop.is_set(), "capture waited for a stalled writer"
finally:
    probe.join(3)
assert not probe.is_alive()
print("PASS expired guard stops capture independently of the save lock")

# No user settings, monitors, live process data, sound or real capture.
assert not r.active() and not r.busy()
assert "-video_size" in r._source(("display", 1920, 1080))
args = r._capture(("display", 1920, 1080))
assert "1920x1080" in args and "desktop" in args and "-an" in args
assert args.count("-i") == 1 and args[args.index("-vf") + 1].startswith("scale=1280:720:")
for name in ["valorant.exe", "cs2.exe", "faceitclient.exe", "EasyAntiCheat.exe", "BEService.exe", ""]:
    with patch.object(lanes, "_snapshot", return_value={10:(name,0,0)}):
        assert r._protected()
with patch.object(lanes, "_snapshot", return_value={}):
    assert r._protected()
# Segment boundaries may be split between arbitrary reads. Oldest data must drop.
ring = r._Ring(15)
def group(n):
    return r._BOUNDARY + bytes([n]) + (r._AUD + b"\x30") * 14
for i in range(20):
    for byte in group(i):
        ring.feed(bytes([byte]))
assert list(ring.blocks) == [group(i) for i in range(4,19)]
with patch.object(ring, "limit", len(group(0))*2):
    ring.feed(group(20))
    assert list(ring.blocks) == [group(18),group(19)]
for preset, cap in (("low", 32), ("standard", 48), ("high", 64)):
    long = r._Ring(120, preset)
    assert long.limit == cap * 1024**2
    for i in range(123):
        long.feed(r._BOUNDARY + bytes([i]) + (r._AUD + b"0") * (long.fps - 1))
    assert len(long.blocks) == 120 and long.blocks[0][len(r._BOUNDARY)] == 2
    assert r._Ring(60, preset).limit == (32 if preset == "high" else 24) * 1024**2
for bad in (r._BOUNDARY*2, b"x"*(r._MAX_SECOND+1)):
    try:
        r._Ring(15).feed(bad)
    except ValueError:
        pass
    else:
        raise AssertionError("Unsafe buffer accepted")
print("PASS passive default, source policy, game guard and bounded frame chunks")

def synthetic(screen, fps=15):
    return ["-re", "-f", "lavfi", "-i", f"testsrc2=size=320x180:rate={fps}"]

with tempfile.TemporaryDirectory() as root, ExitStack() as stack:
    folder = Path(root) / "Videos" / "Lanes"
    stack.enter_context(patch.object(r, "_folder", return_value=folder))
    stack.enter_context(patch.object(r, "_source", synthetic))
    monitor = stack.enter_context(patch.object(r, "_screen", return_value=("fake", 320, 180)))
    game = stack.enter_context(patch.object(lanes, "_snapshot", return_value={1:("desktop.exe",0,0)}))
    stack.callback(r.shutdown)
    tool = dltools.find("ffmpeg")
    with patch.object(r, "_spawn") as spawned, patch.object(dltools, "find", return_value="C:/test/ffmpeg.exe"):
        for seconds in (True, -1, 5, 0, "15", 121, None):
            assert not r.start(seconds, lambda: True)["active"]
        for quality in (1, None, {}, "invalid"):
            assert not r.start(15, lambda: True, quality)["active"]
        assert not r.start(15, lambda: False)["active"]
        with patch.dict(recorder._S, state="picking"):
            assert not r.start(30, lambda: True)["active"]
        with patch.object(dltools, "find", return_value=None):
            assert "FFmpeg" in r.start(60, lambda: True)["why"]
        spawned.assert_not_called()
    if not tool:
        print("SKIP local FFmpeg unavailable")
        raise SystemExit()
    original = r._spawn
    def checked(tool, args, *, saving=False):
        assert "gdigrab" not in args and "desktop" not in args and "dshow" not in args
        assert args[args.index("-i")+1] in (("pipe:0",) if saving else
                                            ("testsrc2=size=320x180:rate=15","testsrc2=size=320x180:rate=30"))
        return original(tool, args, saving=saving)
    stack.enter_context(patch.object(r, "_spawn", checked))
    # If a native safety probe stalls, the pipe reader must drop the buffer
    # independently, without waiting for the next monitor poll.
    blocked, release = threading.Event(), threading.Event()
    def stuck_guard():
        if r._session.process is not None:
            blocked.set()
            release.wait(10)
        return True
    try:
        assert r.start(15, stuck_guard)["active"]
        assert blocked.wait(2)
        wait(lambda: not r.active(), 4)
        assert r.status()["buffered"] == 0
    finally:
        release.set()
        r.stop()
    print("PASS stalled safety poll discarded the buffer")

    assert r.start(15, lambda: True)["active"], r.status()
    assert not folder.exists()
    assert r.start(15, lambda: True)["why"]
    with patch.object(recorder, "_run") as ordinary, patch.object(recorder, "ffmpeg", return_value=tool), \
            patch.object(recorder.shots, "busy", [lambda:False]):
        assert "instant replay" in recorder.start("screen")
        ordinary.assert_not_called()
    wait(lambda:r.status()["buffered"]>=2)
    assert not folder.exists()
    for bad in (False, 0, 16, "1"):
        assert not r.save(bad)["path"]
    with patch.object(shutil, "disk_usage", return_value=shutil._ntuple_diskusage(0,0,0)):
        assert not r.save(1)["path"] and r.active()
    saved = r.save(2)
    assert saved["path"], saved
    clip = Path(saved["path"])
    assert clip.parent == folder
    original_bytes = clip.read_bytes()
    with patch.object(r.time, "strftime", return_value=clip.stem), patch.object(r.secrets, "token_hex", return_value=""):
        assert not r.save(1)["path"]
    assert clip.read_bytes() == original_bytes and list(folder.iterdir()) == [clip]
    probe = shutil.which("ffprobe")
    if probe:
        streams = json.loads(subprocess.check_output(
            [probe,"-v","error","-show_streams","-of","json",str(clip)],
            creationflags=subprocess.CREATE_NO_WINDOW, timeout=8))["streams"]
        assert len(streams) == 1 and streams[0]["codec_type"] == "video"
        assert streams[0]["nb_frames"] == "30" and abs(float(streams[0]["duration"])-2)<.01
    else:
        print("SKIP replay stream metadata requires ffprobe")
    raw = subprocess.check_output([tool,"-v","error","-nostdin","-xerror","-i",str(clip),
                                   "-f","rawvideo","-pix_fmt","gray","pipe:1"],
                                  creationflags=subprocess.CREATE_NO_WINDOW,timeout=8)
    assert len(raw) == 320*180*30
    print("PASS synthetic MP4, 30 decoded video frames, two seconds, low space and recording exclusion")
    proc = r._session.process
    game.return_value = {11:("Faceit.exe",0,0)}
    wait(lambda:not r.busy())
    assert proc.poll() is not None and not r.status()["buffered"] and r.status()["why"]
    game.return_value = {1:("desktop.exe",0,0)}
    assert r.start(30, lambda: True)["active"]
    monitor.return_value = ("changed", 320, 180)
    wait(lambda:not r.busy())
    assert r.start(60, lambda: True)["active"]
    wait(lambda:r.status()["buffered"]>=1)
    entered, release, result = threading.Event(), threading.Event(), []
    original_write = r._write
    retained = []
    def delayed(*args):
        retained.append(args[1])
        entered.set()
        release.wait(3)
        return original_write(*args)
    with patch.object(r,"_write",delayed):
        saving = threading.Thread(target=lambda:result.append(r.save(1)))
        saving.start()
        assert entered.wait(2) and r.status()["busy"] and not r.save(1)["path"]
        stopping = threading.Thread(target=r.stop)
        stopping.start()
        wait(lambda:not r.active())
        try:
            assert retained == [[]], "cancelled writer retained buffered video"
        finally:
            release.set()
        saving.join(4)
        stopping.join(4)
        assert result and not result[0]["path"] and not r.busy()
        assert list(folder.iterdir()) == [clip]
    for preset, size, bitrate in [("standard","1280:720","3M"),("high","1920:1080","4M")]:
        args = r._capture(("fake",3840,2160), preset)
        assert args[args.index("-vf")+1].startswith("scale="+size+":")
        assert args[args.index("-b:v")+1] == bitrate
        assert r.start(15, lambda: True, preset)["quality"] == preset
        wait(lambda:r.status()["buffered"]>=1)
        saved = r.save(1)
        assert saved["path"] and saved["quality"] == preset
        r.stop()
        raw = subprocess.check_output([tool,"-v","error","-nostdin","-xerror","-i",saved["path"],
                                       "-f","rawvideo","-pix_fmt","gray","pipe:1"],
                                      creationflags=subprocess.CREATE_NO_WINDOW,timeout=8)
        assert len(raw)==320*180*30
    print("PASS both 30 FPS presets, no upscaling and 30 decoded frames per second")
    assert r.start(15, lambda:True)["active"]
    r.shutdown()
    assert not r.busy() and not r.start(15,lambda:True)["active"]
    print("PASS game/display change, stop while saving, cleanup, shutdown and no restart")
