# Lanes Health

Open **All tools → Lanes Health → Check now** while the PC feels slow. The check runs once on demand, reads local diagnostics, and keeps the result in the open panel. Use **Check again** to take another sample.

| Reading | When to review | What you can do |
| --- | --- | --- |
| Processor | At least 80% average use across 0.8 seconds | Review Busy now. Save your work before closing an app you can reopen. |
| Memory | At least 85% in use | Review All apps and close apps you can reopen after saving. |
| Writable fixed drive space | At least 90% of your space used | Review large files in Disk space. Back up important files before making changes. |
| Startup apps | Enabled entries you can review, excluding protected entries | For slow sign-in, turn off a known optional entry in Startup apps. Turn it back on there if needed. |

These thresholds flag possible contributors. Short samples can miss intermittent problems. Startup counts describe sign-in context. Disk readings measure capacity, and do not measure drive health or disk activity. Capacity reflects your Windows quota if one applies. Read-only volumes and drives that change during a check appear as unavailable. If the disk check takes longer than two seconds, the other readings still appear. Disk readings remain unavailable until the pending scan finishes and you check again. The panel only navigates to recommendations and makes no changes.

The standalone UI entry is `window.Lanes210_health.open()`. It calls the desktop bridge method `health210_snapshot()` only after **Check now**. Run the isolated checks with `python -B tests/run_checks.py health210` and `node --test tests/health210.cjs`.
