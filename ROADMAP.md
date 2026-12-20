# Lanes roadmap: one app instead of the maker software

Goal: on any Windows laptop or desktop, Lanes recognises the hardware and does what the maker apps do, so they can
be removed. Each phase ships as its own release, fully tested, and leaves Lanes working if a later phase never comes.

## Rules every phase keeps

1. **Never inject into a game, never touch anti-cheat.** No overlay drawn inside a game, no hooks, no memory reads.
   Riot, Vanguard, FACEIT, EAC, BattlEye and the like are never closed, changed or uninstalled.
2. **No kernel driver of Lanes' own.** Only the makers' documented interfaces (WMI, HID, NVAPI, ADL, DDC/CI) and
   signed drivers that are already installed or carried unchanged (the Lanes Mouse driver).
3. **Read before write, and every write can be undone.** A setting Lanes changes is read first and put back when
   the mode ends or on Undo. Firmware settings are only written with values the firmware itself listed.
4. **Unknown hardware is left alone.** A control appears only when the exact device answered the exact question.
   A failed answer hides the control; it never guesses.
5. **Removing an app is the user's choice, after its replacement works.** Lanes says "replaced" only when its own
   version of that feature is switched on and working on this PC.
6. **Own code only.** GPL projects (G-Helper, Legion Toolkit, OpenRGB, libratbag) are not copied. Protocols are
   implemented from the makers' documents and from what the device itself reports.
7. **Every module has a test with a fake device** that runs anywhere, plus a read-only check on real hardware.

## Phase 1: know the PC, and what Lanes replaces (1.21.0)

- `machine.py`: maker, model, family, CPU, GPUs, laptop or desktop, mice, keyboards and headsets by USB maker.
- A catalogue of maker apps (mouse, laptop, GPU, network, audio, RGB, monitoring, cleaners), each with what Lanes
  covers today and what it doesn't yet.
- PC tab card "Maker apps": each app found on this PC with its memory use, startup, services, and a verdict:
  replaced (remove it), partly (keep for X), keep. Actions: stop it starting with Windows, uninstall (its own
  uninstaller), go to the Lanes feature that replaces it.

## Phase 2: laptop maker controls (1.22.0)

Lenovo first (this PC), then ASUS, MSI, Dell/Alienware, HP Omen, Acer, Razer.
- Power mode (Quiet / Balanced / Performance / Custom) per Lanes mode.
- Battery: charge limit (conservation), rapid charge.
- GPU mode (hybrid / dGPU only) where the firmware offers it, with the restart it needs.
- Keyboard backlight, Fn lock, touchpad lock.
- Fan readings; fan curves only where the firmware exposes them.

## Phase 3: mice, keyboards and headsets (1.23.0)

Logitech first (HID++ 2.0), then Razer, SteelSeries, Corsair, Wooting, HyperX.
- Mouse: DPI (done in 1.20.0), DPI steps, polling rate, button mapping, onboard memory profiles, battery.
- Keyboard: profiles, actuation (Wooting analog), lighting brightness/colour.
- Headset: battery, sidetone, mic mute and EQ where the protocol allows.

## Phase 4: graphics, monitoring and drivers (1.24.0)

NVIDIA, AMD and Intel.
- Driver: newest version, download from the maker only, checksum, clean install with the maker's own installer.
- Per-game graphics settings through the driver's profiles.
- FPS, frame time, GPU/CPU load and temperatures in a separate always-on-top window (never inside the game).
- BIOS and chipset: model-exact links for the laptop makers of Phase 2, version compare where the maker publishes it.
- Windows Update and optional driver updates with install from Lanes.

## Phase 5: network (1.25.0)

- Connection health: two adapters on one network, stale routes, DNS, MTU, Wi-Fi signal and band.
- Fix buttons for each (the dead Wi-Fi route fix of 18 Dec 2026 becomes one).
- Ping and jitter to game servers (Riot, Steam, FACEIT), history per day.
- Per-app limits (exists) and a game-first priority.

## Phase 6: audio (1.26.0)

- Output and input device per mode, volumes per app per mode.
- Mic check and level, headset detection.
- EQ presets only through Windows' own audio effects where the device offers them.

## Phase 7: cleanup and privacy (1.27.0)

- Remove the replaced apps in one pass (restore point first, each app's own uninstaller).
- Leftover services, scheduled tasks and folders of removed maker apps.
- Windows extras people don't use (Widgets, Phone Link, Copilot prompts), each reversible.

## Phase 8: ready for everyone (1.28.0)

- Code signing (Microsoft Trusted Signing), so Smart App Control trusts Lanes.
- Private source repository and CI that runs every test on each change.
- Beta channel, hardware reports ("works on my model"), public download page.
