"""No hardware, registry, network or service changes."""
import asyncio,os,sys,json,unittest,tempfile
from pathlib import Path
from unittest.mock import Mock,AsyncMock,patch
from types import SimpleNamespace as NS
sys.path.insert(0,sys.argv[1])
import sound_modes as audio,lanes,device_sessions as dev,graphics_pref as gp,quick,local_tools as lt,ai_launch,machine
from winrt.windows.devices import enumeration as enum, lights, bluetooth as bt
from winrt.windows.devices.bluetooth import genericattributeprofile as gatt

class Devices(unittest.TestCase):
    def tearDown(self):
        asyncio.run(dev.cleanup())

    def test_lamp(self):
        token=quick.token("keyboard")
        lamp=Mock(is_connected=True,is_available=True)
        with patch.object(enum,"DeviceInformation",Mock(find_all_async=AsyncMock(return_value=[NS(id="keyboard",name="Lamp")]))),patch.object(lights,"LampArray",Mock(from_id_async=AsyncMock(return_value=lamp))):
            with self.assertRaises(ValueError):
                asyncio.run(dev.lighting("unknown","#000000"))
            rows=asyncio.run(dev.lighting(token,"#0040ff"))
            self.assertTrue(rows[0]["held"])
            self.assertEqual(lamp.set_color.call_args[0][0].b,255)
            asyncio.run(dev.lighting(token,None))
            self.assertFalse(lamp.is_enabled)
            lamp.is_available=False
            with self.assertRaises(RuntimeError):
                asyncio.run(dev.lighting(token,"#112233"))
            self.assertFalse(dev._lights)

    def test_reconnect(self):
        s=Mock(can_maintain_connection=True)
        token=quick.token("mouse")
        d=NS(id="mouse",pairing=NS(is_paired=True))
        with patch.object(enum,"DeviceInformation",Mock(find_all_async=AsyncMock(return_value=[d]))),patch.object(bt,"BluetoothLEDevice",Mock()),patch.object(bt,"BluetoothDeviceId",Mock()),patch.object(gatt,"GattSession",Mock(from_device_id_async=AsyncMock(return_value=s))):
            self.assertTrue(asyncio.run(dev.reconnect(token,True)))
            self.assertTrue(dev.active(token))
            self.assertTrue(s.maintain_connection)
            self.assertFalse(asyncio.run(dev.reconnect(token,False)))
            self.assertFalse(s.maintain_connection)
            s.close.assert_called_once()
            s.can_maintain_connection=False
            with self.assertRaises(RuntimeError):
                asyncio.run(dev.reconnect(token,True))
            self.assertFalse(dev.active(token))
            d.pairing.is_paired=False
            with self.assertRaises(ValueError):
                asyncio.run(dev.reconnect(token,True))

    def test_preferences(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"game.exe"
            p.touch()
            state=["Other=1;GpuPreference=1;"]
            with patch.object(gp,"read",side_effect=lambda _:state[0]),patch.object(gp,"write",side_effect=lambda _,v:state.__setitem__(0,v)):
                self.assertTrue(gp.preference(str(p),2)["undo"])
                self.assertEqual(state[0],"Other=1;GpuPreference=2;")
                self.assertEqual(gp.preference(str(p),undo=True)["choice"],1)
                gp.preference(str(p),0)
                self.assertEqual(state[0],"Other=1;")
                state[0]="Other=2;"
                with self.assertRaises(ValueError):
                    gp.preference(str(p),undo=True)
                with self.assertRaises(ValueError):
                    gp.preference(str(p),9)

    def test_new_audio(self):
        v=Mock()
        v.GetMasterVolume.return_value=.72
        def change(level,_): v.GetMasterVolume.return_value=level
        v.SetMasterVolume.side_effect=change
        audio.store.put("app_levels",{"Code":{"player.exe":15}})
        seen=set()
        with patch.object(audio,"sessions",return_value=[("later","player.exe",v)]):
            audio.mix(None,"Code",seen)
            self.assertEqual(v.GetMasterVolume(),.15)
            change(.48,None)
            audio.mix(None,"Code",seen)
            audio.restore(None)
            self.assertEqual(v.GetMasterVolume(),.48)

    def test_ollama(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,OLLAMA_MODELS=d):
            f=Path(d)/"manifests/registry.ollama.ai/library/demo/latest"
            f.parent.mkdir(parents=True)
            f.write_text(json.dumps({"layers":[{"size":1024},{"size":512}]}))
            self.assertEqual(ai_launch.ollama_bytes("demo"),1536)
            self.assertEqual(ai_launch.ollama_bytes("../demo"),0)
            self.assertEqual(ai_launch.ollama_bytes("demo:missing"),0)

    def test_protect(self):
        for n in ["vgk","Vanguard","EasyAntiCheat_EOS","easy-anti-cheat","FACEIT","BEService","BattlEye","EAantiCheat","EAC_launcher"]:
            self.assertTrue(lanes.protected(NS(pid=-1,name=lambda:n+".exe")),n)

    def test_failover(self):
        import failover
        bad=dict(state="Unreachable",type=71,total=15,cost=5,idx=1,uid="a",gw="192.168.1.1",alias="Wi-Fi")
        good=dict(state="Reachable",type=6,total=30,cost=10,idx=2,uid="b",gw=bad["gw"],alias="Ethernet")
        self.assertEqual(failover.plan([good,bad])["metric"],35)
        for alt in [dict(gw="10.0.0.1"),dict(state="Stale"),dict(type=71),dict(total=10),dict(total=66000)]:
            self.assertIsNone(failover.plan([bad,{**good,**alt}]))
        self.assertIsNone(failover.plan([bad,good,good]))
        with patch.object(failover,"inspect",return_value=failover.plan([good,bad])),patch.object(failover.system_tools,"ps") as ps:
            failover.elevated(lambda *a,**k:False)
            ps.assert_not_called()

    def test_makers(self):
        for vendor,brand in [("ASUSTeK COMPUTER INC.","ASUS"),("LENOVO","Lenovo"),("Micro-Star International","MSI"),("Hewlett-Packard","HP"),("Dell Inc.","Dell"),("Acer","Acer"),("Razer","Razer"),("Alienware","Alienware"),("Framework","Framework"),("Microsoft Corporation","Microsoft")]:
            self.assertEqual(machine.maker_name(vendor),brand)
            self.assertEqual(machine.model_name(brand,"System Product Name","Real Model",""),"Real Model")

    def test_telemetry(self):
        with patch.object(lt.syswin,"ps",return_value=[dict(number=0,temp=43,health="Healthy"),dict(number=1,temp=0,health="Warning")]):
            result=lt.storage_sensors()
            self.assertEqual(result["Disk 1 health"],"Warning")
            self.assertNotIn("Disk 1 temperature",result)

unittest.main(argv=sys.argv[:1])

