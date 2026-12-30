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
    def test_checksum_list_checks_only_the_selected_download(self):
        path = work / "Lanes copy.zip"
        path.write_bytes(b"fixture download")
        job = dict(id="123456abcdef", state="done", file=str(path))
        digest = fetch.hashlib.sha256(b"fixture download").hexdigest()
        wrong = "0" * 64
        row = f"{digest.upper()} *{path.name}"
        with patch.object(fetch, "JOBS", [job]), patch.object(fetch, "_save") as save, patch.object(fetch, "_manage") as manage:
            self.assertTrue(fetch.verify(job["id"], f"{wrong}  another.zip\r\n\r\n{row}\r\n")["ok"])
            result = fetch.verify(job["id"], f"{digest}  another.zip\n{wrong}  {path.name}")
            self.assertFalse(result["ok"])
            self.assertIn("does not match", result["said"])
            for name in fetch.SUMS.values():
                checksum = fetch.hashlib.new(name, b"fixture download").hexdigest()
                self.assertTrue(fetch.verify(job["id"], checksum)["ok"])
                self.assertTrue(fetch.verify(job["id"], f"  {checksum} *{path.name}")["ok"])
            self.assertEqual(path.read_bytes(), b"fixture download")
            self.assertEqual(job, dict(id="123456abcdef", state="done", file=str(path)))
            save.assert_not_called()
            manage.assert_not_called()

    def test_single_rows_require_the_selected_name_and_a_valid_checksum_field(self):
        digest = fetch.hashlib.sha256(b"published").hexdigest()
        path = work / "selected.zip"
        path.write_bytes(b"published")
        job = dict(id="123456abcdef", state="done", file=str(path))
        with patch.object(fetch, "JOBS", [job]):
            for text in [f"bad *{digest}.zip", f"{digest}  other.zip", f"{digest} *Selected.zip",
                         f"{digest} *../selected.zip", f"bad  {digest}"]:
                with self.subTest(text=text), patch("builtins.open", side_effect=AssertionError("read a file before validating the row")) as read:
                    self.assertFalse(fetch.verify(job["id"], text)["ok"])
                    read.assert_not_called()
            self.assertTrue(fetch.verify(job["id"], f"  {digest}\t\r\n")["ok"])
            renamed = work / ("release-" + "a" * 40 + ".zip")
            renamed.write_bytes(b"published")
            job["file"] = str(renamed)
            self.assertTrue(fetch.verify(job["id"], f"{digest}  {renamed.name}")["ok"])

    def test_checksum_rows_only_split_on_cr_and_lf(self):
        digest = "a" * 64
        for separator in ("\r", "\n", "\r\n"):
            name = "part\u2028one.zip"
            text = f"{digest}  {name}{separator}{'0' * 64} *selected.zip"
            with self.subTest(separator=separator):
                self.assertEqual(fetch._expected_sum(text, name), digest)
                self.assertEqual(fetch._expected_sum(text, "selected.zip"), "0" * 64)

    def test_checksum_list_refuses_ambiguous_or_invalid_text_before_reading(self):
        path = work / "selected.zip"
        path.touch()
        job = dict(id="abcdef123456", state="done", file=str(path))
        digest = "0" * 64
        row = f"{digest}  {path.name}"
        other = f"{digest}  other.zip"
        examples = [
            (f"{row}\n{row}", "more than one entry"),
            (f"{other}\n{digest}  ../{path.name}", "no entry"),
            (f"{other}\n{digest}  {path.name.upper()}", "no entry"),
            (f"{row}\ninvalid", "isn't a checksum"),
            (f"{digest}\n{digest}", "isn't a checksum"),
            ({"checksum": digest}, "isn't a checksum"),
            (row.ljust(fetch.SUM_TEXT_MAX + 1), "too long"),
        ]
        with patch.object(fetch, "JOBS", [job]), patch("builtins.open", side_effect=AssertionError("read a file before validating the list")) as read:
            for value, message in examples:
                with self.subTest(message=message):
                    result = fetch.verify(job["id"], value)
                    self.assertFalse(result["ok"])
                    self.assertIn(message, result["said"])
            self.assertFalse(fetch.verify("../selected.zip", digest)["ok"])
            job["state"] = "paused"
            self.assertFalse(fetch.verify(job["id"], digest)["ok"])
            read.assert_not_called()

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

    def test_fresh_copy_retains_recovery_job(self):
        url = "https://site.example/file"
        with patch.object(fetch, "JOBS", []), patch.object(fetch, "_RUN", dict(fetch._RUN, loaded=True)), \
                patch.object(fetch, "KEEP", 0), patch.object(fetch, "_manage"), patch.object(fetch, "_save"), \
                patch.object(fetch, "tools", return_value={"ffmpeg": None}):
            self.assertEqual(fetch.add(url, "file", "Test", destination=str(work)), "")
            original = fetch.JOBS[0]
            self.assertTrue(fetch.fresh_copy(original["id"]))
            original.update(state="failed", error=fetch.plain_error(fetch.filedl.RecoveryBlocked()))
            partial = Path(fetch._work(original), "data.part")
            partial.parent.mkdir()
            partial.write_bytes(b"saved bytes")
            Path(partial.parent, "data.json").write_text("{}")

            self.assertEqual(fetch.fresh_copy(original["id"]), "")
            self.assertTrue(fetch.fresh_copy(original["id"]))
            kept, fresh = fetch.JOBS
            self.assertIs(kept, original)
            self.assertEqual(partial.read_bytes(), b"saved bytes")
            self.assertEqual((fresh["url"], fresh["folder"], fresh["state"]), (url, str(work), "waiting"))
            self.assertNotEqual(fetch._work(original), fetch._work(fresh))

            # A plain network failure with saved bytes outlives the history limit; one without doesn't.
            fresh.update(state="failed", error="No connection")
            original.update(error="No connection")
            self.assertEqual(fetch.add(url + "2", "file", "Next", destination=str(work)), "")
            self.assertIn(original, fetch.JOBS)
            self.assertNotIn(fresh, fetch.JOBS)
            self.assertEqual(partial.read_bytes(), b"saved bytes")
            self.assertTrue(fetch._saved(dict(original, folder=str(work / "drive that is away"))))

    def test_fresh_copy_uses_the_renewed_link(self):
        keep_save = fetch._save
        old, new = "https://site.example/file?token=old", "https://site.example/file?token=new"
        with patch.object(fetch, "JOBS", []), patch.object(fetch, "_RUN", dict(fetch._RUN, loaded=True)), \
                patch.object(fetch, "_manage"), patch.object(fetch, "_save"), patch.object(fetch, "tools", return_value={"ffmpeg": None}), \
                patch.object(fetch, "_ask", return_value={"ok": True, "same": False}):
            fetch.add(old, "file", "Test", destination=str(work))
            job = fetch.JOBS[0]
            job["state"] = "paused"
            self.assertTrue(fetch.fresh_copy(job["id"]))
            self.assertIn("fresh copy", fetch.relink(job["id"], new))
            self.assertEqual(job["url"], old)
            rows = []
            job.update(size=0, pct=None)
            with patch.object(fetch.store, "put", side_effect=lambda k, v: rows.extend(v)):
                keep_save()
            with patch.object(fetch, "JOBS", []), patch.object(fetch, "_RUN", dict(fetch._RUN, loaded=False)), \
                    patch.object(fetch.store, "get", return_value=rows):
                fetch._load()
                self.assertEqual(fetch.JOBS[0]["renewed"], new)
                self.assertTrue(fetch._fresh_copy_available(fetch.JOBS[0]))
            self.assertEqual(fetch.fresh_copy(job["id"]), "")
            self.assertEqual([j["url"] for j in fetch.JOBS], [old, new])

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
