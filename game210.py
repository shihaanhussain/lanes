"""Read-only performance comparisons using saved Lanes sessions."""

import json
import re
import sqlite3
from contextlib import ExitStack, closing
from datetime import datetime

import db_safety
import timeline210


HISTORY_LIMIT = 1000
MAX_RECORD_BYTES = 64 * 1024
MIN_SECONDS = 300
MODES = ("Baseline", "Gaming")
GAME_NAME = re.compile(r'[^<>:"/\\|?*\x00-\x1f\ud800-\udfff]{1,251}\.exe', re.IGNORECASE)


def game_name(value):
    if isinstance(value, str) and GAME_NAME.fullmatch(value):
        return value.lower()
    return None


def positive(value, maximum):
    return type(value) in (int, float) and 0 < value <= maximum


def measurement(fps):
    frames = fps.get("frames")
    low = fps.get("low1")
    if (type(frames) is not int or not 100 <= frames <= 1_000_000_000
            or not positive(low, 100_000) or low < 0.1):
        return None
    seconds = fps.get("seconds")
    if "duration_ms" in fps:
        ms = fps["duration_ms"]
        if not positive(ms, 5000 * frames):
            return None
        # The recorder rounds seconds to whole numbers and milliseconds to three decimals.
        if "seconds" in fps and (type(seconds) not in (int, float)
                or not 0 <= seconds <= 5 * frames or abs(seconds * 1000 - ms) > 500.001):
            return None
        seconds = ms / 1000
    if not positive(seconds, 5 * frames) or seconds < frames / 100_000:
        return None
    return frames, round(seconds * 1_000_000), low


def mode_summary(records):
    frames = microseconds = measured = thermal = 0
    low = None
    for _, _, reading, hot in records:
        if reading is None:
            continue
        count, duration, low = reading
        frames += count
        microseconds += duration
        measured += 1
        thermal += hot
    seconds = microseconds / 1_000_000
    return {"sessions": len(records), "measured": measured, "seconds": seconds,
            "average_fps": frames / seconds if measured else None,
            # Saved percentiles cannot be combined without frame timings.
            "low1_fps": low if measured == 1 else None,
            "thermal_sessions": thermal}


def recommendations(before, after, change):
    if change is None:
        hints = ["Capture at least five measured minutes on each side using the existing frame-rate measurement."]
    elif change.get("low1_fps", 0) <= -3:
        hints = ["The second result had lower 1% lows. Compare one change at a time in the same scene to investigate stutter."]
    elif change["average_fps"] <= -3:
        hints = ["The second result had lower average FPS. Repeat the same scene and compare one optimization at a time."]
    elif max(change.values()) >= 3:
        hints = ["Repeat the same scene with the same in-game settings to check whether the recorded improvement holds."]
    else:
        hints = ["Available changes were under 3%. Compare more rounds in the same scene before drawing conclusions."]
    if before["thermal_sessions"] or after["thermal_sessions"]:
        hints.append("Lanes recorded thermal slowing. Check cooling and airflow before trying higher graphics settings.")
    return hints


def comparison(game, left, right, labels=MODES):
    before, after = mode_summary(left), mode_summary(right)
    reasons = []
    for mode, summary in zip(labels, (before, after)):
        if not summary["measured"]:
            reasons.append(f"{mode} has no usable FPS measurement.")
        elif summary["seconds"] < MIN_SECONDS:
            reasons.append(f"{mode} has less than five measured minutes.")
    change = None if reasons else {
        metric: 100 * (after[metric] / before[metric] - 1) for metric in ("average_fps", "low1_fps")
        if before[metric] is not None and after[metric] is not None
    }
    return {"game": game, "labels": labels, "before": before, "after": after, "complete": not reasons,
            "reasons": reasons, "change_percent": change, "recommendations": recommendations(before, after, change)}


def session_label(row):
    start, key = row[:2]
    if start:
        try:
            return f"{datetime.fromtimestamp(start):%Y-%m-%d %H:%M} (#{key})"
        except (OSError, ValueError, OverflowError):
            pass
    return f"Session #{key}"


def game_comparisons(game, modes):
    profiles = comparison(game, *(modes.get(mode, []) for mode in MODES))
    profiles["title"] = "Baseline vs Gaming · all saved measurements"
    pairs = []
    for mode, rows in modes.items():
        runs = sorted(row for row in rows if row[2] is not None)
        for earlier, later in zip(runs, runs[1:]):
            pair = comparison(game, [earlier], [later], ("Before", "After"))
            pair["title"] = f"{mode} · {session_label(earlier)} → {session_label(later)}"
            pairs.append((later[:2], pair))
    options = [pair for _, pair in sorted(pairs, reverse=True)]
    options.insert(0 if profiles["complete"] else len(options), profiles)
    primary = options.pop(0)
    primary["alternatives"] = options
    return primary


def read_history(database):
    """Use SQLite's read-only connection without initializing, migrating or trimming history."""
    result = {"games": [], "limited": False, "skipped": 0, "error": None}
    groups = {}
    try:
        if not database.is_file():
            return result
        with ExitStack() as stack:
            # Hold the same Windows file pins as Timeline through SQLite close.
            uri = timeline210._history_uri(stack, database.absolute())
            con = stack.enter_context(closing(sqlite3.connect(uri, uri=True, timeout=2)))
            db_safety.check_version(con)
            # Read size from the record header. Decode TEXT inside the per-row guard.
            con.text_factory = bytes
            rows = con.execute(
                "SELECT id, CASE WHEN octet_length(data) <= ? THEN data END "
                "FROM sessions ORDER BY id DESC LIMIT ?", (MAX_RECORD_BYTES, HISTORY_LIMIT + 1)
            )
            for index, (key, payload) in enumerate(rows):
                if index == HISTORY_LIMIT:
                    result["limited"] = True
                    break
                try:
                    record = json.loads(payload.decode("utf-8")) if isinstance(payload, bytes) else None
                except (ValueError, RecursionError):
                    record = None
                if not isinstance(record, dict):
                    result["skipped"] += 1
                    continue
                mode = record.get("profile")
                if mode not in MODES:
                    continue
                fps = record.get("fps")
                fps = fps if isinstance(fps, dict) else {}
                captured = game_name(fps.get("game"))
                game = captured or game_name(record.get("game"))
                if game:
                    heat = record.get("heat")
                    heat = heat if isinstance(heat, dict) else {}
                    hot = any(positive(heat.get(k), 5e9) and heat[k] >= 30
                              for k in ("gpu_slow_s", "cpu_slow_s"))
                    reading = measurement(fps) if captured or "game" not in fps else None
                    start = record.get("start")
                    if not positive(start, 253402300799):
                        start = 0
                    groups.setdefault(game, {}).setdefault(mode, []).append((start, key, reading, hot))
    except (OSError, sqlite3.Error, ValueError):
        result["error"] = "Game session history could not be read. Close this window and try again."
        return result
    result["games"] = [game_comparisons(game, modes) for game, modes in sorted(groups.items())]
    return result
