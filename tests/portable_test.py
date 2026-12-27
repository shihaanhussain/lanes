import sys,unittest,tempfile,os
from unittest.mock import Mock,patch
from pathlib import Path
from contextlib import nullcontext
sys.path.insert(0,sys.argv[1])
import action_keys as keys,setup_files as setup,pc_check,store
import device_sessions,quick,machine,sound_modes,monitors,ai_launch,local_tools,mousedpi,polling

class Shortcuts(unittest.TestCase):
    def setUp(self):
        store.put("action_keys",{})
        keys.BOUND.clear()
        self.u=Mock()

    def test_register(self):
        self.assertEqual(keys.change(self.u,1,["mode:Focus","quick"])["bound"],[1])
        self.u.RegisterHotKey.assert_called_once_with(None,101,0x4006,0x70)
        self.assertEqual(keys.change(self.u,1,[])["bound"],[])
        self.u.UnregisterHotKey.assert_called_once_with(None,101)

    def test_conflict(self):
        self.u.RegisterHotKey.return_value=False
        with self.assertRaises(ValueError):
            keys.change(self.u,3,["meter"])
        self.assertEqual(keys.load(),{})

    def test_reject(self):
        for slot,steps in [(0,["show"]),(True,[]),(4,["mode:Focus","off"]),(3,["show"]*2),(2,["cmd.exe"]),(8,["quick","next","meter","show","media","previous","off"]),(8,["privacy","mode:Focus"])]:
            with self.assertRaises(ValueError):
                keys.change(self.u,slot,steps)
        self.u.RegisterHotKey.assert_not_called()

    def test_actions(self):
        api=Mock()
        api.playback.return_value={"available":True,"source":"token","playing":True,"actions":["pause"]}
        keys.change(self.u,2,["mode:Focus","media","meter"])
        keys.execute(2,api,Mock())
        api.activate.assert_called_once_with("Focus")
        api.playback.assert_called_with("pause","token")
        api.performance_window.assert_called_once()

    def test_failure(self):
        with patch.object(store,"put",side_effect=OSError):
            with self.assertRaises(OSError):
                keys.change(self.u,2,["show"])
        self.assertNotIn(2,keys.BOUND)

class Setup(unittest.TestCase):
    def test_restore_on_failed_update(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            source,exe,link=(base/f for f in ["new","old","link"])
            source.write_bytes(b"new")
            exe.write_bytes(b"old")
            link.write_bytes(b"old-link")
            with patch.object(setup,"register",side_effect=OSError):
                with self.assertRaises(OSError):
                    setup.commit({exe:source},[link],lambda p:p.write_bytes(b"new-link"),"key",{})
            self.assertEqual(exe.read_bytes(),b"old")
            self.assertEqual(link.read_bytes(),b"old-link")
            self.assertFalse(list(base.glob(".lanes-*")))

    def test_corrupt_copy(self):
        with tempfile.TemporaryDirectory() as d:
            source,exe=Path(d)/"new",Path(d)/"old"
            source.write_bytes(b"new")
            with patch.object(setup,"digest",side_effect=[b"a",b"b"]),patch.object(setup,"register") as reg:
                with self.assertRaises(OSError):
                    setup.commit({exe:source},[],None,"key",{})
                reg.assert_not_called()
            self.assertFalse(exe.exists())

    def test_first_run(self):
        import disks, startup
        with patch.object(disks,"_ps",return_value=[dict(id=0,letters=["Q:"])]):
            self.assertEqual(disks.drives()[0]["letters"],["Q:"])
        with patch.object(startup,"apps",return_value=[dict(id="HKCU|Run|Demo",locked=False)]), patch.object(startup,"winreg") as reg:
            reg.QueryValueEx.return_value=(b"wrong",0)
            self.assertFalse(startup.set_enabled("HKCU|Run|Demo",True))
            reg.QueryValueEx.return_value=(b"\x02"+bytes(11),0)
            self.assertTrue(startup.set_enabled("HKCU|Run|Demo",True))
        with tempfile.TemporaryDirectory() as d:
            home=Path(d)
            with patch.multiple(store,HOME=home,DB=home/"lanes.db",_ready=False):
                self.assertEqual(store.sessions(),[])
                store.put("theme","dark")
                self.assertEqual(store.get("theme"),"dark")

    def test_old_history(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d)
            with patch.multiple(store,HOME=home,DB=home/"lanes.db",_ready=False):
                (home/"sessions.jsonl").write_bytes(b'{"start":1}\n{"game":[]}\n{"start":2}\n{"title":"\xe2')
                self.assertEqual([r["start"] for r in store.sessions()],[1,2])

    def test_private_fields(self):
        from contextlib import ExitStack
        with ExitStack() as ctx:
            def stub(module,name,value):
                ctx.enter_context(patch.object(module,name,new=Mock(return_value=value)))
            import graphics_cards,endpoint_tools
            stub(graphics_cards,"readings",[])
            stub(endpoint_tools,"tone",dict(rows=[]))
            stub(endpoint_tools,"bluetooth",[])
            stub(machine,"identify",dict(maker="Example",model="Model",gpus=[],cpu="CPU",laptop=True,battery_present=True))
            stub(machine,"peripherals",[dict(name="private",kind="mouse")])
            stub(sound_modes,"audio",nullcontext(None))
            stub(sound_modes,"devices",[dict(name="private",kind=1)])
            stub(quick,"radios","radios")
            stub(quick,"paired","devices")
            ctx.enter_context(patch.object(quick,"run",side_effect=[dict(wifi="on"),[dict(kind="LE",name="private",id="private")]]))
            stub(device_sessions,"request",[])
            stub(monitors,"list_monitors",[dict(controls={"brightness":{}},id="private")])
            stub(ai_launch,"discover",[dict(exe="private",label="Example CLI")])
            stub(mousedpi,"status",{})
            stub(polling,"rate",{})
            ctx.enter_context(patch.object(local_tools,"sensors",side_effect=OSError("private")))
            report=pc_check.summary("1",lambda:False)
            self.assertNotIn("private",report)
            for expected in ("Graphics   |   Not reported","Battery or UPS   |   Detected","Required before installation","Could not check","Example CLI","1 with brightness","1 LE"):
                self.assertIn(expected,report)

unittest.main(argv=sys.argv[:1])

