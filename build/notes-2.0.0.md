# Lanes 2.0.0 release candidate

## Getting around

- Press **Ctrl+Shift+K** to open Worksets. Save a sequence of two to eight pages, such as Monitors, Record and Focus. Worksets remember pages only. They never replay commands or turn on modes.
- Choose **Settings → Page layouts → Home extras** for quick actions, live status or three custom pins. Classic Home keeps its existing layout.
- The main window remembers its position and adjusts to changes in display scaling or available screens. Keyboard focus returns to the download control after you check a file.

## Displays and files

- Save a monitor profile for two or more screens and apply it on demand. Lanes skips ambiguous matches. If HDR limits a Picture adjustment, turn HDR off and apply the profile again.
- Paste a publisher’s checksum list into **Check**. Exactly one entry must match the saved filename, including case. For a renamed file, paste the digest alone.
- File lock checks exclude Lanes itself and warn if the selected file changes during the check. Windows can still miss open handles.

## Backups and recovery

- Turn on **Settings → Backup → Daily backup** for verified local copies of settings and session history. The first copy is due after 24 hours. If Lanes was closed, it catches up once on the next launch.
- A full restore verifies a safety copy before changing your database. Find the previous database in **Open backups**.
- If a mode cannot put a Windows setting back, Lanes keeps the pending change for retry on startup or before the next mode. Choose **Check restore** under **Optimized** for guidance.
- Setup rolls back shortcut and registration changes on handled failures and restores the previous app if the final launch check is interrupted. Keyboard focus returns to **Back** after a setup error.

## Windows 11 downloads

Use `Lanes-Setup-2.0.0.exe` for Setup. The update archive is `Lanes-2.0.0-win64.zip`.
