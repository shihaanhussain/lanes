"""Wait for a test child to finish starting, using a marker unique to that launch."""
import time


def wait_ready(child, marker, timeout=15):
    end = time.monotonic() + timeout
    while child.poll() is None:
        if marker.exists():
            return
        left = end - time.monotonic()
        if left <= 0:
            raise TimeoutError("The test child didn't become ready.")
        time.sleep(min(.05, left))
    raise RuntimeError(f"The test child exited during startup ({child.returncode}).")
