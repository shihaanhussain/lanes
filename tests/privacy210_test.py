"""Exercise the desktop bridge with a fake registry and Windows launcher."""

import json
from contextlib import nullcontext
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import controls
import privacy210 as privacy
import startup
import winreg


class PrivacyDashboardTests(unittest.TestCase):
    def test_reads_consent_and_startup_without_exposing_commands(self):
        user = startup.HK["HKCU"]
        machine = startup.HK["HKLM"]
        consent = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"
        approved = startup.APPROVED + r"\Run"
        registry = {
            (user, consent + r"\webcam"): {"Value": ("Deny", winreg.REG_SZ)},
            (user, consent + r"\microphone"): {"Value": ("Allow", winreg.REG_SZ)},
            (user, consent + r"\location"): {"Value": (["Allow"], winreg.REG_MULTI_SZ)},
            (user, consent + r"\contacts"): {"Value": ("Prompt", winreg.REG_SZ)},
            (user, consent + r"\appointments"): {"Value": ("Allow", winreg.REG_EXPAND_SZ)},
            (user, startup.RUN): {"Beta": ("excluded command", winreg.REG_SZ),
                                  "<Alpha>": ("excluded command", winreg.REG_SZ)},
            (user, approved): {"<Alpha>": (b"\x03" + bytes(11), winreg.REG_BINARY)},
            (machine, startup.RUN32): {"Legacy": ("excluded command", winreg.REG_SZ)},
            (machine, startup.APPROVED + r"\Run32"): {"Legacy": (b"invalid", winreg.REG_BINARY)},
        }

        def open_key(hive, path, reserved=0, access=0):
            if hive == machine:
                self.assertTrue(access & winreg.KEY_WOW64_64KEY)
            if (hive, path) not in registry:
                raise FileNotFoundError
            return nullcontext(registry[hive, path])

        def query_value(key, name, limit):
            if name not in key:
                raise FileNotFoundError
            value, kind = key[name]
            if isinstance(value, str):
                value = (value + "\0").encode("utf-16-le")
            elif isinstance(value, list):
                value = bytes(12)
            self.assertLessEqual(len(value), limit)
            return value, kind

        with patch.object(winreg, "OpenKey", side_effect=open_key), \
                patch.object(privacy.local_tools, "_registry_value", side_effect=query_value), \
                patch.object(winreg, "QueryInfoKey", side_effect=lambda key: (0, len(key), 0)), \
                patch.object(privacy, "_startup_name", side_effect=lambda key, i: list(key)[i]), \
                patch.object(winreg, "SetValueEx") as write, patch.object(privacy.os, "startfile") as launch:
            report = controls.Controls().privacy210_snapshot()

        self.assertEqual({row["key"]: row["state"] for row in report["permissions"]}, {
            "camera": "Deny", "microphone": "Allow", "location": "Check in Windows",
            "contacts": "Ask", "calendar": "Check in Windows", "app-diagnostics": "Check in Windows",
        })
        self.assertEqual(report["startup"], {"incomplete": False, "entries": [
            {"name": "<Alpha>", "source": "Current user", "state": "Disabled"},
            {"name": "Beta", "source": "Current user", "state": "Enabled"},
            {"name": "Legacy", "source": "All users (32-bit)", "state": "Unknown"},
        ]})
        self.assertNotIn("excluded command", json.dumps(report))
        write.assert_not_called()
        launch.assert_not_called()

    def test_bounded_partial_startup_review(self):
        key = Mock()
        name = "N" * 200
        with patch.object(winreg, "OpenKey", side_effect=[nullcontext(key), PermissionError(), FileNotFoundError()]), \
                patch.object(winreg, "QueryInfoKey", return_value=(0, 10000, 0)), \
                patch.object(privacy, "_startup_name", side_effect=lambda _, index: name + str(index)) as enum, \
                patch.object(privacy.local_tools, "_registry_value", return_value=(b"x\0", winreg.REG_SZ)), \
                patch.object(privacy, "_startup_state", return_value="Unknown"):
            report = privacy._startup_review()
        self.assertTrue(report["incomplete"])
        self.assertEqual(enum.call_count, 64)
        self.assertEqual(len(report["entries"]), 64)
        self.assertEqual({row["name"] for row in report["entries"]}, {name + str(i) for i in range(64)})

    def test_full_approval_field(self):
        with patch.object(winreg, "OpenKey", return_value=nullcontext(1)), \
                patch.object(privacy.local_tools, "_registry_value",
                             return_value=(b"\x02\x01" + bytes(10), winreg.REG_BINARY)) as query:
            self.assertEqual(privacy._startup_state(startup.HK["HKCU"], "Run", "Name"), "Unknown")
            query.assert_called_once_with(1, "Name", 12)

    def test_oversize_and_empty_commands_are_skipped(self):
        with patch.object(winreg, "OpenKey", side_effect=[nullcontext(1), FileNotFoundError(), FileNotFoundError()]), \
                patch.object(winreg, "QueryInfoKey", return_value=(0, 4, 0)), \
                patch.object(privacy, "_startup_name", side_effect=["Large", "Empty", "Binary", "Good"]), \
                patch.object(privacy.local_tools, "_registry_value", side_effect=[
                    OSError(), (bytes(2), winreg.REG_SZ), (b"x\0", winreg.REG_BINARY),
                    (b"x\0", winreg.REG_EXPAND_SZ)]) as query, \
                patch.object(privacy, "_startup_state", return_value="Enabled"):
            result = privacy._startup_review()
        self.assertTrue(result["incomplete"])
        self.assertEqual([item["name"] for item in result["entries"]], ["Good"])
        self.assertEqual(query.call_args_list[0], call(1, "Large", 4096))

    def test_native_read_never_retries_with_reported_size(self):
        def oversized(key, name, reserved, kind, buffer, size):
            self.assertEqual(len(buffer), 4096)
            size._obj.value = 128 * 1024 * 1024
            return 234  # ERROR_MORE_DATA

        with patch.object(privacy.ct, "WinDLL") as dll:
            dll.return_value.RegQueryValueExW.side_effect = oversized
            with self.assertRaises(OSError):
                privacy.local_tools._registry_value(1, "Large", 4096)
            dll.return_value.RegQueryValueExW.assert_called_once()
            dll.return_value.RegEnumValueW.return_value = 0
            privacy._startup_name(1, 0)
            self.assertEqual(dll.return_value.RegEnumValueW.call_args.args[-2:], (None, None))

    def test_launches_only_fixed_windows_pages(self):
        api = controls.Controls()
        with patch.object(privacy.os, "startfile") as launch:
            for section in (None, [], {}, True, "__class__", "camera\0", "https:x.org", "/\\x.org", "x" * 10000):
                with self.subTest(kind=type(section)), self.assertRaisesRegex(ValueError, "Choose a Privacy Dashboard"):
                    api.privacy210_open_settings(section)
            launch.assert_not_called()
            self.assertTrue(api.privacy210_open_settings("camera"))
            self.assertTrue(api.privacy210_open_settings("startup"))
            self.assertEqual(launch.call_args_list, [call("ms-settings:privacy-webcam"), call("ms-settings:startupapps")])
            launch.side_effect = OSError("private launch details")
            self.assertFalse(api.privacy210_open_settings("diagnostics"))


if __name__ == "__main__":
    unittest.main(argv=[__file__])
