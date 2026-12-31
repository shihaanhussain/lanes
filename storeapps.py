"""Microsoft Store apps for the Installed apps list: the ones in the Start menu, for this user.

Read with Windows' own Get-AppxPackage, in the background because it takes a few seconds. Removing one uses
Remove-AppxPackage for this user only, after the user says yes in Lanes. Parts of Windows aren't listed."""
import os, threading, time

import system_tools

FRESH_S = 300
KEEP = ("Microsoft.WindowsStore_", "Microsoft.DesktopAppInstaller_", "Microsoft.StorePurchaseApp_",
        "Microsoft.SecHealthUI_", "Microsoft.WindowsTerminal_")  # Windows leans on these: shown, not removable here
_START_APP_NAMES = r"""
ForEach-Object { if ($_.AppID -match '^([^!\\]+)!') { if (-not $n.ContainsKey($matches[1])) { $n[$matches[1]]=$_.Name } } }
"""
_START_APPS = "$n=@{}; Get-StartApps | " + _START_APP_NAMES
_USER_APPS = r"""Get-AppxPackage -PackageTypeFilter Main | Where-Object { -not $_.IsFramework -and -not $_.NonRemovable -and
 [string]$_.SignatureKind -ne 'System' -and $n.ContainsKey($_.PackageFamilyName) }"""
LIST = _START_APPS + "$r=@(" + _USER_APPS + r""" | ForEach-Object {
 @{name=$n[$_.PackageFamilyName]; full=$_.PackageFullName; version=[string]$_.Version; folder=[string]$_.InstallLocation} })
ConvertTo-Json -InputObject $r -Depth 3 -Compress
"""
_INVENTORY_APPS = r"""
$n=@{}; $menu=@(Get-StartApps | Select-Object -First 8193); $skipped=$false
$menu | Select-Object -First 8192 | """ + _START_APP_NAMES + "$r=@(" + _USER_APPS + r""" |
 Select-Object -First 1025 | ForEach-Object {
 $name=$n[$_.PackageFamilyName]
 if ($name.Length -le 240) {
  $publisher=[string]$_.Publisher
  if ($publisher -match '^CN=("([^"]+)"|[^,]+)') { $publisher=$matches[1].Trim('"') }
  if ($publisher.Length -gt 240) { $publisher=''; $skipped=$true }
  @{name=$name; family=$_.PackageFamilyName; version=[string]$_.Version; publisher=$publisher}
 } else { $skipped=$true; @{name=''} }
 })
@{rows=$r; incomplete=($skipped -or $menu.Count -gt 8192)} | ConvertTo-Json -Depth 3 -Compress
"""
_S = {"rows": None, "t": 0.0, "running": False}
_LOCK = threading.Lock()


def read():
    import installed
    out = []
    for r in system_tools.ps(LIST, timeout=60):
        name, full = str(r.get("name") or "").strip(), str(r.get("full") or "")
        if not name or not full or installed.hidden(name, full) or installed.is_riot(name, full):
            continue
        out.append({"id": "STORE|" + full, "name": name, "version": str(r.get("version") or ""),
                    "folder": str(r.get("folder") or ""), "can_uninstall": not full.startswith(KEEP)})
    return out


def read_replacement_inventory():
    """Read current-user Store app metadata synchronously, without refreshing the Installed apps cache."""
    result = system_tools.ps(_INVENTORY_APPS, timeout=20)
    rows = result.get("rows") if isinstance(result, dict) else None
    if not isinstance(rows, list):
        raise ValueError("Windows did not return an app list.")
    return rows[:1024], bool(result.get("incomplete")) or len(rows) > 1024


def _load():
    try:
        rows = read()
        with _LOCK:
            _S["rows"] = rows
    except (RuntimeError, OSError, ValueError, AttributeError):
        pass  # the list stays as it was; the page says Store apps couldn't be read if there never was one
    finally:
        _S.update(t=time.time(), running=False)


def rows():
    """(rows or None, still reading). Starts a fresh read in the background when the last one is old."""
    with _LOCK:
        if not _S["running"] and time.time() - _S["t"] > FRESH_S:
            _S["running"] = True
            threading.Thread(target=_load, daemon=True, name="storeapps").start()
        return _S["rows"], _S["running"]


def forget():
    """The list changed: read it again next time it's asked for."""
    _S["t"] = 0.0


def remove(app_id):
    """Remove one Store app for this user. "" when done, else why not. The name is looked up again from Windows."""
    try:
        row = next((r for r in read() if r["id"] == str(app_id)), None)
    except (RuntimeError, OSError, ValueError):
        return "Windows didn't answer. Try again."
    if not row:
        return "Windows doesn't list that app any more."
    if not row["can_uninstall"]:
        return "Windows needs this app, so Lanes leaves it."
    try:
        system_tools.ps("Remove-AppxPackage -Package $env:LANES_PKG; 'true'", timeout=180,
                        env={**os.environ, "LANES_PKG": row["id"].split("|", 1)[1]})
    except (RuntimeError, OSError, ValueError):
        return "Windows couldn't remove it. Close the app and try again."
    import winapps
    parts = row["id"].split("|", 1)[1].split("_")
    winapps.note_removed(parts[0] + "_" + parts[-1], row["name"])  # name_version_kind_region_publisher
    with _LOCK:
        _S["rows"] = [r for r in _S["rows"] or [] if r["id"] != row["id"]]
    return ""
