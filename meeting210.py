"""Local, read-only pre-call checks for Lanes Meeting Mode."""
import threading
from _ctypes import COMError

import lanes
import native_tray
import sound_modes
import system_tools

_CONNECTION_LOCK = threading.Lock()

# Select the effective default directly. Refuse a redirected gateway, including
# a more specific VPN route, before each send and before reporting the sample.
_GATEWAY_CHECK = r"""
$result = @{state='no_gateway'}
function Test-LocalGateway {
    $path = @(Find-NetRoute -RemoteIPAddress $ip.ToString() -ErrorAction SilentlyContinue |
        Where-Object DestinationPrefix)
    return ($path.Count -eq 1 -and $path[0].InterfaceIndex -eq $routes[0].InterfaceIndex -and
            $path[0].NextHop -eq '0.0.0.0')
}
$routes = @(Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' -PolicyStore ActiveStore |
    Sort-Object @{Expression={[long]$_.RouteMetric + [long]$_.InterfaceMetric}}, InterfaceIndex)
if ($routes.Count) {
    $ip = [Net.IPAddress]::Parse($routes[0].NextHop)
    $bytes = $ip.GetAddressBytes()
    if ($bytes.Length -eq 4 -and ($bytes[0] -eq 10 -or
        ($bytes[0] -eq 172 -and $bytes[1] -ge 16 -and $bytes[1] -le 31) -or
        ($bytes[0] -eq 192 -and $bytes[1] -eq 168))) {
        if (-not (Test-LocalGateway)) {
            ConvertTo-Json -InputObject @{state='redirected'} -Compress
            return
        }
        $ping = New-Object Net.NetworkInformation.Ping
        try {
            $samples = @()
            foreach ($attempt in 1..3) {
                if (-not (Test-LocalGateway)) { break }
                try {
                    $reply = $ping.Send($ip, 700, [byte[]]::new(16), [Net.NetworkInformation.PingOptions]::new(1, $true))
                    if ($reply.Status -eq 'Success') { $samples += $reply.RoundtripTime } else { $samples += $null }
                } catch { $samples += $null }
                if ($attempt -lt 3) { Start-Sleep -Milliseconds 125 }
            }
        } finally { $ping.Dispose() }
        if ($samples.Count -eq 3 -and (Test-LocalGateway)) {
            $result = @{state='sampled'; samples=$samples}
        } else { $result = @{state='redirected'} }
    }
}
ConvertTo-Json -InputObject $result -Compress
"""


def _label(value):
    return value[:160] if isinstance(value, str) else ""


def _endpoint(read_device):
    try:
        device = read_device()
    except (COMError, OSError):
        return None

    if device is None:
        return None
    name = _label(device.FriendlyName) or "Windows default device"
    try:
        muted = bool(device.EndpointVolume.GetMute())
    except (COMError, OSError):
        muted = None
    return {"name": name, "muted": muted}


def status():
    """Read Windows console defaults used by Chromium for ordinary media."""
    audio = None
    try:
        with sound_modes.audio() as devices:
            audio = {
                "output": _endpoint(lambda: devices.CreateDevice(devices.GetDeviceEnumerator().GetDefaultAudioEndpoint(0, 0))),
                "input": _endpoint(lambda: devices.CreateDevice(devices.GetDeviceEnumerator().GetDefaultAudioEndpoint(1, 0))),
            }
    except (COMError, OSError, ImportError):
        pass

    enabled = None
    try:
        dnd = native_tray.dnd_control()
        if dnd["supported"]:
            enabled = dnd["enabled"]
    except (OSError, RuntimeError):
        pass
    return {
        "audio": audio,
        "dnd": enabled,
        "mode": _label(lanes.ON_MODE[0]) or None,
    }


def connection():
    """Sample the current private IPv4 gateway on demand without saving history."""
    if not _CONNECTION_LOCK.acquire(False):
        return {"state": "busy"}
    try:
        result = system_tools.ps(_GATEWAY_CHECK, timeout=8)
        if isinstance(result, dict):
            if result.get("state") in ("no_gateway", "redirected"):
                return {"state": result["state"]}
            samples = result.get("samples")
            if (result.get("state") == "sampled" and isinstance(samples, list) and len(samples) == 3
                    and all(value is None or type(value) is int and 0 <= value <= 700 for value in samples)):
                return {"state": "sampled", **system_tools.stats(samples)}
    except (OSError, RuntimeError, ValueError):
        pass
    finally:
        _CONNECTION_LOCK.release()
    return {"state": "unavailable"}
