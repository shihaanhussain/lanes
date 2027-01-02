"""Prepare bounded PCM samples for local Windows speech recognition."""
from dataclasses import dataclass
import struct

MAX_BYTES = 64 * 1024 * 1024
MAX_SECONDS = 60 * 60
DECODE_RATE = 16000
MAX_DECODED_BYTES = MAX_SECONDS * DECODE_RATE * 2
PCM_BLOCK = 65536
# Cap native worker commit as well as the PCM and text retained by Lanes.
WORKER_MEMORY = 512 * 1024 * 1024
MAX_TEXT = 36000
TIMEOUT = MAX_SECONDS + 30


@dataclass(frozen=True, slots=True)
class Pcm:
    rate: int
    bits: int
    channels: int
    chunks: tuple[bytes | memoryview, ...]


def prepare(audio):
    """Pass only PCM, never metadata, paths or arbitrary codecs, to System.Speech."""
    if type(audio) is bytes:
        audio = parse_wave(audio)
        if isinstance(audio, str):
            return audio
    if type(audio) is not Pcm:
        return "format"
    rate, bits, channels, chunks = audio.rate, audio.bits, audio.channels, audio.chunks
    if (not all(type(value) is int for value in (rate, bits, channels))
            or not 8000 <= rate <= 48000 or bits not in (8, 16) or channels not in (1, 2)
            or type(chunks) is not tuple or len(chunks) > (MAX_DECODED_BYTES + PCM_BLOCK - 1) // PCM_BLOCK):
        return "format"
    size = 0
    validated = []
    for chunk in chunks:
        if type(chunk) is memoryview:
            try:
                # Hold our own view so a caller releasing theirs cannot invalidate it.
                chunk = memoryview(chunk)
                if not chunk.readonly or not chunk.c_contiguous or chunk.ndim != 1 or chunk.format != "B":
                    return "format"
            except ValueError:
                return "format"
        elif type(chunk) is not bytes:
            return "format"
        size += len(chunk)
        validated.append(chunk)
    block = channels * (bits // 8)
    if not size or size % block:
        return "format"
    if size > MAX_SECONDS * rate * block:
        return "duration"
    if size > (MAX_DECODED_BYTES if (rate, bits, channels) == (DECODE_RATE, 16, 1) else MAX_BYTES):
        return "size"
    return struct.pack("<IIII", rate, bits, channels, size), tuple(validated)


def parse_wave(audio):
    """Return a PCM view over a source WAV, without copying its samples."""
    if type(audio) not in (bytes, bytearray) or len(audio) < 44:
        return "format"
    if len(audio) > MAX_BYTES:
        return "size"
    if (audio[:4] != b"RIFF" or audio[8:12] != b"WAVE"
            or struct.unpack_from("<I", audio, 4)[0] != len(audio) - 8):
        return "format"
    pos = 12
    fmt = data = None
    for _ in range(1024):
        if pos == len(audio):
            break
        if pos + 8 > len(audio):
            return "format"
        tag, size = struct.unpack_from("<4sI", audio, pos)
        pos += 8
        end = pos + size
        if end > len(audio):
            return "format"
        if tag == b"fmt ":
            if fmt or size not in (16, 18) or size == 18 and audio[end-2:end] != b"\0\0":
                return "format"
            fmt = struct.unpack_from("<HHIIHH", audio, pos)
        if tag == b"data":
            if not fmt or not size or data is not None:
                return "format"
            data = memoryview(audio)[pos:end]
        # Some encoders omit padding after the last odd-sized chunk.
        pos = end + (size % 2 if end < len(audio) else 0)
    if pos != len(audio) or not fmt or data is None:
        return "format"
    codec, channels, rate, byte_rate, block, bits = fmt
    if (codec != 1 or channels not in (1, 2) or not 8000 <= rate <= 48000
            or bits not in (8, 16) or block != channels * (bits // 8)
            or byte_rate != rate * block or len(data) % block):
        return "format"
    if len(data) > MAX_SECONDS * byte_rate:
        return "duration"
    return Pcm(rate, bits, channels, (data.toreadonly(),))


# Read the binary header and PCM on the same raw pipe. No fallback to a device.
SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new()
$reply = 'failed'
$engine = $memory = $null
try {
    $pipe = [IO.BinaryReader]::new([Console]::OpenStandardInput())
    $rate = $pipe.ReadInt32()
    $bits = $pipe.ReadInt32()
    $channels = $pipe.ReadInt32()
    $count = $pipe.ReadInt32()
    if ($rate -lt 8000 -or $rate -gt 48000 -or $bits -notin (8, 16) -or $channels -notin (1, 2)) { exit 1 }
    $block = $channels * ($bits / 8)
    $limit = @MAX_BYTES@
    if ($rate -eq @DECODE_RATE@ -and $bits -eq 16 -and $channels -eq 1) { $limit = @MAX_DECODED_BYTES@ }
    if ($count -lt 1 -or $count -gt $limit -or $count % $block -ne 0 -or
        $count -gt @MAX_SECONDS@ * $rate * $block) { exit 1 }
    $pcm = $pipe.ReadBytes($count)
    if ($pcm.Length -ne $count) { exit 1 }
    $memory = [IO.MemoryStream]::new($pcm, $false)
    $reply = 'missing'
    Add-Type -AssemblyName System.Speech
    $info = Select-LanesEnglish ([System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers())
    if ($null -ne $info) {
        $reply = 'failed'
        $engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new($info)
        $engine.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
        $format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new($rate,
            [System.Speech.AudioFormat.AudioBitsPerSample]$bits,
            [System.Speech.AudioFormat.AudioChannel]$channels)
        $engine.SetInputToAudioStream($memory, $format)
        $null = Register-ObjectEvent -InputObject $engine -EventName SpeechRecognized -SourceIdentifier Phrase
        $null = Register-ObjectEvent -InputObject $engine -EventName RecognizeCompleted -SourceIdentifier Finished
        $engine.RecognizeAsync([System.Speech.Recognition.RecognizeMode]::Multiple)
        $text = [Text.StringBuilder]::new()
        while ($true) {
            $item = Wait-Event -Timeout @WAIT_SECONDS@
            if ($null -eq $item) { $reply = 'timeout'; break }
            Remove-Event -EventIdentifier $item.EventIdentifier
            if ($item.SourceIdentifier -eq 'Finished') {
                if ($item.SourceEventArgs.InputStreamEnded -and !$item.SourceEventArgs.Error -and !$item.SourceEventArgs.Cancelled) {
                    if ($text.Length) { $reply = 'ok:' + $text.ToString() }
                    else { $reply = 'silent' }
                }
                break
            }
            if ($item.SourceIdentifier -eq 'Phrase') {
                $phrase = $item.SourceEventArgs.Result.Text.Trim()
                if (!$phrase.Length) { continue }
                $space = [int]($text.Length -gt 0)
                if ($phrase.Length -gt @MAX_TEXT@ - $space - $text.Length) {
                    $reply = 'length'
                    $engine.RecognizeAsyncCancel()
                    break
                }
                if ($space) { $null = $text.Append(' ') }
                $null = $text.Append($phrase)
            }
        }
    }
} catch {
    # Never return diagnostic data or parts of an incomplete transcript.
} finally {
    if ($null -ne $engine) { $engine.Dispose() }
    if ($null -ne $memory) { $memory.Dispose() }
}
if ($reply.StartsWith('ok:')) { [Console]::Write($info.Culture.Name + '|') }
[Console]::Write($reply)
"""
for _name, _value in dict(MAX_BYTES=MAX_BYTES, DECODE_RATE=DECODE_RATE, MAX_SECONDS=MAX_SECONDS,
                          MAX_DECODED_BYTES=MAX_DECODED_BYTES, WAIT_SECONDS=TIMEOUT - 10,
                          MAX_TEXT=MAX_TEXT).items():
    SCRIPT = SCRIPT.replace(f"@{_name}@", str(_value))
