"""Synthetic Windows inventories for Device Automation; no hardware or rule writes."""
import ctypes
from contextlib import nullcontext
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import device_events220 as devices
from controls import Controls


class DeviceAutomationTests(unittest.TestCase):
    def setUp(self):
        self.usb = [(r"USB\VID_1234&PID_5678\ONE", "Dock"),
                    (r"USB\VID_1234&PID_5678\TWO", "Dock")]
        self.monitor = [(r"DISPLAY\TEST123\SCREEN", "Test monitor")]
        self.audio = [("{0.0.0.00000000}.{TEST}", "<headset>\x00")]
        self.pnp = self.start_patch(patch.object(devices, "_present_devices", side_effect=self.pnp_rows))
        self.headphones = self.start_patch(patch.object(devices, "_headphones", return_value=self.audio))
        self.power = self.start_patch(patch.object(devices, "_charger_connected", return_value=True))

    def start_patch(self, mock):
        value = mock.start()
        self.addCleanup(mock.stop)
        return value

    def pnp_rows(self, bus, usable):
        return [row for row in (self.usb if bus == "USB" else self.monitor) if usable(row[0].upper())]

    def test_snapshot_and_bridge_share_stable_distinct_ids(self):
        expected = devices.snapshot()
        choices = Controls().device_choices220()
        self.assertEqual(expected, {row["id"] for row in choices})
        self.assertEqual(len(expected), 5)
        self.assertIn("power:ac", expected)
        self.assertEqual(len({row["label"] for row in choices if row["id"].startswith("usb:")}), 2)
        self.assertIn("Headphones · <headset>", [row["label"] for row in choices])
        self.assertTrue(all(set(row) == {"id", "label"} for row in choices))
        self.assertTrue(all("\\" not in row["id"] and "TEST" not in row["id"] for row in choices))

        self.usb[:] = [(instance.lower(), "Renamed dock") for instance, _ in reversed(self.usb)]
        self.usb.append((self.usb[0][0].upper(), "Duplicate entry"))
        self.assertEqual(devices.snapshot(), expected)
        self.assertEqual(len(devices.choices()), len(expected))

    def test_ignores_usb_interfaces_and_tracks_connections(self):
        base = devices.snapshot()
        self.usb += [(r"USB\VID_1234&PID_5678&MI_00\CHILD", "Composite interface"),
                     (r"USB\ROOT_HUB30\TEST", "Root hub")]
        self.assertEqual(devices.snapshot(), base)
        self.power.return_value = False
        self.audio.clear()
        self.monitor.clear()
        self.usb.clear()
        self.assertEqual(devices.snapshot(), set())
        self.assertEqual(devices.choices(), [])
        self.audio.append(("{0.0.0.00000000}.{TEST}", "Reconnected audio"))
        self.assertEqual(devices.snapshot(), {key for key in base if key.startswith("headphones:")})

    def test_failed_partial_busy_and_oversized_readings_raise(self):
        self.headphones.side_effect = OSError("synthetic raw instance")
        for read in (devices.snapshot, devices.choices, Controls().device_choices220):
            with self.assertRaisesRegex(RuntimeError, "^Windows device discovery is unavailable\\.$"):
                read()
        self.headphones.side_effect = None
        with devices._READING:
            self.assertIn("power:ac", devices.snapshot())
        with devices._READING, devices._READING, self.assertRaises(RuntimeError):
            devices.snapshot()
        self.usb *= 513
        with self.assertRaises(RuntimeError):
            devices.snapshot()
        self.usb.clear()
        self.audio[:] = [("bad\nidentifier", "Test")]
        with self.assertRaises(RuntimeError):
            devices.snapshot()
        self.audio.clear()
        self.monitor.clear()
        self.assertEqual(devices.snapshot(), {"power:ac"})

    def test_labels_fit_studio_and_remain_unique_after_suffixes_and_truncation(self):
        rows = {"usb:aaaaaaaa1": "USB · Dock", "usb:aaaaaaaa2": "USB · Dock",
                "usb:bbbbbbbb": "USB · Dock (aaaaaaaa)",
                "headphones:abc": "Headphones · " + "🎧" * 160 + "A",
                "headphones:def": "Headphones · " + "🎧" * 160 + "B"}
        with patch.object(devices, "_discover", return_value=rows):
            options = devices.choices()
        labels = {row["label"].casefold() for row in options}
        self.assertEqual(len(labels), len(rows))
        self.assertTrue(all(len(row["label"]) <= 160 for row in options))
        self.assertIn("usb · dock (aaaaaaaa)", labels)

    def test_accepts_full_provider_capacity_and_rejects_excess(self):
        self.usb[:] = [(rf"USB\VID_1234&PID_5678\{i}", "Dock") for i in range(1024)]
        self.monitor[:] = [(rf"DISPLAY\TEST\{i}", "Monitor") for i in range(1024)]
        self.audio[:] = [(f"HEADSET{i}", "Headset") for i in range(1024)]
        choices = devices.choices()
        self.assertEqual(len(choices), 3073)
        self.assertEqual(devices.snapshot(), {row["id"] for row in choices})
        self.audio.append(("EXTRA", "Extra headset"))
        with self.assertRaises(RuntimeError):
            devices.snapshot()

    def test_missing_optional_backend_reports_unavailable(self):
        with patch.dict(sys.modules, {"device_events220": None}):
            with self.assertRaisesRegex(RuntimeError, "Windows device discovery is unavailable"):
                Controls().device_choices220()


class WindowsReaderTests(unittest.TestCase):
    def test_setupapi_closes_the_inventory_and_rejects_enumeration_failure(self):
        api = Mock()
        api.SetupDiGetClassDevsW.return_value = 123
        api.SetupDiEnumDeviceInfo.side_effect = [True, False]

        def instance(_handle, _info, buffer, _length, _used):
            buffer.value = r"DISPLAY\ABCD123\SCREEN"
            return True

        def name(_handle, _info, _prop, value_type, buffer, _length, _used):
            value_type._obj.value = 1
            buffer.value = "Synthetic monitor"
            return True

        api.SetupDiGetDeviceInstanceIdW.side_effect = instance
        api.SetupDiGetDeviceRegistryPropertyW.side_effect = name
        with patch.object(devices, "_setup_api", return_value=api):
            with patch.object(ctypes, "get_last_error", return_value=259):
                self.assertEqual(devices._present_devices("DISPLAY", devices._monitor_device),
                                 [(r"DISPLAY\ABCD123\SCREEN", "Synthetic monitor")])
            api.SetupDiEnumDeviceInfo.side_effect = None
            api.SetupDiEnumDeviceInfo.return_value = False
            with patch.object(ctypes, "get_last_error", return_value=5):
                with self.assertRaises(RuntimeError):
                    devices._present_devices("DISPLAY", devices._monitor_device)
        self.assertEqual(api.SetupDiDestroyDeviceInfoList.call_args_list, [call(123)] * 2)

    def test_windows_power_distinguishes_desktop_battery_and_unknown(self):
        from machine import _PowerStatus

        status = _PowerStatus()

        def power_call(pointer):
            ctypes.memmove(pointer, ctypes.byref(status), ctypes.sizeof(status))
            return 1

        with patch.object(ctypes, "windll", SimpleNamespace(
                kernel32=SimpleNamespace(GetSystemPowerStatus=power_call))):
            status.ACLineStatus = 1
            self.assertTrue(devices._charger_connected())
            status.BatteryFlag = 128
            self.assertFalse(devices._charger_connected())
            status.BatteryFlag = 8
            status.ACLineStatus = 0
            self.assertFalse(devices._charger_connected())
            status.ACLineStatus = 255
            with self.assertRaises(RuntimeError):
                devices._charger_connected()

    def test_native_endpoint_id_is_released_once_per_read(self):
        import sound_modes  # Make the bundled audio dependencies available.
        from comtypes import COMObject
        from pycaw.api.mmdeviceapi import IMMDevice

        allocate = ctypes.WinDLL("ole32").CoTaskMemAlloc
        allocate.argtypes = [ctypes.c_size_t]
        allocate.restype = ctypes.c_void_p
        allocated, freed = [], []

        class Endpoint(COMObject):
            _com_interfaces_ = [IMMDevice]

            def IMMDevice_GetId(self, this, out):
                text = ctypes.create_unicode_buffer("Synthetic headset")
                address = allocate(ctypes.sizeof(text))
                allocated.append(address)
                ctypes.memmove(address, text, ctypes.sizeof(text))
                out[0] = ctypes.cast(address, ctypes.c_wchar_p)
                return 0

        free = devices._free_id

        def release(pointer):
            freed.append(ctypes.cast(pointer, ctypes.c_void_p).value)
            free(pointer)

        endpoint = Endpoint().QueryInterface(IMMDevice)
        with patch.object(devices, "_free_id", release):
            for _ in range(20):
                self.assertEqual(devices._endpoint_id(endpoint), "Synthetic headset")
        self.assertEqual(len(allocated), 20)
        self.assertEqual(freed, allocated)

    def test_headphone_presence_survives_enable_and_rejects_speaker_name(self):
        # Use the real property key structures with synthetic, read-only COM stand-ins.
        util = Mock()
        enumerator = util.GetDeviceEnumerator.return_value
        collection = enumerator.EnumAudioEndpoints.return_value
        collection.GetCount.return_value = 4
        variants = []

        def endpoint(instance, factor, name):
            dev = Mock()
            dev.GetId.return_value = instance
            dev.GetState.return_value = 1
            form_value = Mock(vt=19, **{"GetValue.return_value": factor})
            name_value = Mock(vt=31, **{"GetValue.return_value": name})
            variants.extend((form_value, name_value))
            props = dev.OpenPropertyStore.return_value
            props.GetValue.side_effect = lambda key: {0: form_value, 14: name_value}[key.pid]
            return dev

        headset = endpoint("typed", 3, "Wireless audio")
        headset.GetState.return_value = 2
        endpoints = [
            endpoint("speakers", 1, "Speakers (USB Headphone Amplifier)"),
            headset,
            endpoint("named", 10, "Headset (USB)"),
            endpoint("other", 5, "Audio"),
        ]
        collection.Item.side_effect = endpoints.__getitem__
        with (patch("sound_modes.audio", return_value=nullcontext(util)),
              patch.object(devices, "_endpoint_id", side_effect=lambda dev: dev.GetId())):
            before = devices._headphones()
            self.assertEqual(before, [("typed", "Wireless audio"), ("named", "Headset (USB)"), ("other", "Audio")])
            headset.GetState.return_value = 1
            self.assertEqual(devices._headphones(), before)
            for variant in variants:
                self.assertEqual(variant.clear.call_count, 2)
            headset.GetState.return_value = 8  # Jack disconnected during enumeration.
            with self.assertRaises(RuntimeError):
                devices._headphones()
        self.assertEqual(enumerator.EnumAudioEndpoints.call_args_list, [call(0, 3)] * 3)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
