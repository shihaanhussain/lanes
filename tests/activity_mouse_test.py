import threading,unittest,sys
from unittest.mock import patch,Mock
sys.path.insert(0,sys.argv[1])
import mode_devices as d,store,lanes,polling

class Desktop(unittest.TestCase):
    def setUp(self):
        for key in ("slot_restore","desktop_mouse_restore","slot_rules","slot_notice"):
            store.delete(key)
        self.enterContext(patch.object(lanes,"ON_MODE",[None]))
        self.enterContext(patch.object(lanes,"_snapshot",return_value={1:("Explorer.exe",)}))
        self.enterContext(patch.object(d,"waiting",threading.Event()))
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

    def test_manual_override_one_axis(self):
        self.dpi=(1700,1600)
        self.go("Code")
        self.dpi=(1500,1900)
        self.go(None)
        self.assertEqual((self.dpi,self.hz),((1700,1900),1000))
        self.assertFalse(d.rules()["pending"])

    def test_reconnect_to_original_unit_only(self):
        original=dict(self.device,unit="original")
        other=dict(self.device,unit="replacement")
        self.inspect.return_value=original
        d.desktop("Code",original,1500,500)
        self.inspect.return_value=other
        with self.assertRaises(ValueError):self.go("Code")
        self.mouse.set_dpi.assert_not_called()
        self.assertFalse(d.waiting.is_set())
        self.inspect.return_value=original
        self.go("Code")
        self.inspect.return_value={}
        with self.assertRaises(ValueError):self.go(None)
        self.assertTrue(d.waiting.is_set())
        self.inspect.return_value=other
        d.retry_pending()
        self.assertEqual((self.dpi,self.hz),((1500,1500),500))
        self.assertTrue(d.waiting.is_set())
        self.inspect.return_value=original
        d.retry_pending()
        self.assertEqual((self.dpi,self.hz),((1600,1600),1000))
        self.assertFalse(d.waiting.is_set())
        self.assertFalse(d.rules()["pending"])

    def test_write_failed(self):
        self.packet.side_effect=RuntimeError("device rejected")
        with self.assertRaises(RuntimeError):self.go("Code")
        self.assertEqual(self.dpi,(1600,1600))
        self.assertFalse(d.rules()["pending"])

    def test_slot_rule_does_not_take_over_manual_flash_recovery(self):
        d.rules("Code",1,self.device)
        manual=dict(device=self.device["device"],before=dict(dpi=[1800,1800],hz=1000),unconfirmed=True)
        store.put("desktop_mouse_restore",manual)
        with patch.object(d.panel,"select_profile",wraps=d.panel.select_profile) as select, \
                patch.object(d.panel,"restore_desktop",wraps=d.panel.restore_desktop) as restore:
            with self.assertRaises(ValueError):
                self.go("Code")
            self.assertIsNone(store.get("slot_restore"))
            self.go(None)
            d.arm_pending()
            self.assertFalse(d.waiting.is_set())
            self.assertEqual(store.get("desktop_mouse_restore"),manual)
            select.assert_not_called()
            restore.assert_not_called()
            self.mouse.set_dpi.assert_not_called()
            self.packet.assert_not_called()

    def test_pre_unit_desktop_restore_only_verifies_manual_recovery(self):
        prior=dict(dpi=[800,800],hz=500)
        store.put("desktop_mouse_restore",dict(device=self.device["device"],activity=True,before=prior,
                                               inherited=dict(dpi=[1600,1600],hz=1000)))
        self.inspect.return_value=dict(self.device,unit="replacement")
        d.arm_pending()
        d.retry_pending()
        self.assertEqual((self.dpi,self.hz),((1600,1600),1000))
        self.assertFalse(d.waiting.is_set())
        self.assertTrue(d.rules()["manual"])
        self.assertIn("no mouse unit ID",d.rules()["note"])
        self.assertIn("800 DPI",d.rules()["note"])
        with self.assertRaisesRegex(ValueError,"manually"):
            d.retry()
        self.dpi,self.hz=(800,800),500
        d.arm_pending()
        d.retry_pending()
        self.assertTrue(d.rules()["manual"])
        self.assertFalse(d.retry()["pending"])
        self.mouse.set_dpi.assert_not_called()
        self.packet.assert_not_called()

    def test_pre_unit_slot_restore_never_selects_on_replacement(self):
        active=dict(self.device,mode=1,slot=1)
        store.put("slot_restore",dict(before=self.device,after=active))
        self.inspect.return_value=dict(active,unit="replacement")
        with patch.object(d.panel,"select_profile") as select:
            d.arm_pending()
            d.retry_pending()
            self.assertFalse(d.waiting.is_set())
            self.assertTrue(d.rules()["manual"])
            self.assertIn("Desktop control",d.rules()["note"])
            with self.assertRaisesRegex(ValueError,"no mouse unit ID"):
                d.retry()
            self.inspect.return_value=dict(self.device,unit="original")
            self.assertFalse(d.retry()["pending"])
            select.assert_not_called()

    def test_pre_unit_rule_requires_resave_on_identified_mouse(self):
        self.inspect.return_value=dict(self.device,unit="replacement")
        with self.assertRaisesRegex(ValueError,"save its rule again"):
            self.go("Code")
        self.assertFalse(d.rules()["pending"])
        self.mouse.set_dpi.assert_not_called()
        self.packet.assert_not_called()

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
