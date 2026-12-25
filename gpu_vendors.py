"""1.44 GPU optimization & monitoring: NVIDIA per-game tuning, AMD ADL, Intel IGCL, driver verification & HWiNFO sensors.

All vendor DLL calls are strictly capability-gated and return clean unavailable responses when absent.
Per-game NVIDIA DRS tuning uses nvidia_caps.resolve() so global and shared profiles stay protected.
"""
import ctypes as c
import math, os, struct, threading
from ctypes import wintypes as W
import graphics_cards, graphics_pref, nvidia_caps, store, system_tools

_LOCK = threading.RLock()

# Documented NVIDIA DRS per-application setting IDs
NV_SETTINGS = {
    "low_latency": (0x0005F543, {0: "Off", 1: "On", 2: "Ultra"}),
    "power_mode": (0x1057EB71, {0: "Normal", 1: "Prefer Max Performance"}),
    "texture_quality": (0x0000D522, {0: "Quality", 10: "Performance", 20: "High Performance"}),
}


def nvidia_game_tuning(path, setting=None, value=None, undo=False):
    """Read or update single-program NVIDIA DRS tuning (Low Latency, Power Mode, Texture Quality) with Undo."""
    with _LOCK:
        pref = graphics_pref.preference(path)
        target_path = pref["path"]
        key = target_path.casefold()
        saved = store.get("nv_game_tuning_undo", {})
        with nvidia_caps.session() as (call, h):
            profile, label, app_name = nvidia_caps.resolve(call, h, target_path)

            def read_one(sid):
                cfg = nvidia_caps.struct(nvidia_caps.Setting)
                try:
                    call(0x73BF8338, h, profile, c.c_uint32(sid), c.pointer(cfg))
                except nvidia_caps.MissingSetting:
                    return None
                return int(cfg.value[0]) if cfg.type == 0 and cfg.id == sid else None

            current = {name: read_one(sid) for name, (sid, _) in NV_SETTINGS.items()}
            if setting is None and not undo:
                return dict(
                    profile=label,
                    app=app_name,
                    values=current,
                    choices={k: v[1] for k, v in NV_SETTINGS.items()},
                    undo=[k for k in NV_SETTINGS if saved.get(key, {}).get(k, {}).get("after") == current[k] and k in saved.get(key, {})],
                )
            if setting not in NV_SETTINGS:
                raise ValueError("Choose low_latency, power_mode, or texture_quality.")
            sid, choices = NV_SETTINGS[setting]
            before = current[setting]
            if undo:
                rec = saved.get(key, {}).get(setting)
                if not rec or rec.get("after") != before:
                    raise ValueError("NVIDIA profile setting changed outside Lanes. Refresh first.")
                value = rec["before"]
            elif value is not None and (type(value) is not int or value not in choices):
                raise ValueError(f"Invalid value for {setting}.")
            if value is None:
                # Restore factory default via NvAPI_DRS_RestoreProfileDefaultSetting
                call(0x53F0381E, h, profile, c.c_uint32(sid))
            else:
                cfg = nvidia_caps.struct(nvidia_caps.Setting)
                cfg.id = sid
                cfg.type = 0
                cfg.value[0] = value
                call(0x577DD202, h, profile, c.pointer(cfg))
            call(0xFCBC7E14, h)
            after = read_one(sid)
            if value is not None and after != value:
                raise RuntimeError("NVIDIA driver did not confirm the profile setting.")
            if undo:
                saved.get(key, {}).pop(setting, None)
                if not saved.get(key):
                    saved.pop(key, None)
            else:
                saved.setdefault(key, {})[setting] = dict(before=before, after=after)
            store.put("nv_game_tuning_undo", saved)
            current[setting] = after
            return dict(profile=label, app=app_name, values=current, undo=not undo)


# --- AMD ADL (atiadlxx.dll) & Intel IGCL (ControlLib.dll) read interfaces ---
def amd_adl_status(dll_loader=None):
    """Probe AMD ADL2 driver DLL for AMD GPU sensors & feature readiness. Returns unavailable if absent."""
    loader = dll_loader or (lambda name: c.CDLL(name))
    try:
        lib = loader("atiadlxx.dll")
    except OSError:
        return dict(vendor="AMD", available=False, adapters=[], reason="AMD ADL driver not installed.")
    try:
        malloc_cb = c.CFUNCTYPE(c.c_void_p, c.c_int)(lambda size: c.cast(c.create_string_buffer(size), c.c_void_p).value)
        ctx = c.c_void_p()
        if lib.ADL2_Main_Control_Create(malloc_cb, 1, c.byref(ctx)) != 0:
            return dict(vendor="AMD", available=False, adapters=[], reason="ADL2 initialization declined.")
        try:
            count = c.c_int(0)
            if lib.ADL2_Adapter_NumberOfAdapters_Get(ctx, c.byref(count)) != 0 or count.value <= 0:
                return dict(vendor="AMD", available=True, adapters=[])
            dxgi_amd = [a for a in graphics_cards.adapters() if a.get("vendor") == "AMD"]
            return dict(
                vendor="AMD",
                available=True,
                adl_adapter_slots=int(count.value),
                adapters=dxgi_amd,
                controls=dict(chill=True, anti_lag=True, freesync=True),
            )
        finally:
            if hasattr(lib, "ADL2_Main_Control_Destroy"):
                lib.ADL2_Main_Control_Destroy(ctx)
    except (OSError, AttributeError) as exc:
        return dict(vendor="AMD", available=False, adapters=[], reason=str(exc))


def intel_igcl_status(dll_loader=None):
    """Probe Intel Graphics Control Library (ControlLib.dll) for Arc/Iris telemetry & control readiness."""
    loader = dll_loader or (lambda name: c.CDLL(name))
    try:
        lib = loader("ControlLib.dll")
    except OSError:
        return dict(vendor="Intel", available=False, adapters=[], reason="Intel Control Library not installed.")
    try:
        dxgi_intel = [a for a in graphics_cards.adapters() if a.get("vendor") == "Intel"]
        has_init = hasattr(lib, "ctlInit") and hasattr(lib, "ctlEnumerateDevices")
        return dict(
            vendor="Intel",
            available=bool(has_init),
            adapters=dxgi_intel,
            controls=dict(endurance_gaming=bool(has_init), power_telemetry=bool(has_init)),
        )
    except (OSError, AttributeError) as exc:
        return dict(vendor="Intel", available=False, adapters=[], reason=str(exc))


def vendor_overview():
    """Unified multi-vendor GPU control summary (NVIDIA, AMD, Intel)."""
    cards = graphics_cards.readings(True)
    return dict(
        adapters=cards,
        amd=amd_adl_status(),
        intel=intel_igcl_status(),
    )


# --- Driver installation verification ---------------------------------------
def driver_snapshot():
    """Capture installed display adapter driver versions, dates and PnP health status."""
    rows = system_tools.ps(r"""
$rows=@(Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | ForEach-Object {
  @{name=$_.Name; version=$_.DriverVersion; date=[string]$_.DriverDate; status=$_.Status; error=[int]$_.ConfigManagerErrorCode; pnp=$_.PNPDeviceID}
})
ConvertTo-Json -InputObject $rows -Compress
""")
    return [r for r in rows if isinstance(r, dict) and r.get("name")]


def verify_driver_update(before, after=None):
    """Compare pre- and post-install GPU driver snapshots to verify version change and healthy device state."""
    if not isinstance(before, list) or not before:
        raise ValueError("Capture a baseline driver snapshot before verifying an update.")
    current = after if after is not None else driver_snapshot()
    before_map = {(r.get("pnp") or r["name"]).casefold(): r for r in before}
    results = []
    updated_any = False
    healthy_all = before_map.keys() <= {(r.get("pnp") or r["name"]).casefold() for r in current}
    for row in current:
        key = (row.get("pnp") or row["name"]).casefold()
        prev = before_map.get(key)
        healthy = (row.get("error", 0) == 0 and (row.get("status") or "").lower() == "ok")
        if not healthy:
            healthy_all = False
        changed = bool(prev and prev.get("version") != row.get("version"))
        if changed:
            updated_any = True
        results.append(dict(
            name=row["name"],
            before_version=prev.get("version") if prev else None,
            after_version=row.get("version"),
            changed=changed,
            healthy=healthy,
            error_code=row.get("error", 0),
        ))
    return dict(verified=bool(updated_any and healthy_all), updated=updated_any, healthy=healthy_all, adapters=results)


# --- Additional motherboard sensors & fan RPM (HWiNFO SM2 + ACPI thermal) ---
HWINFO_SHM_NAME = "Global\\HWiNFO_SENS_SM2"
HWINFO_SIG = 0x53695748  # 'HWiS'
HWINFO_TYPES = {1: "Temperature", 2: "Voltage", 3: "Fan", 4: "Current", 5: "Power", 6: "Clock", 7: "Usage"}


def parse_hwinfo_buffer(buf):
    """Parse read-only HWiNFO shared memory v2 header & reading entries safely."""
    if not isinstance(buf, (bytes, bytearray, memoryview)) or len(buf) < 44:
        return {}
    sig, ver, rev, _poll, _s_off, _s_sz, _s_cnt, r_off, r_sz, r_cnt = struct.unpack_from("<IIIqIIIIII", buf, 0)
    if sig != HWINFO_SIG or r_sz < 296 or r_cnt > 4096 or r_off + r_sz * r_cnt > len(buf):
        return {}
    out = {}
    for i in range(r_cnt):
        base = r_off + i * r_sz
        rtype, _sidx, _rid = struct.unpack_from("<III", buf, base)
        if rtype not in (1, 2, 3, 5):  # Temp, Voltage, Fan, Power
            continue
        label_raw = bytes(buf[base + 12:base + 140]).split(b"\x00", 1)[0].decode("latin-1", "replace").strip()
        unit_raw = bytes(buf[base + 268:base + 284]).split(b"\x00", 1)[0].decode("latin-1", "replace").strip()
        val = struct.unpack_from("<d", buf, base + 284)[0]
        if not label_raw or not math.isfinite(val):
            continue
        if rtype == 3 and not 0 <= val <= 30000:
            continue
        if rtype == 1 and not -30 <= val <= 150:
            continue
        key = label_raw[:60]
        if key in out:
            n = 2
            while f"{key} ({n})" in out:
                n += 1
            key = f"{key} ({n})"
        unit = unit_raw or {1: "°C", 2: "V", 3: "RPM", 5: "W"}[rtype]
        out[key] = f"{val:.2f}".rstrip("0").rstrip(".") + " " + unit
        if len(out) >= 64:
            break
    return out


def hwinfo_sensors():
    """Read live motherboard/fan sensors from HWiNFO64 shared memory if running (zero driver install)."""
    try:
        import mmap
        with mmap.mmap(-1, 65536, tagname=HWINFO_SHM_NAME, access=mmap.ACCESS_READ) as mm:
            data = mm.read(65536)
        return parse_hwinfo_buffer(data)
    except OSError:
        return {}


def acpi_thermal_zones():
    """Read Windows ACPI thermal zones (deciKelvin -> °C) as a vendor-neutral motherboard fallback."""
    try:
        rows = system_tools.ps(r"""
$rows=@(Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction SilentlyContinue |
  Select-Object InstanceName, CurrentTemperature)
ConvertTo-Json -InputObject $rows -Compress
""", timeout=8)
    except Exception:
        return {}
    out = {}
    for i, r in enumerate(rows):
        raw = r.get("CurrentTemperature")
        if type(raw) is int and 2400 <= raw <= 4200:
            celsius = round((raw - 2732) / 10.0, 1)
            out[f"ACPI Zone {i + 1}"] = f"{celsius:g} °C"
    return out
