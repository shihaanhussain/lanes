import sys,unittest,tempfile
from pathlib import Path
from unittest.mock import patch,Mock,call
sys.path.insert(0,sys.argv[1])
import mode_eq as eq,lanes,store,thermal_panel as fan,action_keys as keys

class Sessions(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(lanes,"ON_MODE",[None]))
        folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file=folder/"Lanes-playback.txt"
        (folder/"config.txt").write_text("untouched")
        self.enterContext(patch.object(eq,"target",return_value=self.file))
        store.delete(eq.KEY)
        self.enterContext(patch.object(keys,"BOUND",set()))

    def test_mode_and_reset(self):
        eq.switch(None,None)
        self.assertFalse(self.file.exists())
        eq.configure("Focus","save",[3]*10)
        self.assertEqual(self.file.read_text(),eq.NEUTRAL)
        lanes.ON_MODE[0]="Focus"
        eq.switch(None,"Focus")
        eq.switch("Focus",None)
        self.assertIn("Preamp: -3",self.file.read_text())
        self.assertTrue(eq.configure("Focus","read")["matches"])
        lanes.ON_MODE[0]=None
        eq.switch("Focus",None)
        self.assertEqual(self.file.read_text(),eq.NEUTRAL)
        self.assertIsNone(eq.configure("Focus","remove")["saved"])
        self.assertEqual(self.file.with_name("config.txt").read_text(),"untouched")

    def test_conflict(self):
        eq.configure("Focus","save",[3]*10)
        self.file.write_text("external")
        with self.assertRaises(ValueError):
            eq.configure("Focus","remove")
        self.assertEqual(self.file.read_text(),"external")
        self.assertEqual(eq.configure("Focus","read")["saved"],[3]*10)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            eq.configure("Focus","save",[13]*10)
        self.assertFalse(self.file.exists())

    def test_keys(self):
        user=Mock()
        keys.change(user,31,["show","quick"])
        keys.change(user,31,[])
        user.RegisterHotKey.assert_not_called()
        user.UnregisterHotKey.assert_not_called()
        keys.change(user,24,["show"])
        user.RegisterHotKey.assert_called_once_with(None,124,0x4000,0x87)
        keys.change(user,24,[])

    def test_thresholds(self):
        with self.assertRaises(ValueError):
            fan.CoolingSession(80,78)
        session=fan.CoolingSession(80,65)
        temps=[dict(GetCPUTemp=a,GetGPUTemp=b) for a,b in [(60,81),(60,73),(65,60),(90,60)]]
        with patch.object(fan.system_tools,"legion",side_effect=temps),patch.object(fan,"read_cooling",side_effect=[0,1,1,1,0,1]),patch.object(fan,"set_cooling") as write:
            for i in range(4):
                session.tick()
            session.restore()
            self.assertEqual(write.call_args_list,[call(0,1),call(1,0)]*2)

    def test_external_or_missing_sensor(self):
        session=fan.CoolingSession(80,65)
        with patch.object(fan.system_tools,"legion",side_effect=[{},dict(GetCPUTemp=90,GetGPUTemp=55)]),patch.object(fan,"read_cooling",return_value=1),patch.object(fan,"set_cooling") as write:
            for i in range(2):
                with self.assertRaises(RuntimeError):
                    session.tick()
            session.restore()
            write.assert_not_called()

if __name__=="__main__":
    unittest.main(argv=sys.argv[:1])
