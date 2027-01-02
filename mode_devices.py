"""Optional mouse slot per activity. Never erase or rewrite profile flash."""
import threading
import mouse_guard
from pathlib import Path
import input_panel as panel, mousedpi as hid, store, lanes
from contextlib import suppress

lock=threading.RLock()
waiting=threading.Event()


def _pending():
    slot=store.get("slot_restore") or {}
    desktop=store.get("desktop_mouse_restore") or {}
    return bool((slot or desktop.get("activity")) and not slot.get("unconfirmed") and not desktop.get("unconfirmed"))


def _desktop_first(slot,desktop):
    # An older manual Desktop -> slot A selection may precede an activity's
    # slot A -> slot B switch. Slot selection stays blocked until Desktop is verified.
    return bool(slot and slot.get("unconfirmed") and slot["before"]["mode"]==1 and desktop.get("unconfirmed"))


def _manual_note(slot,desktop):
    notes=[]
    if _desktop_first(slot,desktop):
        notes.append("Verify Desktop control before returning to the saved onboard slot.")
    elif slot and slot.get("unconfirmed"):
        old=slot["before"]
        target="Desktop control" if old["mode"]==2 else f"onboard slot {old['slot']}"
        notes.append(f"The saved profile has no mouse unit ID. Select {target} on the original mouse, then Retry restore to verify.")
    if desktop.get("unconfirmed"):
        notes.append(panel.manual_recovery_note(desktop["before"],desktop.get("legacy")))
    return " ".join(notes)


def arm_pending():
    # Called once at engine startup. Do not schedule ordinary manual slot changes.
    if _pending():
        waiting.set()


def retry_pending():
    """Only return settings that Lanes owns. Never replay a blocked mode entry."""
    if not waiting.is_set() or mouse_guard.blocked():
        return
    import device_sessions
    with lock:
        if lanes.ON_MODE[0] is not None:
            return
        waiting.clear()
        try:
            if device_sessions.pending_lights():
                device_sessions.retry_lights()
        except Exception as exc:
            lanes.log(f"Pending lighting recovery: {exc!r}")
        try:
            if _pending():
                switch(None,None)
        except Exception as exc:
            lanes.log(f"Pending mouse recovery: {exc!r}")
        finally:
            if _pending() or device_sessions.pending_lights():
                waiting.set()


def rules(mode=None,slot=None,expected=None):
    with lock:
        data=store.get("slot_rules",{})
        if mode is not None:
            if slot is None:
                data.pop(mode,None)
            else:
                if mode not in lanes.profiles() or mode=="Baseline":
                    raise ValueError("Choose an activity other than Baseline.")
                with hid._LOCK:
                    current=panel.inspect(hid._mouse(fresh=True))
                    if (not current or current!=expected or type(slot) is not int or
                        slot not in current["enabled"]):
                        raise ValueError("Read the current profiles and select an enabled slot.")
                    data[mode]=dict(slot=slot,**panel.identity(current),format=current["format"])
            store.put("slot_rules",data)
        recovery=store.get("desktop_mouse_restore") or {}
        slot_restore=store.get("slot_restore")
        note=_manual_note(slot_restore,recovery)
        return dict(modes=[m for m in lanes.profiles() if m!="Baseline"],saved=data,
                    pending=bool(slot_restore or recovery),manual=bool(note),note=note or store.get("slot_notice",""))

def desktop(mode,expected,dpi=None,hz=None):
    import polling
    with lock,hid._LOCK:
        if mode not in lanes.profiles() or mode=="Baseline":
            raise ValueError("Choose an activity other than Baseline.")
        mouse=hid._mouse(fresh=True)
        current=panel.inspect(mouse)
        if not current or current!=expected or current["mode"]!=2:
            raise ValueError("Read profiles in Desktop control before saving.")
        before=panel.runtime_values(mouse)
        rates=polling.query(mouse)
        if not rates or not before["hz"]:
            raise ValueError("Mouse did not report supported polling rates.")
        if dpi is None and hz is None:
            return dict(dpi=before["dpi"][0],hz=before["hz"],choices=sorted(rates["choices"]))
        if (type(dpi)!=int or not hid.DPI_MIN<=dpi<=hid.DPI_MAX
                or type(hz)!=int or hz not in rates["choices"]):
            raise ValueError("Choose a valid DPI and supported polling rate.")
        data=store.get("slot_rules",{})
        data[mode]=dict(desktop=True,dpi=dpi,hz=hz,**panel.identity(current),format=current["format"])
        store.put("slot_rules",data)
    return rules()

def apply_desktop(mouse,current,rule):
    import polling
    if not panel.same_device(current,rule) or current["mode"]!=2 or current["format"]!=rule["format"]:
        raise ValueError("Connect the saved mouse in Desktop control.")
    if store.get("desktop_mouse_restore"):
        raise ValueError("Retry the pending restore first.")
    before=panel.runtime_values(mouse)
    rates=polling.query(mouse)
    dpi,hz=rule["dpi"],rule["hz"]
    if (not rates or rates["current"]!=before["hz"] or type(dpi)!=int or
        not hid.DPI_MIN<=dpi<=hid.DPI_MAX or type(hz)!=int or hz not in rates["choices"]):
        raise ValueError("Mouse settings unavailable or changed.")
    target=dict(dpi=[dpi,dpi],hz=hz)
    if target==before:
        return
    record=dict(**panel.identity(current),before=before,inherited=dict(before),activity=True)
    try:
        if target["dpi"]!=before["dpi"]:
            record["inherited"]["dpi"]=target["dpi"]
            store.put("desktop_mouse_restore",record)
            try:
                mouse_guard.check()
                changed=mouse.set_dpi(dpi)
            except mouse_guard.Blocked:
                # Both guards run before sending. There is nothing to undo.
                store.delete("desktop_mouse_restore")
                raise
            if not changed or list(mouse.get_dpi() or ())!=target["dpi"]:
                raise RuntimeError("Mouse did not confirm the requested DPI.")
        if hz!=before["hz"]:
            if panel.inspect(mouse)!=current or panel.runtime_values(mouse)!=record["inherited"]:
                raise RuntimeError("Mouse settings changed while applying the rule.")
            record["inherited"]["hz"]=hz
            store.put("desktop_mouse_restore",record)
            try:
                mouse_guard.check()
            except mouse_guard.Blocked:
                record["inherited"]["hz"]=before["hz"]
                store.put("desktop_mouse_restore",record)
                raise
            panel.packet(mouse,rates["idx"],rates["fn"],bytes([rates["choices"][hz]]))
        if panel.runtime_values(mouse)!=target:
            raise RuntimeError("Mouse settings failed verification. Check G HUB.")
    except Exception:
        with suppress(Exception):
            if not mouse_guard.blocked() and panel.inspect(mouse)==current:
                panel.restore_desktop(mouse,current)
        raise

def restore(mouse,current,record):
    mouse_guard.check()
    if not panel.same_device(current,record["before"]):
        raise ValueError("Reconnect the original mouse and retry restoring its profile.")
    old=record["before"]
    if panel.same_profile(current,record["after"]):
        panel.select_profile(mouse,current,old["mode"],old["slot"])
    elif panel.same_profile(current,old) and old["mode"]==2:
        panel.restore_desktop(mouse,current)
    elif not panel.same_profile(current,old):
        store.put("slot_notice","Mouse changed manually. Its current profile was left alone.")
    store.delete("slot_restore")

def switch(old,new):
    with lock:
        if lanes.ON_MODE[0]!=new:
            return
        record=store.get("slot_restore")
        rule=store.get("slot_rules",{}).get(new)
        if not record and not rule and not (store.get("desktop_mouse_restore") or {}).get("activity"):
            return
        with hid._LOCK:
            try:
                mouse_guard.check()
                # A flash attempt may have finished while we waited for HID.
                # Leave the manual journal alone and never create a slot undo.
                pending=store.get("desktop_mouse_restore") or {}
                if note:=_manual_note(record,pending):
                    if not rule:
                        return
                    raise ValueError(note)
                store.put("slot_notice","")
                mouse=hid._mouse(fresh=True)
                current=panel.inspect(mouse)
                if record and panel.missing_saved_unit(current,record["before"]):
                    record=dict(record,unconfirmed=True)
                    store.put("slot_restore",record)
                if panel.missing_saved_unit(current,pending):
                    pending=panel.defer_legacy_desktop(pending)
                if note:=_manual_note(record,pending):
                    raise ValueError(note)
                if pending.get("activity"):
                    if not panel.same_device(current,pending) or current["mode"]!=2:
                        raise ValueError("Return the saved mouse to Desktop control and retry restore.")
                    panel.restore_desktop(mouse,current)
                if record:
                    restore(mouse,current,record)
                    current=panel.inspect(mouse)
                if not rule or lanes.ON_MODE[0]!=new:
                    return
                if panel.missing_saved_unit(current,rule):
                    raise ValueError("This rule has no mouse unit ID. Read the original mouse and save its rule again.")
                if rule.get("desktop"):
                    return apply_desktop(mouse,current,rule)
                if (not panel.same_device(current,rule) or rule["format"]!=current["format"]
                   or rule["slot"] not in current["enabled"]):
                    raise ValueError("Saved mouse or slot unavailable. Read profiles again.")
                target=dict(current,mode=1,slot=rule["slot"])
                if current==target:
                    return
                mouse_guard.check()
                store.put("slot_restore",dict(before=current,after=target))
                try:
                    panel.select_profile(mouse,current,1,rule["slot"])
                except Exception:
                    with suppress(Exception):
                        actual=panel.inspect(mouse)
                        if panel.same_device(actual,current):
                            interrupted=store.get("slot_restore")
                            if interrupted:
                                restore(mouse,actual,interrupted)
                    raise
            except Exception as e:
                # A sleeping mouse can disappear on mode exit. Retry only the
                # outstanding undo, never the entry rule or manual slot changes.
                if _pending():
                    waiting.set()
                store.put("slot_notice","Check the mouse profile. "+str(e))
                raise

def retry():
    with lock:
        if lanes.ON_MODE[0] is not None:
            raise ValueError("End the current activity first.")
        mouse_guard.check()
        switch(None,None)
        with hid._LOCK:
            slot=store.get("slot_restore")
            desktop=store.get("desktop_mouse_restore") or {}
            manual=_manual_note(slot,desktop)
            if slot and slot.get("unconfirmed") and not _desktop_first(slot,desktop):
                current=panel.inspect(hid._mouse(fresh=True))
                old=slot["before"]
                # Only explicit, read-only verification may clear an older
                # restore. Never adopt the current unit as the original one.
                if (not (panel.same_device(current,old) or panel.missing_saved_unit(current,old))
                        or current["mode"]!=old["mode"] or current["slot"]!=old["slot"]):
                    raise ValueError(_manual_note(slot,{}))
                store.delete("slot_restore")
                if old["mode"]==1:
                    # A fresh manual slot selection has its own Desktop undo.
                    # Leave it intact until the user returns to Desktop.
                    desktop={}
            if desktop:
                mouse=hid._mouse(fresh=True)
                current=panel.inspect(mouse)
                if not current or current["mode"]!=2:
                    raise ValueError(manual or "Return to desktop control first.")
                panel.restore_desktop(mouse,current)
        if manual:
            store.delete("slot_notice")
        return rules()

MIXES={"stereo":"","blend":"Copy: L=0.85*L+0.15*R R=0.15*L+0.85*R\n",
       "mono":"Copy: L=0.5*L+0.5*R R=0.5*L+0.5*R\n","swap":"Copy: L=R R=L\n"}

def eq_text(gains,mix="stereo"):
    if type(mix) is not str or mix not in MIXES:
        raise ValueError("Choose a playback channel mix.")
    if type(gains) is not list or len(gains)!=10 or any(type(v) is not int or not -12<=v<=12 for v in gains):
        raise ValueError("Invalid EQ levels.")
    frequencies=[31,62,125,250,500,1000,2000,4000,8000,16000]
    points="; ".join(f"{f} {v}" for f,v in zip(frequencies,gains))
    return f"# Lanes playback EQ\nPreamp: {-max([0]+gains)} dB\nGraphicEQ: {points}\n"+MIXES[mix]

def export_eq(gains,mix="stereo"):
    import os,uuid
    folder=lanes.HOME/"EQ exports"
    text=eq_text(gains,mix)
    folder.mkdir(parents=True,exist_ok=True)
    file=folder/("Lanes-"+uuid.uuid4().hex[:10]+".txt")
    with file.open("x",encoding="ascii") as f:
        f.write(text)
    if file.read_text(encoding="ascii")!=text:
        raise OSError("File verification failed.")
    os.startfile(str(folder))
    return str(file)
