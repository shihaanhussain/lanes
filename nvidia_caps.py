"""NVIDIA DRS frame limiter, only for pre-existing single-program profiles."""
import ctypes as c
from ctypes import c_uint32 as U,c_void_p as H
from pathlib import Path
import os,threading,contextlib
import store,graphics_pref,quick

Text=c.c_wchar*2048
FPS=0x10835002
_lock=threading.RLock()
class App(c.Structure):
    _fields_=[("version",U),("predefined",U),("name",Text),("title",Text),("launcher",Text)]
class Profile(c.Structure):
    _fields_=[("version",U),("name",Text),("support",U),("predefined",U),("apps",U),("settings",U)]
class Setting(c.Structure):
    _pack_=4
    _fields_=[("version",U),("name",Text),("id",U),("type",U),("location",U),("builtin",U),
              ("valid",U),("factory",U*1025),("value",U*1025)]

def struct(cls):
    return cls((1<<16)|c.sizeof(cls))

class MissingSetting(Exception):
    pass

class Driver:
    def __init__(self):
        self.lib=c.CDLL(str(Path(os.environ["SystemRoot"])/"System32"/"nvapi64.dll"))
        self.query=self.lib.nvapi_QueryInterface
        self.query.restype=H
        self.query.argtypes=[U]
        self.call(0x0150e828)
    def call(self,code,*args):
        ptr=self.query(code)
        if not ptr:
            raise RuntimeError("NVIDIA profile interface unavailable.")
        fn=c.CFUNCTYPE(c.c_int,*[type(item) for item in args])(ptr)
        status=fn(*args)
        if code==0x73bf8338 and status==-160:
            raise MissingSetting()
        if status!=0:
            raise RuntimeError(f"NVIDIA driver returned {status}. Check profile support or permissions.")

_driver=None
@contextlib.contextmanager
def session():
    global _driver
    if _driver is None:
        _driver=Driver()
    h=H()
    _driver.call(0x0694d52e,c.pointer(h))
    try:
        _driver.call(0x375dbd6b,h)
        yield _driver.call,h
    finally:
        _driver.call(0xdad9cff8,h)

def resolve(call,h,path):
    profile=H()
    app=struct(App)
    if len(path)>=2048:raise ValueError("Program path is too long.")
    try:
        call(0xeee566b2,h,c.cast(c.create_unicode_buffer(path,2048),c.c_wchar_p),c.pointer(profile),c.pointer(app))
    except RuntimeError as ex:
        raise ValueError("No matching NVIDIA app profile. Check the executable in NVIDIA Control Panel.") from ex
    if not profile:raise ValueError("No NVIDIA app profile.")
    for code in (0xda8466a0,0x617bff9f):
        global_profile=H()
        call(code,h,c.pointer(global_profile))
        if not global_profile or global_profile.value==profile.value:
            raise ValueError("Global NVIDIA profiles are protected.")
    info=struct(Profile)
    call(0x61cd6fd6,h,profile,c.pointer(info))
    if (info.apps!=1 or not info.name or app.launcher or
        app.name.casefold() not in (path.casefold(),Path(path).name.casefold())):
        raise ValueError("Shared, launcher or ambiguous profile. No changes allowed.")
    return profile,info.name,app.name

def read(call,h,path):
    profile,label,app=resolve(call,h,path)
    config=struct(Setting)
    try:
        call(0x73bf8338,h,profile,U(FPS),c.pointer(config))
    except MissingSetting:
        return profile,dict(profile=label,app=app,fps=None,location=3,default=True)
    if config.type!=0 or config.id!=FPS or config.location>3 or config.value[0]>1023:
        raise ValueError("Unsupported frame limiter format.")
    return profile,dict(profile=label,app=app,fps=config.value[0],location=config.location,
                        default=bool(config.builtin))

def snapshot(path):
    with session() as (call,h):
        return read(call,h,path)[1]

def update(path,before,target):
    with session() as (call,h):
        profile,state=read(call,h,path)
        if state!=before:
            raise ValueError("Driver profile changed. Check again.")
        if target is None:
            call(0xe4a26362,h,profile,U(FPS))
        else:
            config=struct(Setting)
            config.id=FPS
            config.value[0]=target
            call(0x577dd202,h,profile,c.pointer(config))
        call(0xfcbc7e14,h)
    return snapshot(path)

def identify(path,state):
    return quick.token(repr((path.casefold(),state["profile"],state["app"],state["fps"],state["location"],state["default"])))

def control(path,expected=None,limit=None,undo=False):
    with _lock:
        path=graphics_pref.preference(path)["path"]
        if type(undo)!=bool:
            raise ValueError("Select a profile action.")
        current=snapshot(path)
        key=path.casefold()
        log=store.get("nvidia_caps",{})
        saved=log.get(key)
        journal=store.get("cap_pending",{})
        pending=journal.get(key)
        if pending:
            prior=pending["before"]
            if (not pending["undo"] and prior["profile"]==current["profile"] and prior["app"]==current["app"]
                and current["location"]==0 and current["fps"]==pending["target"] and current!=prior):
                saved=log[key]=dict(before=prior,after=current)
                store.put("nvidia_caps",log)
            journal.pop(key,None)
            store.put("cap_pending",journal)
        if undo or limit is not None:
            if expected!=identify(path,current):
                raise ValueError("Refresh the NVIDIA profile first.")
            if undo:
                if not saved or saved["after"]!=current:
                    raise ValueError("The previous cap cannot be restored. Refresh first.")
                old=saved["before"]
                target=None if old["location"] or old["default"] else old["fps"]
            else:
                if type(limit)!=int or not (limit==0 or 20<=limit<=1000):
                    raise ValueError("Use 20 to 1000 FPS, or zero for off.")
                if limit==current["fps"]:
                    return dict(current,token=expected,undo=bool(saved and saved["after"]==current))
                target=limit
            journal=store.get("cap_pending",{})
            journal[key]=dict(before=current,target=target,undo=undo)
            store.put("cap_pending",journal)
            after=update(path,current,target)
            if (after["profile"]!=current["profile"] or after["app"]!=current["app"] or
                (target is not None and after["fps"]!=target) or
                (target is None and not (after["location"] or after["default"]))):
                raise RuntimeError("Driver readback differs. Check NVIDIA Control Panel.")
            if undo:
                log.pop(key,None)
            else:
                log[key]=dict(before=current,after=after)
            store.put("nvidia_caps",log)
            journal.pop(key,None)
            store.put("cap_pending",journal)
            current=after
            saved=log.get(key)
        return dict(current,token=identify(path,current),undo=bool(saved and saved["after"]==current))

