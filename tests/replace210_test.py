"""Synthetic inventory checks. Compatible with tests/run_checks.py replace210."""

import sys
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[1]))

import installed
import replace210
import storeapps


def desktop(name, publisher="", **extra):
    return {"name": name, "publisher": publisher, "version": "1.0", **extra}


class ReplacementTests(unittest.TestCase):
    def scan(self, desktop_rows, store_rows=()):
        with patch.object(installed, "read_replacement_inventory", return_value=(desktop_rows, False)), \
                patch.object(storeapps, "read_replacement_inventory", return_value=(store_rows, False)):
            return replace210.scan()

    def test_requires_both_exact_product_and_known_publisher(self):
        report = self.scan([
            desktop("7-Zip 24.09 (x64 edition)", "Igor Pavlov", id="private", folder="private", uninstall="private"),
            desktop("7-Zip Task Helper", "Igor Pavlov"),
            desktop("7-Zip", "Other publisher"),
            desktop("Logitech G HUB", "Logitech"),
            desktop("MSI Afterburner 4.6.5", "MSI"),
            desktop("NVIDIA App 11.0.5.266", "NVIDIA Corporation"),
            desktop("CCleaner", "Piriform"),
        ])
        rows = {row["name"]: row for row in report["apps"]}
        archive = rows["7-Zip 24.09 (x64 edition)"]
        self.assertEqual(archive["status"], "overlap")
        self.assertEqual([entry["tool"] for entry in archive["functions"]], ["Files", "Archives"])
        self.assertIn("encrypted", archive["gaps"][0])
        self.assertNotIn("private", str(report))
        self.assertEqual(rows["7-Zip Task Helper"]["status"], "unknown")
        self.assertEqual(rows["7-Zip"]["status"], "unknown")
        mouse = rows["Logitech G HUB"]
        self.assertIn("compatible", mouse["functions"][0]["description"])
        self.assertIn("supported", mouse["functions"][1]["description"])
        for row in report["apps"][:5]:
            self.assertEqual(row["status"], "overlap")
            self.assertTrue(row["gaps"])
        self.assertEqual(rows["CCleaner"]["functions"][0]["tool"], "Clean up")

    def test_registered_hwinfo_name_requires_realix(self):
        rows = self.scan([desktop("HWiNFO® 64", "REALiX"), desktop("HWiNFO® 64", "Unknown"),
                          desktop("HWiNFO® 64 Helper", "REALiX")])["apps"]
        self.assertEqual([row["status"] for row in rows], ["overlap", "unknown", "unknown"])
        self.assertIn("GPU temperatures", rows[0]["functions"][0]["description"])

    def test_store_collisions_keep_family_private_and_publisher_searchable(self):
        known = dict(name="PC Manager", version="3.0.0.0", family="Microsoft.MicrosoftPCManager_8wekyb3d8bbwe")
        other = dict(known, family="Another_abc", publisher="Microsoft Corporation")
        extra = dict(known, family="Example_abc", publisher="Example")
        rows = self.scan([], [other, known, known, extra])["apps"]
        self.assertEqual([row["status"] for row in rows], ["overlap", "unknown", "unknown"])
        self.assertEqual([row["publisher"] for row in rows], ["Microsoft Corporation", "Microsoft Corporation", "Example"])
        self.assertTrue(all("family" not in row for row in rows))

    def test_protection_deduplication_and_unknown_text(self):
        unsafe_name = '<img src=x onerror="alert(1)">'
        report = self.scan([
            desktop("NVIDIA Graphics Driver", "NVIDIA Corporation"),
            desktop("Riot Vanguard"), desktop("FACEIT Anti-Cheat"),
            desktop("VC++ Runtime", "Microsoft Corporation"),
            desktop("CCleaner", "Piriform"),
            desktop("CCleaner", "Piriform", noremove=True),
            desktop(unsafe_name), desktop(unsafe_name), desktop("x" * 241),
        ])
        self.assertEqual({row["name"]: row["status"] for row in report["apps"]},
                         {"VC++ Runtime": "protected", "CCleaner": "protected", unsafe_name: "unknown"})
        self.assertEqual(len(report["apps"]), 3)
        self.assertTrue(all(not row["functions"] for row in report["apps"]))

    def test_store_requires_package_family(self):
        report = self.scan([], [
            {"name": "Localized PC Manager", "family": "Microsoft.MicrosoftPCManager_8wekyb3d8bbwe"},
            {"name": "Microsoft PC Manager", "family": "other_maker"},
            {"name": "App Installer", "family": "Microsoft.DesktopAppInstaller_8wekyb3d8bbwe"},
        ])
        self.assertEqual({row["name"]: row["status"] for row in report["apps"]},
                         {"Localized PC Manager": "overlap", "Microsoft PC Manager": "unknown", "App Installer": "protected"})
        self.assertTrue(all("family" not in row for row in report["apps"]))

    def test_partial_sources_and_busy_scan(self):
        with patch.object(installed, "read_replacement_inventory", return_value=([desktop("Demo")], True)), \
                patch.object(storeapps, "read_replacement_inventory", side_effect=RuntimeError("private detail")):
            report = replace210.scan()
            self.assertEqual(report["sources"], {"desktop": "partial", "store": "unavailable"})
            self.assertEqual(report["apps"][0]["name"], "Demo")
            self.assertNotIn("private", str(report))
            with replace210._SCAN:
                self.assertIn("already running", replace210.scan()["error"])
            self.assertEqual(replace210.scan(), report)

    def test_registry_projection_is_bounded_and_never_reads_commands_or_paths(self):
        registry = installed.winreg
        hive = registry.HKEY_LOCAL_MACHINE
        reads = set()

        def open_key(parent, key, _reserved, access):
            self.assertEqual(access, registry.KEY_READ | registry.KEY_WOW64_64KEY)
            return nullcontext(key)

        def value(_key, name):
            reads.add(name)
            if name == "DisplayName":
                return "Demo"
            return None

        with patch.object(installed, "VIEWS", [("HKLM64", hive, registry.KEY_WOW64_64KEY)]), \
                patch.object(registry, "OpenKey", side_effect=open_key), \
                patch.object(registry, "EnumKey", side_effect=lambda _key, i: str(i)) as keys, \
                patch.object(installed, "_metadata_val", side_effect=value):
            rows, incomplete = installed.read_replacement_inventory()
        self.assertTrue(incomplete)
        self.assertEqual(keys.call_count, 2049)
        self.assertEqual(rows, [{"name": "Demo", "publisher": "", "version": "", "noremove": False}])
        self.assertEqual(reads, {"DisplayName", "SystemComponent", "ParentKeyName", "ReleaseType",
                                 "Publisher", "DisplayVersion", "NoRemove"})

    def test_release_type_uses_fixed_buffer_for_oversized_and_binary_values(self):
        def oversized(key, name, reserved, kind, data, size):
            self.assertEqual(name, "ReleaseType")
            self.assertEqual(size._obj.value, 1024)
            self.assertEqual(len(data), 1024)
            kind._obj.value = installed.winreg.REG_BINARY
            size._obj.value = 64 * 1024 * 1024
            return 234  # ERROR_MORE_DATA

        def binary(key, name, reserved, kind, data, size):
            kind._obj.value = installed.winreg.REG_BINARY
            size._obj.value = 4
            return 0

        for fixture in (oversized, binary):
            with patch.object(installed, "_query_metadata", side_effect=fixture) as query, self.assertRaises(OSError):
                installed._metadata_val(1, "ReleaseType")
            query.assert_called_once()

    def test_store_scan_is_synchronous_and_bounded(self):
        row = {"name": "Demo", "family": "demo_maker", "version": "1"}
        with patch.object(storeapps.system_tools, "ps", return_value={"rows": [row] * 1025, "incomplete": False}) as ps, \
                patch.object(storeapps, "rows") as cache:
            rows, incomplete = storeapps.read_replacement_inventory()
        self.assertTrue(incomplete)
        self.assertEqual(len(rows), 1024)
        self.assertEqual(ps.call_args.kwargs["timeout"], 20)
        self.assertNotIn("InstallLocation", ps.call_args.args[0])
        self.assertIn("publisher=$publisher", ps.call_args.args[0])
        cache.assert_not_called()


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
