"""Run the real window, tray, main loop and idle workers in a disposable profile.
No hotkey registration, automatic hardware changes, recovery or user integrations.
Usage: python -B tests/idle_laptop.py [source] [--quick] [--repeat-home] [--compare-layouts [--media=playing|quiet]]
Use --quit-after-wake separately. Synthetic media measures UI cost without real playback.
With both Home flags, all three layouts get three full 45-second samples apiece.
"""
import os, sys, runpy, tempfile, threading, time, traceback, json, socket
from functools import partial
from pathlib import Path
from idle_metrics import ProcessTree, measure as measure_idle, release_samples
from idle_layouts import MediaFixture, compare_layouts, media_option

if not __debug__:
    sys.exit("Benchmark requires Python assertions")
root = Path(sys.argv[1]).resolve() if len(sys.argv)>1 and not sys.argv[1].startswith("--") else Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root),str(root/"audio_vendor")]
quick = "--quick" in sys.argv
quit_after_wake = "--quit-after-wake" in sys.argv
media = media_option(sys.argv[1:])
live_media = globals().get("live_observer")
if live_media and (media or "--compare-layouts" not in sys.argv):
    sys.exit("Live observation requires layout comparison without synthetic playback")
if quit_after_wake and ("--compare-layouts" in sys.argv or "--repeat-home" in sys.argv):
    sys.exit("Select only one Home or shutdown scenario")

def until(f, timeout=25):
    end=time.monotonic()+timeout
    while not f():
        if time.monotonic()>end: raise TimeoutError(str(f))
        time.sleep(.1)


def require_healthy_page(page, stage):
    # Keep the sticky monitor strict. Distinguish a frontend failure from a
    # document that never installed the monitor, without printing page data.
    status = page.send("window.lanesPageFault === false ? 'ok' : window.lanesPageFault === true ? 'fault' : 'missing'")
    if status == "fault":
        raise AssertionError(f"{stage} page fault")
    assert status == "ok", f"{stage} page fault monitor missing"


def wake_with_pending_reply(page):
    started, followup = threading.Event(), threading.Event()

    def quit_probe():
        started.set()
        time.sleep(4)  # Exceed the former three-second shutdown deadline.
        return True

    def quit_probe_followup():
        followup.set()

    until(lambda: page.send("typeof S !== 'undefined' && !!S && !document.hidden"))
    api._window.expose(quit_probe, quit_probe_followup)
    until(lambda: page.send("typeof window.pywebview?.api.quit_probe_followup === 'function'"))
    g["hide_window"]()
    until(lambda: page.phase == "asleep")
    g["ACTIONS"].put(("show", None))
    until(lambda: page.phase == "shown")
    # Inspect JS directly just before native close. A bridge acknowledgement
    # would itself be a new call, which shutdown must block.
    destroy = api._window.destroy
    def check_and_close():
        try:
            query = page._start_query("window.quitProbeDelivered === true")
            assert page._query_result(query, 1500), "Window closed before the wake reply reached JavaScript"
        finally:
            destroy()
    api._window.destroy = check_and_close
    assert page.send("""
        window.pywebview.api.quit_probe().then(ok => {
            window.pywebview.api.quit_probe_followup();
            window.quitProbeDelivered = ok;
        });
        !document.hidden
    """)
    assert started.wait(2), "Wake probe did not enter the bridge"
    return followup

def drive():
    followup = None
    try:
        until(lambda: getattr(api, "_page", None) and api._window.events.loaded.is_set() and g["TRAY"])
        page=api._page
        if quit_after_wake:
            followup = wake_with_pending_reply(page)
            return
        if media or live_media:
            # At the default launch width Windows can collapse the media controls.
            api._window.maximize()
        if quick: page.seconds=11
        time.sleep(15)
        print("Home",page.send("[document.hidden,tab,!!S,Look.mood(),window.lanesCanRest()]"),"engine",api.running(),flush=True)
        assert api.running() and page.send("!!S && !document.hidden && tab==='overview'")
        require_healthy_page(page, "Startup")
        animations = page.send("document.getAnimations().filter(a=>a.playState==='running').map(a=>a.animationName||'transition')")
        print("Home running animations", animations, flush=True)
        if any(name in ("lanes-beat", "lanes-halo") for name in animations):
            errors.append("Hidden tools pulse still running")
        if "--repeat-home" in sys.argv:
            repeats = 3
        else:
            repeats = 1
        if "--compare-layouts" in sys.argv:
            if live_media:
                live_media.observe_media(api, page, measure, errors, repeats, fixture)
            else:
                compare_layouts(page, measure, errors, repeats, fixture)
        elif repeats == 3:
            # Always use full intervals even when the tray timeout is shortened.
            samples = []
            for i in range(3):
                assert page.send("!!S && !document.hidden && tab==='overview'")
                samples.append(measure("Home "+str(i+1),45))
                assert page.send("!!S && !document.hidden && tab==='overview'")
            print("Home maximum % of one core", round(max(samples), 3), "spread in points", round(max(samples)-min(samples), 3), flush=True)
            if max(samples) >= 5:
                errors.append("Home reached or exceeded 5% of one core")
        else:
            measure("Home",8 if quick else 45)
        if quick and globals().get("window_probe"):
            window_probe(page, until, api, Path(tmp))
        require_healthy_page(page, "Before tray release")
        g["hide_window"]()
        since = page.since
        if since is None:
            raise RuntimeError("Tray timer did not start")
        time.sleep(6)
        print("Tray",page.phase,flush=True)
        measure("Suspended",3 if quick else 585)
        if page.since != since or page.phase != "asleep":
            raise RuntimeError(f"Tray interval interrupted before deadline ({page.phase})")
        if not quick:
            promptly_released = release_samples(page, since, offsets=(-5, -4, 0, 1, 3, 6), tree=tree)
        until(lambda:page.closed)
        if quick:
            time.sleep(6)
        assert api.running()
        measure("Released",4 if quick else 35)
        if not page.closed or page.since != since:
            raise RuntimeError("Tray interval interrupted before wake")
        t=time.monotonic()
        g["ACTIONS"].put(("show",None))
        until(lambda:not page.closed and api._window.events.loaded.is_set())
        # The native frame can report loaded while its replacement document
        # still has no app script. Require both rendered tiles and current state.
        until(lambda:page.send("!!document.querySelector('#tiles .tile') && typeof S !== 'undefined' && !!S"))
        require_healthy_page(page, "Reopen")
        print("Reopened",round(time.monotonic()-t,2),flush=True)
        assert api.running()
        if not quick and not promptly_released:
            raise AssertionError("Missing ten-minute sample or resident/private memory reached 160 MB")
        # After measuring wake, exercise both sides of the tools visibility gate.
        pulse = """document.getAnimations().filter(a=>a.playState==='running' &&
            ['lanes-beat','lanes-halo'].includes(a.animationName)).map(a=>a.animationName).sort()"""
        try:
            page.send("window.toolsOpen(true); true")
            until(lambda: page.send("!!document.querySelector('.tools-on #pill')"))
            motion = page.send("""matchMedia('(prefers-reduced-motion:no-preference)').matches &&
                !document.body.classList.contains('pulse-off') && document.querySelector('#pill').dataset.tone!=='off'""")
            expected = ["lanes-beat", "lanes-halo"] if motion else []
            until(lambda: page.send(pulse) == expected)
            print("Tools open animations", expected, flush=True)
        finally:
            page.send("window.toolsOpen(false); true")
        until(lambda: page.send("!document.querySelector('.tools-on #pill')") and page.send(pulse) == [])
        require_healthy_page(page, "Tools")
        print("Tools closed animations", [], flush=True)
    except Exception:
        traceback.print_exc()
        errors.append(1)
    finally:
        try:
            g["QUITTING"][0]=True
            lanes.STOP.set()
            if g["TRAY"]: g["TRAY"][0].stop()
            if getattr(api, "_page", None):
                api._page.destroy()
            elif api._window:
                api._window.destroy()
            if followup is not None:
                assert not followup.is_set(), "Shutdown admitted a new bridge call"
                print("PASS immediate quit after wake delivered a four-second reply and blocked its follow-up", flush=True)
        except Exception:
            # A teardown failure can leave WinForms running. Fail this disposable
            # process without forcing a native close over pending replies.
            traceback.print_exc()
            sys.stderr.flush()
            os._exit(1)

errors=[]
with ProcessTree() as tree, tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    measure = partial(measure_idle, tree=tree)
    os.environ.update(LANES_HOME=tmp,LANES_DB=str(Path(tmp)/"test.db"),LOCALAPPDATA=tmp,APPDATA=tmp)
    g=runpy.run_path(str(root/"lanes_app.pyw"))["main"].__globals__
    api,lanes=g["API"],g["lanes"]
    if live_media:
        live_media.monitor(api)
    api.guide(True)
    fixture = MediaFixture(api, media) if media else None
    noop=lambda *a,**kw:None
    for name in ("screen_thread","show_in_tray","hotkey_thread","tidy_install","update_thread","ram_thread","keep_index","keep_tidy","keep_boxes"):
        g[name]=noop
    g["TOLD"][0]=True
    lanes.ACTIVE=None
    lanes.mouse=lanes.mode_changed=lanes.spawn_watcher=lanes.keep_watched=noop
    lanes.recover=lambda old:dict(paused=[],calmed={},boosted={})
    lanes.vibrance_loop=noop
    g["proxies"].start=noop
    g["phone"].start=noop
    g["tweaks"].admin=noop
    if quit_after_wake:
        from types import SimpleNamespace
        g["tray_thread"] = lambda: g["TRAY"].append(SimpleNamespace(stop=noop, update_menu=noop))
        g["native_tray"].RATE = SimpleNamespace(recover=noop)
    g["page_port"]=lambda preferred:port
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        port=s.getsockname()[1]
    # Let the worker return from its synchronous native destroy before Python.NET shuts down.
    driver=threading.Thread(target=drive,daemon=True)
    driver.start()
    g["main"]()
    driver.join(10)
    if driver.is_alive(): raise TimeoutError("The window driver did not exit")
    if errors: sys.exit(1)
