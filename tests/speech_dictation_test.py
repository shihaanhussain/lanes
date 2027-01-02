"""Offline dictation lifecycle. No test opens the microphone."""
from pathlib import Path
import subprocess
import sys
import threading
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import speech_dictation as speech
from speech_recording import Pcm, WORKER_MEMORY


class Fake:
    def __init__(self, output=b"ok:Hello", action=None):
        self.output = output
        self.action = action
        self.returncode = None
        self.kills = 0
        self.sent = []
        self.stdin = self

    def write(self, token):
        assert token == b"listen\n" and not self.sent
        self.sent.append(token)

    def flush(self):
        assert self.sent

    def poll(self):
        return self.returncode

    def communicate(self, token=None, timeout=None):
        assert 0 < timeout <= 20
        assert token is None
        if self.action and self.sent:
            action, self.action = self.action, None
            action()
        self.returncode = 0
        return self.output, None

    def kill(self):
        self.kills += 1
        self.returncode = -1


def rejected(reply):
    assert reply["ok"] is False and reply["text"] == "" and reply["error"]


with patch.object(subprocess, "Popen") as launch, patch.object(speech, "_guard_worker", return_value=lambda: None) as guard:
    service = speech.Dictation()
    service.cancel()
    launch.assert_not_called()
    for invalid in ("", "UK", "en-US", "us;exit", {}, None):
        rejected(service.listen(region=invalid))
    launch.assert_not_called()
    for region, culture in speech._ENGLISH.items():
        launch.return_value = Fake(b"en-GB|ok:Good morning")
        assert service.listen(region=region) == {"ok":True,"text":"Good morning","error":"","recognizer":"en-GB"}
        assert launch.call_args.kwargs["env"]["LANES_SPEECH_CULTURE"] == culture
    guard.reset_mock()
    launch.return_value = Fake("ok:  café  ".encode())
    assert service.listen() == {"ok": True, "text": "café", "error": ""}
    guard.assert_called_once_with(launch.return_value)
    child = launch.return_value = Fake()
    guard.side_effect = OSError("job unavailable")
    rejected(service.listen())
    assert not child.sent and child.kills == 1
    guard.assert_called_with(child)
    child = launch.return_value = Fake()
    assert service.transcribe(Pcm(16000, 16, 1, (b"\0\0",))) == speech._error("file_failed")
    assert not child.sent and child.kills == 1
    guard.assert_called_with(child, memory_limit=WORKER_MEMORY)
    guard.side_effect = None
    args = launch.call_args.args[0]
    assert Path(args[0]).is_absolute() and "-NoProfile" in args and "-NonInteractive" in args
    assert launch.call_args.kwargs["creationflags"] == subprocess.CREATE_NO_WINDOW
    assert launch.call_args.kwargs["stderr"] == subprocess.DEVNULL
    for output in (b"", b"missing", b"silent", b"microphone", b"ok: ", b"ok:\xff",
                   b"ok:a\nb", b"ok:" + b"x" * 4097, b"private diagnostic"):
        launch.return_value = Fake(output)
        result = service.listen()
        rejected(result)
        assert "private" not in result["error"]
    launch.side_effect = OSError("private path")
    rejected(service.listen())

    def cancelled_launch(*args, **kwargs):
        service.cancel()
        return child
    child = Fake()
    launch.side_effect = cancelled_launch
    assert "cancel" in service.listen()["error"]
    assert child.kills == 1 and not child.sent
    launch.side_effect = None

    def expire():
        raise subprocess.TimeoutExpired("powershell", 20)
    child = launch.return_value = Fake(action=expire)
    assert "timed out" in service.listen()["error"]
    assert child.kills == 1

    class Stuck(Fake):
        def kill(self):
            self.kills += 1
            if self.kills == 1:
                raise OSError("denied")
        def wait(self, timeout):
            assert timeout == 1
            if self.kills == 1:
                raise subprocess.TimeoutExpired("worker", timeout)
            self.returncode = 1
    stuck = Stuck()
    assert service.confirm_stop(stuck) is False
    assert service.confirm_stop(stuck) is True
    assert stuck.kills == 2

    started = threading.Event()
    released = threading.Event()
    def capture():
        started.set()
        assert released.wait(3)
    child = launch.return_value = Fake(action=capture)
    replies = []
    thread = threading.Thread(target=lambda: replies.append(service.listen()))
    thread.start()
    try:
        assert started.wait(3)
        assert "already" in service.listen()["error"]
        service.cancel()
        service.cancel()
        assert child.kills == 1
        assert "already" in service.listen()["error"]
    finally:
        released.set()
        thread.join(3)
    assert len(replies) == 1 and "cancel" in replies[0]["error"]
    rejected(replies[0])
    launch.return_value = Fake()
    assert service.listen()["ok"]

print("PASS explicit launch, bounded replies, timeout, concurrent refusal, cancellation and retry")

# The probe only enumerates installed engines, including on machines without a microphone.
if speech._PS.is_file():
    probe = subprocess.run(
        [str(speech._PS), "-NoProfile", "-NonInteractive", "-Command",
         "$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.Speech; "
         "[System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() | "
         "ForEach-Object { $_.Culture.Name }"],
        stdin=subprocess.DEVNULL, capture_output=True, timeout=15,
        creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    print("PASS installed recognizer enumeration, en-US available =", b"en-US" in probe.stdout.splitlines())

    # Execute the production selector with generated inventories. No microphone.
    fixture = r'''
function Check-Choice($names, $wanted, $expected) {
    $env:LANES_SPEECH_CULTURE = $wanted
    $packs = @($names | ForEach-Object { [pscustomobject]@{ Culture = @{Name=$_} } })
    $found = Select-LanesEnglish $packs
    if ([string]($found.Culture.Name) -ne $expected) { throw "Unexpected selection" }
}
foreach ($name in @('en-US','en-GB','en-NZ','en-CA','en-AU','en-IN')) {
    Check-Choice @('fr-CA','en-US',$name) $name $name
}
Check-Choice @('fr-CA','en-GB','en-US') 'en-IN' 'en-US'
Check-Choice @('de-DE','en-ZA','en-GB') 'en-US' 'en-GB'
Check-Choice @('fr-FR') 'en-CA' ''
Check-Choice @() 'en-US' ''
'''
    subprocess.run([str(speech._PS), "-NoProfile", "-NonInteractive", "-Command",
                    "$ErrorActionPreference='Stop'; "+speech._SELECTOR+fixture],
                   stdin=subprocess.DEVNULL, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW,check=True)
    print("PASS six requested recognizers, two local fallbacks and missing English packs")
