"""App rules and their engine integration against a temporary profile and fake Windows adapters."""
from contextlib import ExitStack
import ctypes
import os
from pathlib import Path
import runpy
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))
scratch = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["LANES_HOME"] = scratch.name
os.environ["LANES_DB"] = str(Path(scratch.name) / "profile.db")

import lanes
import graphics_pref
import rules210
import store


def processes(*apps):
    return {pid: (name, 0, 0) for pid, name in enumerate(("System", *apps), 4)}


class RulesTests(unittest.TestCase):
    def setUp(self):
        store.delete(rules210.KEY)
        self.rules = rules210.Rules()
        self.profiles = {"Code": {"trigger": []}, "Gaming": {"trigger": ["other-game.exe"]}, "Music": {"trigger": []}}

    def test_opt_in_and_persistence(self):
        snapshot = Mock(return_value=processes("Example.EXE"))
        self.assertFalse(self.rules.enabled())
        self.rules.save(self.profiles, "Example.EXE", "Code", False)
        self.assertEqual(self.rules.match(self.profiles, snapshot), (None, {}))
        snapshot.assert_not_called()
        self.rules.save(self.profiles, "example.exe", "Code", True, "Example.EXE")
        self.assertEqual(rules210.Rules().match(self.profiles, snapshot)[0], ("example.exe", "Code"))
        self.assertEqual(self.rules.match(self.profiles, snapshot)[0], ("example.exe", "Code"))
        self.rules.save(self.profiles, "example.exe", "Code", False, "example.exe")
        self.assertEqual(self.rules.match(self.profiles, snapshot), (None, {}))
        self.assertEqual(snapshot.call_count, 2)
        self.rules.remove("EXAMPLE.EXE")
        self.assertEqual(rules210.Rules().state(self.profiles)["rules"], [])

    def test_conflicts_last_instance_and_failed_read(self):
        self.rules.save(self.profiles, "first.exe", "Code", True)
        self.rules.save(self.profiles, "second.exe", "Music", True)
        self.rules.save(self.profiles, "renamed.exe", "Code", True, "first.exe")
        snapshot = Mock(side_effect=[processes("second.exe"), processes("renamed.exe", "second.exe", "second.exe"),
                                     processes("renamed.exe", "second.exe"), {}, OSError(),
                                     processes("renamed.exe"), processes()])
        matches = [self.rules.match(self.profiles, snapshot)[0] for _ in range(7)]
        self.assertEqual(matches, [("second.exe", "Music")] * 5 + [("renamed.exe", "Code"), None])
        both = lambda: processes("second.exe", "renamed.exe")
        self.assertEqual(self.rules.match(self.profiles, both)[0], ("renamed.exe", "Code"))
        del self.profiles["Code"]
        self.assertEqual(self.rules.match(self.profiles, both)[0], ("second.exe", "Music"))
        self.assertFalse(self.rules.state(self.profiles)["rules"][0]["available"])

    def test_dotted_exe_unicode_case_and_existing_mode(self):
        mode = "Work (quiet)"
        self.profiles[mode] = {"trigger": []}
        self.assertIn(mode, self.rules.state(self.profiles)["modes"])
        self.rules.save(self.profiles, ".\u03a3.exe", mode, True)
        self.assertEqual(self.rules.match(self.profiles, lambda: processes(".\u03c2.EXE"))[0],
                         (".\u03c3.exe", mode))

    def test_ambiguous_and_oversized_records_cannot_opt_in(self):
        store.put(rules210.KEY, [dict(exe="app.exe", mode="Code", enabled=True),
                                 dict(exe="APP.EXE", mode="Code", enabled=False),
                                 dict(exe="App.exe", mode="Music", enabled=True)])
        self.assertFalse(self.rules.enabled())
        store.put(rules210.KEY, [dict(exe="app.exe", mode="Code", enabled=True,
                                      extra="x" * rules210.MAX_BYTES)])
        with patch.object(rules210.json, "loads", side_effect=AssertionError("oversized JSON decoded")):
            self.assertFalse(rules210.Rules().enabled())

    def test_backup_does_not_import_or_replace_automation_consent(self):
        self.rules.save(self.profiles, "old.exe", "Code", True)
        backup = store.backup(Path(scratch.name) / "replace.db")
        self.rules.remove("old.exe")
        self.rules.save(self.profiles, "current.exe", "Music", False)
        store.restore(backup)
        restarted = rules210.Rules()
        self.assertEqual(restarted.state(self.profiles), self.rules.state(self.profiles))
        self.assertFalse(restarted.enabled())

    def test_missing_snapshot_expires_and_can_recover(self):
        self.rules.save(self.profiles, "work.exe", "Code", True)
        snapshot = Mock(side_effect=[processes("work.exe"), OSError(), OSError(), OSError(), processes("work.exe")])
        match = ("work.exe", "Code")
        self.assertEqual([self.rules.match(self.profiles, snapshot)[0] for _ in range(5)],
                         [match, match, match, None, match])

    def test_validation_and_capacity(self):
        for exe in (None, [], True, "C:\\test.exe", "dir/test.exe", "a.exe?", "x\n.exe", "x.bat", "a" * 252 + ".exe"):
            with self.subTest(exe=exe), self.assertRaises(ValueError):
                self.rules.save(self.profiles, exe, "Code", True)
        for mode in (None, [], "../Code", "__proto__", "Unknown", "a" * 33):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                self.rules.save(self.profiles, "test.exe", mode, True)
        for value in (None, 0, 1, "false", {}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.rules.save(self.profiles, "test.exe", "Code", value)
        for index in range(rules210.LIMIT):
            self.rules.save(self.profiles, f"app{index}.exe", "Code", True)
        with self.assertRaises(ValueError):
            self.rules.save(self.profiles, "APP0.EXE", "Music", True)
        with self.assertRaises(ValueError):
            self.rules.save(self.profiles, "extra.exe", "Music", True)
        self.rules.save(self.profiles, "extra.exe", "Music", False, "app0.exe")
        self.assertEqual(len(self.rules.state(self.profiles)["rules"]), rules210.LIMIT)

    def test_failed_store_write_does_not_change_live_rules(self):
        self.rules.save(self.profiles, "app.exe", "Code", True)
        with patch.object(store, "put", side_effect=OSError), self.assertRaises(OSError):
            self.rules.save(self.profiles, "app.exe", "Music", False, "app.exe")
        self.assertEqual(self.rules.match(self.profiles, lambda: processes("app.exe"))[0], ("app.exe", "Code"))

    def test_snapshot_is_scoped_to_this_windows_session(self):
        table = bytearray(320)
        for offset, size, pid, session in ((0, 160, 20, 2), (160, 0, 21, 3)):
            struct.pack_into("<I", table, offset, size)
            struct.pack_into("<Q", table, offset + 80, pid)
            struct.pack_into("<I", table, offset + 100, session)

        def query(_, buffer, *_args):
            ctypes.memmove(buffer, bytes(table), len(table))
            return 0

        ntdll = SimpleNamespace(NtQuerySystemInformation=query)
        with patch.object(lanes.ctypes, "windll", SimpleNamespace(ntdll=ntdll)), patch.object(lanes, "_session", return_value=2):
            self.assertEqual(set(lanes._snapshot()), {20, 21})
            self.assertEqual(set(lanes._rules210_snapshot()), {20})

    def test_desktop_bridge(self):
        api = runpy.run_path(str(SOURCE / "lanes_app.pyw"))["API"]
        self.assertEqual(api.rules210_state()["rules"], [])
        self.assertFalse(api.rules210_state()["running"])
        self.assertIn("error", api.rules210_save("https:x.exe", "Gaming", True))
        result = api.rules210_save("VALORANT-Win64-Shipping.exe", "Gaming", True)
        self.assertEqual(result["rules"], [dict(exe="valorant-win64-shipping.exe", enabled=True,
                                                mode="Gaming", available=True)])
        self.assertEqual(api.rules210_remove("VALORANT-Win64-Shipping.exe")["rules"], [])

    def test_engine_lifecycle(self):
        self.rules.save(self.profiles, "play.exe", "Gaming", False)
        self.rules.save(self.profiles, "work.exe", "Code", False)
        frames = iter([
            (None, processes("play.exe")),                 # no scans before opt-in
            (None, processes("play.exe")),                 # explicit trigger replaces manual trigger
            (None, processes("play.exe", "work.exe")),    # keep the winner through a conflict
            (None, {}),                                     # failed snapshot holds the mode
            ("Music", processes("play.exe", "work.exe")), # manual mode takes over
            (None, processes("work.exe")),                 # next eligible rule takes over
            (None, processes()),                            # exit restores the previous settings
            (None, processes("play.exe")),                 # relaunch starts a new session
        ])
        self._exercise_engine(frames, lifecycle=True)

    def test_same_mode_handoff_and_manual_override(self):
        self.rules.save(self.profiles, "a.exe", "Code", True)
        self.rules.save(self.profiles, "b.exe", "Code", True)
        windows = self._exercise_engine(iter([
            (None, processes("a.exe", "b.exe")), (None, processes("b.exe")),
            ("Code", processes("b.exe")), (None, processes("b.exe")),
            (None, {}), (None, {}), (None, {}), (None, {}),
        ]))
        self.assertEqual(windows.apply.call_count, 4)
        self.assertEqual(windows.undo.call_count, 4)
        self.assertEqual(windows.changes, [call(None, "Code"), call("Code", None)])

    def test_rule_or_manual_change_after_match_blocks_start(self):
        self.rules.save(self.profiles, "app.exe", "Code", True)
        original = self.rules.match

        def stale(*args):
            result = original(*args)
            if self.rules.enabled():
                self.rules.remove("app.exe")
            return result

        def manual(*args):
            result = original(*args)
            lanes.ACTIVE = "Music"
            return result

        for change in (manual, stale):
            with patch.object(self.rules, "match", side_effect=change):
                windows = self._exercise_engine(iter([(None, processes("app.exe"))]))
                windows.apply.assert_not_called()

    def _exercise_engine(self, frames, lifecycle=False):
        snapshots = Mock()
        stop = Mock()
        tick = 0

        def advance():
            nonlocal tick
            try:
                active, rows = next(frames)
            except StopIteration:
                return True
            lanes.ACTIVE = active
            snapshots.return_value = rows
            if lifecycle and tick == 1:
                self.rules.save(self.profiles, "play.exe", "Gaming", True, "play.exe")
                self.rules.save(self.profiles, "work.exe", "Code", True, "work.exe")
            tick += 1
            return False

        stop.is_set.side_effect = advance
        windows = Mock()
        windows.undo.return_value = []
        windows.without.side_effect = lambda profile, _: profile
        vm = SimpleNamespace(available=2 * lanes.GB, used=lanes.GB)
        with ExitStack() as patches:
            for name, replacement in dict(
                ACTIVE=None, STOP=stop, FOCUS=Mock(is_set=lambda: False), tweaks=windows,
                profiles=lambda: self.profiles, by_name=dict, _snapshot=snapshots, _session=lambda _: 2,
                load=lambda *_: {}, save=Mock(), keep_watched=Mock(), mode_changed=Mock(), _retry_mouse=Mock(),
                pause=Mock(return_value={}), resume=Mock(return_value=[]), named_pids=Mock(return_value=set()),
                raise_priorities=Mock(), restore_priority=Mock(), game_mouse=Mock(return_value=None),
                mouse=Mock(), gpu_now=Mock(return_value=None), front_pid=Mock(return_value=None),
                track_heat=Mock(), queue_read=list, log=Mock(), auto_games=Mock(),
            ).items():
                patches.enter_context(patch.object(lanes, name, replacement))
            patches.enter_context(patch.object(lanes.psutil, "virtual_memory", return_value=vm))
            patches.enter_context(patch.object(lanes.psutil, "cpu_percent", return_value=0))
            graphics = patches.enter_context(patch.object(graphics_pref, "match", return_value=None))
            lanes.loop([], set(), {}, {}, self.rules)
            lanes.log.assert_not_called()
            if not lifecycle:
                windows.changes = lanes.mode_changed.call_args_list
                return windows
            self.assertEqual(lanes.mode_changed.call_args_list, [call(None, "Gaming"), call("Gaming", "Music"),
                             call("Music", "Code"), call("Code", None), call(None, "Gaming")])
            lanes.auto_games.assert_not_called()
            lanes.log.assert_not_called()
            self.assertIn(call(set(), skip=["play.exe", *lanes.CLOUD_SYNC]), lanes.pause.call_args_list)
            self.assertTrue(all(list(args[0]) == ["play.exe"] for args, _ in graphics.call_args_list))
        self.assertEqual(snapshots.call_args_list, [call(session=2)] * 6)
        self.assertEqual(windows.apply.call_count, 4)
        self.assertEqual(windows.undo.call_count, 4)  # includes Stop while the relaunched app still runs


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
