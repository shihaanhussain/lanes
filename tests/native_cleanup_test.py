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
        with patch.object(nt, "_theme_values", return_value=[0, 0]), patch.object(nt, "_read_theme", side_effect=lambda: state["theme"]), \
                patch.object(nt, "_write_theme", side_effect=lambda t, v=None: state.update(theme=t)):
            self.assertEqual(nt.windows_theme()["current"], "dark")
            res = nt.windows_theme("light")
            self.assertEqual(res["current"], "light")
            self.assertTrue(res["undo"])
            nt.windows_theme("light")
            back = nt.windows_theme(undo=True)
            self.assertEqual(back["current"], "dark")
            self.assertFalse(back["undo"])

    def test_theme_undo_keeps_a_mix(self):
        now = [[1, 0]]  # light apps on a dark Windows
        with patch.object(nt, "_theme_values", side_effect=lambda: list(now[0])), \
                patch.object(nt, "_write_theme", side_effect=lambda t, v=None: now.__setitem__(0, v or [int(t == "light")] * 2)):
            nt.windows_theme("light")
            self.assertEqual(now[0], [1, 1])
            nt.windows_theme(undo=True)
            self.assertEqual(now[0], [1, 0])

    def test_refresh_undo_is_for_the_same_screen(self):
        disp = {"width": 1920, "height": 1080, "current": 60, "rates": [60, 144]}
        with patch.object(nt.RATE, "wait", None), patch.object(nt, "_display_query", side_effect=lambda: dict(disp)), \
                patch.object(nt, "_display_set_hz", side_effect=lambda hz, save=True: disp.update(current=hz)):
            nt.refresh_rate(144)
            disp.update(width=2560, height=1600, rates=[60, 144, 240])  # undocked: another screen
            self.assertFalse(nt.refresh_rate()["undo"])
            with self.assertRaises(ValueError):
                nt.refresh_rate(undo=True)
            self.assertEqual(disp["current"], 144)

    def test_hand_edits_and_unusual_names(self):
        import cli, store
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "p.json"
            for data in ('{"a": "Zoë 林"}'.encode("utf-8"), '{"a": "Zoë 林"}'.encode("utf-8-sig")):
                f.write_bytes(data)
                self.assertEqual(store.text_of(f), '{"a": "Zoë 林"}')
        with patch.dict(os.environ, USERPROFILE="C:\\Users\\林"):
            self.assertEqual(cli.cmd_path("C:\\Users\\林\\100%\\x.py"), "%USERPROFILE%\\100%%\\x.py")
            self.assertEqual(cli.cmd_path("C:\\Lanes\\x.py"), "C:\\Lanes\\x.py")

    def test_names_that_lead_home(self):
        import fetch
        at = lambda *ips: patch.object(fetch.socket, "getaddrinfo", return_value=[(0, 0, 0, "", (ip, 0)) for ip in ips])
        for ips, ok in ((["93.184.215.14"], True), (["127.0.0.1"], False), (["93.184.215.14", "192.168.1.1"], False), (["::1"], False), ([], False)):
            with at(*ips):
                self.assertEqual(fetch.outside("files.example.com"), ok, ips)
        with patch.object(fetch.socket, "getaddrinfo", side_effect=OSError):
            self.assertFalse(fetch.outside("files.example.com"))

    def test_backup_keeps_undo_and_damage_is_kept(self):
        store.put("native_theme_undo", {"before": "dark"})
        store.put("profiles", {"Mine": {}})
        with tempfile.TemporaryDirectory() as d:
            store.backup(Path(d) / "b.db")
            store.put("native_theme_undo", {"before": "light"})
            store.put("tune_undo", [1])
            store.restore(Path(d) / "b.db")
        self.assertEqual(store.get("native_theme_undo"), {"before": "light"})
        self.assertEqual(store.get("tune_undo"), [1])
        store.delete("tune_undo")
        with store._db() as con:
            con.execute("UPDATE settings SET value='{\"Mine\": ' WHERE key='profiles'")
        self.assertIsNone(store.get("profiles"))
        self.assertEqual(store.DB.with_name("damaged-profiles.txt").read_text(encoding="utf-8"), '{"Mine": ')
        store.delete("profiles")

    def test_refresh_rate_and_undo(self):
        disp = {"width": 1920, "height": 1080, "current": 60, "rates": [60, 144, 240]}
        with patch.object(nt.RATE, "wait", None), patch.object(nt, "_display_query", side_effect=lambda: dict(disp)), \
                patch.object(nt, "_display_set_hz", side_effect=lambda hz, save=True: disp.update(current=hz)):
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
            with patch.object(sc.system_tools, "ps", side_effect=[[good], {"ok": True, "size": 512}, [good]]), \
                    patch.object(sc.tweaks, "_elevated", return_value=True) as elevate:
                res = sc.remove_orphan(tok)
                elevate.assert_called_once()
                script = elevate.call_args.args[0]
                self.assertIn("$svc.State -ne 'Stopped'", script)
                self.assertIn("$svc.PathName -cne $row.exe", script)
                self.assertIn("Test-Path -LiteralPath $file", script)
                self.assertEqual(res["removed"], "OldMakerUpdater")
                self.assertTrue(res["backup"].endswith(".reg"))
                self.assertEqual(len(store.get("removed_services", [])), 1)

            with patch.object(sc.system_tools, "ps", side_effect=[[good], {"ok": True, "size": 512}, [good]]), \
                    patch.object(sc.tweaks, "_elevated", return_value=False):
                with self.assertRaises(RuntimeError):
                    sc.remove_orphan(tok)
                self.assertEqual(len(store.get("removed_services", [])), 1)
            # Reject stale/wrong token
            with patch.object(sc.system_tools, "ps", return_value=[good]):
                with self.assertRaises(ValueError):
                    sc.remove_orphan("bad-token")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
