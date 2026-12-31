"""Local and CI smoke suite. Each test gets a fresh, independent Lanes profile."""
import os, sys, tempfile, subprocess, time
from pathlib import Path

src = Path(__file__).resolve().parents[1]
tests = ["frame_pacing","file_power","toolbox_pdf","clipboard_history","window_layouts","window_placement","image_viewer","archive_reader","archive_queue","archive_policy","quick_search","vpn_relays","vpn_public","vpn_windows","vpn_retry","vpn_panel","faceit_guard","hid_guard","curve_guard","change","hz_page","phone_refusal","download_guard","rest","release_assets","game_handoff","db_safety","backup_schedule","signed_update","faults","storeone","weather","shots","screen_words","recorder","filer","convert","apphub", "torrents", "phone", "aihelp", "proxies", "hardening", "kinds", "papers", "office", "filekit","nextup","activity_mouse","upgrade","paths","explorer","validation","sessions","driver_tray","firmware_audio","rules","integration","desktop","power","hardware","portable","devices","local","media","modes","machine","universal","controls","quick","security","mousedpi","mousecurve","monitors","modelook","now","hardware_controls","mouse_prog","audio_dsp","gpu_vendors","native_cleanup","audit_faults","speed_line","window","wired","old_fixes","ai_manager","spectrum","installer","tobin","finder","fetch","ramkeep","winapps","filedl","tune","boxes","tidy","cli","appreport","pages","reddit","siteview","speed","speed_bench","speed_page","browserlink","engine_faults","more_faults","next_faults","busy_faults","busy_pages","lanes_pages","switches","transfer","light"]
tests.extend(["keep_file", "disks", "home_cpu"])
tests.extend(["game210", "recovery210", "health210", "devices210", "privacy210",
              "meeting210", "timeline210", "replace210", "workspace210", "rules210"])
tests.extend(["studio220", "profiles220", "recovery220", "health220", "devices220",
              "workspace220", "replace220", "timeline220", "alerts220", "performance220"])
# These tests locate the sources themselves. unittest.main() treats extra arguments as test names.
standalone = {"mode_exit_recovery": "mode_exit_recovery.py", "upgrade_recovery": "upgrade_recovery_test.py"}
tests.extend(standalone)
# Older stand-in suites that read this PC (battery report, event log, installed apps): local runs only.
if "--all" in sys.argv:
    tests+=["apps","battery","clean","fps","hogs","panel","pc","pctab","rawaccel_built_in","recover","results","storage","taskman","taskman2","vibease","vibrance"]
tests=[a for a in sys.argv[1:] if not a.startswith("-")] or tests  # names given: only those
failed=[]
for name in tests:
    with tempfile.TemporaryDirectory(prefix="lanes-suite-",ignore_cleanup_errors=True) as tmp:
        root=Path(tmp).resolve()  # GitHub's temp folder has a short name (RUNNER~1)
        path=src/"tests"/standalone.get(name, name+"_test.py")
        args=[str(root/"scratch")] if name=="security" else [str(src),str(root/"scratch")]
        if name in standalone:
            args=[]
        env={**os.environ,"LANES_HOME":str(root/"profile"),"LANES_DB":str(root/"profile"/"lanes.db"),"PYTHONUTF8":"1"}
        timeout=315 if name in ("busy_pc","kinds","speed") else 150
        if "LANES_CHECK_END" in env:
            timeout=min(timeout, max(0, float(env["LANES_CHECK_END"])-time.monotonic()))
            if not timeout:
                sys.exit("Load check deadline reached.")
        try:
            r=subprocess.run([sys.executable,"-B",str(path),*args],cwd=root,env=env,capture_output=True,timeout=timeout)
            output,code=(r.stdout+r.stderr).decode("utf8","replace"),r.returncode
        except subprocess.TimeoutExpired as exc:  # a hung suite fails; the suites after it still run
            output,code=((exc.stdout or b"")+(exc.stderr or b"")).decode("utf8","replace")+f"\nTIMED OUT after {timeout:g} s",1
        if name=="busy_pc" and not code:
            print(output)
        if code or any(line.startswith("FAIL") for line in output.splitlines()):
            failed.append(name)
            print("\n".join(line for line in output.splitlines() if line.startswith("FAIL")))  # the cut below can drop them
            print(output if name=="busy_pc" else output[-6000:] if name=="phone" else output[-1800:])
        print(name,"FAILED" if name in failed else "passed",flush=True)
if failed:
    sys.exit("Failed tests: "+", ".join(failed))


