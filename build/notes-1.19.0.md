Lanes 1.19.0: the PC tab.

**Temperatures**
- A reading every minute while Lanes runs, kept for 7 days: GPU temperature and load, CPU load, and when Windows held the CPU back because of heat or power. A board sensor is shown too where the PC has one.
- Graph for the last hour, 24 hours or 7 days, with the peak, the minutes at 83 °C or more, and the minutes the CPU was held back.
- CPU core temperature needs a kernel driver, which Lanes never installs.

**Network use by app**
- How much each program downloaded and uploaded today, in 7 days or in 30 days, from Windows' own data-usage records. Every network adapter is counted.

**Windows events**
- Windows' errors and warnings in plain words: unexpected shutdowns, blue screens, graphics driver resets, crashing programs, drive problems and failed updates. Each one is grouped, counted and marked Serious, Worth a look or Harmless, with what to do. Harmless notes are hidden unless you ask. Event Viewer is one click away.

**Installed apps**
- Every installed app with its size, publisher, version and install date. Search it and sort it by size, name or newest. Where an app didn't tell Windows its size, Lanes measures its folder.
- Uninstall runs the app's own uninstaller after you say yes. Open folder shows where it lives.

**Duplicate files**
- Pick a drive or folder and Lanes finds files with exactly the same content, compared byte for byte. Recycle moves one copy to the Recycle Bin, where you can put it back. The last copy always stays, and Lanes checks the copies still match first.
- It skips Windows' own folders, links, and OneDrive files that aren't on this PC, so nothing gets downloaded.

**Safety:** Riot Vanguard and other anti-cheat never appear anywhere in the PC tab. Riot Client and VALORANT appear in Installed apps by name only, with nothing to press. Lanes never reads their folders, not even for a size.

This release also contains everything from 1.18.0 (Raw Accel built in, easier vibrance) and earlier.
