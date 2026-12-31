# Recovery Centre 2.0

Open **All tools → Recovery Centre 2.0**. The existing interrupted operation, failed restore, pending change and backup sections still link to the relevant Lanes tools.

1. Under **Backups**, choose a local automatic or pre-restore database backup. **Validate backup** checks the SQLite integrity, supported schema version, required Lanes columns and supported preference values. It reads a standalone snapshot of up to 128 MiB from the profile's backups folder. Backups with SQLite journal or WAL sidecars are rejected.
2. Select **Preview settings changes** to compare appearance, conversion quality, maximum long side, metadata removal and the queued-job RAM reserve for modes present in both profiles. Missing appearance and Convert values use their defaults. A missing reserve in a saved mode means zero GB. The preview shows each current and proposed value.
3. Check the confirmation box and select **Restore previous preferences**. Lanes rechecks the backup and the current settings, creates a verified pre-restore backup and verifies the saved preferences before committing. Appearance refreshes after verification. Convert uses the recovered values the next time it loads its options. Mode reserves take effect when Lanes next reads the mode settings.
4. The last verified recovery and its safety backup are shown after restarting Lanes. Use that safety backup as the source for a new preview if you want to recover prior valid preferences.

Every restore requires a fresh confirmation. Previews expire after five minutes and are consumed on the first confirmed attempt. A stale preview, a busy database or a failed safety copy stops the restore. Recovery never retries on its own. A safety copy can remain in the backups folder after a failed verification.

Recovery preserves the current output location and last-used formats, session history, notifications, local consent, mode triggers, commands and pending device recovery records. It never creates a mode from a backup. A malformed supported value in an otherwise readable current record is marked in the preview. If the merged settings would exceed 64 KiB per record, preview stops before making a safety copy. Existing tools still handle session history, pending device recovery and files from folder backups. Validation covers database integrity and these preferences. It does not certify every other setting or a folder backup.

If the device integration is available, Recovery Centre can show labels of connected devices using its read-only snapshot and choice list. Device availability is optional. Recovery does not change device settings or persist a device inventory.

Run `python -B tests/run_checks.py recovery220 recovery210` with synthetic profiles. Run `node tests/recovery220.cjs` and `node tests/recovery210.cjs` for the dialog checks.
