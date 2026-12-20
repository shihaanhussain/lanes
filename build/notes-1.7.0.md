Lanes 1.7.0: a safety release. A full check of Lanes found 62 things to fix; this version fixes them.

**Riot, Vanguard and Valorant**
- Protected by the folder they run from, not only by name: helper programs inside those folders (vgm.exe, log-uploader.exe, Valorant's own crash reporter) are never listed, paused, calmed or ended. Lanes reads the folder from Windows' own table and never opens those programs.
- Valorant, Riot Client and Claude can be closed from Free CPU & GPU the same way their own X button closes them. Lanes never ends them itself. Vanguard is never listed.

**Your files and settings**
- Cleanup: files you unzipped or copied recently are no longer taken for old ones; temp folders a running program still uses are skipped; Spotify's offline songs and Steam and Epic sign-ins stay; anything with a Riot, Vanguard or Valorant folder inside is left alone.
- Settings and history now live in one place (your user folder, `.lanes`), so installing, updating or uninstalling can't lose them. Restore checks a backup before using it.

**Security**
- The admin helper now runs from a protected folder that only administrators can change. After updating, open Settings > Admin tweaks and click Update once (Windows asks for permission).
- Updates are only ever downloaded from Lanes' own GitHub releases, and always checked against their published checksum. A failed update puts the old version back.

**Putting things back**
- Every change a mode makes is written down before it is made, so a crash, a forced quit or a Windows shutdown still puts everything back: paused apps, priorities, power plan, Do Not Disturb, mouse curve and vibrance.
- Apps you paused or eased by hand are resumed if Lanes is closed or crashes.
- If you change the power plan or Do Not Disturb yourself during a mode, Lanes leaves your choice alone.
- "Everything restored" is only shown when it is true; otherwise Lanes names what to check.

**Never the wrong program**
- OneDrive, Dropbox and Google Drive are no longer paused during Gaming (a paused sync app can freeze File Explorer). Their uploads are capped instead.
- "Busy now" follows the same safety rules as "All apps": no Pause or Close for Windows, driver, security, VPN or backup programs. Close asks the app first, so it can ask you to save.
- The game or app you were just in is never treated as a background app when you click a button in Lanes.
- Two different scripts with the same file name are separate rows; closing one never closes the other.

**Other PCs**
- Keyboards with AltGr: a hotkey that would swallow a letter is switched off, and Lanes says so.
- The window fits small and scaled screens; a missing WebView2 or a failed start now shows a message.
- Standard (non-administrator) Windows accounts are told that admin tweaks need an administrator.
- Works the same on non-English Windows; PCs with 8 GB of RAM keep less in reserve.
- Uninstall removes everything, including the program file itself.

**Honest results**
- Cleanup: one place failing no longer stops the rest, Windows Update is always switched back on, and a scan that ran out of time shows "not measured" instead of 0 MB.
- "Check now" says when it couldn't reach GitHub. Update progress is shown.
- Windows Update stays paused for the whole mode, not only at its start.
