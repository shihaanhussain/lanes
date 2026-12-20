"""Legion thermal presets and binary keyboard light. Never set fan tables, voltages, charge bits or GPU topology."""
import ctypes,os,sys
from pathlib import Path
import machine, system_tools, psutil

PRESETS={1:"Quiet",2:"Balanced",3:"Performance"}

def supported():
    unit=machine.identify()
    return unit["laptop"] and unit["maker"]=="Lenovo" and "legion" in (unit["model"]+" "+unit["family"]).lower()

def power_ok(target):
    b=psutil.sensors_battery()
    return target!=3 or bool(b and b.power_plugged)

def launch():
    if not supported():
        raise ValueError("This panel requires a supported Lenovo Legion.")
    import tweaks
    exe,params,cwd=tweaks.elevate_target("--legion-panel")
    result=ctypes.windll.shell32.ShellExecuteW(None,"runas",exe,params,cwd,1)
    if result<=32:
        raise RuntimeError("Windows did not open the controls.")

def set_mode(previous,target):
    if any(type(v) is not int or v not in PRESETS for v in (previous,target)):
        raise ValueError("Unsupported thermal preset.")
    if not supported() or not power_ok(target):
        raise ValueError("Check the laptop model and AC power.")
    # Fixed WMI methods, single integer parameter. Compare again after the consent prompt.
    v=system_tools.ps(system_tools.LEGION_STATUS+r"""
$u=@(Get-CimInstance -Namespace root/wmi -ClassName LENOVO_GAMEZONE_DATA)
if($u.Count -ne 1){throw 'Unsupported device'}
$r=Invoke-CimMethod -InputObject $u[0] -MethodName GetSmartFanMode
$next=[int]$env:LANES_FAN_NEXT
if(-not (Test-LegionSuccess $r) -or $r.Data -ne [int]$env:LANES_FAN_BEFORE -or $next -notin 1,2,3){throw 'Changed'}
if($next -eq 3){
 $battery=@(Get-CimInstance -Namespace root/wmi -ClassName BatteryStatus)
 if(!$battery.Count -or @($battery | Where-Object { !$_.PowerOnline }).Count){throw 'AC required'}
}
$result=Invoke-CimMethod -InputObject $u[0] -MethodName SetSmartFanMode -Arguments @{Data=[uint32]$next}
 # Some firmware returns False even on a completed write. Require an independent readback.
Start-Sleep -Milliseconds 1200
$after=Invoke-CimMethod -InputObject $u[0] -MethodName GetSmartFanMode
if (-not (Test-LegionSuccess $after)){throw 'Read failed'}
[int]$after.Data | ConvertTo-Json
""",env={**os.environ,"LANES_FAN_NEXT":str(target),"LANES_FAN_BEFORE":str(previous)})
    if type(v) is not int or v!=target:
        raise RuntimeError("Firmware did not confirm the change.")

def read_light():
    if not supported():
        return None
    try:
        v=system_tools.ps(LIGHT_PROBE+"\n[int]$before.Data | ConvertTo-Json")
        return v if type(v) is int and v in (0,1) else None
    except Exception:
        return None

# Accept only the documented binary keyboard switch. No RGB or lighting ownership changes.
LIGHT_PROBE=system_tools.LEGION_STATUS+r"""
$ns='root/wmi'
$cls='LENOVO_GAMEZONE_DATA'
$c=Get-CimClass -Namespace $ns -ClassName $cls
$fn=$c.CimClassMethods['SetKeyboardLight']
if ($fn.Parameters.Count -ne 1 -or $fn.Parameters['Data'].CimType -ne 'UInt32' -or
    $fn.Qualifiers['Description'].Value -notmatch 'keyboard light off or on') {throw 'No binary control'}
$items=@(Get-CimInstance -Namespace $ns -ClassName $cls)
if($items.Count -ne 1){throw 'Unsupported device'}
$before=Invoke-CimMethod -InputObject $items[0] -MethodName GetKeyboardLight
if(-not (Test-LegionSuccess $before) -or $null -eq $before.Data -or $before.Data -notin 0,1){throw 'No state'}
"""

def switch_light(previous,target):
    if (not supported() or previous==target or
        any(type(v) is not int or v not in (0,1) for v in (previous,target))):
        raise ValueError("Refresh the keyboard switch.")
    v=system_tools.ps(LIGHT_PROBE+r"""
$next=[int]$env:LANES_LIGHT_NEXT
if($next -notin 0,1 -or $before.Data -ne [int]$env:LANES_LIGHT_BEFORE){throw 'Changed'}
$result=Invoke-CimMethod -InputObject $items[0] -MethodName SetKeyboardLight -Arguments @{Data=[uint32]$next}
 # Some firmware returns False even on a completed write. Require an independent readback.
Start-Sleep -Milliseconds 500
$after=Invoke-CimMethod -InputObject $items[0] -MethodName GetKeyboardLight
if (-not (Test-LegionSuccess $after) -or $null -eq $after.Data){throw 'Read failed'}
[int]$after.Data | ConvertTo-Json
""",env={**os.environ,"LANES_LIGHT_NEXT":str(target),"LANES_LIGHT_BEFORE":str(previous)})
    if type(v) is not int or v!=target:
        raise RuntimeError("Keyboard light state could not be verified.")

# Only use the independent binary fan-cooling feature. Never write fan tables.
FAN_PROBE=system_tools.LEGION_STATUS+r"""
$ns='root/wmi'
$cls='LENOVO_GAMEZONE_DATA'
$c=Get-CimClass -Namespace $ns -ClassName $cls
$fn=$c.CimClassMethods['SetFanCooling']
if($fn.Parameters.Count -ne 1 -or $fn.Parameters['Data'].CimType -ne 'UInt32' -or
   $fn.Qualifiers['Description'].Value -notmatch 'Fan cooling on/off'){throw 'Unsupported cooling switch'}
$items=@(Get-CimInstance -Namespace $ns -ClassName $cls)
if($items.Count -ne 1 -or !$items[0].Active){throw 'Unsupported firmware'}
$can=Invoke-CimMethod -InputObject $items[0] -MethodName IsSupportFanCooling
if(-not (Test-LegionSuccess $can) -or $can.Data -ne 1){throw 'Cooling unavailable'}
$before=Invoke-CimMethod -InputObject $items[0] -MethodName GetFanCoolingStatus
if(-not (Test-LegionSuccess $before) -or $null -eq $before.Data -or $before.Data -notin 0,1){throw 'Unknown status'}
"""
def read_cooling():
    if not supported():
        return None
    try:
        value=system_tools.ps(FAN_PROBE+"\n[int]$before.Data | ConvertTo-Json")
    except Exception:
        return None
    return value if type(value) is int and value in (0,1) else None

def set_cooling(previous,target):
    if (not supported() or previous==target or
        any(type(n) is not int or n not in (0,1) for n in (previous,target))):
        raise ValueError("Read the current cooling state before changing it.")
    result=system_tools.ps(FAN_PROBE+r"""
if($env:LANES_COOL_FROM -notin '0','1' -or $env:LANES_COOL_TO -notin '0','1'){throw 'Invalid state'}
$next=[uint32]$env:LANES_COOL_TO
if($before.Data -ne [int]$env:LANES_COOL_FROM -or $before.Data -eq $next){throw 'Changed'}
$r=Invoke-CimMethod -InputObject $items[0] -MethodName SetFanCooling -Arguments @{Data=$next}
 # Confirm with GetFanCoolingStatus below.
Start-Sleep -Milliseconds 700
$after=Invoke-CimMethod -InputObject $items[0] -MethodName GetFanCoolingStatus
if(-not (Test-LegionSuccess $after) -or $null -eq $after.Data){throw 'Read failed'}
[int]$after.Data | ConvertTo-Json
""",env={**os.environ,"LANES_COOL_FROM":str(previous),"LANES_COOL_TO":str(target)})
    if type(result) is not int or result!=target:
        raise RuntimeError("Cooling change not confirmed. Refresh the panel.")

def fan_tables(rows):
    # Reject incompatible table formats. Preserve units as raw firmware values.
    out=[]
    for r in rows[:64]:
        if not isinstance(r,dict) or r.get("Active") is not True:
            continue
        xs,ys=r.get("SensorTable_Data"),r.get("FanTable_Data")
        size=r.get("SensorTable_Len")
        if (type(size)!=int or not 2<=size<=64 or r.get("FanTable_Len")!=size or
            not all(isinstance(a,list) and len(a)>=size for a in (xs,ys))):
            continue
        ids=[r.get(k) for k in ("Mode","Fan_Id","Sensor_ID")]
        if not all(type(k)==int and 0<=k<2**32 for k in ids):
            continue
        xs,ys=xs[:size],ys[:size]
        if not all(type(n)==int and 0<=n<65535 for n in xs+ys):
            continue
        if any(a>=b for a,b in zip(xs,xs[1:])):
            continue
        out.append((f"Mode {ids[0]}   Fan {ids[1]}   Sensor {ids[2]}",list(zip(xs,ys))))
    return out

def read_tables():
    if not supported():
        return []
    return fan_tables(system_tools.ps(r"""
$rows=@(Get-CimInstance -Namespace root/wmi -ClassName LENOVO_FAN_TABLE_DATA |
 Select-Object -First 64 -Property Active,Mode,Fan_Id,Sensor_ID,SensorTable_Data,FanTable_Data,SensorTable_Len,FanTable_Len)
ConvertTo-Json -InputObject $rows -Depth 4 -Compress
"""))

def show_tables(parent):
    import tkinter as tk
    from tkinter import ttk,messagebox
    try:
        rows=read_tables()
    except Exception:
        rows=[]
    if not rows:
        return messagebox.showinfo("Lanes","No compatible firmware tables were returned.",parent=parent)
    dialog=tk.Toplevel(parent)
    dialog.title("Lanes | Firmware cooling curves")
    dialog.resizable(False,False)
    box=ttk.Frame(dialog,padding=18)
    box.pack()
    ttk.Label(box,text="Firmware cooling curves",font=("Segoe UI",15,"bold")).pack(anchor="w")
    ttk.Label(box,text="Read only. Sensor and fan values are firmware units. Live RPM appears in the main panel.").pack(anchor="w",pady=6)
    combo=ttk.Combobox(box,values=[label for label,_ in rows],state="readonly",width=55)
    combo.pack(fill="x",pady=5)
    chart=tk.Canvas(box,width=510,height=235,bg="white",highlightthickness=0)
    chart.pack()
    line=ttk.Label(box,text="",wraplength=505)
    line.pack(anchor="w",pady=8)
    def draw(event=None):
        chart.delete("all")
        points=rows[combo.current()][1]
        limit=max(1,max(y for x,y in points))
        low,high=points[0][0],points[-1][0]
        for i in range(5):
            y=195-i*42
            chart.create_line(62,y,482,y,fill="#e0e6ed")
            chart.create_text(53,y,text=str(round(limit*i/4)),anchor="e")
        coords=[(62+420*(x-low)/(high-low),195-168*y/limit) for x,y in points]
        chart.create_line(*[n for point in coords for n in point],fill="#2855bb",width=2)
        for x,y in coords:
            chart.create_oval(x-3,y-3,x+3,y+3,fill="#2855bb",outline="")
        for x,label in [(62,low),(482,high),(272,"Sensor")]:
            chart.create_text(x,216,text=str(label))
        chart.create_text(62,12,text="Fan command",anchor="w")
        line.configure(text="    ".join(f"{x} → {y}" for x,y in points))
    combo.bind("<<ComboboxSelected>>",draw)
    combo.current(0)
    draw()
    ttk.Button(box,text="Close",command=dialog.destroy).pack(anchor="e")

def panel():
    import tkinter as tk
    from tkinter import ttk,messagebox
    if not supported():
        raise RuntimeError("Unsupported model.")
    root=tk.Tk()
    root.title("Lanes | Legion controls")
    root.resizable(False,False)
    frame=ttk.Frame(root,padding=22)
    frame.pack()
    ttk.Label(frame,text="Legion thermal mode",font=("Segoe UI",16,"bold")).pack(anchor="w")
    status=ttk.Label(frame,text="Reading firmware...",wraplength=425)
    status.pack(anchor="w",pady=12)
    bar=ttk.Frame(frame)
    bar.pack(anchor="w")
    buttons={}
    current=previous=light=cooling=None
    def toggle_cooling():
        if cooling is None:
            return
        action="enable" if not cooling else "disable"
        if not messagebox.askyesno("Legion fan cooling",f"Do you want to {action} the firmware fan cooling option? Fan noise and power use may change. This setting can persist after closing Lanes.",default="no"):
            return
        try:
            set_cooling(cooling,1-cooling)
        except Exception:
            messagebox.showwarning("Lanes","The firmware did not confirm the change. Check the current cooling state.")
        refresh()
    def toggle_light():
        if light is None:
            return
        action="off" if light else "on at maximum brightness"
        if not messagebox.askyesno("Lanes",f"Switch the keyboard backlight {action}? This is a device setting.",default="no"):
            return
        try:
            switch_light(light,1-light)
        except Exception:
            messagebox.showwarning("Lanes","The device did not confirm the change. Check the keyboard.")
        refresh()
    def refresh():
        nonlocal current,light,cooling
        cooling=read_cooling()
        automatic.configure(state="normal" if cooling==0 else "disabled")
        fan_btn.configure(text="Fan switch unavailable" if cooling is None else
                          "Disable fan cooling option" if cooling else "Enable fan cooling option",
                          state="disabled" if cooling is None else "normal")
        light=read_light()
        light_button.configure(text="Keyboard light unavailable" if light is None else
                               "Turn keyboard light off" if light else "Turn keyboard light on",
                               state="disabled" if light is None else "normal")
        try:
            data=system_tools.legion()
        except Exception:
            data={}
        current=data.get("GetSmartFanMode")
        for key,btn in buttons.items():
            btn.configure(state="normal" if current in PRESETS and key!=current and power_ok(key) else "disabled")
        undo.configure(state="normal" if previous and previous[1]==current and power_ok(previous[0]) else "disabled")
        codes=[label+" "+str(data[key]) for key,label in [("GetPowerChargeMode","Charge"),("GetIGPUModeStatus","iGPU")] if type(data.get(key)) is int]
        extra=("\nFirmware codes · "+" · ".join(codes)) if codes else ""
        if data.get("IsSupportFanCooling")==0:
            extra+="\nExtra cooling switch unsupported on this model."
        status.configure(text="Current mode: "+PRESETS.get(current,"Unavailable or custom. No changes allowed.")+
                         "\n"+"    ".join(f"{k} {v}" for k,v in system_tools.readings(data).items())+extra)
    def apply(target,restore=False):
        nonlocal previous
        if target==current or current not in PRESETS:
            return
        if not messagebox.askyesno("Lanes",f"Switch from {PRESETS[current]} to {PRESETS[target]}? The firmware setting persists after Lanes closes.",default="no"):
            return
        try:
            set_mode(current,target)
            previous=None if restore else (current,target)
        except Exception:
            messagebox.showwarning("Lanes","Could not verify the requested preset. Check the current mode and AC adapter.")
        refresh()
    for key,name in PRESETS.items():
        buttons[key]=ttk.Button(bar,text=name,command=lambda k=key:apply(k))
        buttons[key].pack(side="left",padx=3)
    ttk.Label(frame,text="Performance requires AC power. Use Undo before closing this panel to restore the previous preset.",wraplength=410).pack(pady=15)
    row=ttk.Frame(frame)
    row.pack(fill="x",pady=(0,10))
    fan_btn=ttk.Button(row,text="Reading fan switch...",command=toggle_cooling,state="disabled")
    fan_btn.pack(side="left")
    ttk.Button(row,text="View fan curves",command=lambda:show_tables(root)).pack(side="right")
    automatic=ttk.Button(frame,text="Temperature boost (requires fan switch off)",state="disabled",
                         command=lambda:cooling_dialog(root,refresh))
    automatic.pack(anchor="w",pady=(0,10))
    light_button=ttk.Button(frame,text="Checking keyboard light...",command=toggle_light,state="disabled")
    light_button.pack(anchor="w",pady=(0,10))
    import hardware_controls as hc
    charge_lbl=ttk.Label(frame,text="Battery charge: reading...")
    charge_lbl.pack(anchor="w")
    charge_bar=ttk.Frame(frame)
    charge_bar.pack(anchor="w",pady=(2,8))
    charge_btns={}
    def set_charge(mode):
        if not messagebox.askyesno("Lanes",f"Set battery charge mode to {mode}? This firmware setting persists after closing Lanes.",default="no"):
            return
        try:
            hc.set_charge_mode(mode)
        except Exception as exc:
            messagebox.showwarning("Lanes",str(exc))
        refresh_extra()
    for m,lbl in [("normal","Normal"),("conservation","Conservation"),("rapid","Rapid")]:
        charge_btns[m]=ttk.Button(charge_bar,text=lbl,command=lambda x=m:set_charge(x),state="disabled")
        charge_btns[m].pack(side="left",padx=2)
    gpu_lbl=ttk.Label(frame,text="GPU switching: reading...")
    gpu_lbl.pack(anchor="w")
    gpu_bar=ttk.Frame(frame)
    gpu_bar.pack(anchor="w",pady=(2,10))
    gpu_btns={}
    def set_igpu(code,label):
        if not messagebox.askyesno("Lanes",f"Switch GPU mode to {label}? A reboot may be required for full MUX changes.",default="no"):
            return
        try:
            hc.set_gpu_switch(igpu=code)
        except Exception as exc:
            messagebox.showwarning("Lanes",str(exc))
        refresh_extra()
    for code,label in hc.IGPU_MODES.items():
        gpu_btns[code]=ttk.Button(gpu_bar,text=label,command=lambda c=code,l=label:set_igpu(c,l),state="disabled")
        gpu_btns[code].pack(side="left",padx=2)
    def refresh_extra():
        try:
            cs=hc.charge_state()
            charge_lbl.configure(text=f"Battery charge: {cs['mode']}" if cs["supported"] else "Battery charge: unavailable")
            for m,btn in charge_btns.items():
                btn.configure(state="normal" if cs["supported"] and cs["mode"]!=m else "disabled")
        except Exception:
            pass
        try:
            gs=hc.gpu_switch_state()
            gpu_lbl.configure(text=f"GPU mode: {gs['igpu_label'] or '—'} · G-Sync MUX: {gs['gsync']}" if gs["supported"] else "GPU switching: unavailable")
            for c,btn in gpu_btns.items():
                btn.configure(state="normal" if gs["supported"] and gs["igpu"] is not None and gs["igpu"]!=c else "disabled")
        except Exception:
            pass
    undo=ttk.Button(frame,text="Undo",command=lambda:apply(previous[0],True) if previous else None)
    undo.pack(side="left")
    ttk.Button(frame,text="Refresh",command=lambda:(refresh(),refresh_extra())).pack(side="right")
    root.after(60,lambda:(refresh(),refresh_extra()))
    root.mainloop()

class CoolingSession:
    def __init__(self,high,low):
        if not (type(high) is type(low) is int and 60<=high<=90 and 40<=low<=high-5):
            raise ValueError("Start at 60–90 °C. Release at least 5 °C lower and no lower than 40 °C.")
        self.high,self.low,self.owned=high,low,False

    def tick(self):
        data=system_tools.legion()
        temps=[data.get(key) for key in ("GetCPUTemp","GetGPUTemp")]
        if any(type(v) is not int or not 10<=v<=115 for v in temps):
            raise RuntimeError("Temperature unavailable.")
        if read_cooling()!=int(self.owned):
            raise RuntimeError("The fan switch changed or is unavailable.")
        peak=max(temps)
        if not self.owned and peak>=self.high:
            set_cooling(0,1)
            self.owned=True
        elif self.owned and peak<=self.low:
            self.restore()
        return f"CPU {temps[0]} °C · GPU {temps[1]} °C · "+("Extra cooling on" if self.owned else "Firmware default")

    def restore(self):
        if self.owned:
            state=read_cooling()
            if state==1:
                set_cooling(1,0)
            elif state!=0:
                raise RuntimeError("Cannot verify cooling state.")
            self.owned=False

def cooling_dialog(root,refresh):
    import tkinter as tk
    from tkinter import ttk,messagebox
    from concurrent.futures import ThreadPoolExecutor
    dialog=tk.Toplevel(root)
    dialog.title("Lanes | Temperature boost")
    dialog.transient(root)
    dialog.grab_set()
    box=ttk.Frame(dialog,padding=18)
    box.pack()
    ttk.Label(box,text="Extra fan cooling",font=("Segoe UI",14,"bold")).pack(anchor="w")
    ttk.Label(box,wraplength=395,text="Checks both sensors every 20 seconds. Either can start extra cooling. Both must cool down to release it. Stop restores the initial off setting. A crash or sensor failure can leave cooling on.").pack(pady=10)
    row=ttk.Frame(box)
    row.pack()
    fields=[]
    for label,value in [("Start °C",80),("Release °C",65)]:
        ttk.Label(row,text=label).pack(side="left")
        entry=ttk.Entry(row,width=5)
        entry.insert(0,str(value))
        entry.pack(side="left",padx=7)
        fields.append(entry)
    info=ttk.Label(box,text="Leave this window open during the session.",wraplength=380)
    info.pack(pady=12)
    pool=ThreadPoolExecutor(max_workers=1)
    session=timer=None
    closing=False
    def finish():
        pool.shutdown(wait=False)
        dialog.destroy()
        refresh()
    def poll(job,restoring=False):
        nonlocal timer
        if not job.done():
            dialog.after(150,poll,job,restoring)
            return
        if closing and not restoring:
            return
        try:
            result=job.result()
        except Exception as exc:
            messagebox.showwarning("Check fan cooling",str(exc)+" Check the switch manually. Extra cooling may still be on.",parent=dialog)
            finish()
            return
        if restoring:
            finish()
        else:
            info.configure(text=result)
            timer=dialog.after(20000,sample)
    last_sample=[None]
    def sample():
        nonlocal timer
        timer=None
        last_sample[0]=pool.submit(session.tick)
        poll(last_sample[0])
    def start():
        nonlocal session
        try:
            session=CoolingSession(*(int(e.get()) for e in fields))
        except ValueError as exc:
            info.configure(text=str(exc))
            return
        for widget in [button,*fields]:
            widget.configure(state="disabled")
        info.configure(text="Checking sensors and cooling switch…")
        sample()
    def close():
        nonlocal closing
        if not session:
            return finish()
        if closing:
            return
        closing=True
        if timer:
            dialog.after_cancel(timer)
        info.configure(text="Checking restoration…")
        def stop_session():
            try:
                if pending:
                    pending.result()
            finally:
                session.restore()
        pending=last_sample[0]
        poll(pool.submit(stop_session),True)
    button=ttk.Button(box,text="Start automatic cooling",command=start)
    button.pack(side="left")
    ttk.Button(box,text="Stop and close",command=close).pack(side="right")
    dialog.protocol("WM_DELETE_WINDOW",close)
    root.protocol("WM_DELETE_WINDOW",close)
    root.wait_window(dialog)
    root.protocol("WM_DELETE_WINDOW",root.destroy)
