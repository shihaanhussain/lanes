"""System checkup for the Settings tab: BIOS, chipset driver, Windows Update and devices with problems.

Everything is read from this PC (the registry, Windows Update's own API, Plug and Play), so it works offline except
the Windows Update search, which needs Windows to reach Microsoft. Lanes never downloads or installs anything here:
each row links to the official page (board maker, AMD, Intel) or to Windows Update and Device Manager.
"""
import json, re, subprocess, time, urllib.parse, winreg

NOWIN = 0x08000000

# Official places Lanes may open from the page (open_link refuses anything else)
LINK_HOSTS = ("github.com", "www.nvidia.com", "www.amd.com", "www.intel.com", "www.asus.com", "rog.asus.com",
              "www.msi.com", "www.gigabyte.com", "www.asrock.com", "www.bing.com")
LINK_SPECIAL = ("ms-settings:privacy-webcam","ms-settings:privacy-contacts","ms-settings:privacy-calendar","ms-settings:privacy-appdiagnostics","ms-settings:personalization-lighting","services.msc","taskschd.msc","ms-settings:privacy-backgroundapps","ms-settings:privacy-feedback","ms-settings:privacy-location","ms-settings:display-advancedgraphics", "ms-settings:sound", "ms-settings:apps-volume", "ms-settings:privacy-microphone", "ms-settings:network-status", "ms-settings:privacy-general", "ms-settings:windowsupdate", "ms-settings:windowsupdate-optionalupdates", "devmgmt.msc")

AM4 = ("A320", "B350", "X370", "B450", "X470", "A520", "B550", "X570")
AM5 = ("A620", "B650", "X670", "B840", "B850", "X870")


def _reg(path, name, hive=winreg.HKEY_LOCAL_MACHINE):
    try:
        with winreg.OpenKey(hive, path) as k:
            return str(winreg.QueryValueEx(k, name)[0]).strip()
    except OSError:
        return ""


def _uninstall_version(pattern):
    """DisplayVersion of an installed program whose name matches pattern (Settings > Apps)."""
    for base in (r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
                 r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as k:
                for i in range(winreg.QueryInfoKey(k)[0]):
                    sub = winreg.EnumKey(k, i)
                    name = _reg(f"{base}\\{sub}", "DisplayName")
                    if name and re.search(pattern, name, re.I):
                        return name, _reg(f"{base}\\{sub}", "DisplayVersion")
        except OSError:
            pass
    return None, None


def board():
    """Board maker, model, BIOS version and date, and where its maker lists newer BIOS versions."""
    b = r"HARDWARE\DESCRIPTION\System\BIOS"
    maker, model = _reg(b, "BaseBoardManufacturer"), _reg(b, "BaseBoardProduct")
    ver, date = _reg(b, "BIOSVersion"), _reg(b, "BIOSReleaseDate")
    try:  # the registry gives MM/DD/YYYY
        date = time.strftime("%d %b %Y", time.strptime(date, "%m/%d/%Y"))
    except ValueError:
        pass
    q = urllib.parse.quote(model)
    m = maker.lower()
    if "asus" in m:
        url = f"https://www.asus.com/supportonly/{q}/helpdesk_bios/"
    elif "micro-star" in m or "msi" in m:
        url = f"https://www.msi.com/search/{q}"
    elif "gigabyte" in m:
        url = f"https://www.gigabyte.com/Search?kw={q}"
    elif "asrock" in m:
        url = "https://www.asrock.com/support/index.asp?cat=BIOS"
    else:
        url = "https://www.bing.com/search?q=" + urllib.parse.quote(f"{maker} {model} BIOS download")
    short = {"asustek computer inc.": "ASUS", "micro-star international co., ltd.": "MSI",
             "gigabyte technology co., ltd.": "Gigabyte"}.get(m, maker)
    return {"maker": short, "model": model, "bios": ver, "date": date, "url": url}


def chipset(model=""):
    """The installed chipset software and AMD's or Intel's page for the newest one."""
    cpu = _reg(r"HARDWARE\DESCRIPTION\System\CentralProcessor\0", "ProcessorNameString")
    if "AMD" in cpu.upper():
        name, ver = _uninstall_version(r"^AMD Chipset Software")
        chip = next((c for c in AM4 + AM5 if c in model.upper()), None)
        if chip:
            url = f"https://www.amd.com/en/support/downloads/drivers.html/chipsets/{'am4' if chip in AM4 else 'am5'}/{chip.lower()}.html"
        else:
            url = "https://www.amd.com/en/support/download/drivers.html"
        return {"vendor": "AMD", "name": "AMD Chipset Software", "version": ver, "chip": chip, "url": url}
    name, ver = _uninstall_version(r"Intel.*Chipset")
    return {"vendor": "Intel", "name": name or "Intel chipset", "version": ver, "chip": None,
            "url": "https://www.intel.com/content/www/us/en/support/detect.html"}


def windows():
    v = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    name = _reg(v, "ProductName").replace("Windows 10", "Windows 11") if int(_reg(v, "CurrentBuild") or 0) >= 22000 \
        else _reg(v, "ProductName")
    return {"name": name, "release": _reg(v, "DisplayVersion"), "build": f"{_reg(v, 'CurrentBuild')}.{_reg(v, 'UBR')}"}


_PS_UPDATES = r"""
$ErrorActionPreference = 'Stop'
$out = @{ updates = @(); error = $null; reboot = (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired') }
try {
  $s = (New-Object -ComObject Microsoft.Update.Session).CreateUpdateSearcher()
  $r = $s.Search("IsInstalled=0 and IsHidden=0")
  foreach ($u in $r.Updates) {
    $out.updates += @{ uid=$u.Identity.UpdateID; revision=$u.Identity.RevisionNumber;
                       display=($u.Type -eq 2 -and $u.DriverClass -eq 'Display' -and $u.EulaAccepted -and !$u.InstallationBehavior.CanRequestUserInput);
                       title = $u.Title; driver = ($u.Type -eq 2); mb = [math]::Round($u.MaxDownloadSize / 1MB);
                       security = [bool]($u.Categories | Where-Object { $_.Name -match 'Security|Critical' });
                       optional = -not $u.AutoSelectOnWebSites }
  }
} catch { $out.error = $_.Exception.Message }
try {
  $out.devices = @(Get-PnpDevice -PresentOnly -ErrorAction Stop | Where-Object { $_.Status -eq 'Error' -or ($_.ConfigManagerErrorCode -and $_.ConfigManagerErrorCode -ne 0 -and $_.ConfigManagerErrorCode -ne 22) } |
    ForEach-Object { @{ name = $_.FriendlyName; cls = $_.Class; code = [int]$_.ConfigManagerErrorCode } })
} catch { $out.devices = @() }
$out | ConvertTo-Json -Depth 4 -Compress
"""


def updates(timeout=180):
    """Pending Windows updates (driver updates marked) and devices with problems, from Windows itself."""
    try:
        p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_UPDATES],
                           capture_output=True, text=True, timeout=timeout, creationflags=NOWIN)
        if p.returncode or not p.stdout.strip():  # no answer isn't "no updates"
            return {"updates": [], "devices": [], "reboot": False, "error": "Windows Update didn't answer. Try again."}
        r = json.loads(p.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return {"updates": [], "devices": [], "reboot": False, "error": repr(e)[:200]}
    for k in ("updates", "devices"):  # ConvertTo-Json turns a one-item list into an object
        v = r.get(k) or []
        r[k] = [v] if isinstance(v, dict) else v
    if r.get("error"):
        r["error"] = "Couldn't reach Windows Update" if re.search(r"0x8024|network|internet", r["error"], re.I) \
            else r["error"][:200]
    return r


def check(do_updates=True):
    b = board()
    out = {"board": b, "chipset": chipset(b["model"]), "windows": windows(), "t": time.time()}
    if do_updates:
        out.update(updates())
    return out


if __name__ == "__main__":
    t = time.time()
    print(json.dumps(check(), indent=1))
    print(f"{time.time() - t:.1f} s")
