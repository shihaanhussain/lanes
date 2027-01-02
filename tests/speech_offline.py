"""Windows-only integration test of the dictation worker using synthetic in-memory audio."""
from pathlib import Path
import sys
import os
import subprocess
import threading
import time

import psutil
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import speech_dictation as speech

# Supply raw PCM to the recognizer. No input or output device, file or network.
_AUDIO = r"""
        $memory = [IO.MemoryStream]::new()
        $format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,
            [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
            [System.Speech.AudioFormat.AudioChannel]::Mono)
        $voice = [System.Speech.Synthesis.SpeechSynthesizer]::new()
        try {
            $voice.SetOutputToAudioStream($memory, $format)
            $voice.Speak('PHRASE')
            $voice.SetOutputToNull()
        } finally { $voice.Dispose() }
        $memory.Write((New-Object byte[] 64000), 0, 64000)
        $memory.Position = 0
        $engine.SetInputToAudioStream($memory, $format)
"""
_SILENCE = r"""
        $memory = [IO.MemoryStream]::new((New-Object byte[] 320000))
        $format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,
            [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
            [System.Speech.AudioFormat.AudioChannel]::Mono)
        $engine.SetInputToAudioStream($memory, $format)
"""


def fixture(audio):
    target = "$engine.SetInputToDefaultAudioDevice()"
    script = speech._SCRIPT.replace(target, audio)
    if script == speech._SCRIPT or "DefaultAudioDevice" in script or not __debug__:
        raise RuntimeError("No microphone permitted in this test")
    with patch.object(speech, "_SCRIPT", script):
        return speech.Dictation().listen()


# The worker signals readiness on disk only in this synthetic lifecycle test.
# It has no speech or recording code and self-expires if job setup regresses.
_HOLD = """
if ([Console]::ReadLine() -ne 'listen') { exit 1 }
[IO.File]::WriteAllText($env:WRITE_READY, [string]$PID)
Start-Sleep -Seconds 30
"""


def waiting(path):
    service = speech.Dictation()
    replies = []
    with patch.dict(os.environ, WRITE_READY=str(path)), patch.object(speech, "_SCRIPT", _HOLD):
        worker = threading.Thread(target=lambda: replies.append(service.listen()), daemon=True)
        worker.start()
        for _ in range(200):
            if path.exists() and path.stat().st_size:
                break
            time.sleep(.025)
        else:
            service.cancel()
            raise AssertionError("Worker did not start")
        child = psutil.Process(int(path.read_text()))
        assert child.ppid() == os.getpid()
        if "--owner" in sys.argv:
            print(child.pid, flush=True)
            sys.stdin.readline()
            os._exit(0)
        assert service.cancel()
        worker.join(3)
        assert not worker.is_alive() and not child.is_running()
        assert replies == [speech._error("cancelled")]
        print("PASS cancellation confirmed worker exit and discarded reply")


def lifecycle():
    import tempfile
    with tempfile.TemporaryDirectory() as root:
        waiting(Path(root)/"ready")
        with subprocess.Popen([sys.executable, "-B", __file__, "--owner", str(Path(root)/"second")],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as owner:
            child = psutil.Process(int(owner.stdout.readline()))
            assert child.ppid() == owner.pid
            owner.communicate("exit", timeout=5)
            assert owner.returncode == 0
            child.wait(3)
            assert not child.is_running()
            print("PASS unexpected owner exit also ended its waiting child")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    if "--owner" in sys.argv:
        waiting(Path(sys.argv[-1]))
        raise AssertionError("Owner returned")
    lifecycle()
    reply = fixture(_SILENCE)
    print("Silence", reply)
    assert reply == speech._error("silent")
    for phrase in ("Please check the weather today", "Open the window", "Thank you very much"):
        result = fixture(_AUDIO.replace("PHRASE", phrase))
        print(phrase, result)
        assert result["ok"] and result["text"].casefold().rstrip(".") == phrase.casefold()
