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

    def test_linked_roles_lost_reply(self):
        before = {"0:0": "speakers", "0:1": "monitor"}
        state = before.copy()
        def change(_, key, value):
            if value == "usb":
                # Windows can switch both defaults before returning to us.
                state.update({"0:0": "usb", "0:1": "usb"})
                raise OSError("lost reply after switching")
            state[key] = value

        with (patch.object(s, "devices", return_value=[dict(kind=0, id="usb")]),
              patch.object(s, "read", side_effect=lambda _, k: state[k]),
              patch.object(s, "write", side_effect=change)):
            with self.assertRaises(OSError):
                s.apply(None, dict(input="", output="usb", volume=None), "sound_restore")
        self.assertEqual(state, before)
        self.assertFalse(store.get("sound_restore"))

    def test_replaced_default_during_profile(self):
        state = {"1:0": "old", "1:1": "old", "mute:mic": True}
        def change(_, key, value):
            state[key] = value
            if key == "1:0" and value == "mic":
                state["1:1"] = "replacement"

        with (patch.object(s, "devices", return_value=[dict(kind=1, id="mic")]),
              patch.object(s, "read", side_effect=lambda _, k: state[k]),
              patch.object(s, "write", side_effect=change)):
            with self.assertRaises(RuntimeError):
                s.apply(None, dict(input="mic", output="", volume=None, mic_mute=False), "sound_restore")
        self.assertEqual(state, {"1:0": "old", "1:1": "replacement", "mute:mic": True})
        self.assertFalse(store.get("sound_restore"))

    def test_linked_roles_and_manual_mute_are_verified_before_routing(self):
        state = {"1:0": "old", "1:1": "old", "mute:mic": False}
        writes = []
        self.addCleanup(store.delete, "audio_manual")

        def change(_, key, value):
            writes.append((key, value))
            if key.startswith("1:"):
                self.assertTrue(state["mute:mic"])
                state.update({"1:0": value, "1:1": value})
            else:
                state[key] = value

        with (patch.object(s, "devices", return_value=[dict(kind=1, id="mic")]),
              patch.object(s, "read", side_effect=lambda _, k: state[k]),
              patch.object(s, "write", side_effect=change)):
            s.manual(dict(input="mic", mic_mute=True))
            self.assertEqual(writes, [("mute:mic", True), ("1:0", "mic")])
            self.assertEqual(len(store.get("audio_manual")), 3)
            s.manual({"undo": True})
            self.assertEqual(state, {"1:0": "old", "1:1": "old", "mute:mic": False})

    def test_removed_mic_before_unmute(self):
        state = {"1:0": "old", "1:1": "old", "mute:mic": True}
        def change(_, key, value):
            state[key] = value
            if key == "1:1" and value == "mic":
                # The first role changes after its individual readback.
                state["1:0"] = "fallback"

        with (patch.object(s, "devices", return_value=[dict(kind=1, id="mic")]),
              patch.object(s, "read", side_effect=lambda _, k: state[k]),
              patch.object(s, "write", side_effect=change) as writes):
            with self.assertRaises(RuntimeError):
                s.apply(None, dict(input="mic", output="", volume=None, mic_mute=False), "sound_restore")
            self.assertNotIn("mute:mic", [call.args[1] for call in writes.call_args_list])
            self.assertEqual(state, {"1:0": "fallback", "1:1": "old", "mute:mic": True})
            self.assertFalse(store.get("sound_restore"))

    def test_unmuted_before_routing_refuses_input_swap(self):
        state = {"1:0": "old", "1:1": "old", "mute:mic": True}
        put = store.put
        def save(slot, rows):
            put(slot, rows)
            if rows:
                state["mute:mic"] = False
        with (patch.object(s, "devices", return_value=[dict(kind=1, id="mic")]),
              patch.object(s, "read", side_effect=lambda _, k: state[k]),
              patch.object(store, "put", side_effect=save),
              patch.object(s, "write") as writes):
            with self.assertRaisesRegex(RuntimeError, "mute changed"):
                s.apply(None, dict(input="mic", output="", volume=None, mic_mute=True), "sound_restore")
            writes.assert_not_called()
            self.assertFalse(store.get("sound_restore"))

    def test_mute_lost_on_final_route_rolls_back(self):
        state = {"1:0": "old", "1:1": "old", "mute:mic": False}
        original = state.copy()
        def change(_, key, value):
            state[key] = value
            if key == "1:1" and value == "mic":
                state["mute:mic"] = False

        with (patch.object(s, "devices", return_value=[dict(kind=1, id="mic")]),
              patch.object(s, "read", side_effect=lambda _, k: state[k]),
              patch.object(s, "write", side_effect=change)):
            with self.assertRaisesRegex(RuntimeError, "mute changed"):
                s.apply(None, dict(input="mic", output="", volume=None, mic_mute=True), "sound_restore")
            self.assertEqual(state, original)
            self.assertFalse(store.get("sound_restore"))

    def test_restore_linked_defaults_keeps_distinct_originals(self):
        state = {"1:0": "mic", "1:1": "mic", "mute:mic": True}
        store.put("sound_restore", [["mute:mic", False, True], ["1:0", "old1", "mic"],
                                    ["1:1", "old2", "mic"]])
        def change(_, key, value):
            state[key] = value
            if key == "1:1":
                state["1:0"] = value

        with (patch.object(s, "read", side_effect=lambda _, k: state[k]),
              patch.object(s, "write", side_effect=change)):
            s.restore(None)
            self.assertEqual(state, {"1:0": "old1", "1:1": "old2", "mute:mic": False})
            self.assertFalse(store.get("sound_restore"))

    def test_restore_final_role_relinks_previous_keeps_mute_and_retries(self):
        for fallback in ("mic", "old1"):
            with self.subTest(fallback=fallback):
                state = {"1:0": "mic", "1:1": "mic", "mute:mic": True}
                store.put("sound_restore", [["mute:mic", False, True], ["1:0", "old1", "mic"],
                                            ["1:1", "old2", "mic"]])
                linked = True
                def change(_, key, value):
                    state[key] = value
                    if linked and key == "1:0":
                        state["1:1"] = fallback

                with (patch.object(s, "read", side_effect=lambda _, k: state[k]),
                      patch.object(s, "write", side_effect=change)):
                    with self.assertRaises(RuntimeError):
                        s.restore(None)
                    self.assertTrue(state["mute:mic"])
                    self.assertIn(["1:1", "old2", fallback], store.get("sound_restore"))
                    linked = False
                    s.restore(None)
                    self.assertEqual(state, {"1:0": "old1", "1:1": "old2", "mute:mic": False})
                    self.assertFalse(store.get("sound_restore"))

    def test_already_selected_sibling_survives_linked_restore(self):
        for kind in (0, 1):
            for changed, sibling in (("0","1"), ("1","0")):
                with self.subTest(kind=kind, changed=changed):
                    first, second = f"{kind}:{changed}", f"{kind}:{sibling}"
                    state = {first: "old", second: "usb", "mute:usb": False}
                    original = state.copy()
                    cfg = dict(input="usb" if kind else "", output="" if kind else "usb",
                               volume=None, mic_mute=True if kind else None)
                    def change(_, key, value):
                        state[key] = value
                        if key == first:
                            state[second] = value

                    with (patch.object(s, "devices", return_value=[dict(kind=kind, id="usb")]),
                          patch.object(s, "read", side_effect=lambda _, k: state[k]),
                          patch.object(s, "write", side_effect=change)):
                        s.apply(None, cfg, "sound_restore")
                        s.restore(None)
                        self.assertEqual(state, original)
                        self.assertFalse(store.get("sound_restore"))

    def test_already_selected_sibling_manual_preference_survives_retry(self):
        for kind in (0, 1):
            with self.subTest(kind=kind):
                first, second = f"{kind}:0", f"{kind}:1"
                state = {first: "old", second: "usb", "mute:usb": False}
                cfg = dict(input="usb" if kind else "", output="" if kind else "usb",
                           volume=None, mic_mute=True if kind else None)
                linked = True
                def change(_, key, value):
                    state[key] = value
                    if key == first or (key == second and linked):
                        state.update({first: value, second: value})

                with (patch.object(s, "devices", return_value=[dict(kind=kind, id="usb")]),
                      patch.object(s, "read", side_effect=lambda _, k: state[k]),
                      patch.object(s, "write", side_effect=change)):
                    s.apply(None, cfg, "sound_restore")
                    state[second] = "manual"
                    with self.assertRaises(RuntimeError):
                        s.restore(None)
                    self.assertEqual(state[second], "manual")
                    self.assertEqual(state["mute:usb"], bool(kind))
                    state[second] = "new manual"
                    linked = False
                    s.restore(None)
                    self.assertEqual(state, {first: "old", second: "new manual", "mute:usb": False})
                    self.assertFalse(store.get("sound_restore"))

    def test_retry_guard_changed_then_microphone_falls_back(self):
        state = {"1:0": "mic", "1:1": "mic", "mute:mic": True}
        store.put("sound_restore", [["mute:mic", False, True], ["1:0", "old1", "mic"],
                                    ["1:1", "old2", "mic"]])
        def change(_, key, value):
            state[key] = value
            if key == "1:0":
                state["1:1"] = value

        with (patch.object(s, "read", side_effect=lambda _, k: state[k]),
              patch.object(s, "write", side_effect=change)):
            with self.assertRaises(RuntimeError):
                s.restore(None)
            self.assertIn(["1:1", "old2", "old1"], store.get("sound_restore"))
            state["1:1"] = "mic"
            with self.assertRaises(RuntimeError):
                s.restore(None)
            self.assertTrue(state["mute:mic"])
            self.assertEqual(state["1:1"], "mic")
            self.assertTrue(store.get("sound_restore"))
            state["1:1"] = "old2"
            s.restore(None)
            self.assertFalse(state["mute:mic"])
            self.assertFalse(store.get("sound_restore"))

    def test_fallback_after_verification_blocks_unmute(self):
        state = {"1:1": "old", "mute:mic": True}
        changes = [["mute:mic", False, True], ["1:1", "old", "mic"]]
        store.put("sound_restore", changes)
        def read(_, key):
            if key == "mute:mic":
                state["1:1"] = "mic"
            return state[key]

        with (patch.object(s, "read", side_effect=read),
              patch.object(s, "write") as writes):
            with self.assertRaises(RuntimeError):
                s.restore(None)
            writes.assert_not_called()
            self.assertEqual(store.get("sound_restore"), changes)

    def test_linked_restore_preserves_manual_sibling_in_either_order(self):
        for manual, other in (("1:0", "1:1"), ("1:1", "1:0")):
            with self.subTest(manual=manual):
                state = {manual: "user", other: "mic", "mute:mic": True}
                store.put("sound_restore", [["mute:mic", False, True], ["1:0", "old", "mic"],
                                            ["1:1", "old", "mic"]])
                linked = True
                def change(_, key, value):
                    state[key] = value
                    if linked and key.startswith("1:"):
                        state.update({"1:0": value, "1:1": value})

                with (patch.object(s, "read", side_effect=lambda _, k: state[k]),
                      patch.object(s, "write", side_effect=change)):
                    with self.assertRaises(RuntimeError):
                        s.restore(None)
                    self.assertEqual(state[manual], "user")
                    self.assertTrue(state["mute:mic"])
                    self.assertTrue(store.get("sound_restore"))
                    linked = False
                    s.restore(None)
                    self.assertEqual(state, {manual: "user", other: "old", "mute:mic": False})
                    self.assertFalse(store.get("sound_restore"))

    def test_legacy_manual_mute_waits_for_input_restore(self):
        state = {"1:0": "mic", "1:1": "mic", "mute:mic": True}
        disconnected = True
        def change(_, key, value):
            if disconnected and value == "old":
                raise OSError("old mic unavailable")
            state[key] = value

        # Older manual changes journaled the mute after the default changes.
        store.put("audio_manual", [["1:0", "old", "mic"], ["1:1", "old", "mic"],
                                   ["mute:mic", False, True]])
        self.addCleanup(store.delete, "audio_manual")
        with (patch.object(s, "read", side_effect=lambda _, k: state[k]),
              patch.object(s, "write", side_effect=change)):
            with self.assertRaises(RuntimeError):
                s.manual({"undo": True})
            self.assertTrue(state["mute:mic"])
            self.assertEqual(len(store.get("audio_manual")), 3)
            disconnected = False
            s.manual({"undo": True})
            self.assertEqual(state, {"1:0": "old", "1:1": "old", "mute:mic": False})
            self.assertFalse(store.get("audio_manual"))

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
            self.assertEqual(store.get("sound_restore"), [["mute:mic", False, True],
                                                          ["1:0", "old", "mic"],
                                                          ["1:1", "old", "mic"]])
            disconnected = False
            # Reconnection itself can change the multimedia default.
            state["1:1"] = "mic"
            s.switch(None, None)
            self.assertEqual(state["1:1"], "old")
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
