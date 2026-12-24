# Lanes

A Windows 11 desktop & laptop control hub that tunes your PC only while you need it — gaming, coding, rendering, streaming, or local AI — and restores every setting cleanly when you stop.

## Highlights (`v1.60.0` development source)

- **15 Activity Modes + Custom Modes**: Gaming, Baseline, Code, Focus, Motion design, Animation, 3D & Rendering, Video editing, Streaming, Music, Battery Saver, Meetings, Local AI, Presenting, and Photo Editing.
- **Anti-Cheat Safe by Design**: Zero game injection, zero custom kernel drivers, never modifies Vanguard, FACEIT, EAC, or BattlEye. Crash watcher restores every paused process, power setting, mouse/audio profile, and desktop GPU fan target automatically.
- **Laptop & Desktop Hardware Controls**: Windows power plan/policy overrides, Lenovo Legion thermal presets, EnergyDrv Conservation (charge limit) & Rapid Charge, GPU MUX / iGPU switching, custom fan curve designer + Legion firmware table apply, NVML desktop GPU fan control, and keyboard lighting.
- **Mouse & Keyboard Programming**: Logitech HID++ 2.0 DPI, polling rate, onboard profile backup & CRC-verified slot writes, button remapping (Left/Right click protected), Raw Accel curve management, anti-cheat-guarded macros, and per-mode Windows Dynamic Lighting (`LampArray`) RGB.
- **GPU & Monitoring**: Intel PresentMon FPS & 1% lows, floating performance overlay, NVIDIA per-game DRS tuning (frame limit, Low Latency, Power Mode, Texture Quality), AMD ADL2 & Intel IGCL interfaces, display driver update verification, plus HWiNFO64 / LibreHardwareMonitor / ACPI sensors.
- **System-Wide Audio & Native Tray Controls**: Per-mode audio routing & app mixer, managed Equalizer APO playback & capture DSP (10-band EQ, channel mix, spatial crossfeed, mic rumble/voice cut), plus native Windows Power Mode, Light/Dark theme, Display Refresh Rate (`Hz`), Do Not Disturb, and Taskbar controls.
- **Desktop boxes**: Real folders, notes, to-do lists and a clock on your desktop, behind your windows. They remember their place for each set of screens and close while you play.
- **Performance check**: Finds what holds your frame rate back, such as memory below its rated speed, a screen at the wrong refresh rate or Resizable BAR being off, says what each fix is worth, and puts back anything it changes. Removes apps that came with the PC, for you or for everyone on it.
- **App report**: pick any installed app and see who made it, whether it's signed, its licence, waiting updates, what it uses, what runs by itself and what could drive it. The app isn't started and its code isn't read.
- **Command line**: `lanes status`, `mode`, `find`, `download`, `tidy` and `ram`, for you, scripts and AI apps. Off until you switch it on in Settings. Moving files asks in Lanes first, and it can't delete, uninstall or change settings.
- **Search & Downloads**: Find files by name or by the words inside PDFs, Office files, notes, code and screenshots, with the index kept on your PC. Download files, videos or their sound from a link, with pause and resume, a speed limit and later starts. Pick from every file a web page links to, take a numbered series, check a file against its checksum, carry on from a new link when the old one runs out, and sleep or shut down when all is finished. Tidy your Downloads and other folders into folders by rules you can change, with a list to approve first and Undo.
- **Cleanup & Local AI Queue**: Junk/duplicate/storage analyzer with a Recycle Bin button, project junk (`node_modules`, `venv`, build output), old installers, uninstall leftovers, Microsoft Store apps, apps that came with Windows (with advice, and a way back), a never-clean list, Windows drive optimize, privacy permission review, backup-first orphan task & Win32 service cleanup, local Ollama/LM Studio/CLI verification, multi-GPU VRAM budgeting, Ollama VRAM unload, and GGUF GPU layer recommendations.

## Install & Run

### Option 1 — Download with Python included (no setup needed)
From `v1.55.0`, each release carries `Lanes-Setup-<version>.exe`: download it and open it. `Lanes-<version>-win64.zip` is the same thing as a folder (from `v1.50.0`): extract it and double-click **Lanes Setup**. Setup looks at the PC first. A new PC gets **Install**; a PC that already has Lanes gets **Update** (when the download is newer), **Repair** and **Uninstall**. It installs for your account only, needs no administrator and no Python. Lanes starts through the signed `pythonw.exe` in its own folder, so Smart App Control stays on. Setup itself is not signed yet, so Windows may ask before running it or, with Smart App Control on, refuse it; use Option 2 then.

Build it yourself with `python -B build/make_bundle.py`.

### Option 2 — Signed Python Runtime Install (from source)
Windows 11 Smart App Control blocks unsigned standalone `.exe` builds. Launching Lanes through the official Python Software Foundation–signed `pythonw.exe` keeps Smart App Control fully enabled with zero blocks:

```powershell
# Install Python 3.14 (x64) from python.org, then:
python -m pip install -r build/requirements.txt
python -B build/install_runtime.py
```

### Option 3 — Latest Published Release (`v1.40.0`)
Download from [GitHub Releases](https://github.com/shihaanhussain/lanes/releases/latest). Free trusted CA signing via [SignPath Foundation](https://signpath.org) is wired in [`.github/workflows/build-and-sign.yml`](.github/workflows/build-and-sign.yml) for signed `2.0` binary releases.

## Testing

```powershell
# Run the 44 isolated Python source test suites (add --all for 17 more that read this PC)
python -B tests/run_checks.py

# Run JS syntax checks and network watcher unit tests
node --check web/app.js
node --check web/controls_v2.js
node tests/network_watch_test.cjs

# Run full live WebView2 end-to-end self-test (uses throwaway temp profile)
pythonw -B lanes_app.pyw --selftest report.json
```

## License

MIT — see [`LICENSE`](LICENSE).
