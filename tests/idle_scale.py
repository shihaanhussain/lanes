"""Opt-in scaled Home check with live Windows status. Never issue media commands.

Use --require-playing to fail unless every sample demonstrates visible playback.
Only --full-tray measures the full tray timeout and enforces private memory.
"""
from collections import Counter
import os
from pathlib import Path
import sys
import runpy
from types import SimpleNamespace
from idle_layouts import compare_layouts


def media_view(page):
    return page.send("""(() => {
      const np=document.querySelector('#np');
      const shown = node => !!node && node.offsetWidth>0 && node.offsetHeight>0 &&
        getComputedStyle(node).visibility==='visible';
      if (!np || np.hidden) return 'unavailable';
      if (!shown(np)) return 'collapsed';
      if (shown(np.querySelector('[data-play="pause"]'))) return 'playing';
      if (shown(np.querySelector('[data-play="play"]'))) return 'paused';
      return 'collapsed';
    })()""")


def observe_media(api, page, measure, errors, repeats, fixture):
    assert fixture is None
    def sample(label, seconds):
        dpr = page.send("window.devicePixelRatio")
        assert abs(dpr - scale) < .02, (dpr, scale)
        before = media_view(page)
        seen.clear()
        reading = measure(label, seconds)
        after = media_view(page)
        counts = seen.copy()
        state = next(iter(counts)) if len(counts) == 1 else "transition"
        sustained = (state in ("playing", "paused") and counts[state] >= 8
                     and before == state == after)
        print(label, "Windows samples", dict(counts), "visible at boundaries", before, after,
              "sustained visible state", state if sustained else "unverified", flush=True)
        if sum(counts.values()) < 3 or "error" in counts:
            errors.append(label + " did not establish reliable media status")
        if require_playing and (not sustained or state != "playing"):
            errors.append(label + " did not demonstrate sustained visible playback")
        return reading
    compare_layouts(page, sample, errors, repeats, fixture)


def monitor(api):
    playback = type(api).playback
    def sampled(self, action=None, expected=None):
        if action is not None:
            raise ValueError("This benchmark cannot control playback.")
        try:
            status = playback(self)
            required = os.environ.get("LANES_EXPECT_MEDIA")
            if required and (str(status.get("source")) != required
                             or not os.environ.get("LANES_EXPECT_TITLE")
                             or status.get("title") != os.environ["LANES_EXPECT_TITLE"]):
                raise RuntimeError("Windows media session changed during the sample")
            state = "unavailable" if not status.get("available") else "playing" if status.get("playing") else "paused"
        except Exception:
            seen["error"] += 1
            raise
        seen[state] += 1
        return status
    type(api).playback = sampled


if __name__ == "__main__":
    scale = float(sys.argv[1])
    assert scale in (1., 1.25, 1.5, 2.)
    require_playing = "--require-playing" in sys.argv
    print("Require sustained playback", require_playing, "Full tray gate", "--full-tray" in sys.argv, flush=True)
    seen = Counter()
    root = Path(__file__).resolve().parents[1]
    harness = root / "tests/idle_laptop.py"
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"--force-device-scale-factor={scale}"
    options = [] if "--full-tray" in sys.argv else ["--quick"]
    if "--repeat-home" in sys.argv:
        options.append("--repeat-home")
    sys.argv = [str(harness), str(root), "--compare-layouts", *options]
    observer = SimpleNamespace(monitor=monitor, observe_media=observe_media)
    runpy.run_path(str(harness), init_globals={"live_observer": observer}, run_name="__main__")
