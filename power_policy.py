"""Mode-scoped Windows power policy. Journal original values before applying changes."""
import ctypes, os, subprocess, threading, uuid
import battery, store, tweaks, pc_platform

_CPU="54533251-82be-4824-96c1-47b60b740d00"
_FIELDS={
    "cpu":(_CPU,"bc5038f7-23e0-4960-96da-33abaf5935ec"),
    "cooling":(_CPU,"94d3a615-a899-4ac5-ae2b-e4d8f634367f"),
    "boost":(_CPU,"be337238-0d82-4146-a960-4f3749d470c7"),
    "epp":(_CPU,"36687f9e-e3a5-4dbf-b1dc-15eb381c6863"),
    "minimum":(_CPU,"893dee8e-2bef-41e0-89c6-b55d0929964c"),
    "screen":("7516b95f-f776-4464-8c53-06167f40cc99","3c0bc021-c8a8-4e07-a973-6b14cbcb2b7e"),
    "sleep":("238c9fa8-0aad-41ed-83f4-97be242c8f20","29f6c1db-86da-48c5-9fdb-f2b67b1f44da")}
_KEYS={source+"_"+name for source in ("ac","dc") for name in ("cpu","screen","sleep","cooling","boost","epp")}
_lock=threading.RLock()
_VANTAGE="E046963F.LenovoCompanion_k1h2ywk1493x8!App"

def guid(s):
    return ctypes.create_string_buffer(uuid.UUID(s).bytes_le)

def read(plan,key):
    source,field=key.split("_")
    subgroup,setting=_FIELDS[field]
    out=ctypes.c_uint32()
    api=ctypes.windll.powrprof
    get=api.PowerReadACValueIndex if source=="ac" else api.PowerReadDCValueIndex
    rc=get(None,guid(plan),guid(subgroup),guid(setting),ctypes.byref(out))
    return None if rc else out.value

def write(plan,key,value):
    if key not in _KEYS or type(value)!=int or not 0<=value<2**32:
        return False
    source,field=key.split("_")
    subgroup,setting=_FIELDS[field]
    api=ctypes.windll.powrprof
    put=api.PowerWriteACValueIndex if source=="ac" else api.PowerWriteDCValueIndex
    return not put(None,guid(plan),guid(subgroup),guid(setting),ctypes.c_uint32(value)) and read(plan,key)==value

def checked(settings):
    if not isinstance(settings,dict) or settings.keys()-_KEYS:
        raise ValueError("Unknown power setting.")
    for key,value in settings.items():
        field=key.split("_")[1]
        low,high={"cpu":(20,100),"cooling":(0,1),"boost":(0,6),"epp":(0,100)}.get(field,(0,1440))
        if type(value)!=int or not low<=value<=high:
            raise ValueError(f"Choose an integer between {low} and {high} for {field}.")
    for source in ("ac","dc"):
        screen=settings.get(source+"_screen")
        sleep=settings.get(source+"_sleep")
        if screen and sleep and screen>sleep:
            raise ValueError("Set the screen timeout no later than sleep.")
    return settings

def save(mode,settings):
    import lanes
    checked(settings)
    with _lock:
        profiles=lanes.profiles()
        if mode not in profiles or mode=="Baseline":
            raise ValueError("Choose an existing mode other than Baseline.")
        if settings:
            profiles[mode]["power_policy"]=settings
        else:
            profiles[mode].pop("power_policy",None)
        lanes.save(lanes.PROFILES,profiles)

def portable_battery():
    b=battery.live()
    if b and pc_platform.chassis()[1] is not False:
        return b

def snapshot():
    import lanes
    plan,name=tweaks.power_get()
    current={}
    bat=portable_battery()
    if plan:
        for key in sorted(_KEYS):
            if key.startswith("dc") and not bat:
                continue
            current[key]=read(plan,key)
    return dict(name=name,current=current,battery=bat,
                saved={k:p["power_policy"] for k,p in lanes.profiles().items() if p.get("power_policy")},
                report=store.get("last_power_result",""),alert=store.get("charge_alert",0),auto=store.get("unplug_saver",False))

def refresh(plan):
    current=tweaks.power_get()[0]
    return bool(current) and (current!=plan or tweaks.power_set(plan))

def restore(record):
    with _lock:
        plan=record.get("plan")
        try:
            uuid.UUID(str(plan))
        except (ValueError,TypeError):
            return False
        ok=True
        changed=record.get("refresh",False)
        for key,pair in list(record.get("changes",{}).items()):
            if key not in _KEYS or not isinstance(pair,list) or len(pair)!=2:
                ok=False
                continue
            old,target=pair
            try:
                current=read(plan,key)
                if current is None:
                    ok=False
                elif current==target:
                    changed=True
                    if not write(plan,key,old):
                        ok=False
                        continue
                if current is not None:
                    del record["changes"][key]
            except (OSError,ValueError,TypeError):
                ok=False
        if changed:
            record["refresh"]=True
            if not refresh(plan):
                return False
            record.pop("refresh")
        return ok

def apply(settings,rec,keep):
    with _lock:
        values=checked(settings)
        plan,name=tweaks.power_get()
        if not plan:
            raise ValueError("Windows did not report the active power plan.")
        changes={}
        bat=portable_battery()
        for key,v in values.items():
            if key.startswith("dc") and not bat:
                continue
            old=read(plan,key)
            target=v*60 if key.endswith(("_screen","_sleep")) else v
            if key.endswith("_cooling") and old not in (0,1) or key.endswith("_boost") and old not in range(7) or key.endswith("_epp") and old not in range(101):
                raise ValueError("This plan does not expose a supported processor policy.")
            if old is None:
                raise ValueError("This plan does not expose all requested settings.")
            if key.endswith("_cpu"):
                minimum=read(plan,key[:3]+"minimum")
                if minimum is None or minimum>target:
                    raise ValueError("The CPU maximum would fall below the plan minimum.")
            if old!=target:
                changes[key]=[old,target]
        if not changes:
            return "No changes needed on the current plan."
        entry=dict(plan=plan,changes={})
        rec["power_policy"]=entry
        try:
            for key,(old,target) in changes.items():
                if tweaks.power_get()[0]!=plan or read(plan,key)!=old:
                    raise RuntimeError("Power plan changed while applying the mode.")
                entry["changes"][key]=[old,target]
                keep()
                if not write(plan,key,target):
                    raise RuntimeError("Windows could not verify a power setting.")
            if tweaks.power_get()[0]!=plan or not tweaks.power_set(plan) or any(read(plan,k)!=v[1] for k,v in changes.items()):
                raise RuntimeError("Power plan activation could not be confirmed.")
        except Exception:
            if restore(entry):
                rec.pop("power_policy",None)
                keep()
            raise
        return f"Verified {len(changes)} temporary settings on {name}."

def mode_apply(settings,rec,keep):
    try:
        result=apply(settings,rec,keep)
    except Exception as exc:
        result="Settings skipped. "+str(exc)[:140]
        if rec.get("power_policy"):
            result+=" Recovery pending. Check Windows power settings."
    try:
        store.put("last_power_result",result)
    except Exception:
        pass

def mode_restore(record):
    try:
        ok=restore(record)
    except Exception:
        ok=False
    try:
        store.put("last_power_result","Mode ended. Restored unchanged settings." if ok else "Some settings could not be restored. Check Windows power settings.")
    except Exception:
        pass
    return ok

def set_alert(level):
    if type(level) is not int or level not in (0,60,70,75,80,85,90,95,100):
        raise ValueError("Choose a listed charge reminder.")
    store.put("charge_alert",level)
    return level

class Reminder:
    def __init__(self):
        self.sent=0
    def check(self,level,status,muted):
        if not level or not status or not status.get("plugged") or status["pct"]<level-3:
            self.sent=0
        elif status["pct"]>=level and self.sent!=level and not muted:
            self.sent=level
            return f"Battery at {status['pct']}%. Unplug if you want to stop charging."

def battery_details():
    import system_tools
    rows=system_tools.ps(r"""
$b=@(Get-CimInstance -Namespace root/wmi -ClassName BatteryStatus | Where-Object Active |
 Select-Object Charging,Discharging,PowerOnline,ChargeRate,DischargeRate,Voltage,RemainingCapacity)
ConvertTo-Json -InputObject $b -Compress
""",timeout=10)
    def scaled(v,limit):
        return round(v/1000,2) if type(v)==int and 0<v<limit else None
    out=[]
    for b in rows:
        state="Charging" if b["Charging"] else "Discharging" if b["Discharging"] and not b["PowerOnline"] else "Plugged in, idle" if b["PowerOnline"] else "Idle"
        rate=b["ChargeRate"] if b["Charging"] else b["DischargeRate"] if b["Discharging"] else None
        out.append(dict(state=state,watts=scaled(rate,1000000),volts=scaled(b["Voltage"],100000),
                        remaining=scaled(b["RemainingCapacity"],2000000)))
    return out

def vantage(launch=False):
    import system_tools
    present=system_tools.ps(r"""[bool](Get-StartApps | Where-Object AppID -eq 'E046963F.LenovoCompanion_k1h2ywk1493x8!App') | ConvertTo-Json""")
    if launch and present:
        subprocess.Popen([str(system_tools.SYSTEM.parent/"explorer.exe"),"shell:AppsFolder\\"+_VANTAGE])
    return bool(present)

class PlugSwitch:
    """React only to transitions. A manual action releases ownership immediately."""
    def __init__(self):
        self.plugged=None
        self.owned=False

    def observe(self,enabled,plugged,running,current):
        previous=self.plugged
        self.plugged=plugged
        if self.owned and current!="Battery Saver":
            self.owned=False
        if self.owned and (not enabled or plugged is True):
            self.owned=False
            return "stop"
        if enabled and previous is True and plugged is False and running and not current:
            self.owned=True
            return "start"
        return None
