"""Opt-in CPU and rollover trial using a synthetic 1080p source, never desktop capture."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from idle_metrics import measure


def trial(folder, quality):
    fps = 15 if quality == "low" else 30
    source = f"testsrc2=size=1920x1080:rate={fps}"
    import replay
    original = replay._spawn
    replay._folder = lambda: folder / "out"
    replay._protected = lambda: False
    replay._screen = lambda: ("fixture",1920,1080)
    replay._source = lambda screen, *unused: ["-re", "-f", "lavfi", "-i", source]

    def synthetic_only(tool, args, *, saving=False):
        safe = "pipe:0" if saving else source
        if args.count("-i")!=1 or args[args.index("-i")+1]!=safe or "gdigrab" in args or "desktop" in args:
            raise ValueError("Only a generated source or the encoder pipe is allowed")
        return original(tool, args, saving=saving)

    replay._spawn = synthetic_only
    try:
        state = replay.start(15, lambda: True, quality=quality)
        assert state["active"], state["why"]
        measure(f"Synthetic 1080p replay {quality}, including frame generation", 18)
        state = replay.status()
        print("Buffered seconds", state["buffered"], flush=True)
        assert state["buffered"] == 15, state
        assert not list(folder.rglob("*.mp4"))
        saved = replay.save(4)
        clip = Path(saved["path"])
        assert clip.is_file() and clip.parent == folder/"out", saved
        size = clip.stat().st_size
        t = time.monotonic()
        replay.stop()
        print("Stopped in", round(time.monotonic()-t,3),"seconds", flush=True)
        assert not replay.busy()
        result = subprocess.run([shutil.which("ffmpeg"),"-v","error","-xerror","-i",str(clip),
                                 "-map","0:v","-progress","pipe:1","-f","null","-"],
                                capture_output=True, text=True, check=True, timeout=15)
        frames = [int(v.split("=")[1]) for v in result.stdout.splitlines() if v.startswith("frame=")]
        assert frames[-1] == 4 * fps, frames
        assert list(clip.parent.iterdir())==[clip]
        print("PASS 15s rollover, 4s clip,", size,"bytes,",frames[-1],"frames decoded and stopped")
    finally:
        replay.shutdown()


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(LANES_HOME=tmp, LANES_DB=str(Path(tmp)/"test.db"))
        trial(Path(tmp), sys.argv[1] if len(sys.argv)>1 else "low")
