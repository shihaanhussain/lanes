"""Exercise real policy logic with a simulated power plan. Never change the host."""
import copy,sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,sys.argv[1])
import power_policy as p, lanes, tweaks,store
PLAN="381b4222-f694-41f0-9685-ff5bb260df2e"

class Power(unittest.TestCase):
    def setUp(self):
        self.state=dict(ac_cpu=100,dc_cpu=90,ac_minimum=5,dc_minimum=5,
                        ac_screen=300,dc_screen=180,ac_sleep=900,dc_sleep=600)
        self.initial=self.state.copy()
        self.journal=[]
        self.record={}
        self.change=0
        self.get=self.mock(tweaks,"power_get",return_value=(PLAN,"Demo plan"))
        self.apply_plan=self.mock(tweaks,"power_set",return_value=True)
        self.mock(p.pc_platform,"chassis",return_value=("Notebook",True))
        self.bat=self.mock(p.battery,"live",return_value=dict(pct=66,plugged=True))
        self.mock(p,"read",side_effect=lambda plan,k:self.state.get(k))
        self.write=self.mock(p,"write",side_effect=self.setvalue)

    def mock(self,obj,name,**kwargs):
        m=patch.object(obj,name,**kwargs)
        self.addCleanup(m.stop)
        return m.start()

    def setvalue(self,plan,k,v):
        self.assertEqual(plan,PLAN)
        self.assertIn(k,self.journal[-1]["power_policy"]["changes"])
        self.change+=1
        self.state[k]=v
        return True

    def keep(self):
        self.journal.append(copy.deepcopy(self.record))

    def test_round_trip(self):
        tweaks.apply({"power_policy":{"ac_cpu":82,"dc_cpu":60,"dc_screen":2,"ac_sleep":0}},self.record,self.keep)
        self.assertEqual([len(r["power_policy"]["changes"]) for r in self.journal],[1,2,3,4,4])
        self.assertEqual(self.state["dc_screen"],120)
        self.assertEqual(self.state["ac_sleep"],0)
        self.assertEqual(self.state["ac_cpu"],82)
        self.assertEqual(tweaks.undo(self.record),[])
        self.assertEqual(self.initial,self.state)
        self.assertEqual(self.apply_plan.call_count,2)

    def test_manual_changes(self):
        p.apply(dict(ac_cpu=60,dc_cpu=80),self.record,self.keep)
        self.state["ac_cpu"]=42
        self.get.return_value=("38aa4222-f694-41f0-9685-ff5bb260df2e","Other")
        self.assertTrue(p.restore(self.record["power_policy"]))
        self.assertEqual(self.state["ac_cpu"],42)
        self.assertEqual(self.state["dc_cpu"],90)
        self.apply_plan.assert_called_once()

    def test_partial_failure(self):
        def write(plan,k,v):
            if k=="dc_screen":return False
            return self.setvalue(plan,k,v)
        self.write.side_effect=write
        with self.assertRaises(RuntimeError):
            p.apply(dict(ac_cpu=55,dc_screen=2),self.record,self.keep)
        self.assertEqual(self.state,self.initial)
        self.assertNotIn("power_policy",self.record)

    def test_no_plan(self):
        self.get.return_value=(None,None)
        with self.assertRaises(ValueError):p.apply(dict(ac_cpu=50),self.record,self.keep)
        self.write.assert_not_called()

    def test_restore_read_failure(self):
        p.apply(dict(ac_cpu=60,dc_cpu=80),self.record,self.keep)
        with patch.object(p,"read",side_effect=[OSError("unavailable"),80]):
            self.assertFalse(p.mode_restore(self.record["power_policy"]))
        self.assertEqual(self.state["dc_cpu"],90)

    def test_retry_activation(self):
        p.apply(dict(ac_cpu=60),self.record,self.keep)
        self.apply_plan.side_effect=[False,True]
        pending={}
        self.assertTrue(tweaks.undo(self.record,pending))
        self.assertEqual(tweaks.undo(pending),[])
        self.assertEqual(self.apply_plan.call_count,3)

    def test_desktop_no_dc_changes(self):
        self.bat.return_value=None
        p.apply(dict(dc_cpu=20,ac_cpu=95),self.record,self.keep)
        self.assertEqual(self.state["dc_cpu"],90)
        self.assertEqual(self.state["ac_cpu"],95)

    def test_thermal(self):
        self.state.update(ac_boost=2,dc_boost=3,ac_cooling=1,dc_cooling=0,ac_epp=45,dc_epp=50)
        original=self.state.copy()
        settings=dict(ac_boost=0,dc_boost=1,ac_cooling=0,dc_cooling=1,ac_epp=80,dc_epp=20)
        p.apply(settings,self.record,self.keep)
        for k,v in settings.items():self.assertEqual(self.state[k],v)
        self.state["dc_epp"]=33
        self.assertTrue(p.restore(self.record["power_policy"]))
        self.assertEqual(self.state,dict(original,dc_epp=33))
        for obj in [dict(ac_boost=7),dict(dc_cooling=2),dict(ac_epp=101),dict(dc_boost=True)]:
            with self.assertRaises(ValueError):p.checked(obj)

    def test_constraints(self):
        for values in [dict(ac_cpu=0),dict(dc_cpu=True),dict(ac_sleep=-1),dict(ac_sleep=4,ac_screen=5),
                       dict(dc_screen=1441),dict(unsupported=3),dict(ac_screen=2.5)]:
            with self.assertRaises(ValueError):p.checked(values)
        self.state["dc_minimum"]=70
        with self.assertRaises(ValueError):p.apply(dict(dc_cpu=50),self.record,self.keep)
        self.write.assert_not_called()

    def test_saved_profile(self):
        with self.assertRaises(ValueError):p.save("Baseline",dict(ac_cpu=60))
        p.save("Focus",dict(ac_cpu=60))
        self.assertEqual(lanes.profiles()["Focus"]["power_policy"]["ac_cpu"],60)
        p.save("Focus",{})
        self.assertNotIn("power_policy",lanes.profiles()["Focus"])

    def test_alert(self):
        r=p.Reminder()
        b=dict(plugged=True,pct=88)
        self.assertFalse(r.check(80,b,True))
        self.assertTrue(r.check(80,b,False))
        self.assertFalse(r.check(80,b,False))
        r.check(80,dict(plugged=False,pct=80),False)
        self.assertTrue(r.check(80,b,False))
        with self.assertRaises(ValueError):p.set_alert(145)

    def test_plug(self):
        s=p.PlugSwitch()
        self.assertIsNone(s.observe(True,False,True,None))
        s.observe(True,True,True,None)
        self.assertEqual(s.observe(True,False,True,None),"start")
        self.assertEqual(s.observe(True,True,True,"Battery Saver"),"stop")
        self.assertIsNone(s.observe(True,False,True,"Gaming"))
        self.assertIsNone(s.observe(True,True,True,"Gaming"))
        self.assertIsNone(s.observe(True,False,False,None))
        s.observe(True,True,True,None)
        self.assertEqual(s.observe(True,False,True,None),"start")
        self.assertIsNone(s.observe(True,True,True,"Code"))

    def test_sensor_limits(self):
        import system_tools
        row=dict(Charging=True,Discharging=False,PowerOnline=True,ChargeRate=41000,Voltage=0xffffffff,RemainingCapacity=17400)
        with patch.object(system_tools,"ps",return_value=[row]):
            result=p.battery_details()[0]
            self.assertEqual(result["watts"],41)
            self.assertIsNone(result["volts"])
            self.assertEqual(result["remaining"],17.4)

unittest.main(argv=sys.argv[:1])
