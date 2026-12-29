"""One gateway to the main WebView2. Keep the shell and engine alive in the tray."""
import json
import threading
import time


SLEEP_AFTER, CLOSE_AFTER = 3, 600
ASK = """(() => {
  const callbacks = window.pywebview?._returnValuesCallbacks;
  const waiting = !callbacks || Object.values(callbacks).some(group => Object.keys(group).length);
  const open = !!document.querySelector(".modal-bg,dialog[open],[aria-modal=true]:not([hidden])");
  const keep = open || (window.lanesCanRest ? !window.lanesCanRest() : !window.typedLeft || window.typedLeft());
  return {waiting, keep};
})()"""
READY = "typeof api !== 'undefined' && !!api"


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
    def __init__(self, window, busy, log, seconds=CLOSE_AFTER, delay=SLEEP_AFTER, auto=True):
        self.w, self.busy, self.log = window, busy, log
        self.seconds, self.delay, self.auto = seconds, delay, auto
        self.lock = threading.RLock()
        self.timer = self.asleep = self.since = None
        self.phase, self.stopped = "shown", False
        self._told = set()
        self.keep = False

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

    def hide(self):
        with self.lock:
            if self.stopped or self.phase != "shown":
                return
            # Hiding only the form can leave document.hidden false.
            self._try("hide browser", lambda: self._visible(False))
            self.w.hide()
            self.phase, self.since, self.keep = "hidden", time.monotonic(), False
            self._later(self.delay)

    def _rest(self, since):
        self._try("rest", lambda: self.tick(expected=since))
        with self.lock:
            if self.stopped or self.since != since or self.closed:
                return
            remaining = self.seconds - (time.monotonic() - since)
            self._later(remaining if self.phase == "asleep" and remaining > 0 else 5)

    def _ask(self):
        # A slow page must not block Show or Quit.
        query = self._ui(lambda form: form.webview.ExecuteScriptAsync(ASK))
        if query.Wait(1500):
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
                             self.delay, self.seconds)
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
                self._try("wake", self._wake)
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
            self.stopped = True
            self._cancel()

    def _visible(self, on):
        def visible(form):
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
        self._ui(create)
