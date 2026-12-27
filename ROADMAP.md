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

- Mouse profiles for every maker. The page is called "Mouse profiles" and names the mouse you have (1.63), but the settings
  inside a mouse can only be changed on Logitech ones so far. Each maker has its own protocol; libratbag (MIT) documents
  several. Every maker needs its own mouse to test on before Lanes writes to it.

# Planned versions after 1.52.0 (written 24 December 2026)

The owner's goal for the sidebar (24 December 2026): eight more tools, down to the bottom. In order: Screenshots and Screen recorder (1.63), Files (1.64), Apps (1.65), Torrents (1.66), Phone (1.67), AI and Proxies (1.68), VPN (1.70); Lanes Browser after that. A line appears only when its tool works.

The new home screen (24 December 2026, approved and built in 1.63; One row is the default, the big card opens from it as "Browse modes", the rest is in Look and feel): a mix of the mockups "One at a time" and
"Control centre". One large mode with its neighbours at the sides, quick controls below, a dock of tools, All tools for the
rest. Look and feel, modelled on the owner's own TV launcher: light, dark or true black; ten themes or a colour of your own;
moods (road lights, live weather, snow, Christmas, storm, cosy, cinema night, autumn, off); frost, crystal or basalt; a
backdrop or your own picture; three layouts, three sizes, and what shows. Rules: words stay readable on any colour or
picture; everything stands still in a game, behind other windows and with reduced motion; live weather is off until turned
on, because it needs a place and the internet. The launcher is GPL-3.0, so its code isn't copied. Design sources: unprompted
(MIT, its checklist), Galaxy by Uiverse (MIT, small controls, with credit), Vue Bits (Commons Clause: ideas only, its parts
can't be passed on or ported). ai-memory (MIT) is for coding assistants, so it isn't part of Lanes.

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
- The same commands become the tools of AI control (1.68). Prompted by CLI-Anything (Apache-2.0): the idea only.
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

## 1.61: Clean and simple (built 24 December 2026)

Asked for by the owner on 24 December 2026: 11 tabs with about 63 boxes feel cramped, and lists of processes mean nothing to someone who isn't technical.

- A sidebar in five groups instead of a row of 11 tabs. The mode panel and gauges stay on Overview only.
- Each section opens as a short underlined list: a name and one plain line. Open one to get its controls. Nothing is removed.
- One table style everywhere: thin lines, no boxes in boxes, no package names. Technical details are behind "Details".
- Apps, processes and services get a plain sentence on what they do and whether they are safe to close. An unknown one says so.
- The README opens with an install guide for each kind of PC.
- Not done, for later: the present state on each row, and a few lines to paste that open the Setup window from a published release.

## 1.62: Send to Lanes from the browser (built 24 December 2026)

- Ctrl+Alt+D downloads from the page in front in Chrome, Edge, Brave or Firefox, Ctrl+Alt+V the copied link. Both can also be put on keys of your own.
- Right-click a page, link, picture or video and choose Download with Lanes: a small add-on that reaches Lanes through the browser's own native messaging, with no open port. Added by hand for now.
- Every tool has its own line in the sidebar. A tool that isn't built yet gets its line when it is: Screenshots, Apps, Torrents, Browser, AI, VPN, Proxies.
- Overview's top moves: light trails on slanted lanes, faster the harder the PC works (the owner's pick from four designs, 24 December 2026).
- Internet speed. Disk space with a folder tree that opens in place.
- Later: the browser stores (Edge and Firefox are free but need the owner's account; Chrome's has a one-time fee), and taking over all downloads.

## 1.63: Screenshots and screen recording (built 24 December 2026)

- An area, a window, the whole screen or a long page; arrows, text, boxes, blur, numbers; copy, save, pin on top; text from a picture. Ctrl+Alt+S, approved by the owner.
- Record the screen, a window or an area, with the PC's sound and the microphone, as a video or a GIF. Uses the graphics card's own encoder. No streaming and no scenes.
- After a capture, choose what happens by itself: copy it, save it, open it for marking up. A colour picker, a ruler, and a history of captures.
- Stills from a video: open a file or a downloaded trailer, step frame by frame, save the exact frame as a full-size PNG, or let Lanes pick one sharp still per scene. Taken from the file with ffmpeg, so a 4K video gives 3840-wide stills. HDR is turned into normal colours. Copy-protected films can't be captured.
- Prompted by ShareX, Greenshot, Flameshot and OBS Studio (all GPL): ideas only, no code. ShareX's automatic uploads are left out: a capture stays on the PC. Off while an anti-cheat game runs.

## 1.64: Files and Convert (built 25 December 2026)

- A Files tab: folder tabs, tags, preview, copy, move, rename, recycle, with Search inside it. File Explorer stays.
- Search reads scanned PDFs and old Office files. One "do this next" line on Home.
- Convert: drop files in, pick what they should become, all on this PC with no upload and no size limit. Pictures (PNG, JPG, WebP, AVIF, HEIC where Windows can read it), sound and video through the ffmpeg Lanes already installs, many at once, originals kept. Prompted by VERT (AGPL-3.0): ideas only, no code.
- Documents, asked for by the owner: Word, Excel, PowerPoint, OpenDocument, PDF, web pages and text. Microsoft Office does them where it is installed, or LibreOffice (MPL-2.0), which Lanes offers to get. A PDF becomes a Word document without either: words, sizes and pictures, but tables and columns turn into plain paragraphs.
- From the list of tools on jellykit.site, ideas only: rename many, zip and unzip, join PDFs, take pages out, what a file really is, checksums, comparing two files, size limits and removing hidden photo details. Left out: calculators, photo effects, and removing watermarks or PDF passwords.
- For a later version: trim and crop video, rotate pages, number pages, sign and black out PDFs.

## 1.64.1: Lighter, and a fuller Home (built 25 December 2026)

- Lanes must cost next to nothing itself: settings are read over one connection, the page hardly asks while it's hidden, and nothing is redrawn when nothing moves.
- The dock runs from edge to edge with as many tools as fit. Beside the clock: what's playing, internet speed and free disk space.

## 1.64.2: A fault hunt (built 25 December 2026)

- Every engine file was read for faults, and the page was checked in sections. No new features.
- Undo and restore keep the first value and carry on past one failure. Nothing already saved is written over.

## 1.65: Apps (built 25 December 2026)

- **Apps**, a place of its own: find, install, update and remove programs from winget, one at a time or all together, with the maker, the source and any admin prompt shown before anything starts. Prompted by UniGetUI (MIT).
- Hold an app at its version, skip an update, and save the list of installed apps to put them on a new PC.
- **Good free apps**: a short list of open-source programs for Windows with one line on each, such as 7-Zip, VLC, Joplin, KeePassXC, LocalSend, Krita, LibreOffice and qBittorrent. Installed through winget from their makers; Lanes bundles none.

## Later, no version yet: Windows settings and smaller game folders

- Each needs its design picked first.
- Scoop and Chocolatey in Apps, when they're already on the PC.
- Privacy, taskbar, Start and Explorer settings, each showing its present state and with Undo.
- Compress game folders with Windows' own compression.
- Left out: lowering UAC, turning off updates or virus protection, custom Windows installers.
- Written from Microsoft's documentation. Winhance's licence doesn't allow its code or settings list here.

## 1.66: Torrents and magnet links (built 25 December 2026)

- Through libtorrent (BSD), the engine qBittorrent uses. It had no build for Python 3.14 in December 2026, so it runs in its own small Python 3.13 that comes with Lanes.
- Choose files inside a torrent, limit upload, stop sharing at a set ratio, pause during games.
- Say plainly that other people in a torrent can see the user's internet address.
- Still to check: whether Smart App Control allows the engine, whose main file isn't signed, and a public torrent.

## 1.67: Lanes on your phone (built 25 December 2026)

- A page on the home network, opened by scanning a code: see the PC, change mode, add and pause downloads.
- Send files between phone and PC over the home network, in the phone's own browser, so nothing needs installing on the phone. Play, pause and volume from the phone.
- Off by default. Each phone is approved on the PC and can be removed. No file browsing, no admin actions, nothing
  reachable from outside the home.
- Still to check: a real iPhone and Android phone, and the Windows Firewall question.

## 1.68: AI and proxies (built 26 December 2026)

- Both pages come in three layouts, picked in Settings, Page layouts.
- Proxies: most Windows apps, Lanes' downloads and torrents each go through their own proxy or direct, HTTP or SOCKS5, with a test. Windows' own setting is put back when Lanes closes, crashes or loses power. One proxy for one app needs a driver, so it isn't built.
- An MCP server on top of the 1.57 commands, started by the AI app on this PC, with no open port: search files, manage downloads, read the PC's state.
- The user picks what each app does by itself, asks first or never does. Deleting, uninstalling and admin actions aren't offered. Nothing in
  Riot, Vanguard or FACEIT is reachable, and it stops while a protected game runs.
- Still to check: a real AI app connected, a real paid proxy, and Windows' own proxy setting on a second PC.
- Later, fast web steps: number the buttons and boxes on a page and let the model pick a number, instead of sending pictures of the screen. Prompted by jev-ultrafast (MIT), now part of browser-use. It needs the user's own AI account or a local model, asks before anything that sends, buys or deletes, and never gets past a site's human check.

## 1.68.1: Ready to go public (built 26 December 2026)

- Fixes only: a fault hunt over every page and engine, Setup and the updater, and the privacy and code signing policy.

## 1.69: Looks and a better speed test (built 27 December 2026)

- Styles, themes, colours and fonts for the whole app, a speed test after Blip, and Memory as a page.

## 1.70: The same Lanes on every PC

- Sync settings and modes through a folder the user already has, such as OneDrive. No Lanes account and no server.
  The search index, history and anything private stay on each PC.
- A real cloud account needs a paid server and someone to run it, so it waits for the owner's decision.

## 1.71: VPN

- WireGuard (open source) through its own signed Windows program, which the user chooses to install. Lanes imports a provider's or the user's own server file, then connects, disconnects and switches place.
- Destinations need servers in those countries. Lanes has none and doesn't pretend to: they come from the user's VPN provider or own server. No bundled free servers and no public proxy lists, as whoever runs them can watch the traffic.
- Fewer adverts in every app: a choice of encrypted DNS services that block advert and tracker addresses, with one switch back. It can't remove adverts inside YouTube.
- To check first: anti-cheat rules (off by default during protected games), what a dropped connection leaks, and how passwords are kept.
- Looked at on 24 December 2026. VPN: the official WireGuard for Windows (MIT) for tunnels the user imports; EasyTier (LGPL-3.0, run as its own unchanged program) as "My network", which joins the user's own PCs, and friends' for LAN games, without a rented server; Tailscale (BSD-3-Clause) if it's already installed: show and switch it, no more.
- Anything that adds a network driver stays off while an anti-cheat game runs, and is tried against each anti-cheat's published rules before it ships.

## Alongside: an installer Windows trusts

- Microsoft Store: individual accounts are free and Microsoft signs MSIX packages at no cost (its documentation, checked 24 December 2026). To check first: which admin tweaks and helpers can work from a Store package, and that Smart App Control accepts it.
- Checked 24 December 2026 against Store Policies 7.20 and the MSIX documentation, no package tried yet: a Store package keeps its writes to the current user's registry private, so startup switches, light and dark mode, graphics choices, some performance fixes and the `lanes` command would not reach Windows. The way round that needs Microsoft's special approval, meant for some games.
- So a Store edition would leave those out, and Raw Accel (drivers are generally not allowed, 10.2.4). It must ask before changing any Windows setting (10.2.8), show no adult content (11.7) and link a privacy policy (10.5.1). Video downloads are a review risk (11.2).
- SignPath Foundation for the GitHub installer, once Lanes has enough users for them.
- Both need the owner's own account.

## Not dated

- **Lanes Browser**, asked for by the owner on 24 December 2026: a simple window on Windows' own WebView2 with the download button built in. Not a full browser: extensions, sync and saved passwords stay with the user's own.
- Looked at on 24 December 2026 (a list of open-source Android apps, and namrrac/Open-Source-Everything): launchers, keyboards, news and comic readers, mail, expenses and password managers aren't for Lanes; good free ones are suggested in 1.65 instead. The repository unicodeveloper/awesome-opensource-apps answered with a page of Python scripts, so nothing came from it.
- eD2K: few people still use it and there is no maintained library that suits Lanes. Look again after 1.66.
- Window layouts and virtual desktops per mode.
- The Android version of the app remover, over USB.
- 2.0 still waits for tests on the laptop and on AMD and Intel hardware, and for a signed download.
