"""Local device and connectivity checks. Skip unknown, protected and nonlocal entries."""
import os, re, subprocess, threading
from pathlib import Path
import system_tools as syswin, store, gpu, ctypes, psutil

_guard=threading.Lock()


class FanInfo(ctypes.Structure):
    _fields_=[("version",ctypes.c_uint),("fan",ctypes.c_uint),("speed",ctypes.c_uint)]

def nv_fans(nv,device):
    # NVIDIA nvmlFanSpeedInfo_v1_t. A successful zero reading is different from no reading.
    count=ctypes.c_uint()
    if not hasattr(nv,"nvmlDeviceGetNumFans") or nv.nvmlDeviceGetNumFans(device,ctypes.byref(count)):
        return {}
    result={}
    if count.value>32 or not hasattr(nv,"nvmlDeviceGetFanSpeedRPM"):
        return result
    for index in range(count.value):
        info=FanInfo(ctypes.sizeof(FanInfo)|(1<<24),index,0)
        if nv.nvmlDeviceGetFanSpeedRPM(device,ctypes.byref(info))==0 and info.speed<=30000:
            result[f"GPU fan {index+1}"]=f"{info.speed} RPM"
    return result

def sensors():
    import pc_platform, gpu_vendors
    data=pc_platform.extra_sensors()
    try:
        for k,v in gpu_vendors.hwinfo_sensors().items():
            data.setdefault(k,v)
    except Exception:
        pass
    try:
        for k,v in gpu_vendors.acpi_thermal_zones().items():
            data.setdefault(k,v)
    except Exception:
        pass
    try:
        nv,device=gpu._init()
        data.update(nv_fans(nv,device))
        for method,label,scale,unit in (("nvmlDeviceGetPowerUsage","GPU power",1000,"W"),
                                       ("nvmlDeviceGetFanSpeed","GPU fan target",1,"%")):
            value=ctypes.c_uint()
            read=getattr(nv,method,None)
            if read and read(device,ctypes.byref(value))==0:
                data[label]=f"{value.value/scale:g} {unit}"
    except (OSError,AttributeError):
        pass
    try:
        rows=syswin.ps("""
$r=@(Get-CimInstance Win32_Fan -ErrorAction SilentlyContinue | Where-Object { $_.DesiredSpeed -gt 0 } | Select-Object Name,DesiredSpeed)
ConvertTo-Json -InputObject $r -Compress
""")
        for i,row in enumerate(rows):
            if 0<row["DesiredSpeed"]<30000:
                data[f"Fan {i+1} target"]=str(row["DesiredSpeed"])+" RPM"
    except (RuntimeError,OSError):
        pass
    try:
        data.update(storage_sensors())
    except (RuntimeError,OSError,ValueError,KeyError,TypeError,subprocess.TimeoutExpired):
        pass
    return data


def missing_target(entry):
    import cleaner, lanes
    raw=entry.get("exe") or ""
    if not isinstance(raw,str):
        return False
    raw=os.path.expandvars(raw.strip())
    hit=re.match(r'^"([^"]+\.exe)"(?:\s|$)|^([A-Za-z]:\\[^"]+?\.exe)(?:\s|$)',raw,re.I)
    if not hit:
        return False
    path=Path(hit.group(1) or hit.group(2))
    if not path.is_absolute() or not re.fullmatch(r"[A-Za-z]:",path.drive):
        return False
    roots=[Path(os.environ[k]) for k in ("ProgramFiles","ProgramFiles(x86)","LOCALAPPDATA") if k in os.environ]
    if not any(path.is_relative_to(root) for root in roots) or ".." in path.parts:
        return False
    if any(cleaner._never_name(s) or s.lower().startswith(lanes.ANTICHEAT) for s in (*path.parts,entry.get("name",""))):
        return False
    if not path.parent.is_dir():
        return False
    try:
        path.stat()
    except FileNotFoundError:
        return True
    except OSError:
        pass
    return False


def leftovers():
    rows=syswin.ps(r"""
$rows=@(Get-CimInstance Win32_Service | Where-Object {$_.State -eq 'Stopped' -and $_.PathName} |
 ForEach-Object { @{name=$_.DisplayName; exe=$_.PathName; kind='Service'} })
$rows+=@(Get-ScheduledTask | Where-Object {$_.TaskPath -notlike '\Microsoft\*'} |
 ForEach-Object { $task=$_; foreach ($a in $task.Actions) { if ($a.Execute) {
 @{name=$task.TaskName; exe=$a.Execute; kind='Task'}
 } } })
ConvertTo-Json -InputObject $rows -Depth 3 -Compress
""",timeout=45)
    return [dict(name=r["name"],kind=r["kind"]) for r in rows if missing_target(r)]


def remember(label,host,delete=False):
    label=label.strip()
    if not 1<=len(label)<=48 or any(ord(c)<32 for c in label):
        raise ValueError("Enter a game or server name of up to 48 characters.")
    with _guard:
        saved=store.get("server_book",{})
        if delete:
            saved.pop(label,None)
        else:
            saved[label]=syswin.valid_host(host)
        store.put("server_book",saved)
    return saved


def adapters():
    return syswin.ps(r"""
$rows=@(Get-NetIPConfiguration | Where-Object {$_.NetAdapter.Status -eq 'Up'} | ForEach-Object {
 $cfg=$_
 $ip=Get-NetIPInterface -InterfaceIndex $cfg.InterfaceIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue
 if($ip){
  [pscustomobject]@{adapter=$cfg.InterfaceAlias; mtu=$ip.NlMtu;metric=$ip.InterfaceMetric;
  dns=@($cfg.DNSServer | ForEach-Object {$_.ServerAddresses} | Where-Object {$_});
  gateway=@($cfg.IPv4DefaultGateway | ForEach-Object {$_.NextHop} | Where-Object {$_});
  speed=$cfg.NetAdapter.LinkSpeed}
 }
})
ConvertTo-Json -InputObject $rows -Depth 4 -Compress
""")


def model_ram(file_bytes, learned=0):
    # Conservative CPU-loading estimate. Users can override for a GPU-offloaded model.
    return round(max(float(learned), 1.5+file_bytes/2**30*1.15),2)


def device_alerts():
    issues=[]
    for part in psutil.disk_partitions():
        if "fixed" not in part.opts:
            continue
        try:
            d=psutil.disk_usage(part.mountpoint)
            if d.percent>=95:
                issues.append(f"{part.device} is {d.percent:.0f}% full.")
        except OSError:
            continue
    battery=psutil.sensors_battery()
    if battery and not battery.power_plugged and battery.percent<=15:
        issues.append(f"Battery at {battery.percent:.0f}%. Connect power.")
    if psutil.virtual_memory().percent>=93:
        issues.append("Memory use is over 93%. Check background apps.")
    return issues


def driver_request(update_id,revision):
    if not isinstance(update_id,str) or not re.fullmatch(r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}",update_id):
        raise ValueError("Select an applicable display driver.")
    if type(revision) is not int or not 1<=revision<=2147483647:
        raise ValueError("Invalid driver revision.")
    return {"LANES_WU_ID":update_id,"LANES_WU_REV":str(revision)}


def windows_display_driver(update_id,revision):
    """Recheck applicability and approval in Windows Update. Never accept a licence or restart."""
    env={**os.environ,**driver_request(update_id,revision)}
    return syswin.ps(r"""
$s=New-Object -ComObject Microsoft.Update.Session
$q=$s.CreateUpdateSearcher()
$updates=$q.Search("IsInstalled=0 and IsHidden=0 and Type='Driver'").Updates
$u=@($updates | Where-Object { $_.Identity.UpdateID -eq $env:LANES_WU_ID -and
 $_.Identity.RevisionNumber -eq [int]$env:LANES_WU_REV -and $_.DriverClass -eq 'Display' })
if($u.Count -ne 1){ throw 'Driver unavailable' }
$item=$u[0]
if(!$item.EulaAccepted -or $item.InstallationBehavior.CanRequestUserInput){throw 'Use Windows Update'}
$installer=$s.CreateUpdateInstaller()
if ($installer.IsBusy -or $installer.RebootRequiredBeforeInstallation){throw 'Busy or pending restart'}
Add-Type -AssemblyName System.Windows.Forms
$choice=[Windows.Forms.MessageBox]::Show("Windows Update offers this display driver. Install it now? " + $item.Title, "Lanes", "YesNo","Warning","Button2")
if($choice -ne 'Yes') { @{cancelled=$true} | ConvertTo-Json -Compress; exit 0 }
$set=New-Object -ComObject Microsoft.Update.UpdateColl
$null=$set.Add($item)
$download=$s.CreateUpdateDownloader()
$download.Updates=$set
$result=$download.Download()
if(!$item.IsDownloaded -or $result.ResultCode -ne 2){throw 'Download incomplete'}
$before=(Get-ComputerRestorePoint | Measure-Object SequenceNumber -Maximum).Maximum
Checkpoint-Computer -Description 'Lanes before display driver' -RestorePointType DEVICE_DRIVER_INSTALL -WarningAction SilentlyContinue
$rp=Get-ComputerRestorePoint | Where-Object { $_.SequenceNumber -gt $before -and $_.Description -eq 'Lanes before display driver' }
if(!$rp){throw 'No fresh restore point'}
$installer.Updates=$set
$r=$installer.Install()
@{installed=($r.ResultCode -eq 2 -and $r.GetUpdateResult(0).ResultCode -eq 2);reboot=$r.RebootRequired} | ConvertTo-Json -Compress
""",timeout=1200,env=env)

def storage_sensors():
    rows=syswin.ps(r"""
$rows=@(Get-PhysicalDisk | ForEach-Object {
 $disk=$_
 $temp=$null
 try { $temp=($disk | Get-StorageReliabilityCounter -ErrorAction Stop).Temperature } catch {}
 [pscustomobject]@{number=$disk.DeviceId; health=[string]$disk.HealthStatus; temp=$temp}
})
ConvertTo-Json -InputObject $rows -Compress
""",timeout=15)
    out={}
    for row in rows:
        name="Disk "+str(row["number"])
        t=row.get("temp")
        if isinstance(t,(int,float)) and 0<t<130:
            out[name+" temperature"]=f"{t:g} \N{DEGREE SIGN}C"
        if row.get("health") in ("Healthy","Warning","Unhealthy"):
            out[name+" health"]=row["health"]
    return out


def _registry_value(key, name, limit):
    """Read into a fixed buffer. Never retry with a size supplied by the registry."""
    from ctypes import wintypes as wt
    query = ctypes.WinDLL("advapi32").RegQueryValueExW
    query.argtypes = [wt.HKEY, wt.LPCWSTR, wt.LPVOID, wt.LPDWORD, wt.LPVOID, wt.LPDWORD]
    query.restype = wt.LONG
    data = ctypes.create_string_buffer(limit)
    size, kind = wt.DWORD(limit), wt.DWORD()
    error = query(int(key), name, None, ctypes.byref(kind), data, ctypes.byref(size))
    if error:
        raise ctypes.WinError(error)
    return data.raw[:size.value], kind.value


def privacy_report():
    import winreg
    results={}
    for key,label in [("microphone","Microphone"),("webcam","Camera"),("location","Location"),
                      ("contacts","Contacts"),("appointments","Calendar"),("appDiagnostics","App diagnostics")]:
        root=r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,root+"\\"+key) as k:
                raw,kind=_registry_value(k,"Value",32)
                value=raw.decode("utf-16-le").removesuffix("\0") if kind==winreg.REG_SZ else None
        except (OSError,UnicodeError):
            value=None
        results[label]={"Allow":"Allow","Deny":"Deny","Prompt":"Ask"}.get(value,"Check in Windows")
    return results

def startup_leftovers(token=None):
    """Disable only an unchanged current-user Run entry whose direct program is missing."""
    import startup,hashlib
    def scan():
        for item in startup.apps():
            if not item["id"].startswith("HKCU|Run|") or item["locked"] or item["admin"]:
                continue
            if not item["on"] or not missing_target(dict(exe=item["command"],name=item["name"])):
                continue
            key=hashlib.sha256((item["id"]+"\0"+item["command"]).encode()).hexdigest()
            yield key,item
    with _guard:
        rows=dict(scan())
        if token is not None:
            entry=rows.get(token)
            if not entry:
                raise ValueError("This entry has changed. Refresh before continuing.")
            if not startup.set_enabled(entry["id"],False):
                raise RuntimeError("Windows declined the startup change.")
            rows=dict(scan())
            if token in rows:
                raise RuntimeError("Startup change not confirmed.")
        return [dict(token=k,name=v["name"],command=v["command"]) for k,v in rows.items()]

# On-demand Windows capability history. Do not store process paths or personal data.
def access_row(key,stamp,end,now):
    from datetime import datetime
    if type(stamp)!=int or stamp<=0 or type(end)!=int or end<0:
        return None
    seconds=stamp/10000000-11644473600
    if not now-7*86400<=seconds<=now:
        return None
    name=key.rsplit("#",1)[-1].rsplit("\\",1)[-1].split("/")[-1]
    if not name or ":" in name:
        return None
    return dict(app=name[:96],start=datetime.fromtimestamp(seconds).strftime("%Y-%m-%d %H:%M"),
                ended=end>=stamp)

def recent_access():
    import winreg,time
    base=r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"
    report=[]
    now=time.time()
    for cap,label in [("microphone","Microphone"),("webcam","Camera"),("location","Location")]:
        entries=[]
        available=False
        for sub in ("","\\NonPackaged"):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER,base+"\\"+cap+sub) as k:
                    available=True
                    for i in range(min(2048,winreg.QueryInfoKey(k)[0])):
                        try:
                            key=winreg.EnumKey(k,i)
                            if key=="NonPackaged":
                                continue
                            with winreg.OpenKey(k,key) as app:
                                a=winreg.QueryValueEx(app,"LastUsedTimeStart")[0]
                                b=winreg.QueryValueEx(app,"LastUsedTimeStop")[0]
                            row=access_row(key,a,b,now)
                            if row: entries.append(row)
                        except OSError:
                            continue
            except OSError:
                continue
        entries.sort(key=lambda row:row["start"],reverse=True)
        report.append(dict(label=label,available=available,entries=entries[:30]))
    return report
