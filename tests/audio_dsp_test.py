"""Synthetic Equalizer APO & system-wide DSP tests for 1.43 audio processing."""
import sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
import audio_dsp as dsp, store


class AudioDSPTest(unittest.TestCase):
    def test_backup_bytes(self):
        with tempfile.TemporaryDirectory() as d, patch.object(dsp,"apo_config_dir",return_value=Path(d)):
            cfg = Path(d)/"config.txt"
            data = b"# caf\xe9\r\nPreamp: -2 dB\r\n"
            cfg.write_bytes(data)
            dsp.attach_include()
            self.assertEqual(Path(store.get("apo_config_backup")).read_bytes(), data)
            self.assertTrue(cfg.read_bytes().startswith(data))

    def test_two_backups(self):
        with tempfile.TemporaryDirectory() as d, patch.object(dsp,"apo_config_dir",return_value=Path(d)), patch("time.time",return_value=100):
            (Path(d)/"config.txt").write_bytes(b"# settings\n")
            dsp.attach_include()
            first = Path(store.get("apo_config_backup"))
            dsp.attach_include("capture")
            self.assertEqual(first.read_bytes(), b"# settings\n")

    def setUp(self):
        for k in ("dsp_spatial", "dsp_mic_mode", "apo_config_backup"):
            store.delete(k)

    def test_status_without_apo(self):
        with patch.object(dsp, "apo_config_dir", return_value=None):
            st = dsp.status()
            self.assertFalse(st["apo_installed"])
            self.assertFalse(st["playback_attached"])
            with self.assertRaises(ValueError):
                dsp.attach_include("playback", True)

    def test_attach_detach_and_backup(self):
        with tempfile.TemporaryDirectory() as d:
            cfg_dir = Path(d)
            cfg = cfg_dir / "config.txt"
            cfg.write_text("Preamp: -2 dB\n", encoding="utf-8")
            with patch.object(dsp, "apo_config_dir", return_value=cfg_dir):
                st = dsp.attach_include("playback", True)
                self.assertTrue(st["apo_installed"] and st["playback_attached"])
                self.assertIn(dsp.PLAYBACK_INCLUDE, cfg.read_text(encoding="utf-8"))
                self.assertTrue(Path(store.get("apo_config_backup")).is_file())
                # Idempotent attach
                dsp.attach_include("playback", True)
                self.assertEqual(cfg.read_text(encoding="utf-8").count(dsp.PLAYBACK_INCLUDE), 1)
                # Attach capture
                st2 = dsp.attach_include("capture", True)
                self.assertTrue(st2["capture_attached"])
                # Detach playback keeps user's Preamp line intact
                st3 = dsp.attach_include("playback", False)
                self.assertFalse(st3["playback_attached"])
                self.assertIn("Preamp: -2 dB", cfg.read_text(encoding="utf-8"))

    def test_playback_eq_and_spatial_generation(self):
        gains = [2, 1, 0, 0, -1, 0, 1, 2, 1, 0]
        with tempfile.TemporaryDirectory() as d:
            cfg_dir = Path(d)
            (cfg_dir / "config.txt").write_text("", encoding="utf-8")
            with patch.object(dsp, "apo_config_dir", return_value=cfg_dir):
                res = dsp.apply_playback_dsp(gains, mix="stereo", spatial="studio")
                txt = Path(res["path"]).read_text(encoding="utf-8")
                self.assertIn("GraphicEQ:", txt)
                self.assertIn("0.78*L+0.22*R", txt)
                res_wide = dsp.apply_playback_dsp(gains, mix="stereo", spatial="wide")
                self.assertIn("Preamp: -1.5 dB", Path(res_wide["path"]).read_text(encoding="utf-8"))
                with self.assertRaises(ValueError):
                    dsp.apply_playback_dsp(gains, spatial="bogus")

    def test_default_survives_mode_and_respects_edits(self):
        import mode_eq, lanes
        with tempfile.TemporaryDirectory() as d, patch.object(dsp,"apo_config_dir",return_value=Path(d)), patch.object(lanes,"ON_MODE",[None]):
            (Path(d)/"config.txt").touch()
            file=Path(d)/"Lanes-playback.txt"
            store.delete(mode_eq.KEY)
            dsp.apply_playback_dsp([1]*10,spatial="studio")
            original=file.read_bytes()
            mode_eq.configure("Focus","save",[3]*10)
            self.assertEqual(file.read_bytes(),original)
            lanes.ON_MODE[0]="Focus"
            mode_eq.switch(None,"Focus")
            focus=file.read_bytes()
            self.assertNotEqual(focus,original)
            self.assertEqual(dsp.apply_playback_dsp([2]*10,spatial="wide")["override"],"Focus")
            self.assertEqual(file.read_bytes(),focus)
            lanes.ON_MODE[0]=None
            mode_eq.switch("Focus",None)
            self.assertEqual(file.read_bytes(),dsp.build_playback_dsp([2]*10,spatial="wide").encode())
            file.write_bytes(b"manual edit")
            with self.assertRaises(ValueError):
                dsp.apply_playback_dsp([0]*10)
            self.assertEqual(file.read_bytes(),b"manual edit")
            store.delete(mode_eq.KEY)

    def test_protected_apo_and_mic_detach(self):
        # Exercise the actual write script against a disposable config, without UAC.
        import base64, subprocess, mode_eq
        src = Path(__file__).resolve().parents[1]
        self.assertIn('id="dsp-detach-cap"', (src/"web/index.html").read_text(encoding="utf8"))
        self.assertIn('on("dsp-detach-cap", () => toggleDSPInclude("capture", false))',
                      (src/"web/controls_v2.js").read_text(encoding="utf8"))
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d)/"EqualizerAPO"/"config"
            cfg.mkdir(parents=True)
            file = cfg/"config.txt"
            old = b"# local-only comment \xe9\r\n"
            file.write_bytes(old)
            calls = []
            def consent(script):
                calls.append(script)
                self.assertNotIn("local-only", script)
                original = "([Environment]::GetFolderPath('ProgramFiles'))"
                self.assertIn(original, script)
                scratch = "'" + d.replace("'", "''") + "'"
                script = script.replace(original, scratch)
                encoded = base64.b64encode(script.encode("utf-16-le")).decode()
                result = subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-EncodedCommand",encoded],
                                        capture_output=True,timeout=20,creationflags=0x08000000)
                self.assertEqual(result.returncode, 0, result.stderr[:700])
                return True
            store.delete(mode_eq.KEY)
            with patch.object(dsp,"apo_config_dir",return_value=cfg), \
                 patch.object(dsp.tweaks,"_program_files",return_value=Path(d)), \
                 patch.object(dsp.tweaks,"_elevated",side_effect=consent), \
                 patch.object(dsp.tempfile,"NamedTemporaryFile",side_effect=PermissionError):
                self.assertTrue(dsp.attach_include("capture")["capture_attached"])
                self.assertFalse(dsp.attach_include("capture",False)["capture_attached"])
                self.assertEqual(file.read_bytes(),old)
                dsp.apply_playback_dsp([1]*10)
                dsp.apply_capture_dsp("voice",3)
                self.assertEqual(len(calls),4)
                with patch.object(dsp.tweaks,"_elevated",return_value=False):
                    with self.assertRaises(PermissionError):
                        dsp.attach_include("playback")
                    self.assertEqual(file.read_bytes(),old)
                with self.assertRaises(PermissionError):
                    dsp._admin_write(Path(d)/"config.txt",old,b"other")
                self.assertEqual(len(calls),4)
            store.delete(mode_eq.KEY)

    def test_protected_playback_recovery_and_mode_refusal(self):
        import mode_eq, lanes
        store.delete(mode_eq.KEY)
        with tempfile.TemporaryDirectory() as d, patch.object(dsp,"apo_config_dir",return_value=Path(d)), patch.object(lanes,"ON_MODE",[None]):
            (Path(d)/"config.txt").touch()
            file = Path(d)/"Lanes-playback.txt"
            dsp.apply_playback_dsp([1]*10)
            initial = file.read_text()
            def interrupted(path, before, data):
                path.write_bytes(data)
                raise InterruptedError("stopped after privileged write")
            with patch.object(dsp.tempfile, "NamedTemporaryFile", side_effect=PermissionError), patch.object(dsp,"_admin_write",side_effect=interrupted) as elevated:
                with self.assertRaises(InterruptedError):
                    dsp.apply_playback_dsp([2]*10)
                owned = store.get(mode_eq.KEY)["owned"]
                self.assertEqual(owned, [file.read_text(), initial])
                dsp.apply_playback_dsp([2]*10)
                for active in (None, "Focus"):
                    lanes.ON_MODE[0] = active
                    with self.assertRaisesRegex(ValueError, "Automatic mode EQ"):
                        mode_eq.configure("Focus","save",[3]*10)
                elevated.assert_called_once()
                self.assertEqual(store.get(mode_eq.KEY)["profiles"], {})
            store.delete(mode_eq.KEY)

    def test_capture_mic_dsp(self):
        with tempfile.TemporaryDirectory() as d:
            cfg_dir = Path(d)
            (cfg_dir / "config.txt").write_text("", encoding="utf-8")
            with patch.object(dsp, "apo_config_dir", return_value=cfg_dir):
                res = dsp.apply_capture_dsp("voice", preamp_db=3)
                txt = Path(res["path"]).read_text(encoding="utf-8")
                self.assertIn("HPQ Fc 100 Hz", txt)
                self.assertIn("Preamp: +3.0 dB", txt)
                off = dsp.apply_capture_dsp("off", preamp_db=0)
                self.assertIn("inactive", Path(off["path"]).read_text(encoding="utf-8"))
                with self.assertRaises(ValueError):
                    dsp.apply_capture_dsp("voice", preamp_db=25)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
