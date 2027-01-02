"""WAV validation, isolation and synthetic offline recognition. Never reads devices."""
from pathlib import Path
import io
import struct
import subprocess
import sys
import threading
import time
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import speech_dictation as speech
import speech_recording as recording


def wav(samples, rate=16000, bits=16, channels=1):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as f:
        f.setparams((channels, bits // 8, rate, 0, "NONE", "NONE"))
        f.writeframes(samples)
    return buf.getvalue()


def riff(body):
    return b"RIFF" + struct.pack("<I", len(body) + 4) + b"WAVE" + body


def change(raw, index, value):
    return raw[:index] + value + raw[index + len(value):]


service = speech.Dictation()
silent = wav(bytes(16000 * 2 * 3))
with patch.object(speech, "_PS", Path("must-not-run")), patch.object(subprocess, "Popen") as launch:
    for bad in (None, "private.wav", b"", b"not a wave", bytearray(silent),
                silent[:-1], silent + b"X", change(silent, 8, b"nope"),
                change(silent, 20, b"\x03"), change(silent, 22, b"\x00"),
                change(silent, 28, b"\x01"), change(silent, 32, b"\x04"),
                change(silent, 40, bytes(4)), change(silent, 40, b"\xff" * 4),
                riff(silent[12:] + silent[36:]), riff(silent[12:36] + silent[12:]),
                riff(silent[12:36] + b"data\x01\x00\x00\x00X"),
                wav(bytes(6), channels=3), wav(bytes(6), bits=24), wav(bytes(10), rate=7777)):
        assert service.transcribe(bad) == speech._error("format")
    assert service.transcribe(silent, lambda: False) == speech._error("file_cancelled")
    with patch.object(recording, "MAX_BYTES", len(silent)-1):
        assert service.transcribe(silent) == speech._error("size")
    assert service.transcribe(wav(bytes(3600 * 8000 + 1), 8000, 8)) == speech._error("duration")
    full = wav(bytes(3600 * 8000), 8000, 8)
    assert not isinstance(recording.prepare(full), str)
    assert recording.MAX_BYTES == 64 * 1024**2
    assert recording.TIMEOUT == 3630
    assert "60 minutes" in speech._error("duration")["error"]
    assert "36,000 UTF-16 units" in speech._error("length")["error"]
    launch.assert_not_called()
for rate, bits, channels in ((8000, 8, 1), (44100, 16, 2), (48000, 8, 2)):
    data = bytes(8192)
    raw = wav(data, rate, bits, channels)
    header, chunks = recording.prepare(riff(b"JUNK\x07\0\0\0private\0" + raw[12:]))
    assert header == struct.pack("<IIII", rate, bits, channels, len(data)) and chunks == (data,)

# Bound normalized PCM independently of source WAV and refuse other large formats.
size = 3600 * 16000 * 2
block, tail = divmod(size, recording.PCM_BLOCK)
chunks = (bytes(recording.PCM_BLOCK),) * block + (bytes(tail),)
assert recording.prepare(recording.Pcm(16000, 16, 1, chunks))[0] == struct.pack("<IIII", 16000, 16, 1, size)
assert recording.prepare(recording.Pcm(16000, 16, 1, chunks[:-1] + (bytes(tail+2),))) == "duration"
assert recording.prepare(recording.Pcm(48000, 16, 1, chunks)) == "size"
assert recording.prepare(recording.Pcm(16000, 16, 1, (memoryview(b"1234")[::2],))) == "format"
original = memoryview(b"\x01\x02")
pcm = recording.Pcm(16000, 16, 1, (original,))


def release_at_size_check(value):
    if type(value) is memoryview:
        original.release()
    return len(value)


with patch.object(recording, "len", release_at_size_check, create=True):
    header, retained = recording.prepare(pcm)
assert header == struct.pack("<IIII", 16000, 16, 1, 2)
assert retained[0].tobytes() == b"\x01\x02"
assert recording.prepare(pcm) == "format"

assert "DefaultAudioDevice" not in recording.SCRIPT
print("PASS invalid, oversized and compressed WAV rejection, duration limit and metadata stripping")

if "--exact" in sys.argv:
    assert speech._PS.is_file()
if speech._PS.is_file():
    # Force the writer to block. Stop must remain responsive without ever calling Listen.
    replies = []
    hold = "Start-Sleep -Seconds 15"
    with patch.object(recording, "SCRIPT", hold):
        worker = threading.Thread(target=lambda: replies.append(service.transcribe(full)), daemon=True)
        worker.start()
        deadline = time.monotonic() + 5
        while service._process is None and time.monotonic() < deadline:
            time.sleep(.01)
        process = service._process
        assert process is not None
        assert service.transcribe(silent) == speech._error("busy")
        assert service.cancel()
        worker.join(3)
        assert not worker.is_alive() and process.poll() is not None
        assert replies == [speech._error("file_cancelled")]
        assert all(t.name != "Lanes WAV" for t in threading.enumerate())
        with patch.object(recording, "TIMEOUT", .4):
            assert service.transcribe(full) == speech._error("file_timeout")
            assert service._process is None and not service._busy
            assert all(t.name != "Lanes WAV" for t in threading.enumerate())
    del full
    print("PASS concurrent refusal, output suppression, cancellation, timeout and writer cleanup")
    with patch.object(recording, "SCRIPT", "[Console]::Write('ok:' + ('X' * 36000))"):
        assert service.transcribe(silent)["text"] == "X" * 36000
    with patch.object(recording, "SCRIPT", "[Console]::Write('ok:' + ('X' * 36001))"):
        assert service.transcribe(silent) == speech._error("length")

    # The editor counts UTF-16 units, including both halves of a surrogate pair.
    unicode_script = ("[Console]::OutputEncoding = [Text.UTF8Encoding]::new(); "
                      "[Console]::Write('en-US|ok:' + ([char]::ConvertFromUtf32(128640) * 18000) + '{suffix}')")
    with patch.object(recording, "SCRIPT", unicode_script.format(suffix="")):
        assert service.transcribe(silent)["text"] == "\U0001f680" * 18000
    with patch.object(recording, "SCRIPT", unicode_script.format(suffix="x")):
        assert service.transcribe(silent) == speech._error("length")

    result = service.transcribe(silent)
    if result == speech._error("missing"):
        assert "--exact" not in sys.argv, "en-US speech recognizer unavailable"
        print("SKIP en-US speech recognizer unavailable")
    else:
        assert result == speech._error("file_silent"), result
        for ch, bits, rate in ((2, 16, 44100), (1, 8, 8000), (2, 8, 48000)):
            blank = bytes([0 if bits == 16 else 128]) * (rate * ch * (bits // 8) * 2)
            assert service.transcribe(wav(blank, rate, bits, ch)) == speech._error("file_silent")
        # Generate two utterances entirely in memory, separated by silence.
        script = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$voice = [System.Speech.Synthesis.SpeechSynthesizer]::new()
$english = @($voice.GetInstalledVoices() | Where-Object {
    $_.Enabled -and $_.VoiceInfo.Culture.Name -eq 'en-US'
})
if ($english.Count -eq 0) {
    $voice.Dispose()
    [Console]::Error.Write('NO_EN_US_VOICE')
    exit 41
}
$voice.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::NotSet,
    [System.Speech.Synthesis.VoiceAge]::NotSet, 0, [Globalization.CultureInfo]::new('en-US'))
$memory = [IO.MemoryStream]::new()
$format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,
    [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
    [System.Speech.AudioFormat.AudioChannel]::Mono)
$voice.SetOutputToAudioStream($memory, $format)
$voice.Speak('Open the window')
$memory.Write((New-Object byte[] 64000), 0, 64000)
$voice.Speak('Thank you very much')
$voice.SetOutputToNull()
$voice.Dispose()
$memory.Write((New-Object byte[] 64000), 0, 64000)
$memory.WriteTo([Console]::OpenStandardOutput())
"""
        sample = subprocess.run([str(speech._PS), "-NoProfile", "-NonInteractive", "-Command", script],
                                capture_output=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
        if sample.returncode == 41 and sample.stderr.strip() == b"NO_EN_US_VOICE" and "--exact" not in sys.argv:
            print("SKIP synthesis unavailable")
        else:
            assert not sample.returncode and sample.stdout
            result = service.transcribe(wav(sample.stdout), region="nz" if "--exact" not in sys.argv else "us")
            print("Synthetic transcript", result)
            assert result.get("recognizer", "").startswith("en-")
            assert result["ok"] and result["text"].strip()
            if "--exact" in sys.argv:
                assert result["text"].lower().replace(".", "") == "open the window thank you very much"
            print("PASS Windows recording recognition and silence")
