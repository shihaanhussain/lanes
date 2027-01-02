"""Synthetic Edge print outcomes. No browser launch, network or real sleeps."""
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pypdf import PdfWriter
import papers


def pdf(pages=1, locked=False):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(200, 300)
    if locked:
        writer.encrypt("synthetic")
    stream = io.BytesIO()
    writer.write(stream)
    return stream.getvalue()


class EdgePrintTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.page = Path(directory.name, "private.html")
        self.target = self.page.with_suffix(".pdf")
        self.box = {"stop": False}
        self.browser = self.enterContext(patch.object(papers, "edge", return_value="edge.exe"))
        self.launch = self.enterContext(patch.object(papers, "_go", return_value=(0, "")))
        self.clock = self.enterContext(patch.object(papers, "time", Mock()))
        self.clock.monotonic.side_effect = range(100)

    def print_page(self):
        papers._by_edge(self.page, self.target, self.box)

    def test_delayed_output(self):
        data = pdf(2)
        self.clock.sleep.side_effect = lambda _: self.target.write_bytes(data)
        self.print_page()
        self.clock.sleep.assert_called_once_with(.2)
        self.launch.assert_called_once()
        self.assertEqual(self.launch.call_args.kwargs["wait"], 120)
        self.assertIn("--host-resolver-rules=MAP * ~NOTFOUND", self.launch.call_args.args[0])
        self.assertIn("--proxy-server=127.0.0.1:9", self.launch.call_args.args[0])
        self.target.rename(self.page)
        self.assertEqual(self.page.read_bytes(), data)

    def test_partial_then_complete(self):
        from pypdf import PdfReader
        data = pdf(2)
        self.target.write_bytes(data[:64])
        def finish(_):
            with self.target.open("ab") as stream:
                stream.write(data[64:])
        self.clock.sleep.side_effect = finish
        with patch("pypdf.PdfReader", wraps=PdfReader) as parse:
            self.print_page()
            parse.assert_called_once()
        self.assertEqual(self.target.read_bytes(), data)
        self.launch.assert_called_once()
        self.clock.sleep.assert_called_once_with(.2)

    def test_transient_lock(self):
        data = pdf()
        with patch.object(Path, "open", side_effect=[PermissionError("private"), io.BytesIO(data)]):
            self.print_page()
        self.launch.assert_called_once()
        self.clock.sleep.assert_called_once_with(.2)

    def test_incomplete_deadline(self):
        self.target.write_bytes(pdf()[:64])
        self.clock.monotonic.side_effect = [0, 9.875, 10]
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.print_page()
        self.clock.sleep.assert_called_once_with(.125)
        self.launch.assert_called_once()

    def test_cancel_partial(self):
        self.target.write_bytes(pdf()[:64])
        self.clock.sleep.side_effect = lambda _: self.box.update(stop=True)
        with patch("pypdf.PdfReader") as parse:
            self.print_page()
            parse.assert_not_called()
        self.clock.sleep.assert_called_once()
        self.launch.assert_called_once()

    def test_cancel(self):
        self.box["stop"] = True
        self.print_page()
        self.launch.assert_not_called()
        self.box["stop"] = False
        self.clock.sleep.side_effect = lambda _: self.box.update(stop=True)
        self.print_page()
        self.clock.sleep.assert_called_once()
        self.launch.assert_called_once()

    def test_empty_or_missing(self):
        for initial in (None, b""):
            if initial is not None:
                self.target.write_bytes(initial)
            self.clock.monotonic.side_effect = [0, 0, 10]
            with self.assertRaisesRegex(ValueError, "without producing"):
                self.print_page()
        self.assertEqual(self.launch.call_count, 2)

    def test_invalid_output(self):
        for data in (b"private", pdf()[:-10], b"%PDF-1.7\nprivate\n%%EOF", pdf(0), pdf(locked=True)):
            self.target.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "^Edge produced an incomplete or unreadable PDF[.]$"):
                self.print_page()

    def test_safe_errors(self):
        self.target.write_bytes(pdf())
        for result, message in (((-1, "slow"), "timed out"), ((8, "private"), "unsuccessfully")):
            self.launch.return_value = result
            with self.assertRaisesRegex(ValueError, message) as exc:
                self.print_page()
            self.assertNotIn("private", str(exc.exception))
        self.launch.side_effect = OSError("private path")
        with self.assertRaisesRegex(ValueError, "could not run Edge") as exc:
            self.print_page()
        self.assertNotIn("private", str(exc.exception))
        self.browser.return_value = ""
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.print_page()
        self.assertEqual(self.launch.call_count, 3)
        self.clock.sleep.assert_not_called()


if __name__ == "__main__":
    main(argv=[sys.argv[0]])
