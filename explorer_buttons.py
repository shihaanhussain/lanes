"""Optional Explorer side button actions. No input synthesis, logging or DLL injection."""
import ctypes as c
from ctypes import wintypes as w

SLOTS=(41,42)
DOWN,UP=0x20b,0x20c
class Event(c.Structure):
    _fields_=[("pt",w.POINT),("data",w.DWORD),("flags",w.DWORD),
              ("time",w.DWORD),("extra",c.c_size_t)]

class Buttons:
    def __init__(self,dispatch):
        self.enabled=set()
        self.held={}
        self.dispatch=dispatch

    def process(self,message,event,scope):
        if message not in (DOWN,UP) or event.flags&3:
            return False
        slot=40+(event.data>>16)
        if slot not in self.enabled:
            return False
        if message==DOWN:
            self.held.pop(slot,None)
            window=scope(event.pt)
            if window:
                self.held[slot]=window
                return True
        else:
            prior=self.held.pop(slot,None)
            if prior and scope(event.pt)==prior:
                self.dispatch(slot)
                return True
        return False

class ExplorerButtons(Buttons):
    def __init__(self,dispatch):
        super().__init__(dispatch)
        u=c.WinDLL("user32",use_last_error=True)
        self.u=u
        def api(name,result,*args):
            f=getattr(u,name)
            f.argtypes=args
            f.restype=result
        proc=c.WINFUNCTYPE(c.c_ssize_t,c.c_int,c.c_size_t,c.c_ssize_t)
        api("GetForegroundWindow",w.HWND)
        api("GetShellWindow",w.HWND)
        api("WindowFromPoint",w.HWND,w.POINT)
        api("GetAncestor",w.HWND,w.HWND,w.UINT)
        api("GetClassNameW",c.c_int,w.HWND,w.LPWSTR,c.c_int)
        api("GetWindowThreadProcessId",w.DWORD,w.HWND,c.POINTER(w.DWORD))
        api("SetWindowsHookExW",w.HANDLE,c.c_int,proc,w.HINSTANCE,w.DWORD)
        api("UnhookWindowsHookEx",w.BOOL,w.HANDLE)
        api("CallNextHookEx",c.c_ssize_t,w.HANDLE,c.c_int,c.c_size_t,c.c_ssize_t)
        self.proc=proc(self.callback)
        self.handle=None

    def scope(self,point):
        u=self.u
        window=u.GetForegroundWindow()
        if not window or u.GetAncestor(u.WindowFromPoint(point),2)!=window:
            return None
        name=c.create_unicode_buffer(128)
        u.GetClassNameW(window,name,len(name))
        if name.value not in ("CabinetWClass","ExploreWClass"):
            return None
        shell=w.DWORD()
        owner=w.DWORD()
        u.GetWindowThreadProcessId(u.GetShellWindow(),c.byref(shell))
        u.GetWindowThreadProcessId(window,c.byref(owner))
        return window if owner.value and owner.value==shell.value else None

    def callback(self,code,msg,address):
        if code==0 and msg in (DOWN,UP) and address:
            try:
                if self.process(msg,Event.from_address(address),self.scope):
                    return 1
            except Exception:
                pass
        return self.u.CallNextHookEx(None,code,msg,address)

    def enable(self,slot):
        if slot not in SLOTS:
            raise ValueError("Invalid side button.")
        if not self.handle:
            self.handle=self.u.SetWindowsHookExW(14,self.proc,None,0)
            if not self.handle:
                return False
        self.enabled.add(slot)
        return True

    def disable(self,slot):
        if self.handle and self.enabled=={slot}:
            if not self.u.UnhookWindowsHookEx(self.handle):
                raise RuntimeError("Could not release the Explorer shortcut. Restart Lanes.")
            self.handle=None
        self.enabled.discard(slot)
        self.held.pop(slot,None)
