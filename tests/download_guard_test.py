"""Offline regression checks. All files are disposable, all network operations mocked."""
import json, os, socket, sys, unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

root, work = map(Path, sys.argv[1:3])
work.mkdir(exist_ok=True, parents=True)
os.environ.update(LANES_HOME=str(work), LANES_DB=str(work / "test.db"))
sys.path.insert(0, str(root))
import fetch


class Checks(unittest.TestCase):
    def test_full_address(self):
        for url in ["https://user@site.example/file", "https://site.example:0/file",
                    "http://site.example:bad/a", "http://some.local./file",
                    "http://site.example/a\x00b", "https://bad.example\\x/test",
                    "https://localhost.localhost/page", "https://site.example/%zz"]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                fetch.check_url(url)
        for url in ["https://café.example/a%20b?key=x%2By#v", "http://a.example:8080/foo"]:
            self.assertEqual(fetch.check_url(url), url)

    def test_resolved_address(self):
        # Capture just this worker's hook and resolver without installing a process hook.
        answers = [(2, 1, 6, "", ("93.184.215.14", 443))]
        with patch.object(socket, "getaddrinfo", return_value=answers), patch.object(sys, "addaudithook") as register:
            fetch._only_public()
            audit = register.call_args.args[0]
            self.assertEqual(socket.getaddrinfo("site.example", 443), answers)
            answers.append((2, 1, 6, "", ("192.168.1.1", 443)))
            with self.assertRaises(OSError):
                socket.getaddrinfo("site.example", 443)
            audit("socket.connect", (None, ("93.184.215.14", 443)))
            for address in ["127.0.0.1", "10.1.1.1", "::1", "::ffff:192.168.2.3", "169.254.169.254", "224.1.1.1"]:
                with self.assertRaises(OSError):
                    audit("socket.connect", (None, (address, 443)))

    def test_media_mark(self):
        job = dict(id="123456abcdef", state="running", folder=str(work), kind="best",
                   fmt="original", title="A video", tags=False, ref="", auto=False,
                   url="https://site.example/video", subs="")
        def worker(request):
            src = Path(request["work"]) / "movie.mp4"
            src.write_bytes(b"test")
            return MagicMock(stdout=[json.dumps(dict(done=True, file=str(src)))])
        with patch.object(fetch, "_start", worker), patch.object(fetch, "tools", return_value={}), \
                patch.object(fetch.dltools, "newer", return_value=("", "")):
            fetch._one(job)
        self.assertEqual(job["state"], "done")
        self.assertIn("ZoneId=3", Path(job["file"] + ":Zone.Identifier").read_text())


unittest.main(argv=[sys.argv[0]])
