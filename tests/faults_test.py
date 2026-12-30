"""Recovery and file failures with fake devices, fake processes and local files only."""
import os, shutil, sys, threading, time, unittest, zipfile
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
root = Path(sys.argv[2]).resolve()
root.mkdir(parents=True)
os.environ.update(LANES_HOME=str(root), LANES_DB=str(root / "lanes.db"))
import lanes, gamescreen, tweaks, store, convert, filer, filekit, dupes, tobin


original_ours = lanes._ours


class Faults(unittest.TestCase):
    def test_early_quit(self):
        import temps, json
        path = root/"temps.json"
        points = [[round(time.time()),20,None,None,None,None]]
        path.write_text(json.dumps(points))
        with patch.multiple(temps, FILE=path, _PTS=[], _STATE=dict(loaded=False,saved=0)):
            temps.save()
            self.assertEqual(json.loads(path.read_text()),points)

    def test_folder_allocations(self):
        import ctypes, finder, junk
        buf = ctypes.create_unicode_buffer(str(root))
        def give(guid, flags, token, out):
            ctypes.cast(out, ctypes.POINTER(ctypes.c_void_p))[0] = ctypes.addressof(buf)
            return 0
        with patch.object(ctypes.windll.shell32,"SHGetKnownFolderPath",side_effect=give), \
                patch.object(ctypes.windll.ole32,"CoTaskMemFree") as free:
            self.assertEqual(junk.downloads(),root)
            self.assertEqual(finder._known("00"*16,"Pictures"),str(root))
            self.assertEqual(free.call_count,2)

    def test_long_document(self):
        import papers
        path = root/"chapter.md"
        path.write_bytes(b"x"*900000+b"end")
        self.assertTrue(papers.words(path,"md",dict(stop=False)).endswith("end"))
        pages = []
        def print_page(page, part, box):
            pages.append(page.read_text(encoding="utf-8"))
            part.write_bytes(b"%PDF-1.7")
        with patch.object(papers,"have",return_value={"edge":True}), patch.object(papers,"_by_edge",print_page):
            papers.convert(path,root/"chapter.pdf","doc","PDF",None,dict(stop=False),lambda pct: None)
        self.assertTrue(pages[0].endswith("end</pre>"))

    def test_encoder_gone(self):
        import recorder, subprocess
        for probe in (True, False):
            with self.subTest(probe=probe):
                take = recorder.Take(dict(box=[0,0,10,10],ffmpeg="fake",kind="mp4",out=str(root/f"lost{probe}.mp4")))
                take.work.mkdir()
                take.proc, take.t0 = Mock(), time.perf_counter()-1
                take.proc.wait.return_value = 0
                (take.work/"picture.mkv").write_bytes(b"video")
                with patch.object(recorder,"info",return_value={} if probe else {"secs":1}), \
                        patch.object(subprocess,"run",side_effect=FileNotFoundError):
                    why = take.finish()
                take.clean()
                self.assertIn(".mkv",why)
                self.assertEqual(take.out.with_suffix(".mkv").read_bytes(),b"video")

    def test_quick_edit(self):
        import finder
        d = root/"docs"
        d.mkdir()
        path = d/"test.txt"
        with patch.object(finder,"db_path",return_value=root/"test.db"):
            for n, word in enumerate(("before","edited")):
                path.write_text(word)
                t = 1700000000+n/2
                os.utime(path,(t,t))
                finder.build([str(d)],pictures=False)
            self.assertTrue(finder.search("edited")["items"])

    def test_recording_collision(self):
        import recorder, subprocess
        for failed in (False, True):
            d = root/str(failed)
            d.mkdir()
            take = recorder.Take(dict(box=[0,0,10,10],ffmpeg="fake",kind="mp4",out=str(d/"test.mp4")))
            take.work.mkdir()
            take.proc, take.t0 = Mock(), time.perf_counter()-1
            take.proc.wait.return_value = 0
            (take.work/"picture.mkv").write_bytes(b"new")
            if not failed:
                (take.work/"done.mp4").write_bytes(b"new")
            old = take.out.with_suffix(".mkv") if failed else take.out
            old.write_bytes(b"mine")
            with patch.object(recorder,"info",return_value={"secs":1}), \
                    patch.object(subprocess,"run",return_value=subprocess.CompletedProcess(["fake"],int(failed))):
                take.finish()
            self.assertEqual(old.read_bytes(),b"mine")
            self.assertIn(b"new",[p.read_bytes() for p in d.iterdir() if p.is_file()])

    def test_picker_collision(self):
        import shots
        from PIL import Image
        path = root/"Screenshot first.png"
        path.write_bytes(b"mine")
        picker = Mock(mode="area",out=str(path),x0=0,y0=0,shot=Image.new("RGB",(10,10)))
        with patch.object(shots,"folder",return_value=root):
            shots.Picker.take(picker,0,0,10,10,0)
        self.assertEqual(path.read_bytes(),b"mine")
        self.assertTrue(Path(picker.end.call_args.args[0]["path"]).is_file())

    def test_drive_gone(self):
        import tidy
        i = dict(name="a", folder=str(root), to=str(root/"a"), size=1, mtime=1)
        with patch.multiple(tidy, _same=Mock(return_value=True), _open_now=Mock(return_value=False),
                            _write=Mock(), _told_downloads=Mock(), _saw=Mock(), roots=Mock(return_value=[str(root)])), \
                patch.object(Path,"exists",side_effect=[False]*20+[AssertionError("walked past drive root")]), \
                patch.object(os.path,"isdir",return_value=False):
            r = tidy._run(dict(root=str(root),id="a"),[i],False)
            self.assertEqual(r["left"], [("That drive isn't connected",1)])

    def test_filename_digits(self):
        self.assertEqual(len(sorted([dict(name=x,dir=False) for x in ("٣","a")],key=filer._order)),2)

    def test_changed_range(self):
        import filedl, io
        work = root/"range"
        work.mkdir()
        from email.message import Message

        info = dict(url="https://example.org/a", page=False, ranges=True, total=3, same='"v1"', marks=[], name="a")
        headers = {"Content-Range": "bytes 0-2/3", "Content-Length": "3", "ETag": '"v1"'}

        def response(status=206, url=info["url"], fields=headers, extra=()):
            r = io.BytesIO(b"abc")
            r.status, r.url, r.headers = status, url, Message()
            for name, value in [*fields.items(), *extra]:
                r.headers[name] = value
            return r

        def again(r):  # the site gives the same answer each time it is asked
            def answer(*_):
                one = io.BytesIO(b"abc")
                one.status, one.url, one.headers = r.status, r.url, r.headers
                return one
            return answer

        with patch.object(filedl, "sniff", return_value=info):
            invalid = [
                response(url="https://other.example/a"),
                response(fields={**headers, "Content-Range": "bytes 0-2/4"}),
                response(fields={**headers, "Content-Range": "bytes 1-3/3"}),
                response(fields={**headers, "Content-Length": "4"}),
                response(fields={**headers, "ETag": '"v2"'}),
                response(fields={**headers, "ETag": 'W/"v1"'}),
                response(fields={k: v for k, v in headers.items() if k != "ETag"}),
                response(fields={**headers, "Content-Type": "multipart/byteranges; boundary=parts"}),
                response(fields={**headers, "Transfer-Encoding": "chunked"}),
                response(fields={**{k: v for k, v in headers.items() if k != "Content-Length"}, "Transfer-Encoding": "chunked "}),
                response(extra=[("ETag", '"v2"')]),
                response(extra=[("Content-Type", "application/octet-stream"), ("Content-Type", "multipart/byteranges; boundary=x")]),
            ]
            for r in invalid:
                with patch.object(filedl, "_open", side_effect=again(r)), self.assertRaises(filedl.Changed):
                    filedl.run(info["url"], work, Mock(), filedl.Pace())
                self.assertEqual((work / "data.part").stat().st_size, 0)
                shutil.rmtree(work)
                work.mkdir()
            chunked = {**{k: v for k, v in headers.items() if k != "Content-Length"}, "Transfer-Encoding": "chunked"}
            for fields in (headers, chunked, {**headers, "Content-Range": "Bytes 0-2/3"},
                           {**headers, "Content-Range": "bytes 0-2/*"}, {**headers, "Content-Encoding": "x-gzip"}):
                shutil.rmtree(work)
                work.mkdir()
                with patch.object(filedl, "_open", return_value=response(fields=fields)):
                    part, _ = filedl.run(info["url"], work, Mock(), filedl.Pace())
                self.assertEqual(Path(part).read_bytes(), b"abc")

            twice = response(extra=[("Content-Type", "application/zip"), ("Content-Type", "application/zip")])
            dated = {k: v for k, v in headers.items() if k != "ETag"}
            date = "Mon, 28 Dec 2026 10:00:00 GMT"
            for r, version in ((twice, '"v1"'), (response(fields=dated), date), (response(fields={**dated, "Last-Modified": date}), date), (response(status=200, fields={"Content-Length": "3"}), "")):
                shutil.rmtree(work)
                work.mkdir()
                with patch.object(filedl, "sniff", return_value={**info, "same": version}), patch.object(filedl, "_open", return_value=r):
                    part, _ = filedl.run(info["url"], work, Mock(), filedl.Pace())
                self.assertEqual(Path(part).read_bytes(), b"abc")
            with patch.object(filedl, "sniff", return_value={**info, "same": date}), \
                    patch.object(filedl, "_open", side_effect=again(response(fields={**dated, "Last-Modified": "Tue, 29 Dec 2026 10:00:00 GMT"}))):
                shutil.rmtree(work)
                work.mkdir()
                with self.assertRaises(filedl.Changed):
                    filedl.run(info["url"], work, Mock(), filedl.Pace())
            # No marker good enough to resume by, but it changes between two pieces: never join the two.
            for name, old, new in (("Last-Modified", date, "Tue, 29 Dec 2026 10:00:00 GMT"), ("ETag", 'W/"1"', 'W/"2"')):
                shutil.rmtree(work)
                work.mkdir()
                marks = [old, None] if name == "ETag" else [None, old]

                def piece(url, span=None, same=None):
                    if not span:
                        one = io.BytesIO(b"abcdef")
                        one.status, one.url, one.headers = 200, url, Message()
                        one.headers["Content-Length"] = "6"
                        return one
                    return response(fields={"Content-Range": f"bytes {span[0]}-{span[1]}/6", "Content-Length": "3", name: old if span[0] == 0 else new})

                with patch.object(filedl, "sniff", return_value={**info, "same": "", "total": 6, "marks": marks}), \
                        patch.object(filedl, "PIECE", 3), patch.object(filedl, "LINKS", 1), patch.object(filedl, "_open", side_effect=piece):
                    part, _ = filedl.run(info["url"], work, Mock(), filedl.Pace())
                self.assertEqual(Path(part).read_bytes(), b"abcdef")  # one answer, never "abcabc"
            shutil.rmtree(work)
            work.mkdir()
            # A site that refuses one part and is then busy: the refusal is what counts, so take it whole.
            refused = threading.Event()

            def busy(url, span=None, same=None):
                if not span:
                    return response(status=200, fields={"Content-Length": "3"})
                if span[0] == 0:
                    refused.set()
                    return response(status=200, fields={"Content-Length": "3"})
                refused.wait(5)
                time.sleep(.2)
                raise OSError("busy")

            with patch.object(filedl, "PIECE", 1), patch.object(filedl, "_open", side_effect=busy):
                part, _ = filedl.run(info["url"], work, Mock(), filedl.Pace())
            self.assertEqual(Path(part).read_bytes(), b"abc")
            # A site that promises parts and then sends the lot: take the lot.
            with patch.object(filedl, "_open", side_effect=lambda url, span=None, same=None: response(status=200, fields={"Content-Length": "3"})):
                part, _ = filedl.run(info["url"], work, Mock(), filedl.Pace())
            self.assertEqual(Path(part).read_bytes(), b"abc")

    def test_download_save_failure_is_told(self):
        """A site that never answers can't hold back the reason a download stopped."""
        import filedl
        work, stuck = root/"stuck", threading.Event()
        work.mkdir()
        info = dict(url="https://example.org/a", page=False, ranges=True, total=3, same='"v1"', marks=[], name="a")
        replace, calls = os.replace, []

        def fail(a, b):
            calls.append(1)
            if len(calls) > 1:
                raise OSError(28, "No space left on the drive")
            return replace(a, b)

        join = threading.Thread.join
        with patch.object(filedl, "sniff", return_value=info), patch.object(filedl, "_open", side_effect=lambda *a: stuck.wait(60)), \
                patch.object(filedl.os, "replace", fail), patch.object(filedl.threading.Thread, "join", lambda t, timeout=None: join(t, timeout and .1)):
            began = time.monotonic()
            with self.assertRaises(OSError):
                filedl.run(info["url"], work, Mock(), filedl.Pace())
        self.assertLess(time.monotonic() - began, 20)
        stuck.set()

    def test_download_probe(self):
        """Odd answers to the first question only mean the file has to come whole."""
        import filedl, io
        from email.message import Message

        def probe(status, **fields):
            r = io.BytesIO(b"a")
            r.status, r.url, r.headers = status, "https://example.org/a.bin", Message()
            for name, value in fields.items():
                r.headers[name.replace("_", "-")] = value
            with patch.object(filedl, "_open", return_value=r):
                i = filedl.sniff(r.url)
            return i["ranges"], i["total"], i["same"]

        ask = {"Content_Range": "bytes 0-0/9", "Content_Length": "1"}
        self.assertEqual(probe(206, **ask, ETag='"v"'), (True, 9, '"v"'))
        self.assertEqual(probe(206, **ask, ETag='"caf\xe9"'), (True, 9, '"caf\xe9"'))
        self.assertEqual(probe(206, Content_Range="bytes 0-0/9", Transfer_Encoding="chunked"), (True, 9, ""))
        self.assertEqual(probe(206), (False, None, ""))
        self.assertEqual(probe(206, Content_Range="bytes 0-0/*"), (False, None, ""))
        self.assertEqual(probe(200, Content_Length="9", Content_Encoding="gzip"), (False, 9, ""))
        old, now = "Mon, 28 Dec 2026 10:00:00 GMT", "Tue, 29 Dec 2026 10:00:00 GMT"
        self.assertEqual(probe(206, **ask, ETag='W/"v"', Last_Modified=old, Date=now), (True, 9, old))
        self.assertEqual(probe(206, **ask, Last_Modified=now, Date=now), (True, 9, ""))
        self.assertEqual(probe(206, **ask, Last_Modified="soon", Date=now), (True, 9, ""))

    def test_download_thread(self):
        import fetch
        j = dict(id="a",state="waiting",at=0)
        with patch.multiple(fetch,JOBS=[j],_RUN=dict(fetch._RUN,threads={}),_save=Mock()), \
                patch.object(threading.Thread,"start",side_effect=RuntimeError("no thread")):
            fetch._round()
            self.assertEqual((j["state"],fetch._RUN["threads"]),("failed",{}))

    def test_restore_cleanup_flags(self):
        import cleaner, winreg, subprocess, contextlib
        flags = {"saved":(2,winreg.REG_DWORD)}
        reg = Mock(KEY_SET_VALUE=2, KEY_QUERY_VALUE=1, REG_DWORD=winreg.REG_DWORD)
        reg.OpenKey.side_effect = lambda hive,path,*args: contextlib.nullcontext(path.split(chr(92))[-1])
        reg.QueryInfoKey.return_value = (2,0,0)
        reg.EnumKey.side_effect = lambda k,n: ("saved","new")[n]
        def read(k,v):
            if k not in flags:
                raise FileNotFoundError()
            return flags[k]
        reg.QueryValueEx.side_effect = read
        reg.SetValueEx.side_effect = lambda k,v,z,t,x: flags.__setitem__(k,(x,t))
        reg.DeleteValue.side_effect = lambda k,v: flags.__delitem__(k)
        with patch.dict(sys.modules,winreg=reg), patch.object(subprocess,"run",side_effect=OSError("missing")):
            with self.assertRaises(OSError):
                cleaner._cleanmgr(["new"])
        self.assertEqual(flags,{"saved":(2,winreg.REG_DWORD)})
        opened = reg.OpenKey.side_effect
        def locked(hive,path,*args):
            if path.endswith("saved"):
                raise PermissionError()
            return opened(hive,path,*args)
        reg.OpenKey.side_effect = locked
        with patch.dict(sys.modules,winreg=reg), patch.object(subprocess,"run",side_effect=lambda *a,**k: self.assertEqual(flags["new"][0],2)) as run:
            cleaner._cleanmgr(["new"])  # one locked entry doesn't stop the rest
        self.assertTrue(run.called)
        self.assertEqual(flags,{"saved":(2,winreg.REG_DWORD)})

    def test_incomplete_driver(self):
        import vibrance
        dll = Mock()
        dll.nvapi_QueryInterface.side_effect = lambda i: 1 if i == vibrance._ID["init"] else None
        with patch.object(vibrance, "_fn", {}), patch.object(vibrance.ctypes, "CDLL", return_value=dll), \
                patch.object(vibrance.ctypes, "CFUNCTYPE", return_value=lambda ptr: lambda: 0):
            for _ in range(2):
                with self.assertRaises(OSError):
                    vibrance._api()

    def test_vibrance_partial(self):
        import vibrance
        for fn,args in [(vibrance.set_all,(0,)), (vibrance.set_screens,(0,{"A"},0))]:
            with patch.object(vibrance,"displays",return_value=[1,2]), \
                    patch.object(vibrance,"_set",side_effect=[OSError("busy"),None]) as write:
                with self.assertRaises(OSError):
                    fn(*args)
                self.assertEqual(write.call_args.args,(2,0))

    def test_normal_desktop(self):
        stop, vib = Mock(), Mock()
        stop.wait.side_effect = [False, True]
        cfg = dict(enabled=True, desktop="normal", windows=30, screens="all", apps={"app":50}, res={}, fullscreen_only=False)
        with patch.dict(sys.modules, vibrance=vib), patch.multiple(lanes, STOP=stop, VIB_NOW=None, foreground_pid=Mock(return_value=55),
                front_name=Mock(return_value="app"), vib_cfg=Mock(return_value=cfg)), \
                patch.multiple(gamescreen, restore_all=Mock(), window_screen=Mock(return_value=("a", False, False))):
            lanes.vibrance_loop()
            self.assertEqual([c.args for c in vib.set_all.call_args_list], [(50,), (0,)])
            stop.wait.side_effect = [False, True]
            vib.set_all.reset_mock()
            vib.set_all.side_effect = [OSError("second screen failed"),None]
            lanes.vibrance_loop()
            self.assertEqual([c.args for c in vib.set_all.call_args_list], [(50,), (0,)])

    def idle_tick(self, queued):
        stop = Mock()
        stop.is_set.side_effect = [False, True]
        with patch.multiple(lanes, STOP=stop, ACTIVE=None, keep_watched=Mock(), load=Mock(return_value={}),
                            profiles=Mock(return_value={}), by_name=Mock(return_value={}), front_pid=Mock(return_value=0),
                            queue_read=Mock(return_value=queued), launch=Mock(return_value=55), save=Mock(), log=Mock()), \
                patch.object(lanes.psutil, "virtual_memory", return_value=Mock(available=16*lanes.GB, total=32*lanes.GB)):
            lanes.loop([], set(), {}, {})
            lanes.log.assert_not_called()
            return lanes.by_name.call_count, lanes.launch.call_count

    def test_idle_scan(self):
        self.assertEqual(self.idle_tick([])[0], 0)

    def test_cancel_after_read(self):
        lanes.QUEUE.mkdir(exist_ok=True)
        f = lanes.QUEUE / "abc123.json"
        lanes.save(f, dict(id=f.stem, created=1, kind="test", cmd=["test.exe"]))
        queued = lanes.queue_read()
        lanes.cancel(f.stem)
        self.assertEqual(self.idle_tick(queued)[1], 0)

    def test_queue_memory(self):
        for n in (-5, float("nan"), float("inf"), 10**400):
            self.assertFalse(lanes._job_ok(dict(id="abc123", created=1, kind="test", cmd=["test.exe"], mem_gb=n)))

    def test_service_retry(self):
        with patch.object(tweaks, "ADMIN_STATE", root / "services.json"), patch.object(tweaks, "ADMIN_LOG", root / "services.log"), \
                patch.object(tweaks, "_run") as run:
            tweaks.ADMIN_STATE.write_text('{"stopped":["BITS","DoSvc","wuauserv"]}')
            run.side_effect = [lanes.subprocess.CompletedProcess(["sc","start",s], code, "", "")
                               for s, code in [("BITS",5), ("DoSvc",0), ("wuauserv",1056), ("BITS",0)]]
            tweaks._admin_do(dict(cmd="updates_on", t=1))
            first = lanes.load(tweaks.ADMIN_STATE, {})
            self.assertFalse(first["result"]["ok"])
            self.assertEqual(first["stopped"], ["BITS"])
            tweaks._admin_do(dict(cmd="updates_on", t=2))
            self.assertEqual(lanes.load(tweaks.ADMIN_STATE, {})["stopped"], [])
            self.assertEqual(run.call_args.args, ("sc","start","BITS"))

    def test_admin_lock(self):
        with patch.object(tweaks, "ADMIN_NOTES", root), patch.object(tweaks.ctypes, "windll") as dll, \
                patch.object(tweaks, "_admin_queue") as work:
            self.assertEqual(tweaks.ADMIN_LOG.parent, tweaks.ADMIN_DIR / "state")
            self.assertEqual(tweaks.ADMIN_STATE.parent, tweaks.ADMIN_DIR / "state")
            (root / "admin_prio_set").write_text("4")
            self.enterContext(patch.object(tweaks, "_run", side_effect=AssertionError("no real scheduler")))
            self.enterContext(patch.object(tweaks,"HOME",root / "user"))
            k = dll.kernel32
            k.CreateMutexW.return_value = 44
            k.WaitForSingleObject.return_value = 258
            tweaks.admin_run()
            k.CloseHandle.assert_called_once_with(44)
            k.CreateMutexW.return_value = None
            tweaks.admin_run()
            work.assert_not_called()

    def setUp(self):
        self.p = Mock(pid=55)
        self.p.name.return_value = "sample.exe"
        self.p.memory_info.return_value.rss = 1
        self.p.nice.return_value = lanes.psutil.NORMAL_PRIORITY_CLASS
        for d in (lanes.HELD, lanes.EASED, lanes.JOBS_HELD, lanes._TOUCHED, lanes._ECO_BEFORE):
            d.clear()
        lanes.PANEL.unlink(missing_ok=True)
        for obj, key, value in [(lanes, "_ours", self.p), (lanes, "_pids", [self.p]),
                                (lanes.psutil, "Process", self.p), (lanes, "protected", False),
                                (lanes, "trim", None), (lanes, "_handle", 0)]:
            self.enterContext(patch.object(obj, key, return_value=value))

    def test_name_denied(self):
        self.p.name.side_effect = lanes.psutil.AccessDenied(55)
        done = lanes.pause([55])
        self.assertFalse(self.p.suspend.called and 55 not in done)

    def test_process_lookup_retry(self):
        lanes.hold("sample.exe")
        self.p.create_time.side_effect = [lanes.psutil.AccessDenied(55), 1]
        with patch.object(lanes, "_ours", original_ours), patch.object(lanes, "riot_pids", return_value=set()):
            lanes.release()
            lanes.release()
        self.p.resume.assert_called_once()

    def test_failed_close(self):
        lanes.hold("sample.exe")
        self.p.resume.side_effect = lanes.psutil.AccessDenied(55)
        with patch.object(lanes, "_windows_by_pid", return_value={55:[123]}), patch.object(lanes, "_ask_close", return_value={"asked":0}):
            lanes.close("sample.exe")
        self.assertIn("55", lanes.load(lanes.PANEL, {}).get("held", {}))

    def test_failed_end(self):
        lanes.hold("sample.exe")
        self.p.terminate.side_effect = lanes.psutil.AccessDenied(55)
        with patch.object(lanes, "_tree", return_value=([self.p], [], [])):
            lanes.end_tree("sample.exe", [55])
        self.assertIn("55", lanes.load(lanes.PANEL, {}).get("held", {}))

    def test_hold_race(self):
        started, finish = threading.Event(), threading.Event()
        frozen = []
        def suspend():
            started.set()
            finish.wait(3)
            frozen.append(55)
        self.p.suspend.side_effect = suspend
        self.p.resume.side_effect = frozen.clear
        t = threading.Thread(target=lanes.hold, args=("sample.exe",))
        u = threading.Thread(target=lanes.release)
        t.start()
        self.assertTrue(started.wait(2))
        u.start()
        u.join(.2)
        finish.set()
        t.join()
        u.join()
        self.assertFalse(frozen)

    def test_watcher_command(self):
        """Lanes in a folder with an awkward name: the watcher starts, gets its number and isn't Lanes' child."""
        home = root / "a & b ^ (c)"
        home.mkdir()
        said = home / "said.txt"
        (home / "lanes.py").write_text("import os, sys, psutil\nfrom pathlib import Path\n"
                                       "Path(__file__).with_name('said.tmp').write_text(f'{sys.argv[1:]}|{os.getppid()}')\n"
                                       "Path(__file__).with_name('said.tmp').replace(Path(__file__).with_name('said.txt'))\n", "utf-8")
        with patch.object(lanes, "__file__", str(home / "lanes.py")):
            lanes.spawn_watcher()
        end = time.time() + 20
        while not said.exists() and time.time() < end:
            time.sleep(.1)
        args, parent = said.read_text().split("|")
        self.assertEqual(args, str(["watch", str(os.getpid())]))
        self.assertNotEqual(int(parent), os.getpid())

    def test_one_stuck_setting(self):
        """A plan that can't go back is left alone; the rest of the next mode still works."""
        prof = {"power": True, "power_plan": "x", "power_policy": {"a": 1}, "dnd": True, "limit_net": True, "pause": ["b"]}
        self.assertEqual(tweaks.without(prof, {"power": {"old": "o"}}), {"dnd": True, "limit_net": True, "pause": ["b"]})
        self.assertEqual(tweaks.without(prof, {}), prof)
        self.assertNotIn("limit_net", tweaks.without(prof, {"net": {"asked": True}}))

    def test_full_panel(self):
        with patch.object(lanes, "save", side_effect=OSError(28, "full")):
            lanes.hold("sample.exe")
        self.p.suspend.assert_not_called()
        self.assertFalse(lanes.HELD)

    def test_resume_retry(self):
        lanes.hold("sample.exe")
        self.p.resume.side_effect = [lanes.psutil.AccessDenied(55), None]
        lanes.release()
        self.assertIn("55", lanes.load(lanes.PANEL, {}).get("held", {}))
        lanes.release()
        self.assertEqual(self.p.resume.call_count, 2)
        self.assertFalse(lanes.PANEL.exists())

    def test_ease_record(self):
        saved = []
        self.p.nice.side_effect = lambda *a: saved.append(lanes.load(lanes.PANEL, {})) if a else lanes.psutil.NORMAL_PRIORITY_CLASS
        lanes.ease("sample.exe")
        self.assertIn("55", saved[0].get("eased", {}))

    def test_recover_panel_retry(self):
        lanes.save(lanes.PANEL, {"held": {"55": ["sample.exe", 10]}})
        self.p.resume.side_effect = [lanes.psutil.AccessDenied(55), None]
        lanes.recover_panel()
        self.assertTrue(lanes.PANEL.exists())
        lanes.HELD.clear()  # next launch
        lanes.recover_panel()
        self.assertFalse(lanes.PANEL.exists())
        self.assertEqual(self.p.resume.call_count, 2)

    def test_eco_restart(self):
        writes = []
        def read(h, key, ptr, size):
            ptr._obj.ControlMask, ptr._obj.StateMask = 1, 0
            return 1
        def write(h, key, ptr, size):
            writes.append((ptr._obj.ControlMask, ptr._obj.StateMask))
            return 1
        with patch.object(lanes, "_handle", return_value=123), patch.object(lanes.ctypes, "windll") as lib:
            lib.kernel32.GetProcessInformation.side_effect = read
            lib.kernel32.SetProcessInformation.side_effect = write
            lanes.ease("sample.exe")
            lanes.EASED.clear()
            lanes._ECO_BEFORE.clear()
            lanes.recover_panel()
        self.assertEqual(writes, [(1, 1), (1, 0)])

    def test_look_retry(self):
        import modelook
        store.put(modelook.PREV, {"ids": ["a", "b"], "on": {}})
        with patch.object(modelook.monitors, "restore", side_effect=[{"ok": False}, {"ok": True}, {"ok": True}]):
            self.assertEqual(modelook.switch("Code", None), {"back": ["b"]})
            self.assertEqual(modelook.switch(None, None), {"back": ["a"]})

    def fake_watch(self):
        self.p.create_time.return_value = 1
        modules = {name: Mock() for name in ("mode_eq", "mode_devices", "sound_modes", "monitors", "mouse_prog", "modelook", "gamescreen")}
        modules["mode_devices"].store = store
        with patch.dict(sys.modules, modules), patch.object(lanes, "mouse"), patch.object(tweaks, "undo", return_value=[]):
            lanes.watch(89)
        return modules

    def test_watch_devices(self):
        lanes.save(lanes.STATE, dict(daemon_pid=89, profile="Code"))
        store.put("slot_restore", {"before": {"device": "sample"}})
        store.put("sound_restore", [["mic", 20, 30]])
        store.put("mode_look_prev", {"ids": ["sample"]})
        modules = self.fake_watch()
        for name in ("mode_devices", "sound_modes", "modelook"):
            with self.subTest(name=name):
                modules[name].switch.assert_called_once_with(None, None)

    def test_watch_retry(self):
        lanes.save(lanes.STATE, dict(daemon_pid=89, paused=[55], boosted={"55":32}, t=1))
        self.p.resume.side_effect = self.p.nice.side_effect = lanes.psutil.AccessDenied(55)
        self.fake_watch()
        state = lanes.load(lanes.STATE, {})
        self.assertEqual((state["paused"], state["boosted"]), ([55], {"55":32}))

    def test_damaged_panel(self):
        lanes.save(lanes.PANEL, {"held": [None], "jobs": {"55":["sample.exe", 10]}})
        lanes.recover_panel()
        self.p.resume.assert_called_once()

    def test_late_hook(self):
        late = []
        seen = []
        with patch.object(lanes, "MODE_HOOKS", [lambda old, new: seen.append(new)]), patch.object(lanes, "ON_MODE", [None]), \
                patch.object(lanes.threading, "Thread", side_effect=lambda target, **kw: Mock(start=lambda: late.append(target))):
            lanes.mode_changed(None, "Code")
            lanes.mode_changed("Code", None, wait=True)
            late[0]()
        self.assertEqual(seen, [None])

    def test_job_record(self):
        with patch.object(lanes, "save", side_effect=OSError(28, "full")):
            self.assertEqual(lanes.job_hold([55], True), set())
            self.assertFalse(lanes.JOBS_HELD)

    def test_mode_retry(self):
        self.p.create_time.return_value = 1
        stop = Mock()
        stop.is_set.side_effect = [False, False, False, True]
        self.p.resume.side_effect = [lanes.psutil.AccessDenied(55), None]
        self.p.memory_info.return_value.rss = 10
        with patch.multiple(lanes, STOP=stop, ACTIVE="Code", keep_watched=Mock(), mode_changed=Mock(),
                            by_name=Mock(return_value={}), profiles=Mock(side_effect=[{"Code":{"pause":["sample.exe"]}}, {}, {}]),
                            named_pids=lambda names, wanted: {55} if wanted else set(), mouse=Mock(), game_mouse=Mock(),
                            front_pid=Mock(return_value=None), gpu_now=Mock(return_value=None), track_heat=Mock(),
                            queue_read=Mock(return_value=[]), pick=Mock(return_value=None)), \
                patch.object(lanes.psutil, "virtual_memory", return_value=Mock(available=100, used=1)), \
                patch.object(lanes.psutil, "cpu_percent", return_value=1), patch.object(tweaks, "apply"), patch.object(tweaks, "undo", return_value=[]):
            lanes.loop([], set(), {}, {})
        self.p.suspend.assert_called_once()
        self.assertEqual(self.p.resume.call_count, 2)

    def test_vibrance_retry(self):
        stop, vib = Mock(), Mock()
        stop.wait.side_effect = [False, False, False, True]
        with patch.dict(sys.modules, vibrance=vib), patch.multiple(lanes, STOP=stop, foreground_pid=Mock(return_value=55),
                front_name=Mock(side_effect=["app", "", ""]), vib_cfg=Mock(return_value={"enabled":True, "screens":"all"}),
                vib_target=Mock(side_effect=[(10, None, {"hz":60}, "a"), (0, None, None, None), (0, None, None, None)])), \
                patch.multiple(gamescreen, restore_all=Mock(), window_screen=Mock(return_value=("a", False, False)),
                apply=Mock(), restore=Mock(side_effect=[OSError("unplugged"), True])):
            lanes.vibrance_loop()
            self.assertEqual(gamescreen.restore.call_count, 2)
            vib.set_all.assert_called_with(0)

    def test_tweak_retry(self):
        record = {"power":{"old":"initial", "new":"mode"}, "dnd":{"old":0}}
        with patch.object(tweaks, "power_get", return_value=("mode","")), patch.object(tweaks, "power_set", side_effect=[False, True]) as power, \
                patch.object(tweaks, "dnd_get", return_value=2), patch.object(tweaks, "dnd_set", return_value=True) as dnd:
            pending = lanes.recover({"tweaks":record})
            self.assertEqual(pending["tweaks"], {"power":record["power"]})
            self.assertFalse(lanes.recover(pending)["tweaks"])
            self.assertEqual(power.call_count, 2)
            dnd.assert_called_once()

    def test_screens(self):
        store.put("res_on", ["a", "b"])
        with patch.object(gamescreen, "_u") as u, patch.object(gamescreen, "screens", return_value=[{"device": "a"}, {"device": "b"}]) as seen:
            u.return_value.ChangeDisplaySettingsExW.side_effect = [-1, 0, 0, -5]
            self.assertEqual(gamescreen.restore_all(), ["b"])
            self.assertEqual(gamescreen.restore_all(), ["a"])
            store.put("res_on", ["b"])
            seen.return_value = [{"device": "a"}]  # b was unplugged: nothing to wait for
            self.assertEqual(gamescreen.restore_all(), ["b"])
            self.assertEqual(store.get("res_on"), [])

    def test_partial_undo(self):
        with patch.object(tweaks, "power_get", side_effect=OSError()), patch.object(tweaks, "dnd_get", return_value=2), \
                patch.object(tweaks, "dnd_set", return_value=True) as reset:
            self.assertEqual(tweaks.undo({"power": {"old": "x"}, "dnd": {"old": 0}}), ["power plan"])
            reset.assert_called_once_with(0)

    def test_late_admin(self):
        with patch.object(tweaks, "admin", return_value=None):
            again = {}
            self.assertEqual(tweaks.undo({"net": {"asked": True, "apps": []}}, again), [])
            self.assertIn("net", again)  # not reported, but tried again
            self.assertEqual(tweaks.undo({"net": {"asked": True, "apps": ["a.exe"]}}), ["upload limit"])

    def convert_one(self, kind="image"):
        row = dict(id=1, path=str(root / "art.dat"), kind=kind, to="PNG")
        with patch.object(filer, "_into", return_value=""), patch.object(convert, "_picture",
                side_effect=lambda src, part, *args: part.write_bytes(b"new")):
            convert._one(row, "", dict(folder=str(root), quality="high", side=0, clean=False))
        return row

    def test_existing_part(self):
        old = root / f".art {os.getpid()}-1.lanes-part.png"
        old.write_bytes(b"keep")
        self.convert_one()
        self.assertEqual(old.read_bytes(), b"keep")

    def test_taken(self):
        out = root / "busy.png"
        out.write_bytes(b"keep")
        with patch.object(filer, "free_name", return_value=out.name):
            self.assertEqual(self.convert_one()["state"], "failed")

    def test_unzip_collision(self):
        old = root / "old"
        old.mkdir()
        (old / "mine").write_bytes(b"keep")
        z = root / "a.zip"
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("a.txt", "hello")
        with patch.object(filekit, "_part", return_value=str(old)), patch.object(filer, "_allowed", return_value=""), \
                patch.object(filer, "_into", return_value=""), patch.object(filekit, "_start", side_effect=lambda _, fn: fn()):
            with self.assertRaises((OSError, ValueError)):
                filekit.unzip(str(z))
        self.assertEqual((old / "mine").read_bytes(), b"keep")

    def test_import_retry(self):
        d = root / "retry"
        with patch.multiple(store, DB=d / "data.db", HOME=d, _ready=False), \
                patch.object(store, "_import_old_files", side_effect=[OSError("full"), None]) as load:
            with self.assertRaises(OSError):
                store.get("missing")
            store.get("missing")
            self.assertEqual(load.call_count, 2)

    def test_old_sessions(self):
        d = root / "import"
        d.mkdir()
        (d / "sessions.jsonl").write_text('null\n{"fps":false,"start":1}\n{"start":2,"fps":"lost"}\n{"start":3}\n')
        with patch.multiple(store, DB=d / "data.db", HOME=d, _ready=False):
            self.assertEqual([r["start"] for r in store.sessions()], [1,2,3])

    def test_zip_own_output(self):
        d = root / "nested"
        d.mkdir()
        a = d / "report.txt"
        a.write_bytes(b"hello")
        with patch.object(filer, "_allowed", return_value=""), patch.object(filer, "_into", return_value=""), \
                patch.object(filekit, "_start", side_effect=lambda _, fn: fn()):
            filekit.zip_up([a, d])
        with zipfile.ZipFile(d / "nested.zip") as z:
            self.assertFalse(any(".lanes-part" in n for n in z.namelist()))

    def test_restore_backup(self):
        db = root / "backup.db"
        keys = ("slot_restore", "desktop_mouse_restore", "res_on", "mon_before", "mon_ramp_before", "mon_look_on", "mode_look_prev", "mon_layer")
        for key in keys:
            store.put(key, "other")
        store.backup(db)
        for key in keys:
            store.put(key, "local")
        store.restore(db)
        self.assertEqual([store.get(k) for k in keys], ["local"] * len(keys))
        for key in keys:
            store.delete(key)

    def test_retry_priority(self):
        saved = {55: 32}
        self.p.nice.side_effect = [lanes.psutil.AccessDenied(55), None]
        lanes.restore_priority(saved)
        self.assertEqual(saved, {55: 32})
        lanes.restore_priority(saved)
        self.assertFalse(saved)

    def test_partial_state(self):
        with patch.object(tweaks, "undo"):
            lanes.recover(dict(t=1, paused=["bad", 55], boosted={"bad": "x", "55": 32}))
        self.p.resume.assert_called_once()
        self.p.nice.assert_called_once_with(32)

    def test_parallel_recycle(self):
        a, b = root / "left", root / "right"
        for p in (a, b):
            p.write_bytes(b"copy")
        group = dict(files=[dict(path=str(p)) for p in (a,b)], size=4, hash=dupes._hash(a))
        entered, second, finish = threading.Event(), threading.Event(), threading.Event()
        def fake_bin(path):
            if path == str(a):
                entered.set()
                finish.wait(3)
            else:
                second.set()
            Path(path).unlink()
            return True
        with patch.object(dupes, "_in_result", return_value=group), patch.object(tobin, "kept", return_value=False), \
                patch.object(tobin, "bin_refuses", return_value=""), patch.object(dupes, "to_recycle_bin", side_effect=fake_bin):
            t = threading.Thread(target=dupes.recycle, args=(a,))
            u = threading.Thread(target=dupes.recycle, args=(b,))
            t.start()
            self.assertTrue(entered.wait(2))
            u.start()
            second.wait(.2)
            finish.set()
            t.join()
            u.join()
        self.assertTrue(a.exists() or b.exists())

    def test_reserved(self):
        for name in ("COM\u00b9.doc", "Lpt\u00b2", "CONIN$", "conout$.log"):
            with self.subTest(name=name):
                self.assertTrue(filer._name_ok(name))
        self.assertFalse(filer._name_ok("income.txt"))

    def test_no_worker(self):
        import storage, tidy
        src = root / "tiny.txt"
        src.write_bytes(b"hello")
        dst = root / "dst"
        dst.mkdir()
        row = dict(state="ready", kind="image")
        with patch.object(threading.Thread, "start", side_effect=RuntimeError("no threads")), \
                patch.object(filer, "_into", return_value=""), patch.object(filer, "_allowed", return_value=""), \
                patch.object(convert.recorder, "ffmpeg", return_value=""), patch.object(convert, "_ROWS", [row]), \
                patch.dict(tidy._PLAN, demo={"items":[{"i":1}]}), patch.dict(dupes._S, scan=None), \
                patch.object(tidy, "_log", return_value=[{"id":"sample", "items":[{}]}]):
            for name, start, state in [
                ("copy", lambda: filer.put([src], dst, False), filer._JOB),
                ("archive", lambda: filekit._start("zip", lambda: ""), filer._JOB),
                ("convert", convert.start, convert._S),
                ("tidy", lambda: tidy.go("demo"), tidy._JOB),
                ("undo", lambda: tidy.undo("sample"), tidy._JOB)]:
                with self.subTest(name=name), patch.dict(state, running=False):
                    self.assertTrue(start())
                    self.assertFalse(state["running"])
            for module in (dupes, storage):
                with self.subTest(name=module.__name__):
                    status = module.start(dst)
                    self.assertFalse(status["running"])
                    self.assertTrue(status["error"])
        self.assertNotEqual(row["state"], "waiting")

    def test_storage_pool(self):
        import storage
        scan = {"root":str(root), "running":True}
        with patch.object(threading.Thread, "start", side_effect=RuntimeError("no threads")):
            storage._run(scan)
        self.assertFalse(scan["running"])
        self.assertTrue(scan["error"])

    def test_zip_names(self):
        paths = []
        for i in range(3):
            d = root / f"zip{i}"
            d.mkdir()
            p = d / ("paper.txt" if i != 1 else "PAPER.txt")
            p.write_text(str(i))
            paths.append(str(p))
        with patch.object(filer, "_allowed", return_value=""), patch.object(filer, "_into", return_value=""), \
                patch.object(filekit, "_start", side_effect=lambda _, fn: fn()):
            filekit.zip_up(paths)
        with zipfile.ZipFile(root / "zip0" / "zip0.zip") as z:
            self.assertEqual(len(set(n.lower() for n in z.namelist())), 3)
            self.assertEqual({z.read(n) for n in z.namelist()}, {b"0", b"1", b"2"})

    def test_changed_length(self):
        a, b = root / "one", root / "two"
        a.write_bytes(b"x" * (1 << 20))
        b.write_bytes(a.read_bytes())
        def size(p):
            n = os.stat(p).st_size
            if Path(p).name == "two":
                with b.open("ab") as f:
                    f.write(b"!")
            return n
        with patch.object(filer, "_allowed", return_value=""), patch.object(os.path, "getsize", side_effect=size):
            self.assertIn("different", filekit.same(a, b))

    def test_zip_collision(self):
        p, old = root / "data.txt", root / "old.zip"
        p.write_bytes(b"abc")
        old.write_bytes(b"keep")
        with patch.object(filekit, "_part", return_value=str(old)), patch.object(filer, "_allowed", return_value=""), \
                patch.object(filer, "_into", return_value=""), patch.object(filekit, "_start", side_effect=lambda _, fn: fn()):
            try:
                filekit.zip_up([p])
            except (OSError, ValueError):
                pass
        self.assertEqual(old.read_bytes(), b"keep")

    def fake_film(self, stop=False):
        import io
        reads = []
        class Pipe(io.BytesIO):
            def read(self, n=-1):
                block = super().read(n)
                reads.append(len(block))
                return block
        proc = Mock(stderr=Pipe(b"x" * 2000000 + b"No space left"), stdout=[], returncode=1)
        def launch(*args, **kw):
            if stop:
                convert.stop()
            return proc
        with patch.object(convert, "_about", return_value=dict(v=True)), patch.object(convert, "ways", return_value=[[]]), \
                patch.object(convert.subprocess, "Popen", side_effect=launch), patch.dict(convert._S, stop=False, procs=set()):
            with self.assertRaises((ValueError, convert.Stopped)) as exc:
                convert._film("fake", "source", "part", dict(to="MP4", kind="video"), "high")
        return proc, reads, str(exc.exception)

    def test_film_buffer(self):
        proc, reads, error = self.fake_film()
        self.assertIn("enough room", error)
        self.assertLessEqual(max(reads), 65536)

    def test_stop_during_launch(self):
        proc, _, _ = self.fake_film(True)
        proc.kill.assert_called_once()

    def test_small_reads(self):
        d = root / "small"
        d.mkdir()
        for n in ("a", "b"):
            (d / n).write_bytes(b"abc")
        scan = dict(root=str(d), min=1, _cancel=threading.Event(), _t0=time.monotonic(),
                    files=0, hashed=0, cloud=0, denied=0)
        with patch.object(dupes, "_hash", wraps=dupes._hash) as h:
            dupes._run(scan)
            self.assertEqual(len(scan["groups"]), 1)
            self.assertEqual((h.call_count, scan["hashed"]), (2, 6))


unittest.main(argv=sys.argv[:1])
