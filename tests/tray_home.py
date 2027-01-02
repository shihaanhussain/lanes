"""Windows-only. Real Home page and API in an isolated profile without starting a second engine."""
import os,runpy,socket,sys,tempfile,time,traceback
from pathlib import Path
from unittest.mock import patch
import psutil,webview
root=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(root),str(root/'audio_vendor')]
from tray_page import CLOSE_AFTER, TrayPage
errors=[]
seconds=CLOSE_AFTER if "--full" in sys.argv else 8
def log(*args):
    print(*args,flush=True)
    errors.append(str(args))
def reading():
    procs=[psutil.Process()]+psutil.Process().children(recursive=True)
    cpu=ram=private=0
    for proc in procs:
        try:
            t=proc.cpu_times()
            mem=proc.memory_info()
            ram+=mem.rss/1048576
            private+=mem.private/1048576
            cpu+=t.user+t.system
        except psutil.Error:
            pass
    return time.monotonic(),cpu,round(ram,1),round(private,1)
def drive():
    try:
        assert w.events.loaded.wait(18)
        time.sleep(13)
        print("home",page.send("[document.hasFocus(),document.hidden,!!S,Look.mood(),window.lanesCanRest(),document.querySelectorAll('.modal-bg').length]"),flush=True)
        a=reading()
        time.sleep(30 if "--sample" in sys.argv else 8)
        b=reading()
        print("Home CPU one core %",round(100*(b[1]-a[1])/(b[0]-a[0]),1),"working set MiB",b[2],flush=True)
        page.hide()
        time.sleep(4)
        print("suspended",page.asleep is not None and page.asleep.Result, "busy",app['page_busy'](),flush=True)
        asleep=reading()
        time.sleep(seconds-5)
        late=reading()
        print("before deadline closed",page.closed,"elapsed",round(late[0]-page.since,2),flush=True)
        assert not page.closed
        print("suspended CPU %",round(100*(late[1]-asleep[1])/(late[0]-asleep[0]),2),flush=True)
        time.sleep(8)
        print("released",page.closed,"working set and private MiB",reading()[2:],flush=True)
        if not page.closed:
            page.show()
            print(page.send("Object.keys(pywebview._returnValuesCallbacks).filter(k=>Object.keys(pywebview._returnValuesCallbacks[k]).length)"))
            raise AssertionError("not released")
        start=time.monotonic()
        page.show()
        assert page.send("!!window.Home && !!window.pywebview.api")
        for i in range(50):
            if page.send("!!S && !!document.querySelector('#tiles .tile')"):break
            time.sleep(.2)
        else:raise AssertionError("Home failed to initialize")
        print("Home ready seconds",round(time.monotonic()-start,2), flush=True)
        assert page.send("window.lanesPageFault === false")
    except Exception:
        log(traceback.format_exc())
    finally:
        page.stop()
        w.destroy()

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    os.environ.update(LANES_HOME=tmp,LANES_DB=str(Path(tmp)/"test.db"))
    app=runpy.run_path(str(root/"lanes_app.pyw"))
    # Simulate activity in memory before creating the test window.
    busy = app["page_busy"]
    assert not busy()
    for state, field, active in [
        (app["recorder"]._S, "state", "recording"),
        (app["convert"]._S, "running", True),
        (app["filer"]._JOB, "running", True),
        (app["dltools"].STATE, "busy", True),
        (app["speed"]._S, "running", True),
    ]:
        with patch.dict(state, {field: active}):
            assert busy()
    with patch.object(app["fetch"], "JOBS", [{"state": "running"}]):
        assert busy()
    assert not busy()
    api=app["API"]
    api.guide(True)
    w=webview.create_window("Lanes 1.71 test",str(root/"web/index.html"),js_api=api,width=1120,height=820)
    api._window=w
    api._page=page=TrayPage(w,app["page_busy"],log,seconds=seconds)
    with socket.socket() as s:
        s.bind(("127.0.0.1",0));port=s.getsockname()[1]
    webview.start(drive,private_mode=False,storage_path=str(Path(tmp)/"profile"),http_port=port)
    assert not errors,errors
