"""Local labels and session controls for existing Windows VPN profiles."""
import re
import threading

import store
import vpn_retry
import vpn_windows

_lock = threading.Lock()


def _valid(key):
    return isinstance(key, str) and re.fullmatch(r"[a-f0-9]{64}", key)


def snapshot():
    profiles = vpn_windows.profiles()
    labels = store.get("vpn_labels", {})
    for item in profiles:
        item["label"] = labels.get(item["id"], {})
    return dict(profiles=profiles, retry=vpn_retry.state(), preferred=store.get("vpn_preferred", ""))


def label(key, country, city, favorite, preferred):
    if not _valid(key) or not isinstance(country, str) or not re.fullmatch("[A-Z]{2}|", country):
        raise ValueError("Choose a saved profile and location.")
    if not isinstance(city, str) or len(city)>64 or not city.isprintable() or type(favorite)!=bool or type(preferred)!=bool:
        raise ValueError("Check the city or profile options.")
    with _lock:
        if not any(p["id"] == key for p in vpn_windows.profiles()):
            raise ValueError("Refresh the list of saved profiles.")
        labels = store.get("vpn_labels", {})
        labels[key] = dict(country=country, city=city.strip(), favorite=favorite)
        store.put("vpn_labels", labels)
        if preferred or store.get("vpn_preferred") == key:
            store.put("vpn_preferred", key if preferred else "")


def action(key, command):
    if not _valid(key) or command not in ("connect", "disconnect", "retry", "stop"):
        raise ValueError("Choose a saved VPN profile.")
    if not _lock.acquire(blocking=False):
        raise RuntimeError("Another VPN action is in progress.")
    try:
        if command == "stop":
            vpn_retry.stop()
            return dict(ok=True, message="Automatic reconnect is off.")
        if command == "disconnect" and vpn_retry.state()["id"] == key:
            vpn_retry.stop()  # Honour a disconnect even if the status read fails.
        items = vpn_windows.profiles()
        item = next((p for p in items if p["id"] == key), None)
        if not item or item["status"] == "busy":
            raise ValueError("VPN status changed. Refresh and try again.")
        if item["name"].startswith("VPN Gate ") and command!="disconnect":
            raise ValueError("Use the public sign-in in Windows VPN settings.")
        if command == "retry":
            if not item["connected"]:
                raise ValueError("Connect first to enable automatic reconnect.")
            return dict(ok=True, message=vpn_retry.start(key)["message"])
        if command == "connect" and any(p["status"]!="disconnected" for p in items):
            raise ValueError("Disconnect the active VPN first.")
        if command == "disconnect" and not item["connected"]:
            raise ValueError("This profile is no longer connected.")
        if command == "connect":
            vpn_retry.stop()
        return (vpn_windows.connect if command=="connect" else vpn_windows.disconnect)(key)
    finally:
        _lock.release()
