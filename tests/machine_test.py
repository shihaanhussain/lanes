"""Run with python tests/machine_test.py [source]. All facts are synthetic."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, sys.argv[1] if len(sys.argv)>1 else str(Path(__file__).resolve().parents[1]))
import machine as m

class Inventory(unittest.TestCase):
    def test_catalogue(self):
        apps = m.catalogue()
        self.assertEqual(len({a["id"] for a in apps}), len(apps))
        for a in apps:
            self.assertTrue(a["name"] and a["kind"] and a["maker"])
            self.assertFalse(set(a["covers"]) - m.FEATURES.keys())
            for ready in (dict.fromkeys(m.FEATURES, True), {}):
                if m.verdict(a, ready)[0] == "replaced":
                    self.assertTrue(ready and a["covers"] and not a["missing"] and a["role"]=="replace")

    def test_model(self):
        self.assertEqual(m.model_name("Lenovo","83G0","Legion 9 16IRX9","83G0"),"Legion 9 16IRX9")

    def test_devices(self):
        rows = [(0x046D,1,"","Receiver",1,i) for i in (2,6)]
        rows += [(0x31E3,2,"","60HE+",1,6),(0x17EF,3,"","Built-in",1,6),(0x046D,4,"","Gaming Headset",12,1)]
        devices=m.group_devices(rows,"PRO X3")
        self.assertEqual([d["kind"] for d in devices], ["mouse","keyboard","headset"])
        self.assertIn("PRO X3",devices[0]["name"])

    def test_status(self):
        facts={"procs":{"vibrancegui.exe":{"n":2,"mb":42,"paths":set()}},
               "startup":[dict(id="1",name="vibranceGUI",on=True)],
               "installed":[dict(id="2",name="Logitech G HUB",uninstall="demo")]}
        self.assertEqual({r["verdict"] for r in m.assess(facts,{})},{"turn_on","keep"})
        rows=m.assess(facts,dict(vibrance=True,mouse_dpi=True))
        self.assertEqual([r["verdict"] for r in rows],["replaced","partly"])
        self.assertEqual(m.summary(rows),dict(found=2,replaced=1,mb=42,replaced_mb=42,starting=1))

    def test_exclusions(self):
        names=["Riot Vanguard","NVIDIA Graphics Driver","Raw Accel Driver","Killer Network Drivers",
               "vibranceGUI FACEIT","vibranceGUI EasyAntiCheat","vibranceGUI BattlEye"]
        facts={"installed":[dict(name=n,id=n,uninstall="demo") for n in names],
               "startup":[dict(id=n,name=n) for n in names]+[dict(id="x",name="vibranceGUI",locked=True)]}
        self.assertEqual(m.assess(facts,{}),[])

    def test_own_mouse_any_maker(self):
        row=lambda maker,kind,name:[{"kind":kind,"maker":maker,"name":name}]
        self.assertTrue(m.own_mouse("G Pro",[])["reads"])
        razer=m.own_mouse("",row("Razer","mouse","Viper"))
        self.assertEqual((razer["maker"],razer["app"],razer["reads"]),("Razer","Razer Synapse",False))
        self.assertEqual(m.own_mouse("",row("Keychron","receiver","Link"))["app"],"")
        self.assertEqual(m.own_mouse("",row("Sony","headset","x"))["maker"],"")

if __name__=="__main__":
    unittest.main(argv=sys.argv[:1])
