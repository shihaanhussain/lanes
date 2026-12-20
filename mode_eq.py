"""Manage one opt-in playback include. Never edit config.txt or device registration."""
import os, threading, tempfile
from pathlib import Path
import lanes, store, mode_devices

LOCK=threading.RLock()
KEY="playback_include_v1"
NEUTRAL="# Lanes playback EQ inactive\n"

def target():
    return Path(os.environ["ProgramFiles"])/"EqualizerAPO"/"config"/"Lanes-playback.txt"

def update(data,active):
    path=target()
    if not path.with_name("config.txt").is_file():
        raise ValueError("Equalizer APO config.txt was not found in the default installation.")
    gains=data["profiles"].get(active)
    text=NEUTRAL if gains is None else mode_devices.eq_text(gains,data.get("mix",{}).get(active,"stereo"))
    existing=path.read_bytes() if path.exists() else None
    allowed=[item.encode("ascii") for item in data.get("owned",[])]
    if existing is not None and existing not in allowed:
        raise ValueError("Lanes-playback.txt was edited outside Lanes. Review it before continuing.")
    if existing!=text.encode("ascii"):
        temp=None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
                temp=Path(f.name)
                f.write(text.encode("ascii"))
            # Save both accepted versions across a crash during the swap.
            old=store.get(KEY,{"profiles":{}})
            old["owned"]=[text]+([existing.decode("ascii")] if existing is not None else [])
            store.put(KEY,old)
            if existing is None:
                os.rename(temp,path)  # Windows refuses to replace an existing file.
            elif path.read_bytes()==existing:
                os.replace(temp,path)
            else:
                raise ValueError("Playback EQ changed while saving.")
            if path.read_bytes()!=text.encode("ascii"):
                raise ValueError("Playback EQ write could not be verified.")
        finally:
            if temp:
                temp.unlink(missing_ok=True)
    data["owned"]=[text]
    store.put(KEY,data)

def switch(old,new):
    with LOCK:
        if lanes.ON_MODE[0]!=new:
            return
        data=store.get(KEY,None)
        if data and data["profiles"]:
            update(data,new)

def configure(mode,action,gains=None,mix="stereo"):
    if mode not in lanes.profiles() or action not in ("read","save","remove"):
        raise ValueError("Choose an existing mode and playback action.")
    with LOCK:
        data=store.get(KEY,{"profiles":{}})
        if action=="save":
            mode_devices.eq_text(gains,mix)
            data.setdefault("mix",{})[mode]=mix
            data["profiles"][mode]=gains
        elif action=="remove" and mode in data["profiles"]:
            del data["profiles"][mode]
            data.get("mix",{}).pop(mode,None)
        else:
            action="read"
        path=target()
        if not path.with_name("config.txt").is_file():
            raise ValueError("Default Equalizer APO installation not found. Use Export for a manual setup.")
        if action!="read":
            try:
                update(data,lanes.ON_MODE[0])
            except OSError as exc:
                raise ValueError("Cannot write the Equalizer APO config folder. Use Export instead.") from exc
        current=data["profiles"].get(lanes.ON_MODE[0])
        expected=NEUTRAL if current is None else mode_devices.eq_text(current,data.get("mix",{}).get(lanes.ON_MODE[0],"stereo"))
        return dict(mix=data.get("mix",{}).get(mode,"stereo"),saved=data["profiles"].get(mode),matches=bool(data.get("owned")) and path.is_file()
                    and path.read_bytes()==expected.encode("ascii"),active=current is not None)
