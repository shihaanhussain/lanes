"""Run the same JS checks locally and in both Windows build workflows."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    sources = sorted((ROOT / "web").glob("*.js"))
    addon = ROOT / "browser" / "lanes-write"
    sources.extend(sorted(addon.glob("*.js")))
    sources.append(ROOT / "browser/lanes-filter/filter.js")
    sources.extend(sorted((ROOT / "browser").glob("*.js")))
    suites = sorted((ROOT / "tests").glob("*.cjs")) + [ROOT / "tests" / "file_locks_ui.mjs"]
    suites.append(addon / "tests" / "write.cjs")
    if not sources or not suites or not (ROOT / "tests/kit_catalog.cjs").is_file():
        sys.exit("Frontend files or the Toolbox catalog test are missing.")
    for script in sources + suites:
        check = ["--check"] if script.suffix == ".js" else []
        subprocess.run(["node", *check, str(script)], cwd=ROOT, check=True, timeout=120)
    print(f"PASS {len(sources)} scripts and {len(suites)} JavaScript suites")


if __name__ == "__main__":
    main()
