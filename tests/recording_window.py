"""Opt-in real Windows Open dialog and recording test. Uses generated speech only."""
import ctypes as ct
from ctypes import wintypes as wt
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch


def choose(window, target, finished):
    """Address only the active file picker owned by our disposable window."""
    u = ct.WinDLL("user32")
    owner = window.native.Handle.ToInt64()
    u.GetLastActivePopup.argtypes = [wt.HWND]
    u.GetLastActivePopup.restype = wt.HWND
    u.GetWindowThreadProcessId.argtypes = [wt.HWND, ct.POINTER(wt.DWORD)]
    u.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ct.c_int]
    u.GetDlgItem.argtypes = [wt.HWND, ct.c_int]
    u.GetDlgItem.restype = wt.HWND
    u.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    u.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPWSTR]
    u.IsWindowVisible.argtypes = [wt.HWND]
    callback = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    u.EnumChildWindows.argtypes = [wt.HWND, callback, wt.LPARAM]
    def kind(handle):
        name = ct.create_unicode_buffer(64)
        u.GetClassNameW(handle, name, 64)
        return name.value
    deadline = time.monotonic() + 12
    sent = False
    while not finished.wait(.15) and time.monotonic() < deadline + 3:
        popup = u.GetLastActivePopup(owner)
        pid = wt.DWORD()
        if not popup or popup == owner or not u.GetWindowThreadProcessId(popup, ct.byref(pid)):
            continue
        if pid.value != os.getpid() or kind(popup) != "#32770":
            continue
        if time.monotonic() > deadline:
            u.PostMessageW(popup, 0x10, 0, 0)
            continue
        if sent:
            continue
        edits = []
        @callback
        def collect(child, _):
            if kind(child) == "Edit" and u.IsWindowVisible(child):
                edits.append(child)
            return True
        u.EnumChildWindows(popup, collect, 0)
        button = u.GetDlgItem(popup, 1)
        if len(edits) == 1 and button and not finished.wait(.4) and u.GetLastActivePopup(owner) == popup:
            if u.SendMessageW(edits[0], 12, 0, str(target)):
                u.PostMessageW(button, 0xF5, 0, 0)
                sent = True


def recording_check(page, until, api):
    from speech_dictation import _PS
    with tempfile.TemporaryDirectory() as directory:
        sample = Path(directory) / "sample recording.wav"
        subprocess.run([_PS, "-NoProfile", "-NonInteractive", "-Command", """
            $ErrorActionPreference='Stop'
            Add-Type -AssemblyName System.Speech
            $voice=[System.Speech.Synthesis.SpeechSynthesizer]::new()
            try {
                $format=[System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,
                    [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,
                    [System.Speech.AudioFormat.AudioChannel]::Mono)
                $voice.SetOutputToWaveFile($env:LANES_SAMPLE, $format)
                $voice.Speak('Please check the weather today')
            } finally { $voice.Dispose() }
        """], env=dict(os.environ, LANES_SAMPLE=str(sample)), timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW, check=True)
        import wave
        with wave.open(str(sample)) as src:
            fmt = src.getparams()
            voice = src.readframes(src.getnframes())
        short = Path(directory) / "short.wav"
        sample.rename(short)
        with wave.open(str(sample), "wb") as dst:
            dst.setparams(fmt)
            second = bytes(fmt.framerate * fmt.nchannels * fmt.sampwidth)
            for _ in range(1790):
                dst.writeframesraw(second)
            dst.writeframes(bytes(10 * len(second) - len(voice)) + voice)
        assert sample.stat().st_size == 1800 * 32000 + 44 <= 64 * 1024**2
        native = api._window.create_file_dialog
        accepted = []
        def open_sample(*args, **kwargs):
            assert kwargs["allow_multiple"] is False and "*.wav" in kwargs["file_types"][0]
            done = threading.Event()
            worker = threading.Thread(target=choose, args=(api._window, sample, done), daemon=True)
            worker.start()
            try:
                result = native(*args, **kwargs, directory=directory)
                if result and Path(result[0]) == sample:
                    accepted.append(True)
                    return result
            finally:
                done.set()
                worker.join(2)
        send = page.send
        send("shellGo('toolbox');true")
        until(lambda:send("!!document.querySelector('#open-write:enabled')?.getClientRects().length"))
        assert send("typeof document.querySelector('#open-write').onclick === 'function'")
        send("document.querySelector('#open-write').click();true")
        until(lambda:send("!!document.querySelector('#lw-audio')?.getClientRects().length"))
        assert send("document.querySelector('#lw-text').maxLength === 36000")
        status = "document.querySelector('#lw-status').textContent"
        with patch.object(api._dictation, "listen", side_effect=AssertionError("unexpected mic")) as mic:
            with patch.object(api._window, "create_file_dialog", side_effect=open_sample):
                started = time.monotonic()
                send("document.querySelector('#lw-audio').click();true")
                until(lambda: bool(accepted), 18)
                until(lambda: send("!document.querySelector('#lw-mic').disabled"))
                text = send("document.querySelector('#lw-text').value")
                assert text.lower().rstrip(".") == "please check the weather today", (text, send(status))
                assert send("document.querySelector('#lw-spoken').checked && !window.lanesCanRest()")
                print("PASS native 30-minute WAV selection, offline recognition and draft guard in %.3f s" %
                      (time.monotonic() - started), flush=True)
            send("document.querySelector('#lw-clear').click();true")
            until(lambda:send("window.lanesCanRest() && !document.querySelector('#lw-text').value"))

            # Keep the desktop bridge and review engine real. Stub recognition here
            # to exercise an exact character count independently of speech quality.
            exact = "Today is a good day. " * 1714 + "Hello."
            assert len(exact) == 36000
            replies = [{"ok": True, "text": text} for text in (exact, "More.")]
            with patch.object(api._window, "create_file_dialog", return_value=(str(short),)), \
                    patch.object(api._dictation, "transcribe", side_effect=replies) as transcribe:
                started = time.monotonic()
                send("document.querySelector('#lw-audio').click();true")
                until(lambda:send(status).startswith("Transcript added"))
                assert send("document.querySelector('#lw-text').value") == exact
                assert send("!window.lanesCanRest() && document.querySelector('#lw-spoken').checked")
                print("PASS 36,000-character synthetic transcript and desktop review in %.3f s" %
                      (time.monotonic() - started), flush=True)
                send("document.querySelector('#lw-audio').click();true")
                until(lambda:"unchanged" in send(status))
                assert transcribe.call_count == 2 and send("document.querySelector('#lw-text').value") == exact
                print("PASS overflow preserved the complete draft", flush=True)
            mic.assert_not_called()
            send("document.querySelector('#lw-clear').click();true")
            until(lambda:send("window.lanesCanRest() && !document.querySelector('#lw-text').value"))
            send("shellGo('overview');true")


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    harness = root / "tests/idle_laptop.py"
    sys.argv = [str(harness), str(root), "--quick"]
    script = harness.read_text(encoding="utf8")
    start = script.index("        time.sleep(15)")
    end = script.index('        g["hide_window"]()', start)
    script = script[:start]+"""        until(lambda:page.send("typeof S !== 'undefined' && !!S && !document.hidden"))
        recording_check(page, until, api)
""" + script[end:]
    exec(compile(script, str(harness), "exec"))
