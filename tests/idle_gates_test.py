"""Controlled boundary checks for the live Home benchmark, no window or sleep."""
from collections import Counter
from unittest.mock import patch
import idle_scale as scale
import idle_metrics as metrics


def exercise(counts, before="playing", after="playing", required=True):
    errors = []
    def layouts(page, sample, *args):
        sample("test", 45)
    def measure(label, seconds):
        scale.seen.update(counts)
        return 1
    scale.seen = Counter()
    scale.scale = 1.25
    scale.require_playing = required
    with patch.object(scale, "compare_layouts", layouts), patch.object(scale, "media_view", side_effect=[before, after]):
        scale.observe_media(None, type("Page", (), {"send": lambda self, q: 1.25})(), measure, errors, 1, None)
    return errors


assert not exercise({"playing": 10})
assert exercise({"playing": 10}, before="paused")
assert exercise({"playing": 10}, after="collapsed")
assert exercise({"playing": 7})
assert exercise({"paused": 11}, "paused", "paused")
assert exercise({"playing": 7, "paused": 4})
assert not exercise({"playing": 7, "paused": 4}, required=False)
assert exercise({"error": 1, "playing": 10}, required=False)


def passes(label, cpu, memory):
    with (
        patch.object(metrics.time, "monotonic", side_effect=[0, 0, 45, 45]),
        patch.object(metrics.time, "sleep"),
        patch.object(metrics, "_sample", return_value=(cpu, memory, 190_000_000, cpu)),
    ):
        try:
            metrics.measure(label, 45)
        except AssertionError:
            return False
        return True


assert passes("Home", 2.24, 0)
assert not passes("Home", 2.25, 0)
assert passes("Released", 0, 159_999_999)
assert not passes("Released", 0, 160_000_000)
print("PASS visible media, raw CPU and private memory gates")

# Each discarded document loses its sticky fault flag. Fail on the bad
# document itself, including if the monitor never initialized.
from tray_preference import require_healthy_home
from unittest.mock import Mock

page = Mock()
page.send.side_effect = [False, None, True]
for stage in ("Before preference release", "After preference reopen"):
    try:
        require_healthy_home(page, stage)
    except AssertionError as exc:
        assert stage in str(exc)
    else:
        raise AssertionError("A missing or failed page monitor was accepted")
require_healthy_home(page, "After preference restore")

# Only the fixture title tied to this run may count as playback evidence.
class Session:
    def playback(self):
        return {"available": True, "source": "same-app", "title": self.title, "playing": True}


with patch.dict(scale.os.environ, LANES_EXPECT_MEDIA="same-app", LANES_EXPECT_TITLE="sample"):
    scale.seen = Counter()
    instance = Session()
    scale.monitor(instance)
    instance.title = "sample"
    assert instance.playback()["playing"] and scale.seen["playing"] == 1
    instance.title = "wrong"
    try:
        instance.playback()
    except RuntimeError:
        assert scale.seen["error"] == 1 and scale.seen["playing"] == 1
    else:
        raise AssertionError("Unrelated player accepted")
