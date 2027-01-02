"""Local audio import with temporary synthetic fixtures, no microphone or account."""
import io
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, sys.argv[1])
ROOT = Path(sys.argv[2])
ROOT.mkdir(parents=True, exist_ok=True)
import dltools
import recorder
import recording_input as audio
import speech_dictation


def read(path, allowed=lambda: True):
    return audio.load_audio(path, allowed)


def wav(seconds=1):
    result = io.BytesIO()
    with wave.open(result, "wb") as writer:
        writer.setparams((1, 1, 8000, 0, "NONE", "not compressed"))
        writer.writeframes(b"\x80" * (8000 * seconds))
    return result.getvalue()


def id3_title():
    title = b"\0Synthetic title"
    frame = b"TIT2" + len(title).to_bytes(4, "big") + b"\0\0" + title
    return b"ID3\x03\0\0\0\0\x01\x02" + frame.ljust(130, b"\0")


def ogg_page(flags, sequence, lacing):
    # Reference bitwise Ogg checksum for small structural fixtures.
    page = (struct.pack("<4sBBQIIIB", b"OggS", 0, flags, 0, 1, sequence, 0, len(lacing))
            + lacing + bytes(sum(lacing)))
    checksum = 0
    for byte in page:
        checksum ^= byte << 24
        for _ in range(8):
            polynomial = 0x04c11db7 if checksum & 0x80000000 else 0
            checksum = ((checksum << 1) ^ polynomial) & 0xffffffff
    return page[:22] + struct.pack("<I", checksum) + page[26:]


class RecordingInput(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(dir=ROOT)))
        self.path = self.folder / "private-name.WAV"
        self.path.write_bytes(wav())

    def test_pcm_and_metadata(self):
        clean = wav()
        tagged = clean[:4] + struct.pack("<I", len(clean)+6) + clean[8:36] + b"JUNK\x06\0\0\0secret" + clean[36:]
        self.path.write_bytes(tagged)
        with patch.object(dltools, "find", side_effect=AssertionError):
            result = read(self.path)
        self.assertEqual((result.rate, result.bits, result.channels), (8000, 8, 1))
        self.assertEqual(result.chunks, (clean[44:],))
        self.assertEqual(self.path.read_bytes(), tagged)

    def test_boundaries(self):
        with wave.open(str(self.path), "wb") as writer:
            writer.setparams((1, 1, 8000, 0, "NONE", "not compressed"))
            second = b"\x80" * 8000
            for _ in range(3599):
                writer.writeframesraw(second)
            writer.writeframes(second[:-2] + b"\x01\x02")
        result = read(self.path)
        self.assertEqual(len(result.chunks[0]), 3600 * 8000)
        self.assertEqual(result.chunks[0][-2:], b"\x01\x02")
        self.assertEqual(audio._MAX_PCM, 3600 * 16000 * 2)
        self.assertEqual(audio._MAX_FILE, 64 * 1024**2)
        with self.path.open("r+b") as stream:
            size = self.path.stat().st_size
            stream.seek(4)
            stream.write(struct.pack("<I", size + 1 - 8))
            stream.seek(40)
            stream.write(struct.pack("<I", 3600 * 8000 + 1))
            stream.seek(size)
            stream.write(b"\x03")
        with self.assertRaisesRegex(audio.RecordingError, "60 minutes"):
            read(self.path)
        with self.path.open("wb") as stream:
            stream.truncate(64 * 1024**2 + 1)
        with self.assertRaisesRegex(audio.RecordingError, "64 MiB"):
            read(self.path)

    def test_incomplete_and_untrusted_inputs(self):
        with patch.object(dltools, "find", side_effect=AssertionError):
            for data in (b"", b"RIFF", wav()[:-1], b"not audio"):
                self.path.write_bytes(data)
                with self.assertRaises(audio.RecordingError):
                    read(self.path)
            for path in (self.folder, self.folder / "missing.mp3", self.path.with_suffix(".txt"),
                         str(self.path)+":fake.wav", "../bad.wav", r"\\server\folder\bad.wav"):
                with self.assertRaises(audio.RecordingError) as error:
                    read(path)
                self.assertNotIn(str(self.folder), str(error.exception))
            self.path.write_bytes(wav())
            os.link(self.path, self.folder / "linked.wav")
            with self.assertRaises(audio.RecordingError):
                read(self.path)

    def test_pins_and_cancellation(self):
        self.path.write_bytes(wav(180))
        def continuation():
            if continuation.calls == 1:
                with self.assertRaises(PermissionError):
                    self.path.rename(self.folder / "changed.wav")
                with self.assertRaises(PermissionError):
                    self.folder.rename(self.folder.with_name("renamed"))
            continuation.calls += 1
            return continuation.calls < 3
        continuation.calls = 0
        with self.assertRaisesRegex(audio.RecordingError, "cancelled"):
            read(self.path, continuation)
        self.path.rename(self.folder / "free.wav")

    def test_missing_decoder_and_cancellation(self):
        path = self.folder / "clip.mp3"
        path.write_bytes(b"synthetic")
        with patch.object(dltools, "find", return_value="") as lookup:
            with self.assertRaisesRegex(audio.RecordingError, "cancelled"):
                read(path, lambda: False)
            lookup.assert_not_called()
            with self.assertRaisesRegex(audio.RecordingError, "FFmpeg"):
                read(path)

    def test_worker_cancellation_reaps_child(self):
        path = self.folder / "clip.mp3"
        path.write_bytes(b"\xff\xfb\x90\0" + bytes(413))
        start = subprocess.Popen
        children = []
        def sleeper(command, **kwargs):
            child = start([sys.executable, "-I", "-c", "import time;time.sleep(20)"], **kwargs)
            children.append(child)
            return child
        with patch.object(dltools, "find", return_value="test"), patch.object(subprocess, "Popen", sleeper):
            with self.assertRaisesRegex(audio.RecordingError, "cancelled"):
                read(path, lambda: not children)
            with patch.object(audio, "_TIMEOUT", 0), self.assertRaisesRegex(audio.RecordingError, "too long"):
                read(path)
        self.assertEqual(len(children), 2)
        self.assertTrue(all(child.poll() is not None for child in children))
        self.assertFalse(any(t.name == "Lanes audio pipe" for t in threading.enumerate()))

    def test_decoder_output_boundary(self):
        path = self.folder / "clip.mp3"
        path.write_bytes(b"\xff\xfb\x90\0" + bytes(413))
        start = subprocess.Popen
        limit = 2 * audio.speech_recording.PCM_BLOCK
        for count in (limit, limit + 2):
            with self.subTest(count=count):
                inspect = threading.Event()

                class FinishOnInspection(threading.Thread):
                    def run(self):
                        if inspect.wait(5):
                            super().run()

                    def is_alive(self):
                        # Force the byte count to change during the controller's
                        # liveness check, with the reader already done on return.
                        inspect.set()
                        self.join(5)
                        return super().is_alive()

                def decoder(command, **kwargs):
                    self.assertNotIn("-t", command)
                    self.assertNotIn("-fs", command)
                    script = f"import sys; sys.stdout.buffer.write(bytes({count}-2) + b'XY')"
                    return start([sys.executable, "-I", "-c", script], **kwargs)
                with patch.object(dltools, "find", return_value="test"), \
                        patch.object(subprocess, "Popen", decoder), patch.object(audio, "_MAX_PCM", limit), \
                        patch.object(threading, "Thread", FinishOnInspection):
                    if count == limit:
                        result = read(path)
                        self.assertEqual(sum(map(len, result.chunks)), limit)
                        self.assertEqual(result.chunks[-1][-2:], b"XY")
                    else:
                        with self.assertRaisesRegex(audio.RecordingError, "60 minutes"):
                            read(path)

    def test_seekable_decoder_starts_only_after_guard(self):
        path = self.folder / "clip.m4a"
        path.write_bytes(struct.pack(">I4s", 10, b"mdat") + b"XY")
        start, guard, resume = subprocess.Popen, speech_dictation._guard_worker, speech_dictation._resume_worker
        for attach in (True, False):
            with self.subTest(attach=attach):
                marker = self.folder / f"ran-{attach}"
                child = None
                guarded = False

                def decoder(command, **kwargs):
                    nonlocal child
                    self.assertEqual(command[command.index("-i") + 1], "fd:")
                    self.assertTrue(kwargs["creationflags"] & 4)  # CREATE_SUSPENDED
                    script = ("import sys; from pathlib import Path; Path(sys.argv[1]).touch(); "
                              "sys.stdout.buffer.write(b'XY')")
                    child = start([sys.executable, "-I", "-B", "-c", script, str(marker)], **kwargs)
                    return child

                def attach_guard(process, *, memory_limit):
                    nonlocal guarded
                    self.assertEqual(memory_limit, audio.speech_recording.WORKER_MEMORY)
                    with self.assertRaises(subprocess.TimeoutExpired):
                        process.wait(timeout=.3)
                    self.assertFalse(marker.exists())
                    if not attach:
                        raise OSError("Synthetic job assignment failure")
                    release = guard(process, memory_limit=memory_limit)
                    guarded = True
                    return release

                def resume_guarded(process):
                    self.assertTrue(guarded)
                    resume(process)

                with patch.object(dltools, "find", return_value="test"), \
                        patch.object(subprocess, "Popen", decoder), \
                        patch.object(speech_dictation, "_guard_worker", attach_guard), \
                        patch.object(speech_dictation, "_resume_worker", resume_guarded):
                    if attach:
                        self.assertEqual(read(path).chunks, (b"XY",))
                    else:
                        with self.assertRaisesRegex(audio.RecordingError, "could not be decoded"):
                            read(path)
                self.assertIsNotNone(child.poll())
                self.assertEqual(marker.exists(), attach)

    def test_mp3_declared_length_at_frame_aligned_40_minute_cut(self):
        tool = recorder.ffmpeg()
        if not tool:
            self.skipTest("No FFmpeg")
        path = self.folder / "clip.mp3"
        command = [tool, "-v", "error", "-nostdin"]
        flags = dict(check=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
        subprocess.run(command + ["-f", "lavfi", "-i", "sine=sample_rate=16000:duration=3599",
                                  "-c:a", "libmp3lame", "-q:a", "5", str(path)], **flags)
        complete = path.read_bytes()
        offset = audio._audio_offset(io.BytesIO(complete), len(complete), lambda: True)
        self.assertTrue(complete.startswith(b"ID3"))
        frame_size, _ = audio._mp3_frame(complete[offset:offset + 4])
        xing = complete.index(b"Xing", offset, offset + frame_size)
        frames, file_bytes = struct.unpack_from(">II", complete, xing + 8)
        packets = subprocess.run(command + ["-i", str(path), "-t", "2400", "-map", "0:a:0",
                                            "-c", "copy", "-f", "data", "pipe:1"],
                                 stdout=subprocess.PIPE, **flags).stdout
        self.assertTrue(packets)
        end = complete.index(packets) + len(packets)
        self.assertLess(end, len(complete))
        byte_count = complete[:xing + 4] + struct.pack(">II", 2, file_bytes) + complete[xing + 12:]
        vbri_tag = struct.pack(">4sHHHII", b"VBRI", 1, 0, 0, file_bytes, frames + 1)
        first_frame = complete[offset:offset + 4] + bytes(32) + vbri_tag
        vbri = complete[:offset] + first_frame.ljust(frame_size, b"\0") + complete[offset + frame_size:]
        for name, prefix, recording in (("Xing", b"", complete), ("two ID3 tags", id3_title(), complete),
                                        ("leading junk", b"\0", complete[offset:]),
                                        ("Xing bytes only", b"", byte_count), ("VBRI", b"", vbri)):
            with self.subTest(tag=name):
                tagged = prefix + recording
                path.write_bytes(tagged)
                self.assertAlmostEqual(sum(map(len, read(path).chunks)) / 32000, 3599, delta=.15)
                self.assertEqual(path.read_bytes(), tagged)
                truncated = tagged[:len(tagged) - (len(complete) - end)]
                # FFmpeg alone can decode this cut with the header still present.
                subprocess.run(command + ["-xerror", "-f", "mp3", "-i", "pipe:0", "-f", "null", "-"],
                               input=truncated, **flags)
                path.write_bytes(truncated)
                with patch.object(subprocess, "Popen", side_effect=AssertionError):
                    with self.assertRaisesRegex(audio.RecordingError, "could not be decoded"):
                        read(path)
                self.assertEqual(path.read_bytes(), truncated)

    def test_mp3_length_preflight_checks_physical_frames_and_bounds_id3(self):
        path = self.folder / "declared.mp3"
        frame = b"\xff\xfb\x90\0" + bytes(413)  # MPEG-1 Layer III, 128 kbps, 44.1 kHz
        size = len(frame) * 3
        tags = ((struct.pack(">4sII", b"Info", 2, size),
                 struct.pack(">4sII", b"Info", 2, size - 1)),
                (struct.pack(">4sII", b"Xing", 1, 2),
                 struct.pack(">4sII", b"Xing", 1, 3)),
                (struct.pack(">4sHHHII", b"VBRI", 1, 0, 0, size, 3),
                 struct.pack(">4sHHHII", b"VBRI", 1, 0, 0, size, 4)))
        prefix = id3_title() * audio._MAX_ID3_TAGS
        for tag, bad_length in tags:
            with self.subTest(tag=tag[:4]):
                first = frame[:36] + tag + frame[36 + len(tag):]
                complete = prefix + first + frame * 2
                stream = io.BytesIO(complete)
                start = audio._audio_offset(stream, len(complete), lambda: True)
                self.assertEqual(start, len(prefix))
                audio._check_mp3(stream, len(complete), start, lambda: True)
                # Padding in place of the last frame must not satisfy a byte count.
                inconsistent = prefix + frame[:36] + bad_length + complete[len(prefix) + 36 + len(tag):]
                for malformed in (complete[:-len(frame)] + bytes(len(frame)), id3_title() + complete, inconsistent):
                    path.write_bytes(malformed)
                    with patch.object(dltools, "find", return_value="test"), \
                            patch.object(subprocess, "Popen", side_effect=AssertionError):
                        with self.assertRaisesRegex(audio.RecordingError, "could not be decoded"):
                            read(path)
                    self.assertEqual(path.read_bytes(), malformed)

    def test_mp3_sync_window_and_cancellation(self):
        frame = b"\xff\xfb\x90\0" + bytes(413)
        data = bytes(audio._MAX_MP3_JUNK) + frame * 2
        audio._check_mp3(io.BytesIO(data), len(data), 0, lambda: True)
        with self.assertRaisesRegex(audio.RecordingError, "could not be decoded"):
            audio._check_mp3(io.BytesIO(b"\0" + data), len(data) + 1, 0, lambda: True)
        with self.assertRaisesRegex(audio.RecordingError, "cancelled"):
            audio._check_mp3(io.BytesIO(data), len(data), 0, lambda: False)

    def test_m4a_fixed_samples_extended_length_and_bounds(self):
        index = struct.pack(">I4s4xII", 20, b"stsz", 8, 2)
        for kind in (b"stbl", b"minf", b"mdia", b"trak", b"moov"):
            index = struct.pack(">I4s", len(index) + 8, kind) + index
        complete = index + struct.pack(">I4sQ", 1, b"mdat", 32) + bytes(16)
        audio._check_m4a(io.BytesIO(complete), len(complete), lambda: True)
        for malformed in (complete[:-1], index + struct.pack(">I4s", 23, b"mdat") + bytes(15),
                          struct.pack(">I4sQ", 1, b"mdat", 4)):
            with self.assertRaisesRegex(audio.RecordingError, "could not be decoded"):
                audio._check_m4a(io.BytesIO(malformed), len(malformed), lambda: True)
        with self.assertRaisesRegex(audio.RecordingError, "cancelled"):
            audio._check_m4a(io.BytesIO(complete), len(complete), lambda: False)
        with patch.object(audio, "_MAX_M4A_BOXES", 5), self.assertRaises(audio.RecordingError):
            audio._check_m4a(io.BytesIO(complete), len(complete), lambda: True)

    def test_m4a_fast_start_sample_aligned_cut(self):
        tool = recorder.ffmpeg()
        if not tool:
            self.skipTest("No FFmpeg")
        path = self.folder / "clip.m4a"
        subprocess.run([tool, "-v", "error", "-nostdin", "-f", "lavfi", "-i",
                        "anullsrc=r=8000:cl=mono:d=3540", "-c:a", "aac", "-movflags", "+faststart", str(path)],
                       check=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
        complete = path.read_bytes()
        self.assertAlmostEqual(sum(map(len, read(path).chunks)) / 32000, 3540, delta=.15)
        stsz = complete.index(b"stsz")
        mdat = complete.index(b"mdat")
        self.assertLess(stsz, mdat)
        fixed, count = struct.unpack_from(">II", complete, stsz + 8)
        keep = 2400 * 8000 // 1024
        self.assertLess(keep, count)
        length = fixed * keep if fixed else sum(struct.unpack_from(f">{keep}I", complete, stsz + 16))
        cut = complete[:mdat + 4 + length]
        for data in (cut, cut[:mdat - 4] + bytes(4) + cut[mdat:]):
            path.write_bytes(data)
            with patch.object(dltools, "find", return_value="test"), \
                    patch.object(subprocess, "Popen", side_effect=AssertionError):
                with self.assertRaisesRegex(audio.RecordingError, "could not be decoded"):
                    read(path)
            self.assertEqual(path.read_bytes(), data)

    def test_flac_cut_between_frames(self):
        tool = recorder.ffmpeg()
        if not tool:
            self.skipTest("No FFmpeg")
        path = self.folder / "clip.flac"
        flags = dict(check=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
        command = [tool, "-loglevel", "error", "-nostdin"]
        subprocess.run(command + ["-f", "lavfi", "-i", "sine=frequency=440:duration=1", str(path)], **flags)
        complete = path.read_bytes()
        self.assertEqual(sum(map(len, read(path).chunks)), 32000)
        packet = subprocess.run(command + ["-i", str(path), "-map", "0:a:0", "-c", "copy", "-frames:a", "1",
                                           "-f", "data", "pipe:1"], stdout=subprocess.PIPE, **flags).stdout
        self.assertTrue(packet)
        end = complete.index(packet, 42) + len(packet)
        self.assertLess(end, len(complete))
        truncated = complete[:end]
        path.write_bytes(truncated)
        with self.assertRaisesRegex(audio.RecordingError, "could not be decoded"):
            read(path)
        self.assertEqual(path.read_bytes(), truncated)

    def test_id3_tagged_flac_uses_pcm_without_filters(self):
        tool = recorder.ffmpeg()
        if not tool:
            self.skipTest("No FFmpeg")
        path = self.folder / "tagged.flac"
        subprocess.run([tool, "-v", "error", "-nostdin", "-f", "lavfi",
                        "-i", "sine=frequency=440:duration=1", str(path)],
                       check=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
        expected = read(path)
        tagged = id3_title() + path.read_bytes()
        path.write_bytes(tagged)
        start = subprocess.Popen

        def without_optional_filters(command, **kwargs):
            self.assertFalse(any(arg.split(":")[0] in ("-af", "-filter", "-filter_complex")
                                 for arg in command))
            return start(command, **kwargs)

        with patch.object(subprocess, "Popen", without_optional_filters):
            self.assertEqual(read(path), expected)
        self.assertEqual(sum(map(len, expected.chunks)), 32000)
        self.assertEqual(path.read_bytes(), tagged)
        for malformed in (tagged[:6] + b"\x80" + tagged[7:], tagged[:125]):
            path.write_bytes(malformed)
            with patch.object(subprocess, "Popen", side_effect=AssertionError):
                with self.assertRaisesRegex(audio.RecordingError, "could not be decoded"):
                    read(path)

    def test_ogg_cut_after_complete_page(self):
        tool = recorder.ffmpeg()
        if not tool:
            self.skipTest("No FFmpeg")
        path = self.folder / "clip.ogg"
        subprocess.run([tool, "-v", "error", "-nostdin", "-f", "lavfi",
                        "-i", "sine=frequency=440:duration=4", str(path)],
                       check=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
        complete = path.read_bytes()
        expected = read(path)
        self.assertAlmostEqual(sum(map(len, expected.chunks)) / 32000, 4, delta=.15)
        tagged = id3_title() + complete
        path.write_bytes(tagged)
        self.assertEqual(read(path), expected)
        self.assertEqual(path.read_bytes(), tagged)
        start, cut, final_page = 0, None, None
        while start < len(complete):
            self.assertEqual(complete[start:start+4], b"OggS")
            segments = complete[start+26]
            lacing = complete[start+27:start+27+segments]
            end = start + 27 + segments + sum(lacing)
            if end < len(complete) and lacing and lacing[-1] < 255:
                granule = int.from_bytes(complete[start+6:start+14], "little", signed=True)
                if granule > 44100 and not complete[start+5] & 4:
                    cut = end
            final_page, start = start, end
        self.assertEqual(start, len(complete))
        self.assertIsNotNone(cut)
        bad_crc = bytearray(complete)
        self.assertTrue(complete[final_page + 5] & 4)
        bad_crc[final_page + 22] ^= 1
        for malformed in (complete[:cut], complete + complete[:cut], complete[:-1],
                          id3_title() + complete[:cut], bad_crc):
            path.write_bytes(malformed)
            with patch.object(subprocess, "Popen", side_effect=AssertionError):
                with self.assertRaisesRegex(audio.RecordingError, "could not be decoded"):
                    read(path)
            self.assertEqual(path.read_bytes(), malformed)

    def test_ogg_checksum_covers_header_and_payload(self):
        pages = ogg_page(2, 0, b"\x01") + ogg_page(4, 1, b"\x01")
        audio._check_ogg(io.BytesIO(pages), len(pages), 0, lambda: True)
        for offset in (6, 22, len(pages) - 1):  # granule position, checksum, EOS payload
            with self.subTest(offset=offset):
                bad = bytearray(pages)
                bad[offset] ^= 1
                with self.assertRaisesRegex(audio.RecordingError, "could not be decoded"):
                    audio._check_ogg(io.BytesIO(bad), len(bad), 0, lambda: True)

    def test_ogg_empty_page_cannot_end_unfinished_packet(self):
        path = self.folder / "unfinished.ogg"
        start = ogg_page(2, 0, b"\xff")
        for incomplete in (start + ogg_page(4, 1, b""), start + ogg_page(5, 1, b""),
                           start + ogg_page(0, 1, b"") + ogg_page(4, 2, b""),
                           start + ogg_page(4, 1, b"\x01")):
            path.write_bytes(incomplete)
            with patch.object(dltools, "find", return_value="test"), \
                    patch.object(subprocess, "Popen", side_effect=AssertionError):
                with self.assertRaisesRegex(audio.RecordingError, "could not be decoded"):
                    read(path)
            self.assertEqual(path.read_bytes(), incomplete)
        complete = start + ogg_page(0, 1, b"") + ogg_page(5, 2, b"\0")
        audio._check_ogg(io.BytesIO(complete), len(complete), 0, lambda: True)

    def test_real_decoder(self):
        tool = recorder.ffmpeg()
        if not tool:
            self.skipTest("No FFmpeg")
        for ext in ("mp3", "flac", "m4a", "ogg"):
            with self.subTest(ext=ext):
                path = self.folder / f"private-name.{ext}"
                subprocess.run([tool, "-loglevel", "error", "-nostdin", "-f", "lavfi",
                                "-i", "sine=frequency=440:duration=12", str(path)],
                               check=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
                before = path.read_bytes()
                with patch.object(subprocess, "Popen", wraps=subprocess.Popen) as launched:
                    output = read(path)
                command = launched.call_args.args[0]
                self.assertNotIn(str(path), command)
                self.assertIn(command[command.index("-protocol_whitelist")+1], ("pipe", "fd"))
                self.assertEqual(path.read_bytes(), before)
                self.assertEqual((output.rate, output.bits, output.channels), (16000, 16, 1))
                self.assertAlmostEqual(sum(map(len, output.chunks)) / 32000, 12, delta=.15)
                self.assertTrue(any(output.chunks[0]))
                with patch.object(audio, "_MAX_PCM", 4096), self.assertRaisesRegex(audio.RecordingError, "60 minutes"):
                    read(path)
                path.write_bytes(b"invalid")
                with self.assertRaises(audio.RecordingError):
                    read(path)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
