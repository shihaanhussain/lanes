"""Keep Home's read-only Windows integrations scoped to the WebView lifetime."""
import json
import os
import queue
import subprocess
import sys
import threading

from tray_page import TrayPage
from worker import end


WORKER_ARG = "--home-readings"
REQUEST_LIMIT = 256
# Media artwork is bounded to 4 MB before base64 encoding in quick.media_art.
REPLY_LIMIT = 5_400_000
READ_TIMEOUT = 30  # quick.run allows 25 seconds for WinRT.


def _levels():
    import sound_modes
    import vibrance

    volume = mute = None
    try:
        volume, mute = sound_modes.output_levels()
    except Exception:
        pass  # The output endpoint may vanish while the page is reading it.
    try:
        vibrance.displays()
        saturation = True
    except Exception:
        saturation = False
    return volume, mute, saturation


def _playback():
    import quick

    result = quick.run(quick.media())
    if result.get("available"):
        result["title"] = result["title"][:4096]
        result["artist"] = (result["artist"] or "")[:4096]
    return result


def is_media_source(source):
    return type(source) is str and len(source) == 24 and all(c in "0123456789abcdef" for c in source)


def _art(source):
    if not is_media_source(source):
        return None
    import quick

    return quick.run(quick.media_art(source))


def _network():
    import quick

    return quick.run(quick.dashboard_status())


_READERS = {"levels": _levels, "playback": _playback, "art": _art, "network": _network}
_UNAVAILABLE = "Home readings are unavailable. Try again."


class HomeUnavailable(RuntimeError):
    pass


def read_home(name, *args):
    return _READERS[name](*args)


def serve_home_readings(stdin, stdout):
    import sound_modes  # Register the source build's vendored Windows bindings.

    while line := stdin.readline(REQUEST_LIMIT + 1):
        if len(line) > REQUEST_LIMIT or not line.endswith(b"\n"):
            return
        try:
            request = json.loads(line)
            if type(request) is not list or len(request) not in (1, 2):
                raise ValueError(_UNAVAILABLE)
            name, *args = request
            if type(name) is not str or len(args) != (1 if name == "art" else 0):
                raise ValueError(_UNAVAILABLE)
            reply = json.dumps([True, read_home(name, *args)], allow_nan=False).encode("ascii")
        except Exception:
            reply = b"[false,null]"
        if len(reply) >= REPLY_LIMIT:
            reply = b"[false,null]"
        stdout.write(reply + b"\n")
        stdout.flush()


def _standard_pipe(handle_id, mode):
    import _winapi
    import msvcrt

    # A windowed executable can have redirected handles without Python streams.
    # Our file owns a duplicate so it can close independently of the runtime.
    current = _winapi.GetCurrentProcess()
    handle = _winapi.DuplicateHandle(current, _winapi.GetStdHandle(handle_id), current,
                                     0, False, _winapi.DUPLICATE_SAME_ACCESS)
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_BINARY | (os.O_RDONLY if mode == "rb" else os.O_WRONLY))
    except OSError:
        _winapi.CloseHandle(handle)
        raise
    return os.fdopen(fd, mode)


def run_home_readings():
    import _winapi

    with (_standard_pipe(_winapi.STD_INPUT_HANDLE, "rb") as stdin,
          _standard_pipe(_winapi.STD_OUTPUT_HANDLE, "wb") as stdout):
        serve_home_readings(stdin, stdout)


def _read_replies(stream, replies):
    try:
        with stream:
            while line := stream.readline(REPLY_LIMIT + 1):
                if len(line) > REPLY_LIMIT or not line.endswith(b"\n"):
                    break
                replies.put_nowait(line)
    except (OSError, ValueError, queue.Full):
        pass
    try:
        replies.put_nowait(None)
    except queue.Full:
        pass  # A response is available. The caller will also check process exit.


class _ReadingWorker:
    def __init__(self):
        self.requests = threading.Lock()
        self.process = self.replies = None

    def start(self, command):
        import store

        # Use the parent's resolved profile so a frozen reader cannot run
        # the application's old-database adoption on import.
        env = {**os.environ, "LANES_HOME": str(store.HOME), "LANES_DB": str(store.DB)}
        replies = queue.Queue(maxsize=1)
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW, env=env)
        self.process, self.replies = process, replies
        threading.Thread(target=_read_replies, args=(process.stdout, replies), daemon=True).start()

    def close(self):
        process = self.process
        if process is None:
            return
        try:
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(timeout=.5)
        except subprocess.TimeoutExpired:
            end(process, timeout=1)
        self.process = self.replies = None


class HomeReadings:
    def __init__(self, app_path):
        self.command = ([sys.executable, WORKER_ARG] if getattr(sys, "frozen", False)
                        else [sys.executable, "-B", str(app_path), WORKER_ARG])
        self.lock = threading.Lock()  # Worker state only. Never held while awaiting a reply.
        self.generation = object()
        self.local = _ReadingWorker()
        self.network = _ReadingWorker()
        self.media = _ReadingWorker()

    def read(self, name, *args):
        # Discovery and media calls can stall independently of Core Audio.
        # Each worker starts on first use and exits when Home sleeps.
        worker = self.local
        if name == "network":
            worker = self.network
        elif name in ("art", "playback"):
            worker = self.media
        request = json.dumps([name, *args]).encode("ascii") + b"\n"
        with self.lock:
            generation = self.generation
        if generation is None or len(request) > REQUEST_LIMIT or not worker.requests.acquire(timeout=READ_TIMEOUT):
            raise HomeUnavailable(_UNAVAILABLE)
        process = None
        try:
            try:
                with self.lock:
                    if self.generation is not generation:
                        raise HomeUnavailable(_UNAVAILABLE)
                    if worker.process is not None and worker.process.poll() is not None:
                        worker.close()
                    if worker.process is None:
                        worker.start(self.command)
                    process, replies = worker.process, worker.replies
                process.stdin.write(request)
                process.stdin.flush()
                line = replies.get(timeout=READ_TIMEOUT)
                if line is None or process.poll() is not None:
                    raise OSError(_UNAVAILABLE)
                ok, result = json.loads(line)
            except (OSError, ValueError, TypeError, queue.Empty):
                with self.lock:
                    if process is not None and worker.process is process:
                        worker.close()
                raise HomeUnavailable(_UNAVAILABLE) from None
            with self.lock:
                if self.generation is not generation or ok is not True:
                    raise HomeUnavailable(_UNAVAILABLE)
            return result
        finally:
            worker.requests.release()

    def close(self):
        with self.lock:
            self.generation = None
            try:
                self.local.close()
            finally:
                try:
                    self.network.close()
                finally:
                    self.media.close()

    def open(self):
        with self.lock:
            if self.generation is None:
                self.generation = object()


class RestingPage(TrayPage):
    def __init__(self, window, busy, log, *, readings, **options):
        super().__init__(window, busy, log, **options)
        self.readings = readings

    def _sleep(self):
        super()._sleep()
        self._try("home readings", self.readings.close)

    def _close(self):
        self.readings.close()
        super()._close()

    def _wake(self):
        try:
            super()._wake()
        except Exception:
            self._try("home readings", self.readings.close)
            raise
        self.readings.open()

    def _open(self):
        self.readings.open()
        try:
            super()._open()
        except Exception:
            self._try("home readings", self.readings.close)
            raise

    def stop(self):
        super().stop()
        self._try("home readings", self.readings.close)
