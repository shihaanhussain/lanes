"""Bounded, opt-in Classic Bluetooth audio reconnection and hardware tone controls."""
import math,threading,time
from contextlib import suppress
from dataclasses import dataclass, field
import store,sound_modes,quick
from _ctypes import COMError

def classic_adapter(identifier):
    # PnP bus on the audio adapter, never a friendly-name match.
    bus=identifier.split("#",1)[0].lower().rsplit("\\",1)[-1]
    return "#" in identifier and bus in ("bthenum","bthhfenum","btha2dp","bthhf")

def endpoints(A):
    import win_audio
    for d in A.GetAllDevices(data_flow=0,device_state=9):
        try:
            adapter=win_audio.adapter_id(d._dev)
            if classic_adapter(adapter):
                yield dict(key=quick.token(d.id+"|"+adapter),name=d.FriendlyName or "Bluetooth audio",
                           connected=d._dev.GetState()==1),adapter
        except (COMError,ValueError,OSError):
            continue

def lookup(key):
    with sound_modes.audio() as A:
        return next(((row,adapter) for row,adapter in endpoints(A) if row["key"]==key),None)

def connect(key,stop=None):
    import win_audio
    with sound_modes.audio() as A:
        hit=next(((row,a) for row,a in endpoints(A) if row["key"]==key),None)
        if not hit:
            raise ValueError("This Bluetooth audio endpoint is no longer available.")
        row,adapter=hit
        if row["connected"]:
            return True
        try:
            with _lock:
                if stop is not None and stop.is_set():
                    return False
                win_audio.request_reconnect(A.GetDeviceEnumerator().GetDevice(adapter))
        except (OSError,COMError) as e:
            raise RuntimeError("This driver declined the request. Use Windows Bluetooth settings.") from e
    for _ in range(6):
        if stop is None:
            time.sleep(1)
        elif stop.wait(1):
            return False
        current=lookup(key)
        if current and current[0]["connected"]:
            return True
    return False

@dataclass
class Reconnect:
    name: str
    stop: threading.Event = field(default_factory=threading.Event)


_lock=threading.RLock()
_watch={}
_starting={}
_reconnect_errors=(OSError,COMError,ValueError,RuntimeError)


def cancel_all():
    with _lock:
        for session in _watch.values():
            session.stop.set()
        _watch.clear()
        _starting.clear()


def radio_off():
    return quick.run(quick.radios()).get("bluetooth") in ("off","disabled")


def watch(key,session):
    # Count a missing endpoint as a failed check. Only the original endpoint may reconnect.
    failed=0
    stop=session.stop
    try:
        while not stop.is_set():
            try:
                if radio_off() or stop.is_set():
                    break
                current=lookup(key)
                if current and (current[0]["connected"] or connect(key,stop)):
                    failed=0
                else:
                    failed+=1
            except _reconnect_errors:
                failed+=1
            if failed==5 or stop.wait(25 if not failed else min(180,30*failed)):
                break
    finally:
        with _lock:
            if _watch.get(key) is session:
                _watch.pop(key,None)


def bluetooth(key=None,action=None):
    if key is not None or action is not None:
        if (not isinstance(key,str) or len(key)!=24 or
                any(c not in "0123456789abcdef" for c in key) or action not in ("once","auto","stop")):
            raise ValueError("Choose a Bluetooth audio action.")
        if action=="once":
            return connect(key)
        if action=="stop":
            with _lock:
                _starting.pop(key,None)
                session=_watch.pop(key,None)
                if session:
                    session.stop.set()
        else:
            # A driver lookup may stall. Reserve this key, not the shared
            # lock. Stop and radio-off invalidate an in-flight reservation.
            ticket=object()
            with _lock:
                start=key not in _watch and key not in _starting
                if start:
                    _starting[key]=ticket
            if start:
                try:
                    if radio_off():
                        raise ValueError("Check Bluetooth and refresh the audio list.")
                    hit=lookup(key)
                    if hit is None:
                        raise ValueError("This Bluetooth audio endpoint is no longer available.")
                    with _lock:
                        if _starting.get(key) is ticket:
                            session=Reconnect(hit[0]["name"])
                            _watch[key]=session
                            try:
                                threading.Thread(target=watch,args=(key,session),daemon=True).start()
                            except RuntimeError:
                                _watch.pop(key,None)
                                raise RuntimeError("Could not start automatic reconnect.") from None
                finally:
                    with _lock:
                        if _starting.get(key) is ticket:
                            _starting.pop(key)
    try:
        with sound_modes.audio() as A:
            visible={row["key"]:row for row,_ in endpoints(A)}
    except _reconnect_errors:
        # Check availability and capture stoppable sessions in one snapshot.
        with _lock:
            watchers=_watch.copy()
        if not watchers:
            if action=="stop":
                return None  # stop succeeded, inventory could not be read
            raise
        visible={}
    else:
        with _lock:
            watchers=_watch.copy()
    rows=[dict(row,auto=key in watchers) for key,row in visible.items()]
    rows.extend(dict(key=key,name=session.name,connected=None,auto=True)
                for key,session in watchers.items() if key not in visible)
    return rows


def describe(control):
    n=control.Count()
    if not 1<=n<=16:
        return
    values=[round(control.Read(i),3) for i in range(n)]
    ranges=[tuple(round(x,3) for x in control.Range(i)) for i in range(n)]
    if len(set(ranges))!=1 or not all(math.isfinite(v) for v in values):
        return
    low,high,step=ranges[0]
    if not (-160<=low<high<=60 and 0<step<=high-low and all(low<=x<=high for x in values)):
        return
    return dict(levels=values,low=low,high=high,step=step)

def set_band(control,values,expected):
    cfg=describe(control)
    if not cfg or cfg["levels"]!=expected or len(values)!=len(expected):
        raise ValueError("The device or levels changed. Read the controls again.")
    for v in values:
        if type(v) not in (float,int) or not cfg["low"]<=v<=cfg["high"]:
            raise ValueError("Value outside the supported range.")
        ticks=(v-cfg["low"])/cfg["step"]
        if abs(round(ticks)-ticks)>.01:
            raise ValueError("Use an available gain step.")
    written=[]
    try:
        for i,v in enumerate(values):
            if v!=expected[i]:
                control.Write(i,v,None)
                written.append(i)
        if describe(control)["levels"]!=values:
            raise RuntimeError("Level not confirmed by the audio driver.")
    except Exception:
        for i in reversed(written):
            with suppress(Exception):
                control.Write(i,expected[i],None)
        raise

def tone(device=None,band=None,value=None,undo=False,expected=None):
    with sound_modes._LOCK,sound_modes.audio() as A:
        import win_audio
        speaker=A.GetSpeakers()
        uid=quick.token(speaker.id)
        if device is not None and uid!=device:
            raise ValueError("The default output changed. Refresh the controls.")
        try:
            nodes=win_audio.tone_controls(speaker._dev)
        except (COMError,ValueError,OSError):
            nodes={}
        rows={}
        log=store.get("tone_restore",{})
        for label,(node,ctrl) in nodes.items():
            try:
                cfg=describe(ctrl)
            except (COMError,OSError):
                continue
            if not cfg:continue
            key=f"{uid}:{node}:{label}"
            old=log.get(key)
            if label==band:
                if device!=uid or expected!=cfg["levels"] or A.GetSpeakers().id!=speaker.id:
                    raise ValueError("Device or gain changed. Refresh before editing.")
                if undo:
                    if not old or old["after"]!=expected:
                        raise ValueError("The previous edit can no longer be undone.")
                    values=old["before"]
                else:
                    values=[value]*len(expected)
                if values!=expected:
                    set_band(ctrl,values,expected)
                    if undo:
                        log.pop(key,None)
                    else:
                        log[key]=dict(before=expected,after=values)
                    try:
                        store.put("tone_restore",log)
                    except Exception:
                        set_band(ctrl,expected,values)
                        raise
                    cfg=describe(ctrl)
                    old=log.get(key)
            rows[label]=dict(cfg,undo=bool(old and old["after"]==cfg["levels"]))
        if band is not None and band not in rows:
            raise ValueError("Tone control no longer available.")
        return dict(device=uid,name=speaker.FriendlyName,rows=rows)

def toggle_status(ctrl):
    status=ctrl.Enabled()
    if status not in (0,1):
        raise ValueError("Audio device did not report a valid state.")
    return bool(status)

def set_toggle(ctrl,expected,target):
    if type(expected)!=bool or type(target)!=bool or expected==target or toggle_status(ctrl)!=expected:
        raise ValueError("The audio setting changed. Check the devices again.")
    ctrl.Set(int(target),None)
    try:
        if toggle_status(ctrl)!=target:
            raise RuntimeError("The audio device did not confirm the change.")
    except Exception:
        with suppress(Exception):
            ctrl.Set(int(expected),None)
        raise

def effect_device(A,capture):
    device=A.GetMicrophone() if capture else A.GetSpeakers()
    if device is None:
        raise ValueError("No default audio device.")
    return (device.GetId(),device) if capture else (device.id,device._dev)

def effects(token=None,expected=None,undo=False):
    import win_audio
    with sound_modes._LOCK,sound_modes.audio() as A:
        rows=[]
        history=store.get("effect_history",{})
        matched=False
        for capture,label in [(False,"Speaker loudness compensation"),(True,"Microphone automatic gain")]:
            try:
                uid,dev=effect_device(A,capture)
                found=win_audio.hardware_toggle(dev,capture)
                if not found:
                    continue
                node,ctrl=found
                key=quick.token(f"{uid}|{node}|{label}")
                current=toggle_status(ctrl)
            except (ValueError,COMError,OSError,AttributeError):
                continue
            record=history.get(key)
            if token==key:
                if effect_device(A,capture)[0]!=uid or type(expected)!=bool or expected!=current:
                    raise ValueError("Default device or setting changed. Check again.")
                if undo and (not record or record["after"]!=current):
                    raise ValueError("Cannot undo this change. Check the current device.")
                target=record["before"] if undo else not current
                set_toggle(ctrl,current,target)
                if undo:
                    history.pop(key,None)
                else:
                    history[key]={"before":current,"after":target}
                try:
                    store.put("effect_history",history)
                except Exception:
                    set_toggle(ctrl,target,current)
                    raise
                matched=True
                current=target
                record=history.get(key)
            rows.append(dict(key=key,label=label,enabled=current,undo=bool(record and record["after"]==current)))
        if token is not None and not matched:
            raise ValueError("Control unavailable. Refresh the audio devices.")
        return rows
