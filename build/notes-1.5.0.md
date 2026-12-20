New Clean tab: frees disk space the way CCleaner, BleachBit and Windows' own Disk Cleanup do, while leaving out the risky parts.

- One scan shows what each place holds and the free space on each drive. Tick what to clear, then press Clean; Lanes asks once before deleting anything.
- Windows: temporary files, Windows' own temp folder, crash dumps and error reports (including the large memory dump a blue screen leaves), thumbnail cache, Recycle Bin.
- Windows updates: Delivery Optimization files, downloaded updates, the previous Windows installation (Windows.old) and upgrade leftovers through Windows' own Disk Cleanup, and old component versions through DISM.
- Browsers: the caches of Chrome, Edge, Brave, Vivaldi, Opera, Opera GX and Firefox. Cookies, history, passwords and open tabs stay.
- Games and apps: graphics shader caches, Steam and Epic web caches, Discord and Spotify caches, and the pip, npm, yarn, uv and NuGet package caches.
- Safe by design: files changed in the last day stay in temp folders, files in use are skipped, links and junctions are never followed, an app's cache waits until that app is closed, and Riot and Vanguard files are never touched.
- Left out on purpose, with the reasons on the page: registry cleaning, Prefetch, cookies and history, the Downloads folder and restore points.
- Places that need admin use the existing admin tweaks task.

Also fixed: if another program held the page's local port, the window could show that program's page. Lanes now picks a free port. The admin log now stays small.
