"""Synthetic tests for 1.45 native tray controls and backup-first orphan service cleanup."""
import os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
import native_tray as nt, service_cleanup as sc, store


class NativeAndCleanupTest(unittest.TestCase):
    def setUp(self):
        for k in ("native_power_mode_undo", "native_theme_undo", "native_hz_undo", "removed_services"):
            store.delete(k)

    def test_power_mode_and_undo(self):
        state = {"guid": nt.POWER_OVERLAYS["balanced"]}
        with patch.object(nt, "_get_overlay_guid", side_effect=lambda: state["guid"]), \
                patch.object(nt, "_set_overlay_guid", side_effect=lambda g: state.update(guid=g)):
            self.assertEqual(nt.power_mode()["current"], "balanced")
            res = nt.power_mode("performance")
            self.assertEqual(res["current"], "performance")
            self.assertTrue(res["undo"])
            nt.power_mode("performance")
            back = nt.power_mode(undo=True)
            self.assertEqual(back["current"], "balanced")
            self.assertFalse(back["undo"])
            with self.assertRaises(ValueError):
                nt.power_mode("turbo")

    def test_theme_toggle_and_undo(self):
        state = {"theme": "dark"}
        with patch.object(nt, "_read_theme", side_effect=lambda: state["theme"]), \
                patch.object(nt, "_write_theme", side_effect=lambda t: state.update(theme=t)):
            self.assertEqual(nt.windows_theme()["current"], "dark")
            res = nt.windows_theme("light")
            self.assertEqual(res["current"], "light")
            self.assertTrue(res["undo"])
            nt.windows_theme("light")
            back = nt.windows_theme(undo=True)
            self.assertEqual(back["current"], "dark")
            self.assertFalse(back["undo"])

    def test_refresh_rate_and_undo(self):
        disp = {"width": 1920, "height": 1080, "current": 60, "rates": [60, 144, 240]}
        with patch.object(nt, "_display_query", side_effect=lambda: dict(disp)), \
                patch.object(nt, "_display_set_hz", side_effect=lambda hz: disp.update(current=hz)):
            self.assertEqual(nt.refresh_rate()["current"], 60)
            res = nt.refresh_rate(240)
            self.assertEqual(res["current"], 240)
            self.assertTrue(res["undo"])
            with self.assertRaises(ValueError):
                nt.refresh_rate(120)
            nt.refresh_rate(240)
            back = nt.refresh_rate(undo=True)
            self.assertEqual(back["current"], 60)
            self.assertFalse(back["undo"])

    def test_service_cleanup_safety_and_backup(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, LOCALAPPDATA=d):
            missing_exe = str(Path(d) / "OldMaker" / "ghost.exe")
            (Path(d) / "OldMaker").mkdir()
            good = dict(name="OldMakerUpdater", display="Old Maker Updater", exe=f'"{missing_exe}"', state="Stopped", start="Manual")
            running = dict(good, state="Running")
            vanguard = dict(good, name="vgc", display="Riot Vanguard")
            msft = dict(good, name="WindowsUpdateHelper", display="Microsoft Helper")
            self.assertTrue(sc.eligible(good))
            self.assertFalse(sc.eligible(running))
            self.assertFalse(sc.eligible(vanguard))
            self.assertFalse(sc.eligible(msft))

            tok = sc.token(dict(good, digest=sc.fingerprint(good)))
            with patch.object(sc.system_tools, "ps", side_effect=[[good], {"ok": True, "size": 512}, {"removed": True}]):
                res = sc.remove_orphan(tok)
                self.assertEqual(res["removed"], "OldMakerUpdater")
                self.assertTrue(res["backup"].endswith(".reg"))
                self.assertEqual(len(store.get("removed_services", [])), 1)

            # Reject stale/wrong token
            with patch.object(sc.system_tools, "ps", return_value=[good]):
                with self.assertRaises(ValueError):
                    sc.remove_orphan("bad-token")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
