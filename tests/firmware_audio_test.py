"""Simulated firmware, audio devices and app volume sessions. Never touch physical settings."""
import sys,unittest
from contextlib import nullcontext
from types import SimpleNamespace as NS
from unittest.mock import patch,Mock
sys.path.insert(0,sys.argv[1])
import thermal_panel as f,endpoint_tools as e,sound_modes as s,store,lanes

class HomeAudioTests(unittest.TestCase):
    def test_reads_current_output_only_and_recovers_from_disconnect(self):
        def device(level, muted):
            endpoint = Mock()
            volume = endpoint.Activate.return_value.QueryInterface.return_value
            volume.GetMasterVolumeLevelScalar.return_value = level
            volume.GetMute.return_value = muted
            return endpoint

        api = Mock()
        current = api.GetDeviceEnumerator.return_value.GetDefaultAudioEndpoint
        current.side_effect = [device(.58, False), OSError("unplugged"), device(.2, True)]
        with patch.object(s, "audio", return_value=nullcontext(api)):
            self.assertEqual(s.output_levels(), (58, False))
            with self.assertRaises(OSError):
                s.output_levels()
            self.assertEqual(s.output_levels(), (20, True))
        self.assertEqual([c.args for c in current.call_args_list], [(0, 1)] * 3)
        api.GetAllDevices.assert_not_called()
        api.GetMicrophone.assert_not_called()
        api.CreateDevice.assert_not_called()


class DeviceTests(unittest.TestCase):
    def setUp(self):
        for key in ("sound_restore","sound_profiles","app_levels","effect_history"):
            store.delete(key)
        self.enterContext(patch.object(lanes,"ON_MODE",[None]))
        self.enterContext(patch.object(s,"audio",return_value=nullcontext(None)))

    def test_firmware(self):
        with patch.object(f,"supported",return_value=True),patch.object(f.system_tools,"ps",return_value=1) as run:
            for old,new in ((0,0),(True,0),(1,2),(0,None)):
                with self.assertRaises(ValueError):f.set_cooling(old,new)
            run.assert_not_called()
            self.assertEqual(f.read_cooling(),1)
            f.set_cooling(0,1)
            self.assertEqual(run.call_args.kwargs["env"]["LANES_COOL_FROM"],"0")
            run.return_value=3
            self.assertIsNone(f.read_cooling())
            with self.assertRaises(RuntimeError):f.set_cooling(1,0)
        with patch.object(f,"supported",return_value=False),patch.object(f.system_tools,"ps") as run:
            self.assertIsNone(f.read_cooling())
            with self.assertRaises(ValueError):f.set_cooling(0,1)
            run.assert_not_called()

    def test_tables(self):
        row=dict(Active=True,Fan_Id=1,Sensor_ID=0,Mode=2,SensorTable_Len=3,FanTable_Len=3,
                 SensorTable_Data=[35,55,90,0],FanTable_Data=[0,33,90,0])
        self.assertEqual(f.fan_tables([row])[0][1],[(35,0),(55,33),(90,90)])
        for edit in [dict(Active=False),dict(FanTable_Len=2),dict(FanTable_Data=[0,1]),
                     dict(SensorTable_Data=[1,1,2]),dict(FanTable_Data=[0,-1,65535])]:
            self.assertFalse(f.fan_tables([dict(row,**edit)]))

    def test_effects(self):
        import win_audio
        switch=NS(on=0)
        switch.Enabled=lambda:switch.on
        switch.Set=lambda value,context:setattr(switch,"on",value)
        with patch.object(e,"effect_device",side_effect=lambda a,c:("mic" if c else "speaker",None)),patch.object(win_audio,"hardware_toggle",side_effect=lambda dev,c:(3,switch) if c else None):
            key=e.effects()[0]["key"]
            self.assertTrue(e.effects(key,False)[0]["undo"])
            with self.assertRaises(ValueError):e.effects(key,False)
            with self.assertRaises(ValueError):e.effects("incorrect",True)
            self.assertFalse(e.effects(key,True,True)[0]["enabled"])
            self.assertFalse(store.get("effect_history"))

    def test_failed_toggle(self):
        switch=Mock()
        switch.Enabled.side_effect=[0,0]
        with self.assertRaises(RuntimeError):e.set_toggle(switch,False,True)
        self.assertEqual([x.args[0] for x in switch.Set.call_args_list],[1,0])

    def test_mic_and_calls(self):
        before={"0:0":"A","0:1":"B","0:2":"C","1:0":"D","1:1":"E","1:2":"F","volume:mic":25,"volume:headset":18}
        state=before.copy()
        devices=[dict(kind=0,id="headset"),dict(kind=1,id="mic")]
        with patch.object(s,"devices",return_value=devices),patch.object(s,"read",side_effect=lambda a,k:state[k]),patch.object(s,"write",side_effect=lambda a,k,v:state.update({k:v})):
            s.save("Code","headset","mic",36,40,True)
            lanes.ON_MODE[0]="Code"
            s.switch(None,"Code")
            self.assertEqual(state["1:2"],"mic")
            self.assertEqual(state["0:2"],"headset")
            self.assertEqual(state["volume:mic"],40)
            state["volume:mic"]=57
            lanes.ON_MODE[0]=None
            s.switch("Code",None)
            self.assertEqual(state,{**before,"volume:mic":57})
            for args in [("","",None,40,False,None),("","",None,None,True,None),("","mic",None,101,False,None),("","",None,None,False,-1)]:
                with self.assertRaises(ValueError):s.save("Code",*args)

    def test_profile_microphone_mute(self):
        from controls import Controls

        api = Controls()
        state = {"1:0": "old", "1:1": "old", "mute:mic": False}
        endpoints = [dict(kind=1, id="mic")]
        manual_undo = [["mute:other", False, True]]
        store.put("audio_manual", manual_undo)
        self.addCleanup(store.delete, "audio_manual")
        store.put("sound_profiles", {"Gaming": {"output": "headset", "volume": 30}})
        with (
            patch.object(s, "devices", return_value=endpoints),
            patch.object(s, "read", side_effect=lambda a, k: state[k]),
            patch.object(s, "write", side_effect=lambda a, k, v: state.update({k: v})) as write,
        ):
            api.audio_save("Code", "", "mic", None, mic_mute=True)
            write.assert_not_called()
            self.assertIs(store.get("sound_profiles")["Code"]["mic_mute"], True)
            lanes.ON_MODE[0] = "Code"
            s.switch(None, "Code")
            self.assertEqual(write.call_args_list[0].args, (None, "mute:mic", True))
            self.assertTrue(state["mute:mic"])
            lanes.ON_MODE[0] = None
            s.switch("Code", None)
            self.assertEqual(state, {"1:0": "old", "1:1": "old", "mute:mic": False})
            self.assertFalse(store.get("sound_restore"))
            self.assertEqual(store.get("audio_manual"), manual_undo)

            state["mute:mic"] = True
            api.audio_save("Code", "", "mic", None, mic_mute=False)
            lanes.ON_MODE[0] = "Code"
            s.switch(None, "Code")
            self.assertFalse(state["mute:mic"])
            state["mute:mic"] = True  # A manual change takes precedence.
            write.reset_mock()
            lanes.ON_MODE[0] = None
            s.switch("Code", None)
            self.assertNotIn("mute:mic", [call.args[1] for call in write.call_args_list])
            self.assertTrue(state["mute:mic"])

            saved = store.get("sound_profiles")
            for mic, mute in [("", True), ("mic", "mute"), ("mic", 0),
                              ("other", False), (["mic"], True), ("x" * 4097, True)]:
                with self.subTest(mic=mic if isinstance(mic, list) else None, mute=mute):
                    with self.assertRaises(ValueError):
                        api.audio_save("Code", "", mic, None, mic_mute=mute)
            self.assertEqual(store.get("sound_profiles"), saved)
            api.audio_save("Code", "", "mic", None)
            self.assertIs(store.get("sound_profiles")["Code"]["mic_mute"], False)
            s.save("Code", "", "mic", None, mic_mute=True)
            endpoints.clear()
            with self.assertRaises(ValueError):
                api.audio_save("Code", "", "mic", 33)
            self.assertIs(store.get("sound_profiles")["Code"]["mic_mute"], True)
            endpoints.extend([dict(kind=1, id="mic"), dict(kind=1, id="other")])
            s.save("Code", "", "mic", 33)
            self.assertIs(store.get("sound_profiles")["Code"]["mic_mute"], True)
            api.audio_save("Code", "", "other", None)
            self.assertNotIn("mic_mute", store.get("sound_profiles")["Code"])
            api.audio_save("Code", "", "mic", None, mic_mute=True)
            api.audio_save("Code", "", "mic", None, mic_mute=None)
            self.assertNotIn("mic_mute", store.get("sound_profiles")["Code"])
            self.assertEqual(store.get("sound_profiles")["Gaming"], saved["Gaming"])
            write.reset_mock()
            lanes.ON_MODE[0] = "Code"
            s.switch(None, "Code")
            self.assertNotIn("mute:mic", [call.args[1] for call in write.call_args_list])
            lanes.ON_MODE[0] = None
            s.switch("Code", None)

    def test_restore_keeps_fallback_microphone_muted_until_previous_device_returns(self):
        state = {"1:1": "mic", "mute:mic": True}
        disconnected = True

        def write(_, key, value):
            if disconnected and value == "old":
                raise OSError("Previous microphone unplugged")
            state[key] = value

        changes = [["mute:mic", False, True], ["1:1", "old", "mic"]]
        store.put("sound_restore", changes)
        with (patch.object(s, "read", side_effect=lambda a,k: state[k]),
              patch.object(s, "write", side_effect=write)):
            with self.assertRaises(RuntimeError):
                s.restore(None)
            self.assertEqual(state, {"1:1": "mic", "mute:mic": True})
            self.assertEqual(store.get("sound_restore"), changes)
            disconnected = False
            s.restore(None)
            self.assertEqual(state, {"1:1": "old", "mute:mic": False})
            self.assertFalse(store.get("sound_restore"))

    def test_profile_mute_restore_after_reconnect(self):
        state = {"1:0": "old", "1:1": "old", "mute:mic": False}
        disconnected = False

        def read(_, key):
            if key == "mute:mic" and disconnected:
                raise OSError("Device unplugged")
            return state[key]

        with (
            patch.object(s, "devices", return_value=[dict(kind=1, id="mic")]),
            patch.object(s, "read", side_effect=read),
            patch.object(s, "write", side_effect=lambda a, k, v: state.update({k: v})),
        ):
            s.save("Code", "", "mic", None, mic_mute=True)
            lanes.ON_MODE[0] = "Code"
            s.switch(None, "Code")
            disconnected = True
            lanes.ON_MODE[0] = None
            with self.assertRaises(RuntimeError):
                s.switch("Code", None)
            self.assertEqual(store.get("sound_restore"), [["mute:mic", False, True]])
            disconnected = False
            s.switch(None, None)
            self.assertFalse(state["mute:mic"])
            self.assertFalse(store.get("sound_restore"))
            s.audio.reset_mock()
            s.switch(None, None)
            s.sync_sessions()
            s.audio.assert_not_called()

    def test_session_limit(self):
        store.put("app_levels",{"Code":{"call":60}})
        store.put("sound_profiles",{"Code":{"ceiling":35}})
        def make(level):
            obj=NS(level=level)
            obj.GetMasterVolume=lambda:obj.level
            obj.SetMasterVolume=lambda value,context:setattr(obj,"level",value)
            return obj
        levels=[make(.81),make(.12),make(.7)]
        names=["browser","music","call"]
        rows=[(name,name,v) for name,v in zip(names,levels)]
        with patch.object(s,"sessions",return_value=rows):
            seen=set()
            s.mix(None,"Code",seen)
            self.assertEqual([v.level for v in levels],[.35,.12,.6])
            levels[0].level=.46
            rows.append(("new","alerts",make(.9)))
            s.mix(None,"Code",seen)
            self.assertEqual(rows[-1][-1].level,.35)
            self.assertEqual(levels[0].level,.46)
            s.restore(None)
            self.assertEqual([v.level for v in levels],[.46,.12,.7])
            self.assertEqual(rows[-1][-1].level,.9)
unittest.main(argv=sys.argv[:1])
