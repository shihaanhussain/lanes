"""Only synthetic entries, checked-file stamps, process lists and elapsed times."""
import ast
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from startup_delay import candidate, DelaySchedule, MAX_APPS, MAX_SECONDS


def entry(name="Notes", path=r"C:\Apps\Notes.exe"):
    return dict(id=f"HKCU|Run|{name}", name=name, command=path, admin=False,
                locked=False, on=False, where="You")


def stamp(number=1):
    return [9, 0, number, 2500, 1000, "a" * 64]


def constants(module, names):
    # Check policy drift without importing the Windows app or querying this computer.
    tree = ast.parse((ROOT / module).read_text(encoding="utf-8-sig"))
    found = {target.id: ast.literal_eval(node.value) for node in tree.body
             if isinstance(node, ast.Assign) for target in node.targets
             if isinstance(target, ast.Name) and target.id in names}
    return [prefix for key in names for prefix in found[key]]


class Eligibility(unittest.TestCase):
    def test_accepts_current_user_run_and_startup_folder_executables(self):
        self.assertEqual(candidate(entry()), r"C:\Apps\Notes.exe")
        path = r"D:\Program Files\Desk App\Desk.EXE"
        self.assertEqual(candidate(entry(path=f'"{path}"')), path)
        folder = r"C:\Example\Microsoft\Windows\Start Menu\Programs\Startup\Desk App.exe"
        row = dict(entry("Desk App", folder), id="HKCU|StartupFolder|Desk App.exe",
                   where="You · Startup folder")
        self.assertEqual(candidate(row), folder)
        with self.assertRaises(ValueError):
            candidate(dict(row, command=folder.replace("App.exe", "App2.exe")))

    def test_refuses_missing_flags_enabled_locked_admin_or_mismatched_entries(self):
        row = entry()
        for key in ("locked", "admin", "on", "name", "command", "id"):
            with self.subTest(missing=key), self.assertRaises(ValueError):
                candidate({k: v for k, v in row.items() if k != key})
        for change in (dict(on=True), dict(locked=True), dict(admin=True), dict(locked=0),
                       dict(on=None), dict(admin=""), dict(name="New"), dict(id="HKCU|Run32|Notes"),
                       dict(id="HKLM|Run|Notes"), dict(id="HKLM|StartupFolder|Notes.exe")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                candidate(dict(row, **change))

    def test_rejects_protected_names_and_paths_even_with_incorrect_lock_flag(self):
        for prefix in constants("startup.py", ["LOCKED"]):
            with self.subTest(token=prefix), self.assertRaises(ValueError):
                candidate(entry("Test " + prefix.upper()))
        for prefix in constants("lanes.py", ["ANTICHEAT", "NEVER_TOUCH"]):
            with self.subTest(token=prefix), self.assertRaises(ValueError):
                candidate(entry(path=rf'"C:\Apps\{prefix.upper()}Service.exe"'))
        for path in [r"C:\Windows\Media.exe", r"C:\Tools\PowerShell.exe", r"D:\Apps\LANES.exe",
                     r"C:\Apps\Riot Games\Neutral.exe", r"C:\Tools\GameGuard\Neutral.exe"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                candidate(entry(path=f'"{path}"'))

    def test_no_arguments_links_protocols_expansions_relative_or_ambiguous_paths(self):
        for path in [None, "", "x.exe", r"C:x.exe", r"\x.exe", r"\\server\share\x.exe",
                     r"\\?\C:\Apps\x.exe", r"C:\Apps\..\x.exe", r"C:\.\x.exe", r"C:\bad.\x.exe",
                     r"C:\nul\x.exe", "C:\\Apps\\" + "X" * 241 + ".exe", r"C:\App:X.exe",
                     r"C:\Apps\%USERNAME%.exe", r"C:\A*.exe", "https://example.invalid/App.exe",
                     r"C:\Apps\Tool.lnk", r"C:\x.url", r"C:\x.cmd", r"C:\x.bat", r"C:\x.ps1",
                     r"C:\Unquoted App.exe", r'"C:\x.exe" --open', r"C:\x.exe -run.exe",
                     r'"C:\x.exe" "D:\two.exe"', r'"C:\x.exe', "C:\\x.exe\n"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                candidate(entry(path=path))


class Scheduling(unittest.TestCase):
    def setUp(self):
        self.row = entry()
        self.key = self.row["id"]
        self.path = self.row["command"]
        self.data = dict(rows=[self.row], selected={self.key: 60}, verified={self.path: stamp()})

    def test_opt_in_only_and_bounds(self):
        self.assertEqual(DelaySchedule([self.row], {}, {}).preview(), [])
        for value in (0, -1, True, "5", 0.5, MAX_SECONDS + 1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                DelaySchedule(**dict(self.data, selected={self.key: value}))
        for selected in (None, [], {"unknown": 10}, {None: 1},
                         {str(i): 1 for i in range(MAX_APPS + 1)}):
            with self.subTest(selected=selected), self.assertRaises(ValueError):
                DelaySchedule(**dict(self.data, selected=selected))
        for value in (False, -1, 1.9, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                DelaySchedule(**self.data).preview(value)

    def test_preview_is_sorted_read_only_and_expiry_is_once_per_app(self):
        rows = [entry(n, rf"C:\Apps\{n}.exe") for n in ("Z", "Y", "X")]
        data = dict(rows=rows + [self.row], selected={r["id"]: t for r, t in zip(rows, (MAX_SECONDS, 1, 1))},
                    verified={r["command"]: stamp(i) for i, r in enumerate(rows, start=1)})
        schedule = DelaySchedule(**data)
        preview = schedule.preview(3)
        self.assertEqual([(r["name"], r["remaining_s"]) for r in preview],
                         [("X", 0), ("Y", 0), ("Z", MAX_SECONDS - 3)])
        self.assertNotIn("C:\\", repr(preview))
        preview.clear()
        self.assertEqual(schedule.take_due(0, running=None, **data), [])
        results = schedule.take_due(1, running={"Y.EXE": [99]}, **data)
        self.assertEqual([(r["name"], r["state"]) for r in results],
                         [("X", "due"), ("Y", "already_running")])
        self.assertEqual(schedule.take_due(1, running={}, **data), [])
        late = schedule.take_due(MAX_SECONDS + 5, running=[], **data)
        self.assertEqual([(r["name"], r["state"]) for r in late], [("Z", "due")])
        self.assertEqual(schedule.preview(), [])

    def test_refuses_unverified_or_ambiguous_selection(self):
        for bad in [None, [], True, [9, 0, 0, 1, 1, "a"*64], [True, *stamp()[1:]], [*stamp()[:5], ""]]:
            with self.subTest(stamp=bad), self.assertRaises(ValueError):
                DelaySchedule(**dict(self.data, verified={self.path: bad}))
        for other, identity in ((entry("Second", r"D:\notes.EXE"), 2),
                                (entry("Third", r"D:\other.exe"), 1)):
            with self.assertRaises(ValueError):
                DelaySchedule([self.row, other], {self.key: 1, other["id"]: 10},
                              {self.path: stamp(), other["command"]: stamp(identity)})

    def test_rechecks_current_selection_entry_and_file_identity(self):
        replacement = r"C:\Apps\Other.exe"
        for changed in (dict(rows=[]), dict(rows=None), dict(rows=[self.row, entry("NOTES")]),
                        dict(rows=[dict(self.row, on=True)]), dict(rows=[dict(self.row, locked=True)]),
                        dict(rows=[entry(path=replacement)], verified={replacement: stamp()}),
                        dict(selected={}), dict(selected={self.key: 30}), dict(verified={}),
                        dict(verified={self.path: stamp(2)})):
            with self.subTest(changed=changed):
                schedule = DelaySchedule(**self.data)
                result = schedule.take_due(60, running=[], **dict(self.data, **changed))
                self.assertEqual(result[0]["state"], "stale")
                self.assertEqual(schedule.take_due(61, running=[], **self.data), [])
        schedule = DelaySchedule(**self.data)
        self.data["verified"][self.path][-1] = "b" * 64
        self.assertEqual(schedule.take_due(60, running=[], **self.data)[0]["state"], "stale")

    def test_running_or_unavailable_scan_is_a_final_skip(self):
        for running, expected in [([r"D:\Other\Notes.EXE"], "already_running"), (None, "unavailable"),
                                  ([""], "unavailable"), ("notes.exe", "unavailable")]:
            with self.subTest(running=running):
                schedule = DelaySchedule(**self.data)
                self.assertEqual(schedule.take_due(60, running=running, **self.data)[0]["state"], expected)
                self.assertEqual(schedule.take_due(61, running=[], **self.data), [])


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
