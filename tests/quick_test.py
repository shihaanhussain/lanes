"""Isolated Quick controls tests. Never changes real radios, audio or power."""
import asyncio, os, tempfile, sys, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock, AsyncMock
from contextlib import nullcontext
scratch=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["LANES_HOME"]=scratch.name
os.environ["LANES_DB"]=str(Path(scratch.name)/"profile.db")
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import sound_modes as sound, quick, store, tweaks, controls

class Tests(unittest.TestCase):
    def test_dashboard_status(self):
        for radio,profiles,label in [("on",[{"active":True}],"Connected"),
                                     ("on",[{"active":False}],"Not connected"),
                                     ("off",[],"Off"),("on",None,"Status unavailable")]:
            with patch.object(quick,"radios",new=AsyncMock(return_value={"wifi":radio})),patch.object(
                    quick,"wifi_profiles",new=AsyncMock(return_value=profiles,side_effect=OSError if profiles is None else None)) as query:
                result=asyncio.run(quick.dashboard_status())
                self.assertEqual(result["link"],label)
                if radio=="off":
                    query.assert_not_awaited()

    def test_remove_only_selected(self):
        from winrt.windows.devices import enumeration as e, bluetooth as bt
        from winrt.windows.devices.enumeration import DeviceUnpairingResultStatus as S
        def fake(key):
            return SimpleNamespace(id=key,name="Headset",properties={},pairing=SimpleNamespace(is_paired=True,
                unpair_async=AsyncMock(return_value=SimpleNamespace(status=S.UNPAIRED))))
        a,b=fake("1"),fake("2")
        driver=Mock(find_all_async=AsyncMock(side_effect=[[a,b],[a],[]]))
        with patch.object(e,"DeviceInformation",driver),patch.object(bt,"BluetoothDevice",Mock()),patch.object(bt,"BluetoothLEDevice",Mock()):
            remaining=asyncio.run(quick.paired(quick.token("2")))
            self.assertEqual(remaining[0]["id"],quick.token("1"))
            a.pairing.unpair_async.assert_not_awaited()
            b.pairing.unpair_async.assert_awaited_once()

    def test_no_arbitrary_actions(self):
        with self.assertRaises(KeyError):
            quick.native("some-command")
        with patch.object(quick,"wifi",return_value=[dict(name="Local")]),patch.object(quick.subprocess,"run") as run:
            with self.assertRaises(ValueError):
                quick.connect("Other")
            run.assert_not_called()

    def test_radio_denied(self):
        from winrt.windows.devices import radios as r
        wifi=SimpleNamespace(kind=r.RadioKind.WI_FI,state=r.RadioState.ON,set_state_async=AsyncMock())
        driver=Mock(get_radios_async=AsyncMock(return_value=[wifi]),request_access_async=AsyncMock(return_value=None))
        with patch.object(r,"Radio",driver):
            with self.assertRaises(RuntimeError):
                asyncio.run(quick.radios("wifi",False))
            wifi.set_state_async.assert_not_awaited()

    def test_change_audio_and_undo(self):
        start={f"{i}:{j}":str(i)+str(j) for i in range(2) for j in range(3)}
        state=start.copy()
        with patch.object(sound,"audio",return_value=nullcontext(None)),patch.object(sound,"devices",return_value=[dict(kind=0,id="USB"),dict(kind=1,id="mic")]),patch.object(sound,"read",side_effect=lambda a,k:state[k]),patch.object(sound,"write",side_effect=lambda a,k,v:state.update({k:v})):
            sound.manual(dict(output="USB",input="mic",calls=True))
            self.assertEqual(state["1:2"],"mic")
            self.assertEqual(state["0:1"],"USB")
            sound.manual(dict(undo=True))
            self.assertEqual(start,state)
            with self.assertRaises(ValueError):
                sound.manual(dict(gain=120))
            with self.assertRaises(ValueError):
                sound.manual(dict(output="gone"))

    def test_saver(self):
        state=[30]
        plan="381b4222-f694-41f0-9685-ff5bb260df2e"
        def set_value(*args):
            state[0]=args[-1]
            return 0
        with patch('pc_platform.chassis',return_value=('Notebook',True)),patch.object(quick.battery,"live",return_value={"pct":30}),patch.object(quick,"dc_value",side_effect=lambda p:state[0]),patch.object(tweaks,"power_get",return_value=(plan,"Balanced")),patch.object(tweaks,"power_set",return_value=True),patch.object(quick.ctypes,"windll") as dll:
            dll.powrprof.PowerWriteDCValueIndex.side_effect=set_value
            self.assertEqual(quick.set_saver(100)["threshold"],100)
            self.assertEqual(quick.set_saver(None,True)["threshold"],30)
            with self.assertRaises(ValueError):
                quick.set_saver(102)

if __name__=="__main__":
    unittest.main(argv=sys.argv[:1])
