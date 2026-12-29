"""Synthetic equipment. No real device writes or elevated helpers."""
import sys,os,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch,Mock
sys.path.insert(0,sys.argv[1])
import input_panel as inputs,thermal_panel as therm,store,lanes,controls,local_tools,ai_launch,startup,hw

class FakeMouse:
    dev,pid=1,10
    def __init__(self):
        self.ch=self
        self.mode=2
        self.slot=1
        self.writes=[]
        self.descriptor=bytes.fromhex("0108010501051000ff0a040000000000")
    def name(self):return "Example"
    def index(self,k):return 33 if k==0x8100 else None
    def request(self,dev,index,op,data=b""):
        assert dev==self.dev and index==33 and op in range(6)
        if op==0:return self.descriptor
        if op==2:return bytes([self.mode])+bytes(15)
        if op==4:return self.slot.to_bytes(2,"big")+bytes(14)
        if op==5:
            assert data[:2]==bytes(2)
            start=int.from_bytes(data[2:],"big")
            return (bytes.fromhex("000101ff000200ff000300ff000400ff000501ff")+bytes(16))[start:start+16]
        self.writes.append(op)
        if op==1:self.mode=data[0]
        if op==3:self.slot=int.from_bytes(data,"big")
        return bytes(16)

class Hardware(unittest.TestCase):
    def test_desktop_dpi_carryover(self):
        m=FakeMouse()
        m.dpi=(1600,1600)
        m.get_dpi=lambda:m.dpi
        def set_dpi(x,y):
            m.dpi=(x,y)
            return True
        m.set_dpi=set_dpi
        with patch.object(inputs.hid,"_mouse",return_value=m):
            cur=inputs.onboard()["profile"]
            active=inputs.onboard(cur,1,1)["profile"]
            m.dpi=(800,800)
            inputs.onboard(active,undo=True)
            self.assertEqual(m.dpi,(1600,1600))
            self.assertIsNone(store.get("desktop_mouse_restore"))
            active=inputs.onboard(cur,1,1)["profile"]
            m.dpi=(800,800)
            inputs.onboard(active,2,None)
            self.assertEqual(m.dpi,(1600,1600))

    def test_slots(self):
        m=FakeMouse()
        with patch.object(inputs.hid,"_mouse",return_value=m):
            cur=inputs.onboard()["profile"]
            self.assertEqual(cur["enabled"],[1,5])
            for slot in [0,2,6,True]:
                with self.assertRaises(ValueError):
                    inputs.onboard(cur,1,slot)
            self.assertFalse(m.writes)
            new=inputs.onboard(cur,1,5)
            self.assertTrue(new["undo"])
            self.assertEqual(m.slot,5)
            with self.assertRaises(ValueError):
                inputs.onboard(cur,1,1)
            inputs.onboard(new["profile"],undo=True)
            self.assertEqual(m.mode,2)
            self.assertEqual(m.writes,[1,3,1])

    def test_unknown_mouse(self):
        m=FakeMouse()
        m.descriptor=bytes(16)
        self.assertFalse(inputs.inspect(m))
        self.assertFalse(m.writes)
        self.assertFalse(inputs.inspect(None))

    def test_input(self):
        state=dict(primary=0,repeat=30,delay=2,lines=0xffffffff)
        with patch.object(inputs,"read",side_effect=state.get),patch.object(inputs,"write",side_effect=state.__setitem__):
            self.assertIn("lines",inputs.settings("lines",4)["undo"])
            self.assertEqual(inputs.settings("lines",undo=True)["values"]["lines"],0xffffffff)
            inputs.settings("primary",1)
            state["primary"]=0
            with self.assertRaises(ValueError):
                inputs.settings("primary",undo=True)
            for k,v in [("delay",4),("repeat",-1),("primary",True),("bogus",1),("lines",101)]:
                with self.assertRaises(ValueError):
                    inputs.settings(k,v)

    def test_thermal(self):
        with patch.object(therm,"supported",return_value=True),patch.object(therm.psutil,"sensors_battery",return_value=NS(power_plugged=False)),patch.object(therm.system_tools,"ps",return_value=1) as run:
            for prev,nxt in [(2,3),(255,2),(1,99),(True,1)]:
                with self.assertRaises(ValueError):therm.set_mode(prev,nxt)
            run.assert_not_called()
            therm.set_mode(2,1)
            with self.assertRaises(RuntimeError):therm.set_mode(1,2)

    def test_vram(self):
        q=[dict(kind="model",created=1,video_gb=4),dict(kind="CPU",created=2)]
        with patch.object(lanes,"video_free",return_value=dict(free=5)):
            self.assertIs(lanes.pick(q,60,False,{}),q[0])
            self.assertIs(lanes.pick(q,60,False,{},pending_video=3),q[1])
            self.assertIsNone(lanes.pick(q,1,False,{}))
        with patch.object(lanes,"video_free",return_value=None):
            self.assertIs(lanes.pick(q,60,False,{}),q[1])
        with patch.object(hw,"gpu",return_value=dict(vram_total=8,vram_used=3,vendor="AMD")),patch.object(hw,"gpus",return_value=[{},{}]):
            self.assertIsNone(lanes.video_free())

    def test_queue(self):
        with patch.object(lanes,"video_free",return_value=dict(total=8,free=1)),patch.object(lanes,"submit") as submit:
            for gb in (12,True,0,-10):
                with self.assertRaises(ValueError):
                    ai_launch.queue(dict(key="custom",exe=sys.executable,video=gb))
            submit.assert_not_called()
            ai_launch.queue(dict(key="custom",exe=sys.executable,video=4))
            self.assertEqual(submit.call_args.kwargs["video_gb"],4)

    def test_eq(self):
        api=controls.Controls()
        for levels in [[0]*9,[13]*10,[False]*10]:
            with self.assertRaises(ValueError):api.eq_profile("Focus",levels)
        api.eq_profile("Focus",[2]*10)
        self.assertEqual(api.eq_profile("Focus"),[2]*10)
        self.assertEqual(api.eq_profile("Code"),[0]*10)

    def test_cleanup(self):
        row=dict(id="HKCU|Run|demo",command="test",locked=False,on=True,admin=False,name="Demo")
        def disable(key,on):row["on"]=on;return True
        with patch.object(startup,"apps",return_value=[row]),patch.object(local_tools,"missing_target",return_value=True),patch.object(startup,"set_enabled",side_effect=disable) as change:
            token=local_tools.startup_leftovers()[0]["token"]
            row["locked"]=True
            self.assertFalse(local_tools.startup_leftovers())
            row["locked"]=False
            row["command"]="changed"
            with self.assertRaises(ValueError):local_tools.startup_leftovers(token)
            change.assert_not_called()
            token=local_tools.startup_leftovers()[0]["token"]
            self.assertFalse(local_tools.startup_leftovers(token))
            change.assert_called_once_with(row["id"],False)

if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
