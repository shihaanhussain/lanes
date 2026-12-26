# Lanes 1.67.0

**New: Phone. Send files between your phone and PC, both ways, with no app to install.**

- **Both ways:** pick files on the PC and save them on the phone, or send photos and videos from the phone to the PC. They go straight across your home network, with no upload.
- **From the phone:** see how the PC is doing, change mode, play, pause and set the volume, and add or pause downloads.
- **You decide:** it's off until you turn it on. Each phone scans a code that works once, then needs your yes on the PC. Choose what each phone may do, or remove it.
- **Your files stay yours:** a phone can't look through your folders. Files it sends ask first, unless you allow that phone, and never replace one that's already there.

Three things to know the first time:

- Windows must call your home network Private. The page tells you if it doesn't, and opens the right settings.
- The phone's browser warns you once, because the page comes from your own PC and not a website. Choose Advanced or Show details, then carry on.
- Windows Firewall may ask about "Python": that's Lanes. Allow it on private networks only.

Phone was tested with a phone-sized browser on one PC, not yet with a real phone.

## Also new since 1.63

- **Torrents:** magnet links and torrent files, on the engine qBittorrent uses. Choose the files first, set limits, and stop sharing once you've given back as much as you got. Other people in a torrent can see your internet address. Not yet tried with a public torrent, and Smart App Control may block the engine.
- **Apps:** update, install and uninstall your programs in one place, through winget. See each app's maker first, skip a version, or save your list for a new PC.
- **Undo you can trust:** picking the same power mode, theme or refresh rate twice no longer loses the way back. If one setting can't be put back, Lanes still restores the others and tries that one again.
- **Nothing written over:** screenshots, recordings and backups no longer replace a file that's already there.
- **Long documents:** search and PDF conversion no longer drop the end of very long files.
- **The right results:** quickly switching drives, folders or time ranges no longer shows an older answer. Double-clicking doesn't start the same job twice.
- **Quieter when hidden:** more of the window's work stops while you can't see it.
- **Easier to use without a mouse:** more switches and buttons have names for screen readers, and Home follows the Windows setting for less motion.
- **Less work in the background:** Lanes' once-a-second refresh takes a tenth of the time it did, and it hardly runs while the window is hidden.
- **A calmer window:** with no mood on, Home draws only when something changes.
- **The dock fills the width:** as many tools as your window has room for. Your own choice of tools stays.
- **Beside the clock:** what's playing with its buttons, internet speed and free disk space. Turn it off in Look and feel.
- **Files:** folders side by side, with tabs, colour tags, a preview and search. Copy, move, rename and recycle, with undo for moves and names. Nothing is ever written over. File Explorer stays as it is.
- **Convert:** drop files in and pick what they should become. Video to other video or just its sound, sound to sound, pictures to pictures (HEIC too), Word, Excel and PowerPoint to PDF, PDF to Word, text or pictures. Many at once, no upload, and your originals stay.
- **More for files:** rename many at once, zip and unzip, join PDFs and pictures into one, take pages out of a PDF, and check what a file really is.
- **Smaller and more private pictures:** set the longest side, or remove hidden details such as where a photo was taken.
- **Search** now reads scanned PDFs and old Word, Excel and PowerPoint files. **Home** shows one line when something needs you.

Sound and video need ffmpeg. Word, Excel and PowerPoint files need Microsoft Office or LibreOffice, which is free. Lanes offers to get ffmpeg and LibreOffice. A PDF turned into Word keeps its words, sizes and pictures, but tables and columns become plain paragraphs. LibreOffice hasn't been tried on a real PC yet.

## How to install or update

1. Download `Lanes-Setup-1.67.0.exe` and open it.
2. Choose Install on a new PC, or Update if you have Lanes. Repair and Uninstall are there too.

`Lanes-1.67.0-win64.zip` is the same thing as a folder. This download isn't signed yet, so Windows may warn you or Smart App Control may block it. If it does, leave Smart App Control on and use [the Python way](https://github.com/shihaanhussain/lanes#the-python-way).

If you use the admin tweaks, Windows asks once for permission to update their helper.
