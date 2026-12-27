"""Only isolated profiles and fake device writes. Run python tests/controls_test.py."""
import os, sys, tempfile, unittest, json
from pathlib import Path
from unittest.mock import patch, Mock
from contextlib import nullcontext
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
scratch = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["LANES_HOME"] = scratch.name
os.environ["LANES_DB"] = str(Path(scratch.name)/"profile.db")
import controls, installed, cleaner, startup, tweaks, lanes, store, polling, sound_modes as sound, system_tools as system, ai_launch

class Mouse:
    dev,pid=1,42
    def __init__(self):
        self.ch=self
        self.code=3
    def name(self): return "Stand-in"
    def index(self,f): return 11 if f==0x8061 else None
    def request(self,dev,idx,fn,data=None):
        if fn==1: return bytes([0,0x7f])
        if fn==2: return bytes([self.code])
        if fn==3: self.code=data[0]; return bytes(16)
        raise AssertionError(fn)


class Tests(unittest.TestCase):
    def test_macro_media(self):
        import mouse_prog
        api=controls.Controls()
        player=dict(available=True,playing=True,source="sample",actions=["pause"])
        with patch.object(api,"playback",side_effect=[player,{"accepted":True}]) as play:
            mouse_prog.macros("pause",[dict(kind="action",action="media")])
            api.run_lanes_macro("pause")
            play.assert_called_with("pause","sample")

    def test_macro_quick(self):
        import mouse_prog
        api=controls.Controls(); api._window=Mock()
        mouse_prog.macros("quick",[dict(kind="action",action="quick")])
        api.run_lanes_macro("quick")
        api._window.evaluate_js.assert_called_once_with("window.openQuick()")

    def test_polling(self):
        mouse=Mouse()
        with patch.object(polling.hid,"_mouse",return_value=mouse):
            self.assertEqual(polling.rate()["current"],1000)
            with self.assertRaises(ValueError): polling.rate(750)
            self.assertEqual(polling.rate(2000)["current"],2000)
            self.assertEqual(polling.rate(undo=True)["current"],1000)
            mouse.code=9
            self.assertEqual(polling.rate(),{})

    def test_audio(self):
        cfg={"output":"headset","input":"mic","volume":36}
        before={"0:0":"A","0:1":"B","1:0":"C","1:1":"D","volume:headset":18}
        state=before.copy()
        store.put("sound_profiles",{"Code":cfg})
        with patch.object(sound,"audio",return_value=nullcontext(None)),patch.object(sound,"devices",return_value=[dict(kind=0,id="headset"),dict(kind=1,id="mic")]),patch.object(sound,"read",side_effect=lambda a,k:state[k]),patch.object(sound,"write",side_effect=lambda a,k,v:state.update({k:v})):
            lanes.ON_MODE[0]="Code"
            sound.switch(None,"Code")
            self.assertEqual(state["0:0"],"headset")
            self.assertEqual(state["volume:headset"],36)
            state["1:0"]="Manual"
            lanes.ON_MODE[0]=None
            sound.switch("Code",None)
            self.assertEqual(state,{**before,"1:0":"Manual"})
            self.assertFalse(store.get("sound_restore"))

    def test_audio_failure(self):
        store.put("sound_restore",[["0:1","old","new"]])
        with patch.object(sound,"read",return_value="new"),patch.object(sound,"write",side_effect=OSError):
            with self.assertRaises(RuntimeError): sound.restore(None)
        self.assertTrue(store.get("sound_restore"))
        store.delete("sound_restore")

    def test_queue(self):
        with patch.object(lanes,"QUEUE",Path(scratch.name)/"queue"):
            ai_launch.queue(dict(key="custom",exe=sys.executable,heavy=True))
            q=lanes.queue_read()
            self.assertEqual(len(q),1)
            self.assertIsNone(lanes.pick(q,1024,True,{}))
            self.assertEqual(lanes.pick(q,1024,False,{})["cmd"],[sys.executable])

    def test_network(self):
        self.assertEqual(system.stats([2,4,None,9,5]),dict(mean=5,jitter=3,lost=1,sent=5))
        self.assertIsNone(system.stats([None]*8)["mean"])
        for name in ("bad && host","a/b","-n","https://example.com"):
            with self.assertRaises(ValueError): system.network(name)

    def test_sensors(self):
        self.assertEqual(system.readings({"GetFan1Speed":4500,"GetCPUTemp":255,"GetGPUTemp":64}),{"Fan 1":"4500 RPM","GPU":"64 °C"})

    def test_protected(self):
        for n in ("Riot Vanguard","FACEIT Anti-Cheat","EasyAntiCheat","BattlEye","BEService","NVIDIA Graphics Driver"):
            self.assertTrue(installed.is_riot(n,""),n)
        for n in ("faceit.exe","easyanticheat","battleye","beservice.exe"):
            self.assertTrue(cleaner._never_name(n))
            self.assertTrue(any(x in n for x in startup.LOCKED))

    def test_restore_required(self):
        entry=dict(name="Example",publisher="Maker",folder="",noremove=False)
        with patch.object(installed,"_find",return_value=entry),patch.object(installed,"uninstall",return_value="") as run,patch.object(tweaks,"admin",side_effect=[{},dict(created=True)]):
            api=controls.Controls()
            self.assertIn("Nothing",api.protected_remove("key"))
            run.assert_not_called()
            self.assertFalse(api.protected_remove("key"))
            run.assert_called_once_with("key")

    def test_power(self):
        with patch.object(tweaks,"power_get",side_effect=[("a","low"),("b","high")]),patch.object(tweaks,"power_plans",return_value={"a":"low","b":"high"}),patch.object(tweaks,"power_set",return_value=True) as setter:
            rec={}
            tweaks.apply(dict(power_plan="b"),rec)
            self.assertEqual(rec["power"]["old"],"a")
            tweaks.undo(rec)
            self.assertEqual([c.args[0] for c in setter.call_args_list],["b","a"])


if __name__=="__main__":
    unittest.main(argv=sys.argv[:1])
