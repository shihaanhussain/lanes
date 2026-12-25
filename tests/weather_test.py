"""The town and the weather: made-up answers, no internet."""
import os, sys, tempfile
from pathlib import Path

os.environ["LANES_HOME"] = tempfile.mkdtemp(prefix="lanes-weather-")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import store, weather

ok = n = 0


def check(name, good):
    global ok, n
    n += 1; ok += bool(good)
    print("PASS" if good else "FAIL", name)


asked = []


def answer(url):
    asked.append(url)
    if "geocoding" in url:
        return {} if "Nowhere" in url else {"results": [{"name": "Lisbon", "country": "Portugal", "latitude": 38.72635, "longitude": -9.14843}]}
    return {"current": {"temperature_2m": 15.4, "weather_code": 61}}


weather._get = answer
check("nothing is asked before a town is named", weather.now() == {} and not asked)
r = weather.now("Lisbon")
check("the town's weather", r == {"place": "Lisbon, Portugal", "temp": 15.4, "kind": "rain", "words": "Rain"})
check("only a rounded position is sent", "latitude=38.7&longitude=-9.1&" in asked[1])
check("the town is kept", store.get(weather.KEY)["name"] == "Lisbon, Portugal")
weather.now(); check("asked at most every 25 minutes", len(asked) == 2)
check("an unknown town says so and keeps the old one", "error" in weather.now("Nowhere") and weather.now()["place"].startswith("Lisbon"))
weather._CACHE.clear()


def offline(url):
    raise OSError("no internet")


weather._get = offline
check("no internet is an answer, not a crash", "error" in weather.now())
check("every kind of weather", [weather.kind(c)[0] for c in (0, 3, 45, 53, 65, 73, 81, 86, 95, 12)] == ["clear", "cloud", "cloud", "rain", "rain", "snow", "rain", "snow", "storm", "cloud"])
print(f"{ok}/{n}")
sys.exit(ok != n)
