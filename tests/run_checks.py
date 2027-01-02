"""Local and CI smoke suite. Each test gets a fresh, independent Lanes profile."""
import argparse, json, re, os, sys, tempfile, subprocess, time
from pathlib import Path

src = Path(__file__).resolve().parents[1]
tests = ["frame_pacing","file_power","toolbox_pdf","clipboard_history","window_layouts","window_placement","image_viewer","archive_reader","archive_queue","archive_policy","quick_search","vpn_relays","vpn_public","vpn_windows","vpn_retry","vpn_panel","faceit_guard","hid_guard","curve_guard","change","hz_page","phone_refusal","download_guard","rest","release_assets","game_handoff","db_safety","backup_schedule","signed_update","faults","storeone","weather","shots","screen_words","recorder","filer","convert","apphub", "torrents", "phone", "aihelp", "proxies", "hardening", "kinds", "papers", "office", "filekit","nextup","activity_mouse","upgrade","paths","explorer","validation","sessions","driver_tray","firmware_audio","rules","integration","desktop","power","hardware","portable","devices","local","media","modes","machine","universal","controls","quick","security","mousedpi","mousecurve","monitors","modelook","now","hardware_controls","mouse_prog","audio_dsp","gpu_vendors","native_cleanup","audit_faults","speed_line","window","wired","old_fixes","ai_manager","spectrum","installer","tobin","finder","fetch","ramkeep","winapps","filedl","tune","boxes","tidy","cli","appreport","pages","reddit","siteview","speed","speed_bench","speed_page","browserlink","engine_faults","more_faults","next_faults","busy_faults","busy_pages","lanes_pages","switches","transfer","light"]
tests.extend(["keep_file", "disks", "papers_edge", "home_cpu", "idle_metrics", "idle_layouts", "startup_delay", "startup_launch"])
tests.extend(["game210", "recovery210", "health210", "devices210", "privacy210",
              "meeting210", "timeline210", "replace210", "workspace210", "rules210"])
tests.extend(["studio220", "profiles220", "recovery220", "health220", "devices220",
              "workspace220", "replace220", "timeline220", "alerts220", "performance220", "playback_gate"])
# These tests locate the sources themselves. unittest.main() treats extra arguments as test names.
standalone = {"file_power_journal": "file_power_journal_test.py", "pdf_destination": "pdf_destination_test.py", "mode_exit_recovery": "mode_exit_recovery.py", "upgrade_recovery": "upgrade_recovery_test.py"}
standalone.update(upgrade_evidence="upgrade_evidence_test.py", packaged_pdf="packaged_pdf_test.py")
tests.extend(standalone)
tests.extend(["bundle_report", "runner_policy", "startup_restore"])
tests.extend(["pdf_forms","pdf_editor","pdf_save_bridge","instagram","presentation","pdf_compare","idle_gates"])
tests.extend(["writing_assistant", "writing_style", "speech_dictation", "recording", "recording_input", "write_bridge"])
tests.extend(["replay_bridge", "replay_lifecycle", "replay", "media_crop"])
tests.extend(["edit_menu", "startup_upgrade_trial"])
# Older stand-in suites that read this PC (battery report, event log, installed apps): local runs only.
if "--all" in sys.argv:
    tests+=["apps","battery","clean","fps","hogs","panel","pc","pctab","rawaccel_built_in","recover","results","storage","taskman","taskman2","vibease","vibrance"]
parser = argparse.ArgumentParser(allow_abbrev=False)
parser.add_argument("--all", action="store_true", help="include local PC checks")
parser.add_argument("--strict", action="store_true", help="treat any reported skip as a failure")
parser.add_argument("--hosted", action="store_true", help="allow only named Windows capability omissions in strict CI")
parser.add_argument("--report", type=Path, help="new summary file, without test output")
parser.add_argument("suites", nargs="*")
options = parser.parse_args()
if any(not re.fullmatch(r"[A-Za-z0-9_]+", name) for name in options.suites):
    parser.error("Invalid suite name")
tests = options.suites or tests
if not tests or len(set(tests)) != len(tests):
    parser.error("Empty or duplicate suite list")
if options.report and options.report.exists():
    parser.error("Choose a fresh report path")
strict = options.strict or os.environ.get("LANES_STRICT_CHECKS") == "1"
if options.hosted and not strict:
    parser.error("--hosted requires --strict")
# Optional Windows components may be absent on hosted images. Never hide a
# missing codec toolchain, skipped suite outside this list or generic skip.
optional = {
    ("office", "SKIP this PC has no Office"),
    ("convert", "SKIP HEIC: this Windows can't make one to test with"),
    ("finder", "SKIP reading scans: this Windows has no text recognition"),
    ("recording", "SKIP en-US speech recognizer unavailable"),
    ("recording", "SKIP synthesis unavailable"),
} if options.hosted else set()
results = []
failed=[]
for name in tests:
    with tempfile.TemporaryDirectory(prefix="lanes-suite-",ignore_cleanup_errors=True) as tmp:
        root=Path(tmp).resolve()  # GitHub's temp folder has a short name (RUNNER~1)
        path=src/"tests"/standalone.get(name, name+"_test.py")
        args=[str(root/"scratch")] if name=="security" else [str(src),str(root/"scratch")]
        if name in standalone:
            args=[]
        env={**os.environ,"LANES_HOME":str(root/"profile"),"LANES_DB":str(root/"profile"/"lanes.db"),"PYTHONUTF8":"1"}
        env.pop("PYTHONOPTIMIZE", None)  # child suites depend on assertions
        if strict:
            env["LANES_STRICT_CHECKS"] = "1"
        timeout=315 if name in ("busy_pc","kinds","speed") else 150
        if "LANES_CHECK_END" in env:
            timeout=min(timeout, max(0, float(env["LANES_CHECK_END"])-time.monotonic()))
            if not timeout:
                sys.exit("Load check deadline reached.")
        try:
            r=subprocess.run([sys.executable,"-B",str(path),*args],cwd=root,env=env,capture_output=True,timeout=timeout)
            output,code=(r.stdout+b"\n"+r.stderr).decode("utf8","replace"),r.returncode
        except subprocess.TimeoutExpired as exc:  # a hung suite fails; the suites after it still run
            output,code=((exc.stdout or b"")+b"\n"+(exc.stderr or b"")).decode("utf8","replace")+f"\nTIMED OUT after {timeout:g} s",1
        # A successful process can omit checks on hardware or optional tools.
        omitted = [line for line in output.splitlines()
                   if re.search(r"^\s*SKIP(?:PED)?\b|^\s*OK \(.*\bskipped=[1-9]|\b[1-9]\d* skipped\b", line, re.I)]
        failures = [line for line in output.splitlines()
                    if not re.fullmatch(r"\s*failed 0 of [1-9]\d*\s*", line, re.I)
                    and re.search(r"^\s*FAIL(?:ED)?\b|\b[1-9]\d* failed\b", line, re.I)]
        for line in omitted:
            print(f"{name} | {line.strip()}", flush=True)
        if name=="busy_pc" and not code:
            print(output)
        required_skips = [line for line in omitted if (name, line.strip()) not in optional]
        if code or (strict and required_skips) or failures:
            failed.append(name)
            print("\n".join(failures))  # the cut below can drop them
            print(output if name=="busy_pc" else output[-6000:] if name=="phone" else output[-1800:])
        results.append(dict(name=name, exit_code=code, skipped_lines=len(omitted), required_skips=len(required_skips), passed=name not in failed))
        print(name,"FAILED" if name in failed else "passed with skips" if omitted else "passed",flush=True)
if options.report:
    version = re.search(r'^VERSION = "([0-9.]+)"', (src/"lanes_app.pyw").read_text("utf8"), re.M)[1]
    with options.report.open("x", encoding="utf8") as stream:
        json.dump(dict(version=version, strict=strict, hosted=options.hosted, scope="selected" if options.suites else
                       "all" if options.all else "standard", total=len(results), failed=len(failed),
                       results=results), stream, indent=2)
if failed:
    sys.exit("Failed tests: "+", ".join(failed))


