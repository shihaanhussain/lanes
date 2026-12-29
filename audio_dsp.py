"""1.43 System-wide audio processing: Equalizer APO managed includes, spatial crossfeed & mic DSP.

Never fakes system-wide processing when Equalizer APO / Windows APO endpoints are absent.
All config.txt edits create a verified backup first and support clean 1-click detach/undo.
"""
import hashlib, os, tempfile, threading, uuid
from pathlib import Path
import lanes, mode_devices, store, tweaks

_LOCK = threading.RLock()
PLAYBACK_INCLUDE = "Include: Lanes-playback.txt"
CAPTURE_INCLUDE = "Include: Lanes-capture.txt"
SPATIAL_PRESETS = {
    "off": [],
    "mild": [
        "# Lanes crossfeed: mild headphone soundstage",
        "Copy: L=0.85*L+0.15*R R=0.85*R+0.15*L",
        "Filter: ON LP Fc 700 Hz",
    ],
    "studio": [
        "# Lanes crossfeed: studio monitor blend",
        "Copy: L=0.78*L+0.22*R R=0.78*R+0.22*L",
        "Filter: ON LP Fc 650 Hz",
    ],
    "wide": [
        "# Lanes spatial width enhancement",
        "Copy: L=1.10*L-0.10*R R=1.10*R-0.10*L",
    ],
}
MIC_NOISE_MODES = {
    "off": ["# Lanes capture DSP inactive"],
    "rumble": [
        "# Lanes capture DSP: 80 Hz rumble filter",
        "Filter: ON HPQ Fc 80 Hz Q 0.707",
    ],
    "voice": [
        "# Lanes capture DSP: voice clarity + rumble cut",
        "Filter: ON HPQ Fc 100 Hz Q 0.707",
        "Filter: ON PK Fc 250 Hz Gain -2.0 dB Q 1.2",
        "Filter: ON PK Fc 3200 Hz Gain 2.0 dB Q 1.0",
    ],
    "broadcast": [
        "# Lanes capture DSP: aggressive low-cut + vocal presence",
        "Filter: ON HPQ Fc 120 Hz Q 0.8",
        "Filter: ON PK Fc 200 Hz Gain -3.0 dB Q 1.0",
        "Filter: ON PK Fc 3500 Hz Gain 2.5 dB Q 1.1",
        "Filter: ON LP Fc 12000 Hz",
    ],
}


def apo_config_dir():
    """Locate Equalizer APO config folder via registry or default Program Files path."""
    try:
        import winreg
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(root, r"SOFTWARE\EqualizerAPO") as k:
                    val = winreg.QueryValueEx(k, "ConfigPath")[0]
                    if val and Path(val).is_dir():
                        return Path(val)
            except OSError:
                continue
    except ImportError:
        pass
    default = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "EqualizerAPO" / "config"
    return default if default.is_dir() else None


def status():
    """Honest status of system-wide Equalizer APO and Windows spatial sound availability."""
    cfg_dir = apo_config_dir()
    cfg_file = cfg_dir / "config.txt" if cfg_dir else None
    installed = bool(cfg_file and cfg_file.is_file())
    playback_attached = False
    capture_attached = False
    if installed:
        try:
            lines = [ln.strip() for ln in cfg_file.read_text(encoding="utf-8", errors="replace").splitlines()]
            playback_attached = PLAYBACK_INCLUDE in lines
            capture_attached = CAPTURE_INCLUDE in lines
        except OSError:
            pass
    return dict(
        apo_installed=installed,
        config_dir=str(cfg_dir) if cfg_dir else None,
        playback_attached=playback_attached,
        capture_attached=capture_attached,
        spatial_presets=list(SPATIAL_PRESETS),
        mic_modes=list(MIC_NOISE_MODES),
        active_spatial=store.get("dsp_spatial", "off"),
        active_mic=store.get("dsp_mic_mode", "off"),
    )


def _admin_write(path, before, data):
    """Retry a user action through Windows consent. Never elevate a path from HKCU."""
    import base64
    if (path.name not in ("config.txt", "Lanes-playback.txt", "Lanes-capture.txt")
            or path.parent != tweaks._program_files() / "EqualizerAPO" / "config"):
        raise PermissionError("For a custom Equalizer APO folder, use the manual setup.")
    expected = hashlib.sha256(before).hexdigest() if before is not None else "missing"
    digest = hashlib.sha256(data).hexdigest()
    # Don't expose the user's config in process arguments. Recreate the one
    # include change in the administrator process from the checked original.
    header = f"$name='{path.name}'; $expected='{expected}'; $digest='{digest}'\n"
    if path.name == "config.txt":
        for directive in (PLAYBACK_INCLUDE, CAPTURE_INCLUDE):
            line = directive.encode()
            old = any(x.strip() == line for x in before.splitlines())
            new = any(x.strip() == line for x in data.splitlines())
            if old != new:
                break
        else:
            raise ValueError("No include change requested.")
        header += f"$directive='{directive}'; $enable=$" + str(new).lower() + "\n"
    else:
        header += "$payload='" + base64.b64encode(data).decode("ascii") + "'\n"
    script = header + r"""
$ErrorActionPreference='Stop'
$apo = Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'EqualizerAPO'
$dir = Join-Path $apo 'config'
$file = Join-Path $dir $name
foreach($item in @($apo,$dir,$file)){
    if((Test-Path -LiteralPath $item) -and ((Get-Item -LiteralPath $item -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)){ exit 1 }
}
function Get-Digest($path) {
    $hash = [Security.Cryptography.SHA256]::Create()
    $inputFile = [IO.File]::OpenRead($path)
    try { return [BitConverter]::ToString($hash.ComputeHash($inputFile)).Replace('-','') }
    finally { $inputFile.Dispose(); $hash.Dispose() }
}
function Check-Target {
    if($expected -eq 'missing'){
        if(Test-Path -LiteralPath $file){ throw 'Target appeared' }
    } elseif((Get-Digest $file) -ne $expected){ throw 'Target changed' }
}
Check-Target
if($name -eq 'config.txt'){
    $encoding = [Text.Encoding]::GetEncoding(28591)
    $text = $encoding.GetString([IO.File]::ReadAllBytes($file))
    if($enable){
        $nl = if($text.Contains([Environment]::NewLine)){[Environment]::NewLine}else{[string][char]10}
        if($text -and $text -notmatch '[\r\n]\z'){ $text += $nl }
        $text += $directive + $nl
    }else{
        $pattern = '(?m)^[ \t]*' + [regex]::Escape($directive) + '[ \t]*(?:\r\n|\n|\z)'
        $text = [regex]::Replace($text,$pattern,'')
    }
    $bytes = $encoding.GetBytes($text)
}else{
    $bytes = [Convert]::FromBase64String($payload)
}
$tmp = Join-Path $dir ([IO.Path]::GetRandomFileName())
$stream = [IO.File]::Open($tmp,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
try {
    try { $stream.Write($bytes,0,$bytes.Length) } finally { $stream.Dispose() }
    if((Get-Digest $tmp) -ne $digest){ throw 'Verification failed' }
    Check-Target
    if($expected -eq 'missing'){ [IO.File]::Move($tmp,$file) }
    else{ [IO.File]::Replace($tmp,$file,[NullString]::Value) }
} finally { [IO.File]::Delete($tmp) }
"""
    if not tweaks._elevated(script) or path.read_bytes() != data:
        raise PermissionError("Windows permission was declined or Equalizer APO could not verify the change.")


def _atomic_write(path, text, before):
    data = text if isinstance(text, bytes) else text.encode("utf-8")
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(data)
        if before is None:
            os.rename(tmp, path)
        elif path.read_bytes() == before:
            os.replace(tmp, path)
        else:
            raise ValueError("Equalizer APO settings changed. Check them and try again.")
        if path.read_bytes() != data:
            raise RuntimeError(f"Could not verify write to {path.name}.")
    except PermissionError:
        _admin_write(path, before, data)
    finally:
        if tmp and tmp.exists():
            tmp.unlink(missing_ok=True)


def attach_include(kind="playback", enable=True):
    """Safely attach or detach Lanes include directive in Equalizer APO config.txt with verified backup."""
    if kind not in ("playback", "capture") or type(enable) is not bool:
        raise ValueError("Choose playback or capture include and enable=True/False.")
    directive = PLAYBACK_INCLUDE if kind == "playback" else CAPTURE_INCLUDE
    with _LOCK:
        cfg_dir = apo_config_dir()
        if not cfg_dir or not (cfg_dir / "config.txt").is_file():
            raise ValueError("Equalizer APO is not installed. Install Equalizer APO to enable system-wide DSP.")
        cfg = cfg_dir / "config.txt"
        before = cfg.read_bytes()
        if b"\0" in before:
            raise ValueError("This config file uses an unsupported encoding.")
        directive = directive.encode("ascii")
        lines = before.splitlines(keepends=True)
        present = any(ln.strip() == directive for ln in lines)
        if enable and present:
            return status()
        if not enable and not present:
            return status()
        # Back up original config.txt with SHA-256 verification before modifying
        bdir = lanes.HOME / "audio_backups"
        bdir.mkdir(parents=True, exist_ok=True)
        backup = bdir / f"config-{uuid.uuid4().hex}.txt"
        with backup.open("xb") as f:
            f.write(before)
        if hashlib.sha256(backup.read_bytes()).digest() != hashlib.sha256(before).digest():
            raise RuntimeError("Backup verification failed; config.txt left unchanged.")
        if enable:
            nl = b"\r\n" if b"\r\n" in before else b"\n"
            if before and not before.endswith((b"\r", b"\n")):
                lines.append(nl)
            new_lines = lines + [directive + nl]
        else:
            new_lines = [ln for ln in lines if ln.strip() != directive]
        _atomic_write(cfg, b"".join(new_lines), before)
        store.put("apo_config_backup", str(backup))
        return status()


def build_playback_dsp(gains, mix="stereo", spatial="off"):
    """Build full Equalizer APO playback script combining 10-band EQ, channel mix, and spatial crossfeed."""
    if spatial not in SPATIAL_PRESETS:
        raise ValueError("Choose a valid spatial preset: off, mild, studio, or wide.")
    base = mode_devices.eq_text(gains, mix).rstrip("\n")
    extra = SPATIAL_PRESETS[spatial]
    # Extra headroom when widening stereo to prevent digital clipping
    if spatial == "wide":
        extra = ["Preamp: -1.5 dB"] + extra
    lines = [base] + extra
    return "\n".join(lines) + "\n"


def apply_playback_dsp(gains, mix="stereo", spatial="off"):
    """Write validated system-wide playback EQ + spatial DSP to Equalizer APO Lanes-playback.txt."""
    text = build_playback_dsp(gains, mix, spatial)
    with _LOCK:
        cfg_dir = apo_config_dir()
        if not cfg_dir or not (cfg_dir / "config.txt").is_file():
            raise ValueError("Equalizer APO config folder not found.")
        out = cfg_dir / "Lanes-playback.txt"
        import mode_eq
        override = mode_eq.save_default(gains, mix, spatial)
        store.put("dsp_spatial", spatial)
        return dict(path=str(out), spatial=spatial, mix=mix, bytes=len(text), override=override)


def build_capture_dsp(mode="off", preamp_db=0):
    """Build Equalizer APO capture (microphone) noise-cut & voice-clarity DSP configuration."""
    if mode not in MIC_NOISE_MODES:
        raise ValueError("Choose a valid microphone DSP mode: off, rumble, voice, or broadcast.")
    if type(preamp_db) not in (int, float) or not -12 <= preamp_db <= 12:
        raise ValueError("Microphone preamp must be between -12 dB and +12 dB.")
    lines = list(MIC_NOISE_MODES[mode])
    if mode != "off" and preamp_db:
        lines.insert(1, f"Preamp: {preamp_db:+.1f} dB")
    return "\n".join(lines) + "\n"


def apply_capture_dsp(mode="off", preamp_db=0):
    """Write validated system-wide microphone DSP chain to Equalizer APO Lanes-capture.txt."""
    text = build_capture_dsp(mode, preamp_db)
    with _LOCK:
        cfg_dir = apo_config_dir()
        if not cfg_dir or not (cfg_dir / "config.txt").is_file():
            raise ValueError("Equalizer APO config folder not found.")
        out = cfg_dir / "Lanes-capture.txt"
        _atomic_write(out, text, out.read_bytes() if out.exists() else None)
        store.put("dsp_mic_mode", mode)
        return dict(path=str(out), mode=mode, preamp_db=preamp_db)


def windows_spatial_encoders():
    """List installed Windows Spatial Audio encoders (Windows Sonic, Dolby Atmos, DTS) from registry."""
    found = []
    try:
        import winreg
        path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Audio\SpatialAudioEncoders"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as k:
            count = winreg.QueryInfoKey(k)[0]
            for i in range(count):
                sub = winreg.EnumKey(k, i)
                try:
                    with winreg.OpenKey(k, sub) as sk:
                        name = winreg.QueryValueEx(sk, "FriendlyName")[0]
                except OSError:
                    name = sub
                found.append(dict(id=sub, name=str(name)))
    except OSError:
        pass
    return found
