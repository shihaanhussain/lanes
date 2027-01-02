"""Optional process-local text history. Nothing is read until explicitly enabled.

The clipboard belongs to Windows. Content is untrusted. Ignore private, unknown
and malformed formats before requesting text. Never store the history on disk.
"""
import ctypes as ct
from ctypes import wintypes as wt
import re
import threading
import time
import uuid

LIMIT = 50
MAX_BYTES = 16 * 1024
TEXT = 13  # CF_UNICODETEXT
_HISTORY = "CanIncludeInClipboardHistory"
_CLOUD = "CanUploadToCloudClipboard"
_EXCLUDE = "ExcludeClipboardContentFromMonitorProcessing"
_COMPANIONS = {"HTML Format", "Rich Text Format", "Rich Text Format Without Objects",
               "UniformResourceLocator", "UniformResourceLocatorW", "text/html", "text/plain"}
_MANAGERS = ("keepass", "1password", "bitwarden", "dashlane", "lastpass", "enpass",
             "nordpass", "protonpass", "roboform", "keeperpassword", "passwordsafe")
_SENSITIVE = re.compile(
    r"(?i)(?:\b(?:password|passwd|passphrase|bearer|access[_ -]?token|api[_ -]?key|"
    r"secret|private[_ -]?key|verification code|security code|one.time code|otp)\b"
    r"|(?:sk-|gh[pousr]_|github_pat_|AKIA|-----BEGIN [A-Z ]*PRIVATE KEY)"
    r"|\b[a-z]+://[^\s/@]+:[^\s/@]+@|(?:\d[ -]?){13,19}\b"
    r"|(?:^|\s)\d{4,8}(?:$|\s)|\beyJ[\w-]+\.[\w-]+\.)"
)


def _acceptable(text):
    if not isinstance(text, str) or len(text) > MAX_BYTES // 2 or not text.strip() or "\0" in text:
        return False
    try:
        if len(text.encode("utf-16-le")) + 2 > MAX_BYTES:
            return False
    except UnicodeError:
        return False
    value = text.strip()
    if _SENSITIVE.search(value):
        return False
    # Reject credential-shaped mixed strings and long opaque tokens conservatively.
    if not any(c.isspace() for c in value) and not value.lower().startswith(("https://", "http://")):
        if len(value) >= 24 and re.fullmatch(r"[\w+/=.-]+", value):
            return False
        if len(value) >= 7 and any(c.isalpha() for c in value) and any(c.isdigit() for c in value):
            return False
    return True


def _safe_formats(formats, flag):
    """Allow only known text formats and explicit DWORD consent flags."""
    if TEXT not in formats:
        return False
    for fmt in formats:
        if fmt in (1, 7, TEXT, 16) or fmt in _COMPANIONS:
            continue
        if fmt in (_HISTORY, _CLOUD) and flag(fmt) == b"\x01\0\0\0":
            continue
        return False
    return True


def copy_generated(text):
    """Apply OS exclusion flags without enabling or reading clipboard history."""
    if type(text) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", text):
        return False
    try:
        _Windows().write(text)
        return True
    except OSError:
        return False


class _Windows:
    """Win32 calls are configured lazily and run only for an opted-in session."""
    def __init__(self):
        self.u = u = ct.WinDLL("user32", use_last_error=True)
        self.k = k = ct.WinDLL("kernel32", use_last_error=True)
        ptr, uint = ct.c_void_p, wt.UINT
        def bind(fn, result, *args):
            fn.restype, fn.argtypes = result, args
        bind(u.OpenClipboard, wt.BOOL, ptr)
        bind(u.GetClipboardSequenceNumber, wt.DWORD)
        bind(u.EnumClipboardFormats, uint, uint)
        bind(u.GetClipboardFormatNameW, ct.c_int, uint, wt.LPWSTR, ct.c_int)
        bind(u.GetClipboardData, ptr, uint)
        bind(u.GetClipboardOwner, ptr)
        bind(u.GetWindowThreadProcessId, wt.DWORD, ptr, ct.POINTER(wt.DWORD))
        bind(u.RegisterClipboardFormatW, uint, wt.LPCWSTR)
        bind(u.SetClipboardData, ptr, uint, ptr)
        bind(u.CreateWindowExW, ptr, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
             ct.c_int, ct.c_int, ct.c_int, ct.c_int, ptr, ptr, ptr, ptr)
        bind(u.DestroyWindow, wt.BOOL, ptr)
        bind(k.GlobalSize, ct.c_size_t, ptr)
        bind(k.GlobalLock, ptr, ptr)
        bind(k.GlobalUnlock, wt.BOOL, ptr)
        bind(k.GlobalAlloc, ptr, uint, ct.c_size_t)
        bind(k.GlobalFree, ptr, ptr)

    def sequence(self):
        return self.u.GetClipboardSequenceNumber()

    def _formats(self):
        formats, last = {}, 0
        buf = ct.create_unicode_buffer(256)
        for _ in range(64):
            ct.set_last_error(0)
            last = self.u.EnumClipboardFormats(last)
            if not last:
                return {} if ct.get_last_error() else formats
            if last >= 0xc000:
                if not self.u.GetClipboardFormatNameW(last, buf, len(buf)):
                    return {}
                formats[buf.value] = last
            else:
                formats[last] = last
        return {}

    def _bytes(self, fmt, cap):
        handle = self.u.GetClipboardData(fmt)
        size = self.k.GlobalSize(handle) if handle else 0
        if not 0 < size <= cap:
            return b""
        address = self.k.GlobalLock(handle)
        if not address:
            return b""
        try:
            return ct.string_at(address, size)
        finally:
            self.k.GlobalUnlock(handle)

    def read(self, expected):
        if not self.u.OpenClipboard(None):
            raise BlockingIOError()
        try:
            if self.sequence() != expected:
                return None
            formats = self._formats()
            if not _safe_formats(formats, lambda f: self._bytes(formats[f], 64)[:4]):
                return None
            pid = wt.DWORD()
            owner = self.u.GetClipboardOwner()
            if owner and self.u.GetWindowThreadProcessId(owner, ct.byref(pid)):
                import psutil
                try:
                    name = psutil.Process(pid.value).name().lower().replace(" ", "")
                except psutil.Error:
                    return None
                if any(m in name for m in _MANAGERS):
                    return None
            data = self._bytes(TEXT, MAX_BYTES)
            if not data or len(data) % 2:
                return None
            value, sep, _ = data.decode("utf-16-le").partition("\0")
            return value if sep and self.sequence() == expected else None
        finally:
            self.u.CloseClipboard()

    def write(self, text):
        # Publish the exclusion marker BEFORE text. Do not hand unmarked
        # history to the Windows clipboard service if a marker fails.
        u, k = self.u, self.k
        owner = u.CreateWindowExW(0, "STATIC", "", 0, 0, 0, 0, 0, None, None, None, None)
        if not owner:
            raise OSError()
        pending = {}
        try:
            for fmt, data in ((_EXCLUDE, b"\0"*4), (_HISTORY, b"\0"*4), (_CLOUD, b"\0"*4),
                              (TEXT, (text+"\0").encode("utf-16-le"))):
                key = fmt if fmt == TEXT else u.RegisterClipboardFormatW(fmt)
                handle = k.GlobalAlloc(0x42, len(data)) if key else None
                if not handle:
                    raise OSError()
                pending[key] = handle
                address = k.GlobalLock(handle)
                if not address:
                    raise OSError()
                try:
                    ct.memmove(address, data, len(data))
                finally:
                    k.GlobalUnlock(handle)
            if not u.OpenClipboard(owner):
                raise BlockingIOError()
            try:
                if not u.EmptyClipboard():
                    raise OSError()
                for key in list(pending):
                    if not u.SetClipboardData(key, pending[key]):
                        raise OSError()
                    del pending[key]  # ownership passed to Windows
            finally:
                u.CloseClipboard()
        finally:
            for handle in pending.values():
                k.GlobalFree(handle)
            u.DestroyWindow(owner)


class _Session:
    def __init__(self, factory=_Windows):
        self.factory = factory
        self.lock = threading.RLock()
        self.items = []
        self.backend = self.stop = None
        self.revision = self.last = 0

    def state(self, revision=None):
        with self.lock:
            result = dict(enabled=self.backend is not None, revision=self.revision)
            if revision != self.revision:
                result["items"] = [dict(item) for item in self.items]
            return result

    def enable(self, enabled):
        if type(enabled) is not bool:
            raise ValueError("Choose whether to enable history.")
        with self.lock:
            if enabled == (self.backend is not None):
                return self.state()
            if enabled:
                backend = self.factory()
                self.last = backend.sequence()
                self.stop = threading.Event()
                self.backend = backend
                threading.Thread(target=self._watch, args=(self.stop,), daemon=True,
                                 name="Lanes clipboard history").start()
            else:
                self.stop.set()
                self.backend = self.stop = None
                self.items.clear()
            self.revision += 1
            return self.state()

    def _watch(self, stop):
        while not stop.wait(.35):
            self._poll(stop)

    def _poll(self, stop):
        with self.lock:
            if stop is not self.stop or not self.backend:
                return
            backend = self.backend
            seq = backend.sequence()
            if not seq or seq == self.last or not self.last:
                self.last = seq
                return
            revision = self.revision
        try:
            text = backend.read(seq)
        except BlockingIOError:
            return
        except Exception:
            text = None
        with self.lock:
            if self.stop is not stop or revision != self.revision:
                return
            self.last = seq
            if not _acceptable(text):
                return
            old = next((r for r in self.items if r["text"] == text), None)
            if old:
                self.items.remove(old)
            elif len(self.items) == LIMIT:
                last = next((r for r in reversed(self.items) if not r["pinned"]), None)
                if last is None:
                    return
                self.items.remove(last)
            item = old or dict(id=uuid.uuid4().hex, text=text, pinned=False)
            item["time"] = int(time.time())
            self.items.insert(0, item)
            self.revision += 1

    def clear(self):
        with self.lock:
            if self.backend:
                self.last = self.backend.sequence()
            self.items.clear()
            self.revision += 1
            return self.state()

    def change(self, item_id, action):
        with self.lock:
            item = next((r for r in self.items if r["id"] == item_id), None)
            if not item or not self.backend:
                raise ValueError("This item is no longer in history.")
            if action == "copy":
                try:
                    self.backend.write(item["text"])
                except OSError:
                    raise ValueError("Clipboard unavailable. Try again.") from None
                self.last = self.backend.sequence()
            elif action == "pin":
                item["pinned"] = not item["pinned"]
                self.revision += 1
            elif action == "delete":
                self.items.remove(item)
                self.revision += 1
            else:
                raise ValueError("Unknown history action.")
            return self.state()


_session = _Session()
state = _session.state
enable = _session.enable
clear = _session.clear


def pin(item_id):
    return _session.change(item_id, "pin")


def copy(item_id):
    return _session.change(item_id, "copy")


def delete(item_id):
    return _session.change(item_id, "delete")


def shutdown():
    enable(False)

