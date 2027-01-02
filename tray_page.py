"""One gateway to the main WebView2. Keep the shell and engine alive in the tray."""
import json
import threading
import time


# Start disposal five seconds before the ten-minute process-tree memory check.
# The same draft, pending-call and busy guards apply throughout.
SLEEP_AFTER, CLOSE_AFTER = 3, 595
EARLY_RELEASE_AFTER = 30
QUIT_DRAIN = 15
BRIDGE_WAITING = """(() => {
  const callbacks = window.pywebview?._returnValuesCallbacks;
  return !callbacks || Object.values(callbacks).some(group => Object.keys(group).length);
})()"""
# Generated pywebview methods look up both hooks at call time, even when
# the page has cached a method. Seal registration and dispatch together on
# the JS thread, leaving existing callbacks intact for Python's replies.
QUIT_BRIDGE = """(() => {
  const bridge = window.pywebview;
  if (!bridge?._returnValuesCallbacks) return true;
  bridge._checkValue = bridge._jsApiCallback = () => {};
  return %s;
})()""" % BRIDGE_WAITING
ASK = """(() => {
  const waiting = %s;
  const open = !!document.querySelector(".modal-bg,dialog[open],[aria-modal=true]:not([hidden])");
  const keep = open || (window.lanesCanRest ? !window.lanesCanRest() : !window.typedLeft || window.typedLeft());
  return {waiting, keep};
})()""" % BRIDGE_WAITING
STOP_MEDIA = "window.dispatchEvent(new Event('lanes-media-hide'))"
READY = "typeof api !== 'undefined' && !!api"


def _same_document(home, target):
    # A fragment only changes the location within the same app document.
    document = home.partition("#")[0]
    return all(uri and uri.partition("#")[0] == document for uri in (target.PageUri, target.FrameUri))


def _filter_edit_menu(home, args, *, top_click=False):
    # Fail closed for other pages and targets. Keep Chromium's own commands so
    # selection, clipboard formats, input events and password protection stay native.
    args.Handled = True
    target = args.ContextMenuTarget
    if not (target.IsEditable and (target.IsRequestedForMainFrame or top_click)
            and _same_document(home, target)):
        return
    items = args.MenuItems
    for index in range(items.Count - 1, -1, -1):
        item = items[index]
        if item.Name not in ("copy", "paste") or not item.IsEnabled:
            items.RemoveAt(index)
    args.Handled = items.Count == 0


def _edit_menu_requested(home, core, args):
    args.Handled = True
    target = args.ContextMenuTarget
    if not target.IsEditable or target.IsRequestedForMainFrame or not _same_document(home, target):
        _filter_edit_menu(home, args)
        return

    # Some WebView2 versions report false even for the main frame. Ask the
    # top document to confirm a trusted contextmenu event at the native point.
    from System.Windows.Forms import Timer
    point = args.Location
    document = json.dumps(home.partition("#")[0])
    script = f"window.lanesConfirmEditMenu?.({document}, {point.X}, {point.Y}) === true"
    timer = Timer()
    timer.Interval = 15
    deferral = args.GetDeferral()
    deadline = time.monotonic() + .5

    def finish(_sender, _event):
        if not task.IsCompleted and time.monotonic() < deadline:
            return
        timer.Stop()
        timer.Dispose()
        try:
            confirmed = (task.IsCompleted and not task.IsFaulted and not task.IsCanceled
                         and task.Result == "true")
            _filter_edit_menu(home, args, top_click=confirmed)
        finally:
            deferral.Complete()

    try:
        task = core.ExecuteScriptAsync(script)
        timer.Tick += finish
        timer.Start()
    except Exception:
        timer.Dispose()
        deferral.Complete()
        raise


def next_step(phase, away, waiting, keep, can_sleep=True, delay=SLEEP_AFTER, seconds=CLOSE_AFTER):
    """Pending replies must keep running. Drafts may sleep but must survive."""
    if waiting or phase not in ("hidden", "asleep"):
        return None
    if away >= seconds and not keep and (phase == "asleep" or not can_sleep):
        return "close"
    if phase == "hidden" and can_sleep and away >= delay:
        return "sleep"
    return None


def _controller(control):
    from System.Reflection import BindingFlags as F
    kind = control.GetType()
    while kind:
        for field in kind.GetFields(F.Instance | F.NonPublic | F.Public | F.DeclaredOnly):
            if field.FieldType.Name == "CoreWebView2Controller":
                return field.GetValue(control)
        kind = kind.BaseType
    return None


class TrayPage:
    def __init__(self, window, busy, log, seconds=CLOSE_AFTER, delay=SLEEP_AFTER, auto=True,
                 release_early=False, on_hide=None, edit_menu=False):
        self.w, self.busy, self.log = window, busy, log
        self.on_hide = on_hide
        self.seconds, self.delay, self.auto = seconds, delay, auto
        self.lock = threading.RLock()
        self.timer = self.asleep = self.since = None
        self.phase, self.stopped = "shown", False
        self._wake_failed = False
        self.allow_close = False
        self._told = set()
        self.keep = False
        self.release_early = release_early
        self.early = False
        self._edit_menu_url = None
        if edit_menu:
            window.events.before_show += self._initial_edit_menu

    def _initial_edit_menu(self):
        # before_show runs on the WinForms thread with pywebview's resolved URL.
        self._edit_menu_url = self.w.real_url
        self._install_edit_menu(self.w.native.webview)

    def _install_edit_menu(self, control):
        home = self._edit_menu_url
        if not home or not hasattr(control, "CoreWebView2InitializationCompleted"):
            return

        def enable(core):
            # The handler must be in place before WebView2 can show a native menu.
            core.ContextMenuRequested += lambda sender, event: _edit_menu_requested(home, sender, event)
            core.Settings.AreDefaultContextMenusEnabled = True

        def ready(sender, args):
            if args.IsSuccess:
                self._try("edit menu", lambda: enable(sender.CoreWebView2))

        if control.CoreWebView2 is None:
            control.CoreWebView2InitializationCompleted += ready
        else:
            self._try("edit menu", lambda: enable(control.CoreWebView2))

    @property
    def closed(self):
        return self.phase == "closed"

    def _try(self, what, fn):
        try:
            fn()
            return True
        except Exception as exc:
            if what not in self._told:
                self._told.add(what)
                self.log("tray " + what, repr(exc))
            return False

    def _ui(self, operation):
        from System import Action
        form = self.w.native
        results = []
        def run():
            try:
                results.append((operation(form), None))
            except Exception as exc:
                results.append((None, exc))
        form.Invoke(Action(run))
        value, error = results[0]
        if error:
            raise error
        return value

    def _later(self, delay):
        if not self.auto:
            return
        self.timer = threading.Timer(delay, self._rest, (self.since,))
        self.timer.daemon = True
        self.timer.start()

    def stop_media(self):
        # Native minimize may leave document.hidden false in WinForms WebView2.
        if self.phase == "shown" and self.w.events.loaded.is_set():
            self._try("stop media", lambda: self._start_query(STOP_MEDIA))

    def hide(self):
        with self.lock:
            if self.stopped or (self.phase != "shown" and not self._wake_failed):
                return
            self.early = self.release_early is True
            # Hiding only the form can leave document.hidden false.
            self._try("hide browser", lambda: self._visible(False))
            self.w.hide()
            self._wake_failed = False
            self.phase, self.since, self.keep = "hidden", time.monotonic(), False
            if self.on_hide:
                self.on_hide()
            self._later(self.delay)

    def _rest(self, since):
        self._try("rest", lambda: self.tick(expected=since))
        with self.lock:
            if self.stopped or self.since != since or self.closed:
                return
            self.timer = None
            # A suspended document with a draft or dialog cannot make progress
            # until Show resumes it. There is nothing to poll in the meantime.
            if self.phase == "asleep" and self.keep:
                return
            remaining = self._release_after() - (time.monotonic() - since)
            self._later(remaining if self.phase == "asleep" and remaining > 0 else 5)

    def _release_after(self):
        if self.early and self.phase == "asleep":
            return min(self.seconds, EARLY_RELEASE_AFTER)
        return self.seconds

    def _ask(self):
        # A slow page must not block Show or Quit.
        with self.lock:
            if self.stopped or self.phase != "hidden":
                return None
            query = self._start_query(ASK)
        return self._query_result(query, 1500)

    def _start_query(self, script):
        return self._ui(lambda form: form.webview.ExecuteScriptAsync(script))

    @staticmethod
    def _query_result(query, timeout_ms):
        if query.Wait(timeout_ms):
            return json.loads(query.Result)
        return None

    def tick(self, now=None, expected=None):
        with self.lock:
            phase, since, keep = self.phase, self.since, self.keep
            if self.stopped or since is None or self.closed or (expected is not None and expected != since):
                return
        waiting = False
        if phase == "hidden":
            if not self.w.events.loaded.is_set() or not self.w.events._pywebviewready.is_set():
                return
            state = self._ask()
            if not isinstance(state, dict):
                return
            waiting, keep = state.get("waiting", True), state.get("keep", True)
        busy = self.busy()
        with self.lock:
            if self.stopped or (self.phase, self.since) != (phase, since):
                return
            away = (time.monotonic() if now is None else now) - since
            # Retry failed suspends until the page can safely be released.
            can_sleep = away < self.seconds or keep or busy
            step = next_step(phase, away, waiting, keep or busy, can_sleep,
                             self.delay, self._release_after())
            if step == "sleep" and self._try("sleep", self._sleep):
                self.phase, self.keep = "asleep", keep
            elif step == "close" and self._try("release", self._close):
                self.phase, self.asleep = "closed", None
            return step

    def _cancel(self):
        if self.timer:
            self.timer.cancel()
        self.timer = self.since = None

    def show(self):
        with self.lock:
            if self.stopped:
                return
            self._cancel()
            if self.closed:
                if not self._try("reopen", self._open):
                    raise RuntimeError("Could not reopen Lanes. Try opening it again.")
            elif self.phase != "shown":
                self._wake_failed = not self._try("wake", self._wake)
            # Keep the form usable even if only control visibility worked.
            # Preserve the browser phase so the next Show retries the wake.
            if not self._wake_failed:
                self.phase, self.asleep = "shown", None
            self.w.show()
            self.w.restore()

    def send(self, script):
        with self.lock:
            if self.stopped:
                return
            if self.phase != "shown":
                self.show()
            if not self.w.events.loaded.wait(12):
                raise RuntimeError("Lanes is still opening. Try again.")
            return self.w.evaluate_js(script)

    def stop(self):
        with self.lock:
            if self.stopped:
                return
            self.stopped = True
            self._cancel()
        # Stop accepting work while quit_all shuts down the app's services.
        # The final drain repeats the gate in case the page was still loading.
        if self.phase in ("shown", "hidden"):
            self._try("quit gate", lambda: self._start_query(QUIT_BRIDGE))

    def destroy(self):
        """Quit from a worker while WinForms can still deliver bridge replies."""
        self.stop()
        if not self.closed:
            if self.phase == "asleep":
                self._ui(lambda form: form.webview.CoreWebView2.Resume())
            self._drain_bridge()
        self.allow_close = True
        self.w.destroy()

    def _drain_bridge(self):
        if self.phase == "shown":
            self._try("hide browser", lambda: self._visible(False))
            self._try("hide window", self.w.hide)
        deadline = time.monotonic() + QUIT_DRAIN
        idle = False
        while (remaining := deadline - time.monotonic()) > 0:
            query = self._start_query(QUIT_BRIDGE)
            waiting = self._query_result(query, max(0, int((deadline - time.monotonic()) * 1000)))
            # Allow the WinForms continuation for the last reply to run too.
            if waiting is False and idle:
                return
            idle = waiting is False
            time.sleep(max(0, min(.05, deadline - time.monotonic())))
        raise TimeoutError("WebView2 bridge replies did not settle before quit.")

    def _visible(self, on):
        def visible(form):
            if not on and self.w.events.loaded.is_set():
                self._try("stop media", lambda: form.webview.ExecuteScriptAsync(STOP_MEDIA))
            form.webview.Visible = on
            controller = _controller(form.webview)
            if controller is None:
                raise RuntimeError("WebView2 controller unavailable. Using control visibility.")
            controller.IsVisible = on
        self._ui(visible)

    def _memory(self, core, low):
        from Microsoft.Web.WebView2.Core import CoreWebView2MemoryUsageTargetLevel as Level
        core.MemoryUsageTargetLevel = Level.Low if low else Level.Normal

    def _sleep(self):
        def sleep(form):
            if form.Visible:
                raise RuntimeError("The window is visible.")
            core = form.webview.CoreWebView2
            self._try("memory target", lambda: self._memory(core, True))
            return core.TrySuspendAsync()
        self.asleep = self._ui(sleep)
        if not self.asleep.Wait(1500) or not self.asleep.Result:
            raise RuntimeError("WebView2 did not suspend.")

    def _wake(self):
        def wake(form):
            core = form.webview.CoreWebView2
            if core is not None:
                core.Resume()
                self._try("memory target", lambda: self._memory(core, False))
        try:
            self._ui(wake)
        finally:
            self._visible(True)

    def _close(self):
        def release(form):
            if form.Visible:
                raise RuntimeError("The window is visible.")
            if self.phase == "asleep" and not form.webview.CoreWebView2.IsSuspended:
                self.phase = "hidden"
                raise RuntimeError("The browser woke up. Rechecking before disposal.")
            form.Controls.Remove(form.webview)
            form.webview.Dispose()
        self._ui(release)
        events = self.w.events
        for event in (events.loaded, events.before_load, events._pywebviewready):
            event.clear()

    def _open(self):
        def create(form):
            old = form.browser
            browser = type(old)(form, self.w, old.user_data_folder)
            form.browser, form.webview = browser, browser.webview
            self._install_edit_menu(form.webview)
        self._ui(create)
