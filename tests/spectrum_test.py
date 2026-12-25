"""Synthetic test of the Lenovo per-key keyboard brightness protocol."""
import sys, unittest
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
import spectrum as sp, store


class SpectrumTest(unittest.TestCase):
    def setUp(self):
        store.delete("spectrum_undo")

    def test_report_layout(self):
        r = sp._report(sp.OP_SET, 5)
        self.assertEqual(len(r.raw), 960)
        self.assertEqual(r.raw[:5], bytes([7, 0xCE, 0xC0, 3, 5]))
        self.assertEqual(sp._report(sp.OP_GET).raw[:5], bytes([7, 0xCD, 0xC0, 3, 0]))

    def test_set_readback_and_undo(self):
        kb = {"level": 4, "sets": []}

        def fake(op, value=None):
            if op == sp.OP_SET:
                kb["sets"].append(value)
                kb["level"] = value
                return None
            return kb["level"]

        with patch.object(sp, "_transfer", side_effect=fake):
            self.assertEqual(sp.brightness(), dict(supported=True, level=4, max_level=9, undo=False))
            self.assertEqual(sp.brightness(7)["level"], 7)
            self.assertTrue(sp.brightness()["undo"])
            sp.brightness(7)
            self.assertEqual(sp.brightness(undo=True)["level"], 4)
            self.assertEqual(kb["sets"], [7, 4])
            for bad in (10, -1, "5", True):
                with self.assertRaises(ValueError):
                    sp.brightness(bad)
            kb["level"] = 2  # changed outside Lanes
            sp.brightness(6)
            kb["level"] = 1
            with self.assertRaises(ValueError):
                sp.brightness(undo=True)

    def test_unconfirmed_and_missing(self):
        with patch.object(sp, "_transfer", side_effect=lambda op, v=None: 3), patch.object(sp.time, "sleep"):
            with self.assertRaises(RuntimeError):
                sp.brightness(8)
        with patch.object(sp, "_transfer", side_effect=OSError("none")):
            self.assertFalse(sp.brightness()["supported"])


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
