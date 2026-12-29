"""Windows input settings and Logitech onboard profile selection. No flash writes."""
import ctypes, struct, threading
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
    return dict(mode=mode,slot=current,enabled=slots,count=count,format=descriptor[1],
                device=[mouse.pid,mouse.dev,mouse.name()],index=idx)

def runtime_values(mouse):
    import polling
    dpi=mouse.get_dpi()
    if not dpi or len(dpi)!=2 or not all(hid.DPI_MIN<=v<=hid.DPI_MAX for v in dpi):
        raise RuntimeError("Could not verify DPI. Wake the mouse and refresh.")
    q=polling.query(mouse)
    if not q and (mouse.index(0x8060) or mouse.index(0x8061)):
        raise RuntimeError("Could not verify polling rate. Refresh the mouse.")
    return dict(dpi=list(dpi),hz=q["current"] if q else None)


def restore_desktop(mouse,profile):
    import polling
    record=store.get("desktop_mouse_restore")
    if (not record or record["device"]!=profile.get("device") or profile.get("mode")!=2):
        return
    current=runtime_values(mouse)
    before=record["before"]
    # Only reverse values left behind by the last slot. Preserve unrelated manual edits.
    inherited=record.get("inherited",current)
    if current["dpi"]!=before["dpi"] and current["dpi"]==inherited["dpi"]:
        mouse_guard.check()
        if not mouse.set_dpi(*before["dpi"]) or list(mouse.get_dpi() or ())!=before["dpi"]:
            raise RuntimeError("Desktop DPI restoration not confirmed. Retry restore.")
    if before["hz"] and current["hz"]!=before["hz"] and current["hz"]==inherited["hz"]:
        q=polling.query(mouse)
        if not q or before["hz"] not in q["choices"] or q["current"]!=current["hz"]:
            raise RuntimeError("Polling rate changed. Refresh before restoring.")
        mouse_guard.check()
        packet(mouse,q["idx"],q["fn"],bytes([q["choices"][before["hz"]]]))
    final=runtime_values(mouse)
    for k in ("dpi","hz"):
        if current[k]==inherited[k] and final[k]!=before[k]:
            raise RuntimeError("Desktop mouse settings not confirmed. Retry restore.")
    store.delete("desktop_mouse_restore")


def select_profile(mouse,old,mode,slot):
    if type(mode) is not int or mode not in (1,2) or (mode==1 and
       (type(slot) is not int or slot not in old["enabled"])) or (mode==2 and slot is not None):
        raise ValueError("Choose an enabled profile or desktop control.")
    mouse_guard.check()
    record=store.get("desktop_mouse_restore")
    if record and record.get("activity"):
        raise ValueError("End the activity and restore desktop settings before changing slots.")
    if old["mode"]==2 and mode==1 and hasattr(mouse,"get_dpi"):
        record=dict(device=old["device"],before=runtime_values(mouse))
        record["inherited"]=dict(record["before"])
        store.put("desktop_mouse_restore",record)
    if old["mode"]==1 and mode==2 and record and record["device"]==old["device"]:
        record["inherited"]=runtime_values(mouse)
        store.put("desktop_mouse_restore",record)
    if old["mode"]!=mode:
        mouse_guard.check()
        packet(mouse,old["index"],1,bytes([mode]))
    if mode==1 and (old["mode"]!=1 or old["slot"]!=slot):
        try:
            mouse_guard.check()
        except mouse_guard.Blocked:
            # Switching to onboard control already selected the firmware's last
            # slot. Preserve the actual transition so Undo can check ownership.
            if old["mode"]!=mode:
                actual=inspect(mouse)
                if actual and actual["mode"]==mode and actual["device"]==old["device"]:
                    pending=store.get("slot_restore")
                    if pending and pending["before"]==old:
                        store.put("slot_restore",dict(before=old,after=actual))
                    elif not pending:
                        store.put("onboard_previous",dict(before=old,after=actual))
            raise
        packet(mouse,old["index"],3,struct.pack(">H",slot))
    now=inspect(mouse)
    if not now or now["mode"]!=mode or now["slot"]!=slot or now["device"]!=old["device"]:
        raise RuntimeError("Profile change not verified. Check your mouse utility before continuing.")
    if mode==2:
        restore_desktop(mouse,now)
    return now

def onboard(expected=None,mode=None,slot=None,undo=False):
    with hid._LOCK:
        mouse=hid._mouse()
        now=inspect(mouse)
        saved=store.get("onboard_previous")
        if expected is not None:
            if not now or {k:expected.get(k) for k in now}!=now:
                raise ValueError("Mouse or profile changed. Refresh first.")
            if undo:
                if not saved or saved["after"]!=now:
                    raise ValueError("Profile changed. Refresh before undo.")
                mode,slot=saved["before"]["mode"],saved["before"]["slot"]
            if (now["mode"],now["slot"])!=(mode,slot):
                previous=now
                now=select_profile(mouse,previous,mode,slot)
                saved=None if undo else dict(before=previous,after=now)
                store.put("onboard_previous",saved)
        return dict(profile=now,undo=bool(now and saved and saved["after"]==now))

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
            if old.get("device")!=current["device"] or old.get("format")!=current["format"]:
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
            store.put(key,dict(device=current["device"],format=current["format"],token=token))
        return dict(path=str(path),same=same,slot=slot)
