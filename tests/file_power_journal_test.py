"""Synthetic SQLite copy journal checks, isolated from the installed profile."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
KEY = "file_power_part"


def record(index):
    return dict(src=fr"C:\photos\image{index}.png", dest=fr"D:\copies\image{index}.png",
                name=f".lanes-{index:032x}.part", stamp=[1, index, 500, 120], id=[2, index])


class JournalChecks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="lanes-journal-")
        self.addCleanup(folder.cleanup)
        db = Path(folder.name) / "trial.db"
        env = patch.dict(os.environ, LANES_HOME=folder.name, LANES_DB=str(db))
        env.start()
        self.addCleanup(env.stop)
        import file_power_journal as journal
        self.journal = journal
        self.store = journal.store
        local = patch.multiple(self.store, HOME=db.parent, DB=db, _ready=False)
        local.start()
        self.addCleanup(local.stop)

    def find(self, row):
        return self.journal.lookup(Path(row["src"]), Path(row["dest"]), row["stamp"])

    def test_legacy_interleaving(self):
        first, second = record(1), record(2)
        self.store.put(KEY, second)
        self.assertEqual(self.find(second), second)
        self.assertEqual(self.find(first), {})
        self.journal.remember(first)
        self.assertEqual(self.find(first), first)
        self.assertEqual(self.find(second), second)
        self.journal.forget(first)
        self.assertEqual(self.store.get(KEY), second)
        self.journal.forget(second)
        self.assertIsNone(self.store.get(KEY))

    def test_versions_and_delayed_forget(self):
        a, b = record(3), record(4)
        revised = dict(a, stamp=[1, 3, 501, 121], name=b["name"], id=b["id"])
        replacement = dict(a, name=record(5)["name"], id=[2, 5])
        other_dest = dict(record(6), src=a["src"], stamp=a["stamp"])
        other_src = dict(record(7), dest=a["dest"], stamp=a["stamp"])
        for row in [a, revised, other_dest, other_src]:
            self.journal.remember(row)
        with self.assertRaises(ValueError):
            self.journal.remember(replacement)
        self.assertEqual(self.find(a), a)
        self.journal.remember(replacement, previous=a)
        self.journal.forget(a)
        for row in [revised, replacement, other_dest, other_src]:
            self.assertEqual(self.find(row), row)
            self.journal.forget(row)
        self.assertIsNone(self.store.get(KEY))

    def test_concurrent_writers(self):
        rows = [record(i) for i in range(20)]
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(self.journal.remember, rows))
            list(pool.map(self.journal.forget, rows[::2]))
        for i, row in enumerate(rows):
            self.assertEqual(self.find(row), row if i % 2 else {})

    def test_volume_swap_and_nested_partial(self):
        item = record(9)
        original = dict(folder=r"D:\copies", folder_id=[2, 12])
        replacement = dict(original, folder_id=[3, 12])
        self.journal.remember(item)
        self.journal.check_pair(original)
        with self.assertRaisesRegex(ValueError, "replaced"):
            self.journal.check_pair(replacement)
        with self.assertRaisesRegex(ValueError, "replaced"):
            self.journal.check_pair(dict(original, source=r"C:\photos", source_id=[4, 11]))
        self.assertEqual(self.find(item), item)
        nested = dict(record(8), dest=r"D:\copies\photos\2026\image8.png", **original)
        self.journal.remember(nested)
        self.journal.check_pair(original)
        with self.assertRaisesRegex(ValueError, "replaced"):
            self.journal.check_pair(dict(folder=r"D:\COPIES", folder_id=[2, 13]))
        self.journal.check_pair(dict(folder=r"D:\copies-other", folder_id=[3, 13]))
        self.assertEqual(self.find(nested), nested)

    def test_partial_parent_binding_and_legacy_rows(self):
        plan = dict(folder=r"D:\copies", folder_id=[2, 12], source=r"C:\photos", source_id=[1, 22])
        item = dict(record(14), dest=r"D:\copies\Sub\item.png", folder=plan["folder"], folder_id=plan["folder_id"])
        self.journal.remember(item)
        self.assertEqual(self.journal.check_pair(plan), {})
        upgraded = dict(item, parent_id=[2, 23])
        self.journal.remember(upgraded, previous=item)
        self.assertEqual(self.journal.check_pair(plan), {Path(r"D:\copies\SUB"): [2, 23]})
        self.assertEqual(self.journal.check_pair(dict(plan, source=r"C:\other")), {})
        for bad in (None, [True, 1], [-1, 2], [3], "bad"):
            with self.assertRaises(ValueError):
                self.journal.remember(dict(item, parent_id=bad), previous=upgraded)
        self.assertEqual(self.find(upgraded), upgraded)

    def test_windows_case_identity_and_duplicate_refusal(self):
        item = record(9)
        variant = dict(item, src=item["src"].upper(), dest=item["dest"].upper())
        self.journal.remember(item)
        self.assertEqual(self.find(variant), item)
        with self.assertRaises(ValueError):
            self.journal.remember(variant)
        malformed = {"version": 1, "rows": [item, variant]}
        self.store.put(KEY, malformed)
        with self.assertRaises(ValueError):
            self.find(item)
        self.assertEqual(self.store.get(KEY), malformed)

    def test_invalid_preserved(self):
        row = record(10)
        for data in [[], "oops", dict(row, id=[True, 1]), dict(row, name="../other.part"),
                     dict(row, folder=r"D:\copies"), dict(row, folder_id=[1, 2]),
                     dict(row, folder=r"D:\copies", folder_id=[1, True]),
                     dict(row, folder=r"D:\different", folder_id=[1, 2]),
                     dict(row, stamp=[1, 2]), {"version": 1, "rows": [row, row]},
                     {"version": 2, "rows": [row]}, {"version": 1, "rows": [row, None]}]:
            with self.subTest(data=data):
                self.store.put(KEY, data)
                for action in (self.find, self.journal.remember, self.journal.forget):
                    with self.assertRaises(ValueError):
                        action(row)
                self.assertEqual(self.store.get(KEY), data)

    def test_unreadable_json_never_overwritten(self):
        for raw in ('{"src":', '{"version":1,"rows":[],"rows":[]}'):
            with self.store._db() as db:
                db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?, 0)", (KEY, raw))
            with self.assertRaises(ValueError):
                self.journal.remember(record(1))
            with self.store._db() as db:
                self.assertEqual(db.execute("SELECT value FROM settings WHERE key=?", (KEY,)).fetchone(), (raw,))


if __name__ == "__main__":
    unittest.main()
