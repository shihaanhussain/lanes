"""Remember the main WinForms window in monitor-relative native pixels."""
import ctypes


def valid(saved):
    if not isinstance(saved, dict) or not isinstance(saved.get("screen"), str):
        return False
    limits = {"dpi": (48, 960), "x": (-131072, 131072), "y": (-131072, 131072),
              "width": (1, 131072), "height": (1, 131072)}
    return all(type(saved.get(k)) is int and lo <= saved[k] <= hi for k, (lo, hi) in limits.items())


def fit(saved, work, dpi, same):
    """Scale normal bounds, then keep the entire title bar on a working display."""
    x, y, width, height = work
    def scale(key):
        return round(saved[key] * dpi / saved["dpi"])
    w = min(width, max(round(940 * dpi / 96), scale("width")))
    h = min(height, max(round(600 * dpi / 96), scale("height")))
    dx = min(width-w, max(0, scale("x"))) if same else (width-w)//2
    dy = min(height-h, max(0, scale("y"))) if same else (height-h)//2
    return x+dx, y+dy, w, h


def _dpi(form):
    try:
        return ctypes.windll.user32.GetDpiForWindow(ctypes.c_void_p(form.Handle.ToInt64())) or 96
    except AttributeError:
        return 96


def capture(form):
    from System.Windows.Forms import Screen, FormWindowState
    normal = form.WindowState == FormWindowState.Normal
    rect = form.Bounds if normal else form.RestoreBounds
    screen = Screen.FromRectangle(rect)
    area = screen.WorkingArea
    saved = dict(screen=str(screen.DeviceName), dpi=_dpi(form),
                 x=rect.X-area.X, y=rect.Y-area.Y, width=rect.Width, height=rect.Height,
                 maximized=form.WindowState == FormWindowState.Maximized)
    return saved if valid(saved) else None


def restore(form, saved):
    if not valid(saved):
        return
    from System.Drawing import Point, Rectangle, Size
    from System.Windows.Forms import Screen, FormStartPosition, FormWindowState
    match = next((s for s in Screen.AllScreens if str(s.DeviceName) == saved["screen"]), None)
    area = (match or Screen.PrimaryScreen).WorkingArea
    if area.Width <= 0 or area.Height <= 0:
        return
    form.StartPosition = FormStartPosition.Manual
    # Place the hidden native handle first so Windows can apply a different monitor DPI.
    form.Location = Point(area.X, area.Y)
    dpi = _dpi(form)
    bounds = fit(saved, (area.X, area.Y, area.Width, area.Height), dpi, match is not None)
    form.MinimumSize = Size(min(area.Width, round(940*dpi/96)), min(area.Height, round(600*dpi/96)))
    form.Bounds = Rectangle(*bounds)
    if saved.get("maximized") is True:
        form.WindowState = FormWindowState.Maximized


def attach(window, path, load, save, log):
    # Both pywebview events are synchronous on the WinForms UI thread.
    def before_show():
        try:
            restore(window.native, load(path, None))
        except Exception as exc:
            log("window position restore", repr(exc))

    def closing():
        try:
            saved = capture(window.native)
            if saved:
                save(path, saved)
        except Exception as exc:
            log("window position save", repr(exc))

    window.events.before_show += before_show
    window.events.closing += closing
