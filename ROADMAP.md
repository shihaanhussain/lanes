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

# Planned versions after 1.52.0 (written 24 December 2026)

Order agreed with the owner in outline; each version still gets its own design and a yes before it is built. The rules
above apply. Anything that talks to another device or program is off until the user turns it on.

## 1.53: Downloads that keep going (built 24 December 2026)

- Fetch ffmpeg and yt-dlp for the user and keep them current, only after a click. Without them the basic formats stay.
- Save the list; pause and resume, also after a restart, where the site allows it.
- Ordinary file links with several connections, many links at once, a speed limit that can drop during games, start later.
- Prompted by Gopeed (GPL-3.0) and FluxDown (AGPL-3.0): ideas only, no code.

## 1.54: Performance check (built 24 December 2026)

- What holds the frame rate back, what each fix is worth, one-click changes with Undo, and BIOS steps in plain words.
- Apps that came with the PC, removed for everyone, and makers' trials.

## 1.55: Desktop (built 24 December 2026)

- Boxes on the desktop that show real folders, notes, to-dos and the clock, placed per screen. Files stay ordinary files.
- Prompted by DeskBox (GPL-3.0): ideas only, no code. Nothing is drawn over a game, and it all closes in a gaming mode.
- Later: drag files into a box, thumbnails, boxes grouped in tabs, clipboard history, weather and music.

## 1.56: Tidy your folders (built 24 December 2026)

- Loose files in Downloads and other chosen folders sorted by rules, with a list to approve, Undo, and new files on
  Off, Suggest or Automatic.
- Prompted by Mouzi (MIT): ideas only, no code.

## 1.57: Lanes from the command line (built 24 December 2026)

- `lanes status`, `mode`, `tidy`, `download`, `find` and `ram`, for scripts and AI apps. Plain text, or `--json`.
- Off until the user turns on "Let scripts and AI apps use Lanes" in Settings. That also adds `lanes` to the user's
  PATH; turning it off or uninstalling takes it out again.
- A command talks to the running Lanes through a named pipe for this Windows user only, with a key kept in Lanes'
  folder. No network port. If Lanes is closed, the command says so.
- Three levels. Looking (status, find, previews) just answers. Doing (mode, downloads, free RAM) works and shows in a
  list of recent commands. Moving files (`tidy --go`, undo) asks in Lanes first.
- Not reachable at all: deleting, uninstalling, admin changes, Lanes' own settings, starting other programs, anything of
  Riot, Vanguard or FACEIT. While a game's mode is on, only `status` and `mode off` answer.
- The same commands become the tools of AI control (1.66). Prompted by CLI-Anything (Apache-2.0): the idea only.
- Where Smart App Control blocks the small `lanes` program, a script takes its place. `lanes status` takes about a second.

## 1.58: App report (built 24 December 2026)

- Pick any installed app, free or paid, and see: who makes it and whether it is signed, version, size and where its files
  are, what it starts with Windows, the RAM, processor and internet it uses, and whether an update is waiting.
- Licence: open source, free or paid where the app's own licence file or winget's catalogue says so; otherwise "not known".
- What can drive it: its own command line, Windows automation (COM), scripts, plug-ins or a local interface. Found from
  its files and its registration in Windows; the app is not started to find out.
- Also as `lanes apps` and `lanes app <name>`, so an AI app can see what it could use.
- Read-only. No unpacking or reading of an app's code, nothing about getting round a licence, and Riot, Vanguard and
  other anti-cheat are left out. Results stay on this PC.
- winget knew the licence of 44 of the 45 apps checked on the desktop. Apps it doesn't know use their own licence file, or say "not known".

## 1.59: Download extras (built 24 December 2026)

- Every file on a page, numbered links, checksum check, a new link for a stopped download, sleep or shut down when all
  is finished.

## 1.60: Downloads from more sites (built 24 December 2026)

- Reddit posts (videos, pictures, galleries, share links) through a window where the user passes Reddit's own check.
- **Open the site**: for a page Lanes can't read by itself, play the video in a Lanes window and pick from what it played.
- Pages always match the installed version after an update; Update works through signed Python.

## 1.61: Files

- A Files tab: folder tabs, tags, preview, copy, move, rename, recycle, with Search inside it. File Explorer stays.
- Search reads scanned PDFs and old Office files. One "do this next" line on Overview.

## 1.62: Windows settings

- Privacy, taskbar, Start and Explorer settings, each showing its present state and with Undo; app installs with winget.
- Compress game folders with Windows' own compression.
- Left out: lowering UAC, turning off updates or virus protection, custom Windows installers.
- Written from Microsoft's documentation. Winhance's licence doesn't allow its code or settings list here.

## 1.63: Torrents and magnet links

- Through aria2 (GPL-2.0) as a separate program the user chooses to install; Lanes talks to it on this PC only.
  libtorrent had no build for Python 3.14 in December 2026.
- Choose files inside a torrent, limit upload, stop sharing at a set ratio, pause during games.
- Say plainly that other people in a torrent can see the user's internet address.
- To check first: whether Smart App Control allows aria2, and what routers and firewalls need.

## 1.64: Send to Lanes from the browser

- A small extension for Edge, Chrome and Firefox: a right-click "Download with Lanes" first, taking over all downloads
  as a choice. It reaches Lanes through the browser's own native messaging, with no open port.
- Needs the owner: store accounts, and Google's one-time fee for the Chrome store. Edge and Firefox come first.

## 1.65: Lanes on your phone

- A page on the home network, opened by scanning a code: see the PC, change mode, add and pause downloads.
- Off by default. Each phone is approved on the PC and can be removed. No file browsing, no admin actions, nothing
  reachable from outside the home. Needs a security review before release.

## 1.66: AI control

- An MCP server on top of the 1.57 commands, started by the AI app on this PC, with no open port: search files, manage downloads, read the PC's state.
- The user picks which actions are allowed. Deleting, uninstalling and admin actions always ask in Lanes. Nothing in
  Riot, Vanguard or FACEIT is reachable, and it stops while a protected game runs.

## 1.67: The same Lanes on every PC

- Sync settings and modes through a folder the user already has, such as OneDrive. No Lanes account and no server.
  The search index, history and anything private stay on each PC.
- A real cloud account needs a paid server and someone to run it, so it waits for the owner's decision.

## Not dated

- eD2K: few people still use it and there is no maintained library that suits Lanes. Look again after 1.63.
- Window layouts and virtual desktops per mode.
- The Android version of the app remover, over USB.
- 2.0 still waits for tests on the laptop and on AMD and Intel hardware, and for a signed download.
