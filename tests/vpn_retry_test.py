"""Simulated VPN state and time only. No network, credentials or Windows calls."""
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import vpn_retry as retry


def profile(status="disconnected", id="mine"):
    return dict(id=id, status=status, connected=status == "connected")


class RetryTests(unittest.TestCase):
    def setUp(self):
        retry.stop()
        self.addCleanup(retry.stop)
        self.backend = Mock(spec_set=["profiles","reconnect"])
        self.backend.profiles.return_value = [profile()]
        self.backend.reconnect.return_value = dict(ok=False,retryable=True)
        self.timer = Mock(spec_set=["is_set","wait","set"])
        self.timer.is_set.return_value = False
        self.session = ("mine", self.timer)

    def monitor(self, steps):
        self.timer.wait.side_effect = [False]*steps + [True]
        with patch.object(retry, "_current", self.session):
            retry._monitor(self.session,self.backend)
            return retry.state()

    def test_disabled_and_idempotent(self):
        with patch.object(threading,"Thread") as worker:
            self.assertEqual(retry.state(), dict(id="",message=""))
            with self.assertRaises(ValueError):
                retry.start("  ")
            worker.assert_not_called()
            self.assertEqual(retry.start("mine")["id"], "mine")
            retry.start("mine")
            worker.assert_called_once()
            old = retry._current
            retry.start("other")
            self.assertTrue(old[1].is_set())
            retry._update(old, "late", end=True)
            self.assertEqual(retry.state()["id"], "other")
            self.assertEqual(retry.stop(), dict(id="",message=""))

    def test_backoff_and_limit(self):
        self.assertEqual(self.monitor(8)["id"], "")
        self.assertEqual(self.timer.wait.call_args_list, [call(t) for t in (30,5,15,45)])
        self.assertEqual(self.backend.reconnect.call_args_list,[call("mine")]*3)

    def test_no_retry_without_explicit_transient_error(self):
        self.backend.reconnect.return_value = dict(ok=False,message="sensitive detail")
        state = self.monitor(8)
        self.backend.reconnect.assert_called_once_with("mine")
        self.assertEqual(state["id"], "")
        self.assertNotIn("sensitive",state["message"])

    def test_recheck_before_dial(self):
        self.backend.profiles.side_effect = [[profile()], [profile("connected")]]
        self.assertEqual(self.monitor(2)["id"],"mine")
        self.backend.reconnect.assert_not_called()

    def test_preserve_other_connections_and_unknown_status(self):
        for rows in ([], [profile(),profile()], [profile(),profile("connected","other")],
                     [profile("busy")],[dict(profile(), connected=True)]):
            self.backend.profiles.return_value = rows
            self.assertEqual(self.monitor(5)["id"], "")
            self.backend.reconnect.assert_not_called()

    def test_success_resets_backoff_but_not_session_limit(self):
        self.backend.reconnect.side_effect = [dict(ok=False,retryable=True),dict(ok=True)]*3
        self.assertEqual(self.monitor(20)["id"], "")
        self.assertEqual(self.timer.wait.call_args_list,[call(t) for t in (30,5,15)]*3)
        self.assertEqual(self.backend.reconnect.call_count,6)

    def test_stop_during_status_check(self):
        def fetch():
            retry.stop()
            return [profile()]
        self.backend.profiles.side_effect = lambda: [profile()] if self.backend.profiles.call_count == 1 else fetch()
        self.timer.is_set.side_effect = lambda: self.timer.set.called
        self.assertEqual(self.monitor(3)["id"], "")
        self.backend.reconnect.assert_not_called()

    def test_backend_failure_never_echoes_details(self):
        self.timer.wait.return_value = False
        self.backend.profiles.side_effect = RuntimeError("private data")
        with patch.object(retry,"_current",self.session), patch.dict(sys.modules, vpn_windows=self.backend):
            retry._watch(self.session)
            self.assertEqual(retry.state()["id"],"")
            self.assertNotIn("private",retry.state()["message"])
            self.backend.reconnect.assert_not_called()

    def test_stop_drains_an_inflight_dial(self):
        entered, release, done = threading.Event(),threading.Event(),threading.Event()
        stopping = threading.Event()
        self.timer.set.side_effect = stopping.set
        def dial(id):
            entered.set()
            release.wait(3)
            return dict(ok=True)
        self.backend.reconnect.side_effect = dial
        self.timer.wait.return_value = False
        self.timer.is_set.side_effect = lambda: self.timer.set.called
        with patch.object(retry,"_current",self.session):
            worker = threading.Thread(target=retry._monitor,args=(self.session,self.backend))
            worker.start()
            self.assertTrue(entered.wait(2))
            closer = threading.Thread(target=lambda: (retry.stop(),done.set()))
            closer.start()
            self.assertTrue(stopping.wait(2))
            self.assertFalse(done.is_set())
            release.set()
            worker.join(2)
            closer.join(2)
            self.assertTrue(done.is_set())
            self.assertFalse(worker.is_alive())
            self.assertEqual(retry.state(), dict(id="",message=""))
            self.backend.reconnect.assert_called_once_with("mine")


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
