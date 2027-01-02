"""Per-mode routing and output volume. No capture stream or microphone samples are saved."""
import threading, time
from contextlib import contextmanager
import store
from pathlib import Path
import sys
if not getattr(sys,"frozen",False):
    vendor=Path(__file__).resolve().parent/"audio_vendor"
    if vendor.is_dir():
        sys.path.append(str(vendor))

_LOCK = threading.RLock()
MUTE_UNSPECIFIED = object()  # Legacy callers omit this field. Explicit None clears it.

@contextmanager
def audio():
    import comtypes
    comtypes.CoInitialize()
    try:
        from pycaw.utils import AudioUtilities
        yield AudioUtilities
    finally:
        comtypes.CoUninitialize()


def devices(A):
    out = []
    for kind in (0, 1):
        for d in A.GetAllDevices(data_flow=kind, device_state=1):
            out.append(dict(id=d.id, name=d.FriendlyName or "Audio device", kind=kind))
    return out


def default(A, kind, role):
    return A.GetDeviceEnumerator().GetDefaultAudioEndpoint(kind, role).GetId()


def output_levels():
    """Read only the default multimedia output. Resolve it again on each poll."""
    with audio() as A:
        import comtypes
        from pycaw.pycaw import IAudioEndpointVolume
        endpoint = A.GetDeviceEnumerator().GetDefaultAudioEndpoint(0, 1)
        interface = endpoint.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None)
        volume = interface.QueryInterface(IAudioEndpointVolume)
        return round(volume.GetMasterVolumeLevelScalar() * 100), bool(volume.GetMute())


def status():
    from _ctypes import COMError
    with audio() as A:
        ds = devices(A)
        result = {"undo": bool(store.get("audio_manual")), "devices": ds, "profiles":store.get("sound_profiles",{}), "pending":bool(store.get("sound_restore"))}
        for kind, key in enumerate(("output","input")):
            try:
                result[key] = default(A,kind,1)
            except (OSError,COMError):
                result[key] = None
        try:
            if result.get("output"):
                result["volume"] = round(A.GetSpeakers().volume_percent)
                result["mute"]=bool(A.GetSpeakers().EndpointVolume.GetMute())
        except (OSError,COMError,AttributeError):  # unplugged a moment ago
            result["output"] = None
        try:
            if result.get("input"):
                d=A.CreateDevice(A.GetMicrophone())
                result["mic_mute"]=bool(d.EndpointVolume.GetMute())
                result["gain"]=round(d.volume_percent)
        except (OSError,COMError,AttributeError):
            result["input"] = None
        return result


def peak():
    from pycaw.pycaw import IAudioMeterInformation
    import comtypes
    with audio() as A:
        mic = A.GetMicrophone()
        meter = mic.Activate(IAudioMeterInformation._iid_,comtypes.CLSCTX_ALL,None).QueryInterface(IAudioMeterInformation)
        value = 0
        for _ in range(60):
            value = max(value,meter.GetPeakValue())
            time.sleep(.05)
        return round(value*100,1)


def save(mode, output, mic, volume, gain=None, calls=False, ceiling=None, mic_mute=MUTE_UNSPECIFIED):
    import lanes
    if type(mode) is not str or len(mode) > 4096 or mode not in lanes.profiles():
        raise ValueError("Unknown mode")
    if any(key is not None and (type(key) is not str or len(key) > 4096) for key in (output, mic)):
        raise ValueError("The selected audio device disconnected.")
    for level in (volume,gain,ceiling):
        if level is not None and (type(level) is not int or not 0 <= level <= 100):
            raise ValueError("Choose a level between 0 and 100.")
    if type(calls) is not bool or (calls and not (output or mic)):
        raise ValueError("Choose a playback device or microphone for calls.")
    if gain is not None and not mic:
        raise ValueError("Choose a specific microphone before saving its gain.")
    if mic_mute is not MUTE_UNSPECIFIED and mic_mute is not None and (type(mic_mute) is not bool or not mic):
        raise ValueError("Choose a specific microphone and a mute setting.")
    with _LOCK, audio() as A:
        available = {(d["kind"],d["id"]) for d in devices(A)}
        for kind, key in enumerate((output, mic)):
            if key and (kind,key) not in available:
                raise ValueError("The selected audio device disconnected.")
        profiles = store.get("sound_profiles",{})
        if mic_mute is MUTE_UNSPECIFIED:
            previous = profiles.get(mode, {})
            prior = previous.get("mic_mute")
            mic_mute = prior if mic and previous.get("input") == mic and type(prior) is bool else None
        if output or mic or volume is not None or ceiling is not None:
            profile = dict(output=output,input=mic,volume=volume,gain=gain,calls=calls,ceiling=ceiling)
            if mic_mute is not None:
                profile["mic_mute"] = mic_mute
            profiles[mode] = profile
        else:
            profiles.pop(mode,None)
        store.put("sound_profiles",profiles)


def read(A, key):
    if key.startswith("session:"):
        control=session_volume(A,key)
        return round(control.GetMasterVolume()*100) if control is not None else None
    if key.startswith("mute:"):
        return bool(A.CreateDevice(A.GetDeviceEnumerator().GetDevice(key[5:])).EndpointVolume.GetMute())
    if key.startswith("volume:"):
        endpoint = A.GetDeviceEnumerator().GetDevice(key[7:])
        return round(A.CreateDevice(endpoint).volume_percent)
    return default(A,*map(int,key.split(":")))


def write(A, key, value):
    if key.startswith("session:"):
        control=session_volume(A,key)
        if control is None:
            return
        control.SetMasterVolume(value/100,None)
    elif key.startswith("mute:"):
        A.CreateDevice(A.GetDeviceEnumerator().GetDevice(key[5:])).EndpointVolume.SetMute(int(value),None)
    elif key.startswith("volume:"):
        A.CreateDevice(A.GetDeviceEnumerator().GetDevice(key[7:])).volume_percent = value
    else:
        from pycaw.constants import ERole
        try:
            A.SetDefaultDevice(value,roles=[ERole(int(key.split(":")[1]))])
        except (OSError,TypeError):
            if read(A,key) != value:
                raise
    if read(A,key) != value:
        raise RuntimeError("Windows could not confirm the audio change.")


def _restore_routes(A, rows, protected=()):
    # Windows can link roles. Snapshot eligibility before the first write,
    # including already restored siblings that a retry could move again.
    eligible = []
    manual = []
    for key, before, target in rows:
        try:
            current = read(A, key)
        except Exception:
            return rows
        if current in protected and current not in (before, target):
            # A linked restore changed the retry guard, then Windows fell
            # back to the muted microphone. Wait for the route to recover.
            return rows
        if current not in (before, target) or before == target:
            # A linked write on another role can erase this manual choice.
            # Repair only a value written by this pass, after ordinary roles.
            manual.append([key, current, current])
        else:
            eligible.append([key, before, target])

    written = set()
    for key, before, target in [*reversed(eligible), *manual]:
        try:
            current = read(A, key)
            if current != before and (current == target or current in written):
                written.add(before)
                write(A, key, before)
        except Exception:
            # A lost reply can still mean a successful change. Verify below.
            pass

    retry = []
    failed = False
    for key, before, target in eligible + manual:
        try:
            current = read(A, key)
            if current != before:
                failed = True
            # Only adopt a value we wrote as a new retry guard. Never claim
            # an independent user adjustment as a change made by Lanes.
            if current != before and current in written:
                target = current
        except Exception:
            failed = True
        retry.append([key, before, target])
    return retry if failed else []


def restore(A, slot="sound_restore"):
    changes = store.get(slot,[])
    pending = []
    unmutes = []
    routes = {"0:": [], "1:": []}
    for key, before, target in reversed(changes):
        if key[:2] in routes:
            routes[key[:2]].insert(0, [key, before, target])
        elif key.startswith("mute:") and before is False and target is True:
            # Old manual journals sometimes put mute after the input defaults.
            unmutes.append([key, before, target])
        else:
            try:
                if read(A,key) == target:
                    write(A,key,before)
            except Exception:
                pending.insert(0,[key,before,target])

    pending.extend(_restore_routes(A, routes["0:"]))
    inputs = _restore_routes(A, routes["1:"], {key[5:] for key, _, _ in unmutes})
    for key, before, target in unmutes:
        try:
            if read(A,key) == target:
                # The retry guard may now be a linked role's old endpoint.
                # Keep the microphone muted until all inputs are verified.
                if inputs or any(old != key[5:] and read(A, role) == key[5:]
                                 for role, old, _ in routes["1:"]):
                    inputs = inputs or routes["1:"]
                    pending.insert(0,[key,before,target])
                    continue
                write(A,key,before)
        except Exception:
            # Keep the route evidence while the microphone is disconnected.
            inputs = inputs or routes["1:"]
            pending.insert(0,[key,before,target])
    pending.extend(inputs)
    store.put(slot,pending)
    if pending:
        raise RuntimeError("Reconnect the previous audio device and retry restoring audio.")


_seen=set()
_tracking=None

def sync_sessions():
    import lanes
    with _LOCK:
        if _tracking and _tracking==lanes.ON_MODE[0]:
            with audio() as A:
                mix(A,_tracking,_seen)

def switch(old,new):
    global _tracking
    import lanes
    with _LOCK:
        if lanes.ON_MODE[0] != new:
            return
        _tracking=None
        _seen.clear()
        cfg = store.get("sound_profiles",{}).get(new)
        if cfg and cfg.get("review_devices220"):
            cfg = dict(cfg)
            for field in ("input", "output"):
                if field in cfg["review_devices220"]:
                    cfg[field] = None
                    if field == "input":
                        cfg.pop("gain", None)
                        cfg.pop("mic_mute", None)
        app_levels=store.get("app_levels",{}).get(new)
        if not cfg and not app_levels and not store.get("sound_restore"):
            return
        with audio() as A:
            restore(A)
            if cfg:
                apply(A,cfg,"sound_restore")
            if app_levels or (cfg and cfg.get("ceiling") is not None):
                try:
                    mix(A,new,_seen)
                    _tracking=new
                except Exception:
                    restore(A)
                    raise


def manual(cfg):
    with _LOCK, audio() as A:
        if cfg.get("undo"):
            return restore(A,"audio_manual")
        for key in ("volume","gain"):
            v=cfg.get(key)
            if v is not None and (type(v) is not int or not 0<=v<=100):
                raise ValueError("Select a volume from 0 to 100.")
        apply(A,{"input":"","output":"","volume":None,**cfg},"audio_manual")


def apply(A,cfg,slot):
    available = {(d["kind"],d["id"]) for d in devices(A)}
    targets = []
    for kind, device in enumerate((cfg["output"], cfg["input"])):
        if device:
            if (kind,device) not in available:
                raise ValueError("Audio device unavailable")
            targets.extend((f"{kind}:{r}",device) for r in ((0,1,2) if cfg.get("calls") else (0,1)))
    if cfg["volume"] is not None:
        targets.append(("volume:"+(cfg["output"] or default(A,0,1)),cfg["volume"]))
    if cfg.get("gain") is not None:
        targets.insert(0,("volume:"+(cfg.get("input") or default(A,1,1)),cfg["gain"]))
    mic_target = None
    for field,kind in (("mute",0),("mic_mute",1)):
        if type(cfg.get(field)) is bool:
            if slot == "sound_restore" and field == "mic_mute" and not cfg["input"]:
                raise ValueError("Choose a specific microphone and a mute setting.")
            device=cfg.get("input" if kind else "output") or default(A,kind,1)
            target = ("mute:"+device,cfg[field])
            if field == "mic_mute":
                mic_target = target
            if field == "mic_mute" and cfg[field]:
                # Mute before making the microphone the default for any role.
                targets.insert(0,target)
            else:
                targets.append(target)
    # Read every role before changing any. Windows may link console and multimedia.
    original = [(key,read(A,key),value) for key,value in targets]
    groups = {}
    routes = {}
    for key, before, value in original:
        if key.startswith(("0:", "1:")):
            routes[key] = value
            group = key[:2]
        else:
            group = key
        groups.setdefault(group, []).append([key, before, value])

    def check_routes():
        if any(read(A,key) != target for key, target in routes.items()):
            raise RuntimeError("Audio device changed. Refresh audio and try again.")

    log = []
    try:
        for changes in groups.values():
            # Keep already selected siblings as guards when another default
            # changes. Undo can link them even if apply left them untouched.
            if all(before == value for _, before, value in changes):
                continue
            # A single Windows call can change multiple defaults and then
            # lose its reply. Journal each direction before its first call.
            if any(read(A,key) != before for key, before, _ in changes):
                raise RuntimeError("Audio settings changed. Refresh audio and try again.")
            staged = log + changes
            store.put(slot, staged)
            log = staged
            for key, before, value in changes:
                current = read(A,key)
                if current == value:
                    continue  # Windows already linked this role.
                if current != before:
                    raise RuntimeError("Audio settings changed. Refresh audio and try again.")
                if key.startswith("mute:") and value is False:
                    check_routes()
                if key.startswith("1:") and cfg.get("mic_mute") is True and not read(A,"mute:"+value):
                    raise RuntimeError("Microphone mute changed. Refresh audio and try again.")
                write(A,key,value)
        check_routes()
        if mic_target and read(A, mic_target[0]) != mic_target[1]:
            raise RuntimeError("Microphone mute changed. Refresh audio and try again.")
    except Exception:
        if log:
            restore(A,slot)
        raise


def sessions(A):
    """Enumerate user audio sessions on the selected Windows output only."""
    from hashlib import sha256
    import lanes, psutil
    for s in A.GetAllSessions():
        try:
            p=s.Process
            if p is None:
                continue
            name=p.name().lower()
            if name.startswith(lanes.ANTICHEAT) or name in {"system","audiodg.exe","svchost.exe"}:
                continue
            key=sha256(s.InstanceIdentifier.encode("utf8")).hexdigest()
            yield key,name,s.SimpleAudioVolume
        except (psutil.Error, OSError, AttributeError):
            continue


def session_levels():
    with _LOCK, audio() as A:
        current={}
        from _ctypes import COMError
        for _,name,v in sessions(A):
            try:
                current[name]=round(v.GetMasterVolume()*100)
            except (OSError,COMError):  # that app closed a moment ago
                continue
        return {"current":current,"saved":store.get("app_levels",{})}


def save_level(mode,name,level):
    import lanes
    if mode not in lanes.profiles():
        raise ValueError("Unknown mode.")
    with _LOCK:
        profiles=store.get("app_levels",{})
        d=profiles.setdefault(mode,{})
        if level is None:
            d.pop(name,None)
        elif type(level) is int and 0<=level<=100 and name in session_levels()["current"]:
            d[name]=level
        else:
            raise ValueError("Choose a running audio app and a volume from 0 to 100.")
        store.put("app_levels",profiles)


def session_volume(A,key):
    target=key.split(":",1)[1]
    return next((v for token,_,v in sessions(A) if token==target),None)


def mix(A,mode,seen=None):
    levels=store.get("app_levels",{}).get(mode,{})
    ceiling=store.get("sound_profiles",{}).get(mode,{}).get("ceiling")
    if type(ceiling) is not int or not 0<=ceiling<=100:
        ceiling=None
    if not levels and ceiling is None:
        return
    from _ctypes import COMError
    log=store.get("sound_restore",[])
    for token,name,control in sessions(A):
        explicit=name in levels
        value=levels[name] if explicit else ceiling
        if type(value) is not int or not 0<=value<=100:
            continue
        if seen is not None and token in seen:
            continue
        try:
            before=round(control.GetMasterVolume()*100)
        except (OSError,COMError):  # it closed: the others still get their level
            continue
        if seen is not None:
            seen.add(token)
        if value==before or (not explicit and before<value):
            continue
        log.append(["session:"+token,before,value])
        store.put("sound_restore",log)
        control.SetMasterVolume(value/100,None)
        if round(control.GetMasterVolume()*100)!=value:
            raise RuntimeError("App volume not confirmed.")

def quick_sessions(key=None,before=None,target=None):
    """Change one identified session only. Volume rules remain untouched."""
    with _LOCK,audio() as A:
        result=[]
        found=False
        for token,name,v in sessions(A):
            try:
                level=round(v.GetMasterVolume()*100)
                mute=bool(v.GetMute())
            except (OSError,AttributeError):
                continue
            if token==key:
                if type(before)!=int or before!=level or type(target)!=int or not 0<=target<=100:
                    raise ValueError("Volume changed. Refresh the mixer.")
                v.SetMasterVolume(target/100,None)
                level=round(v.GetMasterVolume()*100)
                if level!=target:
                    raise RuntimeError("Volume change could not be confirmed.")
                found=True
            result.append(dict(key=token,name=name,volume=level,muted=mute))
        if key is not None and not found:
            raise ValueError("Session closed. Refresh the mixer.")
        return sorted(result,key=lambda r:r["name"])
