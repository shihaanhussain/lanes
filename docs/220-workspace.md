# Workspace Plus

Open **All tools → Workspace Plus**. Create or edit a workspace and use the
native pickers to select up to eight local Windows executables and eight local
folders. Workspaces accept ordinary paths on fixed or removable local drives.
Lanes verifies executable contents in small blocks, including large apps.
Paths with links, junctions, Shell namespace extensions, shortcuts and
network locations are refused. Each app starts with an empty argument list.
Windows Explorer receives a folder identifier so commas and equals signs
in folder names remain part of the path.

Choose a saved **Window layout** or **Activity mode** if you want those options
available for the workspace. Existing workspaces appear in the same panel.
Select **Restore workspace** to review the selected files. Layout and mode
checkboxes start clear every time. Select **Continue**, then review the native
Windows confirmation. Its default is **No**. Saving, opening the panel, starting
Lanes and restoring a database backup never launch workspace apps or folders.

When device discovery is available, **Preferred devices** lets you select up to
16 supported devices. Lanes checks for them before it restores the workspace.
Connect missing devices or update the saved preferences to proceed. The optional
device provider supplies `device_events220.choices()` and
`device_events220.snapshot()`. Device Centre supplies the `device_choices220()` bridge.
Preferences use the provider's IDs as a connection requirement. Device and
Windows settings are managed separately. Existing activity modes retain their
usual effects when explicitly activated.

Workspace choices and local picks persist across Lanes restarts. Backup restore
recovers the definitions and clears native pick approval, even when restoring a
backup from this PC. Edit the restored workspace and pick the apps and folders
again. Lanes also checks their identities before opening anything. If an app or
folder has been replaced, pick it again. If a launch fails after verification,
the result reports apps started and folders confirmed in Explorer. Lanes
waits up to five seconds per folder for confirmation. A slow Explorer window
may appear later without being counted.

Create or capture positions in **Window layouts** before selecting a layout for
a workspace. Lanes gives newly opened windows four seconds to appear. Use
**Apply layout again** to retry without opening apps or folders or checking
device preferences. Editing a layout during confirmation invalidates approval.
**Undo last move** in Window layouts uses the existing local recovery journal,
which survives a Lanes restart or database restore. When a mode already owns
an automatic layout, select the mode by itself to use that layout.
