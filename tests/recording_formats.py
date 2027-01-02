"""End-to-end offline audio acceptance with generated speech and temporary files."""
from pathlib import Path
import hashlib
import os
import subprocess
import sys
import tempfile
import time
import wave


def digest(source):
    with source.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def main():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        os.environ.update(LANES_HOME=folder, LANES_DB=str(root/"test.db"))
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import recorder
        from recording_input import load_audio, RecordingError
        from speech_dictation import Dictation, _PS
        fixture = root / "voice.wav"
        command = """
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Speech
$voice=[System.Speech.Synthesis.SpeechSynthesizer]::new()
try {
    $format=[System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,
        [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
        [System.Speech.AudioFormat.AudioChannel]::Mono)
    $voice.SetOutputToWaveFile($env:LANES_FIXTURE, $format)
    $voice.Speak('Please check the weather today')
} finally { $voice.Dispose() }
"""
        subprocess.run([_PS,"-NoProfile","-NonInteractive","-Command",command],
                       env=dict(os.environ, LANES_FIXTURE=str(fixture)), timeout=12, check=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        tool = recorder.ffmpeg()
        if not tool:
            raise RuntimeError("Five-format acceptance needs installed FFmpeg")
        with wave.open(str(fixture)) as src:
            samples = src.readframes(src.getnframes())
        for ext in ("wav", "mp3", "m4a", "flac", "ogg", 900, 1800, 3600):
            if isinstance(ext, int):
                source = root / f"last phrase at {ext} seconds.wav"
                bits = 8 if ext == 3600 else 16
                phrase = bytes((high + 128) % 256 for high in samples[1::2]) if bits == 8 else samples
                silence = b"\x80" if bits == 8 else b"\0"
                second = silence * (16000 * (bits // 8))
                with wave.open(str(source),"wb") as dst:
                    dst.setparams((1,bits // 8,16000,0,"NONE","not compressed"))
                    for _ in range(ext - 10):
                        dst.writeframesraw(second)
                    dst.writeframes(silence * (10 * len(second) - len(phrase)) + phrase)
                assert source.stat().st_size == ext * len(second) + 44 <= 64 * 1024**2
            else:
                source = fixture.with_suffix("." + ext)
            if not source.exists():
                subprocess.run([tool,"-nostdin","-v","error","-i",str(fixture),str(source)],
                               check=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
            before = digest(source)
            started = time.monotonic()
            pcm = load_audio(str(source),lambda:True)
            decoded = time.monotonic()
            result = Dictation().transcribe(pcm)
            done = time.monotonic()
            del pcm
            assert digest(source) == before
            print(ext, "decode %.3f s, recognize %.3f s" % (decoded-started, done-decoded), result,flush=True)
            assert result["ok"]
            transcript = result["text"].lower().rstrip(".")
            if ext == 3600:
                # 8-bit WAV fits in 64 MiB. Its last words prove the tail
                # reached Windows even if quantization changes recognition.
                assert transcript.endswith("check the weather today")
            else:
                assert transcript == "please check the weather today"
        # Exercise multiple utterances across the file, including the final minute.
        spaced = root / "spaced.wav"
        with wave.open(str(spaced),"wb") as dst:
            dst.setparams((1,2,16000,0,"NONE","not compressed"))
            minute = bytes(32000) + samples + bytes(59*32000 - len(samples))
            for _ in range(30):
                dst.writeframes(minute)
        started = time.monotonic()
        result = Dictation().transcribe(load_audio(str(spaced),lambda:True))
        count = result["text"].casefold().count("please check the weather today")
        print("Recognized",count,"of 30 spaced phrases in %.3f s" % (time.monotonic()-started),flush=True)
        assert result["ok"] and count == 30
        # Lossless encoding gives an exact sample-count boundary. Put speech
        # in the last seconds and pass all 115.2 MB to the local recognizer.
        for frames in (900*16000, 1800*16000, 3600*16000, 3600*16000 + 1):
            source = root / f"boundary-{frames}.flac"
            delay = frames - len(samples)//2 - 16000
            subprocess.run([tool, "-nostdin", "-v", "error", "-i", str(fixture),
                            "-af", f"adelay={delay}S,apad,atrim=end_sample={frames}",
                            str(source)], check=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
            before = digest(source)
            started = time.monotonic()
            try:
                decoded = load_audio(str(source),lambda:True)
            except RecordingError as exc:
                assert frames > 3600*16000 and "60 minutes" in str(exc), str(exc)
            else:
                assert frames <= 3600*16000 and sum(map(len, decoded.chunks)) == frames*2
                if frames == 3600*16000:
                    ready = time.monotonic()
                    result = Dictation().transcribe(decoded)
                    print("3600 FLAC decode %.3f s, recognize %.3f s" %
                          (ready-started, time.monotonic()-ready), result, flush=True)
                    assert result["ok"] and result["text"].lower().rstrip(".") == "please check the weather today"
                del decoded
            assert digest(source) == before
        print("PASS compressed 900, 1800 and 3600 seconds, one excess frame rejected")
        # A higher sample rate hits the byte cap before the duration cap.
        cap = 64 * 1024**2
        sized = root / "byte limit.wav"
        with wave.open(str(sized),"wb") as dst:
            dst.setparams((1,2,24000,0,"NONE","not compressed"))
            block = bytes(1024**2)
            for _ in range(63):
                dst.writeframesraw(block)
            dst.writeframes(block[44:])
        assert sized.stat().st_size == cap and len(load_audio(str(sized),lambda:True).chunks[0]) == cap-44
        with sized.open("ab") as stream:
            stream.write(b"\0")
        try:
            load_audio(str(sized),lambda:True)
        except RecordingError as exc:
            assert "64 MiB" in str(exc), str(exc)
        else:
            raise AssertionError("Accepted a file above 64 MiB")
        print("PASS 64 MiB, one excess byte rejected")
        print("PASS five formats, speech at end of 900, 1800 and 3600 seconds and unchanged inputs")


if __name__ == "__main__":
    main()
