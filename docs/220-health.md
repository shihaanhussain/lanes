# Intelligent Health

Open **All tools → Lanes Health → Check now** while the PC feels slow. Review the evidence before following a recommendation. The buttons open existing Lanes tools where you can decide what to do.

| Evidence | Review threshold | Next step |
| --- | --- | --- |
| Average CPU use over 0.8 seconds | 80% or higher | Review busy apps. Save your work before closing an app you recognize and can reopen. |
| Memory in use and memory available | 85% or higher | Review open apps and save your work before closing any. |
| Used and free space on writable fixed drives | 90% or higher for your Windows quota | Review the indicated drive in Disk space. Back up important files before changing them. |
| Enabled startup entries you can review | Sign-in context | If sign-in is slow, review familiar optional entries in Startup apps. You can re-enable an entry there. |

High readings show the review threshold alongside the measurement. A short check can miss intermittent problems. Disk space readings measure capacity. An unavailable reading means the check could not assess that resource.

**Repeat every 30 seconds while this panel is visible** starts off unchecked. Turn it on to take another sample 30 seconds after the previous check finishes. Uncheck it to stop future checks. Closing the panel, following a recommendation, or hiding the web view when it reports a visibility change clears consent. An already-started read may finish. The panel keeps only the current report in memory. Backups, restores, and restarts cannot enable repeat checks. The check makes no automatic setting changes and leaves no recovery state to undo.

When the optional Device Centre provider is present, each manual check refreshes its available choices, even when resource sampling is busy. Matching names include a device identifier. A selected device stays in the list if disconnected so you can check it again. Choose a device to include its presence in subsequent checks. A missing device is a prompt to check its power or connection. Device presence alone cannot establish the cause of a slowdown. The device selection belongs to the open panel.

The panel entry point is `window.Lanes220_health.open()`. Its Python bridge uses `health220_snapshot(device_id="")` and `device_choices220()`. The optional `device_events220` module supplies `choices()` and `snapshot()`. Unavailable device context leaves resource checks usable. No service or installation is required.

Run `python -B tests/run_checks.py health220` and `node --test tests/health220.cjs` for synthetic checks.
