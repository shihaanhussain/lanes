import unittest,sys
from unittest.mock import patch,Mock
sys.path.insert(0,sys.argv[1])
import mode_devices as d,store,lanes,polling

class Desktop(unittest.TestCase):
    def setUp(self):
        for key in ("slot_restore","desktop_mouse_restore","slot_rules","slot_notice"):
            store.delete(key)
        self.enterContext(patch.object(lanes,"ON_MODE",[None]))
        self.device=dict(mode=2,device=[1,2,"Test"],format=8,slot=None,enabled=[1])
        self.mouse=Mock()
        self.dpi=(1600,1600)
        self.hz=1000
        self.mouse.get_dpi.side_effect=lambda:self.dpi
        def set_dpi(x,y=None):
            self.dpi=(x,y or x)
            return True
        self.mouse.set_dpi.side_effect=set_dpi
        self.enterContext(patch.object(d.hid,"_mouse",return_value=self.mouse))
        self.inspect=self.enterContext(patch.object(d.panel,"inspect",return_value=self.device))
        self.enterContext(patch.object(polling,"query",side_effect=lambda m:dict(current=self.hz,idx=30,fn=3,choices={1000:3,500:2})))
        def write(m,idx,fn,data):
            self.hz={2:500,3:1000}[data[0]]
        self.packet=self.enterContext(patch.object(d.panel,"packet",side_effect=write))
        d.desktop("Code",self.device,1500,500)

    def go(self,mode):
        old=lanes.ON_MODE[0]
        lanes.ON_MODE[0]=mode
        d.switch(old,mode)

    def test_roundtrip(self):
        self.mouse.set_dpi.assert_not_called()
        self.go("Code")
        self.assertEqual((self.dpi,self.hz),((1500,1500),500))
        self.go(None)
        self.assertEqual((self.dpi,self.hz),((1600,1600),1000))
        self.assertFalse(d.rules()["pending"])

    def test_manual_override(self):
        self.go("Code")
        self.dpi=(1800,1800)
        self.go(None)
        self.assertEqual((self.dpi,self.hz),((1800,1800),1000))

    def test_write_failed(self):
        self.packet.side_effect=RuntimeError("device rejected")
        with self.assertRaises(RuntimeError):self.go("Code")
        self.assertEqual(self.dpi,(1600,1600))
        self.assertFalse(d.rules()["pending"])

    def test_disconnect_and_retry(self):
        self.go("Code")
        self.inspect.return_value={}
        with self.assertRaises(ValueError):self.go(None)
        self.assertTrue(d.rules()["pending"])
        self.inspect.return_value=self.device
        d.retry()
        self.assertEqual((self.dpi,self.hz),((1600,1600),1000))

    def test_validation(self):
        for dpi,hz in [(50,501),(0,500),(True,500),(1600,False)]:
            with self.assertRaises(ValueError):d.desktop("Code",self.device,dpi,hz)
        self.inspect.return_value=dict(self.device,mode=1)
        with self.assertRaises(ValueError):self.go("Code")
        self.mouse.set_dpi.assert_not_called()
        self.packet.assert_not_called()

    def test_crash_journal(self):
        self.go("Code")
        lanes.ON_MODE[0]=None
        d.switch(None,None)
        self.assertEqual((self.dpi,self.hz),((1600,1600),1000))

if __name__=="__main__":
    unittest.main(argv=sys.argv[:1])
