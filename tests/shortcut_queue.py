"""Exercise the real Windows shortcut queue, without any real keyboard bindings.

Run python -B tests/shortcut_queue.py on Windows. Only private REFRESH messages
are sent to threads created by this test. No key input or native hooks.
"""
import ast
import ctypes
import importlib.util
import os
from pathlib import Path
from queue import SimpleQueue
import subprocess
import sys
from threading import Event, Lock, Thread, get_native_id
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load_code():
    """Do not load the desktop application, profile or integration modules."""
    path = ROOT / "lanes_app.pyw"
    tree = ast.parse(path.read_text("utf8"))
    tree.body = [node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name == "hotkey_thread"]
    assert len(tree.body) == 1
    store = SimpleNamespace(get=lambda key, default=None: True if key == "quick_search_hotkey" else default)
    substitutes = dict(store=store, lanes=SimpleNamespace(profiles=lambda: {}),
                       explorer_buttons=SimpleNamespace(SLOTS=(), ExplorerButtons=lambda dispatch: object()))
    spec = importlib.util.spec_from_file_location("queue_subject", ROOT / "action_keys.py")
    keys = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, substitutes):
        spec.loader.exec_module(keys)
    return compile(tree, str(path), "exec"), keys


class QueueProbe:
    """Delegate only message-queue operations to Windows, never registration."""

    def __init__(self, refresh):
        self.refresh = refresh
        self.waiting = SimpleQueue()
        self.messages = []
        self.posts = []
        self.bound = set()
        self.released = set()
        self.pause = False
        self.held = Event()
        self.resume = Event()
        self.owner = None

    def RegisterHotKey(self, window, identifier, flags, key):
        assert window is None and get_native_id() == self.owner
        assert identifier not in self.bound
        self.bound.add(identifier)
        return True

    def UnregisterHotKey(self, window, identifier):
        assert window is None and get_native_id() == self.owner
        self.bound.remove(identifier)
        self.released.add(identifier)
        return True

    def PeekMessageW(self, *args):
        assert self.owner == get_native_id()
        return ctypes.windll.user32.PeekMessageW(*args)

    def GetMessageW(self, ref, *args):
        assert self.owner == get_native_id()
        self.waiting.put(len(self.messages))
        result = ctypes.windll.user32.GetMessageW(ref, *args)
        assert result > 0 and ref._obj.message == self.refresh and not ref._obj.hWnd
        self.messages.append(ref._obj.message)
        if self.pause:
            self.held.set()
            assert self.resume.wait(10), "Timeout waiting for the simulated Quit"
        return result

    def PostThreadMessageW(self, thread, message, wparam, lparam):
        assert thread == self.owner and thread != get_native_id()
        assert (message, wparam, lparam) == (self.refresh, 0, 0)
        result = ctypes.windll.user32.PostThreadMessageW(thread, message, wparam, lparam)
        self.posts.append(result)
        return result


def confirm_wait(owner):
    # The owner has signalled entry into GetMessage. Independently require
    # Windows to report that this specific thread is waiting before Quit.
    ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    code = f"""
    $ErrorActionPreference = 'Stop'
    $thread = (Get-Process -Id {os.getpid()}).Threads | Where-Object Id -eq {owner}
    if ($null -eq $thread -or $thread.ThreadState -ne 'Wait') {{ exit 1 }}
    Write-Output $thread.WaitReason
    """
    result = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", code],
                            capture_output=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
    assert result.returncode == 0, "Windows did not confirm the waiting queue owner"
    print("PASS Windows queue thread in Wait before Quit", result.stdout.decode().strip())


def cycle(code, keys, *, pending=False, verify_wait=False):
    user = QueueProbe(keys.REFRESH)
    windll = SimpleNamespace(user32=user, kernel32=ctypes.windll.kernel32)
    keys.ctypes = SimpleNamespace(windll=windll, byref=ctypes.byref)
    saved = []
    keys.store.put = lambda k, v: saved.append((k, v))
    lock, ready = Lock(), Event()
    env = dict(ctypes=keys.ctypes, sys=sys, _exit_lock=lock, QUITTING=[False],
               store=keys.store, action_keys=keys, HOTKEYS={"S": "shot"}, HOTKEYS_READY=ready,
               HOTKEYS_SHIFT=[], HOTKEYS_TAKEN=[], HOTKEYS_OFF=[], _types_a_letter=lambda *_: False)
    exec(code, env)
    errors = []

    def run():
        user.owner = get_native_id()
        try:
            env["hotkey_thread"]()
        except BaseException as error:
            errors.append(error)

    worker = Thread(target=run, daemon=True)
    worker.start()
    try:
        assert ready.wait(5) and user.waiting.get(timeout=5) == 0
        assert worker.native_id == user.owner == keys.THREAD
        assert keys.save(1, ["show"])["bound"] == [1]
        assert user.waiting.get(timeout=5) == 1
        assert user.bound == {1, keys.SEARCH_ID, keys.ID_BASE + 1}
        if verify_wait:
            confirm_wait(user.owner)
        if pending:
            # Queue a second save and stop between GetMessage and dispatch.
            result = []

            def requester():
                try:
                    result.append(keys.save(2, ["show"]))
                except RuntimeError as exc:
                    result.append(str(exc))

            user.pause = True
            caller = Thread(target=requester, daemon=True)
            caller.start()
            assert user.held.wait(3)
        lock.acquire()
        keys.request_stop()
        user.resume.set()
        worker.join(5)
        assert not worker.is_alive(), "GetMessage did not exit after request_stop"
        if errors:
            raise errors[0]
        if pending:
            caller.join(5)
            assert not caller.is_alive() and result == ["The shortcut thread stopped."]
        assert saved == [("action_keys", {"1": ["show"]})]
        assert user.messages == [keys.REFRESH, keys.REFRESH]
        assert not user.bound and user.released == {1, keys.SEARCH_ID, keys.ID_BASE + 1}
        assert keys.THREAD == 0 and not keys.BOUND and not keys.SEARCH_BOUND
        assert keys.EXPLORER is None and keys.REQUESTS.empty()
        keys.request_stop()  # no stale post to a former owner
        assert user.posts == [1] * (3 if pending else 2)
    finally:
        user.resume.set()
        if worker.is_alive():
            lock.acquire(blocking=False)
            keys.request_stop()
            worker.join(2)


if __name__ == "__main__":
    if os.name != "nt" or not __debug__:
        sys.exit("Windows and Python assertions required")
    code, keys = load_code()
    for i in range(10):
        cycle(code, keys, verify_wait=i == 0)
        cycle(code, keys, pending=True)
    print("PASS 20 Windows queue cycles, 10 idle wakes and 10 interrupted saves")
    print("PASS owner cleanup, no stale post, simulated bindings only")
