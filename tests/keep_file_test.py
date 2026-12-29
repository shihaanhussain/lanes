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
sys.path.insert(0, str(src))
import cleaner
import store
import tobin

assert store.DB.is_relative_to(scratch.parent), "Run with tests/run_checks.py."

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
assert cleaner.is_kept(chosen) and not cleaner.is_kept(neighbor)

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

# Duplicate concurrent requests produce a single list entry.
with ThreadPoolExecutor(max_workers=2) as pool:
    assert sorted(pool.map(tobin.keep_file, [str(neighbor)] * 2)) == ["", "It's already on the list."]
tobin.keep_remove(os.path.realpath(neighbor))
tobin.keep_remove(entry)
assert tobin.keep_list() == [str(old)]
assert not tobin.kept(chosen) and chosen.read_text(encoding="utf8") == "keep"
print("PASS Native picker bridge, exact-file protection, refusal, concurrent add, and removal")
