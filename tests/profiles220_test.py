"""Smart Profiles settings and mode hooks with temporary storage and fake devices."""
from contextlib import closing, nullcontext
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import controls
import input_panel
import mode_devices
import mousedpi
import profiles220 as profiles
from profiles220 import lanes, modelook, mouse_guard, sound_modes, store, tweaks


class SmartProfiles(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(store, "DB", self.folder / "test.db"))
        self.enterContext(patch.object(store, "HOME", self.folder))
        self.enterContext(patch.object(store, "_ready", False))
        self.enterContext(patch.object(lanes, "PROFILES", self.folder / "profiles.json"))
        self.enterContext(patch.object(lanes, "HOME", self.folder))
        self.enterContext(patch.object(lanes, "ACTIVE", None))
        self.enterContext(patch.object(lanes, "ON_MODE", [None]))
        self.enterContext(patch.object(mouse_guard, "check"))
        self.enterContext(patch.object(mousedpi, "_mouse", return_value=object()))
        self.mouse = dict(mode=1, slot=1, enabled=[1, 2], count=2, format=7,
                          device=[1, 2, "Synthetic mouse"], index=3)
        self.inspect = self.enterContext(patch.object(input_panel, "inspect", side_effect=lambda _: dict(self.mouse)))
        self.switch_slot = self.enterContext(patch.object(
            input_panel, "select_profile", side_effect=lambda _, old, mode, slot: self.mouse.update(mode=mode, slot=slot)
        ))
        self.enterContext(patch.object(sound_modes, "audio", return_value=nullcontext(object())))
        self.devices = self.enterContext(patch.object(sound_modes, "devices", return_value=[
            dict(kind=0, id="fake-output", name="Synthetic output"),
            dict(kind=1, id="fake-mic", name="Synthetic mic"),
        ]))
        self.enterContext(patch.object(tweaks, "power_plans", return_value={"fake-plan": "Synthetic plan"}))
        self.enterContext(patch.object(modelook, "names", return_value=["Synthetic look"]))
        self.enterContext(patch.dict(sys.modules, {"device_events220": None}))
        self.api = controls.Controls()
        store.put("profiles", {"Baseline": {}, "Synthetic": {"custom_tile": True, "boost": [], "pause": ["other.exe"]}})
        store.put("mig_160_calm", True)
        store.put("added_modes_122", True)

    def read(self):
        return self.api.profiles220_state("Synthetic")

    def edit(self, data, edits, approve=False):
        return self.api.profiles220_edit("Synthetic", data["revision"], edits, approve)

    def test_preview_save_and_existing_lifecycle(self):
        self.mouse["unit"] = "test-binding"
        initial = self.read()
        self.assertNotIn("error", initial)
        self.assertFalse(initial["saved"]["limit_net"])
        self.assertEqual(profiles.device_choices(), [])
        slot = next(k for k, label in initial["choices"]["mouse"].items() if label == "Onboard slot 2")
        edits = dict(output="fake-output", volume=0, mouse=slot, power_plan="fake-plan",
                     look="Synthetic look", limit_net=True, boost=["Editor.EXE", "editor.exe"])
        preview = self.edit(initial, edits)
        self.assertEqual(len(preview["changes"]), 7)
        self.assertEqual(self.read(), initial)
        self.assertIsNone(store.get(profiles.APPROVAL))
        self.assertEqual(self.edit(initial, edits, True), {"saved": True})
        self.assertEqual(store.get("slot_rules")["Synthetic"]["unit"], "test-binding")
        self.switch_slot.assert_not_called()
        self.assertEqual(self.read()["saved"], {**initial["saved"], **edits, "boost": ["editor.exe"]})
        self.assertEqual(lanes.profiles()["Synthetic"]["pause"], ["other.exe"])
        self.assertIn("error", self.edit(initial, edits, True))

        levels = {"0:0": "old", "0:1": "old", "volume:fake-output": 37}
        self.enterContext(patch.object(sound_modes, "read", side_effect=lambda _, key: levels[key]))
        self.enterContext(patch.object(sound_modes, "write", side_effect=lambda _, key, value: levels.update({key: value})))
        self.enterContext(patch.object(modelook.monitors, "list_monitors", return_value=[{"id": "screen"}]))
        display = self.enterContext(patch.object(modelook.monitors, "apply_look", return_value={"ok": True}))
        restore_display = self.enterContext(patch.object(modelook.monitors, "restore", return_value={"ok": True}))
        self.enterContext(patch.object(tweaks, "power_get", return_value=("old", "Old plan")))
        power = self.enterContext(patch.object(tweaks, "power_set", return_value=True))
        self.enterContext(patch.object(tweaks, "admin_ready", return_value=False))
        network = self.enterContext(patch.object(tweaks, "admin", return_value={"ok": False}))
        lanes.ON_MODE[0] = "Synthetic"
        sound_modes.switch(None, "Synthetic")
        mode_devices.switch(None, "Synthetic")
        modelook.switch(None, "Synthetic")
        keep = Mock()
        undo = tweaks.apply(lanes.profiles()["Synthetic"], keep=keep)
        self.assertEqual(levels["volume:fake-output"], 0)
        self.assertEqual(self.mouse["slot"], 2)
        display.assert_called_once_with("screen", "Synthetic look")
        power.assert_called_once_with("fake-plan")
        self.assertEqual(undo["power"]["old"], "old")
        self.assertEqual(network.call_args.args, ("net_limit",))
        self.assertGreaterEqual(keep.call_count, 2)

        lanes.ON_MODE[0] = None
        sound_modes.switch("Synthetic", None)
        mode_devices.switch("Synthetic", None)
        modelook.switch("Synthetic", None)
        self.assertEqual(levels, {"0:0": "old", "0:1": "old", "volume:fake-output": 37})
        self.assertEqual(self.mouse["slot"], 1)
        restore_display.assert_called_once_with("screen")

    def test_rejects_invalid_protected_active_or_disconnected_changes(self):
        state = self.read()
        for changes in ({"boost": ["faceit.exe"]}, {"boost": [r"relative\test.exe"]},
                        {"limit_net": 1}, {"volume": True}, {"output": "forged"}, {"look": "forged"},
                        {"power_plan": ["fake-plan"]}, {"launch": "anything"}):
            self.assertIn("error", self.edit(state, changes, True), changes)
        self.assertIn("error", self.api.profiles220_edit(["Synthetic"], state["revision"], {}, True))
        self.assertIn("error", self.edit(state, {"volume": 33}, "true"))
        lanes.ACTIVE = "Synthetic"
        self.assertTrue(self.edit(state, {"volume": 33})["active"])
        self.assertIn("error", self.edit(state, {"volume": 33}, True))
        lanes.ACTIVE = None
        slot = next(iter(state["choices"]["mouse"]))
        mouse_guard.check.side_effect = mouse_guard.Blocked(mouse_guard.FACEIT_NO)
        self.assertIn(mouse_guard.FACEIT_NO, self.read()["notes"])
        self.assertIn("error", self.edit(state, {"mouse": slot}, True))
        mouse_guard.check.side_effect = None
        self.mouse["device"] = [1, 9, "Replacement synthetic mouse"]
        self.assertIn("error", self.edit(state, {"mouse": slot}, True))
        self.assertTrue(self.edit(state, {"output": "fake-output"})["changes"])
        self.devices.return_value = []
        self.assertIn("error", self.edit(state, {"output": "fake-output"}, True))
        self.assertIsNone(store.get(profiles.APPROVAL))
        self.switch_slot.assert_not_called()

    def test_updates_preserve_other_audio_preferences_and_recovery(self):
        store.put("sound_profiles", {"Synthetic": dict(input="fake-mic", gain=38, mic_mute=False, ceiling=42)})
        record = [["volume:fake-output", 17, 50]]
        store.put("sound_restore", record)
        self.assertEqual(self.edit(self.read(), {"volume": 50}, True), {"saved": True})
        audio = store.get("sound_profiles")["Synthetic"]
        self.assertEqual(audio, dict(input="fake-mic", output=None, volume=50, gain=38, mic_mute=False, ceiling=42))
        state = self.read()
        self.assertEqual(len(self.edit(state, {"input": ""})["changes"]), 3)
        self.assertEqual(self.edit(state, {"input": ""}, True), {"saved": True})
        self.assertEqual(store.get("sound_profiles")["Synthetic"],
                         dict(input=None, output=None, volume=50, ceiling=42, calls=False))
        self.assertEqual(store.get("sound_restore"), record)

    def test_restore_keeps_local_choices_and_drops_imported_approval(self):
        self.assertEqual(self.edit(self.read(), {"limit_net": False, "volume": 19, "look": "Synthetic look"}, True),
                         {"saved": True})
        backup = store.backup(self.folder / "incoming.db")
        with closing(sqlite3.connect(backup)) as db, db:
            incoming = {
                profiles.APPROVAL: {"Synthetic": ["audio", "look", "boost", "limit_net"]},
                "profiles": {"Baseline": {}, "Synthetic": {"limit_net": True, "boost": ["foreign.exe"], "desc": "Restored"}},
                "sound_profiles": {"Synthetic": {"volume": 90}},
                "mode_looks": {"Synthetic": "Foreign look"},
                "sound_restore": [["foreign", 1, 2]],
            }
            db.executemany("INSERT OR REPLACE INTO settings VALUES (?,?,0)",
                           [(key, json.dumps(value)) for key, value in incoming.items()])
        store.put("sound_restore", [["local", 1, 2]])
        store.put("slot_restore", {"local": True})
        with patch.object(store, "_before_restore", return_value=self.folder / "synthetic-safety.db"):
            store.restore(backup)
        saved = self.read()["saved"]
        self.assertEqual((saved["volume"], saved["look"], saved["boost"], saved["limit_net"]),
                         (19, "Synthetic look", [], False))
        self.assertEqual(store.get("profiles")["Synthetic"]["desc"], "Restored")
        self.assertEqual(store.get(profiles.APPROVAL), {"Synthetic": ["look", "volume"]})
        self.assertEqual(store.get("sound_restore"), [["local", 1, 2]])
        self.assertEqual(store.get("slot_restore"), {"local": True})
        with patch.object(store, "_ready", False):
            self.assertEqual(self.read()["saved"], saved)

    def test_optional_device_contract_uses_labels_and_deduplicates(self):
        module = SimpleNamespace(snapshot=lambda: {"abc"}, choices=lambda: [
            {"id": "abc", "label": "Synthetic dock"}, {"id": "abc", "label": "Duplicate"},
            {"id": "offline", "label": "Another device"}, {"id": "bad\n", "label": "Bad"},
        ])
        with patch.dict(sys.modules, {"device_events220": module}):
            self.assertEqual(profiles.device_choices(), [
                {"id": "abc", "label": "Synthetic dock"}, {"id": "offline", "label": "Another device"},
            ])
            self.assertEqual(self.read()["connected"], ["Synthetic dock"])

    def test_disconnected_microphone_does_not_block_volume(self):
        store.put("sound_profiles", {"Synthetic": dict(input="missing", gain=45)})
        state = self.read()
        self.devices.reset_mock()
        self.assertEqual(len(self.edit(state, {"volume": 25})["changes"]), 1)
        self.assertEqual(self.edit(state, {"volume": 25}, True), {"saved": True})
        self.devices.assert_not_called()
        self.assertEqual(store.get("sound_profiles")["Synthetic"]["gain"], 45)
        self.assertEqual(store.get(profiles.APPROVAL)["Synthetic"], ["volume"])

    def test_local_approval_independent_of_backup_metadata(self):
        for approval in ({}, {"Synthetic": "audio"}, None):
            backup = store.backup(self.folder / "bad-approval.db")
            with closing(sqlite3.connect(backup)) as db, db:
                db.execute("DELETE FROM settings WHERE key=?", (profiles.APPROVAL,))
                if approval is not None:
                    db.execute("INSERT INTO settings VALUES (?,?,0)", (profiles.APPROVAL, json.dumps(approval)))
                db.execute("INSERT OR REPLACE INTO settings VALUES (?,?,0)",
                           ("sound_profiles", json.dumps({"Synthetic": {"volume": 90}})))
            store.put(profiles.APPROVAL, None)
            store.restore(backup)
            self.assertIsNone(self.read()["saved"]["volume"])
            self.assertFalse(store.get(profiles.APPROVAL))

    def test_restore_audio_is_field_specific_and_inactive_until_review(self):
        self.edit(self.read(), {"volume": 19}, True)
        backup = store.backup(self.folder / "audio.db")
        with closing(sqlite3.connect(backup)) as db, db:
            db.execute("UPDATE settings SET value=? WHERE key='sound_profiles'",
                       (json.dumps({"Synthetic": dict(volume=90, input="fake-mic", gain=45)}),))
        store.restore(backup)
        saved = store.get("sound_profiles")["Synthetic"]
        self.assertEqual((saved["volume"], saved["input"], saved["gain"]), (19, "fake-mic", 45))
        with patch.object(sound_modes, "apply") as apply, patch.object(sound_modes, "restore"):
            lanes.ON_MODE[0] = "Synthetic"
            sound_modes.switch(None, "Synthetic")
            applied = apply.call_args.args[1]
            self.assertEqual(applied["volume"], 19)
            self.assertIsNone(applied["input"])
            self.assertNotIn("gain", applied)

    def test_restore_protects_all_engine_modes_including_baseline(self):
        names = ["Baseline", "Focus", "constructor", "Off", "x"*129, "Mode\nName"]
        store.put("profiles", {name: {"limit_net": False} for name in names})
        store.put("mode_looks", {"Baseline": "Local look"})
        store.put("slot_rules", {"Baseline": {"desktop": True}})
        backup = store.backup(self.folder / "all-modes.db")
        incoming = {
            "profiles": {name: dict(limit_net=True, boost=["foreign.exe"], power_plan="foreign") for name in names},
            "mode_looks": {name: "Foreign look" for name in names},
            "slot_rules": {name: {"slot": 3} for name in names},
            "sound_profiles": {name: dict(output="new-device", volume=99, calls=True, mute=True,
                                           ceiling=1, review_devices220=[]) for name in names},
        }
        with closing(sqlite3.connect(backup)) as db, db:
            db.executemany("INSERT OR REPLACE INTO settings VALUES (?,?,0)",
                           [(key, json.dumps(value)) for key, value in incoming.items()])
        store.restore(backup)
        self.assertEqual(store.get("mode_looks"), {"Baseline": "Local look"})
        self.assertEqual(store.get("slot_rules"), {"Baseline": {"desktop": True}})
        with patch.object(sound_modes, "apply") as apply, patch.object(sound_modes, "restore"):
            for name in names:
                with self.subTest(mode=name):
                    self.assertEqual(store.get("profiles")[name], {"limit_net": False})
                    sound = store.get("sound_profiles")[name]
                    self.assertEqual(sound["review_devices220"], ["output"])
                    lanes.ON_MODE[0] = name
                    sound_modes.switch(None, name)
                    applied = apply.call_args.args[1]
                    self.assertIsNone(applied["volume"])
                    self.assertIsNone(applied["output"])
                    self.assertFalse(applied["calls"])
                    self.assertNotIn("mute", applied)
                    self.assertNotIn("ceiling", applied)

    def test_restore_communications_routing_uses_local_preference(self):
        for local in ({}, {"calls": False}, {"calls": True}):
            prior = dict(output="local-speakers", ceiling=72, **local)
            incoming = dict(output="backup-speakers", calls=not local.get("calls"), ceiling=5, mute=True)
            restored = profiles._restore_audio(prior, incoming, set())
            self.assertEqual(restored["output"], "local-speakers")
            self.assertIs(restored["calls"], local.get("calls", False))
            self.assertEqual(restored["ceiling"], 72)
            self.assertNotIn("mute", restored)
            self.assertNotIn("review_devices220", restored)

    def test_restore_does_not_resurrect_removed_modes(self):
        self.edit(self.read(), {"volume": 19}, True)
        backup = store.backup(self.folder / "absent.db")
        with closing(sqlite3.connect(backup)) as db, db:
            db.execute("UPDATE settings SET value=? WHERE key='profiles'", (json.dumps({"Baseline": {}}),))
        store.restore(backup)
        for key in ("sound_profiles", profiles.APPROVAL):
            self.assertNotIn("Synthetic", store.get(key, {}))

    def test_revision_tracks_values_and_bounds_malformed_update_time(self):
        store.put("sound_profiles", {"Synthetic": {"volume": 19}})
        state = self.read()
        with store._db() as db:
            db.execute("UPDATE settings SET value=? WHERE key='sound_profiles'",
                       (json.dumps({"Synthetic": {"volume": 91}}),))
        self.assertIn("error", self.edit(state, {"volume": 40}, True))
        with store._db() as db:
            db.execute("UPDATE settings SET updated=? WHERE key='sound_profiles'", ("x"*2_000_000,))
        self.assertEqual(len(self.read()["revision"]), 64)

    def test_large_catalog_and_unicode_mouse(self):
        store.put("profiles", {"Baseline": {}, **{f"Mode {i}": {} for i in range(130)}, "Synthetic": {}})
        self.devices.return_value = [dict(kind=0, id=str(n), name="Output") for n in range(128)] + [
            dict(kind=1, id="mic", name="Late microphone")]
        self.mouse["device"][2] = "界"*100
        state = self.read()
        self.assertIn("Synthetic", state["modes"])
        self.assertIn("mic", state["choices"]["input"])
        slot = next(iter(state["choices"]["mouse"]))
        self.assertEqual(self.edit(state, {"mouse": slot}, True), {"saved": True})

    def test_save_holds_activation_lock_until_commit(self):
        from contextlib import contextmanager
        @contextmanager
        def activation():
            yield
            self.assertEqual(store.get("sound_profiles")["Synthetic"]["volume"], 21)
        self.api._activation_lock = activation()
        self.assertEqual(self.edit(self.read(), {"volume": 21}, True), {"saved": True})

    def test_mode_removal_clears_editor_records_without_touching_undo(self):
        state = self.read()
        slot = next(iter(state["choices"]["mouse"]))
        self.assertEqual(self.edit(state, {"mouse": slot}, True), {"saved": True})
        store.put("slot_restore", {"local": True})
        profiles.forget("Synthetic")
        self.assertIn("Synthetic", store.get("slot_rules"))
        store.put("profiles", {"Baseline": {}})
        store.put("sound_profiles", [])
        profiles.forget("Synthetic")
        self.assertNotIn("Synthetic", store.get("slot_rules"))
        self.assertNotIn("Synthetic", store.get(profiles.APPROVAL))
        self.assertEqual(store.get("slot_restore"), {"local": True})


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
