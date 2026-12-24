"""Allow-listed Windows diagnostics. No changes to adapters, firewall rules or routes."""
import ctypes, json, os, re, statistics, subprocess, threading, time
from pathlib import Path
import store, tweaks

SYSTEM = Path(os.environ["SystemRoot"]) / "System32"
PS = SYSTEM / "WindowsPowerShell/v1.0/powershell.exe"
_LOCK = threading.Lock()


def ps_env(env=None):
    """The environment for Windows PowerShell. Started from PowerShell 7, Lanes inherits a module path whose modules
    Windows PowerShell can't load, so it is left out and Windows PowerShell uses its own."""
    return {k: v for k, v in (env or os.environ).items() if k.upper() != "PSMODULEPATH"}


def ps(script, timeout=25, env=None):
    prefix = "$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.UTF8Encoding]::new();"
    try:
        r = subprocess.run([str(PS),"-NoProfile","-NonInteractive","-Command",prefix+script],
                           creationflags=subprocess.CREATE_NO_WINDOW,timeout=timeout,
                           capture_output=True,encoding="utf8",errors="replace",env=ps_env(env))
    except subprocess.TimeoutExpired as exc:  # callers handle RuntimeError; a busy PC must not crash them
        raise RuntimeError("Windows took too long to answer.") from exc
    if r.returncode:
        raise RuntimeError("Windows could not complete the request.")
    return json.loads(r.stdout.strip().lstrip("\ufeff"))


def stats(samples):
    values = [x for x in samples if x is not None]
    gaps = [abs(a-b) for a,b in zip(samples,samples[1:]) if a is not None and b is not None]
    return dict(mean=round(statistics.mean(values),1) if values else None,
                jitter=round(statistics.mean(gaps),1) if gaps else None,
                lost=len(samples)-len(values),sent=len(samples))


def valid_host(host):
    host = host.strip().lower()
    if len(host)>253 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",p) for p in host.split(".")):
        raise ValueError("Enter one hostname or IPv4 address without a port.")
    return host


def network(host):
    host=valid_host(host)
    result = ps(r"""
$routes=@(Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue |
    Sort-Object { $_.RouteMetric+$_.InterfaceMetric } | ForEach-Object {
    [pscustomobject]@{adapter=$_.InterfaceAlias; gateway=$_.NextHop; metric=($_.InterfaceMetric+$_.RouteMetric); state=[string]$_.State}
})
$dns=$false
try { $dns=@([Net.Dns]::GetHostAddresses($env:LANES_CHECK_HOST)).Count -gt 0 } catch {}
$p=New-Object System.Net.NetworkInformation.Ping
$values=New-Object 'System.Collections.Generic.List[object]'
try {
  if($dns){ foreach($i in 1..8){
    $v=$null
    try { $r=$p.Send($env:LANES_CHECK_HOST,850); if($r.Status -eq 'Success'){$v=$r.RoundtripTime} } catch {}
    $values.Add($v)
    Start-Sleep -Milliseconds 150
  }}
} finally {$p.Dispose()}
@{routes=$routes; resolved=$dns; samples=$values.ToArray()} | ConvertTo-Json -Depth 4 -Compress
""",env={**os.environ,"LANES_CHECK_HOST":host})
    record = dict(host=host,when=time.strftime("%Y-%m-%d %H:%M"),resolved=result["resolved"],**stats(result["samples"]))
    with _LOCK:
        history = [record]+store.get("connection_samples",[])[:29]
        store.put("connection_samples",history)
    return dict(routes=result["routes"],history=history)


def clear_dns():
    r = subprocess.run([str(SYSTEM/"ipconfig.exe"),"/flushdns"], timeout=15, capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    return r.returncode == 0


def restore_point():
    # A rate-limited checkpoint can silently do nothing. Require a new matching sequence number.
    return ps(r"""
$old=(Get-ComputerRestorePoint | Measure-Object SequenceNumber -Maximum).Maximum
Checkpoint-Computer -Description 'Lanes before uninstall' -RestorePointType APPLICATION_UNINSTALL -WarningAction SilentlyContinue
$point=Get-ComputerRestorePoint | Where-Object { $_.SequenceNumber -gt $old -and $_.Description -eq 'Lanes before uninstall' }
[bool]$point | ConvertTo-Json
""",timeout=150)


# Lenovo WMI returns Boolean on Legion 83G0. Never coerce a false result to integer zero.
LEGION_STATUS=r"""
function Test-LegionSuccess($result) {
 $code=$result.ReturnValue
 if ($code -is [bool]) {return $code}
 return (($code -is [uint32] -or $code -is [int32]) -and $code -eq 0)
}
"""

def legion():
    return ps(LEGION_STATUS+r"""
$unit=Get-CimInstance -Namespace root/wmi -ClassName LENOVO_GAMEZONE_DATA | Select-Object -First 1
$result=@{}
foreach($key in 'GetFan1Speed','GetFan2Speed','GetCPUTemp','GetGPUTemp','GetSmartFanMode','GetKeyboardLight','GetPowerChargeMode','IsSupportIGPUMode','GetIGPUModeStatus','IsSupportFanCooling'){
 try{
 $r=Invoke-CimMethod -InputObject $unit -MethodName $key
 $v=@($r.PSObject.Properties | Where-Object {$_.Name -notin 'PSComputerName','ReturnValue','RunspaceId'} | ForEach-Object {$_.Value})
 if(Test-LegionSuccess $r){
  if($null -ne $r.Data){$result[$key]=[int]$r.Data}
  elseif($v.Count -eq 1){$result[$key]=[int]$v[0]}
 }
 } catch {}
}
$result | ConvertTo-Json -Compress
""")


def readings(raw):
    fields = {}
    for k,label in [("GetFan1Speed","Fan 1"),("GetFan2Speed","Fan 2"),("GetCPUTemp","CPU"),("GetGPUTemp","GPU")]:
        v=raw.get(k)
        fan="Fan" in k
        if type(v) is int and (0 <= v <= 15000 if fan else 1 <= v <= 120):
            fields[label]=str(v)+(" RPM" if fan else " °C")
    return fields


def plans():
    import lanes
    return dict(current=tweaks.power_get()[1], plans=tweaks.power_plans(),
                selected={k:p.get("power_plan","") for k,p in lanes.profiles().items()})


def save_plan(mode,plan):
    import lanes
    profiles = lanes.profiles()
    if mode not in profiles or (plan and plan not in tweaks.power_plans()):
        raise ValueError("Mode or power plan no longer available.")
    if plan:
        profiles[mode]["power_plan"]=plan
    else:
        profiles[mode].pop("power_plan",None)
    lanes.save(lanes.PROFILES,profiles)
