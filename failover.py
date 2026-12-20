"""Offer a temporary priority change only for a failed, redundant LAN gateway."""
import ipaddress, json, ctypes, os, sys
import system_tools

SCAN=r"""
function Snapshot {
 $interfaces=@(Get-NetAdapter | Where-Object Status -eq 'Up')
 $defaults=@(Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' -PolicyStore ActiveStore -ErrorAction SilentlyContinue)
 if ($interfaces.Count -ne 2 -or $defaults.Count -ne 2) {return}
 if (@(Get-NetRoute -AddressFamily IPv4 -PolicyStore ActiveStore | Where-Object { $_.DestinationPrefix -in @('0.0.0.0/1','128.0.0.0/1') }).Count) {return}
 foreach ($r in $defaults) {
  $a=@($interfaces | Where-Object ifIndex -eq $r.InterfaceIndex)
  if ($a.Count -ne 1 -or !$a[0].HardwareInterface -or $a[0].Virtual -or [int]$a[0].NdisPhysicalMedium -eq 10 -or [int]$a[0].InterfaceType -notin @(6,71)) {return}
  $neighbor=@(Get-NetNeighbor -AddressFamily IPv4 -InterfaceIndex $r.InterfaceIndex -IPAddress $r.NextHop -ErrorAction SilentlyContinue)
  if ($neighbor.Count -ne 1) {return}
  $ip=Get-NetIPInterface -AddressFamily IPv4 -InterfaceIndex $r.InterfaceIndex
  [pscustomobject]@{idx=[int]$r.InterfaceIndex;alias=$a[0].Name;gw=$r.NextHop;state=[string]$neighbor[0].State;
  cost=[int]$r.RouteMetric;total=([int]$r.RouteMetric+[int]$ip.InterfaceMetric);type=[int]$a[0].InterfaceType;uid=[string]$a[0].InterfaceGuid}
 }
}
"""
NO="No verified Ethernet and Wi-Fi failover available. Routes left unchanged."

def plan(rows):
    if len(rows)!=2:
        return
    bad,good=sorted(rows,key=lambda r:r["total"])
    if (bad["state"]!="Unreachable" or good["state"]!="Reachable" or
        bad["total"]>=good["total"] or bad["gw"]!=good["gw"] or bad["idx"]==good["idx"]
        or {bad["type"],good["type"]}!={6,71} or not bad["uid"] or not good["uid"]):
        return
    gateway=ipaddress.IPv4Address(bad["gw"])
    if not any(gateway in ipaddress.ip_network(net) for net in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):
        return
    metric=bad["cost"]+good["total"]-bad["total"]+15
    if metric>65535:
        return
    return dict(bad=bad,good=good,metric=metric)

def snapshot():
    return system_tools.ps(SCAN+"ConvertTo-Json -InputObject @(Snapshot) -Compress -Depth 4")

def inspect():
    return plan(snapshot())

def offer(start=False):
    rows=snapshot()
    candidate=plan(rows)
    if not candidate and len(rows)==2 and {r["type"] for r in rows}=={6,71}:
        ordered=sorted(rows,key=lambda r:r["total"])
        detail=" · ".join(f"{r['alias']} gateway {r['state'].lower()} (cost {r['total']})" for r in ordered)
        note="Both gateways reachable." if all(r["state"]=="Reachable" for r in rows) else "No confirmed failover condition."
        return dict(ready=False,note=f"{note} {detail}. Routes unchanged.")
    if not candidate:
        return dict(ready=False,note=NO)
    b,g=candidate["bad"],candidate["good"]
    if not start:
        return dict(ready=True,note=f"{b['alias']} cannot reach {b['gw']}. {g['alias']} has a reachable gateway. Prefer it temporarily?")
    import tweaks
    exe,params,cwd=tweaks.elevate_target("--lan-repair")
    r=ctypes.windll.shell32.ShellExecuteW(None,"runas",exe,params,cwd,1)
    return dict(ready=False,note="Review the Windows prompt, then check again." if r>32 else "Windows did not start the repair.")

# Check Windows route selection separately from the on-link gateway. Both adapters
# can share that gateway, so a successful unbound ping alone cannot identify the path.
VERIFY=r"""
function Test-AlternatePath($good) {
 $choice=@(Find-NetRoute -RemoteIPAddress '192.0.2.1' | Where-Object { $_.DestinationPrefix -eq '0.0.0.0/0' })
 if ($choice.Count -ne 1 -or $choice[0].InterfaceIndex -ne $good.idx -or $choice[0].NextHop -ne $good.gw) {return $false}
 $neighbor=@(Get-NetNeighbor -InterfaceIndex $good.idx -IPAddress $good.gw -AddressFamily IPv4)
 return ($neighbor.Count -eq 1 -and [string]$neighbor[0].State -eq 'Reachable')
}
"""
APPLY=r"""
$p=$env:LANES_PRIORITY | ConvertFrom-Json
$b=$p.bad
$g=$p.good
function Matches($actual,$expected) {
 return ($actual.idx -eq $expected.idx -and $actual.uid -eq $expected.uid -and $actual.gw -eq $expected.gw -and
  $actual.cost -eq $expected.cost -and $actual.total -eq $expected.total -and $actual.state -eq $expected.state)
}
$now=@(Snapshot | Sort-Object total)
if ($now.Count -ne 2 -or !(Matches $now[0] $b) -or !(Matches $now[1] $g)) {throw 'Network changed'}
$argsRoute=@{DestinationPrefix='0.0.0.0/0';NextHop=$b.gw;InterfaceIndex=$b.idx;PolicyStore='ActiveStore';AddressFamily='IPv4'}
$keep=$false
try {
 Set-NetRoute @argsRoute -RouteMetric $p.metric -Confirm:$false
 Start-Sleep -Seconds 1
 $after=@(Snapshot | Sort-Object total)
 if ($after.Count -eq 2 -and (Matches $after[0] $g) -and $after[1].uid -eq $b.uid -and $after[1].cost -eq $p.metric) {
   $keep=Test-AlternatePath $g
 }
} finally {
 if (!$keep) {
  $curr=@(Get-NetRoute @argsRoute)
  $iface=Get-NetAdapter -InterfaceIndex $b.idx
  if ($curr.Count -ne 1 -or [string]$iface.InterfaceGuid -ne $b.uid -or $curr[0].RouteMetric -ne $p.metric) {throw 'Changed externally'}
  Set-NetRoute @argsRoute -RouteMetric $b.cost -Confirm:$false
  if ((Get-NetRoute @argsRoute).RouteMetric -ne $b.cost) {throw 'Rollback failed'}
 }
}
ConvertTo-Json -InputObject $keep
"""

def elevated(dialog):
    p=inspect()
    if not p:
        return NO
    b,g=p["bad"],p["good"]
    if not dialog(f"Prefer {g['alias']} over {b['alias']} for IPv4? Both use {b['gw']}. This raises the failed route metric from {b['cost']} to {p['metric']} until the route is recreated or Windows restarts. Active calls or downloads may disconnect. Do not continue on VPN or remote desktop.",yesno=True):
        return "Cancelled. No changes made."
    ok=system_tools.ps(SCAN+VERIFY+APPLY,env={**os.environ,"LANES_PRIORITY":json.dumps(p)},timeout=60)
    return "Windows selected the alternate route and its gateway is reachable. Test internet access again." if ok else "Could not verify gateway. Previous priority restored."

