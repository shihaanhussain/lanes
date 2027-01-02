"""Run the native Lanes edit-menu regression with a disposable WebView2 profile.

Run --isolated-clipboard only in a separate interactive Windows account or VM
with a disposable clipboard. That mode asks you to click the native commands.
"""
import argparse
from contextlib import contextmanager
import ctypes as ct
from ctypes import wintypes as win32
import json
import multiprocessing
import os
from pathlib import Path
from queue import Empty, Queue
import shutil
import sys
import tempfile
import time
import traceback
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tray_page

SAMPLE = "https://example.invalid/synthetic"
ORIGIN = "https://lanes-test.invalid"
URL = ORIGIN + "/index.html"
ASSET_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript",
               ".png": "image/png", ".woff2": "font/woff2", ".ttf": "font/ttf"}
CSP = ("default-src 'self' data: blob: 'unsafe-inline'; connect-src 'self'; "
       "frame-src 'self' about:; form-action 'none'; base-uri 'none'")


def fixture_assets():
    web = ROOT / "web"
    paths = [web / "index.html", *web.glob("*.css"), *web.glob("*.js"),
             *web.glob("*.png"), *web.glob("fonts/*.woff2"), *web.glob("fonts/*.ttf")]
    assets = {
        f"{ORIGIN}/{path.relative_to(web).as_posix()}": (ASSET_TYPES[path.suffix], path.read_bytes())
        for path in paths
    }
    content_type, index = assets[URL]
    assets[URL] = content_type, index + CHILD_FRAME.encode("ascii")
    return assets


def use_fixture_assets(core, assets):
    from Microsoft.Web.WebView2.Core import CoreWebView2WebResourceContext as Context
    from Microsoft.Web.WebView2.Core import CoreWebView2WebResourceRequestSourceKinds as Sources
    from System import Array, Byte
    from System.IO import MemoryStream

    def respond(sender, args):
        request = args.Request
        asset = assets.get(request.Uri) if request.Method == "GET" else None
        if asset is None:
            args.Response = sender.Environment.CreateWebResourceResponse(None, 404, "Not Found", "")
            return
        content_type, body = asset
        headers = f"Content-Type: {content_type}\r\nContent-Security-Policy: {CSP}"
        args.Response = sender.Environment.CreateWebResourceResponse(
            MemoryStream(Array[Byte](body), False), 200, "OK", headers)

    core.AddWebResourceRequestedFilter("*", Context.All, Sources.All)
    core.WebResourceRequested += respond


FIXTURE = """(() => {
    goTab('downloads');
    const url = document.querySelector('#v-downloads.on .fd-box > #dl-url');
    if (!url) return false;
    const panel = document.createElement('div');
    panel.style.cssText = 'position:fixed;bottom:10px;left:10px;z-index:10000;background:white;padding:8px';
    panel.innerHTML = '<textarea id="menu-area">sample note</textarea>' +
      '<input id="menu-password" type="password" value="synthetic">' +
      '<input id="menu-readonly" readonly value="read only">' +
      '<input id="menu-disabled" disabled value="disabled">' +
      '<div id="menu-plain">Plain text</div>';
    document.getElementById('v-downloads').append(panel);
    for (const item of panel.querySelectorAll('input,textarea')) item.style.display = 'block';
    const files = document.createElement('div');
    files.className = 'fx-col';
    files.id = 'menu-special';
    files.textContent = 'Files menu target';
    document.getElementById('v-files').prepend(files);
    window.menuEvents = [];
    window.menuKeys = [];
    window.addEventListener('contextmenu', e => {
        menuEvents.push([e.target.id, e.defaultPrevented, e.isTrusted]);
    });
    window.addEventListener('keydown', e => {
        if (e.ctrlKey && ['c','v'].includes(e.key)) {
            menuKeys.push([e.target.id, e.key, e.defaultPrevented, e.isTrusted]);
            e.preventDefault(); // Check routing without invoking the clipboard commands.
        }
    });
    window.lanesCanRest = () => true;
    return true;
})()"""

CHILD_FRAME = """<script>
if (window !== window.top) {
    document.body.innerHTML = '<input style="position:fixed;top:3px;left:3px" value="isolated frame">';
    window.top.postMessage('frame ready', '*');
}
</script>"""


def wait_for(test, message, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if test():
            return
        time.sleep(.05)
    raise AssertionError(message)


def exercise_webview(profile, isolated_clipboard):
    import webview

    errors = []
    events = Queue()
    real_filter = tray_page._filter_edit_menu
    real_install = tray_page.TrayPage._install_edit_menu
    assets = fixture_assets()
    show_menu = False
    paste_on_url = None

    def install_fixture(page, control):
        def ready(sender, args):
            if args.IsSuccess:
                use_fixture_assets(sender.CoreWebView2, assets)

        control.CoreWebView2InitializationCompleted += ready
        real_install(page, control)

    def names(args):
        return [(item.Name, item.IsEnabled) for item in args.MenuItems]

    def observe(home, args, **state):
        try:
            before = names(args)
            real_filter(home, args, **state)
            target = args.ContextMenuTarget
            events.put((before, names(args), args.Handled,
                        (target.IsEditable, target.IsRequestedForMainFrame, target.PageUri, target.FrameUri)))
        finally:
            if not show_menu:
                args.Handled = True

    def cdp(method, **params):
        task = page._ui(lambda form: form.webview.CoreWebView2.CallDevToolsProtocolMethodAsync(
            method, json.dumps(params)))
        assert task.Wait(5000), method
        return json.loads(task.Result)

    def right_click(field, select=False):
        point = win.evaluate_js(f"""(() => {{
            const el = document.getElementById({json.dumps(field)});
            el.scrollIntoView({{block: 'nearest'}});
            if ({str(select).lower()}) {{ el.focus(); el.setSelectionRange(0, el.value.length); }}
            const r = el.getBoundingClientRect();
            const x = r.left + 10, y = r.top + (el.id === 'menu-frame' ? 15 : r.height / 2);
            return document.elementFromPoint(x, y) === el ? [x, y] : null;
        }})()""")
        assert point, f"Right-click target is obscured or outside the view: {field}"
        x, y = point
        for kind in ("mousePressed", "mouseReleased"):
            cdp("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="right", clickCount=1)

    def editing_menu(field, *, copy, paste=None):
        right_click(field, select=copy or field == "menu-password")
        assert win.evaluate_js("menuEvents.at(-1)") == [field, False, True]
        before, after, handled, target = events.get(timeout=5)
        assert target[0] and all(uri.partition("#")[0] == URL for uri in target[2:]), target
        assert (("copy", True) in before) == copy, before
        native_paste, = [enabled for name, enabled in before if name == "paste"]
        if paste is not None:
            assert native_paste == paste, (field, before)
        expected = [("copy", True)] if copy else []
        if native_paste:
            expected.append(("paste", True))
        assert after == expected and handled == (not expected), (after, handled, expected)
        return native_paste

    def fixture():
        assert win.events.loaded.wait(15), "WebView page did not load"
        assert win.evaluate_js(FIXTURE), "Downloads URL field is outside the active Downloads view"
        assert not page._ui(lambda form: form.webview.CoreWebView2.Settings.AreDevToolsEnabled)

    def check_confirmation():
        # Exercise the real fallback even on runtimes that set the main-frame flag.
        for field, expected in (("menu-plain", False), ("dl-url", True)):
            win.evaluate_js("""window.proof = null;
                window.addEventListener('contextmenu', e => {
                    const confirm = () => window.lanesConfirmEditMenu(location.href.split('#')[0],
                        Math.round(e.clientX * devicePixelRatio), Math.round(e.clientY * devicePixelRatio));
                    window.proof = [confirm(), confirm()];
                    e.preventDefault();
                }, {once:true})""")
            right_click(field)
            assert win.evaluate_js("window.proof") == [expected, False], field

    def check_frames(paste_on_url):
        win.evaluate_js("""(() => {
            const blank = document.createElement('iframe');
            blank.id = 'menu-blank';
            blank.style.cssText = 'position:fixed;top:0;right:0;width:20px;height:20px';
            document.body.append(blank);
        })()""")
        editing_menu("dl-url", copy=True, paste=paste_on_url)
        win.evaluate_js("""(() => {
            const frame = document.createElement('iframe');
            frame.id = 'menu-frame';
            frame.sandbox = 'allow-scripts';
            frame.style.cssText = 'position:fixed;top:100px;right:20px;z-index:10001;width:230px;height:60px';
            window.addEventListener('message', e => {
                if (e.source === frame.contentWindow && e.data === 'frame ready') frame.dataset.ready = 'yes';
            });
            frame.src = location.href;
            document.getElementById('v-downloads').append(frame);
        })()""")
        wait_for(lambda: win.evaluate_js("document.querySelector('#menu-frame').dataset.ready === 'yes'"),
                 "Sandboxed child frame did not load")
        right_click("menu-frame")
        _, _, handled, target = events.get(timeout=5)
        assert target == (True, False, URL, URL), target
        assert handled, "The sandboxed child frame was offered the native menu"
        editing_menu("dl-url", copy=True, paste=paste_on_url)
        win.evaluate_js("document.getElementById('menu-frame').remove(); document.getElementById('menu-blank').remove()")

    def check_clipboard():
        nonlocal show_menu
        show_menu = True
        try:
            for field, command in (("menu-area", "copy"), ("dl-url", "paste"),
                                   ("dl-url", "copy"), ("menu-area", "paste")):
                label = "Downloads Link field" if field == "dl-url" else "test textarea"
                assert win.evaluate_js(f"""(() => {{
                    const field = document.getElementById({json.dumps(field)});
                    const command = {json.dumps(command)};
                    field.value = command === 'copy' ? {json.dumps(SAMPLE)} : '';
                    if (command === 'copy') {{ field.focus(); field.select(); }}
                    else document.activeElement.blur();
                    window.didEdit = false;
                    field.addEventListener(command, e => {{ window.didEdit = e.isTrusted; }}, {{once:true}});
                    return command === 'copy' || (document.activeElement !== field && field.value === '');
                }})()""")
                print(f"Right-click the {label} and click {command.title()} in its menu.", flush=True)
                _, after, handled, _ = events.get(timeout=25)
                assert win.evaluate_js("menuEvents.at(-1)") == [field, False, True]
                assert not handled and (command, True) in after, (field, command, after, handled)
                wait_for(lambda: win.evaluate_js("window.didEdit === true"),
                         f"Native {command.title()} did not dispatch its trusted edit event", seconds=25)
                if command == "paste":
                    actual = win.evaluate_js(f"document.getElementById({json.dumps(field)}).value")
                    assert actual == SAMPLE, f"Native Paste did not insert the synthetic URL in {field}"
            print("PASS native Copy and Paste in Downloads and textarea, including first unfocused Paste", flush=True)
        finally:
            show_menu = False

    def empty_unfocused_downloads(paste=None):
        assert win.evaluate_js("document.activeElement.id !== 'dl-url' && "
                               "document.getElementById('dl-url').value === ''")
        available = editing_menu("dl-url", copy=False, paste=paste)
        assert win.evaluate_js("document.activeElement.id === 'dl-url'")
        win.evaluate_js(f"document.getElementById('dl-url').value = {json.dumps(SAMPLE)}")
        return available

    def exercise():
        nonlocal paste_on_url
        try:
            fixture()
            if isolated_clipboard:
                check_clipboard()
                win.evaluate_js("document.getElementById('dl-url').value = ''; document.activeElement.blur()")
            paste_on_url = empty_unfocused_downloads(True if isolated_clipboard else None)
            editing_menu("dl-url", copy=True, paste=paste_on_url)
            assert win.evaluate_js("document.getElementById('dl-url').selectionStart === 0 && "
                                   "document.getElementById('dl-url').selectionEnd === "
                                   "document.getElementById('dl-url').value.length")
            editing_menu("menu-area", copy=True, paste=paste_on_url)
            editing_menu("menu-password", copy=False)
            for field in ("menu-readonly", "menu-disabled", "menu-plain"):
                right_click(field)
                assert events.get(timeout=5)[2], field
            check_frames(paste_on_url)
            check_confirmation()
            assert win.evaluate_js("history.replaceState(null, '', '#downloads'); location.hash") == "#downloads"
            editing_menu("dl-url", copy=True, paste=paste_on_url)
            # Exercise the coordinate match with a non-default WebView zoom.
            scale = win.evaluate_js("devicePixelRatio")
            page._ui(lambda form: setattr(form.webview, "ZoomFactor", 1.25))
            wait_for(lambda: win.evaluate_js("devicePixelRatio") > scale, "WebView2 zoom did not change")
            editing_menu("dl-url", copy=True, paste=paste_on_url)
            page._ui(lambda form: setattr(form.webview, "ZoomFactor", 1.0))
            wait_for(lambda: win.evaluate_js("devicePixelRatio") == scale, "WebView2 zoom did not reset")

            for key in ("c", "v"):
                for kind in ("rawKeyDown", "keyUp"):
                    cdp("Input.dispatchKeyEvent", type=kind, key=key, code="Key" + key.upper(),
                        modifiers=2, windowsVirtualKeyCode=ord(key.upper()))
            assert win.evaluate_js("menuKeys") == [["dl-url", key, False, True] for key in ("c", "v")]

            win.evaluate_js("goTab('files')")
            right_click("menu-special")
            assert win.evaluate_js("menuEvents.at(-1)") == ["menu-special", True, True]
            try:
                events.get_nowait()
            except Empty:
                pass
            else:
                raise AssertionError("The Files specialist target reached the native menu")

            print("Checked first unfocused right-click, Downloads, textarea, password, selection, shortcuts, "
                  "Files menu, frames, fragment and zoom", flush=True)

            page.hide()
            page.tick(page.since + 2)
            assert page.closed
            page.show()
            fixture()
            empty_unfocused_downloads(paste_on_url)
            editing_menu("dl-url", copy=True, paste=paste_on_url)
            editing_menu("menu-area", copy=True, paste=paste_on_url)
            print("Checked native menu policy after tray recreation", flush=True)
        except Exception:
            errors.append(traceback.format_exc())
        finally:
            page.stop()
            win.destroy()

    with (patch.object(tray_page, "_filter_edit_menu", observe),
          patch.object(tray_page.TrayPage, "_install_edit_menu", install_fixture)):
        position = {} if isolated_clipboard else {"x": -3000, "y": 0, "focus": False}
        win = webview.create_window("Lanes edit menu test", URL, width=1000, height=650, **position)
        page = tray_page.TrayPage(win, lambda: False, lambda *msg: errors.append(str(msg)),
                                  seconds=1, auto=False, edit_menu=True)
        webview.start(exercise, gui="edgechromium", storage_path=profile, private_mode=False)
    assert not errors, "\n".join(errors)
    if not paste_on_url:
        print("INCOMPLETE WebView2 did not offer enabled Paste. Native Paste coverage requires "
              "a disposable session with pasteable text.", flush=True)
        raise SystemExit(77)
    print("PASS native menu filtering with enabled Copy and Paste", flush=True)


class JobAccounting(ct.Structure):
    _fields_ = [(name, ct.c_longlong) for name in (
        "total_user", "total_kernel", "period_user", "period_kernel"
    )] + [(name, win32.DWORD) for name in (
        "page_faults", "total_processes", "active_processes", "terminated_processes"
    )]


def wait_for_job(kernel, job):
    accounting = JobAccounting()

    def empty():
        # JobObjectBasicAccountingInformation includes the remaining child processes.
        if not kernel.QueryInformationJobObject(job, 1, ct.byref(accounting), ct.sizeof(accounting), None):
            raise ct.WinError(ct.get_last_error())
        return accounting.active_processes == 0

    wait_for(empty, "WebView2 processes did not exit before profile cleanup", seconds=8)


def run_worker(start, profile, isolated_clipboard):
    # The private pipe is opened by multiprocessing's spawn path. The worker
    # cannot initialize WebView2 until the supervisor assigns it to its job.
    with start:
        if not start.poll(10) or start.recv_bytes(5) != b"start":
            raise SystemExit("The fixture supervisor did not release the worker")
    for key in tuple(os.environ):
        if key.upper().startswith("WEBVIEW2_"):
            del os.environ[key]
    profile.mkdir()
    os.environ.update(WEBVIEW2_USER_DATA_FOLDER=str(profile),
                      WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS="--disable-background-networking --no-proxy-server")
    exercise_webview(str(profile), isolated_clipboard)


@contextmanager
def temporary_profile():
    path = Path(tempfile.mkdtemp(prefix="lanes-edit-menu-"))
    try:
        yield path
    finally:
        original = sys.exc_info()[1]
        deadline = time.monotonic() + 8
        while path.exists():
            try:
                shutil.rmtree(path)
            except OSError as exc:
                if time.monotonic() >= deadline:
                    if original is None:
                        raise
                    print(f"Profile cleanup failed at {path}: {exc}", file=sys.stderr)
                    break
                time.sleep(.1)


def supervise(isolated_clipboard):
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = (ct.c_void_p, win32.LPCWSTR)
    kernel.CreateJobObjectW.restype = win32.HANDLE
    kernel.AssignProcessToJobObject.argtypes = (win32.HANDLE, win32.HANDLE)
    kernel.TerminateJobObject.argtypes = (win32.HANDLE, win32.UINT)
    kernel.QueryInformationJobObject.argtypes = (win32.HANDLE, ct.c_int, ct.c_void_p,
                                                 win32.DWORD, ct.c_void_p)
    kernel.CloseHandle.argtypes = (win32.HANDLE,)

    ctx = multiprocessing.get_context("spawn")
    with temporary_profile() as tmp:
        job = kernel.CreateJobObjectW(None, None)
        if not job:
            raise ct.WinError(ct.get_last_error())
        try:
            receiver, sender = ctx.Pipe(duplex=False)
            with receiver, sender:
                worker = ctx.Process(target=run_worker, args=(receiver, Path(tmp) / "webview", isolated_clipboard))
                worker.start()
                receiver.close()
                assigned = False
                try:
                    assigned = kernel.AssignProcessToJobObject(job, worker.sentinel)
                    if not assigned:
                        raise ct.WinError(ct.get_last_error())
                    sender.send_bytes(b"start")
                    sender.close()
                    worker.join(155 if isolated_clipboard else 60)
                    if worker.exitcode is None:
                        raise SystemExit("Isolated WebView2 test timed out")
                    if worker.exitcode:
                        raise SystemExit(worker.exitcode)
                finally:
                    if assigned:
                        if not kernel.TerminateJobObject(job, 2):
                            raise ct.WinError(ct.get_last_error())
                        wait_for_job(kernel, job)
                    elif worker.is_alive():
                        worker.kill()
                    worker.join(5)
                    worker.close()
        finally:
            kernel.CloseHandle(job)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--isolated-clipboard", action="store_true",
                        help="exercise native commands in a separate account or VM with a disposable clipboard")
    args = parser.parse_args()
    supervise(args.isolated_clipboard)
