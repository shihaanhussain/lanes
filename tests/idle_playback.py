"""Windows playback benchmark. Run only with no other media session active.

Play generated silence in a dedicated MediaPlayer, then run the strict Windows
media and CPU gate. The test changes neither system volume nor existing players.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import wave
import uuid

ROOT = Path(__file__).resolve().parents[1]
PLAYER = r"""
$ErrorActionPreference = 'Stop'
$player = [Windows.Media.Playback.MediaPlayer,Windows.Media.Playback,ContentType=WindowsRuntime]::new()
try {
    $player.Volume = 0
    $player.IsLoopingEnabled = $true
    $source = [Windows.Media.Core.MediaSource,Windows.Media.Core,ContentType=WindowsRuntime]::CreateFromUri([Uri]::new($env:LANES_WAV_TEST))
    $item = [Windows.Media.Playback.MediaPlaybackItem,Windows.Media.Playback,ContentType=WindowsRuntime]::new($source)
    $properties = $item.GetDisplayProperties()
    $properties.Type = [Windows.Media.MediaPlaybackType,Windows.Media,ContentType=WindowsRuntime]::Music
    $properties.MusicProperties.Title = $env:LANES_EXPECT_TITLE
    $item.ApplyDisplayProperties($properties)
    $player.Source = $item
    $player.Play()
    [void][Console]::ReadLine()
} finally {
    $player.Pause()
    $player.Dispose()
}
"""


async def sessions():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    manager = await Manager.request_async()
    return len(manager.get_sessions())


def main():
    if not __debug__:
        raise SystemExit("Run without optimization")
    sys.path[:0] = [str(ROOT), str(ROOT/"audio_vendor")]
    import quick
    if quick.run(sessions()):
        raise SystemExit("Another Windows player is present. No playback started.")
    with tempfile.TemporaryDirectory(prefix="lanes-playback-") as tmp:
        title = "Lanes QA " + uuid.uuid4().hex
        sample = Path(tmp)/(title + ".wav")
        with wave.open(str(sample), "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            wav.writeframes(bytes(32000 * 20))
        exe = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
        player = subprocess.Popen([exe, "-NoProfile", "-NonInteractive", "-Command", PLAYER],
                                  stdin=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW,
                                  env=dict(os.environ, LANES_WAV_TEST=sample.as_uri(), LANES_EXPECT_TITLE=title))
        try:
            for _ in range(40):
                if player.poll() is not None:
                    raise RuntimeError("Test player failed to start")
                status = quick.run(quick.media(None, None))
                if status.get("playing") and status.get("title") == title:
                    break
                time.sleep(.25)
            if (not status.get("playing") or status.get("title") != title
                    or quick.run(sessions()) != 1 or not status.get("source")):
                raise RuntimeError("Could not confirm a single playing Windows session")
            token = str(status["source"])
            print("Generated silence playing via Windows MediaPlayer", flush=True)
            options = sys.argv[1:] or ["1.25"]
            subprocess.run([sys.executable, "-B", str(ROOT/"tests/idle_scale.py"), *options,
                            "--require-playing"], env=dict(os.environ, LANES_EXPECT_MEDIA=token, LANES_EXPECT_TITLE=title),
                           cwd=ROOT, check=True, timeout=1500)
            if player.poll() is not None:
                raise RuntimeError("Test player exited early")
        finally:
            try:
                player.communicate(b"\n", timeout=10)
            except subprocess.TimeoutExpired:
                player.kill()
                player.wait(timeout=5)
                raise
        if player.returncode:
            raise RuntimeError("Test player returned an error")
    print("PASS silent player stopped and generated audio removed", flush=True)


if __name__ == "__main__":
    main()
