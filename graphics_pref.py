"""Per-user Windows graphics preferences. Never start the selected program."""
import os, re, winreg, threading
from pathlib import Path
import store

KEY=r"Software\Microsoft\DirectX\UserGpuPreferences"
_lock=threading.Lock()

def read(path):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,KEY) as k:
            raw,t=winreg.QueryValueEx(k,path)
            if t!=winreg.REG_SZ:
                raise ValueError("Unknown graphics profile format. Open Windows graphics settings.")
            return raw
    except FileNotFoundError:
        return None

def write(path,value):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,KEY) as k:
        if value is None:
            winreg.DeleteValue(k,path)
        else:
            winreg.SetValueEx(k,path,0,winreg.REG_SZ,value)
    if read(path)!=value:
        raise RuntimeError("Windows did not confirm this preference.")

def change(raw,number):
    if type(number) is not int or number not in (0,1,2):
        raise ValueError("Choose a GPU preference.")
    keep=[s for s in (raw or "").split(";") if s and s.strip().partition("=")[0].strip().lower()!="gpupreference"]
    if number:
        keep.append(f"GpuPreference={number}")
    return ";".join(keep)+";" if keep else None

def preference(path,number=None,undo=False):
    import lanes
    if not isinstance(path,str) or not re.match(r'^[A-Za-z]:[\\/]',path):
        raise ValueError("Choose a local desktop program.")
    p=Path(path).resolve(strict=True)
    if (p.suffix.lower()!=".exe" or not p.is_file() or len(p.drive)!=2 or
        p.is_relative_to(Path(os.environ["SystemRoot"])) or p.name.lower().startswith(lanes.ANTICHEAT)):
        raise ValueError("Choose an unprotected desktop program.")
    path=str(p)
    with _lock:
        current=read(path)
        saved=store.get("graphics_undo",{})
        key=path.casefold()
        record=saved.get(key)
        if undo:
            if not record or record[1]!=current:
                raise ValueError("Preference changed. Refresh before editing.")
            write(path,record[0])
            del saved[key]
            store.put("graphics_undo",saved)
        elif number is not None:
            updated=change(current,number)
            if updated!=current:
                saved[key]=[current,updated]
                store.put("graphics_undo",saved)
                write(path,updated)
        now=read(path)
        pref=re.search(r"(?:^|;)\s*GpuPreference\s*=\s*([012])\s*(?:;|$)",now or "",re.I)
        return dict(path=path,name=p.name,rule=store.get("game_rules",{}).get(key,""),choice=int(pref[1]) if pref else 0,
                    undo=bool(key in saved and saved[key][1]==now))

# Stored separately from Windows preferences, so removing a rule leaves the GPU choice alone.
PRESETS=("gaming","capture","light")

def rule(path,mode):
    selected=preference(path)
    if mode not in PRESETS and mode!="":
        raise ValueError("Choose one of the listed game profiles.")
    with _lock:
        rules=store.get("game_rules",{})
        key=selected["path"].casefold()
        if mode:
            rules[key]=mode
        else:
            rules.pop(key,None)
        store.put("game_rules",rules)
    return mode

def match(names, front=None, previous=None):
    import psutil,lanes
    rules=store.get("game_rules",{})
    if not isinstance(rules,dict):
        return None
    fallback = None
    for path,mode in sorted(rules.items()):
        if mode not in PRESETS or not isinstance(path,str):
            continue
        name=Path(path).name.lower()
        if name.startswith(lanes.ANTICHEAT):
            continue
        for pid in names.get(name,()):
            try:
                if psutil.Process(pid).exe().casefold()==path:
                    if pid == front:
                        return (path, mode)
                    if fallback is None or name == previous:
                        fallback = (path, mode)
            except (psutil.Error,OSError):
                pass
    return fallback

def tune(profile,mode):
    # Only reduce the user's existing Gaming actions. No game file edits or input hooks.
    out=dict(profile)
    if mode in ("capture","light"):
        out.update(pause=[],calm_cpu=False,free_ram=False,purge_standby=False,limit_net=False,
                   pause_updates=False)
    if mode=="light":
        out.update(power=False,dnd=False,pause_heavy_jobs=False,reserve_gb=0,boost=[])
    return out
