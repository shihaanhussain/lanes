"""Advisor checks with synthetic profiles and stub Windows providers."""

from pathlib import Path
import sys
import runpy
from threading import Event
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[1]))

import replace220 as advisor
import store


class AdvisorTests(unittest.TestCase):
    def setUp(self):
        scratch = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.multiple(store, DB=Path(scratch) / "synthetic.db", _ready=False))
        self.desktop = self.enterContext(patch.object(advisor.installed, "read_replacement_inventory",
                                                      return_value=([], False)))
        self.packages = self.enterContext(patch.object(advisor.storeapps, "read_replacement_inventory",
                                                       return_value=([], False)))
        self.provider = self.enterContext(patch.object(advisor, "device_events220", None))
        self.guard = self.enterContext(patch.object(advisor.mouse_guard, "blocked", return_value=False))

    def list_app(self, product, **extra):
        _, names, publishers = advisor.PRODUCTS[product]
        self.desktop.return_value = ([dict(name=names[0], publisher=publishers[0], **extra)], False)

    def test_explicit_enable_and_validated_inputs(self):
        with patch.dict(advisor.PROBES, lghub=Mock()) as probes:
            self.assertFalse(advisor.state()["enabled"])
            self.assertIn("Enable", advisor.check("lghub")["error"])
            self.assertIn("Enable", advisor.checkpoint("lghub", "backup", True)["error"])
            probes["lghub"].assert_not_called()
            self.desktop.assert_not_called()
        for bad in (None, [], "__proto__", "x" * 5000):
            with self.assertRaises(ValueError):
                advisor.check(bad)
        with self.assertRaises(ValueError):
            advisor.enable(1)
        with self.assertRaises(ValueError):
            advisor.checkpoint("rawaccel", [], True)
        with self.assertRaises(ValueError):
            advisor.checkpoint("rawaccel", "backup", "true")

    def test_mouse_requires_responses_and_honors_guard(self):
        self.list_app("lghub")
        advisor.enable(True)
        mouse = Mock()
        mouse.get_dpi.return_value = (800, 800)
        with patch.object(advisor.mousedpi, "_mouse", return_value=mouse) as reader, \
                patch.object(advisor.polling, "query", side_effect=OSError("private identifier")):
            report = advisor.check("lghub")
            reader.assert_called_once_with(fresh=True)
            self.assertEqual(report["advice"], "trial")
            self.assertEqual([f["status"] for f in report["features"]], ["verified", "unknown"])
            self.assertNotIn("private identifier", str(report))
            self.guard.return_value = True
            reader.reset_mock()
            self.assertEqual(advisor.check("lghub")["advice"], "keep")
            reader.assert_not_called()
            mouse.set_dpi.assert_not_called()

    def test_inventory_protection_and_unknown_publishers(self):
        self.list_app("lghub", noremove=True)
        self.desktop.return_value[0].extend([
            {"name": "Logitech G HUB", "publisher": "Logitech"},
            {"name": "Logitech G HUB Driver", "publisher": "Logitech"},
        ])
        advisor.enable(True)
        with patch.object(advisor.mouse_guard, "blocked", return_value=True):
            self.assertEqual(advisor.check("lghub")["inventory"]["status"], "protected")
            self.desktop.return_value = ([dict(name="Logitech G HUB", publisher="other")], False)
            self.assertEqual(advisor.check("lghub")["inventory"]["status"], "ambiguous")
            self.desktop.return_value = ([], True)
            self.assertEqual(advisor.check("lghub")["inventory"]["status"], "unknown")

    def test_lenovo_store_metadata_and_supported_charge_mode(self):
        self.packages.return_value = ([dict(name="Lenovo Vantage",
            family="E046963F.LenovoCompanion_k1h2ywk1493x8")], False)
        advisor.enable(True)
        with patch.object(advisor.hardware_controls, "charge_state",
                          return_value=dict(supported=True, mode="conservation")) as charge, \
                patch.object(advisor.hardware_controls, "set_charge_mode") as setter:
            self.assertEqual(advisor.check("vantage")["advice"], "trial")
            charge.return_value["mode"] = "unexpected"
            self.assertEqual(advisor.check("vantage")["advice"], "keep")
            setter.assert_not_called()

    def test_disabling_during_discovery_skips_every_display_read(self):
        advisor.enable(True)
        def displays():
            advisor.enable(False)
            return [1, 2]
        with patch.object(advisor.vibrance, "displays", side_effect=displays), \
                patch.object(advisor.vibrance, "get") as read:
            self.assertIn("error", advisor.check("vibrancegui"))
            read.assert_not_called()

    def test_cancelled_check_cannot_resume_after_reenable(self):
        advisor.enable(True)
        def first(display):
            advisor.enable(False)
            advisor.enable(True)
            return 40
        with patch.object(advisor.vibrance, "displays", return_value=[1, 2]), \
                patch.object(advisor.vibrance, "get", side_effect=first) as read:
            self.assertIn("error", advisor.check("vibrancegui"))
            read.assert_called_once_with(1)
            read.side_effect = None
            read.return_value = 45
            self.assertIn("features", advisor.check("vibrancegui"))
            self.assertEqual(read.call_count, 3)

    def test_disable_between_individual_inventory_mouse_and_driver_reads(self):
        def stop(result):
            advisor.enable(False)
            return result

        advisor.enable(True)
        self.desktop.side_effect = lambda: stop(([], False))
        self.assertIn("error", advisor.check("vantage"))
        self.packages.assert_not_called()
        self.desktop.side_effect = None
        advisor.enable(True)
        mouse = Mock()
        mouse.get_dpi.side_effect = lambda: stop((800, 800))
        with patch.object(advisor.mousedpi, "_mouse", return_value=mouse), \
                patch.object(advisor.polling, "query") as poll:
            self.assertIn("error", advisor.check("lghub"))
            mouse.get_dpi.assert_called_once()
            poll.assert_not_called()
        advisor.enable(True)
        with patch.object(advisor.system_tools, "ps", side_effect=lambda *a, **kw: stop(True)) as ps, \
                patch.object(advisor, "_active_curve") as curve:
            self.assertIn("error", advisor.check("rawaccel"))
            ps.assert_called_once_with(advisor._RAWACCEL_SERVICE, timeout=10)
            curve.assert_not_called()

    def test_disable_while_pinning_prevents_wrapper_invocation(self):
        import file_power
        advisor.enable(True)
        bundle = store.DB.with_name("bundle")
        bundle.mkdir()
        for name in ("wrapper.dll", "Newtonsoft.Json.dll"):
            (bundle / name).touch()
        pinned = []
        def verify(handle):
            pinned.append(handle)
            if len(pinned) == 2:
                advisor.enable(False)

        with patch.object(advisor.lanes, "RA_BUNDLE", bundle), \
                patch.object(file_power, "_lock_identity", side_effect=verify), \
                patch.object(advisor.system_tools, "ps", return_value=True) as ps:
            self.assertIn("error", advisor.check("rawaccel"))
            self.assertEqual(len(pinned), 2)
            self.assertEqual(ps.call_count, 1)
            self.assertEqual(ps.call_args.args[0], advisor._RAWACCEL_SERVICE)

    def test_color_reports_partial_evidence_and_device_change(self):
        self.list_app("vibrancegui")
        advisor.enable(True)
        bridge = Mock(return_value=[dict(id="test-id", label="synthetic display")] * 2)
        devices = SimpleNamespace(snapshot=Mock(side_effect=[{"old"}, {"old"}, {"old"}, {"new"}]),
                                  choices=Mock(side_effect=AssertionError))
        with patch.object(advisor, "device_events220", devices), \
                patch.object(advisor.vibrance, "displays", return_value=[1, 2]), \
                patch.object(advisor.vibrance, "get", side_effect=[40, None, 40, None]), \
                patch.object(advisor.vibrance, "_set") as setter:
            report = advisor.check("vibrancegui", bridge)
            self.assertEqual(report["choice_count"], 1)
            self.assertEqual(report["topology"], "stable")
            self.assertIn("1 of 2", report["features"][0]["evidence"])
            self.assertEqual(report["features"][0]["status"], "unknown")
            self.assertEqual(report["advice"], "keep")
            self.assertNotIn("test-id", str(report))
            report = advisor.check("vibrancegui", bridge)
            self.assertEqual(report["topology"], "changed")
            self.assertEqual(report["advice"], "keep")
            self.assertEqual(report["features"][0]["status"], "unknown")
            setter.assert_not_called()

    def test_device_module_absent_or_failing_leaves_hardware_usable(self):
        self.list_app("vantage")
        advisor.enable(True)
        with patch.object(advisor.hardware_controls, "charge_state",
                          return_value=dict(supported=True, mode="normal")):
            self.assertEqual(advisor.check("vantage")["topology"], "unknown")
            bad = SimpleNamespace(snapshot=Mock(side_effect=OSError), choices=Mock(return_value=[{}]))
            with patch.object(advisor, "device_events220", bad):
                report = advisor.check("vantage")
                self.assertEqual(report["advice"], "trial")
                self.assertEqual(report["topology"], "unknown")
                self.assertIsNone(report["choice_count"])

    def test_raw_accel_running_is_only_a_prerequisite(self):
        self.list_app("rawaccel")
        advisor.enable(True)
        with patch.object(advisor.system_tools, "ps", return_value=True) as ps, \
                patch.object(advisor, "_active_curve", return_value=False) as curve:
            report = advisor.check("rawaccel")
            self.assertEqual(report["advice"], "keep")
            self.assertIn("kernel driver", " ".join(report["gaps"]))
            ps.assert_called_once_with(advisor._RAWACCEL_SERVICE, timeout=10)
            curve.return_value = True
            self.assertEqual(advisor.check("rawaccel")["advice"], "trial")
            ps.return_value = False
            self.assertEqual(advisor.check("rawaccel")["advice"], "keep")
            self.assertEqual(curve.call_count, 2)

    def test_raw_accel_reads_bundled_wrapper_only_after_guard(self):
        profile = {advisor.mousecurve.ACC: {"mode": "noaccel"}}
        bundle = store.DB.with_name("bundle")
        bundle.mkdir()
        for name in ("wrapper.dll", "Newtonsoft.Json.dll"):
            (bundle / name).touch()
        with patch.object(advisor.lanes, "RA_BUNDLE", bundle), \
                patch.object(advisor.system_tools, "ps", return_value={"profiles": [profile]}) as ps:
            self.guard.return_value = True
            self.assertFalse(advisor._active_curve())
            ps.assert_not_called()
            self.guard.return_value = False
            self.assertTrue(advisor._active_curve())
            args, kwargs = ps.call_args
            self.assertIn("[DriverConfig]::GetActive().ToJSON()", args[0])
            self.assertNotIn("Activate", args[0])
            self.assertEqual(kwargs["env"]["LANES_REPLACE220_BUNDLE"], str(bundle))
            self.assertEqual(kwargs["timeout"], 12)
            profile[advisor.mousecurve.ACC]["mode"] = "unrecognized"
            self.assertFalse(advisor._active_curve())

    def test_incomplete_inventory_never_authorizes_trial(self):
        self.list_app("lghub")
        self.desktop.return_value[0].extend([{}] * 8191 + [dict(name="Logitech G HUB", noremove=True)])
        advisor.enable(True)
        with patch.dict(advisor.PROBES, lghub=lambda: [dict(status="verified")]):
            report = advisor.check("lghub")
            self.assertEqual(report["inventory"]["sources"]["desktop"], "partial")
            self.assertEqual(report["advice"], "keep")
            self.list_app("lghub")
            self.packages.side_effect = OSError()
            self.assertEqual(advisor.check("lghub")["advice"], "keep")

    def test_lost_final_snapshot_discards_positive_evidence(self):
        self.list_app("lghub")
        advisor.enable(True)
        provider = SimpleNamespace(snapshot=Mock(side_effect=[{"mouse"}, OSError()]))
        with patch.object(advisor, "device_events220", provider), \
                patch.dict(advisor.PROBES, lghub=lambda: [dict(status="verified")]):
            report = advisor.check("lghub", lambda: [dict(id="a", label="A"), {}])
        self.assertEqual(report["advice"], "keep")
        self.assertIsNone(report["choice_count"])
        self.assertEqual(report["features"][0]["status"], "unknown")

    def test_blocked_device_bridge_does_not_lock_preferences_or_retry(self):
        advisor.enable(True)
        release = Event()
        def blocked():
            advisor.enable(False)
            release.wait(4)
            return []
        bridge = Mock(side_effect=blocked)
        try:
            with patch.object(advisor, "_DEVICE_TIMEOUT", 0.05), patch.dict(advisor.PROBES, lghub=lambda: []):
                self.assertIn("error", advisor.check("lghub", bridge))
                self.assertFalse(advisor.state()["enabled"])
                advisor.enable(True)
                self.assertIsNone(advisor.check("lghub", bridge)["choice_count"])
                bridge.assert_called_once()
        finally:
            release.set()
            self.assertTrue(advisor._DEVICE_LOCK.acquire(timeout=2))
            advisor._DEVICE_LOCK.release()

    def test_provider_deadline_and_no_queued_checks(self):
        advisor.enable(True)
        release = Event()
        stalled = Mock(side_effect=lambda: release.wait(4))
        try:
            with patch.object(advisor, "_TIMEOUT", 0.15), patch.dict(advisor.PROBES, vantage=stalled):
                self.assertIn("did not respond", advisor.check("vantage")["error"])
                self.assertIn("busy", advisor.check("vantage")["error"])
                self.assertFalse(advisor.enable(False)["enabled"])
                stalled.assert_called_once()
        finally:
            release.set()
            self.assertTrue(advisor._CHECK.acquire(timeout=2))
            advisor._CHECK.release()

    def test_optional_import_failure_preserves_state(self):
        import builtins
        real_import = builtins.__import__
        def failed(name, *args, **kwargs):
            if name == "device_events220":
                raise OSError("synthetic provider unavailable")
            return real_import(name, *args, **kwargs)
        advisor.enable(True)
        with patch.object(builtins, "__import__", side_effect=failed):
            isolated = runpy.run_path(advisor.__file__)
        self.assertIsNone(isolated["device_events220"])
        self.assertTrue(isolated["state"]()["enabled"])

    def test_redirected_bundle_rejected_before_wrapper_load(self):
        import file_power
        import stat
        bundle = store.DB.with_name("bundle")
        bundle.mkdir()
        for name in ("wrapper.dll", "Newtonsoft.Json.dll"):
            (bundle / name).touch()
        with patch.object(advisor.lanes, "RA_BUNDLE", bundle), \
                patch.object(file_power, "_attributes", side_effect=[stat.FILE_ATTRIBUTE_DIRECTORY] *
                             len(bundle.parents) + [stat.FILE_ATTRIBUTE_DIRECTORY | stat.FILE_ATTRIBUTE_REPARSE_POINT]), \
                patch.object(advisor.system_tools, "ps") as ps:
            self.assertFalse(advisor._active_curve())
            ps.assert_not_called()

    def test_restore_preserves_local_choices_and_cannot_import_them(self):
        advisor.enable(True)
        self.assertIn("copy", advisor.checkpoint("vantage", "tried", True)["error"])
        advisor.checkpoint("vantage", "backup", True)
        advisor.checkpoint("vantage", "tried", True)
        snapshot = store.DB.with_name("fixture.db")
        store.backup(snapshot)
        advisor.enable(False)
        advisor.checkpoint("lghub", "backup", True)
        store.restore(snapshot)
        self.assertFalse(advisor.state()["enabled"])
        self.assertEqual(advisor.state()["progress"], {"vantage": dict(backup=True, tried=True)})
        with patch.object(store, "_ready", False):
            self.assertEqual(advisor.state()["progress"]["vantage"], dict(backup=True, tried=True))
        with patch.multiple(store, DB=store.DB.with_name("fresh.db"), _ready=False):
            store.restore(snapshot)
            self.assertFalse(advisor.state()["enabled"])
            self.assertEqual(advisor.state()["progress"], {})
        advisor.enable(True)
        advisor.checkpoint("vantage", "backup", False)
        self.assertEqual(advisor.state()["progress"]["vantage"], dict(backup=False, tried=False))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
