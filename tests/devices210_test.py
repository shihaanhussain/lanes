"""Device Centre bridge tests with simulated devices, firmware and saved settings."""
from contextlib import nullcontext
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]))
import devices210 as dev
from controls import Controls


class Devices210Tests(unittest.TestCase):
    def setUp(self):
        self.api = Controls()

    def test_rejects_unknown_sections_and_busy_requests(self):
        with patch.object(self.api, "connected_devices") as query:
            for section in (None, {}, [], True, "__proto__", "../inventory", "inventory" * 4096):
                with self.assertRaisesRegex(ValueError, "Choose a Device Centre section"):
                    self.api.devices210_read(section)
            with dev.LOCKS["inventory"]:
                self.assertIsNone(self.api.devices210_read("inventory"))
            query.assert_not_called()

    def test_inventory_limits_and_projects_windows_rows(self):
        rows = [
            dict(PNPClass="Mouse", Name="<device>", Status="OK", ConfigManagerErrorCode=0, DeviceID="private"),
            dict(PNPClass="Monitor", Name="Panel", Status="Unknown", ConfigManagerErrorCode=22),
            dict(PNPClass="Other", Name="Custom"),
        ]
        with patch.object(self.api, "connected_devices", return_value=rows * dev.LIMIT) as query:
            result = self.api.devices210_read("inventory")
            query.assert_called_once_with(include_other=True)
        self.assertTrue(result["limited"])
        self.assertLessEqual(len(result["rows"]), dev.LIMIT)
        self.assertEqual(result["rows"][:2], [
            dict(kind="Mice", name="<device>", status="OK"),
            dict(kind="Displays", name="Panel", status="Windows error 22"),
        ])
        self.assertNotIn("private", str(result))
        with patch.object(self.api, "connected_devices", side_effect=[OSError("private failure"), []]):
            self.assertIsNone(self.api.devices210_read("inventory"))
            self.assertEqual(self.api.devices210_read("inventory"), dict(rows=[], limited=False))

    def test_inventory_filters_before_limiting_and_includes_vendor_classes(self):
        rows = [dict(PNPClass="System", Name="Chipset")] * dev.LIMIT + [
            dict(PNPClass="Camera", Name="Webcam"), dict(PNPClass="USBDevice", Name="USB programmer")]
        with patch("controls.system_tools.ps", return_value=rows) as provider:
            result = self.api.devices210_read("inventory")
        script = provider.call_args.args[0]
        self.assertIn("Present=True", script)
        self.assertNotIn("PNPClass -in", script)
        self.assertFalse(result["limited"])
        self.assertEqual([row["name"] for row in result["rows"]], ["Webcam", "USB programmer"])

    def test_profiles_filter_before_limiting_and_resolve_late_endpoints(self):
        settings = {"slot_rules": {str(i): {} for i in range(dev.LIMIT)},
                    "sound_profiles": {"Music": {"output": "last"}}}
        devices = [dict(kind=0, id=str(i), name="Other") for i in range(dev.LIMIT)]
        devices.append(dict(kind=0, id="last", name="Headphones"))
        with (
            patch.object(dev.store, "one", return_value=nullcontext()),
            patch.object(dev.store, "get", side_effect=settings.get),
            patch.object(dev.sound_modes, "audio", return_value=nullcontext()),
            patch.object(dev.sound_modes, "devices", return_value=devices),
        ):
            result = dev.saved_profiles()
        self.assertEqual(result, dict(rows=[dict(name="Music", settings=["Playback · Headphones"])], limited=False))

    def test_batteries_keep_zero_and_unknown_and_recover_independently(self):
        rows = [
            dict(name="Mouse", battery=0, connected=False, id="private"),
            dict(name="Headset", battery=True, connected=None),
            dict(name="Keyboard", battery=101, connected=True),
        ]
        with (
            patch.object(dev.battery, "live", return_value=dict(pct=64, plugged=True)),
            patch.object(dev.quick, "paired") as paired,
            patch.object(dev.quick, "run", side_effect=[OSError("private"), rows]),
        ):
            failed = self.api.devices210_read("batteries")
            result = self.api.devices210_read("batteries")
            self.assertEqual(paired.call_count, 2)
            paired.assert_called_with()
        self.assertEqual(failed, dict(pc=dict(level=64, plugged=True), bluetooth=None))
        self.assertEqual(result["bluetooth"]["rows"], [
            dict(name="Mouse", connected=False, level=0),
            dict(name="Headset", connected=None, level=None),
            dict(name="Keyboard", connected=True, level=None),
        ])

    def test_profiles_use_read_paths_and_omit_hardware_identifiers(self):
        data = {
            "slot_rules": {"Code": {"slot": 2, "device": ["private"]}, "Game": {"desktop": True, "dpi": 800, "hz": 500}},
            "sound_profiles": {"Code": {"output": "private-output", "input": "private-input",
                                        "volume": 0, "mic_mute": False, "calls": True}},
        }
        with (
            patch.object(dev.store, "one", return_value=nullcontext()),
            patch.object(dev.store, "get", side_effect=data.get),
            patch.object(dev.store, "put") as put,
            patch.object(dev.store, "delete") as delete,
            patch.object(dev.mouse_guard, "blocked", side_effect=[False, True]),
            patch.object(dev.mousedpi, "_mouse") as mouse,
            patch.object(dev.input_panel, "inspect", return_value={
                "device": ["private-id", 1, "Mouse"], "mode": 2, "slot": None, "enabled": [1, 2],
            }) as inspect,
            patch.object(dev.sound_modes, "audio", return_value=nullcontext()),
            patch.object(dev.sound_modes, "devices", return_value=[
                dict(kind=0, id="private-output", name="Speakers"),
                dict(kind=0, id="private-input", name="Wrong device"),
            ]),
        ):
            result = self.api.devices210_read("profiles")
            blocked = self.api.devices210_read("profiles")
            mouse.assert_called_once_with(fresh=True)
            inspect.assert_called_once_with(mouse.return_value)
            put.assert_not_called()
            delete.assert_not_called()
        self.assertEqual(result["mouse"], dict(name="Mouse", desktop=True, slot=None, enabled=[1, 2]))
        self.assertEqual(result["activities"]["rows"], [
            dict(name="Code", settings=["Mouse · onboard slot 2", "Playback · Speakers",
                                        "Microphone · Saved device unavailable", "Playback volume · 0%",
                                        "Microphone · unmuted", "Use selected devices for calls"]),
            dict(name="Game", settings=["Mouse · 800 DPI, 500 Hz"]),
        ])
        self.assertIsNone(blocked["mouse"])
        self.assertEqual(blocked["activities"], result["activities"])
        self.assertNotIn("private", str(result))

    def test_firmware_only_reports_positive_checks_and_preserves_off(self):
        with (
            patch.object(dev.hardware_controls, "charge_state", return_value=dict(supported=False, mode="normal")) as charge,
            patch.object(dev.hardware_controls, "keyboard_lighting", return_value=dict(supported=True, level=0)) as light,
            patch.object(dev.hardware_controls, "fan_curve_state", side_effect=OSError("private")) as fan,
            patch.object(dev.thermal_panel, "read_cooling", return_value=0) as cooling,
        ):
            self.assertEqual(self.api.devices210_read("firmware"),
                             dict(charge=None, keyboard=0, fan=None, cooling=False))
            for provider in (charge, light, fan, cooling):
                provider.assert_called_once_with()


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
