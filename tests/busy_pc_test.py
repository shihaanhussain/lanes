"""py -B tests/run_checks.py busy_pc. Five passes with headless helpers and bounded CPU load."""
import os, subprocess, sys, time
from pathlib import Path
from child_ready import wait_ready

src = Path(sys.argv[1]).resolve()
suites = ["busy_faults", "busy_pages", "next_faults", "switches"]
count = min(2, (os.process_cpu_count() or 1) // 2)
if not count:
    sys.exit("At least two available processors are needed for the load check.")

# The common deadline also stops the burners if this test is interrupted.
deadline = time.monotonic() + 270
burn = """
import sys, time
from pathlib import Path
end = float(sys.argv[1])
Path(sys.argv[2]).touch()
while time.monotonic() < end:
    sum(range(20000))
"""
children = []
try:
    for i in range(count):
        marker = Path.cwd() / f"busy-{i}"
        child = subprocess.Popen([sys.executable, "-B", "-S", "-c", burn, str(deadline), str(marker)],
                                 stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        children.append(child)
        wait_ready(child, marker)
    env = dict(os.environ, LANES_TEST_HEADLESS="1", LANES_CHECK_END=str(deadline))
    started = time.monotonic()
    for i in range(5):
        print(f"Pass {i+1}/5 with {count} load workers at {time.monotonic()-started:.1f}s", flush=True)
        subprocess.run([sys.executable, "-B", "tests/run_checks.py", *suites], cwd=src, env=env, check=True)
        if time.monotonic() >= deadline or any(p.poll() is not None for p in children):
            sys.exit("The load did not last through all five passes.")
finally:
    for p in children:
        if p.poll() is None:
            p.kill()
    for p in children:
        p.wait(5)
print("All five passes completed and load workers exited.")
