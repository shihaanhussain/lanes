"""Bounded cleanup of child processes started by Lanes."""
import json, subprocess


def end(p, timeout=3):
    if p.poll() is None:
        p.kill()
    try:
        p.wait(timeout)
    except subprocess.TimeoutExpired:
        if p.poll() is None:
            raise


def send_first(p, message):
    try:
        p.stdin.write(json.dumps(message) + "\n")
        p.stdin.flush()
    except (OSError, ValueError):
        end(p)
        raise
    return p
