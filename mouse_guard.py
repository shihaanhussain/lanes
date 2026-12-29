"""Fresh, read-only Windows process check at each mouse mutation boundary."""
FACEIT_NO = "FACEIT is running. Lanes will leave the mouse unchanged."
UNKNOWN = "Could not verify whether FACEIT is running. Mouse changes are paused."


class Blocked(RuntimeError):
    """Do not modify hardware or discard an outstanding restore."""


def check():
    import lanes
    try:
        snapshot = lanes._snapshot()
        if not isinstance(snapshot, dict) or not snapshot:
            raise Blocked(UNKNOWN)
        named = False
        for pid, entry in snapshot.items():
            if type(pid) is not int or pid < 0 or not isinstance(entry, (tuple, list)) or not entry:
                raise Blocked(UNKNOWN)
            name = entry[0]
            if not isinstance(name, str) or (pid and not name.strip()):
                raise Blocked(UNKNOWN)
            if name.casefold().startswith("faceit"):
                raise Blocked(FACEIT_NO)
            named |= bool(name)
        if not named:
            raise Blocked(UNKNOWN)
    except Blocked:
        raise
    except Exception as exc:
        raise Blocked(UNKNOWN) from exc


def blocked():
    try:
        check()
    except Blocked:
        return True
    return False
