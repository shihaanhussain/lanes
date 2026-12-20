import os,sys,unittest,tempfile
from pathlib import Path
from unittest.mock import patch,Mock
sys.path.insert(0,sys.argv[1])
import local_tools as t, sound_modes as audio, installed

class Local(unittest.TestCase):
    def test_fan_reporting(self):
        nv=Mock()
        def count(dev,p):
            p._obj.value=3
            return 0
        def rpm(dev,p):
            self.assertEqual(p._obj.version,(1<<24)+12)
            p._obj.speed=[0,1234,9999][p._obj.fan]
            return 1 if p._obj.fan==2 else 0
        nv.nvmlDeviceGetNumFans.side_effect=count
        nv.nvmlDeviceGetFanSpeedRPM.side_effect=rpm
        self.assertEqual(t.nv_fans(nv,1),{"GPU fan 1":"0 RPM","GPU fan 2":"1234 RPM"})

    def test_local_privacy(self):
        now=1700000000
        ft=(now+11644473600)*10000000
        row=t.access_row("C:#Users#Example#Recorder.exe",ft,0,now)
        self.assertEqual(row["app"],"Recorder.exe")
        self.assertFalse(row["ended"])
        self.assertIsNone(t.access_row("App",ft,ft,now+8*86400))
        self.assertIsNone(t.access_row("App",ft,ft,now-1))

    def test_server(self):
        self.assertEqual(t.remember("region","GAME.test")["region"],"game.test")
        with self.assertRaises(ValueError):
            t.remember("region","bad;command")
        self.assertNotIn("region", t.remember("region","",True))

    def test_drivers(self):
        uid="00000000-1212-1212-1212-121212121212"
        self.assertEqual(t.driver_request(uid,4)["LANES_WU_REV"],"4")
        for key,rev in [(uid,True),(uid+"!",1),(uid,-1),(uid,"4")]:
            with self.assertRaises(ValueError):
                t.driver_request(key,rev)

    def test_alerts(self):
        with patch.object(t.psutil,"disk_partitions",return_value=[]),patch.object(t.psutil,"sensors_battery",return_value=Mock(percent=5,power_plugged=False)),patch.object(t.psutil,"virtual_memory",return_value=Mock(percent=98)):
            self.assertEqual(len(t.device_alerts()),2)
        self.assertEqual(t.model_ram(2**30,7),7)
        self.assertGreater(t.model_ram(8*2**30),8)

    def test_protection(self):
        for name in ["Riot Vanguard","FACEIT","Easy Anti-Cheat","BattlEye","EAC"]:
            self.assertTrue(installed.is_riot(name,""),name)
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,LOCALAPPDATA=d):
            exe=Path(d)/"example.exe"
            data={"name":"example","exe":f'"{exe}" /test'}
            self.assertTrue(t.missing_target(data))
            self.assertFalse(t.missing_target(dict(data,name="Vanguard")))
            exe.touch()
            self.assertFalse(t.missing_target(data))

    def test_mix(self):
        v=Mock()
        v.GetMasterVolume.return_value=.42
        def change(level,_): v.GetMasterVolume.return_value=level
        v.SetMasterVolume.side_effect=change
        t.store.put("app_levels",{"test":{"player.exe":12}})
        with patch.object(audio,"sessions",return_value=[("1","player.exe",v)]):
            audio.mix(None,"test")
            self.assertEqual(v.GetMasterVolume(),.12)
            audio.restore(None)
            self.assertEqual(v.GetMasterVolume(),.42)
            audio.mix(None,"test")
            change(.32,None)
            audio.restore(None)
            self.assertEqual(v.GetMasterVolume(),.32)

unittest.main(argv=sys.argv[:1])
