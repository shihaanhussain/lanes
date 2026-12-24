"""Apps that came with Windows: what each one is for, removing several at once, and putting them back.

Canta (LGPL-3.0, github.com/samolego/Canta) does this for Android phones; this is the same idea for Windows, with
Lanes' own code and its own advice. Removing is for this user only, with Windows' Remove-AppxPackage. Putting back
registers the copy Windows still holds; when there is none, the app's Microsoft Store page opens."""
import os, re, threading, time

import store, storeapps, system_tools

SAFE, CHOICE, KEEP = "safe", "choice", "keep"
APPS = {  # package name: (shown name, what it is and what goes with it, advice). Anything not here isn't listed.
    "Microsoft.BingNews": ("News", "Headlines from Microsoft Start.", SAFE),
    "Microsoft.BingWeather": ("Weather", "The forecast app. Widgets keep their own weather.", SAFE),
    "Microsoft.MicrosoftSolitaireCollection": ("Solitaire", "Card games with adverts.", SAFE),
    "Microsoft.Getstarted": ("Tips", "Shows how to use Windows.", SAFE),
    "Microsoft.GetHelp": ("Get Help", "Microsoft's support chat. Some troubleshooters in Settings open it.", CHOICE),
    "Microsoft.WindowsFeedbackHub": ("Feedback Hub", "Sends feedback to Microsoft.", SAFE),
    "Microsoft.People": ("People", "The old contacts app.", SAFE),
    "Microsoft.MixedReality.Portal": ("Mixed Reality Portal", "For headsets Windows no longer supports.", SAFE),
    "Microsoft.Microsoft3DViewer": ("3D Viewer", "Opens 3D models.", SAFE),
    "Microsoft.MicrosoftOfficeHub": ("Microsoft 365", "A launcher for Office on the web. Installed Office apps stay.", SAFE),
    "Microsoft.SkypeApp": ("Skype", "Microsoft closed Skype in 2025.", SAFE),
    "Microsoft.ZuneVideo": ("Movies & TV", "Plays videos you bought from Microsoft.", CHOICE),
    "Microsoft.WindowsMaps": ("Maps", "Microsoft retired this app.", SAFE),
    "Clipchamp.Clipchamp": ("Clipchamp", "A video editor. Projects kept only on this PC go with it.", CHOICE),
    "MicrosoftCorporationII.MicrosoftFamily": ("Family", "Parental controls for a Microsoft family group.", CHOICE),
    "Microsoft.Todos": ("To Do", "Task lists. They stay in your Microsoft account.", CHOICE),
    "Microsoft.PowerAutomateDesktop": ("Power Automate", "Automates clicks and tasks. Leave it if you built flows.", CHOICE),
    "Microsoft.Windows.DevHome": ("Dev Home", "Microsoft retired this dashboard for developers.", SAFE),
    "MSTeams": ("Teams", "Chat and meetings.", CHOICE),
    "7EE7776C.LinkedInforWindows": ("LinkedIn", "A shortcut to the LinkedIn site.", SAFE),
    "Microsoft.BingSearch": ("Web search in Start", "Adds Bing results to Windows Search.", CHOICE),
    "Microsoft.Copilot": ("Copilot", "Microsoft's AI chat.", CHOICE),
    "Microsoft.OutlookForWindows": ("Outlook (new)", "Mail and calendar. Your mail stays in your account.", CHOICE),
    "Microsoft.windowscommunicationsapps": ("Mail and Calendar", "The old mail app, replaced by Outlook.", CHOICE),
    "Microsoft.YourPhone": ("Phone Link", "Shows your phone's messages, calls and photos.", CHOICE),
    "MicrosoftCorporationII.QuickAssist": ("Quick Assist", "Lets someone you trust help you over the internet.", CHOICE),
    "Microsoft.MicrosoftStickyNotes": ("Sticky Notes", "Notes that aren't synced to an account go with it.", CHOICE),
    "Microsoft.Paint": ("Paint", "Simple drawing and picture editing.", CHOICE),
    "Microsoft.Windows.Photos": ("Photos", "Opens your pictures. Have another viewer first.", CHOICE),
    "Microsoft.WindowsCalculator": ("Calculator", "The keyboard's calculator key opens it.", CHOICE),
    "Microsoft.WindowsNotepad": ("Notepad", "Opens text files. Unsaved tabs go with it.", CHOICE),
    "Microsoft.WindowsCamera": ("Camera", "Takes photos with a webcam.", CHOICE),
    "Microsoft.WindowsSoundRecorder": ("Sound Recorder", "Records the microphone. Recordings stay in Documents.", CHOICE),
    "Microsoft.WindowsAlarms": ("Clock", "Alarms and timers. Alarms you set go with it.", CHOICE),
    "Microsoft.ScreenSketch": ("Snipping Tool", "Screenshots with Win+Shift+S need it.", CHOICE),
    "Microsoft.ZuneMusic": ("Media Player", "Plays music and video. Have another player first.", CHOICE),
    "Microsoft.GamingApp": ("Xbox", "Installs and starts Game Pass and Xbox games.", CHOICE),
    "Microsoft.XboxGamingOverlay": ("Game Bar", "Win+G, recording and game detection. Some games ask for it.", CHOICE),
    "Microsoft.XboxSpeechToTextOverlay": ("Xbox speech to text", "Turns game chat into text.", SAFE),
    "Microsoft.XboxIdentityProvider": ("Xbox sign-in", "Many games, Minecraft included, sign in with it.", KEEP),
    "Microsoft.WindowsStore": ("Microsoft Store", "Installs and updates apps, and puts removed ones back.", KEEP),
    "Microsoft.StorePurchaseApp": ("Store purchases", "Lets apps bought in the Store run.", KEEP),
    "Microsoft.DesktopAppInstaller": ("App Installer", "Opens app packages and holds winget.", KEEP),
    "Microsoft.SecHealthUI": ("Windows Security", "The window for your virus protection.", KEEP),
    "Microsoft.WindowsTerminal": ("Terminal", "Opens the command line.", KEEP),
}
LIST = r"""
$r=@(Get-AppxPackage -PackageTypeFilter Main | Where-Object { -not $_.IsFramework } | ForEach-Object {
 @{name=$_.Name; full=$_.PackageFullName; pfn=$_.PackageFamilyName} })
ConvertTo-Json -InputObject $r -Depth 3 -Compress
"""
BACK = r"""
try{Add-AppxPackage -RegisterByFamilyName -MainPackage $env:LANES_PFN}catch{}
ConvertTo-Json ([bool](Get-AppxPackage | Where-Object { $_.PackageFamilyName -eq $env:LANES_PFN }))
"""
PFN = re.compile(r"[A-Za-z0-9.-]{3,80}_[a-z0-9]{13}")
_LOCK = threading.Lock()  # one change at a time


def _read():
    return {str(r["name"]).lower(): r for r in system_tools.ps(LIST, timeout=60) if r.get("name") and r.get("full") and r.get("pfn")}


def removed():
    """What was removed with Lanes, newest first: [{pfn, name, t}]."""
    return [r for r in store.get("store_removed") or [] if isinstance(r, dict) and PFN.fullmatch(str(r.get("pfn")))]


def note_removed(pfn, name):
    store.put("store_removed", ([{"pfn": pfn, "name": str(name)[:80], "t": time.time()}] +
                                [r for r in removed() if r["pfn"] != pfn])[:100])


def listing():
    """{"apps": [{id, name, what, advice}], "removed": [...]}, or {"error"}."""
    try:
        have = _read()
    except (RuntimeError, OSError, ValueError):
        return {"apps": [], "removed": removed(), "error": "Windows didn't answer. Try again."}
    order = {SAFE: 0, CHOICE: 1, KEEP: 2}
    apps = [{"id": k, "name": n, "what": w, "advice": a} for k, (n, w, a) in APPS.items() if k.lower() in have]
    here = {r["pfn"] for r in have.values()}
    gone = [r for r in removed() if r["pfn"] not in here]  # back from the Store or a Windows update: off the list
    if len(gone) != len(removed()):
        store.put("store_removed", gone)
    return {"apps": sorted(apps, key=lambda a: (order[a["advice"]], a["name"].lower())), "removed": gone}


def remove(ids):
    """Remove these for this user. {"done": [names], "failed": [names]}. Only listed apps that aren't marked to keep."""
    want = [k for k in dict.fromkeys(map(str, ids or [])) if k in APPS and APPS[k][2] != KEEP]
    done, failed = [], []
    with _LOCK:
        try:
            have = _read()
        except (RuntimeError, OSError, ValueError):
            return {"done": [], "failed": [APPS[k][0] for k in want]}
        for k in want:
            r = have.get(k.lower())
            if not r:
                continue
            try:
                system_tools.ps("Remove-AppxPackage -Package $env:LANES_PKG; 'true'", timeout=180,
                                env={**os.environ, "LANES_PKG": r["full"]})
                note_removed(r["pfn"], APPS[k][0])
                done.append(APPS[k][0])
            except (RuntimeError, OSError, ValueError):
                failed.append(APPS[k][0])
    storeapps.forget()
    return {"done": done, "failed": failed}


def restore(pfn):
    """"back" when it's installed again, "store" when its Store page was opened instead, else ""."""
    if not any(r["pfn"] == pfn for r in removed()):
        return ""
    with _LOCK:
        try:
            ok = system_tools.ps(BACK, timeout=180, env={**os.environ, "LANES_PFN": pfn}) is True
        except (RuntimeError, OSError, ValueError):
            ok = False
    if ok:
        store.put("store_removed", [r for r in removed() if r["pfn"] != pfn])
        storeapps.forget()
        return "back"
    try:
        os.startfile(f"ms-windows-store://pdp/?PFN={pfn}")
        return "store"
    except OSError:
        return ""
