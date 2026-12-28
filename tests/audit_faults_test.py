"""Faults found in the check of 1.68.0, each made to happen for real with scratch files and stand-ins. Must fail on 1.68.0."""
import json, os, random, re, subprocess, sys, types
from pathlib import Path
from unittest.mock import patch
src, scratch = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
sys.path[:0] = [str(src), str(src / "build")]
assert os.environ.get("LANES_HOME") and Path(os.environ["LANES_HOME"]) != Path.home() / ".lanes", "needs a scratch LANES_HOME"
scratch.mkdir(parents=True, exist_ok=True)
import cli, native_tray as nt, store

results = []
def check(name, test):
    try: ok, why = test(), ""
    except Exception as e: ok, why = False, repr(e)[:200]
    results.append(bool(ok))
    print("PASS" if ok else "FAIL", name, why, flush=True)

def notes():
    """Every setting in the code whose name says it is there to put something back."""
    text = "\n".join(p.read_text(encoding="utf8") for p in (*src.glob("*.py"), *src.glob("*.pyw")))
    keys = set(re.findall(r'store\.put\(\s*"([a-z_]+)"', text)) | set(re.findall(r'Change\("([a-z_]+)"', text))
    return sorted(k for k in keys if re.search(r"undo|restore|previous|before|removed|override|_prev$", k))

def backup_keeps_notes():
    keys = notes()
    assert len(keys) > 20, keys
    old, new = {"was": "in the backup"}, {"was": "this PC now"}
    for k in keys: store.put(k, old)
    store.put("profiles", {"From the backup": {}})
    store.backup(scratch / "b.db")
    for k in keys[::2]: store.put(k, new)
    for k in keys[1::2]: store.delete(k)
    store.put("profiles", {"Now": {}})
    store.restore(scratch / "b.db")
    lost = [k for i, k in enumerate(keys) if store.get(k) != (None if i % 2 else new)]
    if lost: raise AssertionError(f"not protected: {lost}")
    for k in keys: store.delete(k)
    return store.get("profiles") == {"From the backup": {}}
check("2. importing a backup never touches what Undo puts back", backup_keeps_notes)

def damaged_is_kept():
    rnd = random.Random(3)
    good = json.dumps({"Gaming": {"apps": ["a.exe"]}, "Zoë 林": {}}, ensure_ascii=False)
    for i in range(60):
        f = store.DB.with_name("damaged-profiles.txt"); f.unlink(missing_ok=True)
        bad = good[:rnd.randrange(1, len(good) - 1)] if i % 2 else good.replace(rnd.choice('{":['), "\x00", 1)
        store.put("profiles", {})
        with store._db() as con: con.execute("UPDATE settings SET value=? WHERE key='profiles'", (bad,))
        assert store.get("profiles", "default") == "default"
        store.put("profiles", {"New": {}})  # what Lanes does next must not be the end of the old ones
        assert f.read_text(encoding="utf-8") == bad, bad
    return True
check("3. damaged modes are put aside, not lost (60 kinds of damage)", damaged_is_kept)

def installer():
    import install_runtime as rt
    from contextlib import ExitStack
    root = scratch / "Lanes"; app = root / "app"; app.mkdir(parents=True, exist_ok=True)
    (app / "lanes_app.pyw").write_text('VERSION = "1.0.0"\n')
    ask = subprocess.Popen([sys.executable, "-B", "-c", "import time; print(1, flush=True); time.sleep(60)", str(app / "lanes_app.pyw")], stdout=subprocess.PIPE)
    try:
        ask.stdout.readline()
        with patch.object(rt, "APP_DIR", app), patch.object(rt, "INSTALL_ROOT", root):
            seen = rt.running()
            try: rt._uninstall({}); refused = False
            except (RuntimeError, TypeError) as e: refused = "open" in str(e)
        return ask.pid in seen and refused and ask.poll() is None and (app / "lanes_app.pyw").exists()
    finally:
        ask.kill()
check("10. setup sees a really running Lanes, says so and changes nothing", installer)

def old_files():
    text = '{"Zoë 林": {"note": "gemütlich"}}'
    for i, data in enumerate((text.encode("utf-8"), text.encode("utf-8-sig"))):
        home = scratch / f"home{i}"; home.mkdir(exist_ok=True)
        (home / "profiles.json").write_bytes(data)
        env = {**os.environ, "LANES_HOME": str(home), "LANES_DB": str(home / "lanes.db"), "PYTHONUTF8": "0"}  # as on a normal PC
        out = subprocess.run([sys.executable, "-B", "-c", "import store; print(ascii(store.get('profiles')))"], cwd=src, env=env, capture_output=True, text=True, timeout=60)
        assert out.stdout.strip() == ascii(json.loads(text)), out.stdout + out.stderr[-300:]
    return True
check("7. a profiles.json saved by Notepad comes in whole, on a normal PC", old_files)

def launcher():
    home = scratch / "Zoë 林 100% & co"; (home / "app").mkdir(parents=True, exist_ok=True)
    me = home / "app" / "say.py"; me.write_text("import sys, os; print(ascii((sys.argv[1:], os.environ['LANES_HOME'])))", encoding="utf8")
    env = {**os.environ, "USERPROFILE": str(home), "PYTHONUTF8": "1"}
    with patch.dict(os.environ, USERPROFILE=str(home)):
        q = cli.cmd_path
        f = scratch / "lanes.cmd"
        f.write_text(f'@echo off\nsetlocal\nset "LANES_HOME={q(home / '.lanes')}"\n"{q(sys.executable)}" -B -s -E "{q(me)}" %*\n', encoding="oem", errors="replace", newline="\r\n")
    out = subprocess.run([str(f), "status"], env=env, capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == ascii((["status"], str(home / '.lanes'))), out.stdout + out.stderr[-300:]
    return True
check("8. the lanes command really runs for a Windows user named Zoë 林 100% & co", launcher)

def mixed_theme():
    reg = {}
    class Key:
        def __enter__(self): return self
        def __exit__(self, *a): pass
    fake = types.SimpleNamespace(HKEY_CURRENT_USER=0, REG_DWORD=4, OpenKey=lambda *a: Key(), CreateKey=lambda *a: Key(),
                                 QueryValueEx=lambda k, n: (reg[n], 4), SetValueEx=lambda k, n, z, t, v: reg.__setitem__(n, v))
    user = types.SimpleNamespace(user32=types.SimpleNamespace(SendMessageTimeoutW=lambda *a: 1))
    with patch.dict(sys.modules, winreg=fake), patch.object(nt.c, "windll", user):
        for start in ((0, 0), (0, 1), (1, 0), (1, 1)):
            for first in ("dark", "light"):
                store.delete("native_theme_undo")
                reg.update(AppsUseLightTheme=start[0], SystemUsesLightTheme=start[1])
                nt.windows_theme(first)
                if store.get("native_theme_undo"): nt.windows_theme(undo=True)
                assert (reg["AppsUseLightTheme"], reg["SystemUsesLightTheme"]) == start, (start, first, reg)
    return True
check("9. undoing light or dark gives back a mix of the two", mixed_theme)

def chained_rate():
    d = dict(width=1920, height=1080, current=60, rates=[60, 120, 144])
    with patch.object(nt, "_display_query", lambda: dict(d)), patch.object(nt, "_display_set_hz", lambda hz, save=True: d.update(current=hz)):
        store.delete("native_hz_undo")
        for hz in (144, 120):
            nt.refresh_rate(hz)
            if hasattr(nt, "RATE"): nt.refresh_rate(keep=True)
        d.update(width=2560); other = nt.refresh_rate()["undo"]; d.update(width=1920)
        nt.refresh_rate(undo=True)
    assert not other, "undo offered on another screen"
    assert d["current"] == 60, f"undo went to {d['current']} Hz"
    return True
check("9. undoing the refresh rate goes to the first rate, on the same screen only", chained_rate)
print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
