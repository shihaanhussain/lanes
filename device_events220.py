"""On-demand Windows device discovery for Automation Studio."""
import ctypes as C
from collections import Counter
from ctypes import wintypes as W
from functools import lru_cache
from hashlib import sha256
from threading import BoundedSemaphore

_LIMIT = 1024  # Maximum per device family; fail rather than return a partial snapshot.
_STUDIO_LIMIT = 3 * _LIMIT + 1  # USB, displays, audio and AC power
_NAME_LIMIT = 160
_ID_LIMIT = 200  # Windows MAX_DEVICE_ID_LEN, including the terminator.
_POWER_ID = "power:ac"
_HEADPHONE_WORDS = {"headphone", "headphones", "headset", "headsets", "earbud", "earbuds"}
_UNAVAILABLE = "Windows device discovery is unavailable."
# Reserve capacity for a retry if one driver call stalls, and for validation
# while a device chooser is refreshing. Never spawn workers in this provider.
_READING = BoundedSemaphore(2)


class _DeviceInfo(C.Structure):
    _fields_ = [("cbSize", W.DWORD), ("class_guid", C.c_ubyte * 16),
                ("devinst", W.DWORD), ("reserved", C.c_size_t)]


@lru_cache(maxsize=1)
def _setup_api():
    api = C.WinDLL("setupapi", use_last_error=True)
    info = C.POINTER(_DeviceInfo)
    api.SetupDiGetClassDevsW.argtypes = [C.c_void_p, W.LPCWSTR, W.HWND, W.DWORD]
    api.SetupDiGetClassDevsW.restype = W.HANDLE
    api.SetupDiEnumDeviceInfo.argtypes = [W.HANDLE, W.DWORD, info]
    api.SetupDiGetDeviceInstanceIdW.argtypes = [
        W.HANDLE, info, W.LPWSTR, W.DWORD, C.POINTER(W.DWORD)]
    api.SetupDiGetDeviceRegistryPropertyW.argtypes = [
        W.HANDLE, info, W.DWORD, C.POINTER(W.DWORD), C.c_void_p, W.DWORD, C.POINTER(W.DWORD)]
    api.SetupDiDestroyDeviceInfoList.argtypes = [W.HANDLE]
    for read in (api.SetupDiEnumDeviceInfo, api.SetupDiGetDeviceInstanceIdW,
                 api.SetupDiGetDeviceRegistryPropertyW, api.SetupDiDestroyDeviceInfoList):
        read.restype = W.BOOL
    return api


def _pnp_name(api, handle, info):
    for prop in (12, 0):  # SPDRP_FRIENDLYNAME, SPDRP_DEVICEDESC
        name = C.create_unicode_buffer(_NAME_LIMIT + 1)
        value_type = W.DWORD()
        if api.SetupDiGetDeviceRegistryPropertyW(
                handle, info, prop, C.byref(value_type), name, C.sizeof(name), None):
            if value_type.value == 1 and name.value:  # REG_SZ
                return name.value
        elif C.get_last_error() not in (13, 122):  # property absent or exceeds buffer
            raise RuntimeError(_UNAVAILABLE)
    return ""


def _present_devices(bus, usable):
    api = _setup_api()
    handle = api.SetupDiGetClassDevsW(None, bus, None, 0x02 | 0x04)  # PRESENT | ALLCLASSES
    if handle in (None, W.HANDLE(-1).value):
        raise RuntimeError(_UNAVAILABLE)
    try:
        rows = []
        for index in range(_LIMIT + 1):
            info = _DeviceInfo(cbSize=C.sizeof(_DeviceInfo))
            if not api.SetupDiEnumDeviceInfo(handle, index, C.byref(info)):
                if C.get_last_error() == 259:  # ERROR_NO_MORE_ITEMS
                    return rows
                raise RuntimeError(_UNAVAILABLE)
            if index == _LIMIT:
                raise RuntimeError(_UNAVAILABLE)
            instance = C.create_unicode_buffer(_ID_LIMIT)
            if not api.SetupDiGetDeviceInstanceIdW(handle, C.byref(info), instance, len(instance), None):
                raise RuntimeError(_UNAVAILABLE)
            if usable(instance.value.upper()):
                rows.append((instance.value, _pnp_name(api, handle, C.byref(info))))
    finally:
        api.SetupDiDestroyDeviceInfoList(handle)


def _usb_device(instance):
    parts = instance.split("\\")
    if len(parts) != 3 or parts[0] != "USB":
        return False
    # Use the physical VID/PID node. Composite MI_ interfaces and root hubs are separate nodes.
    vendor, sep, product = parts[1].partition("&")
    return (sep == "&" and vendor.startswith("VID_") and product.startswith("PID_")
            and len(vendor) == len(product) == 8
            and all(ch in "0123456789ABCDEF" for ch in vendor[4:] + product[4:]))


def _monitor_device(instance):
    return instance.startswith("DISPLAY\\")


def _audio_property(store, key, expected_type):
    value = store.GetValue(key)
    try:
        return value.GetValue() if value.vt == expected_type else None
    finally:
        value.clear()


_free_id = C.WinDLL("ole32").CoTaskMemFree
_free_id.argtypes = [C.c_void_p]
_free_id.restype = None


def _endpoint_id(device):
    # The high-level pycaw wrapper converts LPWSTR to str, losing the address.
    # Use comtypes' raw HRESULT method so we own and free the returned string.
    pointer = W.LPWSTR()
    try:
        device._IMMDevice__com_GetId(C.byref(pointer))
        if not pointer:
            raise RuntimeError(_UNAVAILABLE)
        return pointer.value
    finally:
        if pointer:
            _free_id(pointer)


def _headphones():
    from sound_modes import audio

    with audio() as utilities:
        from comtypes import GUID
        from pycaw.api.mmdeviceapi.depend import PROPERTYKEY

        form = PROPERTYKEY(GUID("{1DA5D803-D492-4EDD-8C23-E0C0FFEE7F0E}"), 0)
        name_key = PROPERTYKEY(GUID("{A45C254E-DF1C-4EFD-8020-67D146A850E0}"), 14)
        # A disabled endpoint may still be plugged in. Enabling it is not a connection.
        present = (1, 2)  # DEVICE_STATE_ACTIVE, DEVICE_STATE_DISABLED
        endpoints = utilities.GetDeviceEnumerator().EnumAudioEndpoints(0, present[0] | present[1])
        count = endpoints.GetCount()
        if not 0 <= count <= _LIMIT:
            raise RuntimeError(_UNAVAILABLE)
        rows = []
        for index in range(count):
            device = endpoints.Item(index)
            props = device.OpenPropertyStore(0)  # STGM_READ
            form_factor = _audio_property(props, form, 19)  # VT_UI4
            name = _label(_audio_property(props, name_key, 31))  # VT_LPWSTR
            words = "".join(ch if ch.isalpha() else " " for ch in name.casefold()).split()
            # Only use a name hint for absent or UnknownFormFactor metadata.
            if form_factor in (3, 5) or (form_factor in (None, 10) and _HEADPHONE_WORDS.intersection(words)):
                if device.GetState() not in present:
                    raise RuntimeError(_UNAVAILABLE)
                rows.append((_endpoint_id(device), name))
        return rows


def _charger_connected():
    from machine import _PowerStatus

    status = _PowerStatus()
    if not C.windll.kernel32.GetSystemPowerStatus(C.byref(status)) or status.BatteryFlag == 255:
        raise RuntimeError(_UNAVAILABLE)
    if status.BatteryFlag & 128:  # No system battery, typically a desktop.
        return False
    if status.ACLineStatus not in (0, 1):
        raise RuntimeError(_UNAVAILABLE)
    return status.ACLineStatus == 1


def _label(name):
    if type(name) is not str:
        return ""
    return " ".join("".join(ch if ch.isprintable() else " " for ch in name[:_NAME_LIMIT]).split())


def _add_rows(found, kind, title, rows):
    if type(rows) is not list or len(rows) > _LIMIT:
        raise RuntimeError(_UNAVAILABLE)
    for instance, name in rows:
        if (type(instance) is not str or not 0 < len(instance) < _ID_LIMIT
                or any(not 33 <= ord(ch) <= 126 for ch in instance)):
            raise RuntimeError(_UNAVAILABLE)
        # Names may change. The opaque ID depends only on the kind and case-insensitive Windows ID.
        digest = sha256(instance.upper().encode("ascii")).hexdigest()
        key = f"{kind}:{digest}"
        label = _label(name)
        label = f"{title} · {label}" if label else title
        found[key] = min(found.get(key, label), label)


def _discover():
    if not _READING.acquire(blocking=False):
        raise RuntimeError(_UNAVAILABLE)
    try:
        found = {}
        _add_rows(found, "usb", "USB", _present_devices("USB", _usb_device))
        _add_rows(found, "monitor", "Monitor", _present_devices("DISPLAY", _monitor_device))
        _add_rows(found, "headphones", "Headphones", _headphones())
        if _charger_connected():
            found[_POWER_ID] = "AC power (charger)"
        if len(found) > _STUDIO_LIMIT:
            raise OverflowError
        return found
    except OverflowError:
        raise RuntimeError("Device inventory exceeds the 3,073-device limit.") from None
    except Exception:
        # A driver failure is not an empty or partial inventory. Keep raw IDs out of errors.
        raise RuntimeError(_UNAVAILABLE) from None
    finally:
        _READING.release()


def snapshot() -> set[str]:
    """Return current stable IDs. Raise if a complete reading cannot be made."""
    return set(_discover())


def choices() -> list[dict]:
    """Return the current trigger IDs and their display labels."""
    found = {key: label[:_NAME_LIMIT].rstrip() for key, label in _discover().items()}
    counts = Counter(label.casefold() for label in found.values())
    # Reserve literal names first, including names that look like generated suffixes.
    used = set(counts)
    rows = []
    for key, label in sorted(found.items(), key=lambda row: (row[1].casefold(), row[0])):
        if counts[label.casefold()] > 1:
            token = key.split(":")[1][:8]
            index = 1
            while True:
                suffix = f" ({token})" if index == 1 else f" ({token}-{index})"
                candidate = label[:_NAME_LIMIT - len(suffix)].rstrip() + suffix
                if candidate.casefold() not in used:
                    label = candidate
                    used.add(label.casefold())
                    break
                index += 1
        rows.append({"id": key, "label": label})
    return rows
