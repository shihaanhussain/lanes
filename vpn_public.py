"""Create one offline, per-user SSTP phonebook entry after explicit confirmation.

User input is an opaque ID, never an endpoint. The caller confirms the exact
listing before add(). Sign-in stays in Windows. VPN Gate's SSTP instructions:
https://www.vpngate.net/en/howto_sstp.aspx
"""
import os
import re
import subprocess
import threading
import uuid

import system_tools

_lock = threading.Lock()
_ENDPOINT = re.compile(r"(vpn[0-9]{1,60})\.opengw\.net:([1-9][0-9]{0,4})")
_ADD = r"""
Import-Module "$PSHOME\Modules\VpnClient\VpnClient.psd1" -ErrorAction Stop
$address = $env:LANES_VPN_PUBLIC_SERVER
$label = $env:LANES_VPN_PUBLIC_LABEL
foreach ($shared in $false,$true) {
    foreach ($p in (Get-VpnConnection -AllUserConnection:$shared -ErrorAction Stop)) {
        if ($p.Name -eq $label -or $p.ServerAddress -eq $address) {
            ConvertTo-Json -InputObject 'duplicate'
            return
        }
    }
}
$params = @{
    Name = $label
    ServerAddress = $address
    TunnelType = 'Sstp'
    AuthenticationMethod = 'MSChapv2'
    EncryptionLevel = 'Required'
    UseWinlogonCredential = $false
    RememberCredential = $false
    AllUserConnection = $false
    ErrorAction = 'Stop'
}
$created = Add-VpnConnection @params -PassThru
$rows = @(Get-VpnConnection -Name $label -ErrorAction Stop)
if ($rows.Count -ne 1) { throw 'Unconfirmed profile' }
$p = $rows[0]
[pscustomobject]@{
    name = $p.Name
    server = $p.ServerAddress
    same = [bool]($created.Guid -and $p.Guid -eq $created.Guid)
    scopeAll = $p.AllUserConnection
    login = $p.UseWinlogonCredential
    remember = $p.RememberCredential
    protocol = [string]$p.TunnelType
    encryption = [string]$p.EncryptionLevel
    status = [string]$p.ConnectionStatus
} | ConvertTo-Json -Compress
"""


def _selected(key):
    import vpn_relays
    row = vpn_relays.resolve(key)
    if not isinstance(row, dict) or row.get("id") != key:
        raise ValueError
    code = row.get("code")
    if not isinstance(code, str) or not re.fullmatch("[A-Z]{2}", code):
        raise ValueError
    address = row.get("name")
    match = _ENDPOINT.fullmatch(address) if isinstance(address, str) else None
    if not match or int(match[2]) > 65535:
        raise ValueError
    # A fresh entry name prevents inheriting a previously deleted profile's sign-in.
    label = f"VPN Gate {code} {match[1]} {uuid.uuid4().hex[:10]}"
    return address, label


def add(id):
    """Add only. Never dial, supply credentials or change an existing entry."""
    invalid = dict(ok=False, message="Refresh the relay list and select a current SSTP server.")
    if not isinstance(id, str) or not re.fullmatch("[0-9a-f]{64}", id):
        return invalid
    if not _lock.acquire(blocking=False):
        return dict(ok=False, message="Another public VPN profile is being added.")
    try:
        try:
            address, label = _selected(id)
        except (KeyError, TypeError, ValueError, RuntimeError, OSError):
            return invalid
        try:
            row = system_tools.ps(_ADD, timeout=15, env={
                **os.environ, "LANES_VPN_PUBLIC_SERVER":address, "LANES_VPN_PUBLIC_LABEL":label})
        except (ValueError, RuntimeError, OSError, subprocess.SubprocessError):
            row = None
        if row == "duplicate":
            return dict(ok=False, message="A VPN entry already exists. Check Windows VPN settings.")
        if not (isinstance(row, dict) and row.get("name") == label and row.get("server") == address
                and row.get("same") is True and row.get("scopeAll") is False
                and row.get("login") is False and row.get("remember") is False
                and row.get("protocol") == "Sstp" and row.get("encryption") == "Required"
                and row.get("status") == "Disconnected"):
            return dict(ok=False, message="Could not verify the new profile. Check Windows VPN settings before retrying.")
        try:
            os.startfile("ms-settings:network-vpn")
        except OSError:
            pass
        return dict(ok=True, message=f"Added {label}. In Windows VPN settings choose Connect. "
                    "Use vpn for both public sign-in fields. Never enter personal credentials or save the sign-in.")
    finally:
        _lock.release()
