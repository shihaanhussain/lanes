"""Local, one-shot input for Lanes Write. No source path goes to the decoder."""
from binascii import crc32
from contextlib import ExitStack
import msvcrt
import os
from pathlib import Path
import stat
import struct
import subprocess
import threading
import time

import file_power as fp
import speech_recording

_MAX_FILE = speech_recording.MAX_BYTES
_SECONDS = speech_recording.MAX_SECONDS
# Windows RECALL_ON_OPEN and RECALL_ON_DATA_ACCESS.
_BLOCKED = fp._UNSUPPORTED_ATTRIBUTES | stat.FILE_ATTRIBUTE_OFFLINE | 0x40000 | 0x400000
_MAX_PCM = speech_recording.MAX_DECODED_BYTES
_TIMEOUT = 90
_FORMATS = {".mp3": "mp3", ".m4a": "mov", ".flac": "flac", ".ogg": "ogg"}
_TOO_LONG = f"Choose a recording no longer than {_SECONDS // 60} minutes."
_WAV_ERROR = "Choose a complete PCM WAV file with one or two channels, 8 or 16 bits, and 8–48 kHz audio."
_READ_ERROR = "Choose an accessible recording on a local drive without encryption, links or cloud placeholders."
_DECODE_ERROR = "The recording could not be decoded. Try exporting it as PCM WAV."
_OGG_PAGE = struct.Struct("<4sBB8xII4xB")
_REVERSE_BITS = bytes(int(f"{byte:08b}"[::-1], 2) for byte in range(256))
_MAX_OGG_STREAMS = 256
_MAX_ID3_TAGS = 32
_MAX_MP3_JUNK = 64 * 1024
_MAX_M4A_BOXES = 65536
_MP3_RATES = (44100, 48000, 32000)
_MP3_BITRATES = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
_MP3_LOW_BITRATES = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)
_CREATE_SUSPENDED = 0x4


class RecordingError(ValueError):
    """A message safe to show in Write."""


def _check(allowed):
    if not allowed():
        raise RecordingError("Transcription cancelled.")


def _read_wave(stream, size, allowed):
    # Keep a single read buffer and return only its view of the PCM samples.
    data = bytearray(size)
    view = memoryview(data)
    for offset in range(0, size, 1024**2):
        _check(allowed)
        block = view[offset:offset + 1024**2]
        if stream.readinto(block) != len(block):
            raise RecordingError(_WAV_ERROR)
    _check(allowed)
    parsed = speech_recording.parse_wave(data)
    if isinstance(parsed, str):
        raise RecordingError(_TOO_LONG if parsed == "duration" else _WAV_ERROR)
    return parsed


def _audio_offset(stream, size, allowed):
    # Encoders can leave consecutive ID3v2 tags. Skip their bodies without reading them.
    offset = 0
    for tags in range(_MAX_ID3_TAGS + 1):
        _check(allowed)
        stream.seek(offset)
        prefix = stream.read(10)
        if not prefix.startswith(b"ID3"):
            return offset
        if (tags == _MAX_ID3_TAGS or len(prefix) != 10 or prefix[3] not in (2, 3, 4)
                or any(b & 0x80 for b in prefix[6:])):
            break
        tag_size = 0
        for byte in prefix[6:]:
            tag_size = (tag_size << 7) | byte
        footer = 10 if prefix[3] == 4 and prefix[5] & 0x10 else 0
        offset += 10 + tag_size + footer
        if offset >= size:
            break
    raise RecordingError(_DECODE_ERROR)


def _flac_streaminfo(stream, size, offset):
    if offset + 42 > size:
        raise RecordingError(_DECODE_ERROR)
    stream.seek(offset)
    header = stream.read(42)
    if len(header) != 42 or header[:4] != b"fLaC" or header[4] & 0x7f or header[5:8] != b"\0\0\x22":
        raise RecordingError(_DECODE_ERROR)
    packed = int.from_bytes(header[18:26], "big")
    rate = packed >> 44
    if not rate:
        raise RecordingError(_DECODE_ERROR)
    return rate, packed & ((1 << 36) - 1)


def _check_ogg(stream, size, offset, allowed):
    # A demuxer can accept EOF without seeing EOS, or skip a corrupt page.
    # Hold at most one page of payload and track only concurrently open streams.
    active = {}
    end = offset
    stream.seek(offset)
    while end < size:
        _check(allowed)
        header = stream.read(_OGG_PAGE.size)
        if len(header) != _OGG_PAGE.size:
            raise RecordingError(_DECODE_ERROR)
        magic, version, flags, serial, sequence, segments = _OGG_PAGE.unpack(header)
        if magic != b"OggS" or version or flags & ~7:
            raise RecordingError(_DECODE_ERROR)
        lacing = stream.read(segments)
        payload_size = sum(lacing)
        end += _OGG_PAGE.size + segments + payload_size
        if len(lacing) != segments or end > size:
            raise RecordingError(_DECODE_ERROR)
        payload = stream.read(payload_size)
        if len(payload) != payload_size:
            raise RecordingError(_DECODE_ERROR)
        page = header[:22] + bytes(4) + header[26:] + lacing + payload
        # Ogg uses the CRC-32 polynomial MSB-first, starting at zero with no
        # final XOR. Reflect each byte and the result to use the built-in routine.
        reflected = crc32(page.translate(_REVERSE_BITS), 0xffffffff) ^ 0xffffffff
        if reflected.to_bytes(4, "big").translate(_REVERSE_BITS) != header[22:26]:
            raise RecordingError(_DECODE_ERROR)
        if flags & 2:  # beginning of a logical stream
            if serial in active or len(active) >= _MAX_OGG_STREAMS:
                raise RecordingError(_DECODE_ERROR)
            pending = False
        else:
            next_sequence, pending = active.get(serial, (None, False))
            if next_sequence != sequence:
                raise RecordingError(_DECODE_ERROR)
        continued = bool(flags & 1)
        if (continued and not pending) or (lacing and continued != pending):
            raise RecordingError(_DECODE_ERROR)
        if lacing:
            pending = lacing[-1] == 255
        if flags & 4:  # end of a logical stream
            if pending:
                raise RecordingError(_DECODE_ERROR)
            active.pop(serial, None)
        else:
            active[serial] = ((sequence + 1) & 0xffffffff, pending)
    if active:
        raise RecordingError(_DECODE_ERROR)


def _mp3_frame(header):
    # Layer III frame length from the version, bitrate, sample rate and padding.
    if len(header) != 4 or header[0] != 0xff or header[1] & 0xe6 != 0xe2:
        return None
    version = (header[1] >> 3) & 3
    bitrate_index, rate_index = header[2] >> 4, (header[2] >> 2) & 3
    if version == 1 or bitrate_index in (0, 15) or rate_index == 3:
        return None
    mpeg1 = version == 3
    rate = _MP3_RATES[rate_index] >> (0 if mpeg1 else 1 if version == 2 else 2)
    bitrate = (_MP3_BITRATES if mpeg1 else _MP3_LOW_BITRATES)[bitrate_index]
    length = (144000 if mpeg1 else 72000) * bitrate // rate + ((header[2] >> 1) & 1)
    return length, rate


def _mp3_start(stream, size, offset, allowed):
    # Like the demuxer, tolerate leading junk. Require consecutive frames
    # before trusting sync in junk and never fall through to unchecked decode.
    stream.seek(offset)
    window = stream.read(_MAX_MP3_JUNK + 4)
    pos = window.find(b"\xff")
    while 0 <= pos <= _MAX_MP3_JUNK:
        _check(allowed)
        frame = _mp3_frame(window[pos:pos + 4])
        if frame:
            end = offset + pos + frame[0]
            # Never skip a declared length at the expected start just
            # because the first audio frame after the tag is damaged.
            if pos == 0 or end == size:
                return offset + pos
            stream.seek(end)
            following = _mp3_frame(stream.read(4))
            if following and following[1] == frame[1]:
                return offset + pos
        pos = window.find(b"\xff", pos + 1)
    raise RecordingError(_DECODE_ERROR)


def _check_mp3(stream, size, offset, allowed):
    offset = _mp3_start(stream, size, offset, allowed)
    stream.seek(offset)
    vbri_offset = 36  # 32 bytes after the MPEG frame header.
    prefix = stream.read(vbri_offset + 18)
    header = prefix[:4]
    first = _mp3_frame(header)
    if first is None:
        raise RecordingError(_DECODE_ERROR)
    length, rate = first
    mpeg1 = header[1] & 0x18 == 0x18
    mono = header[3] & 0xc0 == 0xc0
    side_info = (17 if mono else 32) if mpeg1 else (9 if mono else 17)
    tag_offset = 4 + side_info
    # Both tags must fit in the first frame. Also allow a CRC before Xing side info.
    prefix = prefix[:length]
    tag = prefix[tag_offset:]
    if tag[:4] not in (b"Xing", b"Info") and not header[1] & 1:
        tag = tag[2:]
    frames = 0
    declared_end = None
    if tag[:4] in (b"Xing", b"Info"):
        if len(tag) < 8:
            raise RecordingError(_DECODE_ERROR)
        has_frames, has_bytes = bool(tag[7] & 1), bool(tag[7] & 2)
        byte_index = 12 if has_frames else 8
        if len(tag) < byte_index + 4 * has_bytes:
            raise RecordingError(_DECODE_ERROR)
        if has_frames:
            frames = int.from_bytes(tag[8:12], "big")
            if not frames:
                raise RecordingError(_DECODE_ERROR)
        if has_bytes:
            declared_end = offset + int.from_bytes(tag[byte_index:byte_index + 4], "big")
    vbri = prefix[vbri_offset:]
    if vbri[:4] == b"VBRI":
        if len(vbri) < 18 or vbri[4:6] != b"\0\x01" or declared_end is not None or frames:
            raise RecordingError(_DECODE_ERROR)
        declared_end = offset + int.from_bytes(vbri[10:14], "big")
        # Count the VBRI header toward the total. The byte count also has to
        # reach a complete frame, including any frames beyond this minimum.
        frames = int.from_bytes(vbri[14:18], "big") - 1
        if frames < 0:
            raise RecordingError(_DECODE_ERROR)
    if not frames and declared_end is None:
        return
    end = offset + length  # Xing's frame is excluded from its frame count.
    limit = size if declared_end is None else declared_end
    if (declared_end is not None and not end < declared_end <= size) or frames > (limit - end) // 4:
        raise RecordingError(_DECODE_ERROR)
    # FFmpeg can return success after a complete frame even when more frames
    # were declared. Count physical frames before resampling or gapless trim.
    checked_frames = 0
    while checked_frames < frames or (declared_end is not None and end < declared_end):
        _check(allowed)
        stream.seek(end)
        frame = _mp3_frame(stream.read(4))
        if frame is None or frame[1] != rate:
            raise RecordingError(_DECODE_ERROR)
        end += frame[0]
        if end > limit:
            raise RecordingError(_DECODE_ERROR)
        checked_frames += 1


def _check_m4a(stream, size, allowed):
    # EOF between packets can look successful. Validate box extents, and
    # check indexed sample bytes even when mdat extends to EOF (size zero).
    boxes = 0
    indexed = media = 0

    def read(count):
        data = stream.read(count)
        if len(data) != count:
            raise RecordingError(_DECODE_ERROR)
        return data

    def walk(start, limit, containers):
        nonlocal boxes, indexed, media
        while start < limit:
            _check(allowed)
            boxes += 1
            if boxes > _MAX_M4A_BOXES or limit - start < 8:
                raise RecordingError(_DECODE_ERROR)
            stream.seek(start)
            length, kind = struct.unpack(">I4s", read(8))
            if length == 1:
                length = int.from_bytes(read(8), "big")
            elif length == 0:
                length = limit - start
            end = start + length
            payload = stream.tell()
            if not payload <= end <= limit:
                raise RecordingError(_DECODE_ERROR)
            if containers and kind == containers[0]:
                walk(payload, end, containers[1:])
            elif kind == b"mdat" and containers == hierarchy:
                media += end - payload
            elif not containers and kind == b"stsz":
                if end - payload < 12:
                    raise RecordingError(_DECODE_ERROR)
                fixed, count = struct.unpack(">4xII", read(12))
                if fixed:
                    indexed += fixed * count
                else:
                    if count * 4 > end - payload - 12:
                        raise RecordingError(_DECODE_ERROR)
                    while count:
                        _check(allowed)
                        block = min(count, 4096)
                        indexed += sum(struct.unpack(f">{block}I", read(block * 4)))
                        count -= block
            start = end

    hierarchy = (b"moov", b"trak", b"mdia", b"minf", b"stbl")
    walk(0, size, hierarchy)
    if not media or indexed > media:
        raise RecordingError(_DECODE_ERROR)


def _decode(stream, source_size, demuxer, allowed):
    import dltools
    from speech_dictation import _guard_worker, _resume_worker
    # Avoid a second, uncancellable -version process. The actual decode is
    # guarded, deadline-bound and reports whether FFmpeg can run.
    tool = dltools.find("ffmpeg")
    if not tool:
        raise RecordingError("This format needs FFmpeg. Choose a PCM WAV file or get FFmpeg in Downloads.")
    offset = 0 if demuxer == "mov" else _audio_offset(stream, source_size, allowed)
    rate, expected_samples = 0, 0
    if demuxer == "ogg":
        _check_ogg(stream, source_size, offset, allowed)
    elif demuxer == "flac":
        rate, expected_samples = _flac_streaminfo(stream, source_size, offset)
    elif demuxer == "mp3":
        _check_mp3(stream, source_size, offset, allowed)
    elif demuxer == "mov":
        _check_m4a(stream, source_size, allowed)
    # Invalidate Python's read-ahead before passing the native handle on.
    stream.seek(0, os.SEEK_END)
    stream.seek(0 if demuxer == "mp3" else offset)
    # An M4A index may come after the audio. fd: allows seeking on the same
    # inherited stdin handle, without granting the demuxer file or URL access.
    seek = demuxer == "mov"
    command = [tool, "-hide_banner", "-loglevel", "quiet" if expected_samples else "error", "-nostdin", "-xerror",
               "-max_alloc", "67108864", "-threads", "1", "-protocol_whitelist",
               "fd" if seek else "pipe", "-f", demuxer, "-i", "fd:" if seek else "pipe:0"]
    pcm_output = ["-map", "0:a:0", "-vn", "-sn", "-dn", "-ac", "1", "-c:a", "pcm_s16le", "-f", "s16le"]
    command += pcm_output + ["-ar", str(speech_recording.DECODE_RATE), "pipe:1"]
    if expected_samples:
        # FFmpeg may exit successfully when FLAC ends between intact frames.
        # Count decoded samples at their original rate. Resampling can hide
        # a shortfall. This output uses the same PCM codec and muxer.
        command += pcm_output + ["pipe:2"]
    _check(allowed)
    chunks = []
    size = 0
    finished = threading.Event()
    native_bytes = None

    def read_output():
        nonlocal size
        # Read through EOF or one byte beyond the limit. Asking FFmpeg to
        # stop at a time or size could make incomplete output look successful.
        try:
            while size <= _MAX_PCM:
                chunk = process.stdout.read(min(speech_recording.PCM_BLOCK, _MAX_PCM + 1 - size))
                if not chunk:
                    finished.set()
                    return
                chunks.append(chunk)
                size += len(chunk)
        except OSError:
            pass

    def read_samples():
        nonlocal native_bytes
        buffer = bytearray(speech_recording.PCM_BLOCK)
        count = 0
        try:
            while count <= expected_samples * 2:
                block = process.stderr.readinto(buffer)
                if not block:
                    break
                count += block
            native_bytes = count
        except OSError:
            pass

    with subprocess.Popen(command, stdin=stream, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE if expected_samples else subprocess.DEVNULL,
                          creationflags=subprocess.CREATE_NO_WINDOW | _CREATE_SUSPENDED,
                          env={k: v for k, v in os.environ.items() if k.upper() != "FFREPORT"}) as process:
        release = reader = samples_reader = None
        try:
            release = _guard_worker(process, memory_limit=speech_recording.WORKER_MEMORY)
            _check(allowed)
            _resume_worker(process)
            thread = threading.Thread(target=read_output, name="Lanes audio pipe")
            thread.start()
            reader = thread
            if expected_samples:
                thread = threading.Thread(target=read_samples, name="Lanes FLAC samples")
                thread.start()
                samples_reader = thread
            deadline = time.monotonic() + _TIMEOUT
            while True:
                _check(allowed)
                # An exited reader has published its final size. Sample it
                # afterwards so an excess byte cannot look like a read error.
                reading = reader.is_alive()
                if size > _MAX_PCM:
                    raise RecordingError(_TOO_LONG)
                counting = samples_reader is not None and samples_reader.is_alive()
                if samples_reader is not None and not counting and native_bytes != expected_samples * 2:
                    raise RecordingError(_DECODE_ERROR)
                if not reading:
                    if not finished.is_set():
                        raise RecordingError(_DECODE_ERROR)
                    if not counting and process.poll() is not None:
                        break
                if time.monotonic() >= deadline:
                    raise RecordingError("Decoding took too long. Try a shorter recording.")
                time.sleep(.05)
            if process.returncode or not size or size % 2:
                raise RecordingError(_DECODE_ERROR)
            if expected_samples and expected_samples > rate * _SECONDS:
                raise RecordingError(_TOO_LONG)
        finally:
            try:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=3)
            finally:
                if release:
                    release()
                if reader:
                    reader.join()
                if samples_reader:
                    samples_reader.join()
    return speech_recording.Pcm(speech_recording.DECODE_RATE, 16, 1, tuple(chunks))


def load_audio(path, allowed):
    """Validate and read one explicit chooser selection. Return bounded PCM."""
    _check(allowed)
    try:
        suffix = Path(path).suffix.lower()
        if suffix not in _FORMATS and suffix != ".wav":
            raise RecordingError("Choose a WAV, MP3, M4A, FLAC or OGG recording.")
        with ExitStack() as pins:
            source = fp._checked_path(path, pins, extended=True)
            # Refuse an offline placeholder before opening with data access.
            original = os.lstat(fp.filer._long(source))
            if not stat.S_ISREG(original.st_mode) or original.st_file_attributes & _BLOCKED:
                raise RecordingError(_READ_ERROR)
            stream = pins.enter_context(fp._file_stream(source, fp._READ, 1, fp._OPEN_EXISTING, "rb"))
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not info.st_size
                    or fp._stamp(info) != fp._stamp(original)
                    or fp._attributes(msvcrt.get_osfhandle(stream.fileno())) & _BLOCKED):
                raise RecordingError(_READ_ERROR)
            if info.st_size > _MAX_FILE:
                raise RecordingError("Choose a recording no larger than 64 MiB.")
            if suffix == ".wav":
                audio = _read_wave(stream, info.st_size, allowed)
            else:
                try:
                    audio = _decode(stream, info.st_size, _FORMATS[suffix], allowed)
                except (OSError, subprocess.SubprocessError):
                    raise RecordingError(_DECODE_ERROR) from None
            _check(allowed)
            if fp._stamp(os.fstat(stream.fileno())) != fp._stamp(info):
                raise RecordingError("The recording changed. Choose it again.")
            return audio
    except RecordingError:
        raise
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        raise RecordingError(_READ_ERROR) from None
