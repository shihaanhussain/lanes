"""Meeting checks with fake Windows audio endpoints and a fake LAN gateway."""
import os
import sys
import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, sys.argv[1])
import controls
import tray_page
import meeting210 as meeting


class MeetingTests(unittest.TestCase):
    def test_status_is_read_only_and_does_not_expose_device_ids(self):
        mic = SimpleNamespace(FriendlyName="Fixture mic", id="private", EndpointVolume=Mock())
        mic.EndpointVolume.GetMute.return_value = True
        speakers = SimpleNamespace(FriendlyName="x" * 200, id="private", EndpointVolume=Mock())
        speakers.EndpointVolume.GetMute.return_value = False
        devices = Mock()
        devices.GetDeviceEnumerator().GetDefaultAudioEndpoint.side_effect = lambda kind, role: (kind, role)
        devices.CreateDevice.side_effect = {(0, 0): speakers, (1, 0): mic}.__getitem__
        with (patch.object(meeting.sound_modes, "audio", return_value=nullcontext(devices)),
              patch.object(meeting.sound_modes, "peak") as peak,
              patch.object(meeting.native_tray, "dnd_control", return_value={"supported": True, "enabled": False}) as dnd,
              patch.object(meeting.lanes, "ON_MODE", ["Focus"]),
              patch.object(meeting.system_tools, "ps") as ps):
            self.assertEqual(controls.Controls().meeting210_status(), {
                "audio": {"input": {"name": "Fixture mic", "muted": True},
                          "output": {"name": "x" * 160, "muted": False}},
                "dnd": False, "mode": "Focus",
            })
        peak.assert_not_called()
        ps.assert_not_called()
        dnd.assert_called_once_with()
        devices.GetAllDevices.assert_not_called()
        self.assertEqual([call[0] for call in mic.EndpointVolume.mock_calls], ["GetMute"])
        self.assertEqual([call[0] for call in speakers.EndpointVolume.mock_calls], ["GetMute"])

    def test_a_disconnected_input_does_not_hide_output_or_notifications(self):
        devices = Mock()
        devices.CreateDevice.side_effect = [SimpleNamespace(
            FriendlyName="Headphones", EndpointVolume=Mock(GetMute=Mock(side_effect=OSError))), OSError("Disconnected")]
        with (patch.object(meeting.sound_modes, "audio", return_value=nullcontext(devices)),
              patch.object(meeting.native_tray, "dnd_control", return_value={"supported": False})):
            result = meeting.status()
        self.assertEqual(result["audio"], {"input": None, "output": {"name": "Headphones", "muted": None}})
        self.assertIsNone(result["dnd"])

    def test_native_minimize_and_hide_notify_the_page(self):
        window = Mock()
        page = tray_page.TrayPage(window, lambda: False, Mock(), auto=False)
        form = Mock()
        page._ui = lambda operation: operation(form)
        with patch.object(tray_page, "_controller", return_value=Mock()):
            page.stop_media()
            page.hide()
        self.assertEqual(form.webview.ExecuteScriptAsync.call_count, 2)
        form.webview.ExecuteScriptAsync.assert_called_with(tray_page.STOP_MEDIA)

    def test_connection_serializes_calls_and_recovers_after_failure(self):
        def fake_check(script, timeout):
            self.assertEqual(script, meeting._GATEWAY_CHECK)
            self.assertEqual(timeout, 8)
            self.assertEqual(meeting.connection(), {"state": "busy"})
            return {"state": "sampled", "samples": [9, None, 15]}

        with patch.object(meeting.system_tools, "ps", side_effect=fake_check):
            self.assertEqual(controls.Controls().meeting210_connection(), {
                "state": "sampled", "sent": 3, "lost": 1, "mean": 12, "jitter": None,
            })
        with patch.object(meeting.system_tools, "ps", side_effect=RuntimeError("Sensitive Windows detail")):
            self.assertEqual(meeting.connection(), {"state": "unavailable"})
        with patch.object(meeting.system_tools, "ps", return_value={"state": "no_gateway"}):
            self.assertEqual(meeting.connection(), {"state": "no_gateway"})

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell gateway script")
    def test_real_gateway_script_uses_only_private_numeric_targets(self):
        # Shadow route lookup, the ICMP object, and delay. No network commands run.
        fixtures = r"""
function Get-NetRoute {
    param($AddressFamily, $DestinationPrefix, $PolicyStore)
    if ($DestinationPrefix -ne '0.0.0.0/0') { throw 'Not the default route' }
    [pscustomobject]@{NextHop='10.0.0.1'; InterfaceIndex=9; InterfaceMetric=30; RouteMetric=5}
    [pscustomobject]@{NextHop=$fixture; InterfaceIndex=2; InterfaceMetric=1; RouteMetric=10}
}
function Find-NetRoute {
    param($RemoteIPAddress, $ErrorAction)
    if ($RemoteIPAddress -ne $fixture) { throw 'Unexpected route lookup' }
    if ($fixture -eq '192.168.20.2') {
        [pscustomobject]@{DestinationPrefix='192.168.20.2/32'; InterfaceIndex=7; NextHop='0.0.0.0'}
    } else {
        [pscustomobject]@{DestinationPrefix='192.168.20.0/24'; InterfaceIndex=2; NextHop='0.0.0.0'}
    }
}
function New-Object {
    param($TypeName)
    if ($TypeName -ne 'Net.NetworkInformation.Ping') { throw 'Unexpected object' }
    if ($fixture -ne '192.168.20.1') { throw 'Unexpected target' }
    $ping = [pscustomobject]@{attempt=0}
    $ping | Add-Member ScriptMethod Send {
        param($target, $timeout, $payload, $options)
        if ($options.Ttl -ne 1) { throw "Not link local" }
        if ($target -isnot [Net.IPAddress] -or $target.ToString() -ne '192.168.20.1' -or $timeout -ne 700) {
            throw 'Incorrect ICMP arguments'
        }
        $this.attempt++
        If ($this.attempt -eq 2) { return @{Status='TimedOut'} }
        @{Status='Success'; RoundtripTime=($this.attempt + 2)}
    }
    $ping | Add-Member ScriptMethod Dispose {
        if ($this.attempt -ne 3) { throw 'Incorrect request count' }
    }
    $ping
}
function Start-Sleep { param($Milliseconds) }
"""
        for gateway, expected in (
            ("192.168.20.1", {"state": "sampled", "samples": [3, None, 5]}),
            ("192.168.20.2", {"state": "redirected"}),
            ("203.0.113.1", {"state": "no_gateway"}),
            ("0.0.0.0", {"state": "no_gateway"}),
        ):
            with self.subTest(gateway=gateway):
                actual = meeting.system_tools.ps("$fixture='" + gateway + "'\n" + fixtures + meeting._GATEWAY_CHECK, timeout=8)
                self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
