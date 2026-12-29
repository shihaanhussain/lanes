"""Keep the WinForms shell and engine alive while its WebView2 rests in the tray."""
import threading
import time


class TrayPage:
    def __init__(self, window, busy, log, seconds=600, delay=2):
        self.w, self.busy, self.log = window, busy, log
        self.seconds, self.delay = seconds, delay
        self.lock = threading.RLock()
        self.timer = self.asleep = self.since = None
        self.closed = self.stopped = False
        self.serial = 0

    def ui(self, operation):
        from System import Action
        form = self.w.native
        errors = []
        def run():
            try:
                operation(form)
            except Exception as exc:
                errors.append(exc)
        form.Invoke(Action(run))
        if errors:
            raise errors[0]

    def _later(self, delay):
        self.timer = threading.Timer(delay, self._rest, (self.serial,))
        self.timer.daemon = True
        self.timer.start()

    def hide(self):
        with self.lock:
            if self.stopped or self.since is not None:
                return
            # Hiding just the form leaves the browser controller visible.
            self.ui(lambda form: setattr(form.webview, "Visible", False))
            self.w.hide()
            self.since = time.monotonic()
            self._later(self.delay)

    def _rest(self, serial):
        with self.lock:
            if self.stopped or self.serial != serial or self.since is None or self.closed:
                return
            try:
                if self.busy() or not self.w.events.loaded.is_set():
                    return self._later(5)
                if self.asleep is None:
                    # Never discard a document that could still be awaiting a reply.
                    # Bound the wait so a stalled page cannot block Show or Quit.
                    checks = []
                    self.ui(lambda form: checks.append(form.webview.ExecuteScriptAsync(
                        "window.lanesCanRest?.() === true")))
                    if not checks[0].Wait(1500) or checks[0].Result != "true":
                        return self._later(5)
                    def sleep(form):
                        if not form.Visible:
                            form.webview.Visible = False
                            self.asleep = form.webview.CoreWebView2.TrySuspendAsync()
                    self.ui(sleep)
                    if self.asleep is None:
                        return
                if not self.asleep.IsCompleted:
                    return self._later(.25)
                if self.asleep.IsFaulted or self.asleep.IsCanceled or not self.asleep.Result:
                    self.asleep = None
                    return self._later(5)
                remaining = self.seconds - (time.monotonic() - self.since)
                if remaining > 0:
                    return self._later(remaining)
                def release(form):
                    if form.Visible or not form.webview.CoreWebView2.IsSuspended:
                        return
                    form.webview.Dispose()
                    self.closed = True
                    self.w.events.loaded.clear()
                    self.w.events._pywebviewready.clear()
                self.ui(release)
                if self.closed:
                    self.asleep = None
            except Exception as exc:
                self.log("tray sleep", repr(exc))

    def _cancel(self):
        self.serial += 1
        if self.timer:
            self.timer.cancel()
        self.timer = self.since = None

    def show(self):
        with self.lock:
            if self.stopped:
                return
            self._cancel()
            def wake(form):
                if self.closed:
                    from webview.platforms import winforms
                    browser = winforms.Chromium.EdgeChrome(form, self.w, winforms.cache_dir)
                    form.browser, form.webview = browser, browser.webview
                    self.closed = False
                else:
                    core = form.webview.CoreWebView2
                    if core is not None:
                        core.Resume()
                    form.webview.Visible = True
            self.ui(wake)
            self.asleep = None
            self.w.show()
            self.w.restore()

    def send(self, script):
        with self.lock:
            if self.stopped:
                return
            if self.since is not None or self.closed:
                self.show()
            if not self.w.events.loaded.wait(12):
                raise RuntimeError("Lanes is still opening. Try again.")
            return self.w.evaluate_js(script)

    def stop(self):
        with self.lock:
            self.stopped = True
            self._cancel()
