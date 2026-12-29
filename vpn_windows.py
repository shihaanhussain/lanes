"""On-demand control of saved Windows VPN profiles. No credential storage or hooks."""
import hashlib
import re
import subprocess
import threading
import uuid

import system_tools


# Neither the web page nor profile data become part of the PowerShell script.
_LIST = r"""
Import-Module "$PSHOME\Modules\VpnClient\VpnClient.psd1" -ErrorAction Stop
$rows = @(foreach ($shared in $false,$true) {
    foreach ($vpn in (Get-VpnConnection -AllUserConnection:$shared -ErrorAction Stop)) {
        [pscustomobject]@{
            name = [string]$vpn.Name
            shared = $shared
            guid = [string]$vpn.Guid
            server = [string]$vpn.ServerAddress
            status = [string]$vpn.ConnectionStatus
        }
    }
})
ConvertTo-Json -InputObject $rows -Compress
"""
_lock = threading.Lock()


def _profile(row):
    name, server, shared = row["name"], row["server"], row["shared"]
    if not isinstance(name, str) or not name.strip() or not isinstance(server, str) or type(shared) is not bool:
        raise ValueError
    guid = uuid.UUID(row["guid"])
    if not guid.int:
        raise ValueError
    scope = "all" if shared else "user"
    # Replaced or retargeted entries must not inherit a saved auto-reconnect rule.
    identity = "\0".join((scope, guid.hex, name, server))
    key = hashlib.sha256(identity.encode("utf8")).hexdigest()
    status = {"Disconnected": "disconnected", "Connected": "connected"}.get(row["status"], "busy")
    return dict(id=key, name=name, scope=scope, connected=status == "connected", status=status)


def profiles():
    """Read both phonebooks. Never report an unreadable phonebook as empty."""
    try:
        rows = system_tools.ps(_LIST, timeout=8)
        if not isinstance(rows, list):
            raise ValueError
        return [_profile(row) for row in rows]
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        raise RuntimeError("Windows could not read VPN profiles. Check Windows VPN settings.") from None


def _resolve(rows, key):
    found = [r for r in rows if r["id"] == key]
    if len(found) != 1:
        raise ValueError("The saved VPN profile changed. Refresh the list.")
    row = found[0]
    name = row["name"]
    # rasdial identifies entries by name. Never send an option, a blank argument
    # (which could disconnect everything), or an ambiguous phonebook entry.
    if (name != name.strip() or name.startswith(("/", "-")) or len(name) > 256
            or re.search(r'[\x00-\x1f\x7f"\\/]', name)):
        raise ValueError("Rename this profile in Windows VPN settings before using it in Lanes.")
    if any(r is not row and r["name"].strip().casefold() == name.casefold() for r in rows):
        raise ValueError("Several VPN profiles have this name. Give each a unique name in Windows.")
    return row


def _result(ok, message, automatic, retryable=False):
    result = dict(ok=ok, message=message)
    if automatic:
        result["retryable"] = retryable
    return result


def _change(key, want, automatic=False):
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{64}", key):
        return _result(False, "Choose a saved Windows VPN profile.", automatic)
    if not _lock.acquire(blocking=False):
        return _result(False, "Another VPN change is in progress.", automatic)
    try:
        rows = profiles()
        row = _resolve(rows, key)
        if row["status"] == "busy":
            return _result(False, "VPN status is uncertain. Refresh before changing it.", automatic)
        if row["connected"] == want:
            return _result(True, "Already connected." if want else "Already disconnected.", automatic)
        if automatic and any(r["status"] != "disconnected" for r in rows):
            return _result(False, "Another Windows VPN is active or changing.", automatic)

        args = [str(system_tools.SYSTEM / "rasdial.exe"), row["name"]]
        if not want:
            args.append("/disconnect")
        result = subprocess.run(args, shell=False, creationflags=subprocess.CREATE_NO_WINDOW,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=30)
        current = _resolve(profiles(), key)
        if current["status"] != "busy" and current["connected"] == want:
            return _result(True, "VPN connected." if want else "VPN disconnected.", automatic)
        if result.returncode == 691:
            return _result(False, "Windows rejected the sign-in. Check your VPN credentials in Windows.", automatic)
        if result.returncode:
            transient = current["status"] == "disconnected" and result.returncode in (809, 868)
            return _result(False, f"VPN error {result.returncode}. Check the connection in Windows VPN settings.",
                           automatic, transient)
        return _result(False, "Windows did not confirm the VPN change. Refresh the list.", automatic)
    except (ValueError, RuntimeError) as exc:
        return _result(False, str(exc), automatic)
    except subprocess.TimeoutExpired:
        return _result(False, "The VPN request timed out. Check its status in Windows.", automatic)
    except (OSError, subprocess.SubprocessError):
        return _result(False, "Windows could not run the VPN request.", automatic)
    finally:
        _lock.release()


def connect(id):
    return _change(id, True)


def disconnect(id):
    return _change(id, False)


def reconnect(id):
    return _change(id, True, automatic=True)
