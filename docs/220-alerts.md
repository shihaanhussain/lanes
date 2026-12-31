# Notification Centre

Open **All tools → Notification Centre** and choose **Check now**. Each check reads Lanes' cached drive summary, interrupted operations, pending recovery and failed restores from the last 25 mode sessions. It also takes the same short CPU, memory and disk readings used by Lanes Health and checks for startup-app recommendations. The cached drive summary is available after the existing drive health check has run. Each notification can open its existing Lanes tool for review.

The Centre starts idle and checks only on request. It adds no background poller or tray notifications, changes no device or Windows settings, and runs no recovery actions. The existing consent for drive tray alerts still applies to those alerts.

Mark items read or dismiss them locally. **Show dismissed** reveals dismissed items still in the evidence, and **Restore to list** makes an item unread. These choices survive restarting Lanes and restoring a backup. Choices from the backup do not replace this PC's choices. A new interrupted copy, interrupted mode or distinct failed restore appears unread even after you dismissed an earlier incident. For other conditions, choices apply across checks even if the condition clears and later reappears. The most recent 256 choices are kept.

Device events are optional. If present, `device_events220.snapshot()` returns a set of current event IDs and `device_events220.choices()` returns display choices with `id` and `label`. The Centre shows only events whose IDs match a choice, and uses the display label in the notification. The `device_choices220()` bridge returns validated choices, or an empty list if the provider is missing or unavailable. If the provider supplies conflicting labels for one ID, the Centre excludes that ID and reports incomplete device evidence when it matches a current event.

The UI entry point is `window.Lanes220_alerts.open()`. Run the synthetic profile checks with `python -B tests/run_checks.py alerts220` and the panel checks with `node --test tests/alerts220.cjs`.
