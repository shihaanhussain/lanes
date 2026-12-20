"""No real HID writes. Exercise mode transitions and export files."""
from pathlib import Path
import unittest,sys
from unittest.mock import patch
sys.path.insert(0,sys.argv[1])
import mode_devices as d,store,lanes,os

class Tests(unittest.TestCase):
    def setUp(self):
        self.initial=dict(mode=2,slot=None,enabled=[1,2],device=[77,1,"Example"],format=7)
        self.current=self.initial
        for k in ("slot_restore","slot_rules","slot_notice"):store.delete(k)
        def change(mouse,cur,mode,slot):
            self.current=dict(cur,mode=mode,slot=slot)
            return self.current
        self.enterContext(patch.object(d.hid,"_mouse",return_value=object()))
        self.enterContext(patch.object(d.panel,"inspect",side_effect=lambda m:self.current))
        self.select=self.enterContext(patch.object(d.panel,"select_profile",side_effect=change))
        self.enterContext(patch.object(lanes,"ON_MODE",[None]))
        d.rules("Code",1,self.current)
        d.rules("Gaming",2,self.current)

    def go(self,mode):
        old=lanes.ON_MODE[0]
        lanes.ON_MODE[0]=mode
        d.switch(old,mode)

    def test_switch(self):
        self.go("Code")
        self.assertEqual(self.current["slot"],1)
        self.go("Gaming")
        self.assertEqual(self.current["slot"],2)
        self.go(None)
        self.assertEqual(self.current,self.initial)
        self.assertFalse(d.rules()["pending"])

    def test_manual(self):
        self.go("Gaming")
        self.current=dict(self.current,slot=1)
        self.go(None)
        self.assertEqual(self.current["slot"],1)
        self.assertFalse(d.rules()["pending"])

    def test_missing_and_recover(self):
        self.go("Gaming")
        previous=self.current
        self.current={}
        with self.assertRaises(ValueError):self.go(None)
        self.assertTrue(d.rules()["pending"])
        self.current=previous
        d.retry()
        self.assertEqual(self.current,self.initial)

    def test_failed_switch(self):
        change=self.select.side_effect
        def fail(mouse,cur,mode,slot):
            result=change(mouse,cur,mode,slot)
            if mode==1:raise RuntimeError("simulated readback loss")
            return result
        self.select.side_effect=fail
        with self.assertRaises(RuntimeError):self.go("Gaming")
        self.assertEqual(self.current,self.initial)
        self.assertFalse(d.rules()["pending"])

    def test_reject(self):
        for mode,slot in [("Code",3),("Baseline",1),("Gaming",True)]:
            with self.assertRaises(ValueError):d.rules(mode,slot,self.current)
        d.switch(None,"Gaming")
        self.select.assert_not_called()

    def test_export(self):
        for gains in ([0]*9,[15]*10,[False]*10):
            with self.assertRaises(ValueError):d.eq_text(gains)
        with patch.object(os,"startfile"):
            a=Path(d.export_eq([4,2,1,0,0,0,0,0,0,-2]))
            b=Path(d.export_eq([0]*10))
            self.assertNotEqual(a,b)
            self.assertIn("Preamp: -4 dB",a.read_text())
            self.assertIn("16000 -2",a.read_text())
            self.assertIn("Preamp: 0 dB",b.read_text())

unittest.main(argv=sys.argv[:1])
