"""The whole window in a throwaway Edge profile, with stand-ins for Windows: the faults found by hand stay fixed."""
import subprocess, sys
from pathlib import Path
sys.exit(subprocess.run(["node", str(Path(sys.argv[1]) / "tests/page_walk.mjs"), "--quick"]).returncode)
