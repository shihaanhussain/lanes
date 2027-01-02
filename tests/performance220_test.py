"""Run with tests/run_checks.py performance220. Uses a disposable profile and fake windows and counters."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import runpy
import sys
import threading
import time
from unittest.mock import Mock, patch


src, scratch = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
os.environ.update(LANES_HOME=str(scratch), LANES_DB=str(scratch / "lanes.db"))
sys.path.insert(0, str(src))
import hw
import performance220 as perf
import store
from tray_page import EARLY_RELEASE_AFTER, TrayPage
from window_rest import HomeReadings, RestingPage


api = runpy.run_path(str(src / "lanes_app.pyw"))["API"]
app = api.pomo_start.__func__.__globals__
assert app["selftest"].__doc__.startswith("Exercise the native window")
assert "recovery220" not in sys.modules
assert not app["page_busy"]()
assert api.write_cancel()
assert not {"convert", "filer", "papers", "speed", "phone", "speech_dictation", "endpoint_tools"}.intersection(sys.modules)

with patch.dict(app, in_game=lambda: True):
    assert api.speed_start() == "A game is on. Test after you finish playing."
speed = sys.modules["speed"]
with patch.dict(speed._S, running=True):
    assert app["page_busy"]()

# A preview may be the first conversion action, before either start method.
import convert
with (patch.dict(app, in_game=lambda: True),
      patch.object(api, "_editor_visible", return_value=True),
      patch.object(convert, "_ROWS", [{"id": 1, "ext": "mp4", "state": "waiting"}]),
      patch.object(convert.recorder, "ffmpeg", return_value=None) as ffmpeg):
    assert api.convert_crop_frame(1) == {"error": "Pause your game or finish converting before opening Crop."}
    ffmpeg.assert_not_called()

import recovery220
with patch.object(recovery220, "Recovery") as recovery:
    api.recovery220_preview("draft")
    api.recovery220_discard("token")
    api.recovery220_restore("token", True)
    recovery.assert_called_once_with()
    recovery.return_value.preview.assert_called_once_with("draft")
    recovery.return_value.discard.assert_called_once_with("token")
    recovery.return_value.restore.assert_called_once_with("token", True)

readings = Mock()
readings.read.side_effect = [(42, True, True), {"available": False}, {"wifi": "off"}, None]
with (
    patch.object(api, "_home_readings", readings, create=True),
    patch.object(api, "_page", Mock(phase="shown"), create=True),
    patch.object(api, "native_dnd", return_value={"supported": False}),
):
    assert api.home_controls() == {"volume": 42, "mute": True, "vib": 50, "dnd": {"supported": False}}
    assert api.playback() == {"available": False}
    assert api.dashboard_status() == {"wifi": "off"}
    assert api.playback_art("x" * 500) is None
    assert api.playback_art("a" * 24) is None
    assert [call.args for call in readings.read.call_args_list] == [
        ("levels",), ("playback",), ("network",), ("art", "a" * 24)]

# A paired Phone's sound panel stays available when the desktop is closed.
readings = HomeReadings(src / "lanes_app.pyw")
readings.close()
player = {"available": True, "title": "Fixture", "artist": "Example", "actions": ["play"], "source": "1" * 24}
with (patch.object(api, "_home_readings", readings, create=True),
      patch.object(api, "_page", Mock(phase="closed"), create=True),
      patch.object(app["sound_modes"], "output_levels", return_value=(42, False)) as levels,
      patch.object(app["controls"].Controls, "playback", return_value=player) as playback):
    assert api.playback() == {"available": False}
    levels.assert_not_called()
    playback.assert_not_called()
    remote, *_ = api._phone
    assert app["phone"]._Watch().read(remote) == {"volume": 42, "title": "Fixture", "artist": "Example", "can": "play"}
    assert remote.playback("play", player["source"]) == player
    playback.assert_called_with("play", player["source"])
    assert readings.local.process is None and readings.network.process is None

# Use the production entry point and pipes in a windowed child without Python
# standard streams. The synthetic readers never open a device.
entry = src / "lanes_app.pyw"
marker = scratch / "read-started"
readings = HomeReadings(entry)
pythonw = Path(sys.executable).with_name("pythonw.exe")
readings.command = [str(pythonw), "-B", "-c", """
from pathlib import Path
import runpy
import sys
import threading
entry, marker = map(Path, sys.argv[1:])
sys.path.insert(0, str(entry.parent))
import window_rest
window_rest._READERS['levels'] = lambda: [42, False, True]

def network():
    if marker.with_name('block-network').exists():
        marker.touch()
        threading.Event().wait(45)
    return {'wifi': 'off'}

window_rest._READERS['network'] = network

def stalled_media(source=None):
    marker.with_name('art-started' if source else 'playback-started').touch()
    threading.Event().wait(45)
    return None

window_rest._READERS['art'] = window_rest._READERS['playback'] = stalled_media
sys.stdin = sys.stdout = None
sys.argv = [str(entry), window_rest.WORKER_ARG]
runpy.run_path(str(entry), run_name='__main__')
""", str(entry), str(marker)]


def unavailable(operation):
    try:
        operation()
    except RuntimeError as exc:
        assert str(exc) == "Home readings are unavailable. Try again."
    else:
        raise AssertionError("Home read unexpectedly succeeded")


try:
    assert readings.read("levels") == [42, False, True]
    original = readings.local.process
    unavailable(lambda: readings.read("unsupported"))
    assert readings.local.process is original and original.poll() is None
    busy = Mock(return_value=True)
    page = RestingPage(Mock(), busy, Mock(), auto=False, readings=readings)
    page._ask = Mock(return_value={"waiting": False, "keep": False})
    for name in ("_sleep", "_visible"):
        setattr(page, name, Mock())
    page.hide()
    page.tick(page.since + 4)

    def late_read_during_disposal():
        with patch.object(api, "_home_readings", readings, create=True):
            assert api.dashboard_status() == {}

    with patch.object(TrayPage, "_close", side_effect=late_read_during_disposal) as dispose:
        page.tick(page.since + 595)
        assert page.phase == "asleep" and original.poll() is None
        dispose.assert_not_called()
        busy.return_value = False
        page.tick(page.since + 596)
        assert page.closed and original.poll() == 0
        dispose.assert_called_once_with()
        assert readings.local.process is None and readings.network.process is None
    unavailable(lambda: readings.read("levels"))
    with patch.object(TrayPage, "_open") as create:
        page.show()
        create.assert_called_once_with()
    assert readings.read("levels") == [42, False, True]
    assert readings.local.process is not original
finally:
    readings.close()

# Media reads must not own the lock that keeps the volume and mute controls live.
# Start the read through the actual bridge with a windowed synthetic child.
with (ThreadPoolExecutor(max_workers=1) as pool,
      patch.object(api, "_home_readings", readings, create=True),
      patch.object(api, "native_dnd", return_value=None),
      patch("window_rest.READ_TIMEOUT", 5)):
    for name, operation, args, fallback in (
        ("art", api.playback_art, ("a" * 24,), None),
        ("playback", api.playback, (), {"available": False}),
    ):
        readings.open()
        try:
            assert readings.media.process is None
            pending = pool.submit(operation, *args)
            deadline = time.monotonic() + 4
            while not marker.with_name(name + "-started").exists():
                assert time.monotonic() < deadline, f"{name} fixture did not enter the worker"
                time.sleep(.02)
            blocked_media = readings.media.process
            assert api.home_controls() == {"volume": 42, "mute": False, "vib": 50, "dnd": None}, name
            assert not pending.done(), f"Volume waited for stalled {name}"
        finally:
            readings.close()
        assert pending.result(timeout=2) == fallback
        assert blocked_media.poll() is not None and readings.media.process is None
        unavailable(lambda: readings.read(name, *args))

# Teardown must cancel a read already inside the child and invalidate queued
# requests even if the page wakes before a queued caller can run again.
readings.open()
page = RestingPage(Mock(), Mock(), Mock(), auto=False, readings=readings)
page._start_query = Mock()
queued, woken = threading.Event(), threading.Event()
requests = readings.local.requests


def acquire_after_wake(*, timeout):
    queued.set()
    assert woken.wait(8)
    return requests.acquire(timeout=timeout)


with ThreadPoolExecutor(max_workers=2) as pool:
    try:
        marker.with_name("block-network").touch()
        pending = pool.submit(unavailable, lambda: readings.read("network"))
        deadline = time.monotonic() + 8
        while not marker.exists():
            assert time.monotonic() < deadline, "Network fixture did not enter the worker"
            time.sleep(.02)
        blocked_worker = readings.network.process
        with (patch.object(api, "_home_readings", readings, create=True),
              patch.object(api, "native_dnd", return_value=None)):
            started = time.monotonic()
            assert api.home_controls() == {"volume": 42, "mute": False, "vib": 50, "dnd": None}
            assert time.monotonic() - started < 8 and blocked_worker.poll() is None
        with patch.object(readings.local, "requests", Mock(acquire=acquire_after_wake, release=requests.release)):
            waiting = pool.submit(unavailable, lambda: readings.read("levels"))
            assert queued.wait(2)
            page.phase = "hidden"
            started = time.monotonic()
            with patch.object(TrayPage, "_sleep"):
                page._sleep()
            assert time.monotonic() - started < 3
            assert blocked_worker.poll() is not None
            pending.result(timeout=2)
            page.phase = "asleep"
            with (patch.object(api, "_home_readings", readings, create=True),
                  patch.object(api, "_page", page, create=True),
                  patch.object(app["controls"].Controls, "playback") as resident):
                for phase in ("asleep", "closed"):
                    page.phase = phase
                    assert api.playback() == {"available": False}
                    assert api.playback("pause", player["source"]) == {"available": False}
                    assert api.dashboard_status() == {}
                resident.assert_not_called()
            assert readings.local.process is None and readings.network.process is None
            page.phase = "asleep"
            # Show can expose the control before controller lookup fails.
            # Retry both failures without manually repairing the page state.
            form = Mock()
            core = form.webview.CoreWebView2
            core.Resume.side_effect = [RuntimeError("resume"), None, None]
            with (patch.object(page, "_ui", side_effect=lambda fn: fn(form)),
                  patch.object(page, "_memory"),
                  patch("tray_page._controller", side_effect=[Mock(), None, Mock()]),
                  patch.object(readings, "open", wraps=readings.open) as reopen):
                for attempt in (1, 2):
                    form.webview.Visible = False
                    page.show()
                    assert form.webview.Visible and core.Resume.call_count == attempt
                    assert page.phase == "asleep" and readings.generation is None
                    reopen.assert_not_called()
                    unavailable(lambda: readings.read("levels"))
                page.show()
                assert page.phase == "shown" and readings.generation is not None
                assert core.Resume.call_count == 3
                reopen.assert_called_once_with()
            woken.set()
            waiting.result(timeout=2)
            assert readings.local.process is None and readings.network.process is None
        assert readings.read("levels") == [42, False, True]
        with patch.object(page, "_drain_bridge", side_effect=lambda: unavailable(lambda: readings.read("levels"))):
            page.destroy()
        assert page.stopped and readings.local.process is None and readings.network.process is None
    finally:
        woken.set()
        readings.close()

# A partially visible fallback must still respond to Hide and the next Show.
fallback = RestingPage(Mock(), Mock(), Mock(), auto=False, readings=Mock())
with (patch.object(fallback, "_visible"),
      patch.object(TrayPage, "_wake", side_effect=[RuntimeError, None]) as wake):
    fallback.hide()
    fallback.show()
    fallback.w.show.assert_called_once_with()
    fallback.readings.open.assert_not_called()
    fallback.hide()
    assert fallback.w.hide.call_count == 2 and fallback.since is not None
    fallback.show()
    assert fallback.phase == "shown" and wake.call_count == 2
    fallback.readings.open.assert_called_once_with()

readings = Mock()
page = RestingPage(Mock(), Mock(), Mock(), auto=False, readings=readings)
with patch.object(TrayPage, "_sleep", side_effect=RuntimeError):
    assert not page._try("sleep", page._sleep)
    readings.close.assert_not_called()
with patch.object(TrayPage, "_sleep"):
    page._sleep()
    readings.close.assert_called_once_with()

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

assert page.seconds == 595
page.tick(page.since + 594.99)
page._close.assert_not_called()
page.tick(page.since + 595)
assert page.closed
for protection in ("keep", "waiting", "busy"):
    protected = make_page(**{protection: True})
    protected.tick(protected.since + 4)
    for when in (595, 600, 606):
        protected.tick(protected.since + when)
        protected._close.assert_not_called()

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
