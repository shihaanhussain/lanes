"""Manage one opt-in playback include. Never edit config.txt or device registration."""
import os, threading, tempfile
from pathlib import Path
import lanes, store, mode_devices

LOCK=threading.RLock()
KEY="playback_include_v1"
NEUTRAL="# Lanes playback EQ inactive\n"

def target():
    import audio_dsp
    folder = audio_dsp.apo_config_dir() or Path(os.environ["ProgramFiles"])/"EqualizerAPO"/"config"
    return folder/"Lanes-playback.txt"


def effective(data, active):
    gains = data["profiles"].get(active)
    if gains is not None:
        return mode_devices.eq_text(gains, data.get("mix", {}).get(active, "stereo"))
    base = data.get("default")
    if base is None:
        return NEUTRAL
    from audio_dsp import build_playback_dsp
    return build_playback_dsp(base["gains"], base["mix"], base["spatial"])


def save_default(gains, mix, spatial):
    with LOCK:
        data = store.get(KEY, {"profiles": {}})
        data["default"] = dict(gains=gains, mix=mix, spatial=spatial)
        active = lanes.ON_MODE[0]
        update(data, active, prompt=True)
        return active if active in data["profiles"] else None


def update(data,active, *, prompt=False):
    path=target()
    if not path.with_name("config.txt").is_file():
        raise ValueError("Equalizer APO config.txt was not found in the default installation.")
    text=effective(data, active)
    existing=path.read_bytes() if path.exists() else None
    allowed=[item.encode("ascii") for item in data.get("owned",[])]
    if existing is not None and existing not in allowed:
        raise ValueError("Lanes-playback.txt was edited outside Lanes. Review it before continuing.")
    if existing!=text.encode("ascii"):
        # Save both accepted versions across a crash during the swap.
        old=store.get(KEY,{"profiles":{}})
        old["owned"]=[text]+([existing.decode("ascii")] if existing is not None else [])
        store.put(KEY,old)
        temp=None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
                temp=Path(f.name)
                f.write(text.encode("ascii"))
            if existing is None:
                os.rename(temp,path)  # Windows refuses to replace an existing file.
            elif path.read_bytes()==existing:
                os.replace(temp,path)
            else:
                raise ValueError("Playback EQ changed while saving.")
            if path.read_bytes()!=text.encode("ascii"):
                raise ValueError("Playback EQ write could not be verified.")
        except PermissionError:
            if not prompt or active in data["profiles"]:
                raise  # an automatic mode switch must not raise a Windows prompt
            import audio_dsp
            audio_dsp._admin_write(path, existing, text.encode("ascii"))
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
                if action=="save":
                    # An inactive profile can match the current bytes, so check
                    # whether future automatic writes can run without UAC.
                    with tempfile.NamedTemporaryFile(dir=path.parent):
                        pass
                update(data,lanes.ON_MODE[0],prompt=action=="remove")
            except PermissionError as exc:
                raise ValueError("Automatic mode EQ needs a writable Equalizer APO folder without administrator prompts. Use Export or default playback EQ instead.") from exc
            except OSError as exc:
                raise ValueError("Cannot write the Equalizer APO config folder. Use Export instead.") from exc
        current=data["profiles"].get(lanes.ON_MODE[0])
        expected=effective(data, lanes.ON_MODE[0])
        return dict(mix=data.get("mix",{}).get(mode,"stereo"),saved=data["profiles"].get(mode),matches=bool(data.get("owned")) and path.is_file()
                    and path.read_bytes()==expected.encode("ascii"),active=current is not None)
