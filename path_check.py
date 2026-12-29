"""Explicit, short-lived IPv4 path checks. Never change routes or radio power."""
import ipaddress, socket, ssl, struct, time, threading
from concurrent.futures import ThreadPoolExecutor
import failover,system_tools

HOST="www.microsoft.com"
LOCK=threading.Lock()
_GATEWAY_LOCK=threading.Lock()
DETAIL=r"""
$paths=@(Snapshot)
foreach($row in $paths){
 $addr=@(Get-NetIPAddress -InterfaceIndex $row.idx -AddressFamily IPv4 -AddressState Preferred |
         Where-Object { !$_.SkipAsSource })
 if ($addr.Count -ne 1){throw 'Ambiguous source address'}
 $row|Add-Member -NotePropertyName source -NotePropertyValue $addr[0].IPAddress
}
ConvertTo-Json -InputObject $paths -Compress -Depth 3
"""

def routes():
    return system_tools.ps(failover.SCAN+DETAIL)

def validate(rows):
    if (len(rows)!=2 or {r["type"] for r in rows}!={6,71}
        or any(len({r[k] for r in rows})!=2 for k in ("idx","source","uid"))
        or any(not r["uid"] or not ipaddress.IPv4Address(r["source"]).is_private for r in rows)):
        raise ValueError("Connect both Wi-Fi and Ethernet on a private network. Disconnect VPNs before testing.")
    return sorted(rows,key=lambda r:r["total"])

def signature(rows):
    return sorted(tuple(r[k] for k in ("uid","idx","gw","source","type","total","cost")) for r in rows)

def resolve():
    for entry in socket.getaddrinfo(HOST,443,socket.AF_INET,socket.SOCK_STREAM):
        ip=ipaddress.IPv4Address(entry[4][0])
        if ip.is_global and not ip.is_multicast:
            return str(ip),443
    raise ValueError("No public IPv4 address returned for the test site.")

def probe(target,row=None):
    ctx=ssl.create_default_context()
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock:
        sock.settimeout(2.5)
        if row is not None:
            sock.setsockopt(socket.IPPROTO_IP,31,struct.pack("!I",row["idx"]))
            sock.bind((row["source"],0))
        start=time.monotonic()
        sock.connect(target)
        elapsed=round(1000*(time.monotonic()-start),1)
        source=sock.getsockname()[0]
        if row is not None and source!=row["source"]:
            raise OSError("Wrong source")
        with ctx.wrap_socket(sock,server_hostname=HOST) as secured:
            if not secured.getpeercert():
                raise OSError("No certificate")
        return source,elapsed

def sample(row,target):
    import statistics
    times=[]
    for _ in range(3):
        try:
            times.append(probe(target,row)[1])
        except OSError:
            continue
    return dict(name=row["alias"],passed=len(times),ms=statistics.median(times) if times else None,
                metric=row["total"])

def summary(rows,tests,source):
    actual=next((r["alias"] for r in rows if r["source"]==source),None)
    if actual is None:
        note="Could not confirm the default connection."
    elif all(t["passed"]==3 for t in tests):
        note="Both paths passed. No outage was simulated."
    else:
        note="Some tests failed. Check the affected connection before changing priorities."
    return dict(paths=tests,default=actual,note=note)

def compare():
    if not LOCK.acquire(False):
        raise ValueError("A path comparison is already running.")
    try:
        before=validate(routes())
        target=resolve()
        with ThreadPoolExecutor(max_workers=2) as pool:
            tests=list(pool.map(lambda row:sample(row,target),before))
        try:
            source=probe(target)[0]
        except OSError:
            source=None
        if signature(before)!=signature(routes()):
            raise ValueError("Network changed during the comparison. Run it again.")
        return summary(before,tests,source)
    finally:
        LOCK.release()

def observe():
    # Normal Windows routing only. No forced interface or adapter changes.
    import psutil
    try:
        source,ms=probe(resolve())
    except (OSError,ValueError):
        return dict(online=False)
    name=next((name for name,addrs in psutil.net_if_addrs().items()
               if any(a.family==socket.AF_INET and a.address==source for a in addrs)),None)
    return dict(online=True,name=name,ms=ms)


# Find-NetRoute consults the route table. This documentation address is never contacted.
_GATEWAY=r"""
$routes=@(Find-NetRoute -RemoteIPAddress '192.0.2.1' | Where-Object { $_.DestinationPrefix })
$result=@{state='unknown'; name=''}
if ($routes.Count -eq 1 -and $routes[0].DestinationPrefix -eq '0.0.0.0/0') {
 $route=$routes[0]
 $name=[string]$route.InterfaceAlias
 $result.name=$name.Substring(0,[Math]::Min(256,$name.Length))
 if ($route.NextHop -ne '0.0.0.0') {
  $neighbors=@(Get-NetNeighbor -AddressFamily IPv4 -InterfaceIndex $route.InterfaceIndex `
               -IPAddress $route.NextHop -ErrorAction SilentlyContinue | Select-Object -First 2)
  if ($neighbors.Count -eq 1) {
   switch ([string]$neighbors[0].State) {
    'Reachable' { $result.state='reachable' }
    'Unreachable' { $result.state='unreachable' }
   }
  }
 }
}
$result | ConvertTo-Json -Compress
"""


def observe_gateway():
    if not _GATEWAY_LOCK.acquire(False):
        # A previous watch can still be completing its last read after Stop.
        return dict(state="busy")
    try:
        return system_tools.ps(_GATEWAY,timeout=8)
    finally:
        _GATEWAY_LOCK.release()
