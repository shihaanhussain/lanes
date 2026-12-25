"""The weather for the Live weather mood and the clock. Off until the user names a town.

Only the town's name (once) and its rounded position go to Open-Meteo (free, no account, data CC BY 4.0). Nothing else."""
import json
import threading
import time
import urllib.parse
import urllib.request

import store

KEY = "weather_place"
WORDS = {0: ("clear", "Clear"), 1: ("clear", "Mostly clear"), 2: ("cloud", "Some cloud"), 3: ("cloud", "Cloudy"),
         45: ("cloud", "Fog"), 48: ("cloud", "Freezing fog"), 95: ("storm", "Thunderstorm"), 96: ("storm", "Thunder and hail"), 99: ("storm", "Thunder and hail")}
_LOCK = threading.Lock()
_CACHE = {}


def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Lanes"}), timeout=10) as r:
        return json.loads(r.read(200_000))


def kind(code):
    """Open-Meteo's weather code -> (clear, cloud, rain, snow or storm; the words for it)."""
    code = int(code)
    if code in WORDS:
        return WORDS[code]
    if 71 <= code <= 77 or code in (85, 86):
        return "snow", "Snow"
    if 51 <= code <= 57:
        return "rain", "Light rain"
    if 61 <= code <= 67 or 80 <= code <= 82:
        return "rain", "Rain"
    return "cloud", "Cloudy"


def find(name):
    rows = _get("https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode({"name": name[:80], "count": 1})).get("results") or []
    if not rows:
        return None
    r = rows[0]
    return {"name": ", ".join(filter(None, (r.get("name"), r.get("country")))), "lat": round(float(r["latitude"]), 1), "lon": round(float(r["longitude"]), 1)}


def now(town=None):
    """The weather in the saved town, or in a new one, which is then saved. {} when no town was named."""
    with _LOCK:
        try:
            if town:
                place = find(str(town).strip())
                if not place:
                    return {"error": "No town by that name was found. Try the nearest larger one."}
                store.put(KEY, place)
                _CACHE.clear()
            place = store.get(KEY)
            if not place:
                return {}
            if not _CACHE or time.time() - _CACHE["t"] > 1500:
                c = _get("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({"latitude": place["lat"], "longitude": place["lon"], "current": "temperature_2m,weather_code"}))["current"]
                k, words = kind(c["weather_code"])
                _CACHE.update(t=time.time(), r={"place": place["name"], "temp": float(c["temperature_2m"]), "kind": k, "words": words})
            return dict(_CACHE["r"])
        except (OSError, ValueError, KeyError, TypeError):
            return {"error": "The weather service didn't answer. Check the internet and try again."}
