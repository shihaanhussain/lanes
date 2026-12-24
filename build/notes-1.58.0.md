# Lanes 1.58.0

**See what any installed app really is.**

- **Open a report:** PC, then Installed apps, then Report beside any app.
- **About it:** who made it, whether it's signed or was changed afterwards, its licence (open source, free, paid or closed source), and whether an update is out.
- **On your PC:** the RAM, processor and internet it uses, and what it runs by itself.
- **What can drive it:** its commands, Windows automation, scripts, plug-ins, links and local ports. Useful for scripts and AI apps.
- **From the command line:** `lanes apps` and `lanes app <name>`.

Lanes only looks. The app isn't started, its code isn't read, and anything Lanes can't tell says "not known". Licence and updates come from winget, which asks Microsoft's catalogue about that app. Riot, anti-cheat and driver software are left alone.

Also since 1.55: **the `lanes` command line** (off until you switch it on in Settings) and **tidying your Downloads folder** with Undo.

## How to install or update

1. Download `Lanes-Setup-1.58.0.exe` and open it.
2. Choose Install on a new PC, or Update if you have Lanes. Repair and Uninstall are there too.

`Lanes-1.58.0-win64.zip` is the same thing as a folder. If Smart App Control blocks the .exe, use the source install in the README.

Windows may warn you because this download isn't signed yet. If you use the admin tweaks, Windows asks once for permission to update their helper.
