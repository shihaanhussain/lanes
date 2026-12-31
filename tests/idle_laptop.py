"""Run the real window, tray, main loop and idle workers in a disposable profile.
No hotkey registration, automatic hardware changes, recovery or user integrations.
Usage: python -B tests/idle_laptop.py [source] [--quick] [--repeat-home] [--quit-after-wake]
"""
import os, sys, runpy, tempfile, threading, time, traceback, json, socket
from pathlib import Path
import psutil

root = Path(sys.argv[1]).resolve() if len(sys.argv)>1 and not sys.argv[1].startswith("--") else Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root),str(root/"audio_vendor")]
quick = "--quick" in sys.argv
quit_after_wake = "--quit-after-wake" in sys.argv
def read():
    proc=psutil.Process()
    rss=private=cpu=0
    for p in [proc]+proc.children(recursive=True):
        try:
            mem=p.memory_info()
            times=p.cpu_times()
        except psutil.Error:
            continue
        rss+=mem.rss
        private+=mem.private
        cpu+=times.user+times.system
    return time.monotonic(),cpu,round(private/1e6,2),round(rss/1e6,2)

def measure(name, seconds):
    a=read()
    time.sleep(seconds)
    b=read()
    cpu = 100 * (b[1] - a[1]) / (b[0] - a[0])
    print(name,dict(core_pct=round(cpu,3),private_MB=b[2],rss_MB=b[3]),flush=True)
    return cpu

def until(f, timeout=25):
    end=time.monotonic()+timeout
    while not f():
        if time.monotonic()>end: raise TimeoutError(str(f))
        time.sleep(.1)

def wake_with_pending_reply(page):
    started, followup = threading.Event(), threading.Event()

    def quit_probe():
        started.set()
        time.sleep(4)  # Exceed the former three-second shutdown deadline.
        return True

    def quit_probe_followup():
        followup.set()

    until(lambda: page.send("!!S && !document.hidden"))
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
        if quick: page.seconds=11
        time.sleep(15)
        print("Home",page.send("[document.hidden,tab,!!S,Look.mood(),window.lanesCanRest()]"),"engine",api.running(),flush=True)
        assert api.running() and page.send("!!S && !document.hidden && tab==='overview'")
        if "--repeat-home" in sys.argv:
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
        g["hide_window"]()
        time.sleep(6)
        print("Tray",page.phase,flush=True)
        measure("Suspended",3 if quick else 590)
        assert not page.closed
        until(lambda:page.closed)
        time.sleep(6)
        assert api.running()
        measure("Released",4 if quick else 35)
        t=time.monotonic()
        g["ACTIONS"].put(("show",None))
        until(lambda:not page.closed and api._window.events.loaded.is_set())
        until(lambda:page.send("!!S && !!document.querySelector('#tiles .tile')"))
        print("Reopened",round(time.monotonic()-t,2),flush=True)
        assert api.running()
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
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    os.environ.update(LANES_HOME=tmp,LANES_DB=str(Path(tmp)/"test.db"),LOCALAPPDATA=tmp,APPDATA=tmp)
    g=runpy.run_path(str(root/"lanes_app.pyw"))["main"].__globals__
    api,lanes=g["API"],g["lanes"]
    api.guide(True)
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
