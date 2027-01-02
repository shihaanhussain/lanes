"""Exercise the real 30-second tray preference in a disposable WebView profile."""
from pathlib import Path
import runpy
import sys
import time


def require_healthy_home(page, stage):
    """Check each document before its error flag disappears with the WebView."""
    assert page.send("window.lanesPageFault === false"), f"{stage} page fault or missing monitor"


def probe(page, until, api, profile):
    from tray_page import CLOSE_AFTER
    assert profile.is_dir() and CLOSE_AFTER == 595
    # The surrounding harness uses an accelerated timeout after this probe.
    accelerated = page.seconds
    page.seconds = CLOSE_AFTER
    row = "document.querySelector('#performance220-release')"
    box = row + ".querySelector('input')"

    def option(enabled):
        until(lambda: page.send(f"!!{row} && !{row}.hidden && !{box}.disabled"))
        assert page.send(box + ".checked") is enabled
        assert api.performance220_release() is enabled
        assert page.release_early is enabled

    option(False)
    page.send(box + ".click(); true")
    until(lambda: page.release_early)
    option(True)
    until(lambda: page.send("window.lanesCanRest()"))
    require_healthy_home(page, "Before preference release")
    page.hide()
    start = page.since
    assert page.early and start is not None
    until(lambda: page.phase == "asleep")
    time.sleep(max(0, start + 29 - time.monotonic()))
    assert page.phase == "asleep" and page.since == start
    until(lambda: page.closed, timeout=8)
    elapsed = time.monotonic() - start
    assert page.since == start and 30 <= elapsed < 37
    page.show()
    until(lambda: page.w.events.loaded.is_set())
    until(lambda: page.send("typeof S !== 'undefined' && !!S && !document.hidden && "
                            "!!document.querySelector('#tiles .tile') && tick.ready === true"))
    require_healthy_home(page, "After preference reopen")
    option(True)
    page.send(box + ".click(); true")
    until(lambda: not page.release_early)
    option(False)
    require_healthy_home(page, "After preference restore")
    page.seconds = accelerated
    print("PASS real tray preference persisted and restored, released at", round(elapsed, 3), flush=True)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Assertions required")
    harness = Path(__file__).with_name("idle_laptop.py").resolve()
    sys.argv = [str(harness), str(harness.parents[1]), "--quick"]
    runpy.run_path(str(harness), init_globals={"window_probe": probe}, run_name="__main__")
