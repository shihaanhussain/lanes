"""Optional mouse slot per activity. Never erase or rewrite profile flash."""
import threading
from pathlib import Path
import input_panel as panel, mousedpi as hid, store, lanes
from contextlib import suppress

lock=threading.RLock()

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
                    data[mode]=dict(slot=slot,device=current["device"],format=current["format"])
            store.put("slot_rules",data)
        return dict(modes=[m for m in lanes.profiles() if m!="Baseline"],saved=data,
                    pending=bool(store.get("slot_restore") or store.get("desktop_mouse_restore")),note=store.get("slot_notice",""))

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
        data[mode]=dict(desktop=True,dpi=dpi,hz=hz,device=current["device"],format=current["format"])
        store.put("slot_rules",data)
    return rules()

def apply_desktop(mouse,current,rule):
    import polling
    if not current or current["mode"]!=2 or current["device"]!=rule["device"] or current["format"]!=rule["format"]:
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
    record=dict(device=current["device"],before=before,inherited=dict(before),activity=True)
    try:
        if target["dpi"]!=before["dpi"]:
            record["inherited"]["dpi"]=target["dpi"]
            store.put("desktop_mouse_restore",record)
            if not mouse.set_dpi(dpi) or list(mouse.get_dpi() or ())!=target["dpi"]:
                raise RuntimeError("Mouse did not confirm the requested DPI.")
        if hz!=before["hz"]:
            if panel.inspect(mouse)!=current or panel.runtime_values(mouse)!=record["inherited"]:
                raise RuntimeError("Mouse settings changed while applying the rule.")
            record["inherited"]["hz"]=hz
            store.put("desktop_mouse_restore",record)
            panel.packet(mouse,rates["idx"],rates["fn"],bytes([rates["choices"][hz]]))
        if panel.runtime_values(mouse)!=target:
            raise RuntimeError("Mouse settings failed verification. Check G HUB.")
    except Exception:
        with suppress(Exception):
            if panel.inspect(mouse)==current:
                panel.restore_desktop(mouse,current)
        raise

def restore(mouse,current,record):
    if not current or current["device"]!=record["before"]["device"]:
        raise ValueError("Reconnect the original mouse and retry restoring its profile.")
    old=record["before"]
    if current==record["after"]:
        panel.select_profile(mouse,current,old["mode"],old["slot"])
    elif current==old and old["mode"]==2:
        panel.restore_desktop(mouse,current)
    elif current!=old:
        store.put("slot_notice","Mouse changed manually. Its current profile was left alone.")
    store.delete("slot_restore")

def switch(old,new):
    with lock:
        if lanes.ON_MODE[0]!=new:
            return
        record=store.get("slot_restore")
        rule=store.get("slot_rules",{}).get(new)
        pending=store.get("desktop_mouse_restore") or {}
        if not record and not rule and not pending.get("activity"):
            return
        with hid._LOCK:
            try:
                store.put("slot_notice","")
                mouse=hid._mouse(fresh=True)
                current=panel.inspect(mouse)
                if pending.get("activity"):
                    if not current or current["device"]!=pending["device"] or current["mode"]!=2:
                        raise ValueError("Return the saved mouse to Desktop control and retry restore.")
                    panel.restore_desktop(mouse,current)
                if record:
                    restore(mouse,current,record)
                    current=panel.inspect(mouse)
                if not rule or lanes.ON_MODE[0]!=new:
                    return
                if rule.get("desktop"):
                    return apply_desktop(mouse,current,rule)
                if (not current or rule["device"]!=current["device"] or rule["format"]!=current["format"]
                   or rule["slot"] not in current["enabled"]):
                    raise ValueError("Saved mouse or slot unavailable. Read profiles again.")
                target=dict(current,mode=1,slot=rule["slot"])
                if current==target:
                    return
                store.put("slot_restore",dict(before=current,after=target))
                try:
                    panel.select_profile(mouse,current,1,rule["slot"])
                except Exception:
                    with suppress(Exception):
                        actual=panel.inspect(mouse)
                        if actual and actual["device"]==current["device"]:
                            panel.select_profile(mouse,actual,current["mode"],current["slot"])
                            store.delete("slot_restore")
                    raise
            except Exception as e:
                store.put("slot_notice","Check the mouse profile. "+str(e))
                raise

def retry():
    with lock:
        if lanes.ON_MODE[0] is not None:
            raise ValueError("End the current activity first.")
        switch(None,None)
        if store.get("desktop_mouse_restore"):
            with hid._LOCK:
                mouse=hid._mouse(fresh=True)
                current=panel.inspect(mouse)
                if not current or current["mode"]!=2:
                    raise ValueError("Return to desktop control first.")
                panel.restore_desktop(mouse,current)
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
