"""Windows lighting and BLE leases. The worker owns all WinRT objects until release."""
import re, threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
import quick
import mouse_guard

_pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="LanesDevices")
_links={}
_lights={}
_pending_lights=set()
_guard=threading.Lock()

def worker(fn,args):
    import asyncio
    from winrt.runtime import init_apartment,ApartmentType
    if not getattr(threading.current_thread(),"lanes_ready",False):
        init_apartment(ApartmentType.MULTI_THREADED)
        threading.current_thread().lanes_ready=True
    async def run():
        return await asyncio.wait_for(fn(*args),20)
    return asyncio.run(run())

def request(fn,*args):
    return _pool.submit(worker,fn,args).result()

def active(key):
    with _guard:
        return key in _links

def drop(key):
    with _guard:
        s=_links.pop(key,None)
    if s is not None:
        with suppress(Exception):
            s.maintain_connection=False
        with suppress(Exception):
            s.close()

async def reconnect(key,enable):
    from winrt.windows.devices.bluetooth import BluetoothLEDevice,BluetoothDeviceId
    from winrt.windows.devices.bluetooth.genericattributeprofile import GattSession
    from winrt.windows.devices.enumeration import DeviceInformation
    if type(enable) is not bool or not isinstance(key,str):
        raise ValueError("Choose a paired Bluetooth LE device.")
    if not enable:
        drop(key)
        return False
    selector=BluetoothLEDevice.get_device_selector_from_pairing_state(True)
    for device in await DeviceInformation.find_all_async(selector,[]):
        if not device.pairing.is_paired or quick.token(device.id)!=key:
            continue
        if active(key):
            return True
        session=await GattSession.from_device_id_async(BluetoothDeviceId.from_id(device.id))
        if session is None:
            raise RuntimeError("Windows could not open this Bluetooth device.")
        try:
            if not session.can_maintain_connection:
                raise RuntimeError("This device does not support automatic reconnection.")
            session.maintain_connection=True
            if not session.maintain_connection:
                raise RuntimeError("Reconnect request was declined.")
            with _guard:
                _links[key]=session
            return True
        except Exception:
            session.close()
            raise
    raise ValueError("Device no longer paired. Refresh Bluetooth.")

def _defer_release(key):
    import mode_devices
    _pending_lights.add(key)
    mode_devices.waiting.set()


def pending_lights():
    return bool(_pending_lights)


async def _retry_lights():
    for key in list(_pending_lights):
        release(key)


def retry_lights():
    if pending_lights():
        request(_retry_lights)


def release(key):
    lamp=_lights.get(key)
    if lamp is not None:
        try:
            mouse_guard.check()
        except mouse_guard.Blocked:
            _defer_release(key)
            raise
        lamp.is_enabled=False
        _lights.pop(key,None)
    _pending_lights.discard(key)


async def lighting(key=None,color=None):
    from winrt.windows.devices.lights import LampArray
    from winrt.windows.devices.enumeration import DeviceInformation
    from winrt.windows.ui import Color
    if key is not None and color is None:
        release(key)
    devices=await DeviceInformation.find_all_async(LampArray.get_device_selector(),[])
    visible={quick.token(d.id):d for d in devices}
    for old in list(_lights):
        if old not in visible:
            release(old)
    if color is not None:
        if not isinstance(color,str) or not re.fullmatch(r"#[0-9a-fA-F]{6}",color) or key not in visible:
            raise ValueError("Refresh lighting and select a device and color.")
        lamp=_lights.get(key) or await LampArray.from_id_async(visible[key].id)
        if lamp is None:
            raise RuntimeError("Check Dynamic Lighting permissions in Windows.")
        mouse_guard.check()
        try:
            lamp.is_enabled=True
            _lights[key]=lamp
            if not lamp.is_available or not lamp.is_connected:
                raise RuntimeError("Check device access and app priority in Windows Dynamic Lighting.")
            mouse_guard.check()
            lamp.set_color(Color(255,*bytes.fromhex(color[1:])))
            _pending_lights.discard(key)
        except mouse_guard.Blocked:
            _defer_release(key)
            raise
        except Exception:
            with suppress(Exception):
                release(key)
            raise
    return [dict(id=k,name=d.name or "RGB device",held=k in _lights) for k,d in visible.items()]

async def cleanup():
    for k in list(_lights):
        with suppress(Exception):
            release(k)
    for k in list(_links):
        drop(k)

def shutdown():
    if _lights or _links:
        with suppress(Exception):
            _pool.submit(worker,cleanup,()).result(timeout=2)

