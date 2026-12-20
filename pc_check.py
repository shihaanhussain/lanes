"""Offline pre-install checks. Only the displayed summary can be saved."""
from pathlib import Path
import os, queue, sys, threading, time
import psutil


def summary(version,webview,progress=lambda name:None):
    import ai_launch, device_sessions, machine, monitors, mousedpi, polling, quick, sound_modes, local_tools
    import graphics_cards,endpoint_tools
    rows=[]
    def check(label,probe):
        progress(label)
        try:
            result=probe()
            value=str(result) if result is not None and result!="" else "Not reported"
        except Exception:
            value="Could not check"
        rows.append(label+"   |   "+" ".join(value.split())[:300])
    def audio():
        with sound_modes.audio() as a:
            ds=sound_modes.devices(a)
        return f"{sum(d['kind']==0 for d in ds)} outputs, {sum(d['kind']==1 for d in ds)} inputs"
    def screens():
        ds=monitors.list_monitors()
        return f"{len(ds)} detected, {sum('brightness' in d['controls'] for d in ds)} with brightness control"
    def paired():
        ds=quick.run(quick.paired())
        return f"{len(ds)} paired, {sum(d['kind']=='LE' for d in ds)} LE, {sum(d.get('battery') is not None for d in ds)} reporting charge"
    def radios():
        data=quick.run(quick.radios())
        return ", ".join(k+" "+v for k,v in data.items())
    def sensors():
        return ", ".join(local_tools.sensors().keys())
    def mouse():
        rate=polling.rate().get("current")
        return str(rate)+" Hz" if rate else None
    def peripherals():
        return ", ".join(sorted({d["kind"] for d in machine.peripherals()}))
    check("Windows build",lambda:sys.getwindowsversion().build)
    check("WebView2",lambda:"Detected" if webview() else "Required before installation")
    check("Memory",lambda:f"{psutil.virtual_memory().total/2**30:.1f} GB")
    try:
        unit=machine.identify()
    except Exception:
        unit={}
    check("Computer",lambda:" ".join(filter(None,(unit.get("maker"),unit.get("model")))))
    check("CPU",lambda:unit.get("cpu"))
    check("Graphics",lambda:", ".join(g["name"] for g in unit["gpus"]))
    check("Dedicated GPU memory",lambda:", ".join(f"{c['name']} {c['total']:.2f} GB" + (" (queue available)" if c['selectable'] else "") for c in graphics_cards.readings(True)))
    check("Chassis",lambda:unit.get("chassis"))
    check("Motherboard",lambda:" ".join(filter(None,(unit.get("board_maker"),unit.get("board")))))
    check("Battery or UPS",lambda:"Detected" if unit.get("battery_present") else "Not reported")
    check("Peripherals",peripherals)
    check("Logitech DPI",lambda:mousedpi.status().get("dpi"))
    check("Mouse polling",mouse)
    check("Speakers and microphones",audio)
    check("Hardware tone controls",lambda:", ".join(endpoint_tools.tone()["rows"]) or "None reported")
    check("Classic Bluetooth audio",lambda:f"{len(endpoint_tools.bluetooth())} playback endpoints")
    check("Radios",radios)
    check("Bluetooth",paired)
    check("Windows RGB devices",lambda:len(device_sessions.request(device_sessions.lighting)))
    check("Displays",screens)
    check("Sensors exposed",sensors)
    check("AI launchers",lambda:", ".join(x["label"] for x in ai_launch.discover() if x["exe"]))
    return ("Lanes "+version+"    /    PC check    /    "+time.strftime("%Y-%m-%d %H:%M")+"\n\n"
            +"\n".join(rows)+"\n\nDetection only. A missing reading can mean an unsupported device, a missing driver or restricted access.\n"
            "Device changes, game compatibility and installation have not been tested by this scan.\n")


def window(version,icon,webview):
    import tkinter as tk
    from tkinter import filedialog,ttk,messagebox
    from tkinter.scrolledtext import ScrolledText
    root=tk.Tk()
    root.title("Lanes  /  PC check")
    root.iconbitmap(str(icon))
    root.configure(bg="white")
    root.geometry(f"{min(760,root.winfo_screenwidth()-50)}x{min(620,root.winfo_screenheight()-95)}")
    tk.Label(root,text="Check this PC",bg="white",fg="#172b45",font=("Segoe UI",19,"bold")).pack(anchor="w",padx=22,pady=(16,3))
    tk.Label(root,text="Runs locally without installing. Review the report before sharing it.",bg="white",fg="#405575",font=("Segoe UI",10)).pack(anchor="w",padx=22)
    bottom=ttk.Frame(root,padding=14)
    bottom.pack(side="bottom",fill="x")
    text=ScrolledText(root,wrap="word",relief="flat",padx=14,pady=10,bg="#f3f6fb",fg="#172b45",font=("Segoe UI",10),state="disabled")
    text.pack(fill="both",expand=True,padx=22,pady=12)
    status=ttk.Label(bottom,text="Starting")
    status.pack(side="left")
    events=queue.SimpleQueue()
    def render(report):
        text.configure(state="normal")
        text.delete("1.0","end")
        text.insert("end",report)
        text.configure(state="disabled")
    def run():
        try:
            report=summary(version,webview,lambda item:events.put(("progress",item)))
            events.put(("complete",report))
        except Exception:
            events.put(("error","The scan stopped. Close other device utilities and try again."))
    def poll():
        while not events.empty():
            kind,value=events.get()
            if kind=="progress":
                status.configure(text="Checking "+value.lower())
            else:
                render(value)
                again.configure(state="normal")
                if kind=="complete":
                    save.configure(state="normal")
                status.configure(text="Ready" if kind=="complete" else "Scan interrupted")
                return
        root.after(120,poll)
    def start():
        save.configure(state="disabled")
        again.configure(state="disabled")
        render("Reading hardware capabilities. No device settings will change.")
        threading.Thread(target=run,daemon=True).start()
        poll()
    def export():
        target=filedialog.asksaveasfilename(parent=root,initialdir=str(Path(sys.executable).parent),
                    initialfile=time.strftime("Lanes-PC-%Y%m%d-%H%M%S.txt"),defaultextension=".txt",filetypes=[("Text report","*.txt")])
        if target:
            try:
                if Path(target).suffix.lower()!=".txt":
                    raise ValueError("Choose a .txt file.")
                with open(target,"x",encoding="utf-8-sig") as f:
                    f.write(text.get("1.0","end-1c"))
                status.configure(text="Report saved")
            except FileExistsError:
                messagebox.showerror("Lanes","Choose a new name to keep the existing report.")
            except (OSError,ValueError) as e:
                messagebox.showerror("Lanes",str(e))
    save=ttk.Button(bottom,text="Save report",command=export)
    save.pack(side="right")
    again=ttk.Button(bottom,text="Scan again",command=start)
    again.pack(side="right",padx=8)
    start()
    root.mainloop()

