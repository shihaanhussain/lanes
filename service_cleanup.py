"""1.45 Safe, backup-first leftover Windows service cleanup.

Strict eligibility rules:
- Stopped Win32 user-mode services only (never kernel/filesystem drivers)
- Executable path strictly under Program Files, Program Files (x86), or LOCALAPPDATA and verified missing
- Never Microsoft, Windows, hardware driver, or anti-cheat services
- Exports a verified .reg backup of the service registry key before any disable/delete action
"""
import hashlib, os, re, threading, time
from pathlib import Path
import cleaner, lanes, local_tools, quick, store, system_tools, tweaks

_LOCK = threading.Lock()
PROTECTED_PREFIXES = (
    "microsoft", "windows", "wdf", "win", "rpc", "dcom", "dhcp", "dns", "eventlog",
    "lanman", "mpssvc", "bfe", "cryptsvc", "trustedinstaller", "wuauserv", "bits",
    "defender", "windefend", "securityhealth", "nv", "amd", "intel", "igfx", "realtek",
    "lenovo", "vgc", "vgk", "faceit", "easyanticheat", "battleye", "beservice",
)

SCAN_PS = r"""
$rows=@(Get-CimInstance Win32_Service -ErrorAction SilentlyContinue |
  Where-Object { $_.State -eq 'Stopped' -and $_.PathName -and $_.ServiceType -match 'Own Process|Share Process' } |
  ForEach-Object {
    @{name=$_.Name; display=$_.DisplayName; exe=$_.PathName; start=$_.StartMode; state=$_.State; stype=$_.ServiceType}
  })
ConvertTo-Json -InputObject $rows -Compress
"""


def eligible(row):
    """Return True only if a stopped Win32 service is strictly safe for orphan review/cleanup."""
    if not isinstance(row, dict):
        return False
    name = row.get("name") or ""
    display = row.get("display") or ""
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,120}", name):
        return False
    if row.get("state") != "Stopped":
        return False
    low_name, low_disp = name.lower(), str(display).lower()
    if any(low_name.startswith(p) or p in low_disp for p in PROTECTED_PREFIXES):
        return False
    if cleaner._never_name(name) or cleaner._never_name(display):
        return False
    if any(low_name.startswith(ac) or ac in low_disp for ac in lanes.ANTICHEAT):
        return False
    return local_tools.missing_target(dict(name=display or name, exe=row.get("exe") or ""))


def fingerprint(row):
    raw = f"{row['name']}\0{row.get('display','')}\0{row.get('exe','')}\0{row.get('start','')}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def token(row):
    return quick.token(row["name"] + "|" + fingerprint(row))


def scan():
    """Return eligible stopped orphan Win32 services keyed by opaque token."""
    rows = system_tools.ps(SCAN_PS, timeout=35)
    out = {}
    for r in rows:
        if eligible(r):
            item = dict(r, digest=fingerprint(r))
            out[token(item)] = item
    return out


def backup_service_key(service_name):
    """Export HKLM\\SYSTEM\\CurrentControlSet\\Services\\<name> to a verified .reg backup file."""
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,120}", service_name):
        raise ValueError("Invalid service name.")
    bdir = lanes.HOME / "service_backups"
    bdir.mkdir(parents=True, exist_ok=True)
    dest = bdir / f"{service_name}-{os.urandom(8).hex()}.reg"
    res = system_tools.ps(r"""
$name=$env:LANES_SVC_NAME
$dest=$env:LANES_SVC_BAK
$key="HKLM\SYSTEM\CurrentControlSet\Services\$name"
& reg.exe export $key $dest /y | Out-Null
if($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $dest)){throw 'Backup failed'}
@{ok=$true; size=(Get-Item -LiteralPath $dest).Length} | ConvertTo-Json -Compress
""", env={**os.environ, "LANES_SVC_NAME": service_name, "LANES_SVC_BAK": str(dest)})
    if not res or not res.get("ok") or not res.get("size"):
        raise RuntimeError("Service registry backup could not be verified. Nothing was removed.")
    return dest


def _removal_request(row):
    import base64, json
    data = {key: row.get(key) for key in ("name", "display", "exe", "start", "stype")}
    encoded = base64.b64encode(json.dumps(data).encode()).decode("ascii")
    return "$reviewed = '" + encoded + "'\n" + r"""
$ErrorActionPreference = 'Stop'
$row = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($reviewed)) | ConvertFrom-Json
if($row.name -notmatch '^[A-Za-z0-9._-]{1,120}$'){ exit 1 }
$svc = Get-CimInstance Win32_Service -Filter ("Name='" + $row.name + "'")
if(!$svc -or $svc.State -ne 'Stopped' -or $svc.DisplayName -cne $row.display -or
   $svc.PathName -cne $row.exe -or $svc.StartMode -cne $row.start -or
   $svc.ServiceType -cne $row.stype -or $svc.ServiceType -notmatch 'Own Process|Share Process'){ exit 1 }
$exe = [Environment]::ExpandEnvironmentVariables($svc.PathName.Trim())
if($exe -notmatch '^"([^"]+\.exe)"(?:\s|$)|^([A-Za-z]:\\[^"]+?\.exe)(?:\s|$)'){ exit 1 }
$file = if($Matches[1]){ $Matches[1] }else{ $Matches[2] }
if(!(Test-Path -LiteralPath ([IO.Path]::GetDirectoryName($file)) -PathType Container) -or
    (Test-Path -LiteralPath $file)){ exit 1 }
& ([IO.Path]::Combine([Environment]::SystemDirectory, 'sc.exe')) delete $row.name | Out-Null
exit $LASTEXITCODE
"""


def remove_orphan(selected_token):
    """Re-verify eligibility & fingerprint, back up the service registry key, then remove the orphan service."""
    with _LOCK:
        rows = scan()
        row = rows.get(selected_token)
        if not row or not eligible(row):
            raise ValueError("Service changed or is no longer eligible. Scan again.")
        backup_path = backup_service_key(row["name"])
        if scan().get(selected_token) != row:
            raise ValueError("Service changed during backup. Scan again.")
        # Never put deletion on the background helper's user-writeable queue.
        # Pass the exact reviewed identity, then check it again after UAC.
        if not tweaks._elevated(_removal_request(row)):
            raise RuntimeError("Service removal was declined, failed, or the service changed. Scan again.")
        history = store.get("removed_services", [])
        history.append(dict(name=row["name"], display=row.get("display"), backup=str(backup_path), when=int(time.time())))
        store.put("removed_services", history[-50:])
        return dict(removed=row["name"], backup=str(backup_path))
