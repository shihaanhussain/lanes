"""Local consent for early tray release."""
import store


def release_early():
    return store.get(store.PERFORMANCE220_RELEASE) is True


def set_release_early(enabled):
    if type(enabled) is not bool:
        raise ValueError("Choose on or off.")
    store.put(store.PERFORMANCE220_RELEASE, enabled)
    return enabled
