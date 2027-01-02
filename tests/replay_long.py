"""Optional real-time replay rollover check. Only a generated video source is allowed.

Run on Windows with python -B tests/replay_long.py [--seconds 120] [--high | --standard | --low-hd] and local FFmpeg/ffprobe.
No desktop, microphone, Windows process enumeration or normal Lanes profile.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import weakref

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
params = argparse.ArgumentParser(description=__doc__)
params.add_argument("--seconds", type=int, choices=(60, 120), default=60)
quality = params.add_mutually_exclusive_group()
quality.add_argument("--standard", action="store_true", help="Generate 1280x720 at 30 fps with the standard preset")
quality.add_argument("--low-hd", action="store_true", help="Generate 1280x720 at 15 fps with the low preset")
quality.add_argument("--high", action="store_true", help="Generate 1920x1080 at 30 fps, using the 4 Mbit/s preset")
options = params.parse_args()
SECONDS = options.seconds
if options.high:
    WIDTH, HEIGHT, FPS, QUALITY = 1920, 1080, 30, "high"
elif options.standard:
    WIDTH, HEIGHT, FPS, QUALITY = 1280, 720, 30, "standard"
else:
    WIDTH, HEIGHT = (1280, 720) if options.low_hd else (320, 180)
    FPS, QUALITY = 15, "low"
CAP_MIB = {"high":64, "standard":48, "low":32}[QUALITY] if SECONDS == 120 else (32 if options.high else 24)
FRAMES = FPS * SECONDS
# Mark a moving pattern white in the first minute and black thereafter.
SOURCE = (f"testsrc2=size={WIDTH}x{HEIGHT}:rate={FPS},"
          f"drawbox=x=0:y=0:w=48:h=48:color=white:t=fill:enable='lt(n,{FPS*60})',"
          f"drawbox=x=0:y=0:w=48:h=48:color=black:t=fill:enable='gte(n,{FPS*60})'")
INPUT = ["-re", "-f", "lavfi", "-i", SOURCE]


def trial(base, encoder, probe):
    import psutil
    import replay
    import dltools

    folder = base / "out"
    workers = []
    original_spawn = replay._spawn

    def generated_only(tool, args, *, saving=False):
        expected = "pipe:0" if saving else SOURCE
        if (tool != encoder or args.count("-i") != 1 or args[args.index("-i")+1] != expected
                or any(x in args for x in ("gdigrab", "desktop", "dshow"))
                or (not saving and (args[:len(INPUT)] != INPUT or "-an" not in args))):
            raise ValueError("Only generated video or the replay pipe is permitted")
        proc, release = original_spawn(tool, args, saving=saving)
        workers.append(proc)
        return proc, release

    def command(args, data=None):
        return subprocess.run(args, input=data, capture_output=True, check=True,
                              creationflags=subprocess.CREATE_NO_WINDOW, timeout=90).stdout

    def markers(args, data=None):
        # One luminance byte per decoded frame, inside the synthetic marker.
        return command([encoder, "-nostdin", "-v", "error", "-xerror", *args,
                        "-map", "0:v:0", "-vf", "crop=16:16:8:8,scale=1:1,format=gray",
                        "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1"], data)

    # Keep these guards in place until this standalone process exits.
    replay._spawn = generated_only
    replay._source = lambda *_: list(INPUT)
    replay._folder = lambda: folder
    replay._screen = lambda: ("fixture", WIDTH, HEIGHT)
    replay._protected = lambda: False
    dltools.find = lambda name: encoder if name == "ffmpeg" else None
    peak = pending_peak = 0
    first = None
    try:
        result = replay.start(SECONDS, lambda: True, QUALITY)
        assert result["active"], result
        session = replay._session
        # Observe only the two processes we own. This includes test overhead
        # and generating the frames, but excludes desktop capture and saving.
        processes = (psutil.Process(), psutil.Process(session.process.pid))
        def cpu_seconds():
            return sum(t.user + t.system for t in (proc.cpu_times() for proc in processes))

        def memory():
            totals = [proc.memory_info() for proc in processes]
            return sum(m.private for m in totals), sum(m.rss for m in totals)

        initial_private, initial_rss = memory()
        peak_private, peak_rss = initial_private, initial_rss
        baseline = cpu_seconds()
        samples = 0
        print(f"Generated {WIDTH}x{HEIGHT} at {FPS} fps, {QUALITY}, {CAP_MIB} MiB cap", flush=True)
        started = time.monotonic()
        checkpoint = 30
        while True:
            elapsed = time.monotonic() - started
            assert replay.active(), replay.status()
            with replay._lock:
                ring = session.ring
                count = len(ring.blocks)
                assert ring.size == sum(map(len, ring.blocks)) <= ring.limit == CAP_MIB * 1024**2
                assert len(ring.pending) <= replay._MAX_SECOND == 2 * 1024**2
                assert count <= SECONDS
                peak = max(peak, ring.size)
                pending_peak = max(pending_peak, len(ring.pending))
                if count and first is None:
                    first = ring.blocks[0]
            private, rss = memory()
            peak_private = max(peak_private, private)
            peak_rss = max(peak_rss, rss)
            samples += 1
            if elapsed >= checkpoint:
                print(f"{elapsed:.1f}s buffered {count}s, {ring.size} bytes", flush=True)
                checkpoint += 30
            if elapsed >= SECONDS + 62:
                break
            time.sleep(.2)
        cpu = cpu_seconds() - baseline
        elapsed = time.monotonic() - started
        assert cpu > 0 and samples > SECONDS and peak_private >= initial_private > 0 and peak_rss >= initial_rss > 0
        print(f"Python and encoder over {elapsed:.3f}s ({samples} samples), "
              f"{100*cpu/elapsed:.3f}% of one logical core, "
              f"private {initial_private/1e6:.3f} to {peak_private/1e6:.3f} MB peak, "
              f"resident {initial_rss/1e6:.3f} to {peak_rss/1e6:.3f} MB peak", flush=True)
        assert not folder.exists()
        assert count == SECONDS and first
        old_ring = weakref.ref(ring)
        byte_limit = ring.limit
        del ring
        result = replay.save(SECONDS)
        assert result["path"], result
        clip = Path(result["path"])
        assert clip.parent == folder and clip.is_file() and list(folder.iterdir()) == [clip]
        assert 0 < clip.stat().st_size <= byte_limit + 1048576
    finally:
        replay.shutdown()

    assert not replay.busy() and not replay.active() and replay.status()["buffered"] == 0
    assert old_ring() is None, "The original replay ring is still referenced"
    assert not session.ring.blocks and not session.ring.pending and not session.pending_save
    assert len(workers) == 2 and all(p.poll() is not None for p in workers)
    metadata = json.loads(command([probe, "-v", "error", "-show_streams", "-of", "json", str(clip)]))
    stream, = metadata["streams"]
    assert stream["codec_type"] == "video" and int(stream["nb_frames"]) == FRAMES
    assert (stream["width"], stream["height"]) == (WIDTH, HEIGHT)
    assert stream["codec_name"] == "h264" and stream["r_frame_rate"] == f"{FPS}/1"
    assert abs(float(stream["duration"]) - SECONDS) < .01
    original = markers(["-f", "h264", "-i", "pipe:0"], first)
    saved = markers(["-i", str(clip)])
    assert len(original) == FPS and min(original) > 220
    assert len(saved) == FRAMES and max(saved) < 35
    print(f"PASS {len(saved)} frames, {stream['duration']}s, silent MP4 {clip.stat().st_size} bytes. "
          f"First minute evicted. Sampled peaks {peak} buffered and {pending_peak} pending bytes. "
          "Encoder and writer exited, buffers released.")


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Enable Python assertions to run this check")
    tools = [shutil.which(name) for name in ("ffmpeg", "ffprobe")]
    if not all(tools):
        sys.exit("This optional test requires local FFmpeg and ffprobe")
    for key in list(os.environ):
        if key.upper() == "FFREPORT":
            del os.environ[key]
    with tempfile.TemporaryDirectory(prefix="lanes-replay-long-") as tmp:
        base = Path(tmp).resolve()
        os.environ.update(LANES_HOME=tmp, LANES_DB=str(base/"test.db"), APPDATA=tmp, LOCALAPPDATA=tmp)
        trial(base, *tools)
    assert not base.exists()
    print("PASS temporary profile and generated clip removed")
