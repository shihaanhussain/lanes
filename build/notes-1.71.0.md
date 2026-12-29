# Lanes 1.71.0

- Home pauses its Road lights after ten seconds and refreshes less often when idle. Closing to the tray suspends the browser and releases it after ten idle minutes. Unfinished edits and active work can keep it open.
- Settings → Backup shows automatic backups and lets you choose how many sessions to keep. The default keeps all history. Lanes backs up the database before an upgrade and before applying a limit that removes existing sessions.
- Setup now detects an open copy even if its launch path mixes forward and backward slashes. It checks the app in its final location. If that startup check fails, Setup rolls back to the previous installation.
- Updates now require a Lanes signature. This release includes the verification key for future updates.
- Mode and default playback EQ now share one settings file. Interrupted admin requests report their status instead of disappearing.

## Install or update

Download **Lanes-Setup-1.71.0.exe** or extract **Lanes-1.71.0-win64.zip** and open **Lanes Setup**. Choose Install or Update. If you use admin tweaks, Windows may ask to refresh the helper.

The ZIP has a detached Lanes update signature. The installer does not have Windows publisher signing, so Windows may warn or block it. Leave Smart App Control enabled.

On one NVIDIA system, the driver reported a different vibrance level from the requested setting while another vibrance utility was running. The cause is still under investigation.
