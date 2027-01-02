"""Queued desktop commands must not activate the media integration after Home retires."""
import os
from pathlib import Path
import runpy
import sys
from unittest.mock import Mock, patch, call


def check(src, profile):
    profile.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(src))
    os.environ.update(LANES_HOME=str(profile), LANES_DB=str(profile / "lanes.db"))
    api = runpy.run_path(str(src / "lanes_app.pyw"))["API"]
    app = api.playback.__func__.__globals__
    source = "1" * 24
    player = {"available": True, "source": source}
    page = Mock(stopped=False)
    user32 = Mock()
    user32.IsWindowVisible.return_value = True
    user32.IsIconic.return_value = False
    with (
        patch.object(api, "_page", page, create=True),
        patch.object(api, "_window", Mock(), create=True),
        patch.object(app["ctypes"].windll, "user32", user32),
        patch.object(app["controls"].Controls, "playback", return_value=player) as playback,
    ):
        for phase in ("asleep", "closed", "hidden"):
            page.phase = phase
            assert api.playback("pause", source) == {"available": False}, phase
        page.phase = "shown"
        page.stopped = True
        assert api.playback("pause", source) == {"available": False}
        playback.assert_not_called()
        page.stopped = False
        assert api.playback("pause", source) == player
        playback.assert_called_once_with("pause", source)
        # Phone uses its own explicitly authorized handler even with Home closed.
        page.phase = "closed"
        remote, *_ = api._phone
        assert remote.playback("play", source) == player
        playback.assert_called_with("play", source)
        import mouse_prog
        from unittest import TestCase
        checks = TestCase()
        player.update(playing=True, actions=["pause"])
        keys = app["action_keys"]

        def sequence(kind="sequence"):
            actions = Mock()
            actions.get.side_effect = [(kind, 1), StopIteration]
            with (patch.dict(app, ACTIONS=actions, notify=Mock()),
                  patch.object(keys, "load", return_value={"1": ["media"]}),
                  patch.object(keys, "catalog", return_value=keys.ACTIONS),
                  checks.assertRaises(StopIteration)):
                app["action_thread"]()

        for phase in ("hidden", "asleep", "closed"):
            page.phase = phase
            playback.reset_mock()
            sequence()
            assert playback.call_args_list == [call(None, None), call("pause", source)]

        def on_stop(*args):
            app["QUITTING"][0] = True
            return player

        with patch.dict(app, QUITTING=[False]):
            playback.side_effect = on_stop
            playback.reset_mock()
            sequence()
            playback.assert_called_once_with(None, None)

        playback.side_effect = None
        actions = Mock()
        with patch.dict(app, ACTIONS=actions), patch.object(keys, "BOUND", {31}):
            assert not api.side_action(31)
            actions.put.assert_not_called()
            page.phase = "shown"
            assert api.side_action(31)
            actions.put.assert_called_once_with(("side_sequence", 31))
            page.phase = "closed"
            playback.reset_mock()
            sequence("side_sequence")
            playback.assert_not_called()

        def run(name, step):
            page.phase = "closed"
            step("media")

        with patch.object(mouse_prog, "run_macro", side_effect=run) as runner:
            playback.reset_mock()
            with checks.assertRaises(RuntimeError):
                api.run_lanes_macro("Test")
            runner.assert_not_called()
            page.phase = "shown"
            api.run_lanes_macro("Test")
            assert playback.call_args_list == [call(None, None), call("pause", source)]
            page.phase = "shown"
            with patch.dict(app, QUITTING=[False]):
                playback.side_effect = on_stop
                playback.reset_mock()
                with checks.assertRaisesRegex(RuntimeError, "closing"):
                    api.run_lanes_macro("Test")
                playback.assert_called_once_with(None, None)
    print("PASS retired desktop gate, shortcuts, admitted macros, shutdown and paired Phone")


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Assertions required")
    check(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
