"""Optional VPN reconnect for one confirmed Windows profile, for this session only.

Call stop() before manual connection changes. It drains an in-flight reconnect
so a late dial cannot undo a disconnect. Never log provider data or credentials.
"""
import threading

_POLL = 30
_DELAYS = (5, 15, 45)
_BUDGET = 6
_control = threading.RLock()
_dial = threading.Lock()
_lock = threading.Lock()
_current = None
_message = ""


def state():
    with _lock:
        return dict(id=_current[0] if _current else "", message=_message)


def _update(session, text, end=False):
    global _current, _message
    with _lock:
        if _current is session:
            _message = text
            if end:
                _current = None


def stop():
    """Cancel reads and scheduled attempts. Allow an already submitted dial to finish."""
    global _current, _message
    with _control:
        with _lock:
            if _current:
                _current[1].set()
            _current, _message = None, ""
        with _dial:
            pass
        return state()


def start(id):
    """Arm only after the caller has confirmed a successful interactive connection."""
    global _current, _message
    if not isinstance(id, str) or not id.strip():
        raise ValueError("Choose a connected VPN profile.")
    with _control:
        with _lock:
            if _current and _current[0] == id:
                return dict(id=id, message=_message)
        stop()
        session = (id, threading.Event())
        with _lock:
            _current, _message = session, "Auto-reconnect is on for this session."
        try:
            threading.Thread(target=_watch, args=(session,), name="Lanes VPN retry", daemon=True).start()
        except Exception:
            _update(session, "Auto-reconnect could not start.", end=True)
            raise
        return state()


def _status(profiles, target):
    selected = [p for p in profiles if p["id"] == target]
    if len(selected) != 1:
        return "missing"
    if any(p["status"] != "disconnected" or p["connected"] is not False
           for p in profiles if p["id"] != target):
        return "other"
    row = selected[0]
    if row["status"] == "connected" and row["connected"] is True:
        return "connected"
    if row["status"] == "disconnected" and row["connected"] is False:
        return "disconnected"
    return "busy"


def _watch(session):
    try:
        import vpn_windows
        _monitor(session, vpn_windows)
    except Exception:
        _update(session, "Auto-reconnect stopped. Check the VPN in Windows.", end=True)


def _monitor(session, backend):
    target, cancel = session
    delay, attempts, total, uncertain = None, 0, 0, 0
    while not cancel.wait(_POLL if delay is None else delay):
        status = _status(backend.profiles(), target)
        if cancel.is_set():
            return
        if status == "missing":
            return _update(session, "Saved VPN profile unavailable. Auto-reconnect stopped.", end=True)
        if status == "other":
            return _update(session, "Another VPN is active or changing. Auto-reconnect stopped.", end=True)
        if status == "busy":
            uncertain += 1
            if uncertain >= 3:
                return _update(session, "VPN status unclear. Check the connection in Windows.", end=True)
            _update(session, "Waiting for Windows to confirm VPN status.")
            delay = None
            continue
        uncertain = 0
        if status == "connected":
            attempts, delay = 0, None
            _update(session, "Auto-reconnect is on for this session.")
            continue

        # Only disconnected readings before and after a delay allow a dial.
        if delay is None:
            delay = _DELAYS[attempts]
            _update(session, f"VPN disconnected. Checking again in {delay} seconds.")
            continue
        with _dial:
            if cancel.is_set():
                return
            _update(session, f"Reconnecting VPN (attempt {attempts+1} of {len(_DELAYS)}).")
            result = backend.reconnect(target)
        if cancel.is_set():
            return
        total += 1
        attempts += 1
        if total >= _BUDGET:
            return _update(session, "Session retry limit reached. Check VPN status.", end=True)
        if result.get("ok") is True:
            _update(session, "VPN reconnected.")
            delay, attempts = None, 0
        elif result.get("retryable") is not True:
            return _update(session, "Auto-reconnect stopped. Connect manually in Windows.", end=True)
        elif attempts == len(_DELAYS):
            return _update(session, "VPN retry limit reached. Connect manually.", end=True)
        else:
            delay = _DELAYS[attempts]
            _update(session, f"VPN disconnected. Retrying in {delay} seconds.")
