"""Run with tests/run_checks.py performance220. Uses a disposable profile and fake windows and counters."""
from pathlib import Path
import os
import runpy
import sys
import threading
from unittest.mock import Mock, patch


src, scratch = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
os.environ.update(LANES_HOME=str(scratch), LANES_DB=str(scratch / "lanes.db"))
sys.path.insert(0, str(src))
import hw
import performance220 as perf
import store
from tray_page import EARLY_RELEASE_AFTER, TrayPage


api = runpy.run_path(str(src / "lanes_app.pyw"))["API"]
app = api.pomo_start.__func__.__globals__
with patch.object(api, "activate") as activate, patch.dict(app, {"pomo_state": Mock()}):
    api.pomo_start()
    activate.assert_called_once_with("Focus")
    assert app["POMO_WAKE"].is_set()
quit_flag = [False]
def quit_while_idle():
    quit_flag[0] = True

event = Mock()
event.wait.side_effect = quit_while_idle
with patch.dict(app, {"POMO_WAKE": event, "POMO": {"phase": None}, "QUITTING": quit_flag}), \
        patch.object(app["time"], "sleep") as sleep:
    app["pomo_thread"]()
    event.wait.assert_called_once_with()
    sleep.assert_not_called()

assert api.performance220_release() is False
for invalid in (0, 1, None, "true", [], {}):
    assert api.performance220_set_release(invalid) == {"error": "Choose on or off."}
assert api.performance220_release() is False
assert api.performance220_set_release(True) is True
assert runpy.run_path(str(src / "lanes_app.pyw"))["API"].performance220_release() is True
backup_on = store.backup(scratch / "on.db")
assert api.performance220_set_release(False) is False
backup_off = store.backup(scratch / "off.db")
with patch.object(store, "_before_restore", return_value=scratch / "safety.db"):
    store.restore(backup_on)
    assert not perf.release_early()
    assert api.performance220_set_release(True) is True
    store.restore(backup_off)
    assert perf.release_early()

def make_page(keep=False, waiting=False, busy=False):
    window = Mock()
    page = TrayPage(window, Mock(return_value=busy), Mock(), auto=False, release_early=perf.release_early())
    page._ask = Mock(return_value={"waiting": waiting, "keep": keep})
    for name in ("_sleep", "_close", "_wake", "_open", "_visible"):
        setattr(page, name, Mock())
    page.hide()
    return page


page = make_page()
page.tick(page.since + 4)
page.tick(page.since + EARLY_RELEASE_AFTER - 1)
assert page.phase == "asleep"
page.tick(page.since + EARLY_RELEASE_AFTER)
assert page.closed
page.show()  # same entry point used by the tray and hotkey
page._open.assert_called_once_with()
assert page.phase == "shown"

page = make_page(keep=True)
page.tick(page.since + 4)
with patch.object(page, "_later") as schedule:
    page._rest(page.since)
    schedule.assert_not_called()
page.tick(page.since + 1000)
page._close.assert_not_called()
page.show()
page._wake.assert_called_once_with()

page = make_page(waiting=True)
page.tick(page.since + EARLY_RELEASE_AFTER + 10)
page._sleep.assert_not_called()
page._close.assert_not_called()
page = make_page(busy=True)
page.tick(page.since + 4)
page.tick(page.since + EARLY_RELEASE_AFTER + 1)
page._close.assert_not_called()
page.busy.return_value = False
page.tick(page.since + EARLY_RELEASE_AFTER + 2)
assert page.closed

page = make_page()
page._sleep.side_effect = RuntimeError
page.tick(page.since + EARLY_RELEASE_AFTER + 1)
page._close.assert_not_called()
page.tick(page.since + page.seconds + 1)
assert page.closed

assert api.performance220_set_release(False) is False
store.put(store.PERFORMANCE220_RELEASE, "true")
page = make_page()
page.tick(page.since + 4)
page.tick(page.since + EARLY_RELEASE_AFTER + 1)
assert page.phase == "asleep" and not perf.release_early()

sample = hw._Counters.__new__(hw._Counters)
sample.lock, sample.last, sample.data = threading.Lock(), float("-inf"), {}
sample.q = object()
sample.c = {key: key for key in hw._Counters.PATHS}
sample._array = Mock(side_effect=lambda key: {key: 1})
with patch.object(hw, "_pdh") as pdh, patch.object(hw.time, "monotonic", return_value=10) as clock:
    # The native call can take longer than the entire cache interval.
    pdh.PdhCollectQueryData.side_effect = lambda _: setattr(clock, "return_value", clock.return_value + 1.2)
    assert sample.read("cpu_limit") == {"cpu_limit": {"cpu_limit": 1}}
    assert sample.read("cpu_limit", "zone")["zone"] == {"zone": 1}
    pdh.PdhCollectQueryData.assert_called_once()
    assert [call.args[0] for call in sample._array.call_args_list] == ["cpu_limit", "zone"]
    clock.return_value += 1
    sample.read("engine", "vram")
    assert pdh.PdhCollectQueryData.call_count == 2
    assert "pvram" not in sample.data and "zone" not in sample.data

with patch.object(hw, "gpu") as gpu, patch.object(hw, "_read", return_value={}), patch.object(hw, "_vram_cache", [0, None]):
    assert hw.heat({})["gpu_temp"] is None
    assert hw.vram_pressure({}) is None
    gpu.assert_not_called()

print("Performance preferences, tray safety and lazy hardware sampling passed.")
