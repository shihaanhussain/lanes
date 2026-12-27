"""Picked junctions in duplicates, storage and downloads.
Usage: py more_faults_test.py <lanes dir> <work dir>"""
import os, shutil, sys, time
from pathlib import Path

WORK = Path(sys.argv[2]).resolve() / "morefaults"
shutil.rmtree(WORK, ignore_errors=True)
WORK.mkdir(parents=True)
os.environ["LANES_HOME"] = str(WORK / "home")
os.environ["LANES_DB"] = str(WORK / "home" / "lanes.db")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import cleaner, dupes, fetch, storage, store

results = []


def check(name, ok, info=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({info})" if info != "" and not ok else ""), flush=True)


outside = WORK / "outside"
inside = WORK / "inside"
held = WORK / "held"
outside.mkdir()
inside.mkdir()
held.mkdir()
(outside / "secret.bin").write_bytes(b"from-outside" * 100)
(outside / "secret2.bin").write_bytes(b"from-outside" * 100)
(held / "own.bin").write_bytes(b"held-own" * 100)
(held / "own2.bin").write_bytes(b"held-own" * 100)
link = inside / "away"
inner = held / "away"
import _winapi
_winapi.CreateJunction(str(outside), str(link))
_winapi.CreateJunction(str(outside), str(inner))

try:
    dupes.start(str(link), 1)
    dupes_err = ""
except ValueError as e:
    dupes_err = str(e)
end = time.time() + 15
while dupes.status() and dupes.status()["running"] and time.time() < end:
    time.sleep(0.05)
got = dupes.result() or {}
paths = [f["path"] for g in got.get("groups") or [] for f in g["files"]]
check("duplicates search a picked junction", not dupes_err and any("secret" in p for p in paths), f"err={dupes_err!r} paths={paths}")

try:
    dupes.start(str(held), 1)
    dupes_err = ""
except ValueError as e:
    dupes_err = str(e)
end = time.time() + 15
while dupes.status() and dupes.status()["running"] and time.time() < end:
    time.sleep(0.05)
got = dupes.result() or {}
paths = [f["path"] for g in got.get("groups") or [] for f in g["files"]]
check("duplicates do not follow a junction inside the folder", not dupes_err and any("own.bin" in p for p in paths) and not any("secret" in p for p in paths), f"err={dupes_err!r} paths={paths}")

store_root = str(Path(str(link)))
try:
    storage.start(store_root)
    store_err = ""
except ValueError as e:
    store_err = str(e)
end = time.time() + 15
st_store = storage.status(store_root) or {}
while st_store.get("running") and time.time() < end:
    time.sleep(0.05)
    st_store = storage.status(store_root) or {}
view = storage.view(store_root) or {}
names = [k["name"] for k in view.get("items") or []]
check("storage scans a picked junction", not store_err and "secret.bin" in names, f"err={store_err!r} names={names} files={st_store.get('files')}")

held_root = str(Path(str(held)))
try:
    storage.start(held_root)
    store_err = ""
except ValueError as e:
    store_err = str(e)
end = time.time() + 15
st_store = storage.status(held_root) or {}
while st_store.get("running") and time.time() < end:
    time.sleep(0.05)
    st_store = storage.status(held_root) or {}
view = storage.view(held_root) or {}
names = [k["name"] for k in view.get("items") or []]
check("storage does not follow a junction inside the folder", not store_err and "own.bin" in names and "secret.bin" not in names, f"err={store_err!r} names={names}")

why = fetch.set_folder(str(link))
check("downloads accept a junction folder", why == "", why)
folder_now = fetch.folder()
check("downloads folder is the picked junction", os.path.normcase(os.path.abspath(folder_now)) == os.path.normcase(os.path.abspath(str(link))), folder_now)

store.put("dl_folder", str(link))
folder_now = fetch.folder()
check("a stored downloads junction is used", os.path.normcase(os.path.abspath(folder_now)) == os.path.normcase(os.path.abspath(str(link))), folder_now)

units_in = cleaner._units(str(held), {"temp": False}, time.time() + 5)
held_paths = [u[0] for u in units_in]
check("cleanup does not count files through a junction inside the folder", any(p.endswith("own.bin") for p in held_paths) and not any("secret" in p for p in held_paths), units_in)

print("failed", sum(1 for x in results if not x), "of", len(results))
sys.exit(1 if not all(results) else 0)
