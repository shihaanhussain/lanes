"""Session history and privacy tests. All clipboard calls use in-memory fakes."""
import sys
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import clipboard_history as clips


class Fake:
    def __init__(self):
        self.seq = 17
        self.value = "before opt-in"
        self.reads = self.writes = 0

    def sequence(self):
        return self.seq

    def read(self, expected):
        self.reads += 1
        return self.value

    def write(self, text):
        self.seq += 1
        self.writes += 1
        self.value = text


class History(unittest.TestCase):
    def setUp(self):
        self.fake = Fake()
        self.factory = Mock(return_value=self.fake)
        self.h = clips._Session(self.factory)
        worker = patch.object(clips.threading, "Thread")
        self.start = worker.start().return_value.start
        self.addCleanup(worker.stop)
        self.addCleanup(self.h.enable, False)

    def push(self, text):
        self.fake.seq += 1
        self.fake.value = text
        self.h._poll(self.h.stop)

    def items(self):
        return self.h.state()["items"]

    def test_opt_in_and_no_previous_text(self):
        self.assertFalse(self.h.state()["enabled"])
        self.h._poll(None)
        self.factory.assert_not_called()
        self.start.assert_not_called()
        self.h.enable(True)
        self.h._poll(self.h.stop)
        self.h.enable(True)
        self.start.assert_called_once()
        self.assertEqual(self.fake.reads, 0)
        self.assertEqual(self.items(), [])
        self.push("new sample")
        self.assertEqual(self.items()[0]["text"], "new sample")
        self.h._poll(self.h.stop)
        self.assertEqual(self.fake.reads, 1)
        self.assertNotIn("items", self.h.state(self.h.revision))

    def test_pin_copy_delete_and_unknown_item(self):
        self.h.enable(True)
        self.push("One")
        row = self.items()[0]
        self.h.change(row["id"], "pin")
        self.push("Two")
        self.push("One")
        self.assertEqual(len(self.items()), 2)
        self.assertTrue(self.items()[0]["pinned"])
        self.h.change(row["id"], "copy")
        self.assertEqual(self.fake.writes, 1)
        self.assertEqual(self.fake.value, "One")
        self.h.change(row["id"], "delete")
        with self.assertRaises(ValueError):
            self.h.change(row["id"], "copy")
        self.assertEqual(self.fake.writes, 1)

    def test_disable_reenable_and_clear(self):
        self.h.enable(True)
        self.push("Pinned")
        self.h.change(self.items()[0]["id"], "pin")
        old = self.h.stop
        self.assertEqual(self.h.enable(False)["items"], [])
        self.assertTrue(old.is_set())
        self.push("not observed")
        self.h.enable(True)
        self.h._poll(old)
        self.h._poll(self.h.stop)
        self.assertEqual(self.items(), [])
        self.push("fresh")
        self.assertEqual(self.h.clear()["items"], [])
        self.h._poll(self.h.stop)
        self.assertEqual(self.items(), [])
        self.assertEqual(self.fake.writes, 0)

    def test_inflight_read_cannot_restore_items(self):
        for method in (self.h.clear, lambda: self.h.enable(False)):
            self.h.enable(True)
            def during_read(seq):
                method()
                return "stale value"
            self.fake.read = during_read
            self.push("stale value")
            self.assertEqual(self.items(), [])

    def test_unavailable_clipboard(self):
        self.h.enable(True)
        with patch.object(self.fake, "read", side_effect=BlockingIOError()):
            self.push("retry")
        self.assertEqual(self.items(), [])
        self.h._poll(self.h.stop)
        self.assertEqual(self.items()[0]["text"], "retry")
        self.fake.seq = 0
        self.h._poll(self.h.stop)
        self.push("unknown baseline")
        self.assertEqual(len(self.items()), 1)

    def test_secrets_and_size(self):
        self.h.enable(True)
        for sample in ("", "   ", "password: dummy", "Bearer sample", "123456", "test0001!",
                       "-----BEGIN PRIVATE KEY-----", "https://user:pass@example.org", "A"*80000,
                       "1111 2222 3333 4444", "ghp_example", "a\x00b", "\ud800"):
            self.push(sample)
        self.assertEqual(self.items(), [])
        self.push("Sample\n日本語")
        self.assertEqual(self.items()[0]["text"], "Sample\n日本語")

    def test_pins_and_capacity(self):
        self.h.enable(True)
        with patch.object(clips, "LIMIT", 2):
            self.push("keep")
            self.h.change(self.items()[0]["id"], "pin")
            self.push("drop")
            self.push("next")
            self.assertEqual([r["text"] for r in self.items()], ["next", "keep"])
            self.h.change(self.items()[0]["id"], "pin")
            self.push("no space")
            self.assertEqual([r["text"] for r in self.items()], ["next", "keep"])

    def test_privacy_before_text_reads(self):
        # Construct no real native handles. Only a synthetic format list is consulted.
        win = object.__new__(clips._Windows)
        win.u = Mock()
        win.sequence = lambda: 1
        for fmt in (clips._EXCLUDE, clips._HISTORY, clips._CLOUD,
                    "Clipboard Viewer Ignore", "Password Manager", "custom format", 2, 15):
            win._formats = lambda: {clips.TEXT: clips.TEXT, fmt: 0xc123}
            win._bytes = Mock(return_value=b"\0"*4)
            self.assertIsNone(win.read(1), fmt)
            self.assertTrue(all(call.args[0] != clips.TEXT for call in win._bytes.call_args_list))
        self.assertEqual(win.u.CloseClipboard.call_count, 8)
        for marker in (clips._HISTORY, clips._CLOUD):
            self.assertFalse(clips._safe_formats([clips.TEXT, marker], lambda f:b""))
            self.assertTrue(clips._safe_formats([clips.TEXT, marker], lambda f:b"\x01\0\0\0"))
        self.assertTrue(clips._safe_formats([clips.TEXT, 1, 7, 16, "HTML Format"], None))
        self.assertFalse(clips._safe_formats([2], None))


    def test_generated_copy_uses_exclusion_writer_without_history(self):
        with patch.object(clips, "_Windows") as win:
            for invalid in (None, "", "a"*129, "a\x00b", "a\n", []):
                self.assertFalse(clips.copy_generated(invalid))
            win.assert_not_called()
            self.assertTrue(clips.copy_generated("aB_-012"))
            win.return_value.write.assert_called_once_with("aB_-012")
            win.return_value.write.side_effect = BlockingIOError()
            self.assertFalse(clips.copy_generated("x"))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]], verbosity=2)

