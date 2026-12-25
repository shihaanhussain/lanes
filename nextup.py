"""The one "do this next" line on Home: what Lanes knows that the page's other facts don't already say.

Only counts and times are read, never what is in a file. A line that is sent away stays away for a week."""
import os, time

import finder, store

LOOSE = 60           # fewer loose files than this in Downloads isn't worth a line
EVERY_S = 3600
AWAY_S = 7 * 86400
_SEEN = {"at": 0.0, "n": 0}


def loose():
    """Loose files in Downloads, counted at most once an hour; 0 when Tidy keeps it clean by itself."""
    if time.time() - _SEEN["at"] > EVERY_S:
        n = 0
        if (store.get("tidy") or {}).get("mode") != "auto":
            try:
                with os.scandir(finder._known("90e24d373f126545916439c4925e467b", "Downloads")) as it:
                    n = sum(1 for e in it if e.is_file(follow_symlinks=False))
            except OSError:
                pass
        _SEEN.update(at=time.time(), n=n)
    return _SEEN["n"] if _SEEN["n"] >= LOOSE else 0


def _all():
    o = store.get("next_later")
    return {k: v for k, v in o.items() if isinstance(v, (int, float)) and v > time.time()} if isinstance(o, dict) else {}


def later():
    return sorted(_all())


def not_now(key):
    store.put("next_later", {**_all(), key[:20]: time.time() + AWAY_S})
