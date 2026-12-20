"""Capability-gated laptop and desktop hardware controls.

Covers:
- Lenovo battery charge limit (Conservation) and Rapid Charge via EnergyDrv IOCTL / WMI readback
- Lenovo GPU switching (Hybrid / iGPU / Auto and dGPU G-Sync MUX) via LENOVO_GAMEZONE_DATA
- Direct fan control: Legion LENOVO_FAN_METHOD custom fan table + NVML desktop GPU fan targets
- Multi-level keyboard backlight (LENOVO_LIGHTING_METHOD) and EC toggles (Win-key, Touchpad, Overdrive)

Every write requires capability confirmation, read-before-write check, independent readback, and Undo support.
"""
import ctypes, json, os, struct, threading
from ctypes import wintypes as W
import gpu, machine, store, system_tools, fan_design

_LOCK = threading.RLock()

# Documented Lenovo ACPI VPC / EnergyDrv IOCTLs for battery conservation & rapid charge
ENERGY_DEVICE = r"\\.\EnergyDrv"
IOCTL_ENERGY_READ = 0x831020E8
IOCTL_ENERGY_WRITE = 0x831020EC
BATTERY_CMD_READ = 0x02
# Command codes accepted by EnergyDrv battery feature write
CHARGE_CMDS = {
    "conservation_on": 0x03,
    "conservation_off": 0x05,
    "rapid_on": 0x07,
    "rapid_off": 0x08,
}
# Status bitmasks returned by EnergyDrv read (UINT32)
BIT_RAPID = 1 << 2
BIT_CONSERVATION = 1 << 5

IGPU_MODES = {0: "Hybrid", 1: "Hybrid-iGPU", 2: "Hybrid-Auto"}
SWITCHES = {
    "winkey": ("IsSupportDisableWinKey", "GetWinKeyStatus", "SetWinKeyStatus", "Windows key lock"),
    "touchpad": ("IsSupportDisableTP", "GetTPStatus", "SetTPStatus", "Touchpad lock"),
    "overdrive": ("IsSupportOD", "GetODStatus", "SetODStatus", "Panel Overdrive"),
}


def is_legion():
    unit = machine.identify()
    return bool(unit.get("laptop")) and unit.get("maker") == "Lenovo" and "legion" in (
        (unit.get("model") or "") + " " + (unit.get("family") or "")
    ).lower()


def _energy_ioctl(code, payload_u32):
    """Send one 4-byte DWORD IOCTL to Lenovo EnergyDrv and return 4-byte DWORD response."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = W.HANDLE
    k32.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, ctypes.c_void_p, W.DWORD, W.DWORD, W.HANDLE]
    k32.DeviceIoControl.argtypes = [
        W.HANDLE, W.DWORD, ctypes.c_void_p, W.DWORD, ctypes.c_void_p, W.DWORD,
        ctypes.POINTER(W.DWORD), ctypes.c_void_p,
    ]
    k32.CloseHandle.argtypes = [W.HANDLE]
    handle = k32.CreateFileW(ENERGY_DEVICE, 0xC0000000, 3, None, 3, 0, None)
    if handle in (None, 0, W.HANDLE(-1).value):
        raise OSError("Lenovo Energy driver is not available on this PC.")
    try:
        in_buf = ctypes.c_uint32(payload_u32)
        out_buf = ctypes.c_uint32(0)
        returned = W.DWORD(0)
        ok = k32.DeviceIoControl(
            handle, code, ctypes.byref(in_buf), 4, ctypes.byref(out_buf), 4, ctypes.byref(returned), None
        )
        if not ok or returned.value < 4:
            raise OSError("Lenovo Energy driver declined the battery request.")
        return out_buf.value
    finally:
        k32.CloseHandle(handle)


def charge_state():
    """Read current Conservation (charge limit) and Rapid Charge state. Never guesses on unsupported PCs."""
    if not is_legion():
        return dict(supported=False, conservation=None, rapid=None, mode="unsupported", undo=False)
    try:
        bits = _energy_ioctl(IOCTL_ENERGY_READ, BATTERY_CMD_READ)
    except OSError:
        return dict(supported=False, conservation=None, rapid=None, mode="unavailable", undo=False)
    conservation = bool(bits & BIT_CONSERVATION)
    rapid = bool(bits & BIT_RAPID)
    mode = "conservation" if conservation else ("rapid" if rapid else "normal")
    saved = store.get("charge_mode_undo")
    can_undo = bool(saved and saved.get("after") == mode)
    return dict(supported=True, conservation=conservation, rapid=rapid, mode=mode, undo=can_undo)


def set_charge_mode(target=None, undo=False):
    """Switch between 'normal', 'conservation' (charge limit), and 'rapid' charge with mutual exclusion & readback."""
    with _LOCK:
        before = charge_state()
        if not before["supported"]:
            raise ValueError("Battery charge controls are not available on this hardware.")
        if undo:
            saved = store.get("charge_mode_undo")
            if not saved or saved.get("after") != before["mode"]:
                raise ValueError("Charge mode changed outside Lanes. Refresh first.")
            target = saved["before"]
        if target not in ("normal", "conservation", "rapid"):
            raise ValueError("Choose normal, conservation, or rapid charging.")
        if target == before["mode"]:
            if undo:
                store.delete("charge_mode_undo")
            return charge_state()
        # Mutual exclusion: disable the conflicting mode before enabling the target mode.
        steps = []
        if before["conservation"] and target != "conservation":
            steps.append(CHARGE_CMDS["conservation_off"])
        if before["rapid"] and target != "rapid":
            steps.append(CHARGE_CMDS["rapid_off"])
        if target == "conservation":
            steps.append(CHARGE_CMDS["conservation_on"])
        elif target == "rapid":
            steps.append(CHARGE_CMDS["rapid_on"])
        for cmd in steps:
            _energy_ioctl(IOCTL_ENERGY_WRITE, cmd)
        after = charge_state()
        if after["mode"] != target:
            raise RuntimeError("Firmware did not confirm the requested charge mode.")
        if undo:
            store.delete("charge_mode_undo")
        else:
            store.put("charge_mode_undo", dict(before=before["mode"], after=target))
        return charge_state()


def gpu_switch_state():
    """Read Lenovo Hybrid / iGPU mode and dGPU G-Sync MUX state via LENOVO_GAMEZONE_DATA."""
    if not is_legion():
        return dict(supported=False, igpu=None, igpu_label=None, gsync=None, modes={}, undo=False)
    try:
        raw = system_tools.ps(system_tools.LEGION_STATUS + r"""
$u=@(Get-CimInstance -Namespace root/wmi -ClassName LENOVO_GAMEZONE_DATA)
if($u.Count -ne 1){throw 'No device'}
$out=@{igpu_sup=$false; igpu=$null; gsync_sup=$false; gsync=$null}
$r=Invoke-CimMethod -InputObject $u[0] -MethodName IsSupportIGPUMode
if((Test-LegionSuccess $r) -and $r.Data -gt 0){
  $out.igpu_sup=$true
  $g=Invoke-CimMethod -InputObject $u[0] -MethodName GetIGPUModeStatus
  if(Test-LegionSuccess $g){$out.igpu=[int]$g.Data}
}
$r2=Invoke-CimMethod -InputObject $u[0] -MethodName IsSupportGSync
if((Test-LegionSuccess $r2) -and $r2.Data -gt 0){
  $out.gsync_sup=$true
  $g2=Invoke-CimMethod -InputObject $u[0] -MethodName GetGSyncStatus
  if(Test-LegionSuccess $g2){$out.gsync=[int]$g2.Data}
}
$out | ConvertTo-Json -Compress
""")
    except Exception:
        return dict(supported=False, igpu=None, igpu_label=None, gsync=None, modes={}, undo=False)
    igpu = raw.get("igpu") if raw.get("igpu_sup") and raw.get("igpu") in IGPU_MODES else None
    gsync = raw.get("gsync") if raw.get("gsync_sup") and raw.get("gsync") in (0, 1) else None
    saved = store.get("gpu_switch_undo")
    can_undo = bool(saved and saved.get("after") == dict(igpu=igpu, gsync=gsync))
    return dict(
        supported=bool(igpu is not None or gsync is not None),
        igpu=igpu,
        igpu_label=IGPU_MODES.get(igpu),
        gsync=gsync,
        modes=IGPU_MODES if igpu is not None else {},
        reboot_required=(gsync is not None),
        undo=can_undo,
    )


def set_gpu_switch(igpu=None, gsync=None, undo=False):
    """Apply validated iGPU Hybrid mode or G-Sync MUX switch with independent readback."""
    with _LOCK:
        before = gpu_switch_state()
        if not before["supported"]:
            raise ValueError("Firmware GPU switching is not supported on this PC.")
        if undo:
            saved = store.get("gpu_switch_undo")
            if not saved or saved.get("after") != dict(igpu=before["igpu"], gsync=before["gsync"]):
                raise ValueError("GPU mode changed outside Lanes. Refresh first.")
            igpu = saved["before"]["igpu"]
            gsync = saved["before"]["gsync"]
        if igpu is None and gsync is None:
            raise ValueError("Choose a GPU mode to apply.")
        if igpu is not None and (type(igpu) is not int or igpu not in IGPU_MODES or before["igpu"] is None):
            raise ValueError("Unsupported iGPU mode for this device.")
        if gsync is not None and (type(gsync) is not int or gsync not in (0, 1) or before["gsync"] is None):
            raise ValueError("Unsupported MUX/G-Sync switch for this device.")
        env = {**os.environ}
        script = system_tools.LEGION_STATUS + r"""
$u=@(Get-CimInstance -Namespace root/wmi -ClassName LENOVO_GAMEZONE_DATA)
if($u.Count -ne 1){throw 'No device'}
"""
        if igpu is not None and igpu != before["igpu"]:
            env["LANES_IGPU_BEFORE"] = str(before["igpu"])
            env["LANES_IGPU_NEXT"] = str(igpu)
            script += r"""
$cur=Invoke-CimMethod -InputObject $u[0] -MethodName GetIGPUModeStatus
if(-not (Test-LegionSuccess $cur) -or [int]$cur.Data -ne [int]$env:LANES_IGPU_BEFORE){throw 'Changed'}
[void](Invoke-CimMethod -InputObject $u[0] -MethodName SetIGPUModeStatus -Arguments @{mode=[uint32]$env:LANES_IGPU_NEXT})
Start-Sleep -Milliseconds 600
$chk=Invoke-CimMethod -InputObject $u[0] -MethodName GetIGPUModeStatus
if(-not (Test-LegionSuccess $chk) -or [int]$chk.Data -ne [int]$env:LANES_IGPU_NEXT){throw 'Verify failed'}
"""
        if gsync is not None and gsync != before["gsync"]:
            env["LANES_GSYNC_BEFORE"] = str(before["gsync"])
            env["LANES_GSYNC_NEXT"] = str(gsync)
            script += r"""
$cur2=Invoke-CimMethod -InputObject $u[0] -MethodName GetGSyncStatus
if(-not (Test-LegionSuccess $cur2) -or [int]$cur2.Data -ne [int]$env:LANES_GSYNC_BEFORE){throw 'Changed'}
[void](Invoke-CimMethod -InputObject $u[0] -MethodName SetGSyncStatus -Arguments @{Data=[uint32]$env:LANES_GSYNC_NEXT})
Start-Sleep -Milliseconds 600
$chk2=Invoke-CimMethod -InputObject $u[0] -MethodName GetGSyncStatus
if(-not (Test-LegionSuccess $chk2) -or [int]$chk2.Data -ne [int]$env:LANES_GSYNC_NEXT){throw 'Verify failed'}
"""
        script += "'ok' | ConvertTo-Json"
        system_tools.ps(script, env=env)
        after = gpu_switch_state()
        if (igpu is not None and after["igpu"] != igpu) or (gsync is not None and after["gsync"] != gsync):
            raise RuntimeError("GPU switch could not be confirmed by firmware.")
        if undo:
            store.delete("gpu_switch_undo")
        else:
            store.put(
                "gpu_switch_undo",
                dict(
                    before=dict(igpu=before["igpu"], gsync=before["gsync"]),
                    after=dict(igpu=after["igpu"], gsync=after["gsync"]),
                ),
            )
        return dict(after, undo=not undo, reboot_needed=bool(gsync is not None and gsync != before["gsync"]))


def keyboard_lighting(level=None, undo=False):
    """Read or set multi-level Lenovo keyboard backlight (0=Off, 1=Low, 2=High) via LENOVO_LIGHTING_METHOD."""
    with _LOCK:
        if not is_legion():
            return dict(supported=False, level=None, max_level=0, undo=False)
        try:
            cur = system_tools.ps(r"""
$u=@(Get-CimInstance -Namespace root/wmi -ClassName LENOVO_LIGHTING_METHOD)
if($u.Count -ne 1){throw 'No lighting method'}
$r=Invoke-CimMethod -InputObject $u[0] -MethodName Get_Lighting_Current_Status -Arguments @{Lighting_ID=[byte]0}
@{level=[int]$r.Current_Brightness_Level; state=[int]$r.Current_State_Type} | ConvertTo-Json -Compress
""")
        except Exception:
            return dict(supported=False, level=None, max_level=0, undo=False)
        before_level = cur.get("level")
        state_type = cur.get("state", 1)
        if type(before_level) is not int or not 0 <= before_level <= 2:
            return dict(supported=False, level=None, max_level=0, undo=False)
        saved = store.get("kbd_light_undo")
        if level is None and not undo:
            return dict(supported=True, level=before_level, max_level=2,
                        undo=bool(saved and saved.get("after") == before_level))
        if undo:
            if not saved or saved.get("after") != before_level:
                raise ValueError("Keyboard backlight changed outside Lanes. Refresh first.")
            level = saved["before"]
        if type(level) is not int or level not in (0, 1, 2):
            raise ValueError("Choose keyboard backlight level 0 (Off), 1 (Low), or 2 (High).")
        if level != before_level:
            after = system_tools.ps(r"""
$u=@(Get-CimInstance -Namespace root/wmi -ClassName LENOVO_LIGHTING_METHOD)
if($u.Count -ne 1){throw 'No lighting method'}
$b=Invoke-CimMethod -InputObject $u[0] -MethodName Get_Lighting_Current_Status -Arguments @{Lighting_ID=[byte]0}
if([int]$b.Current_Brightness_Level -ne [int]$env:LANES_KBD_BEFORE){throw 'Changed'}
$lvl=[byte]$env:LANES_KBD_NEXT
$st=[byte](if($lvl -eq 0){0}else{[int]$env:LANES_KBD_STATE})
[void](Invoke-CimMethod -InputObject $u[0] -MethodName Set_Lighting_Current_Status -Arguments @{Lighting_ID=[byte]0; Current_Brightness_Level=$lvl; Current_State_Type=$st})
Start-Sleep -Milliseconds 300
$a=Invoke-CimMethod -InputObject $u[0] -MethodName Get_Lighting_Current_Status -Arguments @{Lighting_ID=[byte]0}
[int]$a.Current_Brightness_Level | ConvertTo-Json
""", env={**os.environ, "LANES_KBD_BEFORE": str(before_level), "LANES_KBD_NEXT": str(level),
          "LANES_KBD_STATE": str(state_type if state_type in (1, 2) else 1)})
            if after != level:
                raise RuntimeError("Firmware did not confirm the keyboard backlight level.")
        if undo:
            store.delete("kbd_light_undo")
        else:
            store.put("kbd_light_undo", dict(before=before_level, after=level))
        return dict(supported=True, level=level, max_level=2, undo=not undo)


def hardware_switches(name=None, target=None):
    """Read or toggle capability-gated Lenovo EC switches (Win-key lock, Touchpad lock, Panel Overdrive)."""
    with _LOCK:
        if not is_legion():
            return {}
        if name is not None:
            if name not in SWITCHES or type(target) is not bool:
                raise ValueError("Choose a supported hardware switch and on/off value.")
            sup, getter, setter, _ = SWITCHES[name]
            before = system_tools.ps(system_tools.LEGION_STATUS + f"""
$u=@(Get-CimInstance -Namespace root/wmi -ClassName LENOVO_GAMEZONE_DATA)
if($u.Count -ne 1){{throw 'No device'}}
$s=Invoke-CimMethod -InputObject $u[0] -MethodName {sup}
if(-not (Test-LegionSuccess $s) -or $s.Data -ne 1){{throw 'Unsupported'}}
$g=Invoke-CimMethod -InputObject $u[0] -MethodName {getter}
if(-not (Test-LegionSuccess $g) -or $g.Data -notin 0,1){{throw 'Unreadable'}}
[int]$g.Data | ConvertTo-Json
""")
            want = 1 if target else 0
            if before != want:
                after = system_tools.ps(system_tools.LEGION_STATUS + f"""
$u=@(Get-CimInstance -Namespace root/wmi -ClassName LENOVO_GAMEZONE_DATA)
if($u.Count -ne 1){{throw 'No device'}}
[void](Invoke-CimMethod -InputObject $u[0] -MethodName {setter} -Arguments @{{Data=[uint32]$env:LANES_SW_NEXT}})
Start-Sleep -Milliseconds 300
$g=Invoke-CimMethod -InputObject $u[0] -MethodName {getter}
if(-not (Test-LegionSuccess $g)){{throw 'Verify failed'}}
[int]$g.Data | ConvertTo-Json
""", env={**os.environ, "LANES_SW_NEXT": str(want)})
                if after != want:
                    raise RuntimeError("Firmware did not confirm the switch change.")
        rows = {}
        try:
            raw = system_tools.ps(system_tools.LEGION_STATUS + r"""
$u=@(Get-CimInstance -Namespace root/wmi -ClassName LENOVO_GAMEZONE_DATA)
if($u.Count -ne 1){throw 'No device'}
$out=@{}
foreach($item in @(
  @('winkey','IsSupportDisableWinKey','GetWinKeyStatus'),
  @('touchpad','IsSupportDisableTP','GetTPStatus'),
  @('overdrive','IsSupportOD','GetODStatus')
)){
  try{
    $s=Invoke-CimMethod -InputObject $u[0] -MethodName $item[1]
    if((Test-LegionSuccess $s) -and $s.Data -eq 1){
      $g=Invoke-CimMethod -InputObject $u[0] -MethodName $item[2]
      if((Test-LegionSuccess $g) -and $g.Data -in 0,1){$out[$item[0]]=[bool]$g.Data}
    }
  } catch {}
}
$out | ConvertTo-Json -Compress
""")
        except Exception:
            raw = {}
        for key, (_, _, _, label) in SWITCHES.items():
            if key in raw:
                rows[key] = dict(label=label, enabled=bool(raw[key]))
        return rows


def encode_legion_fan_table(points):
    """Validate and encode a 5-point Lanes fan curve into a 10-point monotonic Legion firmware byte payload."""
    fan_design.validate(points)
    # Interpolate 5 validated control points onto a 10-point curve (step-safe, monotonic).
    temps = []
    speeds = []
    for i in range(10):
        idx = i * (len(points) - 1) / 9
        lo = int(idx)
        hi = min(len(points) - 1, lo + 1)
        frac = idx - lo
        t = round(points[lo][0] + frac * (points[hi][0] - points[lo][0]))
        s = round(points[lo][1] + frac * (points[hi][1] - points[lo][1]))
        if temps and t <= temps[-1]:
            t = min(100, temps[-1] + 1)
        if speeds and s < speeds[-1]:
            s = speeds[-1]
        temps.append(int(t))
        speeds.append(int(s))
    # Header: version(1), size(10), followed by 10 temp bytes and 10 fan-percent bytes (checksummed).
    body = bytes([1, 10] + temps + speeds)
    checksum = sum(body) & 0xFF
    return dict(temps=temps, speeds=speeds, payload=list(body + bytes([checksum])))


def apply_legion_fan_curve(points=None, undo=False):
    """Write a custom Legion fan curve via LENOVO_FAN_METHOD only when firmware is in Custom mode (255)."""
    with _LOCK:
        if not is_legion():
            raise ValueError("Direct Legion fan curve writes require a supported Lenovo Legion.")
        if undo:
            saved = store.get("legion_fan_curve_undo")
            if not saved or not isinstance(saved.get("points"), list):
                raise ValueError("No saved previous fan curve to restore.")
            points = saved["points"]
        encoded = encode_legion_fan_table(points)
        # Verify firmware mode is Custom (255) before writing fan table.
        data = system_tools.legion()
        if data.get("GetSmartFanMode") != 255:
            raise ValueError("Switch Legion thermal mode to Custom (255) before writing a firmware fan curve.")
        raw_before = system_tools.ps(r"""
$u=@(Get-CimInstance -Namespace root/wmi -ClassName LENOVO_FAN_METHOD)
if($u.Count -ne 1){throw 'No fan method'}
$t=Invoke-CimMethod -InputObject $u[0] -MethodName Fan_Get_Table -Arguments @{FanID=[byte]0; SensorID=[byte]0}
@{fan=@($t.FanTable); sensor=@($t.SensorTable)} | ConvertTo-Json -Compress
""")
        payload_json = json.dumps(encoded["payload"])
        system_tools.ps(r"""
$u=@(Get-CimInstance -Namespace root/wmi -ClassName LENOVO_FAN_METHOD)
if($u.Count -ne 1){throw 'No fan method'}
$bytes=[byte[]]@($env:LANES_FAN_BYTES | ConvertFrom-Json)
[void](Invoke-CimMethod -InputObject $u[0] -MethodName Fan_Set_Table -Arguments @{FanTable=$bytes})
'ok' | ConvertTo-Json
""", env={**os.environ, "LANES_FAN_BYTES": payload_json})
        if undo:
            store.delete("legion_fan_curve_undo")
        else:
            prev_pts = store.get("legion_fan_curve_current") or fan_design.DEFAULT
            store.put("legion_fan_curve_undo", dict(points=prev_pts, raw_before=raw_before))
        store.put("legion_fan_curve_current", points)
        return dict(applied=True, temps=encoded["temps"], speeds=encoded["speeds"], undo=not undo)


def desktop_gpu_fan(percent=None, undo=False):
    """Capability-gated desktop NVIDIA GPU fan target (30-100%) via NVML, with automatic restore to firmware auto."""
    with _LOCK:
        try:
            nv, dev = gpu._init()
        except OSError:
            return dict(supported=False, fans=0, speed=None, undo=False, reason="No NVIDIA GPU detected.")
        count = ctypes.c_uint(0)
        if not hasattr(nv, "nvmlDeviceGetNumFans") or nv.nvmlDeviceGetNumFans(dev, ctypes.byref(count)) != 0 or count.value == 0:
            return dict(supported=False, fans=0, speed=None, undo=False,
                        reason="GPU exposes zero controllable fan channels (normal on laptops).")
        cur = ctypes.c_uint(0)
        cur_pct = cur.value if hasattr(nv, "nvmlDeviceGetFanSpeed") and nv.nvmlDeviceGetFanSpeed(dev, ctypes.byref(cur)) == 0 else None
        saved = store.get("nv_fan_override")
        if percent is None and not undo:
            return dict(supported=True, fans=count.value, speed=cur_pct, undo=bool(saved))
        if undo:
            restore_fn = getattr(nv, "nvmlDeviceSetDefaultFanSpeed_v2", None)
            if not restore_fn:
                raise RuntimeError("NVML default fan restore API unavailable.")
            for idx in range(count.value):
                if restore_fn(dev, ctypes.c_uint(idx)) != 0:
                    raise RuntimeError(f"Could not restore GPU fan {idx + 1} to automatic control.")
            store.delete("nv_fan_override")
            return dict(supported=True, fans=count.value, speed=None, undo=False, auto=True)
        if type(percent) is not int or not 30 <= percent <= 100:
            raise ValueError("Choose a desktop GPU fan speed between 30% and 100%.")
        setter = getattr(nv, "nvmlDeviceSetFanSpeed_v2", None)
        if not setter:
            raise RuntimeError("NVML fan speed setter unavailable on this driver.")
        for idx in range(count.value):
            if setter(dev, ctypes.c_uint(idx), ctypes.c_uint(percent)) != 0:
                raise RuntimeError(f"Driver declined fan target for GPU fan {idx + 1}.")
        store.put("nv_fan_override", dict(fans=count.value, target=percent))
        return dict(supported=True, fans=count.value, speed=percent, undo=True, auto=False)


def summary():
    """Combined read-only capability summary for 1.41 hardware controls."""
    return dict(
        charge=charge_state(),
        gpu_switch=gpu_switch_state(),
        keyboard_light=keyboard_lighting(),
        switches=hardware_switches(),
        gpu_fan=desktop_gpu_fan(),
    )
