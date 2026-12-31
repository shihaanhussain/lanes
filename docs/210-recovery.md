# Recovery Centre

Open **All tools → Recovery Centre**. The centre checks local records when opened and when you select **Refresh**.

- **Interrupted operations** shows the last paused, interrupted or failed copy or folder backup, and an interrupted mode still visible in the engine's recovery records. **Open Copy & backup** lets you review the saved source and destination before choosing what to do.
- **Failed restores** shows unresolved changes recorded at the end of the latest 25 mode sessions. This is session history. Check **Pending changes** for records that Lanes still holds.
- **Pending changes** shows outstanding mode, mouse, audio and display records. Mouse and audio recovery controls are available through their existing pages when relevant. Follow the instructions there before using a restore control.
- **Backups** lists up to 25 local automatic and pre-restore database snapshots. **Open Backup settings** takes you to the existing backup folder, session recovery and full restore controls. **Find a file in a folder backup** opens the existing picker for recovery to a separate destination.

If a record is unreadable or exceeds the 1 MiB limit, the centre warns that results may be incomplete. **Open Backup settings** remains available even when no snapshots are listed.

The centre does not run retries, start backups, test snapshot integrity or change recovery schedules. It reads existing Lanes records, so an issue cleared by startup recovery or handled outside Lanes may be absent. Backups saved elsewhere and failures without a retained record are outside this view.

Run `python -B tests/run_checks.py recovery210` and `node tests/recovery210.cjs` with disposable fixtures.
