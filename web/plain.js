/* What a running program or Windows service is, in words anyone can read. Only what is known for sure: an unknown one says so. */
const PLAIN = Object.fromEntries(`
system|Windows core|The heart of Windows. The PC can't run without it.
registry|Windows settings store|Keeps Windows' settings ready to read.
memory compression|Memory saver|Squeezes memory that isn't in use, so more fits.
secure system|Windows security core|Keeps passwords and keys apart from everything else.
smss|Windows start-up|Starts your session when you sign in.
csrss|Windows core helper|Part of the heart of Windows. The PC stops without it.
wininit|Windows start-up|Starts the parts Windows needs first.
winlogon|Sign-in|Handles signing in, locking and signing out.
services|Service manager|Starts and stops Windows' background services.
lsass|Password check|Checks who you are when you sign in.
svchost|Windows service|Runs one or more of Windows' background services.
dwm|Windows display|Draws every window on your screen.
explorer|Desktop and File Explorer|The taskbar, the desktop and your folders.
audiodg|Windows sound|Handles sound effects and mixing.
fontdrvhost|Fonts|Draws the letters you read on screen.
sihost|Desktop helper|Runs the Start menu, taskbar and notifications.
taskhostw|Scheduled jobs|Runs small Windows jobs in the background.
ctfmon|Typing helper|Keyboards, languages, handwriting and emoji.
runtimebroker|Permission helper|Checks what Store apps may use, such as the camera.
applicationframehost|Store app windows|Draws the frame around Store apps.
shellexperiencehost|Taskbar panels|The clock, calendar and other taskbar pop-ups.
startmenuexperiencehost|Start menu|The Start menu itself.
searchhost|Windows search|The search box on the taskbar.
searchindexer|Search index|Notes where your files are, so searches are quick.
textinputhost|Emoji and touch keyboard|The emoji panel and on-screen keyboard.
lockapp|Lock screen|The screen you see before signing in.
widgets|Widgets|News and weather from the taskbar.
widgetservice|Widgets|Keeps the news and weather panel up to date.
phoneexperiencehost|Phone Link|Connects your phone to this PC.
securityhealthservice|Windows Security|Watches over your protection settings.
securityhealthsystray|Windows Security icon|The shield icon near the clock.
msmpeng|Microsoft Defender|Protects the PC from viruses.
nissrv|Microsoft Defender network check|Looks for attacks coming over the network.
smartscreen|SmartScreen|Checks new files and sites before they open.
spoolsv|Printing|Sends pages to your printer.
wudfhost|Device helper|Lets some devices talk to Windows.
wmiprvse|PC information|Answers programs that ask about this PC.
dllhost|Windows helper|Runs small pieces of Windows for other programs.
conhost|Command window helper|Shows the window for command-line programs.
tiworker|Windows Update installer|Installs Windows updates.
trustedinstaller|Windows Update installer|Installs and repairs parts of Windows.
taskmgr|Task Manager|Windows' own list of what is running.
systemsettings|Settings|The Windows Settings app.
cmd|Command Prompt|A window for typed commands.
powershell|PowerShell|A window for typed commands and scripts.
pwsh|PowerShell|A window for typed commands and scripts.
windowsterminal|Terminal|A window for typed commands.
nvcontainer|NVIDIA helper|Runs NVIDIA's app features and updates.
nvdisplay.container|NVIDIA display driver|Runs your graphics card's settings.
nvidia overlay|NVIDIA overlay|Recording and screen tools during games.
atieclxx|AMD display driver|Runs your graphics card's settings.
igfxem|Intel display helper|Runs Intel graphics settings.
rtkauduservice64|Realtek sound|Runs your sound chip's features.
lghub|Logitech G HUB|Settings for Logitech mice, keyboards and headsets.
lghub_agent|Logitech G HUB helper|Applies your Logitech settings in the background.
chrome|Google Chrome|Web browser. Each tab can be its own process.
msedge|Microsoft Edge|Web browser. Each tab can be its own process.
msedgewebview2|Web view|Shows web pages inside other apps. Closing it can break the app using it.
firefox|Firefox|Web browser.
brave|Brave|Web browser.
opera|Opera|Web browser.
discord|Discord|Voice and text chat.
slack|Slack|Work chat.
ms-teams|Microsoft Teams|Work chat and meetings.
zoom|Zoom|Video meetings.
whatsapp|WhatsApp|Messages and calls.
telegram|Telegram|Messages.
spotify|Spotify|Plays music.
vlc|VLC|Plays videos and music.
steam|Steam|Game store and library.
steamwebhelper|Steam pages|Shows Steam's store and friends list.
epicgameslauncher|Epic Games|Game store and library.
battle.net|Battle.net|Blizzard's game launcher.
eadesktop|EA app|EA's game launcher.
onedrive|OneDrive|Copies your files to Microsoft's cloud.
dropbox|Dropbox|Copies your files to Dropbox.
googledrivefs|Google Drive|Copies your files to Google Drive.
qbittorrent|qBittorrent|Downloads and shares torrents.
obs64|OBS Studio|Records or streams your screen.
photoshop|Adobe Photoshop|Photo editor. Save your work before closing it.
illustrator|Adobe Illustrator|Drawing app. Save your work before closing it.
afterfx|Adobe After Effects|Motion graphics. Save your work before closing it.
adobe premiere pro|Adobe Premiere Pro|Video editor. Save your work before closing it.
creative cloud|Adobe Creative Cloud|Installs and updates Adobe apps.
resolve|DaVinci Resolve|Video editor. Save your work before closing it.
blender|Blender|3D app. Save your work before closing it.
figma|Figma|Design app.
code|Visual Studio Code|Code editor.
cursor|Cursor|Code editor.
claude|Claude|Anthropic's AI assistant.
chatgpt|ChatGPT|OpenAI's AI assistant.
notion|Notion|Notes and documents.
winword|Microsoft Word|Documents. Save your work before closing it.
excel|Microsoft Excel|Spreadsheets. Save your work before closing it.
powerpnt|Microsoft PowerPoint|Slides. Save your work before closing it.
outlook|Outlook|Email and calendar.
notepad|Notepad|Plain text notes.
docker desktop|Docker Desktop|Runs small virtual computers for developers.
vmmem|Virtual machine memory|Memory used by Linux or other virtual machines.
vmmemwsl|Linux on Windows|Memory used by Linux inside Windows.
python|Python program|Runs a script. Check what started it before closing it.
pythonw|Python program|Runs a script with no window. Check what started it before closing it.
node|Node program|Runs a script. Check what started it before closing it.
java|Java program|Runs an app written in Java.
`.trim().split("\n").map(l => { const [k, n, w] = l.split("|"); return [k, { name: n, what: w }]; }));
const PLAIN_SVC = Object.fromEntries(`
audiosrv|Plays sound. Without it you hear nothing.
audioendpointbuilder|Finds your speakers, headphones and microphones.
bits|Downloads updates using spare internet speed.
bthserv|Finds and connects Bluetooth devices.
dhcp|Gets this PC an address on your network.
dnscache|Remembers where websites are, so they open quicker.
eventlog|Keeps Windows' diary of what happened.
mpssvc|The firewall. Blocks unwanted connections.
windefend|Microsoft Defender. Protects against viruses.
wuauserv|Finds and installs Windows updates.
spooler|Sends pages to your printer.
wsearch|Notes where files are, so searches are quick.
sysmain|Loads apps you use often ahead of time.
themes|Windows' colours and look.
wlansvc|Finds and joins Wi-Fi networks.
w32time|Keeps the clock right.
schedule|Runs jobs at set times.
plugplay|Notices when you plug something in.
power|Runs your power plan.
profsvc|Loads your user account.
rpcss|Lets parts of Windows talk to each other. The PC can't run without it.
lanmanworkstation|Opens shared folders on other PCs.
lanmanserver|Shares this PC's folders and printers.
diagtrack|Sends usage information to Microsoft.
fax|Sends and receives faxes.
mapsbroker|Keeps downloaded maps up to date.
remoteregistry|Lets other PCs change this PC's settings store.
termservice|Lets you use this PC from another one.
tabletinputservice|Touch keyboard and handwriting.
stisvc|Scanners and cameras.
xblauthmanager|Signs you in to Xbox.
xblgamesave|Saves Xbox games online.
xboxnetapisvc|Xbox online play.
`.trim().split("\n").map(l => l.split("|")));
const plainKey = n => String(n || "").split(/[\\/]/).pop().replace(/\.exe$/i, "").trim().toLowerCase();
function plain(name, r = {}) {  // {name, what, known}
  const p = PLAIN[plainKey(name)];
  if (p) return { ...p, known: true };
  const own = String(r.label || name || "").replace(/\.exe$/i, "");
  return { name: own, known: false, what: r.why === "windows" ? "Part of Windows."
    : r.why === "protected" ? "A driver, security or service program. Leave it running."
    : r.why === "lanes" ? "Lanes itself." : r.window || r.kind === "window" ? "An app with a window open."
    : "Runs in the background. Lanes doesn't know this one, so look it up before closing it." };
}
