# Lanes

> **Windows 11 only.** There is no Mac or Linux version.

A Windows 11 desktop & laptop control hub that tunes your PC only while you need it — gaming, coding, rendering, streaming, or local AI — and restores every setting cleanly when you stop.

## Install Lanes

Lanes runs on **64-bit Windows 11**. It installs for your account only and needs no administrator.

Lanes isn't signed yet, so on some PCs Windows blocks the double-click installer. The Python way below works on those too, because Windows trusts the signed Python that runs Lanes. Nothing in Windows' security has to be turned off.

### Which way is mine?

| Your PC | Use |
|---|---|
| Not sure, or Windows said "Smart App Control blocked an app" | [The Python way](#the-python-way) |
| You already have Lanes | [Update or repair](#update-or-repair) |
| Smart App Control is off and you want to double-click | [The Setup file](#the-setup-file) |
| Python is already there | [The Python way](#the-python-way), from step 2 |
| No administrator, or a work or school PC | [No administrator](#no-administrator) |
| No internet | [Without internet](#without-internet) |
| Snapdragon (ARM), Windows 10 or S mode | [Not supported or not tested](#not-supported-or-not-tested) |

To check Smart App Control: **Windows Security > App & browser control > Smart App Control settings**.

The brand of PC, processor or graphics card doesn't change anything here. Lanes looks at the hardware when it opens and shows what it can control.

### The Python way

Open **Terminal** or **PowerShell** from the Start menu. Paste one block at a time and wait for it to finish.

**1. Get Python**, from python.org through Windows' own installer:

```powershell
winget install --id Python.Python.3.14 -e --source winget
```

Close the window and open a new one, so Windows finds Python. No `winget`? Download Python 3.14 (64-bit) from [python.org](https://www.python.org/downloads/windows/).

**2. Check it's there.** This should print `Python 3.14` and a number:

```powershell
py -3.14 --version
```

**3. Download Lanes and unpack it:**

```powershell
cd $HOME\Downloads
curl.exe -L -o lanes.zip https://github.com/shihaanhussain/lanes/archive/refs/heads/main.zip
Expand-Archive lanes.zip -DestinationPath lanes-source -Force
cd lanes-source\lanes-main
```

**4. Get the parts Lanes uses:**

```powershell
py -3.14 -m pip install -r build\requirements.txt
```

**5. Install:**

```powershell
py -3.14 -B build\install_runtime.py
```

Open **Lanes** from the Desktop or the Start menu. You can delete `lanes.zip` and `lanes-source` from Downloads. Keep Python: Lanes needs it.

<details><summary>With Git instead of the zip (step 3)</summary>

```powershell
git clone https://github.com/shihaanhussain/lanes.git
cd lanes
```
</details>

### Update or repair

Your modes and settings are kept.

1. In Lanes, press **Quit**. The X only hides it.
2. Do steps 3, 4 and 5 of [the Python way](#the-python-way) again. The same steps update an older Lanes and repair a broken one.

### The Setup file

For PCs with Smart App Control off. No Python needed.

1. Open [Releases](https://github.com/shihaanhussain/lanes/releases/latest) and download `Lanes-Setup-<version>.exe`.
2. Open it and choose **Install**. If Lanes is already there, from version 1.55 on it offers **Update**, **Repair** and **Uninstall** instead.

Windows may say it doesn't know the publisher, because the file isn't signed yet. If Smart App Control blocks it, leave Smart App Control on and use the Python way. The Python way also gives you the newest version: the latest published Setup file can be older.

### No administrator

Lanes never needs one to install. If Python asks for one, install it for your account only, then carry on from step 2:

```powershell
winget install --id Python.Python.3.14 -e --source winget --scope user
```

A work or school PC can block new programs altogether. Only its IT team can allow Lanes there. Without an administrator, Lanes works, and the few tweaks that need one stay off.

### Without internet

On a PC with internet and Python 3.14, do steps 3 and 4, then collect the parts:

```powershell
py -3.14 -m pip download -r build\requirements.txt -d parts
```

Copy the whole `lanes-main` folder and the Python installer to the other PC. Install Python there, open a terminal in `lanes-main`, and run:

```powershell
py -3.14 -m pip install --no-index --find-links parts -r build\requirements.txt
py -3.14 -B build\install_runtime.py
```

### Uninstall

1. In Lanes, press **Quit**.
2. Open **Settings > Apps > Installed apps > Lanes > Uninstall**.

Your settings stay in the `.lanes` folder in your user folder, in case you come back. Delete that folder to remove them too.

### If something goes wrong

| What you see | What to do |
|---|---|
| `py is not recognized` | Close the terminal and open a new one. Still there? Install Python again from step 1. |
| `No suitable Python runtime found` | You have a different Python. Do step 1. |
| `winget is not recognized` | Update **App Installer** in the Microsoft Store, or get Python from python.org. |
| `Smart App Control blocked an app` | You opened the Setup file or `Lanes.exe`. Use the Python way. |
| `No such file or directory: build\requirements.txt` | You're in the wrong folder. Run the last line of step 3 again. |
| Lanes asks for WebView2 | Install Microsoft's free [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) (Evergreen). Windows 11 normally has it. |
| Old screens after an update | Press **Quit** in Lanes and open it again. |

Still stuck? [Open an issue](https://github.com/shihaanhussain/lanes/issues) with the message you saw. Leave out personal details.

### Not supported or not tested

- **Windows 10:** not supported.
- **Windows 11 in S mode:** only runs Store apps, so Lanes can't install.
- **Snapdragon and other ARM PCs:** not tested. Hardware controls may be missing.
- **AMD and Intel graphics:** Lanes has support for them, but it's been tried on NVIDIA PCs only.

## Highlights (`v1.69.0` development source)

- **15 Activity Modes + Custom Modes**: Gaming, Baseline, Code, Focus, Motion design, Animation, 3D & Rendering, Video editing, Streaming, Music, Battery Saver, Meetings, Local AI, Presenting, and Photo Editing.
- **Anti-Cheat Safe by Design**: Zero game injection, zero custom kernel drivers, never modifies Vanguard, FACEIT, EAC, or BattlEye. Crash watcher restores every paused process, power setting, mouse/audio profile, and desktop GPU fan target automatically.
- **Laptop & Desktop Hardware Controls**: Windows power plan/policy overrides, Lenovo Legion thermal presets, EnergyDrv Conservation (charge limit) & Rapid Charge, GPU MUX / iGPU switching, custom fan curve designer + Legion firmware table apply, NVML desktop GPU fan control, and keyboard lighting.
- **Mouse & Keyboard Programming**: Raw Accel curves, Windows speed and per-mode, per-game feel for any mouse. On Logitech mice also DPI, polling rate, profiles kept in the mouse (backed up before every write) and button remapping, anti-cheat-guarded macros, and per-mode Windows Dynamic Lighting (`LampArray`) RGB.
- **GPU & Monitoring**: Intel PresentMon FPS & 1% lows, floating performance overlay, NVIDIA per-game DRS tuning (frame limit, Low Latency, Power Mode, Texture Quality), AMD ADL2 & Intel IGCL interfaces, display driver update verification, plus HWiNFO64 / LibreHardwareMonitor / ACPI sensors.
- **System-Wide Audio & Native Tray Controls**: Per-mode audio routing & app mixer, managed Equalizer APO playback & capture DSP (10-band EQ, channel mix, spatial crossfeed, mic rumble/voice cut), plus native Windows Power Mode, Light/Dark theme, Display Refresh Rate (`Hz`), Do Not Disturb, and Taskbar controls.
- **Desktop boxes**: Real folders, notes, to-do lists and a clock on your desktop, behind your windows. They remember their place for each set of screens and close while you play.
- **Performance check**: Finds what holds your frame rate back, such as memory below its rated speed, a screen at the wrong refresh rate or Resizable BAR being off, says what each fix is worth, and puts back anything it changes. Removes apps that came with the PC, for you or for everyone on it.
- **App report**: pick any installed app and see who made it, whether it's signed, its licence, waiting updates, what it uses, what runs by itself and what could drive it. The app isn't started and its code isn't read.
- **Command line**: `lanes status`, `mode`, `find`, `download`, `tidy` and `ram`, for you, scripts and AI apps. Off until you switch it on in Settings. Moving files asks in Lanes first, and it can't delete, uninstall or change settings.
- **Search & Downloads**: Find files by name or by the words inside PDFs, Office files, notes, code and screenshots, with the index kept on your PC. Download files, videos or their sound from a link, with pause and resume, a speed limit and later starts. Pick from every file a web page links to, take a numbered series, check a file against its checksum, carry on from a new link when the old one runs out, and sleep or shut down when all is finished. Tidy your Downloads and other folders into folders by rules you can change, with a list to approve first and Undo.
- **From your browser**: Ctrl+Alt+D downloads from the page in front, Ctrl+Alt+V the link you copied, and an add-on for Chrome, Edge and Brave puts Download with Lanes in the right-click menu. No open port; it can add a download and nothing else.
- **Home & Look and feel**: every mode in one row, quick controls for Wi-Fi, Bluetooth, Do Not Disturb, sound and vibrance, a dock with the tools you choose, and what's playing, internet speed and disk space beside the clock. Pick the theme, your own colour, mood, finish and backdrop.
- **Files**: your folders side by side, with tabs, colour tags, a preview and search. Copy, move and rename with undo, rename many at once, zip and unzip, join PDFs and pictures, take pages out of a PDF, and see what a file really is, with its checksum. Never writes over a file.
- **Apps**: update, install and uninstall programs in one place through winget, Windows' own app installer. You see each app's maker and version before anything starts. Skip a version, stay on the one you have, pick from 25 good free apps, or save your list for a new PC.
- **Torrents**: magnet links and torrent files. Choose the files you want before anything downloads, set speed limits, and stop sharing once you've given back as much as you got. Slows or pauses while you play. Others in a torrent can see your internet address, as in any torrent app.
- **AI**: let Claude, Codex or another AI app use Lanes: search files, check on the PC, add downloads, change mode. You choose what each app does by itself, asks first or never does. Off until you connect one.
- **Proxies**: send most apps, Lanes' downloads and torrents each through its own proxy, or direct. HTTP and SOCKS5, with a test. Closing Lanes puts Windows' own setting back.
- **Phone**: send files both ways between your phone and PC over your home network, in the phone's own browser, with no app and no upload. Change mode, play, pause and set the volume, and add downloads from the phone. Off until you turn it on. Each phone needs a one-time code and your yes on the PC, and you choose what it may do.
- **Convert**: pictures, video, sound and documents into another kind, many at once, on your PC with no upload. Video to sound, PDF to Word and Word to PDF, HEIC to JPG, a PDF's pages to pictures. Word, Excel and PowerPoint files use Microsoft Office or the free LibreOffice; sound and video use ffmpeg.
- **Screenshots & Screen recorder**: an area, a window, the screen or a long page, with arrows, text, boxes, numbers and hiding, words copied out of a picture, pins, a colour picker and a ruler. Record video with PC sound and microphone, or a GIF, and save full-size stills from a video. Recording uses ffmpeg. Everything stays on your PC, and it's off while a game's mode is on.
- **Internet speed & Disk space**: download, upload and delay with your earlier results, and a map and folder tree of what fills each drive.
- **Cleanup & Local AI Queue**: Junk/duplicate/storage analyzer with a Recycle Bin button, project junk (`node_modules`, `venv`, build output), old installers, uninstall leftovers, Microsoft Store apps, apps that came with Windows (with advice, and a way back), a never-clean list, Windows drive optimize, privacy permission review, backup-first orphan task & Win32 service cleanup, local Ollama/LM Studio/CLI verification, multi-GPU VRAM budgeting, Ollama VRAM unload, and GGUF GPU layer recommendations.

## For developers

Build the download with Python included: `python -B build/make_bundle.py`. Signing through [SignPath Foundation](https://signpath.org) is prepared in [`.github/workflows/build-and-sign.yml`](.github/workflows/build-and-sign.yml).

### Testing

```powershell
# Run the isolated Python source test suites (add --all for the ones that read this PC)
python -B tests/run_checks.py

# Run JS syntax checks and network watcher unit tests
node --check web/app.js
node --check web/controls_v2.js
node tests/network_watch_test.cjs

# Run full live WebView2 end-to-end self-test (uses throwaway temp profile)
pythonw -B lanes_app.pyw --selftest report.json
```

## Privacy

Lanes has no account, adverts or usage tracking, and nothing about you or your PC is sent to its makers.

Lanes connects to the internet by itself for one thing: at start and every 6 hours it asks GitHub whether a newer version is out. GitHub sees your IP address, as with any visit. Nothing is installed until you choose to.

Everything else goes out only when you use or switch on that feature:

- **Downloads, torrents and proxies** connect to the sites, people and servers you pick. In a torrent, others sharing the same file can see your IP address.
- **Weather** sends the town you type to Open-Meteo.
- **Speed test** uses Cloudflare. The connection check uses microsoft.com.
- **Apps and drivers** ask winget, NVIDIA or your PC maker's site.
- **AI** gives an AI app only what you allow in Lanes. What that app then does with it is covered by its own privacy policy.

Lanes changes Windows settings only when you choose it, and Undo puts them back where Windows allows it. To remove Lanes, see [Uninstall](#uninstall).

## Code signing policy

Releases aren't signed yet. Lanes is preparing to ask SignPath Foundation for a free certificate for open source projects. Once it is accepted, this will apply:

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org).

- Committer, reviewer and approver: [shihaanhussain](https://github.com/shihaanhussain)
- Only files built from this repository by its own GitHub build are signed, and each release is approved by hand.
- Privacy: see [Privacy](#privacy).

## License

MIT — see [`LICENSE`](LICENSE). The download also holds libtorrent (BSD) for Torrents, with [its own licence](build/libtorrent-license.txt).

Internet speed uses [Blip](https://picogeeks.com/tools/blip/) by Soumitri Pattnaik, copyright 2026, under the [MIT licence](web/blip-license.txt). The fonts for the styles (Inter, VT323, Chakra Petch, Source Serif 4, Archivo and Manrope) are under the [Open Font License](web/fonts).
