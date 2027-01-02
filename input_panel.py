"""Windows input settings and Logitech onboard profile selection. No flash writes."""
import ctypes, hashlib, struct, threading
from contextlib import suppress
import mousedpi as hid,store
import mouse_guard

guard=threading.Lock()
# SPI getter, setter, upper limit. Wheel can also return WHEEL_PAGESCROLL.
FIELDS={"primary":(None,0x21,1),"lines":(0x68,0x69,100),
        "repeat":(0x0a,0x0b,31),"delay":(0x16,0x17,3)}

def read(key):
    u=ctypes.windll.user32
    if key=="primary":
        return int(bool(u.GetSystemMetrics(23)))
    out=ctypes.c_uint()
    if not u.SystemParametersInfoW(FIELDS[key][0],0,ctypes.byref(out),0):
        raise OSError("Windows did not report the current setting.")
    return out.value

def write(key,value):
    if key in ("primary","lines"):
        mouse_guard.check()
    if not ctypes.windll.user32.SystemParametersInfoW(FIELDS[key][1],value,None,3):
        raise OSError("Windows declined this setting.")
    if read(key)!=value:
        raise OSError("The change could not be confirmed.")

def settings(key=None,value=None,undo=False):
    with guard:
        log=store.get("input_previous",{})
        if key is not None:
            if key not in FIELDS:
                raise ValueError("Unknown setting.")
            before=read(key)
            if undo:
                if key not in log or log[key][1]!=before:
                    raise ValueError("The setting has changed since your edit. Refresh first.")
                value=log[key][0]
            if type(value) is not int or not (0<=value<=FIELDS[key][2] or
                    key=="lines" and (value==0xffffffff or undo and value<=0xfffffffe and value>=0)):
                raise ValueError("Invalid value.")
            if value!=before:
                if key in ("primary","lines"):
                    mouse_guard.check()
                if not undo:
                    log[key]=[before,value]
                    store.put("input_previous",log)
                write(key,value)
            if undo:
                log.pop(key,None)
                store.put("input_previous",log)
        values={k:read(k) for k in FIELDS}
        return dict(values=values,undo=[k for k in values if k in log and log[k][1]==values[k]])

def packet(mouse,index,op,data=b""):
    r=mouse.ch.request(mouse.dev,index,op,data)
    if not r or len(r)!=16:
        raise RuntimeError("The mouse did not confirm this operation. Refresh or close other mouse utilities.")
    return r

def unit_binding(mouse):
    # A receiver can be paired again with a second mouse of the same model.
    # Keep HID++ DeviceInformation bytes and Windows paths out of settings.
    idx=mouse.index(0x0003)
    unit=packet(mouse,idx,0)[1:5] if idx else None
    if not unit or unit in (bytes(4), b"\xff"*4):
        return None
    identity=[mouse.pid,mouse.dev,getattr(mouse.ch,"path",""),unit.hex()]
    return hashlib.sha256(repr(identity).encode()).hexdigest()

def identity(profile):
    return {k:profile[k] for k in ("device","unit") if k in profile}

def same_device(profile,saved):
    # Model and connection alone suffice only when neither side has a unit ID.
    return bool(profile and profile.get("device")==saved["device"] and profile.get("unit")==saved.get("unit"))

def missing_saved_unit(profile,saved):
    return bool(profile and saved and profile.get("unit") and not saved.get("unit")
                and profile.get("device")==saved.get("device"))

def same_profile(profile,saved):
    return bool(profile and profile==saved)

def inspect(mouse):
    if not mouse or not (idx:=mouse.index(0x8100)):
        return {}
    descriptor=packet(mouse,idx,0)
    count=descriptor[3]
    if descriptor[0]!=1 or descriptor[1] not in (7,8) or not 1<=count<=5 or int.from_bytes(descriptor[7:9],"big")!=255:
        return {}
    mode=packet(mouse,idx,2)[0]
    if mode not in (1,2):
        return {}
    raw=packet(mouse,idx,5,bytes(4))
    if count>4:
        raw+=packet(mouse,idx,5,struct.pack(">HH",0,16))
    slots=[]
    for i in range(count):
        sector,flag,reserved=struct.unpack_from(">HBB",raw,4*i)
        if sector==0xffff:
            break
        if sector!=i+1 or flag not in (0,1) or reserved!=255:
            return {}
        if flag:
            slots.append(sector)
    if not slots:
        return {}
    current=int.from_bytes(packet(mouse,idx,4)[:2],"big") if mode==1 else None
    if mode==1 and current not in slots:
        return {}
    profile=dict(mode=mode,slot=current,enabled=slots,count=count,format=descriptor[1],
                 device=[mouse.pid,mouse.dev,mouse.name()],index=idx)
    if binding:=unit_binding(mouse):
        profile["unit"]=binding
    return profile

def runtime_values(mouse):
    import polling
    dpi=mouse.get_dpi()
    if not dpi or len(dpi)!=2 or not all(hid.DPI_MIN<=v<=hid.DPI_MAX for v in dpi):
        raise RuntimeError("Could not verify DPI. Wake the mouse and refresh.")
    q=polling.query(mouse)
    if not q and (mouse.index(0x8060) or mouse.index(0x8061)):
        raise RuntimeError("Could not verify polling rate. Refresh the mouse.")
    return dict(dpi=list(dpi),hz=q["current"] if q else None)


def manual_recovery_note(before,legacy=False):
    x,y=before["dpi"]
    hz=f" and {before['hz']} Hz" if before.get("hz") else ""
    reason="The saved desktop settings have no mouse unit ID." if legacy else "Desktop settings are unconfirmed."
    return (f"{reason} On the original mouse in Desktop control, "
            f"check or set X {x} DPI, Y {y} DPI{hz} manually. Choose Refresh rules, then Retry restore to verify.")


def defer_legacy_desktop(record):
    # Never bind an old restore to whichever unit happens to be connected.
    manual=dict(device=record["device"],before=record["before"],unconfirmed=True,legacy=True)
    store.put("desktop_mouse_restore",manual)
    return manual


def restore_desktop(mouse,profile):
    import polling
    record=store.get("desktop_mouse_restore")
    if not record:
        return
    ambiguous=missing_saved_unit(profile,record)
    if ambiguous and not record.get("unconfirmed"):
        defer_legacy_desktop(record)
        raise ValueError(manual_recovery_note(record["before"],legacy=True))
    if not (same_device(profile,record) or ambiguous) or profile.get("mode")!=2:
        raise ValueError("Return the original mouse to Desktop control and retry restore.")
    current=runtime_values(mouse)
    before=record["before"]
    if record.get("unconfirmed") or not record.get("inherited"):
        # A later reconnect may reflect manual changes. Never adopt those
        # values as evidence that programming left them behind.
        if current!=before:
            raise ValueError(manual_recovery_note(before,record.get("legacy")))
        store.delete("desktop_mouse_restore")
        return
    # Only reverse values left behind by the last slot. Preserve unrelated manual edits.
    inherited=record["inherited"]
    desired=[original if now==set_by_lanes else now
             for original,now,set_by_lanes in zip(before["dpi"],current["dpi"],inherited["dpi"],strict=True)]
    if current["dpi"]!=desired:
        mouse_guard.check()
        if not mouse.set_dpi(*desired) or list(mouse.get_dpi() or ())!=desired:
            raise RuntimeError("Desktop DPI restoration not confirmed. Retry restore.")
    if before["hz"] and current["hz"]!=before["hz"] and current["hz"]==inherited["hz"]:
        q=polling.query(mouse)
        if not q or before["hz"] not in q["choices"] or q["current"]!=current["hz"]:
            raise RuntimeError("Polling rate changed. Refresh before restoring.")
        mouse_guard.check()
        packet(mouse,q["idx"],q["fn"],bytes([q["choices"][before["hz"]]]))
    final=runtime_values(mouse)
    if final["dpi"]!=desired or (current["hz"]==inherited["hz"] and final["hz"]!=before["hz"]):
        raise RuntimeError("Desktop mouse settings not confirmed. Retry restore.")
    store.delete("desktop_mouse_restore")


def select_profile(mouse,old,mode,slot):
    if type(mode) is not int or mode not in (1,2) or (mode==1 and
       (type(slot) is not int or slot not in old["enabled"])) or (mode==2 and slot is not None):
        raise ValueError("Choose an enabled profile or desktop control.")
    mouse_guard.check()
    record=store.get("desktop_mouse_restore")
    # Let an explicit profile selection return to Desktop without applying
    # unverified live values. Only Retry restore can clear this manual journal.
    if old["mode"]==1 and mode==2 and missing_saved_unit(old,record):
        record=defer_legacy_desktop(record)
    manual_return=bool(record and record.get("unconfirmed") and old["mode"]==1 and mode==2
                       and (same_device(old,record) or missing_saved_unit(old,record)))
    if manual_return:
        record=None
    if record and (record.get("activity") or record.get("unconfirmed") or not same_device(old,record) or old["mode"]==2):
        raise ValueError("End the activity and restore desktop settings before changing slots.")
    if old["mode"]==2 and mode==1 and hasattr(mouse,"get_dpi"):
        record=dict(**identity(old),before=runtime_values(mouse))
        record["inherited"]=dict(record["before"])
        store.put("desktop_mouse_restore",record)
    if old["mode"]==1 and mode==2 and record:
        record["inherited"]=runtime_values(mouse)
        store.put("desktop_mouse_restore",record)
    mode_sent=False
    try:
        if old["mode"]!=mode:
            mouse_guard.check()
            mode_sent=True
            packet(mouse,old["index"],1,bytes([mode]))
        if mode==1 and (old["mode"]!=1 or old["slot"]!=slot):
            mouse_guard.check()
            packet(mouse,old["index"],3,struct.pack(">H",slot))
    except Exception:
        # Enabling onboard control selects the firmware's last slot immediately.
        # A lost reply or blocked second write must still leave a usable Undo.
        if old["mode"]==2 and mode==1 and not mode_sent and record:
            store.delete("desktop_mouse_restore")
        elif old["mode"]==2 and mode==1:
            with suppress(Exception):
                actual=inspect(mouse)
                if same_device(actual,old) and actual["mode"]==mode:
                    pending=store.get("slot_restore")
                    if pending and pending["before"]==old:
                        store.put("slot_restore",dict(before=old,after=actual))
                    elif not pending:
                        store.put("onboard_previous",dict(before=old,after=actual))
                elif actual==old and record:
                    store.delete("desktop_mouse_restore")
        raise
    now=inspect(mouse)
    if not same_device(now,old) or now["mode"]!=mode or now["slot"]!=slot:
        raise RuntimeError("Profile change not verified. Check your mouse utility before continuing.")
    if mode==2 and not manual_return:
        restore_desktop(mouse,now)
    return now

def onboard(expected=None,mode=None,slot=None,undo=False):
    with hid._LOCK:
        mouse=hid._mouse()
        now=inspect(mouse)
        saved=store.get("onboard_previous")
        if expected is not None:
            if not now or expected!=now:
                raise ValueError("Mouse or profile changed. Refresh first.")
            if undo:
                if not saved or not same_profile(now,saved["after"]):
                    raise ValueError("Profile changed. Refresh before undo.")
                mode,slot=saved["before"]["mode"],saved["before"]["slot"]
            if (now["mode"],now["slot"])!=(mode,slot):
                previous=now
                now=select_profile(mouse,previous,mode,slot)
                saved=None if undo else dict(before=previous,after=now)
                store.put("onboard_previous",saved)
        return dict(profile=now,undo=bool(now and saved and same_profile(now,saved["after"])))

def read_sector(mouse,profile,slot):
    import binascii
    if type(slot) is not int or slot not in profile["enabled"]:
        raise ValueError("Choose an enabled onboard slot first.")
    def chunk(offset):
        return packet(mouse,profile["index"],5,struct.pack(">HH",slot,offset))
    # These formats have 255-byte sectors. Overlap one byte at the final boundary.
    raw=b"".join(chunk(offset) for offset in range(0,240,16))
    end=chunk(239)
    data=raw+end[1:]
    if raw[-1]!=end[0] or binascii.crc_hqx(data[:-2],65535)!=int.from_bytes(data[-2:],"big"):
        raise ValueError("Profile checksum failed. Wake your mouse and retry.")
    return data

def snapshot(expected,slot,compare=False):
    import lanes,uuid
    with hid._LOCK:
        mouse=hid._mouse()
        current=inspect(mouse)
        if not current or current!=expected:
            raise ValueError("Mouse or mode changed. Read profiles again.")
        data=read_sector(mouse,current,slot)
        if data!=read_sector(mouse,current,slot) or inspect(mouse)!=current:
            raise ValueError("Profile changed during backup. Read profiles again.")
        folder=lanes.HOME/"Mouse backups"
        key="mouse_snapshot_"+str(slot)
        if compare:
            old=store.get(key,{})
            if old.get("format")!=current["format"] or not same_device(current,old):
                raise ValueError("No matching backup for this device and slot.")
            token=uuid.UUID(old["token"]).hex
        else:
            folder.mkdir(parents=True,exist_ok=True)
            token=uuid.uuid4().hex
        path=folder/f"slot-{slot}-{token}.bin"
        if not compare:
            with path.open("xb") as out:
                out.write(data)
        if not path.is_file() or path.stat().st_size!=255:
            raise ValueError("Backup missing or invalid.")
        same=path.read_bytes()==data
        if not compare:
            if not same:
                raise ValueError("Backup verification failed.")
            store.put(key,dict(**identity(current),format=current["format"],token=token))
        return dict(path=str(path),same=same,slot=slot)
