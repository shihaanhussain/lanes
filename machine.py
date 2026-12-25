"""What this PC is, which maker apps it runs, and which of them Lanes already replaces.

identify()     maker, model, CPU, graphics, laptop or desktop, BIOS (registry and GetSystemPowerStatus, instant)
peripherals()  mice, keyboards, headsets and controllers plugged in, from Windows' own HID list (no driver, no G HUB)
gather()       the facts about maker apps: running programs, services, startup entries, Uninstall entries
assess()       one row per maker app found: how much it uses, what Lanes covers of it, and a verdict

The verdict is never "remove it" unless Lanes' own version of everything that app does here is switched on and
working on this PC (the ready flags the caller passes). Anti-cheat, Riot, Windows and graphics, audio or network
drivers are not in the catalogue at all, so nothing here can ever suggest removing them.

assess() takes its facts as plain data, so the tests run it on made-up PCs; gather() only reads.
"""
import ctypes, os, re, winreg
from ctypes import wintypes as W

BIOS = r"HARDWARE\DESCRIPTION\System\BIOS"
CPU = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"

MAKERS = (  # (pattern in SystemManufacturer, the name people know)
    (r"lenovo", "Lenovo"), (r"asus", "ASUS"), (r"micro-star|\bmsi\b", "MSI"), (r"alienware", "Alienware"),
    (r"dell", "Dell"), (r"\bhp\b|hewlett", "HP"), (r"acer", "Acer"), (r"razer", "Razer"), (r"gigabyte|aorus", "Gigabyte"),
    (r"samsung", "Samsung"), (r"microsoft", "Microsoft"), (r"framework", "Framework"), (r"\blg\b", "LG"),
    (r"huawei", "Huawei"), (r"xiaomi", "Xiaomi"), (r"medion", "Medion"), (r"clevo", "Clevo"), (r"tongfang", "Tongfang"),
    (r"asrock", "ASRock"), (r"system76", "System76"))
# Placeholder text some makers leave in the firmware: never shown as a model
FILLER = re.compile(r"^(to be filled.*|default string|system product name|system version|not applicable|none|o\.e\.m\.|"
                    r"oem|x\.x|0+|\s*)$", re.I)

# USB maker ids of add-on devices people install maker apps for. Built-in parts (laptop keyboards, touchpads) are
# recognised by BUILT_IN and never listed as add-ons.
USB_MAKERS = {0x046D: "Logitech", 0x1532: "Razer", 0x1038: "SteelSeries", 0x1B1C: "Corsair", 0x31E3: "Wooting",
              0x0951: "HyperX", 0x03F0: "HP", 0x1E7D: "ROCCAT", 0x10F5: "Turtle Beach", 0x0B05: "ASUS",
              0x2516: "Cooler Master", 0x0DB0: "MSI", 0x3434: "Keychron", 0x258A: "Glorious", 0x054C: "Sony",
              0x045E: "Microsoft", 0x057E: "Nintendo", 0x0738: "Mad Catz", 0x046A: "Cherry", 0x1050: "Yubico"}
BUILT_IN = {0x048D, 0x06CB, 0x04F3, 0x17EF, 0x8087, 0x27C6, 0x0BDA, 0x2808, 0x093A, 0x1A86, 0x04CA, 0x13D3}
HEADSET = re.compile(r"headset|arctis|\bcloud\b|kraken|barracuda|blackshark|virtuoso|nova|\bpro x 2\b|astro|stealth", re.I)

# ---------------------------------------------------------------------------------------------------------------
# What Lanes does that maker apps also do. The caller says which are switched on and working here (ready flags);
# "where" is the Lanes tab and card that does it.
FEATURES = {
    "polling": ("Mouse polling rate", "mouse", "#poll-box"),
    "mouse_dpi": ("Mouse DPI", "mouse", "#dpi-card"),
    "mouse_curve": ("Mouse curve (Lanes Mouse)", "mouse", None),
    "vibrance": ("Vibrance", "vibrance", None),
    "fps": ("Frame rate measuring", "smooth", None),
    "temps": ("Temperatures", "pc", "#tp-card"),
    "driver_check": ("Graphics driver check", "settings", "#dr-check"),
    "clean": ("Cleaning", "clean", None),
    "startup": ("Startup apps", "settings", "#su"),
    "uninstall": ("Uninstalling apps", "pc", "#ia-card"),
    "net_limit": ("Network limits during games", "settings", "#n-mbps"),
    "battery_report": ("Battery health", "clean", "#bat-card"),
    "priority": ("App priority", "overview", None),
    "monitors": ("Monitor brightness and colour", "monitors", None),
}

# Roles: "replace" is a maker app Lanes means to take over; "optional" does something Lanes doesn't aim to do, so
# it stays unless the user doesn't use it; "needed" must stay (shown so people know not to remove it).
_APPS = [
    # --- mice, keyboards, headsets (phase 3)
    dict(id="lghub", name="Logitech G HUB", maker="Logitech", kind="Mouse and headset",
         procs=("lghub.exe", "lghub_agent.exe", "lghub_system_tray.exe", "lghub_updater.exe"),
         services=("lghubupdaterservice", "logi_lamparray_service"), startup=r"lghub|g hub", installed=r"^logitech g hub$",
         covers=("mouse_dpi", "mouse_curve", "polling"), phase=3,
         missing=("Button mapping", "Profiles saved on the mouse", "Lighting", "Headset sidetone and EQ")),
    dict(id="logi_options", name="Logi Options+", maker="Logitech", kind="Mouse and keyboard",
         procs=("logioptionsplus_agent.exe", "logioptionsplus_updater.exe", "logioptionsplus.exe"),
         startup=r"logioptionsplus|logi options", installed=r"^logi options\+?$", covers=("mouse_dpi",), phase=3,
         missing=("Button and gesture mapping", "Smooth scrolling settings", "Flow between computers")),
    dict(id="synapse", name="Razer Synapse", maker="Razer", kind="Mouse, keyboard and headset",
         procs=("razer synapse 3.exe", "razer synapse service.exe", "razer synapse service process.exe",
                "razercentral.exe", "razer central.exe", "rzsdkservice.exe", "razer synapse 4.exe"),
         services=(r"re:^razer", r"re:^rz"), startup=r"razer", installed=r"^razer (synapse|central)", phase=3,
         missing=("DPI and polling rate for Razer mice", "Button mapping", "Lighting", "Headset EQ")),
    dict(id="steelseries_gg", name="SteelSeries GG", maker="SteelSeries", kind="Mouse, keyboard and headset",
         procs=("steelseriesgg.exe", "steelseriesengine.exe", "steelseriesggclient.exe", "steelseriessonar.exe"),
         services=(r"re:^steelseries",), startup=r"steelseries", installed=r"^steelseries gg", phase=3,
         missing=("Settings for SteelSeries devices", "Sonar audio mixer", "Lighting")),
    dict(id="icue", name="Corsair iCUE", maker="Corsair", kind="Peripherals and lighting",
         procs=("icue.exe", "icue launcher.exe", "corsair.service.exe", "corsair.service.cpuidremote64.exe"),
         services=(r"re:^corsair",), startup=r"icue|corsair", installed=r"^(corsair )?icue", phase=3,
         missing=("Settings for Corsair devices", "Lighting", "Fan and pump control")),
    dict(id="wootility", name="Wootility", maker="Wooting", kind="Keyboard",
         procs=("wootility.exe", "wootility-lekker.exe"), startup=r"wootility", installed=r"^wootility", phase=3,
         missing=("Actuation points and Rapid Trigger", "Keyboard profiles", "Lighting")),
    dict(id="ngenuity", name="HyperX NGENUITY", maker="HyperX", kind="Peripherals",
         procs=("ngenuity.exe", "hyperx ngenuity.exe"), startup=r"ngenuity", installed=r"ngenuity", phase=3,
         missing=("Settings for HyperX devices", "Lighting", "Headset EQ")),
    dict(id="glorious_core", name="Glorious CORE", maker="Glorious", kind="Peripherals",
         procs=("glorious core.exe", "gloriouscore.exe"), startup=r"glorious", installed=r"^glorious core", phase=3,
         missing=("Settings for Glorious devices", "Lighting")),
    dict(id="rawaccel_app", name="Raw Accel (separate app)", maker="Raw Accel", kind="Mouse",
         procs=("rawaccel.exe",), startup=r"rawaccel", installed=r"^raw ?accel", covers=("mouse_curve",), phase=0,
         uninstall=False, note="Only the separate app. The driver itself stays: Lanes Mouse uses it."),
    # --- laptop makers (phase 2)
    dict(id="vantage", name="Lenovo Vantage", maker="Lenovo", kind="Laptop settings",
         procs=("lenovovantage.exe", "lenovovantageservice.exe", "re:^lenovovantage-"),
         services=("lenovovantageservice", "imcontrollerservice", "lenovo.modern.imcontroller"),
         startup=r"vantage", installed=r"^lenovo (vantage|legion zone)", covers=("battery_report",), phase=2,
         missing=("Power modes", "Battery conservation and rapid charge", "GPU mode", "Keyboard backlight",
                  "Updates for this laptop")),
    dict(id="lenovo_ai", name="Lenovo camera and presence features", maker="Lenovo", kind="Camera effects",
         procs=("lravatarservice.exe", "smartappearanceaisvc.exe", "smartappearance.exe"),
         services=("lenovo smart communication intelligent sensing service", "lenovosmartfusionservice",
                   "lnvvcamdatacenter", "lnvvirtcamerainstaller", "lravatarservice", "smartappearanceaisvc"),
         installed=r"^lenovo (smart appearance|smart communication|virtual ?camera)", role="optional", phase=7,
         note="Camera background and beauty effects, and looking-away detection. Lanes doesn't do these. "
              "Remove them only if you don't use them."),
    dict(id="lenovo_core", name="Lenovo Fn keys and fan mode services", maker="Lenovo", kind="Laptop",
         services=("lenovofnandfunctionkeys", "lenovowmservice"), role="needed",
         note="Your Fn keys and Lenovo's fan modes rely on these. Keep them."),
    dict(id="tobii", name="Tobii eye tracking", maker="Tobii", kind="Presence detection",
         procs=("tobii.service.exe", "tobiidynamicinputservice.exe", "re:^tobii"), services=(r"re:^tobii",),
         installed=r"^tobii", role="optional", phase=7,
         note="Dims or locks the screen when you look away. Lanes doesn't do this; remove it only if you don't use it."),
    dict(id="armoury_crate", name="ASUS Armoury Crate", maker="ASUS", kind="Laptop and lighting",
         procs=("armourycrate.exe", "armourycrate.service.exe", "armourycrate.usersessionhelper.exe",
                "asus_framework.exe", "armourysocketserver.exe", "armourycratecontrolinterface.exe"),
         services=("armourycrateservice", "asusappservice", "lightingservice", "asusoptimization",
                   "asussystemanalysis", "asussystemdiagnosis", "asusswitch", "asussoftwaremanager", "rog live service"),
         startup=r"armoury|asus", installed=r"^armoury crate", phase=2,
         missing=("Power modes and fan profiles", "GPU mode", "Battery charge limit", "Lighting")),
    dict(id="msi_center", name="MSI Center", maker="MSI", kind="Laptop and PC settings",
         procs=("msi center.exe", "msi.centralserver.exe", "msi.terminalserver.exe", "msi_central_service.exe",
                "dragon center.exe"), services=(r"re:^msi", "mystic_light_service"),
         startup=r"msi center|dragon center", installed=r"^(msi center|dragon center)", phase=2,
         missing=("Power modes and fan control", "Battery charge limit", "Lighting")),
    dict(id="awcc", name="Alienware Command Center", maker="Alienware", kind="Laptop settings",
         procs=("alienware command center.exe", "awcc.exe", "awcc.background.server.exe"), services=(r"re:^awcc",),
         startup=r"alienware|awcc", installed=r"^alienware command center", phase=2,
         missing=("Power and thermal modes", "Fan control", "Lighting")),
    dict(id="omen_hub", name="HP OMEN Gaming Hub", maker="HP", kind="Laptop settings",
         procs=("omen gaming hub.exe", "omencommandcenter.exe", "omencap.exe"), services=(r"re:^hpomen", "omen"),
         startup=r"omen", installed=r"omen (gaming hub|command center)", phase=2,
         missing=("Performance modes and fans", "Lighting", "Network booster")),
    dict(id="acer_sense", name="Acer NitroSense / PredatorSense", maker="Acer", kind="Laptop settings",
         procs=("nitrosense.exe", "predatorsense.exe", "pshelper.exe"), startup=r"nitrosense|predatorsense",
         installed=r"(nitro|predator)sense", phase=2, missing=("Fan and power modes", "Lighting")),
    dict(id="razer_laptop", name="Razer Synapse laptop settings", maker="Razer", kind="Laptop settings",
         installed=r"^razer (cortex|book)", phase=2, missing=("Power and fan modes",)),
    # --- graphics (phase 4)
    dict(id="nvidia_app", name="NVIDIA App", maker="NVIDIA", kind="Graphics",
         procs=("nvidia app.exe", "nvidia overlay.exe", "nvidia share.exe", "nvsphelper64.exe", "nvidia web helper.exe"),
         installed=r"^nvidia (app|geforce experience)", covers=("driver_check", "fps", "vibrance"), phase=4,
         note="Only the app. The graphics driver itself always stays.",
         missing=("Installing driver updates", "Instant replay and recording", "Per-game graphics settings")),
    dict(id="amd_software", name="AMD Software: Adrenalin", maker="AMD", kind="Graphics",
         procs=("radeonsoftware.exe", "amdrsserv.exe", "amdow.exe", "cncmd.exe"), startup=r"radeon|amd software",
         installed=r"^amd software", covers=("fps",), phase=4, uninstall=False,
         note="Its uninstaller also removes the graphics driver, so Lanes never offers to uninstall it.",
         missing=("Driver updates", "Radeon features (Anti-Lag, Chill, upscaling)", "Recording")),
    dict(id="intel_graphics", name="Intel Graphics Software", maker="Intel", kind="Graphics",
         procs=("intelgraphicssoftware.exe", "intelgraphicssoftware.service.exe", "arccontrol.exe"),
         services=("intelgraphicssoftwareservice",), installed=r"^intel(\(r\))? (graphics software|arc control)",
         covers=("fps",), phase=4, missing=("Intel driver updates", "Display and power settings")),
    dict(id="afterburner", name="MSI Afterburner and RivaTuner", maker="MSI", kind="Graphics tuning",
         procs=("msiafterburner.exe", "rtss.exe", "rtsshooksloader64.exe"), startup=r"afterburner|rtss|rivatuner",
         installed=r"^(msi afterburner|rivatuner)", covers=("fps", "temps"), phase=4,
         missing=("Overclocking, undervolting and fan curves", "Frame rate limiter", "On-screen numbers")),
    dict(id="hwinfo", name="HWiNFO", maker="REALiX", kind="Monitoring", procs=("hwinfo64.exe", "hwinfo32.exe"),
         startup=r"hwinfo", installed=r"^hwinfo", covers=("temps",), phase=4,
         missing=("Every sensor, including CPU core temperatures (they need a kernel driver)",)),
    dict(id="vibrancegui", name="vibranceGUI", maker="vibranceGUI", kind="Colour", procs=("vibrancegui.exe",),
         startup=r"vibrance", installed=r"vibrance ?gui", covers=("vibrance",), phase=0),
    # --- network (phase 5)
    dict(id="killer", name="Killer networking software", maker="Intel Killer", kind="Network",
         procs=("killernetworkservice.exe", "killeranalyticsservice.exe", "kndbwmservice.exe", "kapsservice.exe",
                "killer intelligence center.exe", "killercontrolcenter.exe"),
         services=("killer network service", "killer analytics service", "kapsservice", "kndbwm",
                   "killer provider data helper service"),
         installed=r"^(intel\(r\) )?killer\b", covers=("net_limit",), phase=5, uninstall=False,
         note="Its package can include the network driver, so Lanes doesn't uninstall it.",
         missing=("Picking the best Wi-Fi access point", "Connection checks and fixes", "Game-first priority")),
    # --- audio (phase 6)
    dict(id="nahimic", name="Nahimic", maker="A-Volute", kind="Audio",
         procs=("nahimicsvc64.exe", "nahimicsvc32.exe", "nahimic3.exe", "nahimicnotifsys.exe"), services=(r"re:^nahimic",),
         startup=r"nahimic", installed=r"nahimic", phase=6, missing=("Audio effects and EQ", "Mic noise reduction")),
    dict(id="sonic_studio", name="ASUS Sonic Studio", maker="ASUS", kind="Audio",
         procs=("sonicstudio3.exe", "sonicradar3.exe"), installed=r"sonic (studio|radar)", phase=6,
         missing=("Audio effects and EQ", "Mic noise reduction")),
    # --- cleaners and tuners (Lanes does these now)
    dict(id="ccleaner", name="CCleaner", maker="Piriform", kind="Cleaner",
         procs=("ccleaner64.exe", "ccleaner.exe", "ccupdate.exe"), services=(r"re:^ccleaner",), startup=r"ccleaner",
         installed=r"^ccleaner", covers=("clean", "startup", "uninstall"), phase=0),
    dict(id="pc_manager", name="Microsoft PC Manager", maker="Microsoft", kind="Cleaner",
         procs=("mspcmanager.exe", "mspcmanagerservice.exe"), installed=r"^microsoft pc manager",
         covers=("clean", "startup", "uninstall"), phase=0),
    dict(id="iobit", name="IObit Advanced SystemCare", maker="IObit", kind="Cleaner",
         procs=("asc.exe", "monitor.exe", "asc_skin.exe"), services=(r"re:^advancedsystemcare",),
         startup=r"advanced ?systemcare|iobit", installed=r"^advanced systemcare", covers=("clean", "startup", "uninstall"),
         phase=0, note="It also cleans the registry, which Lanes leaves out on purpose: it rarely helps and can break apps."),
    dict(id="wise", name="Wise Care / Wise Disk Cleaner", maker="WiseCleaner", kind="Cleaner",
         procs=("wisecare365.exe", "wisediskcleaner.exe", "wiseregcleaner.exe"), startup=r"wise ?care|wise ?disk",
         installed=r"^wise (care|disk cleaner|registry cleaner)", covers=("clean", "startup", "uninstall"), phase=0),
    dict(id="driver_tools", name="Driver updater tools", maker="various", kind="Drivers",
         procs=("driverbooster.exe", "drivereasy.exe", "dbdownloader.exe"), startup=r"driver ?booster|driver ?easy",
         installed=r"^(driver booster|driver easy|driverpack|snappy driver)", covers=("driver_check",), phase=4,
         missing=("Installing drivers",),
         note="These install drivers from their own servers. Lanes only uses Windows Update and the makers' own sites."),
    dict(id="process_lasso", name="Process Lasso", maker="Bitsum", kind="Tuning",
         procs=("processlasso.exe", "processgovernor.exe"), startup=r"process ?lasso", installed=r"^process lasso",
         covers=("priority",), phase=7, missing=("Saved CPU core and priority rules per app",)),
    # --- Windows extras (phase 7): optional, removed through Windows Settings
    dict(id="phone_link", name="Phone Link", maker="Microsoft", kind="Windows extra", procs=("phoneexperiencehost.exe",),
         role="optional", phase=7, settings_app=True,
         note="Shows your phone's messages and calls on the PC. Remove it only if you don't use that."),
    dict(id="widgets", name="Widgets", maker="Microsoft", kind="Windows extra",
         procs=("widgets.exe", "widgetboard.exe", "widgetservice.exe"), role="optional", phase=7, settings_app=True,
         note="The news and weather panel. Turn it off in Settings › Personalisation › Taskbar."),
    dict(id="xbox_app", name="Xbox app", maker="Microsoft", kind="Windows extra",
         procs=("xboxpcapp.exe", "xboxpcappft.exe", "xboxappservices.exe"), role="optional", phase=7, settings_app=True,
         note="Needed for PC Game Pass games. Remove it only if you don't use Game Pass or the Xbox store."),
]


def catalogue():
    """The catalogue with every field filled in: lists are tuples, defaults set. Checked by the tests."""
    out = []
    for a in _APPS:
        e = {"procs": (), "services": (), "startup": None, "installed": None, "covers": (), "missing": (),
             "role": "replace", "phase": 0, "uninstall": True, "note": "", "settings_app": False, **a}
        out.append(e)
    return out


# ---------------------------------------------------------------------------------------------------------------
def _reg(path, name):
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as k:
            v = winreg.QueryValueEx(k, name)[0]
            return str(v).strip() if v is not None else ""
    except OSError:
        return ""


def _clean(s):
    return re.sub(r"\s+", " ", re.sub(r"\((r|tm|c)\)|®|™", "", s or "", flags=re.I)).strip()


def maker_name(raw):
    low = (raw or "").lower()
    for pat, name in MAKERS:
        if re.search(pat, low):
            return name
    return _clean(raw).title() if raw and not FILLER.match(raw) else ""


def model_name(maker, product, family, version):
    """The model people know. Lenovo puts a machine-type code in SystemProductName (83G0) and the model in
    SystemVersion or SystemFamily (Legion 9 16IRX9); everyone else puts it in SystemProductName."""
    real = [x for x in (product, version, family) if x and not FILLER.match(x)]
    if maker == "Lenovo":
        for x in (version, family):
            if x and not FILLER.match(x) and not re.fullmatch(r"[0-9A-Z]{4}", x.strip()):
                return _clean(x)
    return _clean(real[0]) if real else ""


class _PowerStatus(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte), ("BatteryLifePercent", ctypes.c_ubyte),
                ("SystemStatusFlag", ctypes.c_ubyte), ("BatteryLifeTime", W.DWORD), ("BatteryFullLifeTime", W.DWORD)]


def has_battery():
    """True on laptops and tablets. Windows sets BatteryFlag 128 when there is no system battery, 255 when unknown."""
    s = _PowerStatus()
    try:
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)):
            return False
    except (OSError, AttributeError):
        return False
    return s.BatteryFlag not in (128, 255)


def identify():
    """{maker, model, family, cpu, gpus: [{name, vendor, driver, vram_gb}], laptop, bios, board}. Never raises."""
    import pc_platform
    chassis,portable=pc_platform.chassis()
    raw_maker = _reg(BIOS, "SystemManufacturer")
    maker = maker_name(raw_maker)
    product, family, version = (_reg(BIOS, n) for n in ("SystemProductName", "SystemFamily", "SystemVersion"))
    try:
        import hw
        gpus = hw.gpus()
    except Exception:
        gpus = []
    model = model_name(maker, product, family, version)
    return {"maker": maker, "model": model, "product": product if product != model else "",
            "family": family if family and not FILLER.match(family) else "",
            "cpu": _clean(_reg(CPU, "ProcessorNameString")), "gpus": gpus, "laptop": portable is True,
            "chassis":chassis,"battery_present":has_battery(),"board_maker":maker_name(_reg(BIOS,"BaseBoardManufacturer")),
            "bios": _reg(BIOS, "BIOSVersion"), "board": _clean(_reg(BIOS, "BaseBoardProduct"))}


# ---------------------------------------------------------------------------------------------------------------
def classify(vid, name, usages):
    """What kind of device one USB product is, from the HID collections it has. usages: {(page, usage)}."""
    low = (name or "").lower()
    if "receiver" in low or "dongle" in low:
        return "receiver"
    if (1, 6) in usages and "mouse" not in low:
        return "keyboard"
    if (1, 2) in usages:
        return "mouse"
    if (1, 4) in usages or (1, 5) in usages:
        return "controller"
    if HEADSET.search(low):
        return "headset"
    if (0x0C, 1) in usages:
        return "audio"
    return "other"


def _hid_products():
    """[(vid, pid, manufacturer, product, page, usage)] for every present HID collection. Opened for query only
    (no read or write access), so nothing on the device changes and no other app is disturbed."""
    import mousedpi as m
    hid = m._hid
    hid.HidD_GetProductString.argtypes = [W.HANDLE, ctypes.c_void_p, W.ULONG]
    hid.HidD_GetManufacturerString.argtypes = [W.HANDLE, ctypes.c_void_p, W.ULONG]
    out = []
    for path in m._hid_paths():
        h = m._k32.CreateFileW(path, 0, m.SHARE_RW, None, m.OPEN_EXISTING, 0, None)
        if h in (None, m.INVALID):
            continue
        try:
            a = m.HIDD_ATTRIBUTES(Size=ctypes.sizeof(m.HIDD_ATTRIBUTES))
            caps, pre = m.HIDP_CAPS(), ctypes.c_void_p()
            if not hid.HidD_GetAttributes(h, ctypes.byref(a)):
                continue
            if hid.HidD_GetPreparsedData(h, ctypes.byref(pre)):
                hid.HidP_GetCaps(pre, ctypes.byref(caps))
                hid.HidD_FreePreparsedData(pre)
            prod, man = ctypes.create_unicode_buffer(128), ctypes.create_unicode_buffer(128)
            hid.HidD_GetProductString(h, prod, ctypes.sizeof(prod))
            hid.HidD_GetManufacturerString(h, man, ctypes.sizeof(man))
            out.append((a.VendorID, a.ProductID, man.value.strip(), prod.value.strip(), caps.UsagePage, caps.Usage))
        finally:
            m._k32.CloseHandle(h)
    return out


def group_devices(rows, mouse_name=""):
    """Turn HID collections into one entry per add-on product: [{maker, name, kind, vid, pid}], built-in parts and
    nameless collections left out. A Logitech receiver is shown as the mouse behind it when the mouse answered."""
    by = {}
    for vid, pid, man, prod, page, usage in rows:
        if vid in BUILT_IN or not prod or "hidi2c" in prod.lower():
            continue
        e = by.setdefault((vid, pid), {"vid": vid, "pid": pid, "man": man, "name": prod, "usages": set()})
        e["usages"].add((page, usage))
    out = []
    for (vid, pid), e in sorted(by.items()):
        kind = classify(vid, e["name"], e["usages"])
        name = e["name"]
        if kind == "receiver" and vid == 0x046D and mouse_name:
            kind, name = "mouse", f"{mouse_name} (through its receiver)"
        maker = USB_MAKERS.get(vid) or _clean(e["man"]) or "Unknown maker"
        if name.lower().startswith(maker.lower() + " "):
            name = name[len(maker) + 1:]
        out.append({"maker": maker, "name": name, "kind": kind, "vid": f"{vid:04X}", "pid": f"{pid:04X}"})
    order = {"mouse": 0, "keyboard": 1, "headset": 2, "audio": 3, "controller": 4, "receiver": 5, "other": 6}
    out.sort(key=lambda d: (order.get(d["kind"], 9), d["maker"], d["name"]))
    return out


def peripherals(mouse_name=""):
    try:
        return group_devices(_hid_products(), mouse_name)
    except Exception:
        return []


def own_mouse(answered="", rows=None):
    """The mouse in use, whoever made it: {maker, name, app, reads}. app is its maker's own program when Lanes knows it;
    reads is True only when the mouse itself answered Lanes (answered is the name it gave)."""
    rows = peripherals(answered) if rows is None else rows
    if answered:
        return {"maker": "Logitech", "name": answered, "app": "Logitech G HUB", "reads": True}
    found = [d for d in rows if d["kind"] == "mouse"] or [d for d in rows if d["kind"] == "receiver"]
    if not found:
        return {"maker": "", "name": "", "app": "", "reads": False}
    d = found[0]
    app = next((a["name"] for a in _APPS if a.get("maker") == d["maker"] and a.get("kind") != "Laptop settings"), "")
    return {"maker": d["maker"], "name": d["name"], "app": app, "reads": False}


# ---------------------------------------------------------------------------------------------------------------
def _norm(p):
    return os.path.normcase(os.path.abspath(p)) if p else ""


def gather(skip_dirs=()):
    """The facts assess() needs, read from this PC. skip_dirs: folders whose programs are Lanes' own (its copy of
    the mouse driver's app), so they never count as a maker app.
    {procs: {exe name: {"n", "mb", "paths"}}, services: {name: {display, running, auto}}, startup: [...], installed: [...]}"""
    import psutil, startup, installed
    skip = tuple(_norm(d) + os.sep for d in skip_dirs if d)
    procs = {}
    for p in psutil.process_iter(["name", "exe", "memory_info"]):
        info = p.info
        name = (info.get("name") or "").lower()
        if not name:
            continue
        exe = info.get("exe") or ""
        if exe and skip and _norm(exe).startswith(skip):
            continue
        mi = info.get("memory_info")
        e = procs.setdefault(name, {"n": 0, "mb": 0.0, "paths": set()})
        e["n"] += 1
        e["mb"] += (mi.rss / 1048576) if mi else 0.0
        if exe:
            e["paths"].add(exe)
    services = {}
    try:
        for s in psutil.win_service_iter():
            services[s.name().lower()] = {"display": s.display_name(), "running": None, "auto": None, "_s": s}
    except (OSError, psutil.Error):
        pass
    try:
        st = startup.apps()
    except OSError:
        st = []
    try:
        inst = installed.read_entries()
    except OSError:
        inst = []
    return {"procs": procs, "services": services, "startup": st, "installed": inst}


def _match_names(patterns, names):
    """Names (lowercase) matching any pattern: an exact name, or "re:<regex>"."""
    hit = []
    for pat in patterns:
        if pat.startswith("re:"):
            rx = re.compile(pat[3:], re.I)
            hit += [n for n in names if rx.search(n)]
        elif pat in names:
            hit.append(pat)
    return sorted(set(hit))


def _service_state(info):
    """Fill running/auto for one service, asking Windows only for services that matched."""
    s = info.pop("_s", None)
    if s is not None:
        try:
            info["running"] = s.status() == "running"
            info["auto"] = s.start_type() == "automatic"
        except Exception:
            info["running"] = info["running"] or False
            info["auto"] = info["auto"] or False
    return info


def verdict(app, ready):
    """(code, text). Codes: replaced, turn_on, partly, keep, optional, needed."""
    if app["role"] == "needed":
        return "needed", app["note"] or "Keep it."
    if app["role"] == "optional":
        return "optional", app["note"]
    label = lambda k: FEATURES[k][0]
    covered = [label(k) for k in app["covers"] if ready.get(k)]
    off = [k for k in app["covers"] if not ready.get(k)]
    if not app["missing"] and not app["covers"]:
        return "keep", "No replacement is available."
    if not app["missing"]:
        if not off:
            return "replaced", f"Lanes does everything it does here: {_and(covered)}. You can remove it."
        return "turn_on", f"Lanes can replace it. Turn on {_and([label(k) for k in off])} in Lanes first."
    soon = f" (Lanes adds this in phase {app['phase']})" if app["phase"] else ""
    if app["covers"]:
        active = f"Lanes covers {_and(covered)}. " if covered else ""
        inactive = f"Not active here: {_and([label(k) for k in off])}. " if off else ""
        return "partly" if covered else "keep", active + inactive + f"Keep it for {_and(list(app['missing']))}."
    return "keep", f"Lanes doesn't do this yet: {_and(list(app['missing']))}{soon}."


def _and(xs):
    xs = [x[0].lower() + x[1:] if x[:2] != x[:2].upper() else x for x in xs]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


# Never attach an action to a driver package or an anti-cheat entry, even on a loose catalogue match.
_PROTECTED = re.compile(r"riot games|vanguard|vgtray|valorant|faceit|easy[ _-]?anti[ _-]?cheat|\beac\b|battleye|\bdrivers?\b", re.I)


def assess(facts, ready):
    """One row per catalogue app that is on this PC in any way (running, a service, starting with Windows, or
    installed). Sorted: replaced first, then by memory used."""
    procs, services = facts.get("procs") or {}, facts.get("services") or {}
    startup = [s for s in facts.get("startup") or [] if not s.get("locked")
               and not _PROTECTED.search(f"{s.get('name', '')} {s.get('command', '')}")]
    installed = [e for e in facts.get("installed") or []
                 if not _PROTECTED.search(re.sub(r"^driver (booster|easy|pack)", "", e.get("name", ""), flags=re.I))]
    rows = []
    for app in catalogue():
        pnames = _match_names(app["procs"], procs)
        snames = _match_names(app["services"], services)
        rx = re.compile(app["startup"], re.I) if app["startup"] else None
        starts = [s for s in startup if rx and rx.search(f"{s.get('name', '')} {s.get('command', '')}")]
        ix = re.compile(app["installed"], re.I) if app["installed"] else None
        inst = [e for e in installed if ix and ix.search(e.get("name", ""))]
        if not (pnames or snames or starts or inst):
            continue
        svc = [{"name": n, **{k: v for k, v in _service_state(services[n]).items()}} for n in snames]
        code, text = verdict(app, ready)
        un = next((e for e in inst if e.get("uninstall") and not e.get("noremove")), None)
        paths = sorted({p for n in pnames for p in procs[n]["paths"]})
        rows.append({
            "id": app["id"], "name": app["name"], "maker": app["maker"], "kind": app["kind"], "role": app["role"],
            "verdict": code, "why": text, "note": app["note"] if app["role"] == "replace" else "",
            "covers": [{"key": k, "label": FEATURES[k][0], "tab": FEATURES[k][1], "sel": FEATURES[k][2],
                        "ready": bool(ready.get(k))} for k in app["covers"]],
            "missing": list(app["missing"]), "phase": app["phase"],
            "running": sum(procs[n]["n"] for n in pnames), "mb": round(sum(procs[n]["mb"] for n in pnames)),
            "services": [{"name": s["name"], "display": s["display"], "running": bool(s["running"]),
                          "auto": bool(s["auto"])} for s in svc],
            "startup": [{"id": s["id"], "name": s["name"], "on": bool(s.get("on")), "locked": bool(s.get("locked")),
                         "admin": bool(s.get("admin"))} for s in starts],
            "uninstall_id": un["id"] if un and app["uninstall"] and app["role"] != "needed" else None,
            "version": (inst[0].get("version") or "") if inst else "",
            "folder": os.path.dirname(paths[0]) if paths and app["role"] == "replace" and not un else "",
            "settings_app": app["settings_app"],
        })
    rank = {"replaced": 0, "turn_on": 1, "partly": 2, "keep": 3, "optional": 4, "needed": 5}
    rows.sort(key=lambda r: (rank[r["verdict"]], -r["mb"], r["name"]))
    return rows


def summary(rows):
    """Totals for the card's heading: apps found, how many Lanes replaces now, memory they use."""
    rep = [r for r in rows if r["verdict"] == "replaced"]
    return {"found": len(rows), "replaced": len(rep), "replaced_mb": sum(r["mb"] for r in rep),
            "mb": sum(r["mb"] for r in rows if r["role"] != "needed"),
            "starting": sum(1 for r in rows if any(s["on"] for s in r["startup"]))}


if __name__ == "__main__":
    import json, time
    t = time.time()
    print(json.dumps(identify(), indent=1))
    print(json.dumps(peripherals(), indent=1))
    rows = assess(gather(), {})
    for r in rows:
        print(f"{r['verdict']:9} {r['mb']:6} MB  {r['name']}  | {r['why']}")
    print(f"{time.time() - t:.1f} s")
