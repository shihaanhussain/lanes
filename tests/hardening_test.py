"""Offline regression checks. Run with tests/run_checks.py hardening."""
import asyncio, base64, ctypes, os, runpy, sys, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

scratch = tempfile.TemporaryDirectory()
os.environ.update(LANES_HOME=scratch.name, LANES_DB=str(Path(scratch.name) / "test.db"))
sys.path.insert(0, sys.argv[1])
import aihelp as ai, fetch, phone, proxies as px, store, torrents as tor


class Settings(unittest.TestCase):
    def setUp(self):
        self.before = dict(flags=9, server="work:80", bypass="work", auto="")
        self.win = Mock()
        self.win.read.return_value = self.before
        self.win.write.side_effect = lambda v: setattr(self.win.read, "return_value", dict(v))
        self.enterContext(patch.object(px, "WIN", self.win))
        self.enterContext(patch.object(px, "_relay", Mock(port=12345)))
        for k in ("proxy_use", "proxy_undo", "proxies"):
            store.delete(k)
        self.i = px.save("test", "socks5", "127.0.0.1:9999")["id"]

    def test_layout(self):
        if ctypes.sizeof(ctypes.c_void_p) == 8:
            self.assertEqual((ctypes.sizeof(px._Option), px._Option.value.offset, ctypes.sizeof(px._List),
                              px._List.connection.offset, px._List.options.offset), (16, 8, 32, 8, 24))

    def test_external_edit(self):
        px.choose("apps", self.i)
        changed = self.win.read.return_value = dict(self.win.read(), flags=1, bypass="new")
        self.assertTrue(px.state()["lost"])
        px.stop()
        self.assertEqual(self.win.read(), changed)

    def test_live_owner(self):
        px.choose("apps", self.i)
        with patch.object(px.os, "getpid", return_value=999999), patch.object(px.psutil, "Process") as proc:
            proc.return_value.create_time.return_value = store.get("proxy_undo")["born"]
            self.win.reset_mock()
            px.start()
            px.stop()
            self.win.write.assert_not_called()

    def test_no_recovery_hook(self):
        self.win.at_sign_in.side_effect = OSError()
        self.assertTrue(px.choose("apps", self.i))
        self.assertEqual(self.win.read(), self.before)
        self.assertFalse(store.get("proxy_undo"))

    def test_persist_failure(self):
        put = store.put
        def save(k, v):
            if k == "proxy_use":
                raise OSError()
            put(k, v)
        with patch.object(store, "put", save):
            try:
                px.choose("apps", self.i)
            except OSError:
                pass
        self.assertEqual(self.win.read(), self.before)

    def test_partial_write(self):
        def fail_once(v):
            self.win.read.return_value = v
            self.win.write.side_effect = lambda v: setattr(self.win.read, "return_value", dict(v))
            raise OSError()
        self.win.write.side_effect = fail_once
        self.assertTrue(px.choose("apps", self.i))
        self.assertEqual(self.win.read(), self.before)
        self.assertFalse(store.get("proxy_undo"))

    def test_silent_failure(self):
        self.win.write.side_effect = None
        self.assertTrue(px.choose("apps", self.i))
        self.assertFalse(px._use()["apps"])

    def test_retry_restore(self):
        px.choose("apps", self.i)
        self.win.write.side_effect = None
        self.assertTrue(px.choose("apps", ""))
        self.assertIsNotNone(store.get("proxy_undo"))

    def test_missing_download(self):
        store.put("proxy_use", {"downloads": "gone"})
        with self.assertRaises(OSError):
            px.env()

    def test_missing_torrent(self):
        store.put("proxy_use", {"torrents": "gone"})
        with self.assertRaises(px.Problem):
            px.for_torrents()

    def test_changed_endpoint(self):
        with patch.object(px, "_seal", side_effect=lambda b, *a: b):
            px.save("test", "socks5", "127.0.0.1:9999", "me", "sample", self.i)
            px.save("test", "socks5", "127.0.0.1:9998", "me", None, self.i)
            self.assertFalse(px._find(self.i)["secret"])

    def test_switch_download(self):
        px.choose("downloads", self.i)
        px._relay.reset_mock()
        px.choose("downloads", "")
        px._relay.cut.assert_any_call("downloads")

    def test_active_checks(self):
        with patch.object(fetch, "_checking", 1, create=True):
            self.assertTrue(px.choose("downloads", self.i))

    def test_live_torrent(self):
        helper = Mock()
        jobs = {"one": {"id": "one", "state": "running"}}
        with patch.multiple(tor, _helper=helper, _road=None, _jobs=jobs, _live={"one": {}}, _told=None):
            helper.close.side_effect = lambda: self.assertFalse(px._use()["torrents"])
            self.assertFalse(px.choose("torrents", self.i))
            helper.close.assert_called_once()
            self.assertEqual(jobs["one"]["state"], "waiting")

    def test_undo_record_failure(self):
        with patch.object(store, "put", side_effect=OSError()):
            self.assertTrue(px.choose("apps", self.i))
            self.win.write.assert_not_called()
            self.assertNotEqual(self.win.at_sign_in.call_args, unittest.mock.call(True))

    def test_partial_fields(self):
        def fail(v):
            self.win.read.return_value = dict(self.before, server=v["server"], flags=3)
            self.win.write.side_effect = lambda v: setattr(self.win.read, "return_value", dict(v))
            raise OSError()
        self.win.write.side_effect = fail
        self.assertTrue(px.choose("apps", self.i))
        self.assertEqual(self.win.read(), self.before)

    def test_running_direct(self):
        with patch.dict(fetch._RUN, threads={"job": object()}):
            self.assertTrue(px.choose("downloads", self.i))
            self.assertFalse(px._use()["downloads"])


class Routes(unittest.TestCase):
    def setUp(self):
        self.road = "http://job:sample@127.0.0.1:8888"
        self.enterContext(patch.object(fetch, "road", [lambda: {"HTTPS_PROXY": self.road}]))
        self.enterContext(patch.dict(os.environ, LANES_PROXY=self.road))

    def test_phone_dns(self):
        with patch.object(phone, "_addresses", return_value=["93.184.216.34"]) as dns:
            self.assertFalse(phone._public_link("https://example.com/post"))
            dns.assert_not_called()

    def test_browser(self):
        with patch.object(fetch.siteview, "opener", [Mock(return_value={})]) as op, patch.object(fetch.siteview, "pick", return_value=[]):
            self.assertIn("error", fetch.watch("https://example.com/"))
            op[0].assert_not_called()

    def test_reddit(self):
        with patch.object(fetch.reddit, "ours", return_value=True), patch.object(fetch.reddit, "find", side_effect=ValueError()) as find:
            fetch.probe("https://example.com/")
            find.assert_not_called()

    def test_worker_proxy(self):
        opts = fetch.options(dict(tools={"ffmpeg": None, "js": {}}, kind="best", work="."), print)
        self.assertEqual(opts.get("proxy"), self.road)

    def test_retry_guard(self):
        with patch.object(sys, "addaudithook") as install:
            fetch._only_relay(self.road)
        guard = install.call_args.args[0]
        guard("socket.connect", (None, ("127.0.0.1", 8888)))
        for event, args in (("socket.getaddrinfo", ("files.example", 80)),
                            ("socket.connect", (None, ("127.0.0.1", 80))),
                            ("subprocess.Popen", ("ffmpeg", ["ffmpeg", "-i", "https://example.com/"]))):
            with self.assertRaises(OSError):
                guard(event, args)

    def test_error(self):
        self.assertNotIn("sample", fetch.plain_error("Bad proxy " + self.road))

    def test_torrent_failure(self):
        jobs = {i: dict(state="waiting", at=i, published=[], selected=[]) for i in (1, 2)}
        with patch.multiple(tor, _jobs=jobs, _live={}, _helper=None, _road=None, Helper=Mock(), _submit=Mock(),
                            ROAD=[lambda: {"host": "example.org"}]), patch.object(store, "get", return_value=True), \
                patch.object(tor, "limits", return_value=tor._DEFAULT), patch.object(fetch, "prefs", return_value={"limit": 0}):
            tor.Helper.return_value.call.side_effect = tor.Problem("bad")
            tor._round()
            tor._submit.assert_not_called()

    def helper(self):
        lt = Mock()
        lt.alert.category_t = NS(error_notification=1, storage_notification=2, status_notification=4)
        lt.proxy_type_t.socks5 = 2
        lt.torrent_flags = NS(default_dont_download=1, paused=2, auto_managed=4, override_web_seeds=8)
        with patch.dict(sys.modules, libtorrent=lt), patch.object(sys, "argv", ["torhelper.py"]):
            h = runpy.run_path(str(Path(tor.__file__).with_name("torhelper.py")))
        return lt, h

    def test_torrent_seeds(self):
        lt, h = self.helper()
        h["road"]("proxy.example", 1080)
        p = lt.parse_magnet_uri.return_value = NS(flags=0, url_seeds=["x"], http_seeds=["y"])
        h["add"]("id", ".", "progress", magnet="stub")
        self.assertTrue(p.flags & 8 and not p.url_seeds and not p.http_seeds)

    def test_torrent_session(self):
        lt, h = self.helper()
        lt.session.assert_not_called()
        h["road"]("proxy.example", 1080)
        s = lt.session.call_args.args[0]
        self.assertTrue(s["proxy_hostnames"] and s["proxy_peer_connections"] and s["proxy_tracker_connections"])
        self.assertFalse(s["enable_dht"] or s["enable_lsd"] or s["listen_interfaces"])


class AI(unittest.TestCase):
    def setUp(self):
        self.c = ai.Control(Mock(), lambda: False, lambda q: self.c.answer(q["id"], True))
        self.c.on = True
        self.c._blocked = lambda: False
        self.c._read = Mock(return_value={"items": []})
        self.enterContext(patch.dict(sys.modules, lanes=NS(profiles=lambda: {"Work": {}}, ACTIVE=None)))
        self.app = dict(id="a", name="Editor", lanes=dict(search="yes", mode="ask", tidy="ask"))
        store.put("ai_apps", [self.app])
        store.put("ai_on", True)

    def call(self, name, *args, connected=lambda: True):
        return self.c.run([name, "a", "test", str(time.monotonic() + 5), *args], connected=connected)

    def test_private_query(self):
        self.call("search_files", "api_key=sample")
        self.assertNotIn("sample", str(self.c.recent))

    def test_private_text(self):
        self.assertTrue(ai._private("pass%2577ord=sample"))
        self.assertTrue(ai._private("api\u200b_key=sample"))

    def test_disconnect(self):
        self.assertFalse(self.call("search_files", "notes", connected=iter([True, False]).__next__)["ok"])

    def test_duplicate_app(self):
        store.put("ai_apps", [self.app, dict(self.app, lanes={"search": "no"})])
        self.assertFalse(self.call("search_files", "notes")["ok"])

    def test_tidy_rename(self):
        p = dict(id="plan", items=[dict(name="a", new="b", folder="Docs", size=1)])
        tidy = NS(roots=lambda: [r"C:\Downloads"], plan=lambda *a, **kw: p, go=Mock(return_value=""))
        def rename(q):
            p["items"][0]["new"] = "c"
            self.c.answer(q["id"], True)
        self.c.show = rename
        with patch.dict(sys.modules, tidy=tidy):
            self.assertFalse(self.call("tidy_downloads")["ok"])
            tidy.go.assert_not_called()

    def test_tidy_last_check(self):
        p = dict(id="plan", items=[dict(name="a", folder="Docs")])
        live = [True]
        def plan(root, keep=True):
            if keep:
                live[0] = False
            return p
        tidy = NS(roots=lambda: [r"C:\Downloads"], plan=plan, go=Mock(return_value=""))
        with patch.dict(sys.modules, tidy=tidy):
            self.assertFalse(self.call("tidy_downloads", connected=lambda: live[0])["ok"])
            tidy.go.assert_not_called()

    def test_revoke_during_read(self):
        self.c._read.side_effect = lambda *a: {"items": []}
        with patch.object(ai, "_sent", side_effect=lambda *a: (self.c._changed(), ("none", []))[1]):
            self.assertFalse(self.call("search_files", "notes")["ok"])

    def test_cancel_flood(self):
        for i in range(ai.PER_MINUTE + 1):
            self.c.run(["cancel", "test" if not i else str(i)])
        self.assertFalse(self.call("search_files", "notes")["ok"])

    def test_duplicate_label(self):
        with patch.object(self.c, "switch", return_value=""):
            self.assertTrue(self.c.connect("other", "Editor"))


class Pipe:
    def __init__(self):
        self.data = b""
        self.closed = False

    def write(self, data):
        self.data += data

    async def drain(self):
        pass

    def close(self):
        self.closed = True

    def write_eof(self):
        pass


class Relay(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.relay = px.Relay()
        self.dest, self.client = Pipe(), Pipe()
        self.answer = asyncio.StreamReader()
        self.enterContext(patch.object(px, "_use", return_value={"apps": "a", "downloads": "b"}))
        self.enterContext(patch.object(px, "_find", side_effect=lambda i: dict(kind="socks5") if i else None))
        self.dial = self.enterContext(patch.object(px, "_dial", return_value=(self.answer, self.dest)))

    async def exchange(self, method=b"GET", extra=b"", data=b"", reply=b"200 OK\r\nContent-Length: 0\r\n\r\n", eof=True):
        reader = asyncio.StreamReader()
        reader.feed_data(method + b" http://test.example/a HTTP/1.1\r\nHost: test.example\r\n" + extra + b"\r\n" + data)
        reader.feed_eof()
        self.answer.feed_data(b"HTTP/1.1 " + reply)
        if eof:
            self.answer.feed_eof()
        task = asyncio.create_task(self.relay._client(reader, self.client))
        _, waiting = await asyncio.wait([task], timeout=.5)
        if waiting:
            task.cancel()
        await task
        self.assertFalse(waiting, "still waiting for EOF")
        self.assertFalse(self.relay.open)
        self.assertTrue(self.client.closed)

    async def test_one_body(self):
        await self.exchange(b"POST", b"Content-Length: 3\r\n", b"abcEXTRA")
        self.assertEqual(self.dest.data.partition(b"\r\n\r\n")[2], b"abc")

    async def test_bad_headers(self):
        for h in (b"Content-Length: 1\r\nContent-Length: 2", b"Transfer-Encoding: chunked\r\nContent-Length: 0",
                  b"Host: other.example", b"bad header", b" leading: space", b"X: one\ntwo"):
            with self.subTest(h=h):
                self.answer = asyncio.StreamReader()
                self.dial.return_value = self.answer, self.dest
                self.dial.reset_mock()
                await self.exchange(extra=h + b"\r\n")
                self.dial.assert_not_called()

    async def test_old_route(self):
        credential = base64.b64encode(("old:" + self.relay.key).encode())
        await self.exchange(extra=b"Proxy-Authorization: Basic " + credential + b"\r\n")
        self.dial.assert_not_called()

    async def test_wrong_key(self):
        await self.exchange(extra=b"Proxy-Authorization: Basic dGVzdA==\r\n")
        self.dial.assert_not_called()

    async def test_reply_end(self):
        for method, reply in [(b"HEAD", b"200 OK\r\nContent-Length: 9\r\n\r\n"),
                              (b"GET", b"204 Empty\r\n\r\n"), (b"GET", b"304 Same\r\n\r\n"),
                              (b"GET", b"200 OK\r\nContent-Length: 2\r\n\r\nok"),
                              (b"GET", b"200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\nok\r\n0\r\n\r\n")]:
            with self.subTest(reply=reply):
                self.answer = asyncio.StreamReader()
                self.dial.return_value = self.answer, self.dest
                await self.exchange(method, reply=reply, eof=False)
                self.assertIn(b"HTTP/1.1 " + reply.split(b"\r\n")[0], self.client.data)

    async def test_chunk_request(self):
        body = b"2\r\nok\r\n0\r\n\r\n"
        await self.exchange(b"POST", b"Transfer-Encoding: chunked\r\n", body + b"more")
        self.assertEqual(self.dest.data.partition(b"\r\n\r\n")[2], body)

    async def test_expect(self):
        await self.exchange(b"POST", b"Expect: 100-continue\r\nContent-Length: 3\r\n", b"abc")
        self.assertIn(b"100 Continue", self.client.data)
        self.assertNotIn(b"Expect:", self.dest.data)

    async def test_half_close(self):
        r = asyncio.StreamReader()
        r.feed_eof()
        self.answer.feed_data(b"last")
        self.answer.feed_eof()
        await self.relay._both(r, self.client, self.answer, self.dest)
        self.assertEqual(self.client.data, b"last")

    async def test_idle(self):
        r = asyncio.StreamReader()
        timeout = asyncio.timeout
        with patch.object(asyncio, "timeout", side_effect=lambda delay: timeout(delay)) as clock:
            task = asyncio.create_task(self.relay._both(r, self.client, self.answer, self.dest))
            await asyncio.sleep(0)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            clock.assert_called()
            self.assertFalse([t for t in asyncio.all_tasks() if t is not asyncio.current_task()])

    async def test_capacity(self):
        self.relay.open.update({n: ("", "") for n in range(px.OPEN_MOST)})
        r = asyncio.StreamReader()
        r.feed_data(b"GET http://test.example/ HTTP/1.1\r\nHost: test.example\r\n\r\n")
        r.feed_eof()
        self.answer.feed_eof()
        await self.relay._client(r, self.client)
        self.dial.assert_not_called()


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
