"""Only simulated VPN data and processes, including every connect and disconnect."""
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vpn_windows as vpn

ROW = dict(name="東京 & Work", guid="{C5D5579E-FF9D-4F31-ABE1-B26AB38107CD}",
           server="private.example", shared=False, status="Disconnected")
ON = dict(ROW, status="Connected")
KEY = vpn._profile(ROW)["id"]


class VpnTests(unittest.TestCase):
    def setUp(self):
        self.ps = self.enterContext(patch.object(vpn.system_tools, "ps", return_value=[ROW]))
        self.dial = self.enterContext(patch.object(vpn.subprocess, "run"))
        self.dial.return_value.returncode = 0

    def test_scope_privacy_and_identity(self):
        self.ps.return_value = [ROW, dict(ON, shared=True)]
        a, b = vpn.profiles()
        self.assertEqual(set(a), {"id","scope","connected","name","status"})
        self.assertEqual((a["scope"], b["scope"]), ("user", "all"))
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual(a["id"], vpn._profile(ON)["id"])
        self.assertNotIn("private.example", str(a))
        self.assertNotIn(ROW["name"], self.ps.call_args.args[0])
        self.assertIn("-AllUserConnection", self.ps.call_args.args[0])
        self.assertEqual(self.ps.call_args.kwargs["timeout"], 8)
        self.dial.assert_not_called()

    def test_missing_book_is_not_empty(self):
        self.ps.return_value = []
        self.assertEqual(vpn.profiles(), [])
        for bad in (None, {}, [None], [dict(ROW, guid="")], [dict(ROW, shared="false")]):
            self.ps.return_value = bad
            with self.assertRaises(RuntimeError):
                vpn.profiles()
        self.ps.side_effect = RuntimeError("secret")
        self.assertNotIn("secret", vpn.connect(KEY)["message"])
        self.dial.assert_not_called()

    def test_connect_and_disconnect_use_one_argument_for_name(self):
        self.ps.side_effect = [[ROW], [ON], [ON], [ROW]]
        for action, flags in ((vpn.connect, []), (vpn.disconnect, ["/disconnect"])):
            self.assertTrue(action(KEY)["ok"])
            args, kw = self.dial.call_args
            self.assertEqual(args[0], [str(vpn.system_tools.SYSTEM / "rasdial.exe"), ROW["name"], *flags])
            self.assertFalse(kw["shell"])
            self.assertEqual(kw["stdin"], subprocess.DEVNULL)
            self.assertEqual(kw["timeout"], 30)
        self.assertEqual(self.dial.call_count, 2)

    def test_no_call_if_already_in_requested_state(self):
        self.assertTrue(vpn.disconnect(KEY)["ok"])
        self.ps.return_value = [ON]
        self.assertTrue(vpn.connect(KEY)["ok"])
        self.dial.assert_not_called()

    def test_reject_switch_like_names(self):
        for name in ("/disconnect", " -d", "x\n", '-foo', 'bad"quote', 'a\\', 'a/b'):
            self.ps.return_value = [dict(ON, name=name)]
            self.assertFalse(vpn.disconnect(vpn.profiles()[0]["id"])["ok"])
        self.dial.assert_not_called()

    def test_bad_identity_and_ambiguity(self):
        for key in (None, [], ROW["name"], KEY.upper(), KEY+"\n"):
            self.assertFalse(vpn.connect(key)["ok"])
        self.ps.assert_not_called()
        for rows in ([], [dict(ROW, server="other.example")], [ROW, dict(ROW, shared=True, name=ROW["name"].upper())],
                     [ROW, ROW], [dict(ROW, status="Connecting")], [dict(ROW, status=None)]):
            self.ps.return_value = rows
            self.assertFalse(vpn.connect(KEY)["ok"])
        self.dial.assert_not_called()

    def test_no_false_success_from_exit_code(self):
        for after in ([ROW], [], [dict(ON, status="Unknown")], [dict(ON, server="different.example")]):
            self.ps.side_effect = [[ROW], after]
            self.assertFalse(vpn.connect(KEY)["ok"])

    def test_no_automatic_switch(self):
        for status in ("Connected", "Connecting", "Disconnecting", ""):
            self.ps.return_value = [ROW, dict(ROW, name="Other", status=status)]
            result = vpn.reconnect(KEY)
            self.assertFalse(result["ok"] or result["retryable"])
        self.dial.assert_not_called()

    def test_new_connection_between_selection_and_dial(self):
        self.ps.return_value = [ROW,dict(ON,name="Another VPN")]
        self.assertFalse(vpn.connect(KEY)["ok"])
        self.dial.assert_not_called()

    def test_selective_retry(self):
        for code in (691, 810, 1, 0, 809, 868):
            self.dial.return_value.returncode = code
            result = vpn.reconnect(KEY)
            self.assertFalse(result["ok"])
            self.assertEqual(result["retryable"], code in (809,868))
        self.ps.side_effect = [[ROW], [ON]]
        self.dial.return_value.returncode = 0
        result = vpn.reconnect(KEY)
        self.assertTrue(result["ok"])
        self.assertFalse(result["retryable"])

    def test_timeout_and_serialization(self):
        with vpn._lock:
            self.assertFalse(vpn.connect(KEY)["ok"])
        self.dial.assert_not_called()
        for error in (subprocess.TimeoutExpired("secret", 30), OSError("secret")):
            self.dial.side_effect = error
            result = vpn.reconnect(KEY)
            self.assertFalse(result["ok"] or result["retryable"])
            self.assertNotIn("secret", result["message"])
        self.assertFalse(vpn._lock.locked())


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
