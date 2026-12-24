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
APPS.update({  # apps PC makers and Microsoft's suggestions add
    "king.com.CandyCrushSaga": ("Candy Crush Saga", "A game with adverts.", SAFE),
    "king.com.CandyCrushSodaSaga": ("Candy Crush Soda Saga", "A game with adverts.", SAFE),
    "5A894077.McAfeeSecurity": ("McAfee", "Opens McAfee, or advertises it.", SAFE),
    "C27EB4BA.DropboxOEM": ("Dropbox offer", "An advert for Dropbox. The real Dropbox is separate.", SAFE),
    "SpotifyAB.SpotifyMusic": ("Spotify", "Music. Your playlists stay in your account.", CHOICE),
    "BytedancePte.Ltd.TikTok": ("TikTok", "Short videos.", CHOICE),
    "Facebook.InstagramBeta": ("Instagram", "Photos and videos.", CHOICE),
    "Disney.37853FC22B2CE": ("Disney+", "Films and series.", CHOICE),
    "AmazonVideo.PrimeVideo": ("Prime Video", "Films and series.", CHOICE),
    "4DF9E0F8.Netflix": ("Netflix", "Films and series.", CHOICE),
})
PROGRAMS = [(re.compile(p, re.I), w, a) for p, w, a in (  # ordinary programs that often come with a new PC
    (r"^(webadvisor by )?mcafee|^norton\b|^symantec\b", "Often a trial. Keep it if you pay for it. Without it, Windows Security protects the PC.", CHOICE),
    (r"^wildtangent|^wild ?tangent games", "Trial games and adverts.", SAFE),
    (r"^booking\.com", "A shortcut to a travel site.", SAFE),
    (r"^dropbox.*(promotion|offer)", "An advert for Dropbox.", SAFE),
    (r"^expressvpn", "Often a trial. Keep it if you use it.", CHOICE),
    (r"^hp (documentation|jumpstarts?|connection optimizer|audio switch)", "An HP extra. Windows works without it.", SAFE),
    (r"^hp (wolf security|sure )", "HP's extra protection. Windows has its own.", CHOICE),
    (r"^dell (digital delivery|customer connect|mobile connect)", "A Dell extra. Digital Delivery installs software you bought with the PC.", CHOICE),
    (r"^acer jumpstart|^acer collection", "Adverts and offers from Acer.", SAFE),
    (r"^lenovo (welcome|now)\b", "Offers and first steps from Lenovo.", SAFE))]
LIST = r"""
$r=@(Get-AppxPackage -PackageTypeFilter Main | Where-Object { -not $_.IsFramework } | ForEach-Object {
 @{name=$_.Name; full=$_.PackageFullName; pfn=$_.PackageFamilyName} })
ConvertTo-Json -InputObject $r -Depth 3 -Compress
"""
BACK = r"""
try{Add-AppxPackage -RegisterByFamilyName -MainPackage $env:LANES_PFN}catch{}
ConvertTo-Json ([bool](Get-AppxPackage | Where-Object { $_.PackageFamilyName -eq $env:LANES_PFN }))
"""
ALL = r"""
$n=$env:LANES_NAME
Get-AppxProvisionedPackage -Online | Where-Object { $_.DisplayName -eq $n } | ForEach-Object { Remove-AppxProvisionedPackage -Online -PackageName $_.PackageName -AllUsers | Out-Null }
foreach($t in 'Bundle','Main'){ Get-AppxPackage -AllUsers -Name $n -PackageTypeFilter $t | ForEach-Object { try{ Remove-AppxPackage -Package $_.PackageFullName -AllUsers }catch{} } }
$left=@(Get-AppxPackage -AllUsers -Name $n | Where-Object { @($_.PackageUserInformation | Where-Object { "$($_.InstallState)" -like 'Installed*' }).Count })
ConvertTo-Json (-not $left.Count -and -not @(Get-AppxProvisionedPackage -Online | Where-Object { $_.DisplayName -eq $n }).Count)
"""  # needs admin: gone for everyone, and not given to new accounts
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


def programs():
    """Ordinary programs on this PC that often come with a new one: [{id, name, what, advice}]."""
    import installed
    out = []
    for a in installed.listing()["apps"]:
        if a.get("store") or a.get("riot") or not a.get("can_uninstall"):
            continue
        hit = next(((w, s) for p, w, s in PROGRAMS if p.search(a["name"])), None)
        if hit:
            out.append({"id": a["id"], "name": a["name"], "what": hit[0], "advice": hit[1]})
    return sorted(out, key=lambda a: (a["advice"] != SAFE, a["name"].lower()))


def wanted(ids):
    return [k for k in dict.fromkeys(map(str, ids or [])) if k in APPS and APPS[k][2] != KEEP]


def remove_all_here(ids):
    """In Lanes' elevated helper: remove these for everyone. The names are checked here again."""
    done = []
    for k in wanted(ids):
        try:
            if system_tools.ps(ALL, timeout=240, env={**os.environ, "LANES_NAME": k}) is True:
                done.append(k)
        except (RuntimeError, OSError, ValueError):
            pass
    return done


def remove_all(ids):
    """Remove these for everyone on this PC, through the helper. The same answer as remove(), or {"error"}."""
    import tweaks
    want = wanted(ids)
    with _LOCK:
        try:
            have = _read()
        except (RuntimeError, OSError, ValueError):
            have = {}
        done = []
        for k in want:  # one request each: the helper drops a request that has waited too long
            r = tweaks.admin("store_remove", wait=260, ids=[k])
            if r is None and not done:
                return {"done": [], "failed": [], "error": "Lanes' admin helper didn't answer. Check Admin tweaks in Settings."}
            if r and k in (r.get("done") or []):
                done.append(k)
                if k.lower() in have:
                    note_removed(have[k.lower()]["pfn"], APPS[k][0])
    storeapps.forget()
    return {"done": [APPS[k][0] for k in done], "failed": [APPS[k][0] for k in want if k not in done]}


def remove(ids):
    """Remove these for this user. {"done": [names], "failed": [names]}. Only listed apps that aren't marked to keep."""
    want = wanted(ids)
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
