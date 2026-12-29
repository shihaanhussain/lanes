"""Run the Clean file picker bridge against an isolated profile and a fake dialog."""
import ast
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

src, scratch = map(Path, sys.argv[1:])
# Establish isolation before importing the store, even under python -O.
root = Path.cwd().resolve(strict=True)
profile = root / "profile"
database = profile / "lanes.db"
if (not root.name.startswith("lanes-suite-") or scratch.resolve() != root / "scratch"
        or profile.resolve() != profile or database.resolve() != database
        or os.environ.get("LANES_HOME") != str(profile) or os.environ.get("LANES_DB") != str(database)
        or database.exists() or scratch.exists()):
    raise RuntimeError("Run with tests/run_checks.py in a fresh disposable profile.")
sys.path.insert(0, str(src))
import cleaner
import store
import tobin

if store.HOME != profile or store.DB != database:
    raise RuntimeError("Test store escaped the disposable profile.")

# Load only the bridge method so the app never starts and WebView never opens.
tree = ast.parse((src / "lanes_app.pyw").read_text(encoding="utf8"))
api = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Api")
method = next(node for node in api.body if isinstance(node, ast.FunctionDef) and node.name == "keep_pick_file")
scope = {"tobin": tobin, "CLEAN_LOCK": threading.Lock(), "CLEAN": {"running": False}}
exec(compile(ast.Module(body=[method], type_ignores=[]), str(src / "lanes_app.pyw"), "exec"), scope)
dialog = Mock(return_value=None)
host = SimpleNamespace(_window=SimpleNamespace(create_file_dialog=dialog), _keep_picker_lock=threading.Lock())
view = SimpleNamespace(FileDialog=SimpleNamespace(OPEN=object()))

chosen = scratch / "cache" / "keep & save.txt"
chosen.parent.mkdir(parents=True)
chosen.write_text("keep", encoding="utf8")
neighbor = chosen.with_name("neighbor.txt")
neighbor.write_text("ordinary", encoding="utf8")
old = scratch / "existing"
old.mkdir()
assert tobin.keep_add(str(old)) == ""

with patch.dict(sys.modules, webview=view):
    pick = lambda: scope["keep_pick_file"](host)
    with host._keep_picker_lock:
        assert pick() == "The file picker is already open."
        dialog.assert_not_called()
    assert pick() is None and tobin.keep_list() == [str(old)]
    dialog.assert_called_once_with(view.FileDialog.OPEN)
    dialog.return_value = (str(chosen), str(neighbor))
    assert pick() == "Choose one file."
    dialog.return_value = (str(chosen),)
    def start_cleanup(*args):
        assert not scope["CLEAN_LOCK"].locked()
        scope["CLEAN"]["running"] = True
        return (str(chosen),)
    dialog.side_effect = start_cleanup
    assert "current cleanup" in pick()
    dialog.reset_mock(side_effect=True)
    assert "current cleanup" in pick()
    dialog.assert_not_called()
    assert tobin.keep_list() == [str(old)]
    scope["CLEAN"]["running"] = False
    assert pick() == ""
    assert pick() == "It's already on the list."

entry = os.path.realpath(chosen)
assert tobin.keep_list() == [str(old), entry]
assert tobin.kept(chosen) and tobin.kept(chosen.parent) and not tobin.kept(neighbor)
assert "keep list" in tobin.refuse(chosen)
cleaner.set_keep(tobin.keep_list())
assert cleaner.is_kept(chosen) and cleaner.is_kept(chosen.parent) and not cleaner.is_kept(neighbor)
assert cleaner._units(str(scratch), {}, float("inf")) == []
assert [row[0] for row in cleaner._units(str(chosen.parent), {}, float("inf"))] == [str(neighbor)]

# Malformed names stop before the filesystem is touched.
with patch.object(tobin.os, "lstat", side_effect=AssertionError("invalid path reached the filesystem")):
    for value in (None, [], "x" * 32767, "relative.txt", r"\\server\share\file.txt",
                  r"\\?\C:\file.txt", r"C:file.txt", r"C:\folder\..\file.txt",
                  r"C:\folder\.\file.txt", r"C:\folder/file.txt", r"C:\file.txt:stream",
                  r"C:\folder\NUL.txt", "C:\\file.txt" + chr(0)):
        assert tobin.keep_file(value) == "Pick an existing file on a local drive."

for path in (chosen.parent, scratch / "missing.txt"):
    assert tobin.keep_file(str(path)) == "Pick an existing file on a local drive."

real_lstat = os.lstat


def linked_parent(path):
    if path == str(chosen):
        raise AssertionError("picker walked through a junction")
    if path == str(chosen.parent):
        return SimpleNamespace(st_file_attributes=tobin.REPARSE)
    return real_lstat(path)


with patch.object(tobin.os, "lstat", side_effect=linked_parent):
    assert tobin.keep_file(str(chosen)) == "Pick an existing file on a local drive."

# A newly redirected parent must be rejected, even if it is on the same drive.
seen_parent = 0
def swapped_parent(path):
    global seen_parent
    if path == str(neighbor.parent):
        seen_parent += 1
        if seen_parent > 1:
            return SimpleNamespace(st_file_attributes=tobin.REPARSE)
    return real_lstat(path)

with patch.object(tobin.os, "lstat", side_effect=swapped_parent):
    assert tobin.keep_file(str(neighbor)) == "Pick an existing file on a local drive."
assert tobin.keep_list() == [str(old), entry]

# Probe sharing during persistence without renaming, deleting, or writing.
# FILE_ADD_FILE on a directory and FILE_WRITE_DATA on a file are both 0x2.
def check_sharing(path, access, expected):
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.restype = wintypes.HANDLE
    handle = create(str(path), access, 7, None, 3, 0x02200000, None)
    if handle == wintypes.HANDLE(-1).value:
        assert not expected and ctypes.get_last_error() == 32, (path, ctypes.get_last_error())
    else:
        kernel.CloseHandle(wintypes.HANDLE(handle))
        assert expected, path

def check_at_save(path, limit):
    for item in (scratch, neighbor.parent, neighbor):
        check_sharing(item, 2, False)
        check_sharing(item, 0x10000, False)  # DELETE access only, no delete operation
    return "simulated refusal"

with patch.object(tobin, "_keep_add", side_effect=check_at_save):
    assert tobin.keep_file(str(neighbor)) == "simulated refusal"
for item in (scratch, neighbor.parent, neighbor):
    check_sharing(item, 2, True)
    check_sharing(item, 0x10000, True)

# Duplicate concurrent requests produce a single list entry.
with ThreadPoolExecutor(max_workers=2) as pool:
    assert sorted(pool.map(tobin.keep_file, [str(neighbor)] * 2)) == ["", "It's already on the list."]
tobin.keep_remove(os.path.realpath(neighbor))
tobin.keep_remove(entry)
assert tobin.keep_list() == [str(old)]
assert not tobin.kept(chosen) and chosen.read_text(encoding="utf8") == "keep"
print("PASS Native picker bridge, exact-file protection, refusal, concurrent add, and removal")
