"""Capability-gated laptop and desktop hardware controls.

Covers:
- Lenovo battery charge limit (Conservation) and Rapid Charge via EnergyDrv IOCTL / WMI readback
- Lenovo GPU switching (Hybrid / iGPU / Auto and dGPU G-Sync MUX) via LENOVO_GAMEZONE_DATA
- Legion thermal modes and Custom-mode firmware fan levels (read back after every write)
- Desktop GPU fan targets via NVML
- Multi-level keyboard backlight (LENOVO_LIGHTING_METHOD) and EC toggles (Win-key, Touchpad, Overdrive)

Every write requires capability confirmation, read-before-write check, independent readback, and Undo support.
"""
import ctypes, os, threading, time
from ctypes import wintypes as W
import gpu, machine, pc_platform, store, system_tools

_LOCK = threading.RLock()

# Lenovo EnergyDrv battery charge mode: one control code both reads (input 0xFF) and writes (input = command).
# Same values as LenovoLegionToolkit (Drivers.cs, BatteryFeature.cs); the read is confirmed on a Legion 9 16IRX9.
# Never send these commands to another EnergyDrv control code: 0x831020E8 is a different settings register.
ENERGY_DEVICE = r"\\.\EnergyDrv"
IOCTL_CHARGE_MODE = 0x831020F8
CHARGE_READ = 0xFF
CHARGE_CMDS = {
    "conservation_on": 0x03,
    "conservation_off": 0x05,
    "rapid_on": 0x07,
    "rapid_off": 0x08,
}
# Bits of the returned UINT32
BIT_RAPID = 1 << 2
BIT_CONSERVATION = 1 << 5
BIT_CHARGING = 1 << 9  # full charging allowed: set in normal and rapid, clear in conservation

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
        if not ok or (payload_u32 == CHARGE_READ and returned.value < 4):
            raise OSError("Lenovo Energy driver declined the battery request.")
        return out_buf.value
    finally:
        k32.CloseHandle(handle)


def charge_state():
    """Read current Conservation (charge limit) and Rapid Charge state. Never guesses on unsupported PCs."""
    if not is_legion():
        return dict(supported=False, conservation=None, rapid=None, mode="unsupported", undo=False)
    try:
        bits = _energy_ioctl(IOCTL_CHARGE_MODE, CHARGE_READ)
    except OSError:
        return dict(supported=False, conservation=None, rapid=None, mode="unavailable", undo=False)
    if bits & BIT_CHARGING:
        mode = "rapid" if bits & BIT_RAPID else "normal"
    elif bits & BIT_CONSERVATION:
        mode = "conservation"
    else:  # a reply this code does not know: leave the controls off
        return dict(supported=False, conservation=None, rapid=None, mode="unavailable", undo=False)
    conservation, rapid = mode == "conservation", mode == "rapid"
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
        def confirm(expected):
            for _ in range(10):
                if charge_state()["mode"] == expected:
                    return True
                time.sleep(0.05)
            return False

        if len(steps) == 2:
            _energy_ioctl(IOCTL_CHARGE_MODE, steps[0])
            if not confirm("normal"):
                raise RuntimeError("Could not confirm normal charging. The second command was skipped.")
        try:
            _energy_ioctl(IOCTL_CHARGE_MODE, steps[-1])
            if not confirm(target):
                raise RuntimeError("Firmware did not confirm the requested charge mode.")
        except (OSError, RuntimeError) as error:
            # Re-enable the old setting only if the intermediate state is still ours.
            if len(steps) != 2 or charge_state()["mode"] != "normal":
                raise
            try:
                _energy_ioctl(IOCTL_CHARGE_MODE, CHARGE_CMDS[before["mode"] + "_on"])
            except OSError:
                pass
            if confirm(before["mode"]):
                raise RuntimeError("Charge switch failed. Previous charge mode restored.") from error
            raise RuntimeError("Charge switch failed. Check your battery settings, recovery was not confirmed.") from error
        if undo:
            store.delete("charge_mode_undo")
        else:
            store.put("charge_mode_undo", dict(before=before["mode"], after=target))
        return charge_state()


# --- Legion firmware (LENOVO_GAMEZONE_DATA / LENOVO_FAN_METHOD) -------------------------------------------
# These WMI classes answer only an administrator. Lanes itself is not elevated, so every firmware step is one of
# the fixed operations below, run by the protected "Lanes Admin" helper. The helper accepts an operation name and
# whole numbers only; fw_env() checks them on both sides, and the PowerShell reads them from the environment.
FAN_MIN_LEVELS = (1, 1, 1, 1, 1, 1, 1, 1, 3, 5)  # LenovoLegionToolkit GodModeControllerV2 minimum table
FAN_MAX_LEVEL = 10
FAN_MODES = {1: "Quiet", 2: "Balanced", 3: "Performance", 255: "Custom"}

_GZ = system_tools.LEGION_STATUS + r"""
$u=@(Get-CimInstance -Namespace root/wmi -ClassName LENOVO_GAMEZONE_DATA)
if($u.Count -ne 1){throw 'No device'}
"""
_FAN = r"""
$f=@(Get-CimInstance -Namespace root/wmi -ClassName LENOVO_FAN_METHOD)
if($f.Count -ne 1){throw 'No fan method'}
function Get-Levels { $t=Invoke-CimMethod -InputObject $f[0] -MethodName Fan_Get_Table -Arguments @{FanID=[byte]1;SensorID=[byte]4}
  if(-not (Test-LegionSuccess $t)){throw 'Fan table unreadable'}; return (@($t.FanTable | ForEach-Object {[int]$_}) -join ',') }
function Get-FanSteps {
  $d=@(Get-CimInstance -Namespace root/wmi -ClassName LENOVO_FAN_TABLE_DATA |
    Where-Object {$_.Active -and $_.Mode -eq 255 -and $_.Fan_Id -eq 1 -and $_.Sensor_ID -eq 4})
  if($d.Count -ne 1 -or $d[0].SensorTable_Len -ne 10 -or $d[0].FanTable_Len -ne 10 -or
     $d[0].SensorTable_Data.Count -lt 10){return ''}
  return (@($d[0].SensorTable_Data[0..9] | ForEach-Object {[int]$_}) -join ',')
}
"""
_AC_REQUIRED = r"""
function Assert-FanPower {
  $battery=@(Get-CimInstance -Namespace root/wmi -ClassName BatteryStatus)
  if(!$battery.Count -or @($battery | Where-Object { !$_.PowerOnline }).Count){throw 'AC required'}
}
"""


def _guarded_fan_script(checks, write):
    # Only checks run inside this catch. The mutation and its readback can
    # fail after a write and must never return a definite no-write receipt.
    return "try {\n" + checks + r"""
} catch {
  @{fan_write='not_started'} | ConvertTo-Json -Compress
  return
}
""" + write


FW_SCRIPTS = {
    "gpu_read": _GZ + r"""
$out=@{igpu_sup=$false; igpu=$null; gsync_sup=$false; gsync=$null}
$r=Invoke-CimMethod -InputObject $u[0] -MethodName IsSupportIGPUMode
if((Test-LegionSuccess $r) -and $r.Data -gt 0){ $out.igpu_sup=$true
  $g=Invoke-CimMethod -InputObject $u[0] -MethodName GetIGPUModeStatus; if((Test-LegionSuccess $g) -and $null -ne $g.Data){$out.igpu=[int]$g.Data} }
$r2=Invoke-CimMethod -InputObject $u[0] -MethodName IsSupportGSync
if((Test-LegionSuccess $r2) -and $r2.Data -gt 0){ $out.gsync_sup=$true
  $g2=Invoke-CimMethod -InputObject $u[0] -MethodName GetGSyncStatus; if((Test-LegionSuccess $g2) -and $null -ne $g2.Data){$out.gsync=[int]$g2.Data} }
$out | ConvertTo-Json -Compress
""",
    "gpu_set": _GZ + r"""
if($env:LANES_IGPU_NEXT -ne ''){
  $cur=Invoke-CimMethod -InputObject $u[0] -MethodName GetIGPUModeStatus
  if(-not (Test-LegionSuccess $cur) -or [int]$cur.Data -ne [int]$env:LANES_IGPU_BEFORE){throw 'Changed'}
  [void](Invoke-CimMethod -InputObject $u[0] -MethodName SetIGPUModeStatus -Arguments @{mode=[uint32]$env:LANES_IGPU_NEXT})
}
if($env:LANES_GSYNC_NEXT -ne ''){
  $cur2=Invoke-CimMethod -InputObject $u[0] -MethodName GetGSyncStatus
  if(-not (Test-LegionSuccess $cur2) -or [int]$cur2.Data -ne [int]$env:LANES_GSYNC_BEFORE){throw 'Changed'}
  [void](Invoke-CimMethod -InputObject $u[0] -MethodName SetGSyncStatus -Arguments @{Data=[uint32]$env:LANES_GSYNC_NEXT})
}
Start-Sleep -Milliseconds 600
'ok' | ConvertTo-Json
""",
    "switches_read": _GZ + r"""
$out=@{}
foreach($item in @(@('winkey','IsSupportDisableWinKey','GetWinKeyStatus'),@('touchpad','IsSupportDisableTP','GetTPStatus'),@('overdrive','IsSupportOD','GetODStatus'))){
  try{ $s=Invoke-CimMethod -InputObject $u[0] -MethodName $item[1]
    if((Test-LegionSuccess $s) -and $s.Data -eq 1){ $g=Invoke-CimMethod -InputObject $u[0] -MethodName $item[2]
      if((Test-LegionSuccess $g) -and $g.Data -in 0,1){$out[$item[0]]=[int]$g.Data} } } catch {}
}
$out | ConvertTo-Json -Compress
""",
    "switch_set": _GZ + r"""
$s=Invoke-CimMethod -InputObject $u[0] -MethodName $env:LANES_SW_SUP
if(-not (Test-LegionSuccess $s) -or $s.Data -ne 1){throw 'Unsupported'}
[void](Invoke-CimMethod -InputObject $u[0] -MethodName $env:LANES_SW_SET -Arguments @{Data=[uint32]$env:LANES_SW_NEXT})
Start-Sleep -Milliseconds 300
$g=Invoke-CimMethod -InputObject $u[0] -MethodName $env:LANES_SW_GET
if(-not (Test-LegionSuccess $g)){throw 'Verify failed'}
[int]$g.Data | ConvertTo-Json
""",
    "fan_read": _GZ + _FAN + r"""
$m=Invoke-CimMethod -InputObject $u[0] -MethodName GetSmartFanMode
if(-not (Test-LegionSuccess $m)){throw 'Mode unreadable'}
@{mode=[int]$m.Data; levels=(Get-Levels); temps=(Get-FanSteps)} | ConvertTo-Json -Compress
""",
    "fan_mode_set": _guarded_fan_script(_GZ + _AC_REQUIRED + r"""
$m=Invoke-CimMethod -InputObject $u[0] -MethodName GetSmartFanMode
if(-not (Test-LegionSuccess $m) -or [int]$m.Data -ne [int]$env:LANES_MODE_BEFORE){throw 'Changed'}
if([int]$env:LANES_MODE_NEXT -in 3,255){Assert-FanPower}
""", r"""
[void](Invoke-CimMethod -InputObject $u[0] -MethodName SetSmartFanMode -Arguments @{Data=[uint32]$env:LANES_MODE_NEXT})
Start-Sleep -Milliseconds 1200
$a=Invoke-CimMethod -InputObject $u[0] -MethodName GetSmartFanMode
if(-not (Test-LegionSuccess $a)){throw 'Read failed'}
[int]$a.Data | ConvertTo-Json
"""),
    "fan_set": _guarded_fan_script(_GZ + _FAN + _AC_REQUIRED + r"""
Assert-FanPower
if((Get-FanSteps) -ne $env:LANES_FAN_STEPS){throw 'Temperature steps changed'}
$m=Invoke-CimMethod -InputObject $u[0] -MethodName GetSmartFanMode
if(-not (Test-LegionSuccess $m) -or [int]$m.Data -ne 255){throw 'Custom mode required'}
if((Get-Levels) -ne $env:LANES_FAN_BEFORE){throw 'Changed'}
$b=New-Object byte[] 64
$b[0]=1
$lv=@($env:LANES_FAN_NEXT.Split(',') | ForEach-Object {[int]$_})
for($i=0;$i -lt 10;$i++){ $b[6+2*$i]=[byte]$lv[$i] }
Assert-FanPower
""", r"""
[void](Invoke-CimMethod -InputObject $f[0] -MethodName Fan_Set_Table -Arguments @{FanTable=$b})
Start-Sleep -Milliseconds 500
(Get-Levels) | ConvertTo-Json
"""),
}


def _levels(value):
    if (type(value) is not list or len(value) != 10 or any(type(v) is not int for v in value)
            or any(not lo <= v <= FAN_MAX_LEVEL for v, lo in zip(value, FAN_MIN_LEVELS))
            or any(a > b for a, b in zip(value, value[1:]))):
        raise ValueError("Fan levels: ten whole numbers that never go down, each between its minimum and 10.")
    return ",".join(map(str, value))


def _fan_steps(value):
    if (type(value) is not list or len(value) != 10 or any(type(v) is not int or not 1 <= v <= 120 for v in value)
            or any(a >= b for a, b in zip(value, value[1:]))):
        raise ValueError("Firmware did not report ten increasing temperature steps.")
    return ",".join(map(str, value))


def fw_env(op, p):
    """Check an operation and its parameters; return the environment the script reads. Raises on anything else."""
    if op not in FW_SCRIPTS or not isinstance(p, dict):
        raise ValueError("Unknown firmware operation.")
    allowed = {"gpu_read": set(), "switches_read": set(), "fan_read": set(),
               "gpu_set": {"igpu_before", "igpu", "gsync_before", "gsync"}, "switch_set": {"name", "on"},
               "fan_mode_set": {"before", "next"}, "fan_set": {"before", "levels", "temps"}}[op]
    if set(p) - allowed:
        raise ValueError("Unexpected firmware parameter.")
    num = lambda v, ok: v if type(v) is int and v in ok else (_ for _ in ()).throw(ValueError("Bad firmware value."))
    if op == "gpu_set":
        env = dict(LANES_IGPU_NEXT="", LANES_IGPU_BEFORE="", LANES_GSYNC_NEXT="", LANES_GSYNC_BEFORE="")
        if p.get("igpu") is not None:
            env.update(LANES_IGPU_NEXT=str(num(p["igpu"], IGPU_MODES)), LANES_IGPU_BEFORE=str(num(p.get("igpu_before"), IGPU_MODES)))
        if p.get("gsync") is not None:
            env.update(LANES_GSYNC_NEXT=str(num(p["gsync"], (0, 1))), LANES_GSYNC_BEFORE=str(num(p.get("gsync_before"), (0, 1))))
        if not env["LANES_IGPU_NEXT"] and not env["LANES_GSYNC_NEXT"]:
            raise ValueError("Choose a GPU mode to apply.")
        return env
    if op == "switch_set":
        if p.get("name") not in SWITCHES or type(p.get("on")) is not bool:
            raise ValueError("Choose a supported hardware switch and on/off value.")
        sup, get, put, _ = SWITCHES[p["name"]]
        return dict(LANES_SW_SUP=sup, LANES_SW_GET=get, LANES_SW_SET=put, LANES_SW_NEXT=str(int(p["on"])))
    if op == "fan_mode_set":
        return dict(LANES_MODE_BEFORE=str(num(p.get("before"), FAN_MODES)), LANES_MODE_NEXT=str(num(p.get("next"), FAN_MODES)))
    if op == "fan_set":
        return dict(LANES_FAN_BEFORE=_levels(p.get("before")), LANES_FAN_NEXT=_levels(p.get("levels")),
                    LANES_FAN_STEPS=_fan_steps(p.get("temps")))
    return {}


def fw_run(op, params):
    """Run one checked firmware operation here. Only the elevated helper (or an elevated Lanes) calls this."""
    env = fw_env(op, params)
    return system_tools.ps(FW_SCRIPTS[op], timeout=40, env={**os.environ, **env})


def _elevated():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (OSError, AttributeError):
        return False


class NeedsHelper(RuntimeError):
    pass


def _fw(op, **params):
    fw_env(op, params)
    if _elevated():
        return fw_run(op, params)
    import tweaks
    if not tweaks.admin_ready() or tweaks.admin_old():
        raise NeedsHelper("Allow the Lanes admin helper first (Settings, Admin helper).")
    res = tweaks.admin("fw", wait=45, op=op, params=params)
    if not res:
        raise RuntimeError("The admin helper did not answer in time.")
    if not res.get("ok"):
        raise RuntimeError("Firmware refused the request: " + str(res.get("why", ""))[:160])
    return res.get("value")


def _unsupported(reason, **extra):
    return dict(supported=False, reason=reason, undo=False, **extra)


def _boot_id():
    import psutil
    return round(psutil.boot_time())


def gpu_switch_state():
    """Read Lenovo Hybrid / iGPU mode and dGPU G-Sync MUX state.

    The MUX (GetGSyncStatus) reports the mode Windows started in. SetGSyncStatus returns nothing and the firmware
    applies it at the next restart, so a MUX change is "pending" until then and checked on the first read after."""
    blank = dict(igpu=None, igpu_label=None, gsync=None, modes={}, gsync_pending=None, mux_result=None)
    if not is_legion():
        return _unsupported("Not a supported Lenovo Legion.", **blank)
    try:
        raw = _fw("gpu_read")
    except NeedsHelper as e:
        return _unsupported(str(e), **blank)
    except Exception:
        return _unsupported("Firmware GPU switching could not be read.", **blank)
    if not isinstance(raw, dict):
        return _unsupported("GPU switch status unavailable.", **blank)
    igpu = raw.get("igpu") if type(raw.get("igpu")) is int and raw.get("igpu_sup") and raw.get("igpu") in IGPU_MODES else None
    gsync = raw.get("gsync") if type(raw.get("gsync")) is int and raw.get("gsync_sup") and raw.get("gsync") in (0, 1) else None
    pend, pending = store.get("gpu_mux_pending"), None
    if pend and gsync is not None:
        if pend.get("boot") == _boot_id():
            pending = pend["target"]
        else:  # restarted since the change: did the firmware apply it?
            store.put("gpu_mux_last", dict(target=pend["target"], ok=gsync == pend["target"], t=time.time()))
            store.delete("gpu_mux_pending")
    effective = gsync if pending is None else pending
    saved = store.get("gpu_switch_undo")
    return dict(supported=bool(igpu is not None or gsync is not None), reason="", igpu=igpu,
                igpu_label=IGPU_MODES.get(igpu), gsync=gsync, gsync_pending=pending, mux_result=store.get("gpu_mux_last"),
                modes=IGPU_MODES if igpu is not None else {}, reboot_required=gsync is not None,
                undo=bool(saved and saved.get("after") == dict(igpu=igpu, gsync=effective)))


def set_gpu_switch(igpu=None, gsync=None, undo=False):
    """Apply an iGPU Hybrid mode (confirmed by readback) and/or the MUX switch (confirmed after the next restart)."""
    with _LOCK:
        before = gpu_switch_state()
        if not before["supported"]:
            raise ValueError(before.get("reason") or "Firmware GPU switching is not supported on this PC.")
        cur_gsync = before["gsync"] if before["gsync_pending"] is None else before["gsync_pending"]
        if undo:
            saved = store.get("gpu_switch_undo")
            if not saved or saved.get("after") != dict(igpu=before["igpu"], gsync=cur_gsync):
                raise ValueError("GPU mode changed outside Lanes. Refresh first.")
            igpu, gsync = saved["before"]["igpu"], saved["before"]["gsync"]
        if igpu is not None and (type(igpu) is not int or igpu not in IGPU_MODES or before["igpu"] is None):
            raise ValueError("Unsupported iGPU mode for this device.")
        if gsync is not None and (type(gsync) is not int or gsync not in (0, 1) or before["gsync"] is None):
            raise ValueError("Unsupported MUX/G-Sync switch for this device.")
        igpu = None if igpu == before["igpu"] else igpu
        gsync = None if gsync == cur_gsync else gsync
        if igpu is None and gsync is None:
            if undo:
                store.delete("gpu_switch_undo")
            return dict(before, undo=False, reboot_needed=before["gsync_pending"] is not None)
        _fw("gpu_set", igpu_before=before["igpu"] if igpu is not None else None, igpu=igpu,
            gsync_before=before["gsync"] if gsync is not None else None, gsync=gsync)
        if gsync is not None:  # nothing to read back until Windows restarts
            if gsync == before["gsync"]:
                store.delete("gpu_mux_pending")  # back to the mode Windows is in: nothing left to apply
            else:
                store.put("gpu_mux_pending", dict(target=gsync, boot=_boot_id()))
        after = gpu_switch_state()
        if igpu is not None and after["igpu"] != igpu:
            raise RuntimeError("GPU switch could not be confirmed by firmware.")
        new_gsync = after["gsync"] if after["gsync_pending"] is None else after["gsync_pending"]
        if undo:
            store.delete("gpu_switch_undo")
        else:
            store.put("gpu_switch_undo", dict(before=dict(igpu=before["igpu"], gsync=cur_gsync),
                                              after=dict(igpu=after["igpu"], gsync=new_gsync)))
        return dict(after, undo=not undo, reboot_needed=after["gsync_pending"] is not None)


def keyboard_lighting(level=None, undo=False):
    """Read or set the Legion keyboard backlight: 0..9 on per-key RGB keyboards, else 0..2 via LENOVO_LIGHTING_METHOD."""
    with _LOCK:
        if not is_legion():
            return dict(supported=False, level=None, max_level=0, undo=False)
        import spectrum
        per_key = spectrum.brightness()
        if per_key["supported"]:  # per-key RGB keyboards (Legion 7/9) take brightness over HID, 0..9
            return per_key if level is None and not undo else spectrum.brightness(level, undo)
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
            if _fw("switch_set", name=name, on=target) != int(target):
                raise RuntimeError("Firmware did not confirm the switch change.")
        try:
            raw = _fw("switches_read") or {}
        except Exception:
            raw = {}
        return {k: dict(label=SWITCHES[k][3], enabled=bool(raw[k])) for k in SWITCHES if raw.get(k) in (0, 1)}


def _matching_fan_undo(key, current, temps=None):
    """Resolve an interrupted helper call using readback, never another write."""
    saved = store.get(key) or {}
    if not isinstance(saved, dict):
        return {}
    for candidate in (saved, saved.get("previous")):
        if (isinstance(candidate, dict) and "before" in candidate
                and candidate.get("after") == current and candidate.get("temps") == temps):
            # Never grow a chain of pending requests across repeated timeouts.
            return {k: v for k, v in candidate.items() if k in ("before", "after", "temps")}
    return {}


def _stage_fan_undo(key, saved, **record):
    # The helper can fail after writing, or Lanes can exit before its reply.
    # Persist the intended transition before sending anything to firmware.
    store.put(key, dict(record, previous=saved) if saved else record)


def fan_curve_state():
    """Firmware fan levels (1..10 per temperature step), the thermal mode, and the sensor steps they apply at."""
    if not is_legion():
        return _unsupported("Not a supported Lenovo Legion.", mode=None, levels=None, temps=None)
    try:
        raw = _fw("fan_read")
        if not isinstance(raw, dict):
            raise ValueError("Missing fan response")
    except NeedsHelper as e:
        return _unsupported(str(e), mode=None, levels=None, temps=None)
    except Exception:
        return _unsupported("Firmware fan levels could not be read.", mode=None, levels=None, temps=None)
    try:
        levels = [int(v) for v in str(raw.get("levels", "")).split(",")]
    except ValueError:
        levels = []
    if len(levels) != 10 or type(raw.get("mode")) is not int or raw.get("mode") not in FAN_MODES:
        return _unsupported("Firmware fan table has an unexpected shape.", mode=None, levels=None, temps=None)
    # Keep the thermal preset selector usable even if we cannot safely edit the custom curve.
    try:
        temps = [int(v) for v in str(raw.get("temps", "")).split(",")]
        _fan_steps(temps)
        _levels(levels)
    except ValueError:
        temps = []
    saved = _matching_fan_undo("legion_fan_undo", levels, temps)
    mode_saved = _matching_fan_undo("legion_mode_undo", raw["mode"])
    return dict(supported=True, reason="", mode=raw["mode"], mode_label=FAN_MODES[raw["mode"]], levels=levels,
                temps=temps, minimum=list(FAN_MIN_LEVELS), custom=raw["mode"] == 255,
                undo=bool(temps and saved), mode_undo=bool(mode_saved))


def _restore_fan_record(key, saved):
    """Firmware reverted the change after acknowledging it. Keep the previous Undo."""
    if saved:
        store.put(key, saved)
    else:
        store.delete(key)


class _FanRefused(RuntimeError):
    """The helper failed its preflight before invoking the firmware setter."""


def _write_fan(op, **params):
    reply = _fw(op, **params)
    if type(reply) is dict and reply == {"fan_write": "not_started"}:
        raise _FanRefused("No fan write started. Check AC power and refresh the thermal settings.")
    return reply


def set_fan_mode(target=None, undo=False):
    """Switch the Legion thermal mode (Quiet, Balanced, Performance or Custom), confirmed by readback."""
    with _LOCK:
        state = fan_curve_state()
        if not state["supported"]:
            raise ValueError(state["reason"])
        saved = _matching_fan_undo("legion_mode_undo", state["mode"])
        if undo:
            if saved.get("after") != state["mode"]:
                raise ValueError("Thermal mode changed outside Lanes. Refresh first.")
            target = saved["before"]
        if type(target) is not int or target not in FAN_MODES:
            raise ValueError("Choose Quiet, Balanced, Performance or Custom.")
        if target == state["mode"] and not undo:
            return state
        if undo:
            # Retire the older fallback before this Undo can land without a reply.
            store.put("legion_mode_undo", saved)
        else:
            _stage_fan_undo("legion_mode_undo", saved, before=state["mode"], after=target)
        if target != state["mode"]:
            try:
                result = _write_fan("fan_mode_set", before=state["mode"], next=target)
            except (NeedsHelper, _FanRefused):
                if not undo:  # The request was never submitted.
                    _restore_fan_record("legion_mode_undo", saved)
                raise
            if type(result) is not int or result != target:
                if not undo and type(result) is int and result == state["mode"]:
                    _restore_fan_record("legion_mode_undo", saved)
                raise RuntimeError("Firmware did not confirm the thermal mode.")
        after = fan_curve_state()
        if not after["supported"] or after["mode"] != target:
            if not undo and after["supported"] and after["mode"] == state["mode"]:
                _restore_fan_record("legion_mode_undo", saved)
            raise RuntimeError("The thermal mode could not be verified. Refresh before making another change.")
        if undo:
            store.delete("legion_mode_undo")
            after["mode_undo"] = False
        elif saved:
            store.put("legion_mode_undo", dict(before=state["mode"], after=target))
        return after


def apply_legion_fan_curve(points=None, undo=False, expected=None):
    """Write ten firmware fan levels in Custom mode. Confirmed by reading the table back; restored if it differs."""
    with _LOCK:
        state = fan_curve_state()
        if not state["supported"]:
            raise ValueError(state["reason"])
        if not state["custom"]:
            raise ValueError("Switch to Custom mode first. Fan levels only apply in Custom mode.")
        temps = state["temps"]
        _fan_steps(temps)
        if expected is not None and expected != dict(levels=state["levels"], temps=temps):
            raise ValueError("Fan levels or temperature steps changed. Refresh and review the curve first.")
        saved = _matching_fan_undo("legion_fan_undo", state["levels"], temps)
        if undo:
            if saved.get("after") != state["levels"] or saved.get("temps") != temps:
                raise ValueError("Fan levels or temperature steps changed outside Lanes. Refresh first.")
            points = saved["before"]
        wanted = _levels(points)
        original = _levels(state["levels"])
        if wanted == original and not undo:
            return state
        if undo:
            # Retire the older fallback before this Undo can land without a reply.
            store.put("legion_fan_undo", saved)
        else:
            _stage_fan_undo("legion_fan_undo", saved, before=state["levels"], after=points, temps=temps)
        if wanted != original:
            try:
                got = _write_fan("fan_set", before=state["levels"], levels=points, temps=temps)
            except (NeedsHelper, _FanRefused):
                if not undo:
                    _restore_fan_record("legion_fan_undo", saved)
                raise
            if got != wanted:
                restored = got == original
                if not restored:
                    try:
                        observed = [int(v) for v in str(got).split(",")]
                        _levels(observed)
                        restored = _fw("fan_set", before=observed, levels=state["levels"], temps=temps) == original
                    except Exception:
                        restored = False
                if not restored:
                    raise RuntimeError("Fan levels unconfirmed. Check cooling now, recovery was not confirmed.")
                if not undo:
                    _restore_fan_record("legion_fan_undo", saved)
                raise RuntimeError("Firmware did not confirm the fan levels. Previous levels confirmed.")
        after = fan_curve_state()
        if not after["supported"] or not after["custom"] or after["levels"] != points or after["temps"] != temps:
            if (not undo and after["supported"] and after["custom"]
                    and after["levels"] == state["levels"] and after["temps"] == temps):
                _restore_fan_record("legion_fan_undo", saved)
            raise RuntimeError("Fan settings changed or could not be verified. Check cooling and refresh.")
        if undo:
            store.delete("legion_fan_undo")
            after["undo"] = False
        elif saved:
            store.put("legion_fan_undo", dict(before=state["levels"], after=points, temps=temps))
        return after


def _fan_read(nv, dev, idx, api):
    getter = getattr(nv, api, None)
    out = ctypes.c_uint(0xFFFFFFFF)
    try:
        if getter and getter(dev, ctypes.c_uint(idx), ctypes.byref(out)) == 0:
            return out.value
    except OSError:
        pass
    return None


# Firmware calls can wait on an elevated helper. Keep the thermal guard independent.
_GPU_FAN_LOCK = threading.RLock()
_fan_guard = None


def _gpu_thermal(nv, dev):
    # NVML_TEMPERATURE_GPU = 0, NVML_TEMPERATURE_THRESHOLD_SLOWDOWN = 1.
    # Leave five degrees of margin before the manufacturer's slowdown threshold.
    temp = _fan_read(nv, dev, 0, "nvmlDeviceGetTemperature")
    slowdown = _fan_read(nv, dev, 1, "nvmlDeviceGetTemperatureThreshold")
    if temp is None or slowdown is None or not 0 < temp < 150 or not 5 < slowdown < 150:
        raise RuntimeError("GPU temperature or slowdown threshold unavailable.")
    limit = slowdown - 5
    if temp >= limit:
        raise RuntimeError(f"GPU at {temp} °C. Automatic cooling required at {limit} °C.")
    return temp, limit


def _gpu_fan_limits(nv, dev):
    """Intersect the driver-supported target range with the Lanes safety floor."""
    limits = getattr(nv, "nvmlDeviceGetMinMaxFanSpeed", None)
    low, high = ctypes.c_uint(0xFFFFFFFF), ctypes.c_uint(0xFFFFFFFF)
    try:
        if limits and limits(dev, ctypes.byref(low), ctypes.byref(high)) == 0:
            if max(30, low.value) <= high.value <= 100:
                return max(30, low.value), high.value
    except OSError:
        pass
    raise RuntimeError("Driver could not confirm a usable GPU fan target range.")


def _fan_guard_step():
    with _GPU_FAN_LOCK:
        saved = store.get("nv_fan_override")
        if not saved:
            return False
        # An unfinished write still needs recovery even if another controller
        # has since set every unattempted channel to the requested target.
        if "attempted" in saved or "previous" in saved:
            desktop_gpu_fan(undo=True)
            return False
        try:
            nv, dev = gpu._init()
            _gpu_thermal(nv, dev)
            for idx in range(saved["fans"]):
                if (_fan_read(nv, dev, idx, "nvmlDeviceGetFanControlPolicy_v2") != 1
                        or _fan_read(nv, dev, idx, "nvmlDeviceGetTargetFanSpeed") != saved["target"]):
                    raise RuntimeError("GPU fan control changed.")
        except Exception:
            desktop_gpu_fan(undo=True)
            return False
        return True


def _start_fan_guard():
    global _fan_guard
    if _fan_guard is not None and _fan_guard.is_alive():
        return

    def watch():
        global _fan_guard
        restoring = False
        while True:
            time.sleep(1)
            with _GPU_FAN_LOCK:
                try:
                    if restoring and store.get("nv_fan_override"):
                        desktop_gpu_fan(undo=True)
                    if not _fan_guard_step():
                        _fan_guard = None
                        return
                except Exception:
                    # Failed restoration retains the marker. Keep attempting auto even after cooling.
                    restoring = True

    _fan_guard = threading.Thread(target=watch, name="LanesGPUFanGuard", daemon=True)
    _fan_guard.start()


def desktop_gpu_fan(percent=None, undo=False):
    """Manual targets require control policy and target readback on every channel."""
    desktop = undo or pc_platform.chassis()[1] is False
    with _GPU_FAN_LOCK:
        saved = store.get("nv_fan_override") or {}

        def unavailable(reason, recoverable=False):
            if undo or percent is not None:
                raise RuntimeError(reason)
            return dict(supported=False, fans=0, speed=None, undo=recoverable, reason=reason)

        if not desktop:
            return unavailable("Manual GPU fans require a confirmed desktop chassis.", bool(saved))
        try:
            nv, dev = gpu._init()
        except OSError:
            return unavailable("No NVIDIA GPU detected.")
        count = ctypes.c_uint()
        if (not hasattr(nv, "nvmlDeviceGetNumFans") or nv.nvmlDeviceGetNumFans(dev, ctypes.byref(count)) != 0
                or not 1 <= count.value <= 32):
            return unavailable("GPU fan channels unavailable.")
        channels = range(count.value)
        uid = ctypes.create_string_buffer(96)
        if hasattr(nv, "nvmlDeviceGetUUID") and nv.nvmlDeviceGetUUID(dev, uid, len(uid)) == 0:
            identity = uid.value.decode("ascii", "strict")
        else:
            identity = None
        if saved and (saved.get("fans") != count.value or ("gpu" in saved and saved["gpu"] != identity)):
            return unavailable("GPU or fan count changed. Check the original GPU before restoring.")
        restore_fn = getattr(nv, "nvmlDeviceSetDefaultFanSpeed_v2", None)
        if not restore_fn:
            return unavailable("NVML default fan restore API unavailable.")

        def policy(i):
            return _fan_read(nv, dev, i, "nvmlDeviceGetFanControlPolicy_v2")

        def target(i):
            return _fan_read(nv, dev, i, "nvmlDeviceGetTargetFanSpeed")

        if undo:
            if not saved:
                raise ValueError("No Lanes fan override to restore.")
            failed, external, restored = [], [], []
            previous = saved.get("previous")
            # Older interrupted retargets did not persist a progress counter.
            # Only the previous target proves ownership in such a record.
            attempted = saved.get("attempted", 0 if previous is not None else count.value)
            for idx in channels:
                if idx >= attempted and previous is None:
                    continue  # Originally automatic and never touched by Lanes.
                current = policy(idx)
                if current == 0:
                    restored.append(idx)
                    continue
                actual = target(idx)
                if current != 1 or actual is None or actual > 100:
                    failed.append(str(idx + 1))
                    continue
                # On a retarget, an untouched channel can still belong to us
                # at the previous speed, but never at the new one.
                owned = (previous,)
                if idx < attempted:
                    owned += (saved.get("target"), saved.get("clamped", {}).get(str(idx)))
                if actual not in owned:
                    external.append(str(idx + 1))
                    continue
                try:
                    if restore_fn(dev, ctypes.c_uint(idx)) == 0 and policy(idx) == 0:
                        restored.append(idx)
                        continue
                except OSError:
                    pass
                failed.append(str(idx + 1))
            failed.extend(str(idx + 1) for idx in restored if policy(idx) != 0)
            if failed:
                raise RuntimeError("Could not confirm automatic control for GPU fans " + ", ".join(failed))
            store.delete("nv_fan_override")
            if external:
                raise RuntimeError("Changed targets left untouched. Check GPU fan(s) " + ", ".join(external))
            return dict(supported=True, fans=count.value, speed=None, undo=False, auto=True)
        if "attempted" in saved or "previous" in saved:
            return unavailable("Restore automatic cooling before changing fan targets again.", True)
        try:
            temp, limit = _gpu_thermal(nv, dev)
            minimum, maximum = _gpu_fan_limits(nv, dev)
        except RuntimeError as error:
            return unavailable(str(error), bool(saved))
        setter = getattr(nv, "nvmlDeviceSetFanSpeed_v2", None)
        if not setter or not identity:
            return unavailable("GPU identification or fan target control unavailable.", bool(saved))
        policies = [policy(i) for i in channels]
        targets = [target(i) for i in channels]
        if any(p not in (0, 1) for p in policies) or any(t is None or t > 100 for t in targets):
            return unavailable("Driver cannot verify fan policies and targets.", bool(saved))
        if any(policies) and (not saved or any(p != 1 or t != saved["target"] for p, t in zip(policies, targets))):
            return unavailable("GPU fans are under manual control outside Lanes. Check your other fan controls and confirm automatic cooling before leaving the PC unattended.", bool(saved))
        if percent is None:
            return dict(supported=True, fans=count.value, speed=targets[0], targets=targets,
                        auto=not any(policies), undo=bool(saved), temp=temp, limit=limit,
                        minimum=minimum, maximum=maximum)
        if type(percent) is not int or not minimum <= percent <= maximum:
            raise ValueError(f"Choose a desktop GPU fan speed between {minimum}% and {maximum}%.")
        _start_fan_guard()
        marker = dict(fans=count.value, target=percent, gpu=identity, attempted=0)
        if any(policies):
            marker["previous"] = saved["target"]  # recover interruption between channels
        store.put("nv_fan_override", marker)
        try:
            for idx in channels:
                # Another controller may have taken a channel while we were writing its neighbour.
                if policy(idx) != policies[idx] or (policies[idx] == 1 and target(idx) != targets[idx]):
                    raise RuntimeError(f"GPU fan {idx + 1} changed before the write. Refresh first.")
                marker["attempted"] = idx + 1
                store.put("nv_fan_override", marker)
                if setter(dev, ctypes.c_uint(idx), ctypes.c_uint(percent)) != 0:
                    raise RuntimeError(f"Driver declined fan target for GPU fan {idx + 1}.")
                # Capture an immediate driver clamp as part of this transaction only.
                # Undo still rechecks ownership, including this exact channel and result.
                actual = target(idx)
                if actual is not None and actual <= 100 and actual != percent:
                    marker["clamped"] = {str(idx): actual}
                    store.put("nv_fan_override", marker)
                if policy(idx) != 1 or actual != percent:
                    raise RuntimeError(f"Driver did not confirm the target for GPU fan {idx + 1}.")
            # A later write can affect an earlier channel. Verify the complete result before success.
            _gpu_thermal(nv, dev)
            for idx in channels:
                if policy(idx) != 1 or target(idx) != percent:
                    raise RuntimeError(f"GPU fan {idx + 1} changed during verification.")
            marker.pop("previous", None)
            marker.pop("attempted", None)
            store.put("nv_fan_override", marker)
        except Exception:
            desktop_gpu_fan(undo=True)
            raise
        return dict(supported=True, fans=count.value, speed=percent, undo=True, auto=False)


def summary():
    """Combined read-only capability summary for 1.41 hardware controls."""
    fan = fan_curve_state()
    if fan["supported"]:
        fan["model"] = machine.identify().get("model")
    return dict(
        charge=charge_state(),
        gpu_switch=gpu_switch_state(),
        keyboard_light=keyboard_lighting(),
        switches=hardware_switches(),
        gpu_fan=desktop_gpu_fan(),
        fan=fan,
    )
