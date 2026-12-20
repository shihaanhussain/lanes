import sys,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,sys.argv[1])
import action_keys as keys,explorer_buttons as eb,mode_devices as md,mode_eq as eq,store,lanes

class Explorer(unittest.TestCase):
    def setUp(self):
        self.send=Mock()
        self.b=eb.Buttons(self.send)
        self.b.enabled.add(41)
        self.e=eb.Event(data=1<<16)
        self.scope=Mock(return_value=75)

    def test_pair(self):
        self.assertTrue(self.b.process(eb.DOWN,self.e,self.scope))
        self.assertTrue(self.b.process(eb.UP,self.e,self.scope))
        self.assertFalse(self.b.process(eb.UP,self.e,self.scope))
        self.send.assert_called_once_with(41)

    def test_ignore(self):
        for event in [eb.Event(data=2<<16),eb.Event(data=1<<16,flags=1),eb.Event(data=1<<16,flags=2)]:
            self.assertFalse(self.b.process(eb.DOWN,event,self.scope))
        self.scope.assert_not_called()
        self.assertFalse(self.b.process(eb.DOWN,self.e,lambda pt:None))
        self.b.process(eb.DOWN,self.e,self.scope)
        self.assertFalse(self.b.process(eb.UP,self.e,lambda pt:42))
        self.send.assert_not_called()

    def test_scope(self):
        runner=eb.ExplorerButtons(self.send)
        runner.u=Mock()
        u=runner.u
        u.GetForegroundWindow.return_value=u.GetAncestor.return_value=10
        u.GetClassNameW.side_effect=lambda window,buf,size:setattr(buf,"value","CabinetWClass")
        u.GetWindowThreadProcessId.side_effect=lambda window,p:setattr(p._obj,"value",55)
        self.assertEqual(runner.scope(self.e.pt),10)
        u.GetClassNameW.side_effect=lambda window,buf,size:setattr(buf,"value","OtherWindow")
        self.assertIsNone(runner.scope(self.e.pt))
        u.GetAncestor.return_value=25
        self.assertIsNone(runner.scope(self.e.pt))

    def test_release(self):
        u=Mock()
        ex=Mock()
        with patch.object(keys,"BOUND",set()),patch.object(keys,"EXPLORER",ex):
            keys.change(u,41,["quick"])
            keys.change(u,41,[])
            ex.enable.assert_called_once_with(41)
            ex.disable.assert_called_once_with(41)
            u.RegisterHotKey.assert_not_called()
            with patch.object(keys.store,"put",side_effect=OSError):
                with self.assertRaises(OSError):
                    keys.change(u,42,["quick"])
            self.assertFalse(keys.BOUND)
            ex.disable.assert_called_with(42)

class Curves(unittest.TestCase):
    def test_validation(self):
        import fan_design as f
        for pair in ([30,35],[60,False],[55,2],[55,110]):
            with self.assertRaises(ValueError):
                f.validate([f.DEFAULT[0],pair,*f.DEFAULT[2:]])
        self.assertEqual(f.preview(f.DEFAULT,50),46.7)
        self.assertEqual(f.preview(f.DEFAULT,95),100)
        self.assertIsNone(f.preview(f.DEFAULT,0))
    def test_store(self):
        import fan_design as f
        p=[[20,35],*f.DEFAULT[1:]]
        f.design("Focus","save",p)
        self.assertEqual(f.design("Focus","load")["points"],p)
        with tempfile.TemporaryDirectory() as d,patch.object(lanes,"HOME",Path(d)):
            out=f.design("Focus","export",p)
            self.assertEqual(len(Path(out["path"]).read_text().splitlines()),6)
        self.assertEqual(f.design("Focus","reset")["points"],f.DEFAULT)

class Audio(unittest.TestCase):
    def test_legacy(self):
        self.assertNotIn("Copy:",md.eq_text([0]*10))
        with self.assertRaises(ValueError):
            md.eq_text([0]*10,"swap\nInclude: fake.txt")

    def test_switch(self):
        store.delete(eq.KEY)
        with tempfile.TemporaryDirectory() as d,patch.object(lanes,"ON_MODE",["Focus"]):
            path=Path(d)/"Lanes-playback.txt"
            path.with_name("config.txt").write_text("unchanged")
            with patch.object(eq,"target",return_value=path):
                for mix in ("blend","swap","mono"):
                    result=eq.configure("Focus","save",[2]*10,mix)
                    self.assertTrue(result["matches"])
                    self.assertIn(md.MIXES[mix],path.read_text())
                    self.assertIn("-2 dB",path.read_text())
                lanes.ON_MODE[0]=None
                eq.switch("Focus",None)
                self.assertEqual(path.read_text(),eq.NEUTRAL)
                self.assertEqual(eq.configure("Focus","read")["mix"],"mono")
                self.assertEqual(eq.configure("Focus","remove")["mix"],"stereo")

if __name__=="__main__":
    unittest.main(argv=sys.argv[:1])
