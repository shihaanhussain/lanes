"""Preset migration, custom modes, battery restore and queue behavior, with no device writes."""
from pathlib import Path
from unittest.mock import patch
import os, sys, tempfile, runpy, unittest
src=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(src))
scratch=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["LANES_HOME"]=scratch.name
os.environ["LANES_DB"]=str(Path(scratch.name)/"modes.db")
import lanes, tweaks, store, quick
api=runpy.run_path(str(src/"lanes_app.pyw"))["API"]


class Tests(unittest.TestCase):
    def test_presets(self):
        old={k:dict(v) for k,v in list(lanes.DEFAULT_PROFILES.items())[:10]}
        old["Music"]["desc"]="Retain this setting"
        old["Meetings"]={"desc":"My own calls"}
        store.delete("added_modes_122")
        lanes.save(lanes.PROFILES,old)
        migrated=lanes.profiles()
        self.assertEqual(len(migrated),15)
        self.assertEqual(migrated["Music"]["desc"],"Retain this setting")
        self.assertEqual(migrated["Meetings"]["desc"],"My own calls")
        self.assertEqual(migrated,lanes.profiles())

    def test_custom(self):
        self.assertIsNone(api.create_mode("Research",True,True,False,True))
        self.assertTrue(lanes.profiles()["Research"]["pause_heavy_jobs"])
        self.assertTrue(api.create_mode("research",True,False,False,False))
        self.assertTrue(api.remove_mode("Code"))
        with patch.object(lanes,"ACTIVE","Research"):
            self.assertTrue(api.remove_mode("Research"))
        self.assertIsNone(api.remove_mode("Research"))
        self.assertNotIn("Research",lanes.profiles())

    def test_energy(self):
        state=[30]
        rec={}
        def update(plan,n):
            state[0]=n
            return True
        with patch.object(tweaks,"power_get",return_value=("plan","Balanced")), patch('pc_platform.chassis',return_value=('Notebook',True)),patch.object(quick.battery,"live",return_value={"pct":80}),patch.object(quick,"dc_value",side_effect=lambda p:state[0]),patch.object(quick,"change_threshold",side_effect=update):
            tweaks.apply(lanes.DEFAULT_PROFILES["Battery Saver"],rec)
            self.assertEqual(state[0],100)
            self.assertEqual(tweaks.undo(rec),[])
            self.assertEqual(state[0],30)
            state[0]=20
            tweaks.undo(rec)
            self.assertEqual(state[0],20)

    def test_queue(self):
        self.assertFalse(lanes.DEFAULT_PROFILES["Local AI"]["pause_heavy_jobs"])
        self.assertTrue(lanes.DEFAULT_PROFILES["Meetings"]["pause_heavy_jobs"])


if __name__=="__main__":
    unittest.main(argv=sys.argv[:1])
