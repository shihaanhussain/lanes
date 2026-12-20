import sys,unittest,threading
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,sys.argv[1])
import pc_platform as pc,power_policy as power,quick,machine,lanes

class Desktop(unittest.TestCase):
    def test_classes(self):
        for code in [3,4,5,6,7,13,15,16,35,36]:
            self.assertIs(pc.classify([code],2)[1],False)
        for code in [8,9,10,14,30,31,32]:
            self.assertIs(pc.classify([code],1)[1],True)
        self.assertEqual(pc.classify([2],3),("Workstation",False))
        self.assertEqual(pc.classify([],0),("PC",None))

    def test_tower_ups(self):
        with patch.object(pc,"chassis",return_value=("Tower",False)),patch.object(power.battery,"live",return_value={"pct":99}),patch.object(machine,"has_battery",return_value=True),patch.object(power.tweaks,"power_get",return_value=("test","Balanced")),patch.object(power,"read",return_value=100):
            unit=machine.identify()
            self.assertTrue(unit["battery_present"])
            self.assertFalse(unit["laptop"])
            self.assertIsNone(power.portable_battery())
            self.assertIsNone(quick.charge())
            self.assertEqual(set(power.snapshot()["current"]),{"ac_screen","ac_cpu","ac_sleep","ac_cooling","ac_boost","ac_epp"})

    def test_sensors(self):
        data=pc.sensor_rows([dict(SensorType="Fan",Name="Case",Value=1184),
           dict(SensorType="Fan",Name="Case",Value=0),dict(SensorType="Temperature",Name="VRM",Value=45.3),
           dict(SensorType="Voltage",Name="12V",Value=12.01),dict(SensorType="Fan",Name="bad",Value=-1),
           dict(SensorType="Power",Name="nan",Value=float("nan"))])
        self.assertEqual(data,{"Case":"1184 RPM","Case (2)":"0 RPM","VRM":"45.3 °C","12V":"12.01 V"})

    def test_awake(self):
        calls=[]
        def record(flags):
            calls.append((threading.get_ident(),flags))
            return True
        a=pc.Awake(record)
        self.assertEqual(a.update()["seconds"],0)
        self.assertTrue(a.update(15,True)["screen"])
        self.assertFalse(a.update(30,False)["screen"])
        self.assertEqual(a.update(0)["seconds"],0)
        self.assertEqual([v for _,v in calls],[0x80000003,0x80000000,0x80000001,0x80000000])
        self.assertEqual(calls[0][0],calls[1][0])
        self.assertEqual(calls[2][0],calls[3][0])
        with self.assertRaises(ValueError):a.update(-1)
        with self.assertRaises(RuntimeError):pc.Awake(lambda v:False).update(15)
unittest.main(argv=sys.argv[:1])
