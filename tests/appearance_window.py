"""Opt-in real WebView test. Run python -B tests/appearance_window.py on Windows.

Use the disposable idle harness with no mode changes, typing or capture. The
normal idle release and reopen checks still run after this probe clears Write.
"""
import json
from pathlib import Path
import runpy
import sys
import time


def probe(page, until, api, profile):
    import lanes
    import store

    prefs = profile / "ui.json"
    assert lanes.HOME.resolve() == profile.resolve()
    assert store.DB.resolve() == (profile / "test.db").resolve()
    assert api.set_theme.__globals__["UI_PREFS"].resolve() == prefs.resolve()
    assert api.running() and page.send("!S.armed && window.lanesCanRest()")

    def click(selector):
        element = f"document.querySelector({json.dumps(selector)})"
        until(lambda: page.send(f"!!{element}?.getClientRects().length && !{element}.disabled"))
        assert page.send(f"{element}.click(); true")

    # Count errors without printing potentially sensitive exception details.
    # Loss of this marker also detects replacement of the protected document.
    assert page.send("""(() => {
        const counts = window.__appearanceProbe = [0, 0];
        addEventListener('error', () => counts[0]++);
        addEventListener('unhandledrejection', () => counts[1]++);
        return true;
    })()""")

    def healthy():
        counts = page.send("window.__appearanceProbe")
        assert counts == [0, 0], f"Unexpected page reload or [errors, rejections] = {counts}"
        assert api.running() and page.send("!!S && !S.armed")

    selected = "document.querySelector('[data-workspace-choice][aria-pressed=true]').dataset.workspaceChoice"
    initial = page.send(selected)
    layouts = ("sidebar", "dock", "compact")
    assert initial in layouts
    root_theme = "document.documentElement.dataset.theme"
    original = page.send(root_theme)
    assert original in ("dark", "light")
    other = "light" if original == "dark" else "dark"
    for layout in [value for value in layouts if value != initial] + [initial]:
        # Exercise the real Settings handlers while retaining the Home view.
        assert page.send(f"document.querySelector('[data-workspace-choice={layout}]').click(); true")
        until(lambda: page.send(f"""tab === 'overview' && {selected} === '{layout}' &&
            !!document.querySelector('[data-workspace={layout}]') &&
            localStorage.getItem('lanes-ui-workspace') === '{layout}'"""))
        for target in (other, original):
            assert page.send("""(() => {
                const button = document.querySelector('#header-theme');
                const r = button.getBoundingClientRect();
                return button.getAttribute('role') === 'switch' &&
                    button.contains(document.elementFromPoint(r.x+r.width/2, r.y+r.height/2));
            })()"""), f"Theme switch obscured in {layout}"
            click("#header-theme")
            checked = "true" if target == "dark" else "false"
            until(lambda: page.send(f"""{root_theme} === '{target}' &&
                localStorage.getItem('lanes-theme') === '{target}' &&
                document.querySelector('#header-theme').getAttribute('aria-checked') === '{checked}'""")
                  and lanes.load(prefs, {}).get("theme") == target)
        healthy()
        print("PASS header theme, accessibility and profile persistence", layout, flush=True)

    def open_write():
        page.send("shellGo('toolbox'); true")
        click("#open-write")
        until(lambda: page.send("!!document.querySelector('#lw-text')?.getClientRects().length"))
        assert page.send("!document.querySelector('#lw-spoken').checked")

    def home():
        click("#open-write")
        page.send("shellGo('overview'); true")
        until(lambda: page.send("tab === 'overview'"))

    open_write()
    draft = "Synthetic draft\nCaf\u00e9 \U0001f4dd"
    field = "document.querySelector('#lw-text')"
    assert page.send(f"{field}.value === ''")
    assert page.send(f"""{field}.value = {json.dumps(draft)};
        {field}.dispatchEvent(new Event('input', {{bubbles:true}})); true""")
    home()
    assert page.send("window.lanesWriteBusy && !window.lanesCanRest()")
    healthy()
    page.hide()
    start = page.since
    assert start is not None and page.seconds == 11
    until(lambda: page.phase == "asleep")
    # Let the actual timer run past the accelerated deadline. No page calls
    # during this interval, since a bridge query could itself wake the page.
    time.sleep(max(0, start + page.seconds + 2 - time.monotonic()))
    assert page.phase == "asleep" and page.keep and page.since == start
    page.show()
    until(lambda: page.phase == "shown" and page.send("!document.hidden"))
    healthy()
    assert page.send(selected) == initial and page.send(root_theme) == original
    open_write()
    assert page.send(field + ".value") == draft
    click("#lw-clear")
    until(lambda: page.send(f"{field}.value === '' && document.querySelector('#lw-undo').disabled"))
    home()
    until(lambda: page.send("!window.lanesWriteBusy && window.lanesCanRest()"))
    healthy()
    print("PASS Unicode draft survived tray deadline, Clear allowed release, no page errors", flush=True)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Assertions required")
    harness = Path(__file__).with_name("idle_laptop.py").resolve()
    sys.argv = [str(harness), str(harness.parents[1]), "--quick"]
    runpy.run_path(str(harness), init_globals={"window_probe": probe}, run_name="__main__")
