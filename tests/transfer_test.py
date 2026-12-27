"""Local contracts only. No certificates, accounts, network services or torrent engine."""
import io, ipaddress, json, os, queue, sys, threading, time, unittest
from pathlib import Path
from unittest.mock import Mock, patch
os.environ.setdefault("LANES_HOME",str(Path(sys.argv[2])/"home"))  # run on its own, it must not touch the real profile
sys.path.insert(0,sys.argv[1])
import phone as p, qr, torrents as t, store

class Phone(unittest.TestCase):
    def setUp(self):
        self.root=Path(sys.argv[2])
        self.root.mkdir(exist_ok=True)
        self.enterContext(patch.object(p,"_signature",return_value=()))
        self.s=s=p._Server(ipaddress.IPv4Interface("127.0.0.1/8"),0,None,Mock(),lambda:False,lambda:None,lambda:self.root)
        self.addCleanup(s.server_close)
        self.enterContext(patch.object(p,"_server",s))
        self.enterContext(patch.object(p,"_mark"))
        p._sql("DELETE FROM phone_files")
        p._sql("DELETE FROM phones")
        for k in ("a","b"):
            p._sql("INSERT INTO phones VALUES (?,?,?,?)",k,k,p._digest(k*64),'["files"]')
        self.a=s.who("127.0.0.1",{"authorization":"Bearer "+"a"*64})
        self.b=s.who("127.0.0.1",{"authorization":"Bearer "+"b"*64})

    def request(self,path,origin=None,host=None,peer="127.0.0.1",method="GET",extra="",body=b""):
        r=object.__new__(p._Request)
        r.server,r.request,r.timer,r.client_address=self.s,Mock(),Mock(),(peer,0)
        raw=f"{method} {path} HTTP/1.1\r\nHost: {host or self.s.host}\r\n"
        if origin:
            raw+=f"Origin: {origin}\r\n"
        return r.dispatch(io.BytesIO((raw+extra+"\r\n").encode()+body))

    def outbound(self):
        f=self.root/"sample.txt"
        f.write_bytes(b"abc")
        self.assertFalse(p.send("a",[str(f)]))
        row=p.files("out")[0]["id"]
        with self.assertRaises(p._Refused):
            self.s.ticket(self.b,dict(id=row))
        data=json.dumps(dict(id=row)).encode()
        result=self.request("/ticket",self.s.origin,method="POST",extra=f"Authorization: Bearer {'a'*64}\r\nContent-Length: {len(data)}\r\nContent-Type: application/json\r\n",body=data)
        return result["get"],f

    def test_new_session(self):
        import subprocess
        subprocess.run(["node",str(Path(__file__).with_name("phone_session.js")),str(p.PAGE)],check=True)

    def test_wrong_peer(self):
        url,_=self.outbound()
        with self.assertRaises(p._Refused):
            self.request(url,peer="other")
        self.request(url)

    def test_second_ask(self):
        url,_=self.outbound()
        self.request(url)
        self.request(url)

    def test_origin(self):
        url,_=self.outbound()
        with self.assertRaises(p._Refused):
            self.request(url,"https://invalid.example")

    def test_replaced(self):
        url,f=self.outbound()
        f.rename(f.with_suffix(".old"))
        f.write_bytes(b"xyz")
        with self.assertRaises(p._Refused):
            self.request(url)

    def test_quota(self):
        with patch.object(p.shutil,"disk_usage",return_value=Mock(free=p.ROOM+10)):
            batch={"files":[dict(name="one",size=6)]}
            self.s.offer(self.a,batch)
            with self.assertRaises(p._Refused):
                self.s.offer(self.b,batch)

    def test_revoked(self):
        offer=self.s.offer(self.a,dict(files=[dict(name="file",size=2)]))
        p.allow("a",[])
        with self.assertRaises(p._Refused):
            self.s.put(self.a,{"x-ticket":offer["tickets"][0]},2,io.BytesIO(b"ab"),Mock())

    def test_inbox(self):
        url,_=self.outbound()
        with store._db() as con:
            con.executemany("INSERT INTO phone_files(id,phone,way,name,size,state,at) VALUES (?, 'b','out','b.txt',0,'done',?)",
                            [(str(i),time.time()+1) for i in range(100)])
        self.assertEqual(len(self.s.now(self.a)["inbox"]),1)
        self.s.api.state.assert_not_called()
        self.request(url)

    def test_names(self):
        for n in ("COM\u00b9.txt","aux .txt","conout$.log"):
            self.assertNotEqual(p._name(n),n)
        self.assertEqual(p._name("../trash.lnk"),"trash.lnk.download")

    def test_huge_tree(self):
        # A tiny v2 list must not expand into billions of piece numbers.
        info={b"name":b"dir",b"meta version":2,b"piece length":16384,
              b"file tree":{b"one":{b"":{b"length":1<<52,b"pieces root":b"a"*32}}}}
        with patch.object(t,"_decode",return_value=(info,b"test")),self.assertRaises(t.Problem):
            t._torrent(b"test")

    def test_limits(self):
        for kw in [dict(host="wrong"),dict(extra="Host: different\r\n"),dict(extra="X: "+"a"*13000+"\r\n"),
                   dict(method="POST",origin=self.s.origin,extra="Content-Length: 9999999\r\n"),
                   dict(method="POST",origin="https://invalid.example")]:
            with self.assertRaises(p._Refused):
                self.request("/",**kw)
        with self.assertRaises(p._Refused):
            self.s.who("127.0.0.1",{})
        code=self.s.code()["code"]
        self.s.show=lambda:self.s.answer(self.s.pending["id"],[])
        data=dict(name="Cell",code=code)
        self.s.pair("127.0.0.1",data)
        with self.assertRaises(p._Refused):
            self.s.pair("127.0.0.1",data)
        self.assertEqual(len(qr.squares("x"*53)),29)
        with self.assertRaises(ValueError):
            qr.squares("x"*54)

    def test_ask_timeout(self):
        self.s.show=lambda:self.s.answer(self.s.pending["id"],True)
        with patch.object(p,"ASK",0):
            self.assertFalse(self.s.ask("receive","a"))

    def test_ticket_limit(self):
        url,_=self.outbound()
        row=p.files("out")[0]["id"]
        for _ in range(10):
            self.s.ticket(self.a,dict(id=row))
        self.assertEqual(len(self.s.tickets),1)

    def test_slow_body(self):
        ticket=self.s.offer(self.a,dict(files=[dict(name="slow",size=2)]))["tickets"][0]
        clock=[20]
        class Slow:
            def read1(self,n):
                clock[0]+=300
                return b"x"
        with patch.object(p.time,"monotonic",side_effect=lambda:clock[0]),self.assertRaises(p._Refused):
            self.s.put(self.a,{"x-ticket":ticket},2,Slow(),Mock())

class Engine(unittest.TestCase):
    def test_reply(self):
        for raw in [b"[]",b"{",b'{"id":true,"ok":true,"value":0}',b'{"id":1,"ok":"yes","value":1}',b'{"id":1,"ok":true,"value":NaN}']:
            with self.subTest(raw=raw):
                h=object.__new__(t.Helper)
                h.proc,h.n,h.said=Mock(),0,queue.Queue()
                h.said.put(raw)
                with self.assertRaises(t.Lost):
                    h.call("state")

    def test_engine_exit(self):
        h=object.__new__(t.Helper)
        h.proc,h.n,h.said=Mock(),0,queue.Queue()
        h.proc.stdout=io.BytesIO()
        h._read()
        with self.assertRaises(t.Lost):
            h.call("state",wait=0)

    def test_false_finish(self):
        j=dict(id="x",state="running",size=12,completed=0,uploaded=0,shared=0)
        live=dict(given=0,at=0,looked=0)
        state=dict(checking=False,done=1,size=12,given=0,finished=True,error="",cells="1",down=2,up=1,people=0,full=False)
        with patch.dict(t._live,x=live),patch.object(t,"_place") as place,patch.object(t,"_save"),patch.object(t,"_end"),patch.object(t,"_same",return_value=True):
            t._poll(j,state,t._DEFAULT)
            place.assert_not_called()
            t._poll(j,{**state,"size":0},t._DEFAULT)  # the real engine's first answer can have another size

    def test_linked_progress(self):
        root=Path(sys.argv[2])
        root.mkdir(exist_ok=True)
        j=dict(id="a"*24,folder=str(root),files=[],magnet="demo")
        work=t._work(j)
        work.mkdir()
        f=root/"local.bin"
        f.write_bytes(b"unused")
        os.link(f,work/"progress")
        with patch.object(t,"_helper") as helper,patch.dict(t._live):
            with self.assertRaises(t.Problem):
                t._submit(j,t._DEFAULT)
            helper.call.assert_not_called()

    def test_duplicate_engine_paths(self):
        with patch.dict(sys.modules,libtorrent=Mock()):
            import torhelper
            torhelper.lt.file_storage.flag_pad_file=1
            fs=Mock()
            fs.num_files.return_value=2
            fs.file_path.side_effect=["folder/Test","folder/test"]
            fs.file_flags.return_value=0
            with self.assertRaises(ValueError):
                torhelper.names(Mock(files=lambda:fs))

    def test_queue_damage(self):
        with patch.object(t,"_jobs",None):
            t._queue.parent.mkdir(exist_ok=True)
            t._queue.write_text('{"x":{}}')
            self.assertEqual(t.list(),[])
            self.assertTrue(list(t._queue.parent.glob("torrents-damaged-*.json")))

unittest.main(argv=sys.argv[:1])
