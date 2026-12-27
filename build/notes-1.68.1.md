# Lanes 1.68.1

**Fixes only. Nothing new to learn.**

- **Home no longer breaks when it snows.** In 1.68.0 the animation could stop with an error between 20 and 31 December, or with the Snow mood.
- **Hundreds of small faults hunted down:** buttons that got stuck, answers that arrived late on a busy PC, and pages that showed something old.
- **Undo is more exact:** a mix of light apps and dark Windows comes back as it was, and the refresh rate is only put back on the screen it was changed on.
- **Backups keep Undo:** importing one no longer loses the way back for your theme, power mode or refresh rate. Damaged settings are kept in a file instead of vanishing.
- **Safer AI downloads:** an AI app can't use a web address that really leads inside your home network.
- **Names in any language:** hand-edited modes and Windows user names with unusual letters work.
- **Setup and updates:** clearer when something goes wrong, and safer when Lanes is still open.
- **Easier to read:** stronger colours for small text in the light look.
- **Privacy, in writing:** what Lanes connects to and when is now in the [README](https://github.com/shihaanhussain/lanes#privacy).

## New in 1.68

**AI: let Claude, Codex or another AI app use Lanes.**

- Ask it to find a file, check on your PC, start a download or change mode, and it does it through Lanes.
- **You decide:** for each app, choose what it does by itself, what it asks you first, and what it can't do at all. No answer counts as a no.
- It can't delete, uninstall or change Windows, and Lanes doesn't answer it during a game.
- See what each app asked for and what it was sent. What it looks up may go to the company that makes it.

**Proxies: choose what goes through which one.**

- Send most apps, Lanes' downloads and torrents each through their own proxy, or direct. HTTP and SOCKS5.
- Test a proxy to see its speed and the address sites see.
- If a proxy stops working, nothing slips out directly. Closing Lanes puts Windows' own setting back.
- Lanes doesn't come with proxies. A proxy isn't a VPN: whoever runs it can see which sites you open. Most games don't use it.

**Your layout:** both pages come in three layouts. Pick yours in Settings, Page layouts.

Good to know: while downloads use a proxy, Reddit links, looking inside a page and links sent from your phone are turned off, because they'd need a direct connection. Neither page has been tried yet with a real AI app or a paid proxy.

## Also new since 1.63

- **Phone:** send files both ways between your phone and PC over your home network, with no app to install. Change mode, sound and downloads from the phone too. Not yet tried with a real phone.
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

1. Download `Lanes-Setup-1.68.1.exe` and open it.
2. Choose Install on a new PC, or Update if you have Lanes. Repair and Uninstall are there too.

`Lanes-1.68.1-win64.zip` is the same thing as a folder. This download isn't signed yet, so Windows may warn you or Smart App Control may block it. If it does, leave Smart App Control on and use [the Python way](https://github.com/shihaanhussain/lanes#the-python-way).

If you use the admin tweaks, Windows asks once for permission to update their helper.
