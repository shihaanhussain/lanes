# Lanes 1.38.0 · Windows upgrade fix

## Updating over an existing installation

Launch the new Lanes Setup file and choose Update. Setup uses the existing per-user Programs folder. It preserves mode settings, preferences and history and refreshes the Start menu shortcut. The desktop checkbox follows the current shortcut by default. No uninstall is needed.

When the running version supports the new handoff, confirming Update asks Lanes to quit normally. The installer waits for the app and watcher processes to exit. It does not force-terminate them. Choose Open Lanes to restart after installation.

Older versions such as 1.35.0 have no handoff listener. Setup can move their running image aside, install the verified replacement at the same path and let the old session finish. For this first update, select Quit from the old tray icon and open Lanes from Start or the desktop. The X hides the old window. The next launch cleans up retired files when Windows releases them.

Setup retries transient locks, rejects an older version over a newer registered version and serializes replacement by compatible installers. Windows permissions or an exclusive lock can still prevent an update. Keep security protections enabled. This build is unsigned. Update behavior applies when you run a new installer. There is no background download or automatic release feed.

## Verification

97 of 97 packaged checks and all 27 source suites passed. A disposable Windows executable reproduced access denied during direct replacement. Tests covered replacement while the old process stayed alive, a temporary lock, rollback, a persistent lock and the new Windows quit signal. Isolated upgrades from 1.35.0 and 1.37.0 verified executable hashes, shortcut targets, uninstall registration and rollback after a forced registry error. Elevated helper removal and delayed deletion were simulated.

