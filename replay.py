"""Opt-in, silent primary-display replay. Only an explicit save creates a file."""
from collections import deque
import ctypes
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import threading
import time

_PRESETS = {"low": (1280, 720, 15, "2M"), "standard": (1280, 720, 30, "3M"),
            "high": (1920, 1080, 30, "4M")}
_LIMIT = 24 * 1024 * 1024
# 120 seconds at 2/3/4 Mbit/s plus headroom for short encoder bursts.
_LONG_CAP_MIB = {"low": 32, "standard": 48, "high": 64}
_MAX_SECOND = 2 * 1024 * 1024
_AUD = b"\0\0\0\1\x09"
_BOUNDARY = _AUD + b"\x10\0\0\0\1\x67"  # intra frame followed by x264 sequence header
_BLOCKED = "Replay stopped. The recording panel, display or game safety check changed."
_FAILED = "Replay stopped. Check FFmpeg with libx264 and the primary display."
_lock = threading.RLock()
_session = None
_reason = ""
_closed = False


def _folder():
    return Path.home() / "Videos" / "Lanes"


def _screen():
    import gamescreen
    primary = next(s for s in gamescreen.screens() if s["primary"])
    name = primary["device"]
    mode = gamescreen.current(name)
    width, height = mode["w"], mode["h"]
    if not name or not (64 <= width <= 8192 and 64 <= height <= 8192):
        raise ValueError
    return name, width, height


def _protected():
    import lanes
    processes = lanes._snapshot()
    # A resident Riot launcher or idle Vanguard tray alone is not a running game.
    prefixes = tuple(p for p in lanes.ANTICHEAT if p not in ("riot", "vgc", "vgtray", "vgk", "vgm", "vanguard"))
    return not processes or any((pid and not name.strip()) or name.lower() in lanes.GAMES
                                or name.lower().startswith(prefixes)
                                for pid, (name, *_) in processes.items())


def _source(screen, fps=15):
    _, width, height = screen
    return ["-f", "gdigrab", "-framerate", str(fps), "-offset_x", "0", "-offset_y", "0",
            "-video_size", f"{width}x{height}", "-i", "desktop"]


def _capture(screen, quality="low"):
    _, width, height = screen
    max_w, max_h, fps, bitrate = _PRESETS[quality]
    source = _source(screen) if quality == "low" else _source(screen, fps)
    scale = min(1, max_w / width, max_h / height)
    size = f"{max(2, int(width*scale)//2*2)}:{max(2, int(height*scale)//2*2)}"
    return [*source, "-map", "0:v:0", "-an", "-sn", "-dn", "-filter_threads", "1",
            "-vf", f"scale={size}:flags=fast_bilinear", "-r", str(fps), "-pix_fmt", "yuv420p",
            "-c:v", "libx264", "-threads", "2", "-preset", "ultrafast", "-tune", "zerolatency",
            "-g", str(fps), "-bf", "0", "-sc_threshold", "0", "-x264-params", "aud=1:repeat-headers=1",
            "-b:v", bitrate, "-maxrate", bitrate, "-bufsize", bitrate, "-f", "h264", "pipe:1"]


def _spawn(tool, args, *, saving=False):
    from speech_dictation import _guard_worker
    process = subprocess.Popen(
        [tool, "-hide_banner", "-loglevel", "error", "-nostdin", "-xerror", "-n", *args],
        creationflags=subprocess.CREATE_NO_WINDOW, stderr=subprocess.DEVNULL,
        env={k: v for k, v in os.environ.items() if k.upper() != "FFREPORT"},
        stdin=subprocess.PIPE if saving else subprocess.DEVNULL,
        stdout=subprocess.DEVNULL if saving else subprocess.PIPE)
    try:
        return process, _guard_worker(process)
    except BaseException:
        process.kill()
        process.wait(3)
        (process.stdin if saving else process.stdout).close()
        raise


def _kill(process):
    if process and process.poll() is None:
        try:
            process.kill()
        except OSError:
            pass


class _Ring:
    """Group complete, independently decodable seconds, even across arbitrary pipe reads."""
    def __init__(self, duration, quality="low"):
        self.duration = duration
        self.fps = _PRESETS[quality][2]
        self.limit = 32 * 1024 * 1024 if quality == "high" else _LIMIT
        if duration == 120:
            self.limit = _LONG_CAP_MIB[quality] * 1024**2
        self.pending = bytearray()
        self.blocks = deque()
        self.size = 0

    def feed(self, chunk):
        self.pending.extend(chunk)
        while True:
            cut = self.pending.find(_BOUNDARY, len(_BOUNDARY))
            if cut < 0:
                if len(self.pending) > _MAX_SECOND:
                    raise ValueError
                return
            if (cut > _MAX_SECOND or not self.pending.startswith(_BOUNDARY)
                    or self.pending.count(_AUD, 0, cut) != self.fps):
                raise ValueError
            self.blocks.append(bytes(self.pending[:cut]))
            del self.pending[:cut]
            self.size += cut
            while self.size > self.limit or len(self.blocks) > self.duration:
                self.size -= len(self.blocks.popleft())


class _Session:
    def __init__(self, seconds, allowed, quality):
        self.quality = quality
        self.ring, self.allowed = _Ring(seconds, quality), allowed
        self.tool = self.screen = self.process = self.writer = None
        self.stop = threading.Event()
        self.done = threading.Event()
        self.pending_save = []
        self.saved = threading.Event()
        self.saved.set()
        self.started = threading.Event()
        self.updated = self.deadline = self.checked_until = 0

    def watchdog(self):
        global _reason
        # Native display/process queries can hang independently of FFmpeg.
        # Do not keep capturing if both the safety poll and pipe read stall.
        while not self.stop.wait(.2):
            if time.monotonic() >= self.checked_until:
                # The save path can be inside CreateProcess or rename with
                # _lock held. Stop accepting frames and kill capture first.
                self.stop.set()
                _kill(self.process)
                _kill(self.writer)
                with _lock:
                    if _session is self:
                        _reason = _BLOCKED
                    self.cancel(_BLOCKED)
                return

    def safe(self):
        try:
            return (not self.stop.is_set() and self.allowed() is True and not _protected()
                    and self.screen == _screen() and not self.stop.is_set())
        except Exception:
            return False

    def cancel(self, why=""):
        global _reason
        with _lock:
            if not self.stop.is_set():
                _reason = why
            self.stop.set()
            self.pending_save.clear()
            _kill(self.process)
            _kill(self.writer)
            self.ring = _Ring(self.ring.duration, self.quality)

    def read(self):
        try:
            while not self.stop.is_set():
                chunk = self.process.stdout.read1(65536)
                if not chunk:
                    break
                with _lock:
                    if self.stop.is_set():
                        return
                    self.ring.feed(chunk)
                    self.updated = time.monotonic()
                    self.started.set()
        except (OSError, ValueError):
            pass  # Pipe closed or invalid segment. Discard everything below.
        finally:
            self.cancel(_FAILED)

    def run(self):
        global _session
        thread = release = None
        try:
            import dltools
            self.tool = dltools.find("ffmpeg")
            if not self.tool or not Path(self.tool).is_absolute() or Path(self.tool).suffix.lower() != ".exe":
                self.cancel("Replay needs FFmpeg. Check the Downloads page.")
                return
            self.screen = _screen()
            self.checked_until = time.monotonic() + 2
            if not self.safe() or time.monotonic() >= self.checked_until:
                self.cancel(_BLOCKED)
                return
            with _lock:
                if self.stop.is_set():
                    return
                self.process, release = _spawn(self.tool, _capture(self.screen, self.quality))
                self.updated = time.monotonic()
            threading.Thread(target=self.watchdog, daemon=True, name="Replay safety timeout").start()
            thread = threading.Thread(target=self.read, daemon=True, name="Replay buffer")
            thread.start()
            while not self.stop.wait(.4):
                checked = time.monotonic()
                if not self.safe() or time.monotonic() >= self.checked_until:
                    self.cancel(_BLOCKED)
                elif time.monotonic() - self.updated > 5:
                    self.cancel(_FAILED)
                elif self.writer and time.monotonic() > self.deadline:
                    _kill(self.writer)
                if not self.stop.is_set():
                    self.checked_until = checked + 2
        except Exception:
            self.cancel(_FAILED)
        finally:
            self.cancel(_FAILED)
            self.started.set()
            try:
                if release:
                    release()
                if self.process:
                    self.process.wait(3)
                    if thread and thread.ident:
                        thread.join(2)
                    self.process.stdout.close()
            finally:
                # A stalled destination check may return late. It has no
                # snapshot after cancellation and cannot publish a file.
                self.saved.wait(2)
                with _lock:
                    if _session is self:
                        _session = None
                self.done.set()


def active():
    with _lock:
        return bool(_session and not _session.stop.is_set())


def busy():
    with _lock:
        return _session is not None


def status():
    with _lock:
        s = _session
        return {"active": active(), "busy": bool(s and not s.saved.is_set()),
                "quality": s.quality if s else "low",
                "seconds": s.ring.duration if s else 0, "buffered": len(s.ring.blocks) if s else 0,
                "why": _reason, "folder": str(_folder()), "path": ""}


def start(seconds, allowed, quality="low"):
    global _session, _reason
    import recorder
    if not isinstance(quality, str) or quality not in _PRESETS:
        return dict(status(), why="Choose a supported replay quality.")
    if type(seconds) is not int or seconds not in (15, 30, 60, 120) or not callable(allowed):
        return dict(status(), why="Choose 15, 30, 60 or 120 seconds and confirm on the PC.")
    # The same lock covers recorder.start's check and reservation.
    with recorder._LOCK, _lock:
        if _closed or _session or recorder._S["state"]:
            return dict(status(), why="Stop any recording or replay before starting another.")
        _reason = ""
        _session = s = _Session(seconds, allowed, quality)
        try:
            threading.Thread(target=s.run, daemon=True, name="Replay guard").start()
        except RuntimeError:
            _session = None
            return dict(status(), why=_FAILED)
    if not s.started.wait(6):
        s.cancel(_FAILED)
    if s.stop.is_set():
        s.done.wait(3)
    return status()


def stop():
    with _lock:
        s = _session
        if s:
            s.cancel()
    if s:
        s.done.wait(5)
    return status()


def shutdown():
    global _closed
    with _lock:
        _closed = True
    stop()


def _destination():
    folder = _folder()
    if (not folder.is_absolute() or folder.drive.startswith("\\\\")
            or ctypes.windll.kernel32.GetDriveTypeW(str(folder.anchor)) != 3):
        raise OSError
    for parent in [*reversed(folder.parents), folder]:
        if parent.is_symlink() or parent.is_junction():
            raise OSError
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if shutil.disk_usage(folder).free < 256 * 1024 * 1024:
        raise OSError
    return folder


def save(seconds=None):
    with _lock:
        s = _session
        if not active() or not s.ring.blocks or not s.saved.is_set():
            return dict(status(), why="Wait for at least one second of replay and any previous save.")
        if seconds is not None and (type(seconds) is not int or not 1 <= seconds <= s.ring.duration):
            return dict(status(), why="Choose a time within the current replay.")
        # Keep the exact seconds selected by the user. The session owns this
        # list so cancellation can release it even during a slow path check.
        s.pending_save[:] = list(s.ring.blocks)[-(seconds or s.ring.duration):]
        s.saved.clear()
    try:
        if not s.safe():
            s.cancel(_BLOCKED)
            return status()
        folder = _destination()
        return _write(s, s.pending_save, folder)
    except Exception:
        return dict(status(), why="Clip not saved. Check FFmpeg and free space in your local Videos folder.")
    finally:
        with _lock:
            s.pending_save.clear()
            s.writer = None
            s.saved.set()


def _write(s, blocks, folder):
    import tempfile
    with tempfile.TemporaryDirectory(dir=folder, prefix=".replay-") as work:
        partial = Path(work) / "clip.mp4"
        dest = folder / (time.strftime("Replay %Y-%m-%d %H-%M-%S ") + secrets.token_hex(6) + ".mp4")
        args = ["-protocol_whitelist", "pipe", "-f", "h264", "-framerate", str(s.ring.fps), "-i", "pipe:0",
                "-map", "0:v:0", "-an", "-c:v", "copy", "-movflags", "+faststart", "-f", "mp4", str(partial)]
        with _lock:
            if s.stop.is_set():
                raise ValueError
            s.deadline = time.monotonic() + 15
        writer, release = _spawn(s.tool, args, saving=True)
        try:
            with _lock:
                if s.stop.is_set() or time.monotonic() >= s.checked_until or not blocks:
                    raise ValueError
                s.writer = writer
                payload = b"".join(blocks)
                blocks.clear()
            try:
                writer.communicate(input=payload, timeout=15)
            finally:
                del payload
            if writer.returncode or not 0 < partial.stat().st_size <= s.ring.limit + 1048576:
                raise ValueError
        finally:
            _kill(writer)
            release()
            writer.wait(3)
            writer.stdin.close()
        if not s.safe():
            s.cancel(_BLOCKED)
            return status()
        with _lock:
            if s.stop.is_set() or time.monotonic() >= s.checked_until:
                raise ValueError
            partial.rename(dest)  # Same volume. Windows refuses existing destinations.
            return dict(status(), path=str(dest), busy=False)
