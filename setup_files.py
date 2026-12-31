"""Stage complete files before replacement. Restore prior copies on setup failure."""
import hashlib, os, shutil, tempfile, uuid, winreg
from pathlib import Path
from contextlib import ExitStack,contextmanager


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").digest()


def register(subkey,values):
    saved={}
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,subkey) as k:
        try:
            for name,value in values.items():
                try:
                    saved[name]=winreg.QueryValueEx(k,name)
                except FileNotFoundError:
                    saved[name]=None
                winreg.SetValueEx(k,name,0,winreg.REG_SZ if isinstance(value,str) else winreg.REG_DWORD,value)
        except BaseException:  # Roll back even on Ctrl+C, then propagate the interruption.
            for name,old in reversed(saved.items()):
                try:
                    if old is None:
                        winreg.DeleteValue(k,name)
                    else:
                        winreg.SetValueEx(k,name,0,old[1],old[0])
                except OSError:
                    pass
            raise


@contextmanager
def transaction(target):
    import ctypes as c
    from ctypes import wintypes as w
    kernel=_kernel()
    create=kernel.CreateMutexW
    create.argtypes=[c.c_void_p,w.BOOL,w.LPCWSTR]
    create.restype=w.HANDLE
    handle=create(None,False,_event_name(target,"setup"))
    if not handle:
        raise OSError("Could not start the installation transaction.")
    try:
        if kernel.WaitForSingleObject(handle,0) not in (0,128):
            raise OSError("Another Lanes setup is updating this folder. Wait for it to finish and retry.")
        try:
            yield
        finally:
            kernel.ReleaseMutex(w.HANDLE(handle))
    finally:
        kernel.CloseHandle(handle)

def cleanup_retired(folder):
    import re
    for item in folder.glob(".lanes-retired-*.exe"):
        if re.fullmatch(r"\.lanes-retired-[0-9a-f]{32}\.exe",item.name) and not item.is_symlink():
            try:
                item.unlink()
            except OSError:
                pass

def verify_launch(exe):
    """Run only the startup probe, before committing the new install registration."""
    import subprocess
    try:
        result=subprocess.run([str(exe),"--verify-install"],cwd=exe.parent,
                              env={**os.environ,"PYINSTALLER_RESET_ENVIRONMENT":"1"},
                              creationflags=subprocess.CREATE_NO_WINDOW,timeout=45)
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise OSError(f"Windows could not start the installed app. Update cancelled. {exc}") from exc
    if result.returncode!=42:
        raise OSError("The installed executable failed its startup check. Update cancelled.")


def commit(payload,shortcuts,make_link,subkey,values,*,probe=False):
    with transaction(next(iter(payload))):
        _commit(payload,shortcuts,make_link,subkey,values,probe=probe)

def _commit(payload,shortcuts,make_link,subkey,values,*,probe=False):
    changed=[]
    staged={}
    with ExitStack() as stack:
        for dest,src in [*payload.items(),*((p,None) for p in shortcuts)]:
            dest.parent.mkdir(parents=True,exist_ok=True)
            if dest.is_symlink() or dest.exists() and not dest.is_file():
                raise OSError("Invalid installation target: "+str(dest))
            if src is not None and dest.is_file() and (src.resolve()==dest.resolve() or digest(src)==digest(dest)):
                continue
            tmp=Path(stack.enter_context(tempfile.TemporaryDirectory(prefix=".lanes-",dir=dest.parent)))/dest.name
            if src is None:
                make_link(tmp)
                if not tmp.is_file() or not tmp.stat().st_size:
                    raise OSError("Windows did not create the shortcut.")
            else:
                shutil.copy2(src,tmp)
                if digest(src)!=digest(tmp):
                    raise OSError("The copy failed verification. Retry setup.")
            staged[dest]=tmp
        try:
            for dest,tmp in staged.items():
                backup=None
                if dest.exists():
                    backup=dest.with_name(".lanes-"+uuid.uuid4().hex+".bak")
                    shutil.copy2(dest,backup)
                # Record intent first. Only a successful os.replace consumes the staged file.
                changed.append((dest,backup,tmp))
                # Frozen apps reopen their executable for lazy imports during shutdown.
                if backup and dest.name.casefold()=="lanes.exe" and running(dest):
                    raise OSError("Lanes is still running. Quit Lanes and retry setup.")
                replace_file(tmp,dest)
            if probe:
                verify_launch(next(iter(payload)))
            register(subkey,values)
        except BaseException as exc:
            issues=[]
            for dest,backup,tmp in reversed(changed):
                try:
                    try:
                        tmp.stat()
                    except FileNotFoundError:
                        pass
                    else:
                        # A blocked swap left the original in place. Preserve its identity.
                        if backup and dest.exists():
                            backup.unlink(missing_ok=True)
                        continue
                    if backup:
                        replace_file(backup,dest)
                    else:
                        dest.unlink(missing_ok=True)
                except OSError:
                    issues.append(str(backup or dest))
            if issues:
                raise OSError("Setup failed. Check these recovery files: "+", ".join(issues)) from exc
            raise
        for _,backup,_ in changed:
            if backup:
                try:
                    backup.unlink(missing_ok=True)
                except OSError:
                    pass

# Per-session, per-executable, per-process handoff. Older builds have no listener.
def _event_name(exe,pid):
    key=hashlib.sha256(os.path.normcase(str(Path(exe).resolve())).encode("utf8")).hexdigest()[:24]
    return f"Local\\Lanes.Update.{key}.{pid}"

def _kernel():
    import ctypes as c
    from ctypes import wintypes as w
    k=c.WinDLL("kernel32",use_last_error=True)
    for name,ret,args in [
        ("CreateEventW",w.HANDLE,[c.c_void_p,w.BOOL,w.BOOL,w.LPCWSTR]),
        ("OpenEventW",w.HANDLE,[w.DWORD,w.BOOL,w.LPCWSTR]),
        ("WaitForSingleObject",w.DWORD,[w.HANDLE,w.DWORD]),
        ("SetEvent",w.BOOL,[w.HANDLE]),("CloseHandle",w.BOOL,[w.HANDLE])]:
        func=getattr(k,name)
        func.argtypes=args
        func.restype=ret
    return k

def listen_for_upgrade(exe,on_quit,stopping):
    k=_kernel()
    event=k.CreateEventW(None,False,False,_event_name(exe,os.getpid()))
    if not event:
        return
    try:
        while not stopping():
            result=k.WaitForSingleObject(event,1000)
            if result==0 and not stopping():
                on_quit()
                return
            if result!=258:
                return
    finally:
        k.CloseHandle(event)

def running(exe):
    import psutil
    found=[]
    for proc in psutil.process_iter(["name"]):
        if (proc.info["name"] or "").casefold()!=exe.name.casefold() or proc.pid==os.getpid():
            continue
        try:
            if Path(proc.exe()).resolve()==exe.resolve():
                found.append(proc.pid)
        except (psutil.Error,OSError,RuntimeError):
            continue
    return found

def request_quit(exe,pids):
    k=_kernel()
    sent=False
    for pid in pids:
        event=k.OpenEventW(2,False,_event_name(exe,pid))
        if event:
            try:
                sent=bool(k.SetEvent(event)) or sent
            finally:
                k.CloseHandle(event)
    return sent

def replace_file(src,dest):
    import time
    for attempt in range(13):
        try:
            os.replace(src,dest)
            return
        except PermissionError as exc:
            if getattr(exc,"winerror",None) not in (5,32,33) or attempt==12:
                raise PermissionError(f"Windows is blocking replacement of {dest.name}. Close the app and any other setup window, then retry. If this continues, check write access to {dest.parent}.") from exc
            time.sleep(0.25)
