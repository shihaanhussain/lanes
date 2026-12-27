"""Reversible cleanup for missing, current-user, non-elevated root tasks only."""
from pathlib import Path
import os,threading
import system_tools,store,local_tools,quick
_lock=threading.Lock()

# Task contents are data. Never run an action or import task XML.
PS=r"""
$scheduler=New-Object -ComObject Schedule.Service
$scheduler.Connect()
$folder=$scheduler.GetFolder('\')
$me=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
function Read-LanesCandidate($t) {
 $d=$t.Definition
 if($t.State -notin 1,3 -or $d.Settings.Hidden -or $d.Settings.RunOnlyIfIdle -or
    $d.Principal.RunLevel -ne 0 -or $d.Principal.LogonType -ne 3 -or
    $d.Principal.GroupId -or $d.Actions.Count -ne 1){return}
 $who=$d.Principal.UserId
 if($who -ne $me){
   if(!$who -or $who.StartsWith('S-')){return}
   $account=[Security.Principal.NTAccount]::new($who)
   if($account.Translate([Security.Principal.SecurityIdentifier]).Value -ne $me){return}
 }
 $a=$d.Actions.Item(1)
 if($a.Type -ne 0 -or !$a.Path -or $a.Arguments -or $a.WorkingDirectory){return}
 $exe=$a.Path.Trim('"')
 if($exe -notmatch '^[A-Za-z]:\\[^%"]+\.exe$' -or $exe.Substring(2).Contains(':') -or
    !$exe.StartsWith(($env:LOCALAPPDATA+'\Programs\'),[StringComparison]::OrdinalIgnoreCase)){return}
 if(![IO.Directory]::Exists([IO.Path]::GetDirectoryName($exe))){return}
 try { [void][IO.File]::GetAttributes($exe); return }
 catch [IO.FileNotFoundException] {}
 catch {return}
 $hash=[Security.Cryptography.SHA256]::Create()
 try {
  $text=$t.Xml
  $fingerprint=[Convert]::ToBase64String($hash.ComputeHash([Text.Encoding]::UTF8.GetBytes($text)))
  # Compare the same task across just an enable/disable switch.
  $d.Settings.Enabled=$true
  $identity=[Convert]::ToBase64String($hash.ComputeHash([Text.Encoding]::UTF8.GetBytes($d.XmlText)))
 } finally {$hash.Dispose()}
 @{name=$t.Name;exe=$exe;enabled=[bool]$t.Enabled;digest=$fingerprint;identity=$identity}
}
"""
SCAN=PS+r"""
$items=@(foreach($t in $folder.GetTasks(0)){try{Read-LanesCandidate $t}catch{continue}})
ConvertTo-Json -InputObject $items -Compress
"""
CHANGE=PS+r"""
$name=$env:LANES_TASK
if(!$name -or $name -match '[\\/]'){throw 'Invalid name'}
$t=$folder.GetTask($name)
$old=Read-LanesCandidate $t
$next=$env:LANES_NEW_STATE -eq 'on'
if(!$old -or $old.digest -cne $env:LANES_DIGEST -or $old.enabled -eq $next){throw 'Changed'}
$t.Enabled=$next
$after=Read-LanesCandidate ($folder.GetTask($name))
if(!$after -or $after.enabled -ne $next -or $after.exe -cne $old.exe){throw 'Not verified'}
$after | ConvertTo-Json -Compress
"""

def eligible(row):
    if not isinstance(row,dict) or type(row.get("enabled")) is not bool:
        return False
    if any(not isinstance(row.get(k),str) or not row[k] for k in ("name","exe","digest")):
        return False
    if any(c in row["name"] for c in "\\/") or not local_tools.missing_target(row):
        return False
    path=Path(row["exe"])
    root=Path(os.environ["LOCALAPPDATA"])/"Programs"
    try:
        return (path.is_relative_to(root) and path.parent!=root and path.suffix.lower()==".exe"
                and path.parent.resolve(strict=True)==path.parent and not path.is_symlink())
    except OSError:
        return False

def token(row):
    return quick.token(row["name"]+"\0"+row["exe"]+"\0"+row["digest"]+str(row["enabled"]))

def scan():
    saved=store.get("paused_orphan_tasks",{})
    return {token(row):row for row in system_tools.ps(SCAN,timeout=35)
            if eligible(row) and (row["enabled"] or saved.get(row["name"])==token(row)
                or row.get("identity") and saved.get(row["name"])=={"pending":row["identity"]})}

def manage(selected=None):
    with _lock:
        rows=scan()
        if selected is not None:
            row=rows.get(selected)
            if not row or not eligible(row):
                raise ValueError("The task changed. Check again before continuing.")
            next_state=not row["enabled"]
            if not next_state and row.get("identity"):
                saved=store.get("paused_orphan_tasks",{})
                saved[row["name"]]={"pending":row["identity"]}
                store.put("paused_orphan_tasks",saved)
            new=system_tools.ps(CHANGE,env={**os.environ,"LANES_TASK":row["name"],
                "LANES_NEW_STATE":"on" if next_state else "off","LANES_DIGEST":row["digest"]})
            if (not new or new.get("enabled") is not next_state or new.get("name")!=row["name"]
                or new.get("exe")!=row["exe"]):
                raise RuntimeError("Could not verify the task. Review Task Scheduler.")
            saved=store.get("paused_orphan_tasks",{})
            if next_state:
                saved.pop(row["name"],None)
            else:
                saved[row["name"]]=token(new)
            store.put("paused_orphan_tasks",saved)
            rows=scan()
        return [dict(token=k,name=r["name"],exe=r["exe"],enabled=r["enabled"]) for k,r in rows.items()]

# Export a verified copy of a previously disabled task before deletion. No XML import.
LOOKUP=PS+r"""
$name=$env:LANES_TASK
if(!$name -or $name -match '[\\/]'){throw 'Invalid task'}
$t=$folder.GetTask($name)
$row=Read-LanesCandidate $t
if(!$row -or $row.enabled -or $t.State -ne 1 -or $row.digest -cne $env:LANES_DIGEST){throw 'Task changed'}
"""
EXPORT=LOOKUP+r"""
@{xml=$t.Xml;name=$t.Name} | ConvertTo-Json -Compress
"""
REMOVE=LOOKUP+r"""
$folder.DeleteTask($name,0)
if(@($folder.GetTasks(1) | Where-Object {$_.Name -eq $name}).Count){throw 'Removal not verified'}
@{removed=$true} | ConvertTo-Json -Compress
"""

def remove_disabled(selected):
    import lanes,hashlib,base64,uuid
    with _lock:
        row=scan().get(selected)
        if not row or row["enabled"] or not eligible(row) or store.get("paused_orphan_tasks",{}).get(row["name"])!=selected:
            raise ValueError("Disable this eligible task in Lanes and scan it again first.")
        env={**os.environ,"LANES_TASK":row["name"],"LANES_DIGEST":row["digest"]}
        export=system_tools.ps(EXPORT,env=env)
        xml=export.get("xml")
        if not isinstance(xml,str) or not xml or export.get("name")!=row["name"]:
            raise RuntimeError("Cannot export task.")
        actual=base64.b64encode(hashlib.sha256(xml.encode("utf-8")).digest()).decode()
        if actual!=row["digest"]:
            raise RuntimeError("Backup did not match task definition.")
        directory=lanes.HOME/"task-backups"
        directory.mkdir(parents=True,exist_ok=True)
        if directory.resolve()!=lanes.HOME.resolve()/"task-backups":
            raise RuntimeError("Invalid backup folder.")
        target=directory/("Task-"+uuid.uuid4().hex+".xml")
        payload=xml.encode("utf-16")
        with target.open("xb") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        if target.read_bytes()!=payload or not eligible(row):
            raise RuntimeError("Task backup or eligibility check failed.")
        if system_tools.ps(REMOVE,env=env).get("removed") is not True:
            raise RuntimeError("Check the task in Windows and review the backup folder.")
        saved=store.get("paused_orphan_tasks",{})
        saved.pop(row["name"],None)
        store.put("paused_orphan_tasks",saved)
        return str(target)
