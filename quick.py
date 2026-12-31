"""Quick actions using Windows radios, paired endpoints and the active DC power plan."""
import ctypes, hashlib, threading, os, subprocess, uuid, time
import battery, machine, store, tweaks, system_tools

_guard = threading.Lock()
_group = "de830923-a562-41af-a086-e3a2c6bad2da"
_threshold = "e69653ca-cf7f-4f05-aa73-cb833fa90ad4"


def guid(s):
    return ctypes.create_string_buffer(uuid.UUID(s).bytes_le)


def dc_value(plan):
    val = ctypes.c_uint32()
    if ctypes.windll.powrprof.PowerReadDCValueIndex(None,guid(plan),guid(_group),guid(_threshold),ctypes.byref(val)):
        return None
    return val.value if val.value<=100 else None


def charge():
    import power_policy
    b = power_policy.portable_battery()
    if not b:
        return None
    s=machine._PowerStatus()
    if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)):
        b["saving"]=bool(s.SystemStatusFlag)
    plan=tweaks.power_get()[0]
    b["threshold"]=dc_value(plan) if plan else None
    undo=store.get("saver_undo") or {}
    b["undo"]=bool(plan and undo.get("plan")==plan and b["threshold"]==undo.get("after"))
    return b


def set_saver(value,undo=False):
    with _guard:
        plan=tweaks.power_get()[0]
        import power_policy
        before=dc_value(plan) if plan and power_policy.portable_battery() else None
        if before is None:
            raise ValueError("Automatic energy saving is not supported on this plan.")
        if undo:
            prev=store.get("saver_undo") or {}
            if prev.get("plan")!=plan or prev.get("after")!=before:
                raise ValueError("The active plan or threshold changed. Refresh first.")
            value=prev["before"]
        if type(value) is not int or not 0<=value<=100:
            raise ValueError("Use a percentage from 0 to 100.")
        if value==before:
            return charge()
        if not undo:
            store.put("saver_undo",dict(plan=plan,before=before,after=value))
        def update(n):
            if tweaks.power_get()[0]!=plan:
                return False
            err=ctypes.windll.powrprof.PowerWriteDCValueIndex(None,guid(plan),guid(_group),guid(_threshold),n)
            return not err and tweaks.power_get()[0]==plan and tweaks.power_set(plan) and dc_value(plan)==n
        if not update(value):
            if dc_value(plan)==value:  # back on its own plan, even when another plan is the active one by now
                ctypes.windll.powrprof.PowerWriteDCValueIndex(None,guid(plan),guid(_group),guid(_threshold),before)
                if tweaks.power_get()[0]==plan:
                    tweaks.power_set(plan)
            raise RuntimeError("Windows could not confirm the threshold. Check Power & battery.")
        if undo:
            store.delete("saver_undo")
        return charge()


def token(s):
    return hashlib.sha256(s.encode("utf8")).hexdigest()[:24]


async def radios(kind=None,enable=None):
    import asyncio
    from winrt.windows.devices.radios import Radio,RadioAccessStatus,RadioKind,RadioState
    data={}
    for r in await Radio.get_radios_async():
        key={RadioKind.WI_FI:"wifi",RadioKind.BLUETOOTH:"bluetooth"}.get(r.kind)
        if not key or key in data:
            continue
        if key==kind and (r.state==RadioState.ON)!=enable:
            if type(enable) is not bool or await Radio.request_access_async()!=RadioAccessStatus.ALLOWED:
                raise RuntimeError("Windows denied radio access. Use Windows settings.")
            desired=RadioState.ON if enable else RadioState.OFF
            if await r.set_state_async(desired)!=RadioAccessStatus.ALLOWED:
                raise RuntimeError("The radio is managed by Windows.")
            for _ in range(10):
                if r.state==desired:
                    break
                await asyncio.sleep(.2)
            if r.state!=desired:
                raise RuntimeError("The radio did not confirm the new state.")
        data[key]=r.state.name.lower()
    return data


async def paired(remove=None):
    from winrt.windows.devices.bluetooth import BluetoothDevice,BluetoothLEDevice
    from winrt.windows.devices.enumeration import DeviceInformation,DeviceUnpairingResultStatus
    found={}
    for cls,label in [(BluetoothDevice,"Classic"),(BluetoothLEDevice,"LE")]:
        query=cls.get_device_selector_from_pairing_state(True)
        for d in await DeviceInformation.find_all_async(query,["System.Devices.Aep.IsConnected","System.Devices.BatteryLife"]):
            if not d.pairing.is_paired:
                continue
            key=token(d.id)
            if remove==key:
                result=await d.pairing.unpair_async()
                if result.status not in (DeviceUnpairingResultStatus.UNPAIRED,DeviceUnpairingResultStatus.ALREADY_UNPAIRED):
                    raise RuntimeError("Windows could not remove the device. Try Bluetooth settings.")
                return await paired()
            try:
                connected=bool(d.properties["System.Devices.Aep.IsConnected"])
            except Exception:
                connected=None
            try:
                level=d.properties["System.Devices.BatteryLife"]
                level=getattr(level,"value",level)
                if type(level) is not int or not 0<=level<=100:
                    level=None
            except Exception:
                level=None
            found[key]=dict(id=key,battery=level,name=d.name or "Bluetooth device",kind=label,connected=connected)
    if remove:
        raise ValueError("This device is no longer paired. Refresh the list.")
    return sorted(found.values(),key=lambda x:x["name"].lower())


def _radio_worker(coro):
    import asyncio
    from winrt.runtime import init_apartment,uninit_apartment,ApartmentType
    init_apartment(ApartmentType.MULTI_THREADED)
    try:
        return asyncio.run(asyncio.wait_for(coro,25))
    finally:
        uninit_apartment()


def run(coro):
    import asyncio
    from winrt.runtime import init_apartment,uninit_apartment
    from winrt.runtime import ApartmentType
    try:
        init_apartment(ApartmentType.MULTI_THREADED)
    except OSError as exc:
        if getattr(exc,"winerror",None)!=-2147417850:
            coro.close()
            raise
        # Windows Core Audio may have already initialized this thread as STA.
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=1) as worker:
            return worker.submit(_radio_worker,coro).result()
    try:
        return asyncio.run(asyncio.wait_for(coro,25))
    finally:
        uninit_apartment()


async def dashboard_status():
    try:
        state=await radios()
    except Exception:
        state={}
    if state.get("wifi")=="off":
        state["link"]="Off"
    else:
        try:
            rows=await wifi_profiles()
            state["link"]="Connected" if any(p["active"] for p in rows) else (
                "Not connected" if state.get("wifi")=="on" else "Manage")
        except Exception:
            state["link"]="Status unavailable"
    return state


def wifi():
    return run(wifi_profiles())


async def wifi_profiles():
    from winrt.windows.networking.connectivity import NetworkInformation
    profiles=[]
    for p in NetworkInformation.get_connection_profiles():
        if p.is_wlan_connection_profile:
            profiles.append(dict(name=p.profile_name,active=p.get_network_connectivity_level().value>0))
    return profiles


def connect(name):
    if not name or name not in [d["name"] for d in wifi()]:
        raise ValueError("Select a saved Wi-Fi network.")
    r=subprocess.run([str(system_tools.SYSTEM/"netsh.exe"),"wlan","connect","name="+name],
                     capture_output=True,timeout=12,creationflags=subprocess.CREATE_NO_WINDOW)
    if not r.returncode:
        for _ in range(12):
            time.sleep(.5)
            if any(p["active"] and p["name"]==name for p in wifi()):
                return True
    return False


def native(key):
    if key in ("speakers","microphones"):
        subprocess.Popen([str(system_tools.SYSTEM/"control.exe"),"mmsys.cpl,,%d"%int(key=="microphones")])
        return
    if key=="eject":
        subprocess.Popen([str(system_tools.SYSTEM/"rundll32.exe"),"shell32.dll,Control_RunDLL","hotplug.dll"])
        return
    actions={"manager":"devmgmt.msc","optional":"ms-settings:windowsupdate-optionalupdates","networks":"ms-availablenetworks:","bluetooth":"ms-settings:bluetooth","wifi":"ms-settings:network-wifi",
             "known":"ms-settings:network-wifisettings","power":"ms-settings:powersleep","airplane":"ms-settings:network-airplanemode",
             "vpn":"ms-settings:network-vpn","hotspot":"ms-settings:network-mobilehotspot","display":"ms-settings:display",
             "night":"ms-settings:nightlight","notice":"ms-settings:notifications","focus":"ms-settings:quiethours",
             "date":"ms-settings:dateandtime","access":"ms-settings:easeofaccess","sound":"ms-settings:sound",
             "mixer":"ms-settings:apps-volume","printers":"ms-settings:printers","devices":"ms-settings:connecteddevices",
             "project":str(system_tools.SYSTEM/"DisplaySwitch.exe"),"pair":str(system_tools.SYSTEM/"DevicePairingWizard.exe"),
             "security":"windowsdefender:","updates":"ms-settings:windowsupdate","taskbar":"ms-settings:taskbar"}
    try:
        os.startfile(actions[key])
    except OSError:
        if key not in ("networks","pair"):
            raise
        os.startfile(actions["wifi" if key=="networks" else "bluetooth"])

def change_threshold(plan, value):
    if tweaks.power_get()[0]!=plan:
        return False
    err=ctypes.windll.powrprof.PowerWriteDCValueIndex(None,guid(plan),guid(_group),guid(_threshold),value)
    return not err and tweaks.power_get()[0]==plan and tweaks.power_set(plan) and dc_value(plan)==value


def mode_saver(rec,keep):
    import power_policy
    if not power_policy.portable_battery():
        return
    with _guard:
        plan=tweaks.power_get()[0]
        old=dc_value(plan) if plan else None
        if old is None or old==100:
            return
        rec["energy_saver"]={"plan":plan,"old":old}
        keep()
        if not change_threshold(plan,100):
            restore_saver(rec["energy_saver"])


def restore_saver(item):
    plan=item["plan"]
    old=item["old"]
    if type(old) is not int or not 0<=old<=100:
        return False
    current=dc_value(plan)
    if current!=100:
        return current is not None
    if tweaks.power_get()[0]==plan:
        return change_threshold(plan,old)
    err=ctypes.windll.powrprof.PowerWriteDCValueIndex(None,guid(plan),guid(_group),guid(_threshold),old)
    return not err and dc_value(plan)==old


async def media(action=None, expected=None):
    """Use only Windows' current media session. No titles or listening history are persisted."""
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    try:
        manager = await Manager.request_async()
        session = manager.get_current_session() if manager is not None else None
        return await media_session(session, action, expected)
    except OSError:
        # A player can disappear even while WinRT is returning the manager.
        # A command might already have reached the player. Never replay it.
        if action is not None:
            raise
        return {"available":False}


async def media_art(expected):
    """The picture of what's playing, as a data address, or None. Read from Windows; nothing is kept or sent."""
    try:
        return await _media_art(expected)
    except OSError:
        return None


async def _media_art(expected):
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    manager = await Manager.request_async()
    session = manager.get_current_session() if manager is not None else None
    if session is None or token(session.source_app_user_model_id) != expected:
        return None
    props = await session.try_get_media_properties_async()
    if not props or not props.thumbnail:
        return None
    from winrt.windows.storage.streams import DataReader
    stream = await props.thumbnail.open_read_async()
    if not 0 < stream.size <= 4_000_000:
        return None
    reader = DataReader(stream.get_input_stream_at(0))
    await reader.load_async(stream.size)
    data = bytearray(stream.size)
    reader.read_bytes(data)
    return picture_url(bytes(data))


def picture_url(data):
    """Only real pictures, told by their first bytes: the player says what it likes about the type."""
    import base64
    kind = "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "jpeg" if data[:3] == b"\xff\xd8\xff" else \
        "webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else None
    return f"data:image/{kind};base64," + base64.b64encode(data).decode() if kind else None


async def media_session(session, action=None, expected=None):
    if session is None:
        return {"available":False}
    source = token(session.source_app_user_model_id)
    info = session.get_playback_info()
    if info is None:
        return {"available":False}
    c = info.controls
    if c is None:
        return {"available":False}
    toggle = c.is_play_pause_toggle_enabled
    methods = {"previous":(c.is_previous_enabled,session.try_skip_previous_async),
               "next":(c.is_next_enabled,session.try_skip_next_async)}
    playing = info.playback_status.name == "PLAYING"
    if playing:
        methods["pause"]=(c.is_pause_enabled or toggle,session.try_pause_async if c.is_pause_enabled else session.try_toggle_play_pause_async)
    else:
        methods["play"]=(c.is_play_enabled or toggle,session.try_play_async if c.is_play_enabled else session.try_toggle_play_pause_async)
    if action is not None:
        if source != expected or action not in methods or not methods[action][0]:
            raise ValueError("The player changed or this command is unavailable. Refresh and retry.")
        if not await methods[action][1]():
            raise RuntimeError("The player declined this command.")
        return {"accepted":True}
    props = await session.try_get_media_properties_async()
    return {"available":True,"source":source,"title":(props.title if props else "") or "Windows media",
            "artist":props.artist if props else "", "playing":playing,
            "actions":[name for name,(enabled,_) in methods.items() if enabled]}

def bar_message(new=None):
    from ctypes import wintypes as w
    class Data(ctypes.Structure):
        _fields_=[("size",w.DWORD),("hwnd",w.HWND),("msg",w.UINT),("edge",w.UINT),
                  ("rect",w.RECT),("value",ctypes.c_ssize_t)]
    find=ctypes.WinDLL("user32").FindWindowW
    find.restype=w.HWND
    hwnd=find("Shell_TrayWnd",None)
    if not hwnd:
        raise RuntimeError("Windows taskbar unavailable.")
    send=ctypes.WinDLL("shell32").SHAppBarMessage
    send.restype=ctypes.c_size_t
    data=Data(ctypes.sizeof(Data),hwnd)
    if new is not None:
        data.value=new
        if not send(10,ctypes.byref(data)):
            raise RuntimeError("Windows declined taskbar change.")
    return send(4,ctypes.byref(data))

def taskbar(expected=None):
    with _guard:
        original=bar_message()
        if original not in (0,1,2,3):
            raise RuntimeError("Taskbar state unknown.")
        if expected is None:
            return bool(original&1)
        if type(expected)!=bool or expected!=bool(original&1):
            raise ValueError("Taskbar changed. Refresh before switching.")
        wanted=original^1
        bar_message(wanted)
        for i in range(8):
            if bool(bar_message()&1)!=expected:
                return not expected
            time.sleep(.1)
        raise RuntimeError("Windows did not confirm the taskbar change.")
