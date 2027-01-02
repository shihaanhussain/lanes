"""Desktop writing API with synthetic text and a fake audio capture only."""
import os
import json
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
import uuid
from threading import Event, Thread
from unittest.mock import Mock, patch

SOURCE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SOURCE), str(SOURCE / "audio_vendor")]
from tray_page import TrayPage
import writing_assistant


class WritingBridge(unittest.TestCase):
    def test_shared_spelling(self):
        spellings = json.loads(Path(__file__).with_name("write_spelling.json").read_text())
        self.assertEqual(writing_assistant._SPELLING, spellings)
        for typo, correction in spellings.items():
            with self.subTest(typo=typo):
                edits = writing_assistant.review(f"Check {typo}.")
                self.assertEqual([e["replacement"] for e in edits], [correction])
                self.assertEqual(writing_assistant.review(f"Check {correction}."), [])
                self.assertEqual(writing_assistant.review(f"Check {typo}@example.org."), [])


    @classmethod
    def setUpClass(cls):
        profile = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(profile.cleanup)
        env = patch.dict(os.environ, LANES_HOME=profile.name,
                         LANES_DB=str(Path(profile.name)/"test.db"),
                         APPDATA=profile.name, LOCALAPPDATA=profile.name)
        env.start()
        cls.addClassCleanup(env.stop)
        cls.api = runpy.run_path(str(SOURCE/"lanes_app.pyw"))["API"]

    def test_recording_requires_its_own_ticket_and_native_selection(self):
        api = self.api
        window, page, decoder = Mock(), Mock(phase="shown", stopped=False), Mock()
        decoder.RecordingError = type("RecordingError", (ValueError,), {})
        decoder.load_audio.return_value = b"sample"
        pick = window.create_file_dialog
        phrase = dict(ok=True, text="A local phrase.", error="")
        def reserve():
            token = str(uuid.uuid4())
            self.assertTrue(api.write_prepare(token, "recording"))
            return token

        with patch.dict(sys.modules, recording_input=decoder), patch.object(api, "_window", window), \
                patch.object(api, "_page", page, create=True), patch.object(api, "_editor_visible", return_value=True), \
                patch.object(api._dictation, "listen") as mic, \
                patch.object(api._dictation, "transcribe", return_value=phrase) as recognize:
            self.assertFalse(api.write_prepare(str(uuid.uuid4()), "other"))
            wrong = str(uuid.uuid4())
            self.assertTrue(api.write_prepare(wrong))
            self.assertFalse(api.write_transcribe(wrong)["ok"])
            api.write_cancel(wrong)
            pick.assert_not_called()
            token = reserve()
            self.assertFalse(api.write_listen(token)["ok"])
            pick.return_value = ["selected.wav"]
            self.assertEqual(api.write_transcribe(token,"au"), phrase)
            self.assertEqual(recognize.call_args.args[2],"au")
            self.assertFalse(api.write_transcribe(token)["ok"])
            self.assertEqual(decoder.load_audio.call_args.args[0], "selected.wav")
            self.assertEqual(recognize.call_args.args[0], b"sample")
            for item in (None, [], ["a", "b"], "bad.wav"):
                pick.return_value = item
                self.assertFalse(api.write_transcribe(reserve())["ok"])
            token = reserve()
            pick.side_effect = lambda *a, **k: (api.write_cancel(token), ["private.wav"])[1]
            self.assertFalse(api.write_transcribe(token)["ok"])
            decoder.load_audio.assert_called_once()
            pick.side_effect = None
            pick.return_value = ["private.wav"]
            decoder.load_audio.side_effect = OSError("private.wav")
            self.assertNotIn("private", repr(api.write_transcribe(reserve())))
            decoder.load_audio.side_effect = decoder.RecordingError("Too long.")
            self.assertEqual(api.write_transcribe(reserve())["error"], "Too long.")
            token = reserve()
            decoder.load_audio.side_effect = lambda *a: (api.write_cancel(token), b"late")[1]
            self.assertFalse(api.write_transcribe(token)["ok"])
            recognize.assert_called_once()
            mic.assert_not_called()

    def test_recording_cancel_waits_for_decoder_cleanup(self):
        api = self.api
        window, page, decoder = Mock(), Mock(phase="shown", stopped=False), Mock()
        window.create_file_dialog.return_value = ["audio.wav"]
        decoder.RecordingError = ValueError
        entered, cancelling, release, done = Event(), Event(), Event(), Event()
        def slow(path, allowed):
            entered.set()
            while allowed():
                if release.wait(.01):
                    break
            cancelling.set()
            release.wait(3)
            return b"ignored"
        decoder.load_audio.side_effect = slow
        token = str(uuid.uuid4())
        replies, stopped = [], []
        def stop():
            stopped.append(api.write_cancel(token))
            done.set()
        with patch.dict(sys.modules, recording_input=decoder), patch.object(api, "_window", window), \
                patch.object(api, "_page", page, create=True), patch.object(api, "_editor_visible", return_value=True), \
                patch.object(api._dictation, "transcribe") as recognize:
            self.assertTrue(api.write_prepare(token, "recording"))
            worker = Thread(target=lambda: replies.append(api.write_transcribe(token)))
            worker.start()
            self.assertTrue(entered.wait(2))
            stopper = Thread(target=stop)
            stopper.start()
            try:
                self.assertTrue(cancelling.wait(1))
                self.assertFalse(done.wait(.1))
            finally:
                release.set()
                worker.join(3)
                stopper.join(3)
            self.assertEqual(stopped, [True])
            self.assertFalse(replies[0]["ok"])
            recognize.assert_not_called()
            token = str(uuid.uuid4())
            self.assertTrue(api.write_prepare(token, "recording"))
            with patch.object(api, "_editor_visible", side_effect=lambda: api.write_cancel(token) or True):
                self.assertFalse(api.write_transcribe(token)["ok"])
            window.create_file_dialog.assert_called_once()

    def test_shared_examples(self):
        examples = json.loads(Path(__file__).with_name("write_examples.json").read_text(encoding="utf8"))
        for text, expected, *options in examples:
            action, spoken, region = options + ["check", False, "keep"][len(options):]
            with self.subTest(text=text):
                reply = self.api.write_review(text, spoken, action, region)
                self.assertTrue(reply["ok"])
                raw = text.encode("utf-16-le")
                for edit in reversed(reply["items"]):
                    raw = raw[:2*edit["start"]] + edit["replacement"].encode("utf-16-le") + raw[2*edit["end"]:]
                self.assertEqual(raw.decode("utf-16-le"), expected)

    def test_desktop_draft_boundary(self):
        text = "\U0001f680" * 17997 + " I teh"
        reply = self.api.write_review(text)
        self.assertTrue(reply["ok"])
        self.assertIn((35997, 36000, "the"), [
            (e["start"], e["end"], e["replacement"]) for e in reply["items"]])
        self.assertFalse(self.api.write_review(text + "x")["ok"])
        self.assertFalse(self.api.write_review("a" * 36001)["ok"])

    def test_utf16_and_priorities(self):
        text = "😀 I recieved teh colour. She don't agree."
        result = self.api.write_review(text, False, "formal", "us")
        self.assertTrue(result["ok"])
        self.assertEqual([e["replacement"] for e in result["items"]], ["received", "the", "color", "doesn't"])
        raw = text.encode("utf-16-le")
        last = 0
        for edit in result["items"]:
            start, end = edit["start"], edit["end"]
            self.assertTrue(last <= start < end)
            self.assertEqual(raw[start*2:end*2].decode("utf-16-le"), edit["original"])
            last = end
        self.assertEqual(self.api.write_review("Um, I agree.")["items"], [])
        self.assertEqual(self.api.write_review("Um, I agree.", True)["items"][0]["category"], "speech")
        self.assertEqual(self.api.write_review("We're late.", False, "formal")["items"][0]["category"], "style")
        self.assertEqual(len(self.api.write_review("teh colour "*150, False, "check", "us")["items"]),
                         writing_assistant.MAX_SUGGESTIONS)

    def test_private_errors(self):
        for args in [(None,), ("private"*5200,), ("private", 1), ("private", False, []),
                     ("private", False, "check", "private"), ("private\ud800",)]:
            reply = self.api.write_review(*args)
            self.assertFalse(reply["ok"])
            self.assertNotIn("private", repr(reply))
        with patch.object(writing_assistant, "review", side_effect=RuntimeError("private")):
            self.assertNotIn("private", repr(self.api.write_review("private")))

    def test_lifecycle(self):
        api = self.api
        env = api.write_listen.__globals__
        window, user32 = Mock(), Mock()
        window.native.Handle.ToInt32.return_value = 7
        user32.IsWindowVisible.return_value = True
        user32.IsIconic.return_value = False
        page = TrayPage(window, lambda: False, Mock(), auto=False, on_hide=api.write_cancel)
        page._visible = Mock()
        phrase = dict(ok=True, text="A local phrase.", error="")
        with patch.object(api, "_window", window), patch.object(api, "_page", page, create=True), \
                patch.object(env["ctypes"].windll, "user32", user32), \
                patch.object(api._dictation, "_capture", return_value=phrase) as capture:
            def prepare():
                token = str(uuid.uuid4())
                self.assertTrue(api.write_prepare(token))
                return token

            self.assertFalse(api.write_prepare("private"))
            self.assertFalse(api.write_prepare([]))
            self.assertFalse(api.write_listen()["ok"])
            self.assertFalse(api.write_listen(str(uuid.uuid4()))["ok"])
            before = str(uuid.uuid4())
            self.assertTrue(api.write_cancel(before))
            self.assertFalse(api.write_prepare(before))
            token = prepare()
            self.assertTrue(api.write_cancel(token))
            self.assertFalse(api.write_listen(token)["ok"])
            self.assertFalse(api.write_prepare(token))
            expired = prepare()
            with patch.object(api, "_write_until", 0):
                self.assertFalse(api.write_listen(expired)["ok"])
            api.write_cancel(expired)
            capture.assert_not_called()
            current = prepare()
            self.assertFalse(api.write_prepare(str(uuid.uuid4())))
            self.assertFalse(api.write_listen(token)["ok"])
            self.assertTrue(api.write_cancel(token))
            self.assertEqual(api.write_listen(current), phrase)
            self.assertFalse(api.write_listen(current)["ok"])
            token = prepare()
            user32.IsIconic.return_value = True
            self.assertFalse(api.write_prepare(str(uuid.uuid4())))
            self.assertFalse(api.write_listen(token)["ok"])
            user32.IsIconic.return_value = False
            token = prepare()
            with env["_exit_lock"]:
                self.assertFalse(api.write_listen(token)["ok"])
            capture.assert_called_once()
            # A cancel while the window's visibility is being checked invalidates
            # the request before the recognition worker can start.
            user32.IsWindowVisible.side_effect = lambda handle: api.write_cancel()
            self.assertFalse(api.write_prepare(str(uuid.uuid4())))
            user32.IsWindowVisible.side_effect = None
            token = prepare()
            user32.IsWindowVisible.side_effect = lambda handle: api.write_cancel(token)
            self.assertFalse(api.write_listen(token)["ok"])
            capture.assert_called_once()
            user32.IsWindowVisible.side_effect = None
            # A cancelled worker may still be reaping its child. Do not
            # admit a replacement or allow a late success to escape.
            started, finish = Event(), Event()
            def delayed(*_):
                started.set()
                finish.wait(3)
                return phrase
            capture.side_effect = delayed
            token = prepare()
            replies = []
            worker = Thread(target=lambda: replies.append(api.write_listen(token)))
            worker.start()
            try:
                self.assertTrue(started.wait(2))
                self.assertFalse(api.write_listen(token)["ok"])
                with patch.object(api._dictation, "confirm_stop", side_effect=[False, True]) as stop:
                    self.assertFalse(api.write_cancel(token))
                    self.assertTrue(api.write_cancel(token))
                    self.assertEqual(stop.call_count, 2)
                self.assertFalse(api.write_prepare(str(uuid.uuid4())))
            finally:
                finish.set()
                worker.join(3)
            self.assertFalse(replies[0]["ok"])
            self.assertEqual(replies[0]["text"], "")
            capture.side_effect = RuntimeError("private")
            self.assertNotIn("private", repr(api.write_listen(prepare())))
            capture.side_effect = lambda *_: (page.hide(), phrase)[1]
            self.assertFalse(api.write_listen(prepare())["ok"])
            self.assertTrue(api._dictation._cancelled)
            self.assertEqual(page.phase, "hidden")
            capture.reset_mock()
            self.assertFalse(api.write_prepare(str(uuid.uuid4())))
            capture.assert_not_called()
            self.assertTrue(api.write_cancel())


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
