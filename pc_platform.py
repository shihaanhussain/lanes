"""Hardware classification, optional local sensor providers and Windows sleep requests."""
import ctypes, functools, threading, time, subprocess, math
import system_tools

def classify(codes,pc_type):
    names={3:"Desktop",4:"Low-profile desktop",5:"Desktop",6:"Mini tower",7:"Tower",
           8:"Portable",9:"Laptop",10:"Notebook",11:"Handheld",14:"Notebook",15:"Desktop",
           16:"Desktop",17:"Server",23:"Rack server",24:"Sealed PC",30:"Tablet",31:"Convertible",
           32:"Detachable",35:"Mini PC",36:"Stick PC",13:"All-in-one"}
    for code in codes:
        if code in names:
            return names[code],code in (8,9,10,11,14,30,31,32)
    return {1:("Desktop",False),2:("Portable",True),3:("Workstation",False),
            4:("Server",False),5:("Server",False),7:("Server",False),
            8:("Tablet",True)}.get(pc_type,("PC",None))

@functools.lru_cache(maxsize=1)
def chassis():
    try:
        data=system_tools.ps("""
$codes=@(Get-CimInstance Win32_SystemEnclosure -ErrorAction SilentlyContinue | ForEach-Object {$_.ChassisTypes})
$pc=Get-CimInstance Win32_ComputerSystem -ErrorAction SilentlyContinue
@{codes=$codes;pc=[int]$pc.PCSystemTypeEx} | ConvertTo-Json -Compress
""",timeout=8)
        return classify(data["codes"],data["pc"])
    except (OSError,RuntimeError,ValueError,KeyError,TypeError,subprocess.TimeoutExpired):
        return "PC",None

def sensor_rows(rows):
    bounds={"Fan":(0,30000,"RPM"),"Temperature":(-30,150,"°C"),
            "Voltage":(0,30,"V"),"Power":(0,2000,"W")}
    out={}
    for r in rows:
        key=r.get("SensorType")
        value=r.get("Value")
        if key not in bounds or type(value) not in (int,float) or not math.isfinite(value):
            continue
        lo,hi,unit=bounds[key]
        if not lo<=value<=hi:
            continue
        label=" ".join(str(r.get("Name") or key).split())[:60]
        if label in out:
            base=label
            n=2
            while label in out:
                label=f"{base} ({n})"
                n+=1
        out[label]=f"{value:.3f}".rstrip('0').rstrip('.')+" "+unit
        if len(out)>=64:
            break
    return out

def extra_sensors():
    try:
        rows=system_tools.ps(r"""
$found=@()
foreach ($provider in 'LibreHardwareMonitor','OpenHardwareMonitor') {
 try {
  $found=@(Get-CimInstance -Namespace "root\$provider" -ClassName Sensor -ErrorAction Stop |
    Where-Object { $_.SensorType -eq 'Fan' -or ($_.SensorType -in 'Temperature','Power','Voltage' -and $_.Parent -match 'mainboard|motherboard|superio|lpc|cpu|nuvoton|it87|chipset|/ram') } |
    Sort-Object @{Expression={$_.SensorType -ne 'Fan'}},Name |
    Select-Object -First 64 -Property Name,SensorType,Value)
  if($found.Count){break}
 } catch {}
}
ConvertTo-Json -InputObject $found -Compress -Depth 3
""",timeout=10)
        return sensor_rows(rows)
    except (OSError,RuntimeError,TypeError,ValueError,subprocess.TimeoutExpired):
        return {}

def native_awake(flags):
    return ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint32(flags))

class Awake:
    """An OS sleep request must be released by the same thread that made it."""
    def __init__(self,fn=native_awake):
        self.call=fn
        self.lock=threading.Lock()
        self.thread=None
        self.until=0
        self.screen=False

    def _hold(self,minutes,screen,started,stop,result):
        flags=0x80000001 | (2 if screen else 0)
        try:
            result.append(bool(self.call(flags)))
            started.set()
            if result[0]:
                stop.wait(minutes*60)
        finally:
            if result and result[0]:
                self.call(0x80000000)
            started.set()

    def update(self,minutes=None,screen=False):
        with self.lock:
            if minutes is not None:
                if type(minutes)!=int or minutes not in (0,15,30,60,120,240) or type(screen)!=bool:
                    raise ValueError("Choose a listed duration.")
                if self.thread and self.thread.is_alive():
                    self.stop.set()
                    self.thread.join(2)
                    if self.thread.is_alive():
                        raise RuntimeError("The previous timer is still stopping.")
                if minutes:
                    started=threading.Event()
                    self.stop=threading.Event()
                    result=[]
                    self.thread=threading.Thread(target=self._hold,args=(minutes,screen,started,self.stop,result),daemon=True)
                    self.thread.start()
                    if not started.wait(3) or not result or not result[0]:
                        self.stop.set()
                        raise RuntimeError("Windows did not accept the sleep request.")
                    self.until=time.monotonic()+minutes*60
                    self.screen=screen
            remaining=max(0,math.ceil(self.until-time.monotonic())) if self.thread and self.thread.is_alive() else 0
            return dict(seconds=remaining,screen=bool(remaining and self.screen))

awake=Awake()
