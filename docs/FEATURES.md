# Everything Lanes does

This list covers the newest source. The published [Setup file](https://github.com/shihaanhussain/lanes/releases/latest) can be older. Hardware controls depend on what your PC supports.

## Home and everyday tools

- **Settings > Page layouts > Home extras** changes the shortcuts on the current Home screen. Quick actions is the default. Live status shows active downloads, backup state, GPU temperature and display count. Custom pins lets you choose three distinct tools and edit them from Home. Sidebar shortcuts follow your choice. Classic Home keeps its original layout.
- **Dot Matrix** is the default for new profiles. Settings / Look includes six palettes, the original Lanes theme and three typewriter fonts. Saved appearance choices carry over.
- **Quick Search** opens with Ctrl+K. Enable Ctrl+Alt+K in Settings to use it from other apps while Lanes runs.
- **Archives** previews 7z and RAR files on supported Windows builds. Extraction skips unsafe paths and keeps existing files. Empty folders are omitted.
- **Clipboard history** starts off. When enabled, it keeps text locally, respects private clipboard markers and filters likely secrets. Unmarked passwords can still be captured. Clear history or turn it off at any time.
- **Window layouts** saves positions for supported windows and can apply them by mode. Saved positions scale and fit inside each display's current work area. After disconnecting a display, refresh Window layouts and choose **Apply with main display fallback** if an original saved window is still open. This one-time action uses the main display for missing displays and only moves original saved windows. **Apply now** and automatic mode rules skip missing displays. **Undo last move** restores unchanged windows to their original positions and fits fully offscreen positions into the original display's work area. If a window or its original display is temporarily unavailable, bring it back and retry Undo.
- **Monitor profiles** in **Monitors** saves the current brightness, contrast, sharpness, saturation and Lanes Picture sliders separately for each supported display. Set up at least two screens and choose **Save profile**. Profiles are stored locally. Choose **Apply** to recall the settings on matching screens, and **Ask again** to refresh the availability count after reconnecting a screen. A monitor moved to a different port may need a new profile. Profiles skip screens that share a calibration or undo identifier. Shared display outputs leave the Picture sliders unavailable to profiles. If Windows limits a Picture curve, choose **Apply** again after turning HDR off to retry at full strength. DDC/CI, built-in brightness support and Windows gamma limits determine what each screen accepts. **Put back** on each screen restores the settings from before Lanes first changed them. Profiles apply on demand and have no mode or startup trigger.
- **Image viewer** opens local images with Focus, Filmstrip and Inspect layouts.

## File Power

Open **Files > File Power** or right-click a file or folder. Choose a separate local or USB
destination. **Copy / resume** checks the contents, writes to a temporary file and verifies the
copy before publishing it. To resume after an interruption, run the same pair again before
starting any other copy. The local journal tracks one partial file at a time. If a source
changes mid-copy, a partial file may remain beside the backup for manual inspection.

- **Repeat hourly** immediately backs up one folder, then scans it once an hour while Lanes
  is open. The timer restarts when Lanes starts. Pause stops the schedule and leaves existing
  files intact. A different folder or replacement drive requires a new selection.
- This is additive one-way sync. New files use their original names. Changed content gets
  a separate filename containing a content identifier. Existing files are never overwritten
  or deleted. No automatic pruning.
- To recover from an existing folder backup, open **Files > File Power > Recover from backup…**.
  Choose one completed backup file, choose a separate local or USB destination folder, and
  select **Recover file**. Select the exact version you want. Recovery keeps its filename,
  including any ` (Lanes …)` suffix. If a file or folder already occupies that name, choose
  another destination. The original backup file stays in place. Recovery verifies the data
  before making the new file visible. It preserves the modification time and Windows download
  marker where the destination drive can keep them. You can stop a copy or close the window
  and let it finish. It handles files up to 16 GiB and rejects incomplete Lanes copies, protected locations,
  links, junctions, cloud placeholders, and encrypted files. Recovery runs on demand and leaves
  hourly backup, the resume journal, and Undo records intact. For session history recovery,
  use **Settings > Backup**.
- In **Files**, select one file and open **More > Who is using this file?** to check it.
  The same action in **Files > File Power** checks a file already chosen there. Otherwise,
  choose one local or USB file in the dialog and select **Check file**. The dialog shows the selected path, application names,
  and process IDs reported by Windows Restart Manager. Use **Check again** for a fresh
  result after saving your work and closing an app yourself. The check runs on demand.
  Lanes excludes its own process and holds the file against renaming during the check
  when sharing permits. If an exclusive lock prevents that, Lanes compares file identities
  before and after the query. A temporary swap restored between checks can go undetected.
  If the file changed, choose it again. Windows can miss handles even when the result is empty. Network paths,
  folders, links, junctions, cloud placeholders, and encrypted files are outside this check.
- This copies ordinary local file data, modification times and Windows download markers.
  It is not a system image. Windows permissions, additional data streams and open database
  consistency are not backed up. Avoid actively edited data. Cloud placeholders, links
  and junctions are skipped. EFS-encrypted files, protected locations, unavailable media,
  write errors and insufficient free space stop the run. A 256 MiB free-space reserve applies.

## Toolbox

Lanes 1.81.0 combines File Power, Productivity and the expanded Toolbox in one release.
The Toolbox now contains 246 local tools. Security includes exact, case-sensitive phrase masking and a local JPEG metadata check. The latter flags selected marker types without showing their contents. Neither guarantees that a file or text is safe to share. Business can total same-day CSV shifts in whole minutes. The booklet tool arranges pages two per side for A4 or Letter. Print landscape with short-edge duplex and fold the stack. Data includes a copyable CSV bar chart and JSON Schema inference from a sample. Check inferred required fields before using the schema. The PDF group can inspect, reorder, rotate,
compress, duplicate or remove pages and add watermarks or page numbers. Use Save a copy
to keep the original. The new PDF tools accept up to 8 MiB and 400 pages. Encrypted
documents and edits to interactive or signed forms are unsupported. See the
[Toolbox inventory and limits](TOOLBOX-180.md).

## Productivity

- **Read screen text** in All tools and Screenshots lets you drag over words, click a window, or press Enter to read the entire monitor under the pointer. Press Esc in the picker to cancel. Windows uses its installed OCR languages to recognize the selection locally. Review or edit the result and choose Copy text if needed. Lanes saves no screenshot in this mode. Select a smaller area if the monitor contains small text that is hard to recognize. Game-mode capture restrictions still apply.
- **Space preview** in Files shows one selected item's existing preview. Press Space again or Esc to close it. Text is an excerpt. Cloud-only items stay online and some file types only show details.
- **Text shortcuts** in All tools stores up to 100 expansions locally in plain text. Avoid sensitive text. Enter a matching name and press Enter to copy the expansion, then paste it wherever needed. Use **Undo** to reverse the last add, edit or removal while the dialog is open. Finish or clear the current draft with **New** to show Undo again. There is no global typing monitor.
- **Daily schedule** in Settings / Look switches the Lanes interface between light and dark at two local times. This is off by default. The clock pauses in the tray and catches up when the window returns. A personal photo retains its own readable contrast. Disable the schedule to return to the manual light choice.

## Modes and safety

- **15 Activity Modes + Custom Modes**: Gaming, Baseline, Code, Focus, Motion design, Animation, 3D & Rendering, Video editing, Streaming, Music, Battery Saver, Meetings, Local AI, Presenting, and Photo Editing.
- **Anti-Cheat Safe by Design**: Zero game injection, zero custom kernel drivers, never modifies Vanguard, FACEIT, EAC, or BattlEye. Crash watcher restores every paused process, power setting, mouse/audio profile, and desktop GPU fan target automatically.

- **A careful way back**: a new refresh rate is only a trial. It goes back by itself unless you keep it, even if Lanes is closed halfway. Mouse changes wait while FACEIT is running.
- **Your history and backups**: Lanes keeps every session unless you set a limit in Settings, and backs up its database before an upgrade.
- **Light when you're not using it**: Home's moving background rests after ten seconds. In the tray the window goes to sleep, and after 9 minutes 55 seconds Lanes unloads it unless you left something unfinished.

In **Settings → Backup**, turn on **Daily backup** to save a verified copy of your Lanes settings and
session history in **Open backups**. The first copy is due 24 hours after you turn it on. Lanes can
run the backup while it is in the tray. If it was closed when a copy was due, it makes one copy the
next time it opens. After a failure, Lanes retries in an hour while it is running. Turn the same
switch off to stop the schedule. Daily backups are off by default and copies stay on this PC until
you remove them. A full restore keeps the schedule for this profile. The daily scheduler skips
redirected backup folders and leaves at least 1 GiB or the size of the database free, whichever
is larger. If the Windows clock changes, Lanes checks the deadline within five minutes while awake.

In **Settings → Backup**, choose **Recover session history…**, select an automatic backup, and choose **Recover sessions**. Lanes adds missing sessions and keeps your current history, settings and Undo records. You can retry the same backup without adding duplicates. If recovery would exceed your history limit, choose **Keep all** and apply it before retrying. The picker offers up to 25 recent automatic backups. It accepts snapshots up to 128 MiB with up to 20,000 sessions and 8 MiB of session data, capped at 64 KiB per session. **Restore…** is the full-restore action for a saved backup.

## Graphics Studio

Open **Smoothness**, select a game in History and choose a measured session. Compare
up to 30 recent captures for the selected game. The frame target is saved locally
by game name. Changing it does not set a system or driver cap. The existing
PresentMon helper measures application present intervals on supported systems.
After updating an older helper, finish a new round to get detailed readings.

- Median, 95th and 99th percentile times use 0.05 ms histogram bins.
- Target misses and frames lasting 50 ms or longer are counted directly. Intervals
  at least five seconds long are omitted. These numbers cannot identify the cause
  of a slowdown or measure input latency.
- A one-minute capture can suggest the highest listed target reached by at least
  99% of sampled frames. Compare similar scenes before and after adjusting a game.

## Hardware, screens and sound

- **Drive health alerts** in **Clean > Drive health** are off by default. Turn them on for tray notifications when Windows reports a warning or failure, including while the window is closed to the tray. Lanes checks about every 30 minutes and stays quiet during activity modes. It announces each problem once per run, then again if Windows reports a failure after a warning or the drive returns to Healthy and develops another problem. If Windows provides no unique identifier, a drive that disappears and returns can trigger a new alert. Turn alerts off with the same checkbox to stop their background checks. Restoring a backup keeps this computer's alert preference.
- Alerts use Windows' current drive health and need no admin access. Temperature, SSD wear and error counters remain in the detailed view where the drive and controller expose them. Some USB bridges and storage controllers provide limited health data. A drive can fail without a warning.
- **Laptop & Desktop Hardware Controls**: Windows power plan/policy overrides, Lenovo Legion thermal presets, EnergyDrv Conservation (charge limit) & Rapid Charge, GPU MUX / iGPU switching, custom fan curve designer + Legion firmware table apply, NVML desktop GPU fan control, and keyboard lighting.
  - **Legion fan drafts** stay on this PC and are matched to the model and temperature steps. Loading a draft only fills the editor. Review the levels before choosing Apply. Charging and graphics choices depend on the controls reported by the firmware.
  - **Desktop NVIDIA fans** require a verified desktop, a readable GPU temperature and slowdown threshold, and a driver that reports fan policies and targets. While manual control is active, Lanes checks once a second and attempts to restore automatic cooling within 5 °C of the slowdown threshold or if readings fail. Lanes leaves targets changed by another controller alone. Avoid running two controllers together. This feature does not control motherboard fans.
- **Mouse & Keyboard Programming**: Raw Accel curves, Windows speed and per-mode, per-game feel for any mouse. On Logitech mice also DPI, polling rate, profiles kept in the mouse (backed up before every write) and button remapping, anti-cheat-guarded macros, and per-mode Windows Dynamic Lighting (`LampArray`) RGB.
  - **Read mouse buttons** lists the assignments reported by a compatible HID++ mouse. Apply verifies the change. Undo is available for the last matching assignment on each button. Refresh after reconnecting. Remapping and Undo require the mouse to report its unit ID. Left and right clicks are protected.
  - **Action macros** combine up to 16 steps for opening Lanes, Quick controls, the performance window and media controls, with optional 10-5000 ms delays. Edit, reorder, stop, or export a macro as JSON. Opening a file (up to 16 KiB) creates a draft. Save it and choose Run separately. Imported steps cannot launch commands, send keystrokes or switch modes. Stop interrupts a delay and cancels remaining steps. Actions already taken remain in effect.
  - **Per-mode RGB** discovers Windows Dynamic Lighting devices on request. Choose a device and colour to associate with a mode. Availability depends on Windows permissions and device support.
- **GPU & Monitoring**: Intel PresentMon FPS & 1% lows, floating performance overlay, NVIDIA per-game DRS tuning (frame limit, Low Latency, Power Mode, Texture Quality), AMD ADL2 & Intel IGCL interfaces, display driver update verification, plus HWiNFO64 / LibreHardwareMonitor / ACPI sensors.
- **System-Wide Audio & Native Tray Controls**: Per-mode audio routing & app mixer, managed Equalizer APO playback & capture DSP (10-band EQ, channel mix, spatial crossfeed, mic rumble/voice cut), plus native Windows Power Mode, Light/Dark theme, Display Refresh Rate (`Hz`), Do Not Disturb, and Taskbar controls.

In **PC → Device controls → Audio**, choose a **Lanes mode** and a specific microphone. Under
**Microphone mute**, select **Keep current**, **Mute**, or **Unmute**, then select **Save audio**.
The choice applies the next time that mode starts. Existing profiles default to **Keep current**.
When the mode ends, Lanes restores the previous Windows mute state if it still matches the mode’s
setting. If the microphone disconnects before Lanes can restore it, reconnect it and choose
**Retry restore** after leaving the mode. Hardware mute switches and app microphone permissions
are controlled separately.

## Speed and space

- **Performance check**: Finds what holds your frame rate back, such as memory below its rated speed, a screen at the wrong refresh rate or Resizable BAR being off, says what each fix is worth, and puts back anything it changes. Removes apps that came with the PC, for you or for everyone on it.
- **Internet speed & Disk space**: download, upload, delay, lost data and how much the line slows when it's busy, what that means for calls, games and 4K, and your earlier results. Also a map and folder tree of what fills each drive.
- **Cleanup & Local AI Queue**: Junk/duplicate/storage analyzer with a Recycle Bin button, project junk (`node_modules`, `venv`, build output), old installers, uninstall leftovers, Microsoft Store apps, apps that came with Windows (with advice, and a way back), a never-clean list, Windows drive optimize, privacy permission review, backup-first orphan task & Win32 service cleanup, local Ollama/LM Studio/CLI verification, multi-GPU VRAM budgeting, Ollama VRAM unload, and GGUF GPU layer recommendations.
  - Under **Clean → Never clean these**, use **Add file…** to protect a specific file on a local fixed drive. Choose a regular file using a path without Windows links or junctions. Close apps editing the file if Windows refuses to share it. Protection follows the saved path. If you move the file, add the new location too. Cleanup also skips any folder it would have to remove with that file inside. Use **Remove** beside the entry to allow future cleanup.

## Files and downloads

- **Files**: your folders side by side, with tabs, colour tags, a preview and search. Copy, move and rename with undo, rename many at once, zip and unzip, join PDFs and pictures, take pages out of a PDF, and see what a file really is, with its checksum. Never writes over a file.
- **Search & Downloads**: Find files by name or by the words inside PDFs, Office files, notes, code and screenshots, with the index kept on your PC. Download files, videos or their sound from a link, with pause and resume, a speed limit and later starts. Pick from every file a web page links to, take a numbered series, check a file against its checksum, carry on from a new link when the old one runs out, and sleep or shut down when all is finished. Tidy your Downloads and other folders into folders by rules you can change, with a list to approve first and Undo.
- **From your browser**: Ctrl+Alt+D downloads from the page in front, Ctrl+Alt+V the link you copied, and an add-on for Chrome, Edge and Brave puts Download with Lanes in the right-click menu. No open port; it can add a download and nothing else.
- **Torrents**: magnet links and torrent files. Choose the files you want before anything downloads, set speed limits, and stop sharing once you've given back as much as you got. Slows or pauses while you play. Others in a torrent can see your internet address, as in any torrent app.
- **Convert**: pictures, video, sound and documents into another kind, many at once, on your PC with no upload. Video to sound, PDF to Word and Word to PDF, HEIC to JPG, a PDF's pages to pictures. Word, Excel and PowerPoint files use Microsoft Office or the free LibreOffice; sound and video use ffmpeg.
- **Screenshots & Screen recorder**: an area, a window, the screen or a long page, with arrows, text, boxes, numbers and hiding, words copied out of a picture, pins, a colour picker and a ruler. Record video with PC sound and microphone, or a GIF, and save full-size stills from a video. Recording uses ffmpeg. Everything stays on your PC, and it's off while a game's mode is on.

## Desktop and apps

- **Styles**: nine looks for the whole app, from a terminal to a newspaper, with 20 themes, 36 colours or your own, and seven fonts. Lanes keeps its normal look until you pick one.
- **Home & Look and feel**: every mode in one row, quick controls for Wi-Fi, Bluetooth, Do Not Disturb, sound and vibrance, a dock with the tools you choose, and what's playing, internet speed and disk space beside the clock. Pick the theme, your own colour, mood, finish and backdrop.
  - In **Quick controls → Bluetooth → Classic Bluetooth audio**, select **Check audio devices**. On a compatible playback endpoint, choose **Connect** for one attempt or **Auto reconnect** for this Lanes session. If Windows temporarily stops listing the endpoint, Lanes keeps checking for that same endpoint. Use **Check audio devices** or **Refresh** to see its status and **Stop retrying** to cancel, even while the device is missing. Retries stop after five consecutive failed checks, when Bluetooth is detected off, when a pairing is removed in Lanes, or when Lanes quits. Real reconnect behavior depends on the Windows driver and needs verification with a physical headset or speaker.
- **Desktop boxes**: Real folders, notes, to-do lists and a clock on your desktop, behind your windows. They remember their place for each set of screens and close while you play.
- **Apps**: update, install and uninstall programs in one place through winget, Windows' own app installer. You see each app's maker and version before anything starts. Skip a version, stay on the one you have, pick from 25 good free apps, or save your list for a new PC.
- **App report**: pick any installed app and see who made it, whether it's signed, its licence, waiting updates, what it uses, what runs by itself and what could drive it. The app isn't started and its code isn't read.

## Phone, AI and network

- **Watch network recovery** under **PC → Connection check**. Select **Local IPv4 gateway** and choose **Watch for 90 seconds** to see changes in the gateway state Windows reports for its selected IPv4 default route. The watch makes no network requests. An unknown state can mean Windows has no current neighbor reading or selected a more specific route. A reachable gateway only confirms Windows' local reading. The elapsed time on recovery is measured between samples. The watch ends when you choose **Stop**, leave PC, or hide the window. A read already in progress can take up to eight seconds to finish. The watch results are shown in the current window. **Internet test site** remains the default and contacts www.microsoft.com.
- **Phone**: send files both ways between your phone and PC over your home network, in the phone's own browser, with no app and no upload. Change mode, play, pause and set the volume, and add downloads from the phone. Off until you turn it on. Each phone needs a one-time code and your yes on the PC, and you choose what it may do.
- **AI**: let Claude, Codex or another AI app use Lanes: search files, check on the PC, add downloads, change mode. You choose what each app does by itself, asks first or never does. Off until you connect one.
- **Command line**: `lanes status`, `mode`, `find`, `download`, `tidy` and `ram`, for you, scripts and AI apps. Off until you switch it on in Settings. Moving files asks in Lanes first, and it can't delete, uninstall or change settings.
- **Proxies**: send most apps, Lanes' downloads and torrents each through its own proxy, or direct. HTTP and SOCKS5, with a test. Closing Lanes puts Windows' own setting back.

## What's new in Lanes 2.2

### Set up a mode or workspace

- [Smart Profiles](220-profiles.md) lets you preview the audio, mouse, power, display, network and app preferences for an existing mode. Save while the mode is off. After a database restore, review any inactive audio devices in the Audio panel before using them.
- [Automation Studio](220-studio.md) lets you combine triggers and conditions for a saved mode. Enable each rule explicitly. A manual mode takes priority, and missed scheduled starts are skipped. **Move to Studio** replaces an existing app rule with a disabled draft.
- [Device Automation](220-devices.md) in Device Centre shows headphones, monitors, USB devices and AC power connections that Windows can identify. Create rules in Studio. A device already present when monitoring starts must disconnect and reconnect to trigger a rule.
- [Workspace Plus](220-workspace.md) opens up to eight local apps and eight local folders after Windows confirmation. Preferred devices must be connected. Choose whether to apply a layout or mode on each restore. **Apply layout again** retries the layout without reopening apps or folders.

### Investigate a slowdown

- [Lanes Health](220-health.md) checks CPU, memory, disk space and startup entries. Choose **Check now** for a single sample. Repeating checks are off by default and stop when you leave the panel.
- [Performance Timeline](220-timeline.md) charts CPU, GPU, memory and available temperature readings. **Start recording** requires confirmation. Lanes then stores up to one local sample per minute, including foreground executable names and available device connections. Recording continues in the tray, resumes on restart and pauses at 10,080 samples. **Stop recording** keeps your history. Clearing it leaves existing backup copies intact.
- [Notification Centre](220-alerts.md) gathers health recommendations, cached drive information and recovery notices when you select **Check now**. Dismissing a notice leaves the underlying issue unchanged.
- [Home and tray settings](220-performance.md) let you release an eligible suspended window after 30 seconds instead of 9 minutes 55 seconds. Enable **Release tray memory sooner** under **Settings → General**. Drafts, dialogs and running work can delay release.

### Review a change before committing

- [App Replacement Advisor](220-replace.md) checks selected functions for Logitech G HUB, Lenovo Vantage, vibranceGUI and Raw Accel. Enable live checks and select **Check hardware**. Record your original settings and try the functions you need while keeping the original software and drivers available.
- [Recovery Centre 2.0](220-recovery.md) validates a local database backup and previews appearance, selected conversion settings and mode RAM reserves. Confirm within five minutes to restore those preferences. Lanes verifies a safety copy first. This check does not cover folder backups or every database setting.

**Installer notice.** The 2.2.0 Setup file lacks a Windows publisher signature. Windows may flag or block it.

[Back to the front page](../README.md)
