## Install preference

Run `build/install_runtime.py` with Python 3.14. It starts and checks the new copy before replacing the installed one. Quit Lanes first. Keep Smart App Control enabled. Only the latest version stays on this PC, by the owner's request on 20 December 2026. The 1.40.0 executable remains in the GitHub releases.

# Lanes 1.69.0

- Looks: `web/styles.js` and `web/styles.css`, on top of `look.js`, which keeps colour, light and backdrop. Normal sets nothing on the page, so none of the rules apply. The owner saw the preview and said yes on 27 December 2026; the terminal look is the favourite, and Bold and the font choice were added that day.
- Animations step about ten times a second instead of every frame, stand still when Lanes isn't in front, and stop when hidden.
- The line above the dock reads `dl_live`, which touches no disk. `dl_state` hands out one-time messages, so nothing else may poll it.
- Internet speed: Codex wrote the engine and page after Blip (MIT). Tests use this PC only; the real server isn't tried by them.
- Memory is a page (`v-memory`), built when it opens and stopped when you leave.

# Lanes 1.68.1

- Fixes only, the build meant for going public. Codex, Antigravity, Grok Build and Grok Bot each looked for faults in their own part; every finding was read, tested and often changed before it went in.
- `tests/page_walk.mjs` clicks and types through every page by itself. `busy_pages`, `busy_faults` and `engine_faults` hold the faults it and the reviews found.
- Fixed a crash of the Home animation in 1.68.0 when snow fell (20 to 31 December, or with the Snow mood).
- README has the privacy and code signing policy SignPath Foundation asks for. The owner chose on 26 December 2026 to keep Lanes completely free and open source.
- Not tried: a real phone, a real paid proxy, a real AI app, a public torrent, AMD graphics.

# Lanes 1.68.0

- AI and Proxies pages. The owner picked AI 2 (three lanes) and Proxies C (wires) on 26 December 2026, with every other layout as a choice in Settings, Page layouts (`Layouts` in `web/ai.js`).
- `aihelp.py`: the AI app starts it and speaks MCP over its input and output. It reaches Lanes through a private pipe with its own key. `Control` inside Lanes checks the lanes, asks and runs. No answer in 25 seconds is a no.
- `proxies.py`: a relay on 127.0.0.1 carries Windows' apps and Lanes' downloads. Torrents go from their engine straight to a SOCKS5 proxy. What Windows had before is noted first and put back on closing, by the crash watcher, at the next sign-in or at the next start.
- A chosen proxy that fails never falls back to direct. While downloads use one, Reddit links, page inspection and links from a phone are refused, because they'd need a direct connection.
- `tests/hardening_test.py` came from a Codex review of both engines.
- Tried with the real torrent library and a stand-in SOCKS5 proxy. Not tried: Windows' real proxy setting, a paid proxy, a real AI app.

# Lanes 1.67.0

- Phone page, design C ("two ways"), picked by the owner on 25 December 2026. `phone.py` is the engine and its safety rules, `qr.py` draws the code, `web/phone.js` is the PC's page and `web/onphone.html` the phone's.
- It uses the phone's browser instead of LocalSend, so there is no app to install. The certificate is made on this PC, so the phone warns once.
- It listens on one private address, port 47653, and only while the page is on and Windows calls the network Private. Admin modes aren't offered on the phone, and nothing new starts while a game runs.
- A phone's key is kept as a fingerprint only. The page's own key is sealed for this Windows user in `phone-key.bin`.
- `tests/phone_test.py` runs the real engine on 127.0.0.1.
- Not tried: a real phone, the Windows Firewall question, and a PC with Smart App Control on.

# Lanes 1.66.0

- Torrents page, design B (columns), picked by the owner on 25 December 2026, who also chose libtorrent over aria2. `torrents.py` holds the list and the checks, `torhelper.py` runs under the engine's own Python 3.13, `web/torrents.js` is the page.
- The two talk over stdin and stdout, with no port. The engine closes when nothing runs, and ends if Lanes does.
- The parts are pinned by address and SHA-256 in `torrents.PARTS`. `build/make_bundle.py` puts them in `py/torrents`; a copy installed the Python way offers to fetch them.
- Nothing appears in the chosen folder until its files are whole. From then on they are only read: a changed or moved file ends its sharing and is never written over.
- `tests/torrents_real_test.py` passes real files between two engines on 127.0.0.1. Run it by name with `LANES_TOR` set to the engine's folder. It needs no internet.
- Not tried: a public torrent, and a PC with Smart App Control on. libtorrent's main file isn't signed.

# Lanes 1.65.0

- Apps page, design B (three columns), picked by the owner on 25 December 2026. `apphub.py` is the engine, `web/apps.js` the page.
- Nothing changes before its review is confirmed: `apps_plan` makes it, `apps_run` takes the same one back once. No terms are accepted for the user: such an app says to install it from its maker.
- winget questions take turns; the list took under 5 s with 74 apps. Details are asked 350 ms after a choice settles.
- An app winget doesn't know is uninstalled by its own uninstaller. Riot, drivers and anti-cheat are never listed.
- Tried for real on one PC: SumatraPDF installed and removed through the page, nothing left behind. Updating a real app is not tried.
- Uninstallers often hand over to a second program and return at once, so a removal is looked at again for up to 20 seconds.
- Moved to later: Windows settings and compressing game folders. Each needs its design picked first.

# Lanes 1.64.2

- Faults only. `tests/faults_test.py` holds the tests for the ones that had no suite of their own.
- Undo: choosing the same value twice must not replace the first saved value. A restore that fails stays on record and doesn't stop the others.
- The page: a late answer never replaces a newer one. Reads and timers stop while the window is hidden and start again when it's back.
- Known: a game that starts in the same instant a waiting download is picked lets that one start; it is paused or slowed about 1.5 s later.
- Not tried on real hardware: graphics card fans, several screens and calibration, profiles kept in the mouse, keyboard brightness, a real restore through the admin helper, recording with ffmpeg.

# Lanes 1.64.1

- `store.one()`: every read and write inside shares one connection. Use it around anything that reads many settings. `state()` went from 18 to 1.7 ms, `now()` from 40 to 9 ms. The page asks every 10 s while hidden.
- `lanes._same_file` compares in full once, then by size and times. `now()` looks for FACEIT every 15 s for its label only; every apply still looks for itself.
- `web/look.js`: drawing stops when no mood moves, about 30 pictures a second on any screen, and the mood's canvas has a pixel limit.
- `web/home.js` `Top`: the space beside the clock. Read every 4 s while something plays, 10 s otherwise, only on Home and only while the window is visible. `Top.place()` moves Home's line there when nothing plays.
- `quick.media_art`: the cover, as a data address, only if its first bytes are a PNG, JPEG or WebP.
- `web/shell.js`: `dockMost()` is how many tools fit; chosen tools are kept even when they don't all show.
- Tried with a real player in Edge. Not tried: Spotify and other music apps.

# Lanes 1.64.0

- `filer.py`: Files. Never writes over a file; one background job at a time (`_JOB`), which `filekit.py` shares. `web/files.js`: one column for each open folder.
- `filekit.py`: rename many, zip, unzip, join, take pages, details, checksum, compare. Unzipping refuses names that lead out of the folder and keeps Windows' mark for files from the internet.
- `convert.py`: pictures (Pillow, and Windows for HEIC and raw), sound and video (ffmpeg). `papers.py`: documents. Office opens a copy, read-only, macros off, in a process of its own that is closed after. Word is never given a PDF: it shows a hidden question and waits for ever.
- `nextup.py`: the one line on Home. "Not now" lasts a week.
- `oldoffice.py`: .doc, .xls and .ppt through Windows' own reader. Search reads scanned PDFs, 40 pages of each.
- Dropped files: the page can't see their paths, so `lanes_app.dropped` hands them to `filesDropped`. Tried with real files on a real window.
- Not tested for real: LibreOffice (only a stand-in; it isn't on the test PC), Office older than 365, Office with a document open in PowerPoint, cloud-only files, a phone or camera as a drive.

# Lanes 1.63.0

- `web/home.js`: Home. One row of modes by default; `Home.pick(true)` opens the big cards. `web/look.js`: Look and feel, kept in the page's storage on this PC; one canvas for the backdrop, one for the mood, still in a game, behind other windows and with less motion. At most 7% of one processor core on Home, 0.4% elsewhere (measured in headless Edge; the graphics card's share wasn't measured).
- `web/shell.js`: `TOOLS` is every tool, `DOCK` the ones shown first. A new page needs a hidden tab button, a view, a line in `AREAS` and one in `TOOLS`.
- `weather.py`: Open-Meteo, only after the user names a town.
- `shots.py`: the picker is its own process (`--shots`). `recorder.py`: ffmpeg takes the picture (Desktop Duplication, or GDI where that can't be used), WASAPI through ctypes takes the sound; the first picture's time comes from ffmpeg itself, which lines them up within 0.05 s on four ways tested here. The way that worked is remembered.
- `machine.own_mouse()`: the mouse in use, whoever made it.
- Not tested for real: AMD and Intel encoders, two screens, a turned screen, HDR screens, the microphone inside a finished recording, a laptop, a PC with Smart App Control on.

# Lanes 1.62.0

- `browserlink.py`: the address of the browser in front, read through UI Automation when Ctrl+Alt+D is pressed (only the address box is asked for, by name), the copied link for Ctrl+Alt+V, and the browser button. The button's channel is a second named pipe with its own key that can add a download and nothing else, so it works with the command line off. `browser/` is the add-on (Manifest V3; menu, native messaging, the tab you click on). Its id comes from the public key in the manifest; the private key wasn't kept, so a store will give it another id, to add in `hook()`.
- Read for real in Chrome, Edge, Brave and Firefox. The browsers hide `http://`, so a plain address is taken as https. The add-on was loaded for real in Chrome, Edge and Brave.
- Not tested for real: a browser starting `link.cmd` itself, as that needs Lanes' entry in the user's registry. The test starts the same program the same way under a stand-in key.
- `web/shell.js`: `SIDE` is the sidebar. Modes and Optimizer are new lists over things Lanes already had.
- `speed.py`: Cloudflare's public speed test, six connections, about 15 seconds, stops early when steady. Refused while a game runs.
- `hw.cpu()`: psutil keeps its last CPU reading per thread and each call from the window comes on a new one, so Overview's CPU could stick at 0%.
- Disk space (was Storage map): folders open in place.

# Lanes 1.61.0

- `web/shell.js`: the frame. Five places over the old tabs, which stay in the page hidden (`#tabs`), so links, search and tests keep working. Mouse, Clean, This PC and Settings open as a list, one section at a time. A card missing from `SECTIONS` still gets a row under its own heading. The self-test opens every section.
- `web/plain.js`: plain names and one line for about 100 programs and 30 services. Only what is known; an unknown one says so and suggests looking it up.
- `web/style.css`: the last part holds the new look: no cards, thin lines, one Mode panel.
- README opens with an install guide for each kind of PC (also on `main`).
- Checked for a Microsoft Store edition: see ROADMAP. A trial package waits for Developer Mode on the owner's PC.
- `fetch` failed once in a full parallel run ("pause stops it and keeps what it has") and passed alone twice: its timing under load.
- Not tested for real: a laptop's screen, a PC with Smart App Control on.

# Lanes 1.60.0

- `reddit.py`: Reddit answers programs with "blocked by network security" and people with a "prove your humanity" page. Lanes opens the post in a visible window, the user passes the check, and Lanes reads that one post's element (`t3_<id>`). `v.redd.it` and `i.redd.it` links need no window. Tested for real: a direct video and a picture. Not tested for real: the post page after the check, as only a person may pass it.
- `siteview.py`, **Open the site**: shown when a link can't be read. It lists the stream, video and sound addresses the page itself loaded; no cookies or typed text are read, and the page's address goes along as the referrer. It can't see players inside another site's frame. Sites that tie a file to the sign-in may still refuse it.
- Looked up through yt-dlp 2026.12.12 on 24 December 2026: YouTube, Instagram, Facebook reels, XNXX, XVideos, RedTube, YouPorn and Eporner answered, X (8 of 9 posts), xHamster and TikTok too. Pornhub answers 410 Gone, and SpankBang, Beeg, Vimeo and Dailymotion refuse or have changed; those need Open the site.
- Not taken: pretending to be another browser (yt-dlp's impersonation).
- Below, from 1.59.1, which was never released:


- `pagecache.py`: after an update the window could show the previous version's pages over the new engine (seen on the owner's laptop: 1.59.0 with no Search or Downloads tab). pywebview's no-store headers are lost because the file reply replaces them, so WebView2 kept the pages on the fixed local address. Pages are now sent with no-store, and the kept ones are cleared once per version; the theme stays. Reproduced and fixed in a real WebView2 window.
- The Update button on a Python install fetches the zip, checks it against its checksum and opens its Setup through the signed `pythonw.exe` in it. Before, it sent the user to a Setup file that Smart App Control blocks. It works from the next published release on.
- Why 1.40.0 opened and 1.40.1 didn't: both were unsigned and built the same way. Smart App Control asks Microsoft about each unsigned file, so no code change makes the next one pass. Only signing does, or running through signed Python.
- Not tested for real: the Update button against GitHub, a PC with Smart App Control on.

# Lanes 1.59.0

- Downloads, prompted by XDM (GPL-3.0: ideas only, no code read or copied). `filedl.page_files` lists the files a page's own HTML links to, at most 300, by type; scripts on the page aren't run, and addresses on the home network are refused as before. `[01-20]` in a link is a series, also at most 300.
- `fetch.verify` compares a finished file with a pasted checksum. `fetch.relink` carries on from a new link only when size and the site's own mark (ETag or date) match the part already here; otherwise nothing changes.
- "When all are finished" sleeps or shuts down after a 60 second countdown with Cancel. Asked for each time, never kept. A game, a new download or closing Lanes calls it off. Apps aren't forced shut, so unsaved work still holds it up. Sleep is only offered where Windows has ordinary sleep, so not on Modern Standby laptops.
- A web page sent in place of the file now fails with the reason, instead of being saved under the file's name.
- Fixed: pausing or cancelling a video in the instant its helper program started could leave that helper running.
- Fixed: started from PowerShell 7, Lanes handed Windows PowerShell a module path it can't use, and the app report lost its signature check. GitHub's tests found it in 1.58.0, which was never published.
- XDM parts not taken: signing in to sites and whole social profiles (Lanes uses no logins), proxies set by hand (Windows' own proxy is used), an extra virus scan (files carry Windows' internet mark, so Windows checks them). Torrents and the browser button keep their own versions.
- Not tested for real: the PC actually sleeping or shutting down (stand-in only), an expired link from a real site, a laptop.

# Lanes 1.58.0

- `appreport.py`: a report on one installed app, from Windows' own lists, file names, its licence file and winget. Only program headers are looked at. The base part answers at once; signature and scheduled tasks, winget, internet use and running programs follow in their own threads, and the page asks again until `loading` is empty.
- winget's table is read by column position, not by its headings, so any Windows language should work. `winget show` sends that app's id to Microsoft's catalogue; the report says so. Measured on this PC: 44 of 45 apps winget knows had a licence.
- When it isn't clear which program is the main one, or an app has no folder, the report says "not known". Riot, anti-cheat and driver software have no report.
- Also `lanes apps` and `lanes app <name>`.
- Not tested for real: a laptop, Windows in another language, a PC without winget (stand-in only).

# Lanes 1.57.0

- `cli.py`: the `lanes` command. The client is standard library only; the serving half (`Serve`) runs in the app. They talk over a named pipe whose access list holds only this user, closed to other PCs, and both sides prove they know `~/.lanes/cli.key` (HMAC, a new number each time). Off by default (store key `cli`).
- Switching it on makes `~/.lanes/bin` with the starter and adds that folder to the user's PATH; off and uninstall take both out. `lanes.exe` (`build/cli_exe.cs`, not signed) is tried once; where Windows blocks it, `lanes.cmd` and a shell script are used instead. The .exe exists because a link with & breaks a .cmd in PowerShell.
- Levels: status, find, downloads and the tidy preview answer; mode, download and ram act and are listed; `tidy --go` and `--undo` ask in Lanes' window for up to 2 minutes, and after a no it doesn't ask again for a minute. While a game's mode is on only `status` and `mode off` work.
- Prompted by CLI-Anything (Apache-2.0): the idea only.
- Not tested for real: a PC with Smart App Control on (the fallback was tested with a stand-in), a laptop, a real game, an AI app using it.

# Lanes 1.56.0

- `tidy.py`, "Tidy your folders" in the Downloads tab: sorts loose files by rules (store key `tidy_rules`; the first that fits decides). `plan()` only looks, `go()` rechecks each file and moves it with Windows' own MoveFileEx, which refuses to overwrite. The undo record (`tidy_log`, last 30 runs) is written before the first file moves.
- New files: Off, Suggest (the usual) or Automatic, looked at every 20 seconds and never while a game's mode is on. "New" means not there when Lanes first saw the folder (`tidy_seen`). More than 100 at once and Automatic asks instead. Files put back with Undo stay put.
- Always stays: folders, open files, running programs, unfinished downloads, saved web pages, a program next to its own .dll files, shortcuts, hidden and online-only files, protected software, the never-clean list.
- A settings backup carries the rules, not the folders, history or the Automatic choice. Old installers are also found in `Downloads\Installers`.
- Prompted by Mouzi (MIT): ideas only, no code. Left out: Google Takeout import, translations, ignore files (a "leave these" rule does that).
- 24 December 2026, desktop: a look at the owner's real Downloads (1,384 files) took 0.2 s and nothing was moved; a 300 MB stand-in went to another drive and back unchanged.
- Not tested for real: tidying a real Downloads folder, a Downloads folder kept in OneDrive, a real game, a laptop.

# Lanes 1.55.1

- One look for the app, the desktop boxes and Setup, light and dark. `web/style.css` holds the app's colours; `lanelook.py` holds the same values for the tkinter windows, and draws their tick boxes, corner grip and blue panel with Pillow.
- `--accent` is for selection and lines, `--fill` for the main button and "on". The Mode panel is the one bold thing: dusk blue while nothing runs, the logo's blue while a mode is on.
- Fixed on the way: only the vibrance sliders filled up to their handle, 50 or so small buttons in panels and Quick controls had no style, and the Quick controls banner let headings show above it.
- 24 December 2026, desktop: every tab checked in light and dark and at the narrowest window (940 wide): nothing overflows and text is readable. No behaviour changed.

# Lanes 1.55.0

- `boxes.py`, Desktop boxes in the Monitors tab: folder, note, to-do and clock. Lanes saves (store key `boxes`); one tkinter process only draws, and is stopped while a game's mode is on. No hooks, nothing drawn over a game.
- 24 December 2026, desktop: four real boxes used 25 MB and under 1% of one core, stayed behind windows, came up with Show desktop and went back. Riot's folders are refused and shortcuts to Riot get a plain logo.
- Each release now has `Lanes-Setup-<version>.exe` beside the zip (`build/setup_exe.cs`, built by `make_bundle.py` with Windows' own C# compiler). It unpacks to a temporary folder and opens the same setup window, which offers Install, Update, Repair or Uninstall after looking at the PC. Not signed yet: Smart App Control refuses it.
- Left out for now: dragging files into a box, thumbnails, grouping boxes, weather, music and clipboard history.
- Not tested for real: two screens, screens with different text sizes, a laptop being docked, a cloud-only file, a box coming back after a real game.

# Lanes 1.54.0

- `tune.py`, the Performance check in the PC tab: reads the hardware and Windows, ranks what is worth fixing, changes only four groups of this user's own settings (with Undo) and explains BIOS steps. Never offered: turning off Memory integrity, Defender or Secure Boot, boot timers, services in bulk. Riot and FACEIT can require Memory integrity.
- `winapps.py`: apps can now go for everyone on the PC, through the admin helper (`store_remove`), and makers' trials and offers are listed.
- 24 December 2026, desktop: the check read this PC in about 2 seconds and found its memory at 2133 of 3200 MT/s and Resizable BAR off. The BIOS changes are the owner's to make.
- Not tested for real: removing an app for everyone (the admin helper is off here), a laptop, AMD or Intel graphics (Resizable BAR and the card's lanes are read on NVIDIA only), a PC with makers' trials on it.

# Lanes 1.53.0

- Downloads: ordinary files (`filedl.py`), up to 4 connections in pieces of 8 MB, resumed only when the site confirms it is the same file. The list is kept in `lanes.db` (`dl_jobs`) and part files in hidden `.lanes-<id>` folders beside the destination, so downloads carry on after Lanes closes. Prompted by Gopeed (GPL-3.0) and FluxDown (AGPL-3.0), no code used.
- One manager thread starts what is due and shares out the speed limit; each worker takes a new limit on its input. While a game is on: slow to 1 MB/s (the usual), stop, or no change.
- `dltools.py`: ffmpeg and Deno through winget, yt-dlp from PyPI with its SHA-256 checked and a trial start before it is used. Only on a click.
- 24 December 2026, desktop, for real: a file closed at 36% carried on and matched its size and played; 1 and 2 MB/s limits held; a video from archive.org paused and carried on; yt-dlp fetched from PyPI and used.
- Not tested for real: installing ffmpeg or Deno with winget (this PC has ffmpeg), a real game, a start time overnight, a PC with Smart App Control on.

# Lanes 1.52.0

- Search tab (`finder.py`): names and text in the folders the user picks, one SQLite index (`search.db`) in Lanes' folder, read by a separate low-priority process that waits during games. Idea and query words from Kensaku (MIT); the code is Lanes' own.
- Downloads tab (`fetch.py`): yt-dlp (Unlicense) in a process per download, three at once. Formats, subtitles, tags and cover need ffmpeg; the last three were prompted by Parabolic, no code used. No cookies, logins, config files or plugins. ffmpeg and Deno or Node are used when the PC has them. yt-dlp only updates with Lanes, so a site can stop working until the next version.
- Storage map: scans with several processes (C: on the desktop, 1.21 million files: 21.8 s before, about 9 s now, same totals), folders inside folders, colour by kind, marks across folders. Prompted by disktree (MIT). Its direct reading of the NTFS file table was left out: it needs administrator rights and works on NTFS only.
- `ramkeep.py`: frees RAM when it runs low (off by default), apps to leave alone, Ctrl+Alt+M and a tray item. Prompted by WinMemoryCleaner (GPL-3.0, no code used). Left out: cleaning every X hours, and flushing the registry and file caches.
- `winapps.py`: apps that came with Windows, with Lanes' own advice, removal of several and a way back (`Add-AppxPackage -RegisterByFamilyName`, else the Store page). Prompted by Canta (LGPL-3.0, no code used). Not tested for real: removing or restoring an app.
- Decision, 24 December 2026: Lanes stays on Python.

# Lanes 1.51.0

- New: uninstall leftovers and Store apps (PC tab); project junk, old installers, a never-clean list, drive optimize and Recycle in the storage map (Clean tab). Prompted by a comparison with Mole; written fresh, since Mole is GPL-3.0 and Lanes is MIT.
- `tobin.py` is the one door to the Recycle Bin for all of these: it refuses Windows, program, Riot, Lanes' own and kept folders, installed apps, links, and anything the bin can't hold. `dupes.recycle` uses the same bin-size check and keep list.
- Proof rules: `node_modules` needs a `package.json` beside it, a venv needs `pyvenv.cfg`, `build`/`dist`/`out`/`target`/`obj` count only when Git ignores them. A folder with a repository, keys or tracked files inside is left out.
- Leftovers: only for apps uninstalled from Lanes, only when the folder's name matches the app, no other app lives there and nothing runs from it.
- `tests/tobin_test.py` covers this with stand-in folders and a stand-in Recycle Bin. One throwaway folder went through the real one.
- 24 December 2026, desktop: all 54 suites, install trial and 113 of 113 self-test checks passed. The monitor was off, so `vibrance` skipped its two checks of the screen's real modes; run it again with the monitor on.
- Not tested for real: drive optimize, cleaning with the admin helper, a leftover in Program Files, removing a Store app.
- `demo/make_demo.py` misses `power.js`, `studio.js`, `dashboard.js` and `controls_v2.js`; fix that before the next web demo.

# Lanes 1.50.1

- The engine now checks every 20 seconds that its crash watcher is alive and starts it again if not (`keep_watched()` in `lanes.py`).
- Physical, 23 December 2026, desktop, installed 1.49.1, stand-ins named like a game and a creative app. Gaming mode came on 1.3 to 1.5 seconds after the game started: High performance plan, Do Not Disturb on, creative app paused. All of it went back 0.6 seconds after the game closed.
- Same day, Lanes force-closed mid-mode. In the first run nothing was put back, because the watcher was already gone; what ended it is unknown. In two more runs with the watcher alive, everything was back within 0.6 seconds.
- Not covered: pausing Windows Update and upload caps (the admin helper was off), a real game, and lowered priorities (nothing was busy enough).

# Lanes 1.50.0

- The zip's `Lanes Setup.cmd` opens a window (`build/setup_window.py`): Install on a PC without Lanes; Update, Repair and Uninstall with an older one; Repair and Uninstall with the same version; only Uninstall with a newer one. Settings > Apps > Uninstall opens the same window.
- Setup asks an open Lanes to quit. Versions before 1.50.0 installed with Python don't listen, so there the window asks for Quit from the tray.
- `tests/results_test.py` had failed since 1.49.1's own-folder check in `tweaks.admin()`; the test now accounts for it.
- `tests/installer_test.py` must keep `rt.app_source` on its stand-in: during development it ran the real `remove_admin()` and removed the desktop's admin helper.

# Lanes 1.49.1

- The self-test hung after 1.48.0 moved firmware reads to the admin helper: it runs with its own data folder, which the helper never reads, so each read waited 45 seconds. Lanes now skips the helper whenever its data folder is not ~/.lanes.
- Physical, 22 December 2026: graphics switch. Discrete-only (only the RTX 4090 visible) was set to Hybrid; Lanes reported it pending. After a restart, Intel UHD Graphics appeared beside the RTX 4090, the firmware reported Hybrid, and Lanes recorded the switch as applied. Undo back to discrete-only, which needs one more restart, is still to do.
- The window and taskbar show Lanes' icon instead of Python's (checked on the open window).

# Lanes 1.49.0

New, 22 December 2026:
- `build/make_bundle.py` makes `Lanes-<version>-win64.zip` with its own copy of the signed Python and only the packages Lanes needs (about 26 MB). `tests/bundle_trial.py` exercises installation, update, repair and removal in a temporary folder with a disposable registry key and no other Python on PATH. The current GitHub packaging checks skip the native window test. See [native integration QA](docs/native-integration-qa.md#evidence-for-a-future-approved-release) for the separate release trial.
- The installer refreshes an outdated admin helper with one Windows prompt, and the uninstaller removes the helper. Both are tested with stand-ins only: the real prompt has not been answered yet.
- Copies installed with Python now hear about new releases that carry the zip; Update opens the release page. Lanes.exe copies (1.40.0 and older) ignore a release that has no Lanes.exe, so they need to be told another way.
- Standard Windows accounts still cannot use admin tweaks. This is on purpose: the elevated task would belong to another person's account, and letting a standard account drive it would get round that PC's administrator.
- AW3225QF: the monitor answers every DDC/CI request with an invalid reply (0xC0262589), brightness reads included. Lanes is not at fault. Try DDC/CI in the monitor's own menu.

Still open: a double-click install on a separate PC, and signing. Smart App Control may refuse the unsigned Install Lanes script from a download; it was not testable here because Smart App Control is off on this desktop.

# Lanes 1.48.0

Physical results are kept apart from simulated ones. Hardware: Legion 9 16IRX9, PRO X3 SUPERSTRIKE.

Physical, 20 December 2026:
- Keyboard brightness (new, per-key RGB keyboard over HID, no admin needed): read 9, set 3, read back 3, Undo to 9, read back 9.
- Mouse onboard save on 1.47.1 code: write, CRC and byte-for-byte restore all matched. That run also showed the write resets the live DPI to the first stored stage (1600 to 800). 1.48.0 puts the live DPI and polling back after a save or restore under desktop control. This fix is simulated only: the mouse was off when the retest was due.
- Protected admin helper set up at 17:41. The task runs C:\Program Files\Lanes Admin\py\pythonw.exe -I with Lanes' .py files beside it. Only SYSTEM, TrustedInstaller and Administrators can change the folder. The old unsigned Lanes.exe helper is gone; Smart App Control had blocked it three times when Lanes started. Earlier setups failed because the prompt was raised from a background process.
- Through the helper, on AC at 98%: thermal mode Balanced, Quiet, Undo to Balanced; Windows-key lock on and off; Custom mode, fan levels [2,3,4,5,6,7,8,8,9,10] written and read back identically with Fan_Get_Table, Undo to [1,2,3,4,5,6,7,7,7,7], mode Undo to Balanced. Not yet observed: actual fan speed following the levels, and behaviour after a restart.
- Elevated read probe (read only): Hybrid mode 0, G-Sync MUX on, Balanced thermal mode, firmware fan table readable through Fan_Get_Table. Lighting_ID 0 is invalid here, which is why the per-key HID path was added.

New, simulated only (35 source suites, 111 installed self-test checks):
- Every reinstall changes Lanes' .py files, so the helper shows "Needs update" until Settings > Admin tweaks > Update is run again. The installer could refresh the helper itself.
- Graphics mode (Hybrid modes, discrete-only MUX), thermal mode and Custom-mode fan levels, all through seven fixed helper operations with every value checked. Fan levels use the LenovoLegionToolkit 64-byte table: ten levels from 1 to 10, never below the firmware minimum [1,1,1,1,1,1,1,1,3,5], never decreasing. Each write is read back and the previous table is put back if it differs.

Still to test with the owner present: graphics switch and restart, fan speed following the levels, mouse live DPI after a save, sound (Equalizer APO is not installed), Bluetooth (Intel adapter present), a protected game. Then other PCs, other brands, AMD and Intel graphics.

Physical, 21 December 2026, second PC (read only, nothing changed): ASUS ROG STRIX B550-F GAMING tower, Ryzen 9 5900X, RTX 3070, one DisplayPort monitor, Ethernet only, no battery, no Bluetooth or Wi-Fi adapter.
- Detection against Windows (CIM, PnP, Get-NetAdapter): Windows build, memory, maker, board, CPU, graphics card, desktop chassis, no battery, one display, two outputs and one microphone, one wired adapter at 1 Gbps all matched. The firmware placeholder model "System Product Name" is hidden. Radios and Bluetooth correctly read as not present.
- Graphics against nvidia-smi, four samples taken at the same moments: power within 0.4 W on three samples and 6 W apart on one taken mid-change, temperature within 1 °C, load equal, memory in use within 0.02 GB, both fans 0 RPM with a 0 % target. Driver 32.0.16.2147 is the same driver nvidia-smi names 621.47. AMD and Intel read "not installed".
- Peripherals listed: Wooting 80HE, Logitech PRO X 2 LIGHTSPEED, LAMZU Maya X 8K dongle, Logitech receiver, ASUS AURA controller, NZXT device. Logitech DPI 1600 and 1000 Hz polling were read; nothing was written.
- Orphan service scan and orphan task scan both returned nothing, so no protected component was listed. Legion thermal controls correctly read as unsupported.
- Gaps seen here: no CPU temperature, motherboard fan speed or motherboard temperature is exposed (ACPI thermal zones are empty and HWiNFO is not running), so those cannot be compared with the maker's readings on this board. The AW3225QF does not answer DDC/CI, so brightness control is not offered. The sensor read took 17 s while this PC's hard disk was saturated.
- Not done on this PC: any change to devices, power, display, network or sound; a live mode change or crash recovery (simulated only, 52 suites and 111 self-test checks); install, upgrade and uninstall; a protected game.

# Lanes 1.47.1

Corrects hardware code in 1.47.0 that passed simulated tests but did not match real hardware.

- Battery charge mode used the wrong Lenovo control codes. It now uses 0x831020F8. Physical result, 20 December 2026, Legion 9 16IRX9 on AC at 98%: conservation, normal, rapid and Undo were each set and confirmed by firmware readback, then rapid was restored. Not yet observed: charging actually stopping at the conservation limit, and behaviour on battery or after a restart.
- Onboard mouse memory could not be read on the PRO X3 SUPERSTRIKE, and the write layout was for a different format. Reading now passes the checksum. Writing is limited to format 8 and is not yet tested on hardware.
- Legion firmware fan curve writing is removed. It had an invented format and no readback. The curve designer is preview only.
- Restoring a remapped button now maps it to itself. The PRO X3 does not offer this remap feature.
- Lanes run from source no longer creates the administrator helper, because any program could change the files it would run. An existing helper in Program Files keeps working.
- 34 source suites and 111 installed self-test checks passed. These are simulated or interface checks, not physical hardware results.

Still open before 2.0.0: every item in ACCEPTANCE.md, real fan curve support, an administrator helper for the source install, and trusted signing.

# Lanes 1.47.0 development source (signed Python side-by-side runner + 1.41–1.46 core modules)

- **Smart App Control diagnosis & ₹0 side-by-side runner**: Confirmed via `Microsoft-Windows-CodeIntegrity/Operational` (Event IDs 3077/3033, Policy `{0283ac0f-fff1-49ae-ada1-8a933130cad6}`) that SAC blocked unsigned PyInstaller builds of 1.40.1 and 1.40.2. Kept Smart App Control enabled and left the installed 1.40.0 `Lanes.exe` untouched (SHA256 `D629C3F26BEE757EDAA41629AA14E1E4C7D08E24006C549DBC58AF64053ACDFA`). Created `build/create_dev_shortcut.py` and Desktop shortcut `Lanes Dev.lnk` launching `lanes_app.pyw` through PSF-signed `pythonw.exe`. Fixed non-frozen `_self_cmd` (`lanes_app.pyw`) and elevated helper launchers (`tweaks.elevate_target`). Added `.github/workflows/build-and-sign.yml` for future $0 SignPath Foundation OSS signing.
- **Core backend modules added (1.41–1.46)** and wired onto `controls.Controls` / `build/Lanes.spec`:
  - `hardware_controls.py` (1.41): Lenovo EnergyDrv charge limit (Conservation) & Rapid Charge (live read verified on this Legion), Legion GPU MUX/iGPU switching, custom fan curve encoder/writer, NVML desktop GPU fan target, multi-level keyboard backlight & EC switches.
  - `mouse_prog.py` (1.42): Backup-first CRC-verified Logitech HID++ `0x8100` onboard writes & restore, `0x1B04` button remapping (protecting Left/Right click), anti-cheat-guarded multi-step macros, per-mode `LampArray` RGB.
  - `audio_dsp.py` (1.43): Equalizer APO managed `config.txt` include attach/detach with SHA-256 backup, 10-band EQ + channel mix + spatial crossfeed, capture/mic noise-cut & voice DSP, Windows Spatial Sound encoder discovery.
  - `gpu_vendors.py` (1.44): Single-program NVIDIA DRS tuning (Low Latency, Power Mode, Texture Quality), AMD ADL2 & Intel IGCL (`ControlLib.dll` live-detected on this PC), display driver update verification, HWiNFO64 shared-memory & ACPI thermal zone sensors (wired into `local_tools.sensors()`).
  - `native_tray.py` & `service_cleanup.py` (1.45): Native Windows Power Mode, Light/Dark theme, Display Refresh Rate (240 Hz live-verified), and DND controls; backup-first orphan Win32 service cleaner.
  - `ai_manager.py` (1.46): Loopback Ollama/LM Studio/CLI verification, live multi-GPU VRAM budget (live-verified on RTX 4090), Ollama VRAM unload, and GGUF layer placement recommender.
- **UI wiring & gap fixes completed**: Added `web/controls_v2.js` and wired all `1.41`–`1.46` UI panels into `web/index.html` (with `#gpu-program.title` path fix, Low Latency/Power Mode Undo, auto-load on `<details>` expand, Per-Mode RGB & Run/Delete macro controls), hooked `mouse_prog.apply_mode_rgb` into `lanes.MODE_HOOKS` and crash/quit recovery plus desktop GPU fan safety restore, added MIT `LICENSE`, refreshed `README.md`, and fixed `.github/workflows/build-and-sign.yml` (`artifact-id` output) & `windows.yml`.
- **Signed runtime installation (`build/install_runtime.py`)**: Installed `1.47.0` cleanly into `C:\Users\shiha\AppData\Local\Programs\Lanes\app` with Desktop (`Lanes 1.47.lnk`), Start Menu (`Lanes 1.47.lnk`), and Settings > Apps registration launched via PSF-signed `pythonw.exe`. Preserved installed `1.40.0` `Lanes.exe` untouched with SHA256-verified backup at `Lanes-1.40.0.backup.exe`.
- **Verification**: **34/34 source test suites passed** and **111/111 live WebView2 self-test checks passed** directly from the installed `Programs\Lanes\app` copy via signed `pythonw.exe` (`68.8 s`, zero page errors, all new UI buttons verified wired, tray Quit verified).
- **Still open before 2.0.0**: Run physical hardware/live tests (Bluetooth reconnect, dual-adapter outage, Equalizer APO live playback/mic, protected game match, non-Lenovo PCs, clean Windows PC), and activate trusted signing (SignPath Foundation via `.github/workflows/build-and-sign.yml` or Microsoft Store MSIX).

# Lanes 1.40.2 development build

Windows blocked the unsigned executable during launch verification (4551). Do not distribute or install this candidate. SHA256 52BEB00AAB0ABDF89AD8619CB66E21A38646F6FF92495827785BB179B5A9472A

The wizard and 28 source suites passed. A disposable upgrade with a real Windows launch denial restored the prior executable and skipped registration. The new check runs before setup removes rollback files. It checks executable startup and imports, and cannot guarantee later Windows trust decisions. Packaged self-test could not run.

Restored 1.40.0 after Windows blocked 1.40.1. The previous 1.40.0 executable passed 103 packaged checks. Its Desktop shortcut launched a responsive window. Keep it closed during any future upgrade. 1.40.1 Quit improvements remain in source.

# Lanes 1.40.1

Choose Quit from the tray or the main window to exit. The X still hides Lanes to the tray.

The old installer could replace the file used by a running session. Loading additional code during shutdown then failed. Setup now asks compatible sessions to quit, waits for exit and refuses to replace an active executable. Close older sessions before upgrading.

Tray Quit runs independently of queued actions. Lanes loads its shutdown dependencies at startup, guards against duplicate quit requests and logs individual cleanup errors while continuing to close.

104 of 104 packaged checks and all 28 source suites passed. The packaged test hides the window, invokes the Quit menu callback and checks engine shutdown after the window loop returns. This personal build is unsigned.


# Lanes 1.40.0

If the older window is still running, choose Quit in Lanes and reopen it from Start. Look for v1.40.0 next to the logo.

- Wi-Fi now reports Connected, Not connected or Off when Windows can confirm the state. Connected means a Wi-Fi network link exists. Ethernet may still carry internet traffic.
- Click Sound for output and microphone controls.
- Choose Compact layout to shrink mode tiles. Select a mode and click Pin mode to move it to the front.
- Review settings shows saved preferences without activating a mode.
- Click CPU, GPU, RAM or frame rate to inspect recent readings. FPS needs a measured session.
- The lights at the top of Overview follow system load. Use Settings > General > Moving lights to turn them off. Windows reduced motion takes priority.

103 of 103 packaged checks and all 28 source suites passed. Edge interaction checks used sample dashboard data. This is an unsigned personal build. Hardware coverage and the remaining 2.0 work are unchanged.


# Lanes 1.39.0 · Activity mouse settings and running version

The gray version beside Lanes in the upper left identifies the running build. If an older session is open when Setup updates the installed file, quit it from the tray and reopen Lanes to use the new build.

## Save a desktop mouse rule

1. Open Mouse and find Mouse profile by activity. Select the activity.
2. Choose Read desktop settings. The mouse must be in Desktop control and support DPI, polling and profile queries.
3. Enter DPI, select one of the supported rates and choose Save for activity.
4. Start that activity. End it to restore the prior values. If the mouse disconnects, reconnect it in Desktop control and select Retry restore after the activity ends.

The rule replaces the selected activity's onboard slot rule. Both axes use the chosen DPI. Device matching uses the model and connection, so an identical replacement mouse can match. G HUB can override values. A manual change is preserved if the live value differs from the setting Lanes applied. No onboard memory is written.

## Verification

99 of 99 packaged checks and all 28 source suites passed. The isolated upgrade from 1.38.0 verified the payload, shortcuts and registry rollback. Elevated helper removal and delayed deletion were simulated.

A temporary Code rule on the physical Logitech PRO X3 SUPERSTRIKE changed 1,600 DPI and 1,000 Hz to 1,500 DPI and 500 Hz. Both axes and polling returned to their starting values. No restore remained pending and the test did not modify saved user rules. Simulated tests covered disconnection, manual DPI changes, failed rate writes, invalid settings and journal recovery. The packaged checks cover the header text and controls.

The build is unsigned. The desktop settings feature is separate from programming the device's onboard memory. The other outstanding 2.0 requirements still apply.

# Lanes 1.38.0 · Windows upgrade fix

## Updating over an existing installation

Launch the new Lanes Setup file and choose Update. Setup uses the existing per-user Programs folder. It preserves mode settings, preferences and history and refreshes the Start menu shortcut. The desktop checkbox follows the current shortcut by default. No uninstall is needed.

When the running version supports the new handoff, confirming Update asks Lanes to quit normally. The installer waits for the app and watcher processes to exit. It does not force-terminate them. Choose Open Lanes to restart after installation.

Older versions such as 1.35.0 have no handoff listener. Setup can move their running image aside, install the verified replacement at the same path and let the old session finish. For this first update, select Quit from the old tray icon and open Lanes from Start or the desktop. The X hides the old window. The next launch cleans up retired files when Windows releases them.

Setup retries transient locks, rejects an older version over a newer registered version and serializes replacement by compatible installers. Windows permissions or an exclusive lock can still prevent an update. Keep security protections enabled. This build is unsigned. Update behavior applies when you run a new installer. There is no background download or automatic release feed.

## Verification

97 of 97 packaged checks and all 27 source suites passed. A disposable Windows executable reproduced access denied during direct replacement. Tests covered replacement while the old process stayed alive, a temporary lock, rollback, a persistent lock and the new Windows quit signal. Isolated upgrades from 1.35.0 and 1.37.0 verified executable hashes, shortcut targets, uninstall registration and rollback after a forced registry error. Elevated helper removal and delayed deletion were simulated.

# Lanes 1.37.0 · Private Windows build

## Connection check

- **Compare Ethernet and Wi-Fi** uses three IPv4 TCP connections per adapter and verifies the server certificate for www.microsoft.com. It also checks which adapter Windows uses without forcing a route. The timing is median TCP connection time. It excludes TLS handshake time and does not measure game latency or download speed. A failure may be specific to that site.
- **Watch for 90 seconds** follows Windows routing. It checks the same site about every four seconds and records adapter changes, failed checks and the first successful check after a failure. The time between samples is an estimate of recovery time. Stop cancels future samples. The history stays in the panel until the next run or app exit.
- **Check Wi-Fi and Ethernet failover** reports the gateway states and combined route costs when both adapters qualify. A stale neighbor entry alone does not trigger repair. The elevated repair checks Windows route selection and the specific alternate adapter's gateway. An unbound ping to a gateway shared by both adapters cannot identify which one answered.

Use comparison only on trusted networks without a VPN. The tests are opt-in and make no connection changes. A repair has separate confirmation and can interrupt active connections.

## Verification

97 of 97 packaged checks and all 26 source suites passed. The network tests cover a changing route, ambiguous source addresses, connection failure, successful priority change and rollback using simulated route commands. A separate JavaScript test covered Ethernet loss, recovery over Wi-Fi, return to Ethernet, timeout and stopping during an outstanding request.

An isolated upgrade from 1.36.0, shortcut verification, forced rollback and registry cleanup passed. Elevated helper removal and delayed deletion were simulated. The existing installation was left untouched. The installer remains unsigned.

## Still open for 2.0

A live outage and route repair have not been exercised. Pending work includes firmware fan curves, charging and GPU switching, mouse memory writes and hardware mapping, system-wide audio processing, physical Bluetooth reconnect, protected-game testing, additional GPU optimization, service cleanup, provider testing and clean-machine verification.

## Live network results

The new comparison verified 3/3 connections on each adapter. Ethernet had a 14.3 ms median TCP connection time and Wi-Fi had 21.7 ms. Windows selected Ethernet for all 23 checks during the 90-second backend run. Route priorities and adapter identities matched before and after. The final Wi-Fi neighbor entry was stale. No repair was indicated.

# Lanes 1.36.0 · Private build and 2.0 readiness

## Where to find Wi-Fi and Bluetooth

Open Overview. The new Wi-Fi and Bluetooth buttons sit above Mode. Each opens Quick controls with the corresponding section highlighted. Opening the section leaves radio power unchanged. The status updates on focus and every 15 seconds while Overview is visible. Radio on means the adapter is enabled. Use the panel to see saved Wi-Fi profiles or paired devices. The original Quick controls button remains available.

## Evidence for the next release

| Work | Current evidence | Still needed |
|---|---|---|
| Firmware | Balanced was restored in the previous Legion test. The fan designer previews a curve and exports CSV. | A verified way to apply fan curves, charge limits, rapid charge and GPU switching. The separate cooling switch reported no support. |
| Mouse | The physical slot backup and comparison matched. Explorer shortcut registration passed. | Safe device writes, hardware mapping, macros and live side-button checks. |
| Audio | Windows mute status was readable. Channel mixing and EQ configuration passed isolated file tests. | Live system-wide playback, noise suppression and spatial processing. |
| Network | Four TLS connections succeeded over Ethernet and four over Wi-Fi. Windows preferred Ethernet. Lanes correctly declined repair while both gateways were reachable. | A real failover and recovery test. The healthy-path check did not exercise automatic repair. |
| Devices and games | Radio checks and protected process recognition passed. | Bluetooth reconnection with a paired device and in-game compatibility testing. |
| Other features | Existing per-app GPU settings, cleanup and launcher checks passed their automated tests. | Additional GPU tuning, provider runs, native tray controls and service cleanup. |
| Installer | 1.35.0 was verified running from its installed location. Its Desktop and Start shortcuts pointed to the matching executable. | Clean-machine verification. The current installer is unsigned. Signing and distribution are outside the private release target. |

## Verification

96 of 96 packaged checks and all 25 source suites passed. The two new packaged checks examine dashboard navigation. The isolated 1.35.0 upgrade exercises shortcut resolution, forced rollback, file copies and registry cleanup. Elevated helper removal and delayed deletion are simulated. The running copy has not been replaced.

# Lanes 1.35.0 · Private Windows build

**2.0 is still pending.** The checklist below separates verified functions from untested or unavailable controls. Automated passes only cover the checks listed.

## Try the new controls

- **Settings → Custom shortcuts → Mouse back or forward · File Explorer.** Assign up to six Lanes actions. Both the active window and the pointer must be in File Explorer. This replaces normal navigation there for every mouse. Remove both mappings to release the [Windows mouse hook](https://learn.microsoft.com/en-us/windows/win32/winmsg/lowlevelmouseproc). This is opt-in and does not write to the device.
- **Device controls → Fan curve designer.** Enter five rising temperatures and nondecreasing fan percentages. Save per activity or export a CSV. The NVIDIA sample checks a sensor and estimates the requested fan percentage. Actual fan speeds stay under firmware control.
- **Playback EQ → Playback channel mix.** Choose original stereo, headphone blend, mono or swap left and right. Save with the mode or export the configuration. These options require a configured [Equalizer APO playback device](https://sourceforge.net/p/equalizerapo/wiki/Configuration%20reference/). The browser preview does not process the channel mix.

## Verification and 2.0 requirements

| Area | What passed | Open requirement |
|---|---|---|
| Cooling | NVIDIA read 62 °C and the sample curve calculated 64%. The viewer parsed 15 curves from the previous elevated capture. | Actual curve writes and live RPM. This Legion reported zero support for the separate boost switch. |
| Battery and graphics | Previous administrator check read the charge and iGPU codes. | Verified charge-limit, rapid-charge and GPU switching commands. Use Lenovo Vantage for these controls. |
| Mouse | Live slot 1 backup and comparison matched. Desktop control, 1,600 DPI and 1,000 Hz stayed unchanged. Both Explorer bindings registered and released on a real Windows message loop. Scope and event handling used fixtures. | Physical side-button activation, device-specific remapping, macro storage and writing profiles to mouse memory. |
| Audio | Temporary playback configurations verified all three mixes, mode changes and neutral restoration. Both default mute states were readable. | No default Equalizer APO installation or endpoint effects were detected. Live playback, system-wide suppression and spatial processing remain open. |
| Network and devices | Ethernet up. Wi-Fi off. Bluetooth on with no paired endpoint. The repair logic declined to change a healthy single route. | Bluetooth reconnection skipped as agreed. No failed redundant route was available for live repair testing. |
| Game protection | Three active Riot or Vanguard processes matched the protection rules. | A protected game was not running. In-match compatibility, frame limits and live GPU optimization remain unverified. |
| Tray and cleanup | Regression suites passed. | Some controls still depend on Windows settings. Leftover service removal remains manual. |
| Installation and recovery | Isolated 1.34.0 upgrade, shortcut and registry cleanup, forced rollback and disposable crash recovery passed. | No clean-machine installation. Elevated helper removal and delayed executable deletion were simulated. |

## Build checks

94 of 94 packaged checks and all 25 source suites passed. The tests used isolated settings. The installed app was left untouched. This build remains unsigned and may be blocked by Windows. Leave security protections enabled. Signing, public distribution and cross-brand certification are outside this release target.

# Lanes 1.34.0 · Private Windows build

## Results on this PC

| Area | Verified | Remaining |
|---|---|---|
| Legion cooling | Elevated read found 20 tables. 15 had distinct increasing temperature points. Five had repeated 127 values and were excluded. The fan boost capability reported zero. | No supported boost switch or live RPM on this unit. Fan tables stay read-only. |
| Thermal presets | Started Balanced. A read of Quiet triggered the restore path. The final read confirmed Balanced. Both writes returned a negative acknowledgement. | The updated logic uses independent readback. It passed a simulated replay of that response. It has not been retested with another physical write. |
| Battery and graphics | Charge and iGPU status codes are readable in the administrator panel. | No verified charge-limit, rapid-charge or graphics switching commands. No changes made. |
| Mouse and keyboard | PRO X3 slot 1 produced a 255-byte snapshot with valid checksum and matching repeat reads. Desktop mode, 1,600 DPI and 1,000 Hz remained unchanged. Windows registered and released F13 through F24. | Direct remapping, custom device macros, memory writing and physical side-button activation. |
| Audio | Windows exposed microphone and speaker mute states. Simulated mute actions passed. | No endpoint effects exposed and no default Equalizer APO installation. System EQ, noise suppression and spatial processing remain unverified or unavailable. |
| GPU and monitoring | RTX 4090 Laptop detected. Elevated CPU and GPU temperature reads returned 78 °C and 60 °C at the time of the check. | In-game testing, broader GPU controls and desktop fan control. |
| Connectivity and tray | Bluetooth on, no paired endpoints returned. Wi-Fi off, no repair offered. | Live pairing, reconnection and route recovery. Some controls still open Settings. |
| Cleanup and protection | Three running Riot or Vanguard processes recognized as protected. | No live game session or service deletion. |
| Installation | Isolated upgrade from 1.33.0, shortcut resolution, forced rollback and registry cleanup passed. | Elevated helper removal and delayed deletion were simulated. No clean PC test. The installer remains unsigned. |

## Using the changes

- In **Mouse → Logitech onboard profiles**, read profiles, choose an enabled slot and select **Back up slot**. Compare with the latest backup checks the slot without switching. The binary file is a private copy of that slot only. Lanes cannot write it back.
- In **Settings → Custom shortcuts**, assign up to six built-in actions. Microphone and speaker mute actions require a separate shortcut from mode changes. Side triggers work inside Lanes. Global keys require a device that sends the corresponding key.
- In **Legion controls**, check the current preset before changing it. An independent read now checks the result even if the firmware setter returns false. If verification fails, refresh and check the actual mode.

## Test scope

93 of 93 packaged checks and all 24 source suites passed. A disposable worker survived its controller's forced exit. The watcher restored priority, cleared stale state and returned a temporary EQ file to neutral. No real audio processor was involved. The existing installation was left untouched. Keep Windows protections enabled.

# Lanes 1.33.0 · Private Windows build

## New controls

- **Legion controls → Temperature boost** is available only when the firmware reports its extra cooling switch is off. The panel checks CPU and GPU temperatures about every 20 seconds. Either sensor can start boost at 80 °C by default. Both must fall to 65 °C or lower before release. You can adjust both thresholds. Stop and close requests restoration and verifies the switch when Lanes turned it on. A crash or unreadable sensor can leave extra cooling enabled. Check the firmware switch manually after an error. This feature does not set fan RPM.
- **Settings → Custom shortcuts** supports Mouse back and Mouse forward inside the Lanes window. F13 through F24 work as global triggers while Lanes runs, including from devices already configured to send those keys. Assign up to three built-in actions. Remove releases the shortcut. No mouse memory is written.
- **Playback EQ** saves ten bands and preamp headroom by mode. Use bands for mode writes Lanes-playback.txt in the default Equalizer APO config folder if writable. In the [Equalizer APO editor](https://sourceforge.net/p/equalizerapo/wiki/Configuration%20reference/), add one Include directive for Lanes-playback.txt under the intended playback device. Check playback EQ verifies the file only. Remove mode EQ clears that mode. Unassigned modes write a neutral file. If the folder is unavailable use manual export. Leave folder permissions intact. No processor is installed by Lanes.

## Remaining work

| Priority | Area | Still open |
|---|---|---|
| 1 | Hardware | This Legion was detected but the fan switch returned no state in the normal session. Live boost, custom fan curves on desktops and laptops, charge limits, rapid charge and GPU switching remain unverified or unavailable. |
| 2 | Peripherals | Read-only PRO X3 check returned 1,600 DPI and 1,000 Hz. Physical side button and F-key testing, device remapping, macro programming and onboard writes remain open. |
| 3 | Sound | No driver effect controls or default Equalizer APO configuration detected. Live audio, system noise suppression and spatial processing remain open. |
| 4 | GPU | Live driver changes, in-game optimization and additional AMD and Intel controls. |
| 5 | Tray | Some controls still use Windows settings. Verify physical Bluetooth reconnection and network recovery. |
| 6 | Cleanup | Service deletion remains manual. Task removal needs an eligible real-world test. |
| 7 | Recovery | Clean Windows installation, protected game compatibility and combined hardware recovery. |

## Scope of verification

92 of 92 packaged checks and 23 of 23 source suites passed, including six new cases. Simulated firmware, a temporary EQ configuration and mock shortcut registration were used. A real disposable process crash restored the test worker priority and neutral EQ. The first run could not locate the simulated configuration in the child process. The passing run explicitly directed both processes to that temporary location.

The isolated 1.32.0 upgrade verified shortcuts, disposable registry cleanup and rollback after a forced error. Elevated helper removal and delayed executable deletion were simulated. The current installation was left in place. This build is unsigned and Windows may block it. Keep Windows security enabled.

# Lanes 1.32.0 · Private Windows build

**91 of 91 packaged checks and 22 of 22 source suites passed.** The scan exported 22 rows. The isolated upgrade from 1.31.0, forced rollback, shortcut resolution and registry cleanup passed. The test simulated elevated helper removal and delayed file deletion.

## What changed

- **PC → Device controls → GPU for a game or app → NVIDIA frame rate limit**. Choose an executable and check its existing [NVIDIA driver profile](https://docs.nvidia.com/nvapi/group__drsapi.html). Only single-program profiles are accepted. A limit of 20–1,000 FPS, Off or Undo is available when supported. Driver settings persist between modes and can affect matching copies of the program. A second read checks for outside edits. Restart the target app after a change.
- **Quick controls → App volume mixer**. Refresh the playing apps, then adjust an individual session on the default output. Changing volume leaves mute unchanged. The [taskbar visibility control](https://learn.microsoft.com/en-us/windows/win32/shell/abm-setstate) can switch auto-hide on or off. This stays in Windows until reversed.
- **Missing programs → Check tasks I can disable**. Review and disable a qualifying task first. Then **Back up and remove** offers a separate confirmation. Lanes checks the task again, saves and verifies an XML backup, and refuses deletion if anything changed. It only handles eligible non-elevated tasks for the current user with a missing executable. For restoration, inspect the XML and use Import Task in Task Scheduler. Keep the backup before uninstalling. No Windows service is deleted.

## Development priorities and remaining tests

| Priority | Area | Evidence and next requirement |
|---|---|---|
| 1 | Cooling, charging and GPU switching | The RTX 4090 Laptop reports GPU power but no measured fan RPM. Firmware tables require elevated access. The fan viewer is read-only. Custom curve writes, charge limits, rapid charge and graphics switching remain open. |
| 2 | Mouse, keyboard and onboard memory | Live read confirmed PRO X3 desktop mode, 1,600 DPI, 1,000 Hz and slot 1 enabled out of five. Direct mapping, advanced macros and writing onboard profiles remain open. |
| 3 | Audio processing | Silent-session volume adjustment and restoration passed. Default devices exposed no compatible tone or gain switches. Full system-wide EQ, noise suppression and spatial processing remain open. |
| 4 | GPU optimization | NVIDIA profile reads, staging an 83 FPS cap and discarding it passed on two profiles. Fresh read confirmed no change to the Chrome profile. Persisting a cap, measuring in-game FPS and driver installation still require live tests. |
| 5 | Windows tray | App mixer passed on a real silent audio session. Taskbar state read succeeded. Switching auto-hide was simulated. Some controls still open Windows settings. |
| 6 | Leftover cleanup | Live scan found no eligible tasks. Simulated disabled-task deletion, backup verification and refusal on mismatched XML passed. Service cleanup remains review-only. |
| 7 | Physical tests | See results below. No live Wi-Fi failure, headset, game session or separate Windows environment was available. |

## Physical results

- **Activity recovery**. A separate test process wrote a Code-mode recovery record and changed only a disposable worker's priority. After an abrupt exit, the Lanes watcher restored the original priority, kept the worker alive and cleared the stale state. This tests one real recovery path. A crash during combined display, audio and firmware changes remains unverified.
- **Local AI**. The Lanes queue chose a CPU job first when the GPU memory threshold was unmet. A local test harness started both jobs in turn using Windows ML and a digest-verified [ONNX Model Zoo MNIST classifier](https://github.com/onnx/models/blob/main/validated/vision/classification/mnist/README.md). CPU completed 1,133 classifications in 60.05 seconds. DirectX high-performance completed 1,065 in 60.03 seconds. Both used one repeated synthetic digit and a 50 ms pause between calls. These counts show sustained execution, not comparative performance or LLM compatibility. No cloud model calls were made.
- **Network and Bluetooth**. Ethernet was active, Wi-Fi off and no redundant route available. Lanes correctly withheld failover. Bluetooth was on with no paired devices or Classic playback endpoints. No connection or pairing was changed.
- **Anti-cheat**. Vanguard's driver was running. Three live Riot or Vanguard processes were recognized as protected. No game was launched and no protection was disabled. Compatibility during a match remains untested.
- **Installation**. Setup is private and unsigned. Keep Windows protections enabled. Choose Check this PC before installing. The existing installation stayed untouched.


# Lanes 1.31.0 private build

Added a capability-gated Legion fan-cooling switch and read-only firmware curve viewer. No custom fan table, GPU mode or charging writes. Live WMI reads were denied without administrative access. Never assume that WMI metadata proves control support.

Per-mode audio now supports a named input's gain, communication roles and an initial volume ceiling for other apps. Automatic gain and loudness switches require supported hardware. Neither was reported on this PC. The real silent test session changed from 100% to 93% and restored to 100%. No ordinary playback session, microphone or default route was changed.

Run tests/run_checks.py for isolated tests. tests/silent_session_smoke.py takes the source directory as its argument and plays silence in a new session to verify the mixer. tests/fan_view_smoke.py uses simulated firmware tables. Both should run from a temporary working directory. Earlier limitations still apply.

# Lanes 1.30.0 private PC build

New per-mode AC/DC system cooling, boost mode and energy preference controls. The Windows plan API round trip passed for all six new fields on an inactive clone, removed after testing. Added NVIDIA fan RPM queries, on-demand recent microphone, camera and location use and llama.cpp placement, context and headroom settings. This PC exposes zero NVML fan channels. No firmware writes and no automatic software installations. See the build notes for scope. Keep all prior limitations until independently verified.

# Lanes 1.29.1 private build

PRO X3 SUPERSTRIKE, format 8, one of five slots enabled. The device retained 800 DPI on return from onboard slot 1 to desktop control. The first test required explicit restoration of 1600 DPI. The fixed profile selector captures desktop X/Y DPI and supported polling rate, restores inherited values, and verifies them. The second live test confirmed automatic restoration to desktop mode at 1600 DPI on both axes and 1000 Hz. Polling stayed constant throughout. No profile programming, hardware button edits or firmware writes. Retry restore is available in Mouse profile by activity. This test covered direct slot selection and restoration, with activity transitions tested separately by simulation.

Keep 2.x and 3.x reserved. ACCEPTANCE.md tracks physical test requirements. No signing or public release.

# Lanes 1.29.0 private PC build

## Mouse profile by activity

In the Mouse tab, click **Read profiles**. Select an existing enabled slot, then choose a Lanes activity and **Use selected slot**. You do not need to press Switch to save a rule. Baseline stays excluded. When a mode ends, Lanes attempts to restore the previous selection if the current slot still matches what Lanes applied. If the mouse is disconnected, reconnect it, end the activity and choose **Retry restore**.

Rules match model, connection and profile format. Identical devices can match. Changing slots can change buttons, DPI and polling. No new device profile or button assignment is written. Keep a second input device available. Check the slot in your device utility after an interrupted session.

## EQ export

Under **PC → Device controls → Equalizer preview**, adjust the ten bands or load a saved preview and click **Export for Equalizer APO**. Lanes writes a new text file with preamp headroom and a GraphicEQ line. To use this file outside Lanes, an existing Equalizer APO installation needs to be configured for the output. Review the [Equalizer APO configuration reference](https://sourceforge.net/p/equalizerapo/wiki/Configuration%20reference/) before importing the file in its editor. Lower playback volume first. Lanes does not install a processor or modify your audio configuration.

## Verification limits

The PRO X3 reported onboard profile support, but a later slot read failed while G HUB was running. No physical profile was switched. Simulated tests covered mode changes, manual override, failed switching, reconnection and recovery. File export was tested locally. System playback was not tested. The installer is unsigned. Physical cross-brand validation, custom fan curves, charge limits, wider peripheral programming, system-wide processing and trusted signing remain open. Keep public distribution out of scope.

# Lanes 1.28.0 private PC build

Keep 2.x and 3.x reserved. No public distribution.
- Per-adapter DXGI identities and dedicated VRAM checks, per-card 30 second startup reservations and explicitly armed game rules for recording, light or normal Gaming. Queue checks do not bind the workload to a GPU.
- Classic Bluetooth audio reconnection on compatible Windows drivers. A one-shot request needs a verified active endpoint. Optional retries expire on exit or five consecutive failures.
- Speaker bass, midrange and treble when a compatible hardware path is present. Readback and conditional undo. Local EQ and microphone previews remain separate.
- Binary keyboard switch in the approved Legion panel if driver metadata and readback support it. No charging, MUX or custom fan table writes.
- Reversible task disabling only for eligible user-level tasks with missing executables. Services remain review-only.
- Run tests/run_checks.py, tests/setup_smoke.py and tests/isolated_install.py with the two private builds. The last test uses an isolated key, links and directory. No physical cross-brand or clean-PC certification.
- Continue tracking ACCEPTANCE.md, especially physical testing, firmware controls, peripheral profile writes, live driver and network recovery, system audio processing, application compatibility and signing.

## Previous handoff
# Lanes 1.27.0 internal build

Keep public distribution out of scope. Reserve 2.x and 3.x until open work is complete.
- PC > Device controls now saves separate plugged-in and battery maximum CPU state, screen idle and sleep values by activity mode. Blank means inherit. Changes are journaled before each write. Restore skips values changed manually.
- Optional Battery Saver automation follows the next unplug event only if the engine is running and no mode is selected. A manual mode change releases automation ownership.
- Battery readings and optional once-per-charge reminders. The reminder cannot cap charging. Firmware controls still depend on the maker app. The Lenovo Vantage link appears only if its Start entry is detected.
- Native read, write and restore passed for all six settings on a disposable inactive Windows plan. The temporary copy was deleted. Physical power-source changes, sleep and firmware changes were not exercised.
- Open work from the previous internal build still applies.
- Chassis detection is independent of battery presence. The PC page and portable check identify tower, workstation, notebook and mini PC cases. UPS-equipped desktops keep AC controls.
- Quick controls includes a 15-minute to four-hour idle sleep timer. System and display requests run on a dedicated thread and are released on cancellation or exit.
- Read PC sensors queries existing LibreHardwareMonitor or OpenHardwareMonitor WMI providers when available. No sensor driver installation. See ACCEPTANCE.md for the full private checklist.

## Previous handoff
# Lanes 1.26.0 internal test build

Keep public distribution out of scope. Reserve 2.x and 3.x until outstanding work is complete and verified.
- Windows mouse and keyboard controls with conditional undo. Logitech format 7/8 onboard directory inspection and enabled slot selection only. No flash writes. Descriptor read live. Slot operations tested with stand-ins only.
- Isolated elevated Legion thermal preset panel with manual confirmation and verification. No custom fan curves, charging or MUX writes. Firmware methods require a live test.
- Optional queue VRAM threshold with 30 seconds of conservative startup headroom. Does not allocate GPU memory to a program.
- Ten-band local EQ profiles and headphone spatial previews. Five second microphone suppression test when supported. No system-wide audio processor.
- Verify missing startup targets again before disabling a selected current-user entry. No automatic task or service deletion.
- Still outstanding: hardware and game verification, charge and lighting control, advanced mouse configuration, native system audio effects, broader driver tuning, Classic Bluetooth reconnect, multi-provider workloads and clean machine testing.

## Previous handoff
# Lanes 1.25.0 local preview

- Select Check this PC from Setup to run a local scan before installation. The scanner uses a temporary profile and saves text only on request. A detected capability does not prove write support.
- Settings now includes Ctrl+Shift+F1 through F8 shortcuts. Choose one to three Lanes actions per slot. No input injection, game macros or device firmware changes.
- Setup stages files, checks executable hashes and restores prior copies on a failed upgrade. Registry recovery is best effort. Tests use temporary payloads and simulated registry writes.
- No trusted signing, publishing or live installation. Still verify with a second PC. Keep the existing hardware utilities until each specific replacement works.

## Earlier notes
# Lanes 1.24.0 local preview

- Per-app Windows GPU preference picker with undo. The preference persists outside modes. The game may override the preference.
- Windows LampArray single-color lighting and GATT reconnect requests during the desktop session. No custom kernel components or input injection.
- Per-mode volume checks newly opened audio sessions every five seconds. Driver effects open in Windows.
- Local Ollama manifest memory estimates, disk health, available disk temperatures and Windows privacy review.
- Optional Ethernet and Wi-Fi failover changes only a failed default route metric in ActiveStore after rechecking gateway states and obtaining consent. Verification failure triggers rollback. No live repair tested.
- Expanded process exclusions and simulated uninstall coverage. Keep Windows security enabled.
- Open work includes hardware testing, macros and onboard mouse profiles, native audio processing, full vendor graphics tuning, live provider and game testing, clean Windows installation lifecycle, trusted signing and release.

## Earlier notes
# Lanes 1.23.0 local preview

- Quick controls includes brightness, supported player controls and reported Bluetooth battery charge.
- Mode audio can adjust active app sessions and preserve manual volume changes on restore.
- Network diagnostics include adapter details and saved targets. Missing service and task executables are reported for review only.
- Hardware checks include available GPU power, Windows fan targets and local low-resource warnings. Logitech polling coverage requires a successful device query.
- The queue estimates GGUF memory and detects Antigravity CLI separately from the desktop app.
- Applicable Windows Update display drivers require elevation, confirmation, prior licence acceptance and a fresh verified restore point. Test only in a controlled environment. No automatic restart.
- Unsigned. Hardware compatibility, live driver installation, real game sessions, Windows installation lifecycle and public release remain unverified.

## Previous handoff (historical)

# Lanes 1.22.0 development handoff

This is an unsigned local preview. Neither installed nor published. The earlier build/dist folder can contain 1.20.0. Build in a separate output folder before testing.

## Use and verify

- Windows x64 with Python 3.14, WebView2 and the packages in build/requirements.txt. The audio_vendor folder contains pycaw, comtypes, Python/WinRT and typing_extensions including license files. The native WinRT binding targets 64-bit Python 3.14.
- In source, run python -B tests/run_checks.py then python -B lanes_app.pyw --selftest report.json with a test Windows profile. Desktop tests use a throwaway Lanes profile. Do not run multiple self-tests together.
- Build with python -m PyInstaller --noconfirm --distpath build/dist --workpath build/obj build/Lanes.spec. The same app binary named Lanes-Setup-1.22.0.exe opens the wizard. The release tool now checks Windows Authenticode and the self-test before any release upload. Never publish without verifying the signature and testing a fresh install, startup, update, rollback and uninstall on clean Windows. The GitHub workflow is local until the source is in the repository.
- Quick controls opens from the header or tray. Test pairing and confirmed removal with a spare device. Verify Wi-Fi changes away from remote sessions, output and input changes with app defaults and calls, energy-saver undo on battery and polling rate readback. Lanes mode changes should restore audio and the previous power plan. Keep other keyboards and mice available before switching Bluetooth off.
- Test the new helper on a signed install. Verify that Windows actually creates a restore point before maker app removal. Do not uninstall OEM apps to test local builds.

## Remaining gaps

- Lenovo WMI instance access was denied on this PC without admin. Only read-only sensor paths are implemented. Charge caps, rapid charging, firmware power/fan controls, GPU MUX and keyboard lighting still need supported hardware interfaces. Energy saver is a Windows setting, independent of charging.
- Logitech polling and DPI do not cover onboard profiles, button maps, macros, EQ or RGB. The older Raw Accel driver readback failed with a newer loaded driver. Recheck after a restart. Other vendors require individual hardware tests.
- Per-app graphics and optional driver installation open Windows settings. No universal driver deployment or automatic route repairs. Do not infer that a failed ping means a connection is down.
- Keep actual microphone checks, radio switching, device removal, hardware changes and third-party launcher sessions opt-in. Multi-vendor, anti-cheat and live game tests, signing, beta distribution and a public download remain outstanding.

The 15 presets include Battery Saver, Meetings, Local AI, Presenting and Photo Editing. Added custom mode creation and removal with tests. Battery Saver temporarily sets the Windows DC threshold on supported laptops. Check actual unplugged behavior and restoration before release.

1.22.1 adds brightness and media controls. Project budget is zero. Keep builds and tests local. Do not buy subscriptions, signing or hosting. The display and player were queried read-only. Live playback and physical brightness writes remain unverified.















