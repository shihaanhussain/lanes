"""Explicit offline English dictation and recorded speech. No resident listener."""
import os
from pathlib import Path
import subprocess
import threading
import time

from speech_recording import MAX_SECONDS, MAX_TEXT, WORKER_MEMORY


_PS = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
_TIMEOUT = 20
_ENGLISH = {"keep":"en-US", "us":"en-US", "gb":"en-GB", "ca":"en-CA",
            "au":"en-AU", "nz":"en-NZ", "in":"en-IN"}
# Both workers choose from locally installed System.Speech engines only.
_SELECTOR = r"""
function Select-LanesEnglish($installed) {
    $english = @($installed | Where-Object { $_.Culture.Name -match '^en-[A-Za-z]{2}$' })
    foreach ($name in @($env:LANES_SPEECH_CULTURE, 'en-US')) {
        foreach ($engine in $english) {
            if ($engine.Culture.Name -eq $name) { return $engine }
        }
    }
    return ($english | Sort-Object { $_.Culture.Name } | Select-Object -First 1)
}
"""

_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new()
if ([Console]::ReadLine() -ne 'listen') { exit 1 }
$engine = $null
$reply = 'missing'
try {
    Add-Type -AssemblyName System.Speech
    $info = Select-LanesEnglish ([System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers())
    if ($null -ne $info) {
        $reply = 'failed'
        $engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new($info)
        $engine.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
        $engine.InitialSilenceTimeout = [TimeSpan]::FromSeconds(8)
        $null = Register-ObjectEvent -InputObject $engine -EventName RecognizeCompleted -SourceIdentifier Finished
        $reply = 'microphone'
        $engine.SetInputToDefaultAudioDevice()
        $engine.RecognizeAsync([System.Speech.Recognition.RecognizeMode]::Single)
        $reply = 'failed'
        $done = Wait-Event -SourceIdentifier Finished -Timeout 16
        if ($null -eq $done) {
            $engine.RecognizeAsyncCancel()
            $reply = 'timeout'
        } elseif (!$done.SourceEventArgs.Error -and !$done.SourceEventArgs.Cancelled) {
            $text = $done.SourceEventArgs.Result.Text
            if ([string]::IsNullOrWhiteSpace($text)) { $reply = 'silent' }
            elseif ($text.Length -le 4096) { $reply = 'ok:' + $text }
        }
    }
} catch {
    # Never forward device information or exception details.
} finally {
    if ($null -ne $engine) { $engine.Dispose() }
}
if ($reply.StartsWith('ok:')) { [Console]::Write($info.Culture.Name + '|') }
[Console]::Write($reply)
"""
_ERRORS = {
    "format": "Choose an uncompressed PCM WAV file, mono or stereo, 8 or 16 bits at 8-48 kHz.",
    "duration": f"Choose a recording up to {MAX_SECONDS // 60} minutes long.",
    "size": "Choose a WAV file up to 64 MiB.",
    "length": f"The transcript exceeds {MAX_TEXT:,} UTF-16 units. Choose a shorter recording.",
    "busy": "Dictation is already in progress.",
    "cancelled": "Dictation cancelled.",
    "missing": "Windows offline English speech recognition is unavailable.",
    "microphone": "Check your default microphone and Windows microphone permissions.",
    "silent": "No speech recognized. Try speaking a short phrase.",
    "timeout": "Dictation timed out. Try a shorter phrase.",
    "failed": "Windows could not complete offline dictation.",
    "file_silent": "No speech recognized in the recording. Check the audio and spoken language.",
    "file_timeout": "Transcription timed out. Try a shorter recording.",
    "file_failed": "Windows could not complete offline transcription of this recording.",
    "file_cancelled": "Transcription cancelled.",
}


def _error(code):
    return {"ok": False, "text": "", "error": _ERRORS[code]}


def _kill(process):
    try:
        process.kill()
    except OSError:
        pass  # It may have just exited. The listening thread still reaps it.


def _guard_worker(process, *, memory_limit=None):
    """Keep the sole job handle in Lanes. Attach before sending input or resuming a process."""
    import ctypes as c
    from ctypes import wintypes as w

    class Basic(c.Structure):
        _fields_ = [("process_time", c.c_int64), ("job_time", c.c_int64),
                    ("flags", w.DWORD), ("min_ws", c.c_size_t), ("max_ws", c.c_size_t),
                    ("active", w.DWORD), ("affinity", c.c_size_t),
                    ("priority", w.DWORD), ("scheduling", w.DWORD)]

    class Limits(c.Structure):
        _fields_ = [("basic", Basic), ("io", c.c_uint64*6), ("memory", c.c_size_t*4)]

    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = w.HANDLE
    kernel.SetInformationJobObject.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    kernel.CloseHandle.argtypes = [w.HANDLE]
    limits = Limits()
    limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if memory_limit is not None:
        limits.basic.flags |= 0x100  # JOB_OBJECT_LIMIT_PROCESS_MEMORY
        limits.memory[0] = memory_limit
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise c.WinError(c.get_last_error())
    try:
        if not (kernel.SetInformationJobObject(job, 9, c.byref(limits), c.sizeof(limits))
                and kernel.AssignProcessToJobObject(job, int(process._handle))):
            raise c.WinError(c.get_last_error())
    except BaseException:
        kernel.CloseHandle(job)
        raise
    return lambda: kernel.CloseHandle(job)


def _resume_worker(process):
    # Popen closes the primary thread handle, so resume by process handle.
    # A failed resume leaves cleanup to the caller and never runs unguarded.
    import ctypes as c
    from ctypes import wintypes as w

    resume = getattr(c.WinDLL("ntdll"), "NtResumeProcess", None)
    if resume is not None:
        resume.argtypes = [w.HANDLE]
        resume.restype = w.LONG
        if resume(int(process._handle)) == 0:
            return
    raise OSError("Could not resume the bounded decoder")


class Dictation:
    """Share one instance between the listen and cancel bridge methods."""

    def __init__(self):
        self._lock = threading.Lock()
        self._busy = self._cancelled = False
        self._process = None

    def request_stop(self):
        """Invalidate under the bridge lock, without waiting or touching a future child."""
        with self._lock:
            if not self._busy:
                return None
            self._cancelled = True
            return self._process

    @staticmethod
    def confirm_stop(process):
        if process is None:
            return True  # No child can receive the listen token after cancellation.
        try:
            if process.poll() is None:
                _kill(process)
            if process.poll() is None:
                process.wait(timeout=1)
            return process.poll() is not None
        except (OSError, subprocess.TimeoutExpired):
            return False

    def cancel(self):
        return self.confirm_stop(self.request_stop())

    def listen(self, allowed=None, region="keep"):
        """Call from a worker only in response to the user's dictation button."""
        return self._run(allowed, None, region)

    def transcribe(self, audio, allowed=None, region="keep"):
        """Process one explicitly chosen WAV, without opening a microphone."""
        from speech_recording import prepare
        pcm = prepare(audio)
        if isinstance(pcm, str):
            return _error(pcm)
        reply = self._run(allowed, pcm, region)
        for code in ("silent", "timeout", "failed", "cancelled"):
            if reply == _error(code):
                return _error("file_" + code)
        return reply

    def _run(self, allowed, pcm, region):
        if type(region) is not str or region not in _ENGLISH:
            return _error("failed")
        with self._lock:
            # Check the caller's cancellation token under the same lock that
            # publishes busy. Cancel can now either preempt or stop this call.
            if allowed is not None and not allowed():
                return _error("cancelled")
            if self._busy:
                return _error("busy")
            self._busy = True
            self._cancelled = False
        result = _error("failed")
        try:
            result = self._capture(pcm, _ENGLISH[region])
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        finally:
            with self._lock:
                if self._cancelled:
                    result = _error("cancelled")
                self._busy = False
                self._process = None
        return result

    def _capture(self, pcm, culture):
        if pcm is None:
            script, timeout, limit = _SCRIPT, _TIMEOUT, 4096
        else:
            from speech_recording import SCRIPT, TIMEOUT
            script, timeout, limit = SCRIPT, TIMEOUT, MAX_TEXT
        deadline = time.monotonic() + timeout
        # A cancelled launch never sends the token that enables microphone access.
        process = subprocess.Popen(
            [str(_PS), "-NoProfile", "-NonInteractive", "-Command", _SELECTOR + script],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
            env={**{k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"},
                 "LANES_SPEECH_CULTURE": culture})
        release = writer = None
        try:
            release = _guard_worker(process) if pcm is None else _guard_worker(process, memory_limit=WORKER_MEMORY)
            with self._lock:
                self._process = process
                if self._cancelled:
                    return _error("cancelled")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return _error("timeout")
                # Serialize cancellation with the only write to this empty pipe.
                # Never hold the lock while waiting for speech or process exit.
                process.stdin.write(b"listen\n" if pcm is None else pcm[0])
                process.stdin.flush()
            if pcm is not None:
                # Windows communicate(input=...) writes synchronously before
                # enforcing its timeout. Give the pipe to a short-lived writer.
                pipe, process.stdin = process.stdin, None
                def send():
                    try:
                        with pipe:
                            for chunk in pcm[1]:
                                pipe.write(chunk)
                    except OSError:
                        pass  # The recognizer was cancelled or exited early.
                writer = threading.Thread(target=send, daemon=True, name="Lanes WAV")
                try:
                    writer.start()
                except RuntimeError:
                    writer = None
                    pipe.close()
                    return _error("failed")
            # Include pipe setup and writer startup in the same absolute deadline.
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return _error("timeout")
            raw, _ = process.communicate(timeout=remaining)
            if process.returncode or len(raw) > 4 * limit + 10:
                return _error("failed")
            reply = raw.decode("utf-8")
            actual = None
            if reply.startswith("en-") and reply[5:9] == "|ok:" and reply[3:5].isascii() and reply[3:5].isalpha():
                actual, reply = reply[:5], reply[6:]
            if reply.startswith("ok:"):
                text = reply[3:].strip()
                units = len(text.encode("utf-16-le")) // 2
                if pcm is not None and units > limit:
                    return _error("length")
                if text and units <= limit and all(c.isprintable() for c in text):
                    result = {"ok": True, "text": text, "error": ""}
                    if actual:
                        result["recognizer"] = actual
                    return result
            return _error(reply if reply in _ERRORS else "failed")
        except subprocess.TimeoutExpired:
            return _error("timeout")
        finally:
            if release:
                release()
            if process.poll() is None:
                _kill(process)
                process.communicate(timeout=1)
            if writer is not None:
                writer.join(timeout=1)
