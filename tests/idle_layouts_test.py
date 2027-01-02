"""Synthetic layout sweeps only. No windows, playback, clocks or process sampling."""
from unittest import TestCase
from unittest.mock import patch

from idle_layouts import MediaFixture, compare_layouts, media_option


check = TestCase()
assert media_option(["--repeat-home", "--compare-layouts"]) is None
for args in (["--media=quiet"], ["--compare-layouts", "--media=paused"],
             ["--compare-layouts", "--media=playing", "--media=quiet"]):
    with check.assertRaises(SystemExit):
        media_option(args)


class Page:
    def __init__(self, state):
        self.state = state
        self.checks = 0

    def send(self, script):
        if "#np" in script:
            self.checks += 1
            return self.state
        return True


def exercise(mode, repeats):
    class Api:
        pass

    api = Api()
    fixture = None
    if mode:
        assert media_option(["--compare-layouts", "--media="+mode]) == mode
        fixture = MediaFixture(api, mode)
        with check.assertRaises(AssertionError):
            fixture.verify(Page([True, True, False, False, False]))  # No API read yet.
        data = api.playback()
        assert data["available"] == (mode == "playing")
        assert api.playback_art("idle-fixture") is None
        if mode == "playing":
            assert data["playing"] and "pause" in data["actions"]
            assert data["source"] == "idle-fixture" and data["title"] == "Idle fixture"
        with check.assertRaises(AssertionError):
            fixture.verify(Page([True, False, False, False, True]))  # Hidden by CSS.
    page = Page([True, False, True, True, True] if mode == "playing" else [True, True, False, False, False])
    calls = []
    errors = []

    def measure(label, seconds):
        if fixture:
            api.playback()
        calls.append((label, seconds))
        return 5.0 if len(calls) == repeats else 2.0

    with patch("idle_layouts.time.sleep") as wait, patch("builtins.print"):
        compare_layouts(page, measure, errors, repeats, fixture)
        assert [c.args for c in wait.call_args_list] == [(15,)] * 3
        assert calls == [("Home "+layout+(" "+str(i+1) if repeats>1 else ""), 45)
                         for layout in ("sidebar","dock","compact") for i in range(repeats)]
        assert len(errors) == 1 and "sidebar" in errors[0]
        assert page.checks == (2*len(calls) if fixture else 0)
        if fixture:
            with check.assertRaisesRegex(AssertionError, "did not poll"):
                compare_layouts(page, lambda *_: 0, [], 1, fixture)


class Interrupted(Page):
    def send(self, script):
        if "return window.sampleHidden === false" in script:
            return False
        return super().send(script)


with patch("idle_layouts.time.sleep"), patch("builtins.print"):
    with check.assertRaisesRegex(AssertionError,"lost visibility or reloaded"):
        compare_layouts(Interrupted(None),lambda *_:1,[],1,None)


for mode in ("playing","quiet",None):
    for repeats in (1,3):
        exercise(mode, repeats)
print("PASS synthetic media visibility, missing polls, 3 and 9 sample sweeps, CPU threshold")
