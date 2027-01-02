# Performance and UI

Home refreshes Wi-Fi, Bluetooth, sound, Do Not Disturb and vibrance while their controls are visible. The reads stop when you leave Home, open Quick controls, hide the window or turn off those controls in Look and feel. Returning refreshes the controls immediately or as soon as a recent slider change settles. Visible controls retain their existing refresh intervals. Each hardware poll formats only the counters it needs, sharing the current sample with other callers. The Focus timer waits for Start while idle and keeps its one-second cadence during a block or break.

In **Settings → General**, **Release tray memory sooner** is off by default. Turn it on to release the suspended window after 30 seconds in the tray. With the option off, Lanes starts releasing the window at 9 minutes 55 seconds so Windows has time to free memory by the ten-minute mark. Changes apply the next time the window goes to the tray. If the window cannot be suspended, the usual 9 minutes 55 seconds apply.

Drafts, open dialogs, pending replies and running work retain their existing protections. A suspended window holding a draft or dialog has no repeating release check. Open Lanes from the tray or use its existing hotkey to resume the window or reload it after release. Tray Quit continues to use the existing recovery and reply-draining path. The preference survives restart and stays local when a backup is restored.

## Light and dark mode

Use the sun and moon switch beside Worksets to change Lanes only. It saves the same Light or Dark preference as Settings > Look. Windows and True black remain available in the Look panel. With a daily schedule enabled, the switch temporarily overrides it until the next scheduled change, a schedule edit, or a reload of the window, whichever comes first. The schedule stays enabled.

## Verification

- `python -B tests/run_checks.py performance220` uses a disposable profile with fake tray windows and counters.
- `node tests/performance220.cjs` checks the switch with a fake bridge. `node tests/web_faults_test.cjs` covers the Home polling lifecycle with fake timers.
- For release measurement, sample the app and child processes on Windows with a disposable profile. After Home settles, measure CPU time over three 45-second intervals as a percentage of one core. Start the tray clock when the window hides. The normal timer starts closing the eligible page at 595 seconds. Measure private bytes for the whole process tree at 600 seconds, then record the settled footprint separately. A late successful reading cannot rescue a missed deadline. The limits are below 5% and below 160,000,000 private bytes. Synthetic tests verify the work that is skipped and the release behavior. The process budgets require a Windows runtime measurement with the engine and tray running.
