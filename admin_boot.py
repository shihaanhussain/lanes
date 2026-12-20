"""Entry point of the protected "Lanes Admin" helper when Lanes runs from source.

The scheduled task runs  <Program Files>\\Lanes Admin\\py\\pythonw.exe -I -B <...>\\app\\admin_boot.py --admin
Both folders are copies only an administrator can change. -I keeps Python from reading environment variables,
the user's site-packages or the current folder, so nothing outside these two folders is loaded.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import tweaks  # noqa: E402


def main(argv):
    if "--admin" in argv:
        tweaks.admin_run()
    elif "--clean" in argv:
        import cleaner
        cleaner.run_job(tweaks.HOME)
    elif "--fps" in argv and argv.index("--fps") + 1 < len(argv):
        tweaks.fps_capture(argv[argv.index("--fps") + 1])


if __name__ == "__main__":
    main(sys.argv)
