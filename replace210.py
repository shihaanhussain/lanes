"""On-demand, local inventory and conservative function matches for installed apps."""

import re
import threading

import installed
import machine
import storeapps

_SCAN = threading.Lock()
_CATALOGUE = {app["id"]: app for app in machine.catalogue()}

# Full display name and publisher must agree. Installer metadata is not a signature.
_PRODUCTS = (
    ("lghub", r"logitech g hub", ("logitech", "logitech inc.", "logitech europe s.a.")),
    ("nvidia_app", r"nvidia (?:app|geforce experience)(?: [0-9.]+)?", ("nvidia corporation",)),
    ("afterburner", r"msi afterburner(?: [0-9.]+)?", ("micro-star int'l co., ltd.", "msi co., ltd.", "msi co., ltd")),
    ("hwinfo", r"hwinfo®?(?: ?(?:32|64))?(?: v?[0-9.]+)?", ("realix", "realix corp.")),
    ("ccleaner", r"ccleaner(?: free| professional)?", ("piriform", "piriform software ltd", "piriform ltd", "gen digital inc.")),
    ("pc_manager", r"microsoft pc manager", ("microsoft corporation",)),
    ("7zip", r"7-zip(?: [0-9.]+)?(?: \((?:x64|x86|arm64)(?: edition)?\))?", ("igor pavlov",)),
    ("winrar", r"winrar(?: [0-9.]+)?(?: \((?:32|64)-bit\))?(?: [0-9.]+)?", ("win.rar gmbh",)),
    ("sharex", r"sharex(?: [0-9.]+)?", ("sharex team",)),
    ("irfanview", r"irfanview(?: [0-9.]+)?(?: \((?:32|64)-bit\))?", ("irfan skiljan",)),
)
_IDENTITIES = tuple((key, re.compile(name), (*publishers, _CATALOGUE[key]["maker"].lower())
                     if key in _CATALOGUE else publishers) for key, name, publishers in _PRODUCTS)
_STORE_PRODUCTS = {"microsoft.microsoftpcmanager_8wekyb3d8bbwe": "pc_manager"}
_STORE_KEEP = tuple(prefix.lower() for prefix in storeapps.KEEP)

_ZIP = ("Files", "Create ZIP archives and extract ZIP files.")
_CAPABILITIES = {
    "lghub": (
        ("Mouse", "Read and change DPI when a compatible Logitech mouse responds."),
        ("Mouse", "Read and change polling rate on supported Logitech mice."),
    ),
    "nvidia_app": (
        ("Smoothness", "Measure frame rate and frame times in separate Lanes captures on supported systems."),
    ),
    "afterburner": (
        ("Smoothness", "Measure frame rate and frame times in separate Lanes captures on supported systems."),
        ("This PC → Temperatures", "See GPU temperatures when the hardware reports them."),
    ),
    "hwinfo": (("This PC → Temperatures", "See GPU temperatures when the hardware reports them."),),
    "ccleaner": (
        ("Clean up", "Preview and clean supported temporary files."),
        ("Settings → Startup apps", "See and manage supported Windows startup entries."),
    ),
    "pc_manager": (("Clean up", "Preview and clean supported temporary files."),),
    "7zip": (_ZIP, ("Archives", "Preview and extract supported unencrypted 7z files on compatible Windows builds.")),
    "winrar": (_ZIP, ("Archives", "Preview and extract supported unencrypted RAR files on compatible Windows builds.")),
    "sharex": (("Screenshots", "Capture a region, window or screen, then mark it up with arrows, shapes or text."),),
    "irfanview": (("Image viewer", "Open local JPEG, PNG, WebP, BMP, TIFF and GIF images."),),
}
_GAPS = {
    "lghub": ("G HUB profile switching, macros and lighting", "Headset sidetone and EQ through G HUB devices"),
    "nvidia_app": ("NVIDIA driver installation and updates", "NVIDIA Instant Replay and game optimization"),
    "afterburner": ("Overclocking and undervolting through Afterburner", "RivaTuner's in-game overlay and frame limiter"),
    "hwinfo": ("HWiNFO's full sensor inventory and sensor-specific reporting",),
    "ccleaner": ("Registry cleaning and CCleaner's browser and software update workflows",),
    "pc_manager": ("PC Manager's security integration and Health Check workflow",),
    "7zip": ("Creating 7z archives and opening encrypted 7z archives",),
    "winrar": ("Creating RAR archives and opening encrypted RAR archives",),
    "sharex": ("ShareX upload destinations and automated after-capture workflows",),
    "irfanview": ("IrfanView plug-ins and its batch renaming and conversion workflow",),
}
_COMPONENT = re.compile(r"\b(?:driver|drivers|firmware|framework|redistributable|runtime|service|services|system component)\b", re.I)


def _text(value, limit):
    if not isinstance(value, str) or len(value) > limit:
        return ""
    return value.strip()


def _assess(entry, source):
    name = _text(entry.get("name"), 240)
    if not name:
        return None
    publisher = _text(entry.get("publisher"), 240)
    family = _text(entry.get("family"), 240).casefold() if source == "store" else ""
    if not publisher and family in _STORE_PRODUCTS:
        publisher = "Microsoft Corporation"
    if installed.hidden(name, f"{publisher} {family}") or installed.is_riot(name, f"{publisher} {family}"):
        return None
    row = {"name": name, "publisher": publisher, "version": _text(entry.get("version"), 80),
           "source": source, "status": "unknown", "functions": [], "gaps": []}
    if entry.get("noremove") or _COMPONENT.search(name) or family.startswith(_STORE_KEEP):
        row["status"] = "protected"
        return row
    if source == "store":
        key = _STORE_PRODUCTS.get(family)
    else:
        display = name.lower()
        vendor = publisher.lower()
        key = next((key for key, pattern, publishers in _IDENTITIES
                    if vendor in publishers and pattern.fullmatch(display)), None)
    if key is not None:
        row.update(status="overlap",
                   functions=[{"tool": tool, "description": description} for tool, description in _CAPABILITIES[key]],
                   gaps=list(_GAPS[key]))
    return row


def scan():
    if not _SCAN.acquire(blocking=False):
        return {"error": "An app scan is already running. Wait a moment and try again."}
    try:
        apps, sources = [], {}
        for source, read in (("desktop", installed.read_replacement_inventory),
                             ("store", storeapps.read_replacement_inventory)):
            try:
                entries, partial = read()
            except (OSError, RuntimeError, ValueError):
                sources[source] = "unavailable"
                continue
            sources[source] = "partial" if partial else "complete"
            for entry in entries:
                if isinstance(entry, dict):
                    row = _assess(entry, source)
                    if row is not None:
                        # Family distinguishes packages even when every visible field matches.
                        family = _text(entry.get("family"), 240).casefold() if source == "store" else ""
                        apps.append((family, row))
        # Prefer the more cautious assessment when identical display metadata conflict.
        rank = {"overlap": 0, "unknown": 1, "protected": 2}
        unique = {}
        for family, row in apps:
            identity = (family,) + tuple(row[field].casefold() for field in ("source", "name", "publisher", "version"))
            if identity not in unique or rank[row["status"]] > rank[unique[identity]["status"]]:
                unique[identity] = row
        ordered = sorted(unique.values(), key=lambda row: (row["status"] != "overlap", row["name"].casefold()))
        return {"apps": ordered, "sources": sources}
    finally:
        _SCAN.release()
