"""Exercise the Intelligent Health bridge with synthetic resource and device readings."""

import ast
from pathlib import Path
import sys
from threading import Event
import unittest
from unittest.mock import Mock, patch

SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))

import health220


class Health220(unittest.TestCase):
    def setUp(self):
        resource = patch.object(health220.health210, "snapshot", side_effect=lambda: {
            "status": "ok", "rows": [{"label": "Processor", "state": "high", "evidence": "88% in use.", "action": "cpu"}]
        })
        self.resource = resource.start()
        self.addCleanup(resource.stop)
        self.provider = Mock()
        self.provider.choices.return_value = [{"id": "demo-a", "label": "Demo display"}]
        self.provider.snapshot.return_value = {"demo-a"}
        module = patch.dict(sys.modules, {"device_events220": self.provider})
        module.start()
        self.addCleanup(module.stop)

    def test_optional_device_and_unknown_id(self):
        self.assertNotIn("device", health220.snapshot())
        self.provider.choices.assert_not_called()
        self.provider.snapshot.assert_not_called()
        self.assertEqual(health220.snapshot("unknown")["device"], "absent")
        self.assertEqual(health220.snapshot("demo-a")["device"], "present")
        self.provider.choices.return_value = []
        self.provider.snapshot.return_value = set()
        self.assertEqual(health220.snapshot("demo-a")["device"], "absent")

    def test_missing_or_failed_provider_keeps_resource_evidence(self):
        with patch.dict(sys.modules, {"device_events220": None}):
            self.assertEqual(health220.device_choices(), [])
            report = health220.snapshot("demo-a")
        self.assertEqual(report["rows"][0]["evidence"], "88% in use. Review threshold: 80%.")
        self.assertEqual(report["device"], "unavailable")
        self.provider.snapshot.side_effect = OSError("details must stay private")
        self.assertEqual(health220.snapshot("demo-a"), report)
        self.provider.choices.side_effect = RuntimeError("details must stay private")
        self.assertEqual(health220.device_choices(), [])

    def test_bounded_input_and_response(self):
        for value in (None, ["demo-a"], "a" * 257, "demo\x00a"):
            self.assertEqual(health220.snapshot(value), {"status": "invalid"})
        self.resource.assert_not_called()
        self.provider.choices.return_value += [
            {"id": "demo-a", "label": "Duplicate"}, {"id": "\x00", "label": "Bad"},
            {"id": "not-text", "label": {}}, {"id": "demo-b", "label": "b" * 200}
        ]
        self.assertEqual(health220.device_choices(), [
            {"id": "demo-a", "label": "Demo display"}, {"id": "demo-b", "label": "b" * 160}
        ])
        self.provider.snapshot.return_value = ["demo-a"]
        self.assertEqual(health220.snapshot("demo-a")["device"], "unavailable")
        self.provider.snapshot.return_value = {"demo-a", None}
        self.assertEqual(health220.snapshot("demo-a")["device"], "unavailable")

    def test_large_inventory_extra_fields_and_unicode(self):
        choices = [{"id": f"demo-{n}", "label": "🎧"*81, "connected": True}
                   for n in range(health220.DEVICE_LIMIT + 1)]
        self.provider.choices.return_value = choices
        result = health220.device_choices()
        self.assertEqual(len(result), health220.DEVICE_LIMIT)
        self.assertEqual(result[120], {"id": "demo-120", "label": "🎧"*81})
        self.provider.snapshot.return_value = {item["id"] for item in choices}
        self.assertEqual(health220.snapshot("demo-120")["device"], "present")

    def test_busy_and_review_thresholds(self):
        self.resource.side_effect = None
        self.resource.return_value = {"status": "busy"}
        self.assertEqual(health220.snapshot("demo-a"), {"status": "busy"})
        self.provider.snapshot.assert_not_called()
        self.resource.return_value = {"status": "ok", "rows": [
            dict(action=key, state=state, evidence="Sample.")
            for key, state in (("memory","high"), ("disk","high"), ("startup","context"))]}
        rows = health220.snapshot()["rows"]
        self.assertIn("85%", rows[0]["evidence"])
        self.assertIn("90%", rows[1]["evidence"])
        self.assertEqual(rows[2]["evidence"], "Sample.")

    def test_stalled_provider_does_not_block_checks_or_start_another_worker(self):
        release = Event()
        self.provider.snapshot.side_effect = lambda: release.wait(5) and set()
        try:
            with patch.object(health220, "_DEVICE_TIMEOUT", 0.05):
                self.assertEqual(health220.snapshot("demo-a")["device"], "unavailable")
                self.assertEqual(health220.device_choices(), [])
                self.provider.snapshot.assert_called_once()
                self.provider.choices.assert_not_called()
        finally:
            release.set()
            self.assertTrue(health220._device_lock.acquire(timeout=2))
            health220._device_lock.release()
        self.provider.snapshot.side_effect = None
        self.assertEqual(health220.snapshot("demo-a")["device"], "present")

    def test_desktop_bridge(self):
        tree = ast.parse((SRC / "lanes_app.pyw").read_text(encoding="utf-8-sig"))
        api = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Api")
        names = {"health220_snapshot", "device_choices220"}
        methods = [node for node in api.body if isinstance(node, ast.FunctionDef) and node.name in names]
        self.assertEqual(len(methods), len(names))
        namespace = {}
        exec(compile(ast.Module(body=methods, type_ignores=[]), "lanes_app.pyw", "exec"), namespace)
        self.assertEqual(namespace["health220_snapshot"](object(), "demo-a")["device"], "present")
        self.assertEqual(namespace["device_choices220"](object()), self.provider.choices.return_value)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
