"""Exercise the two pages with a fake bridge and no browser profile."""
import ast, json, subprocess, sys, threading, time
from pathlib import Path
from unittest.mock import patch

src = Path(sys.argv[1])
sys.path.insert(0, str(src))
import aihelp, store

api = ast.parse((src / "lanes_app.pyw").read_text(encoding="utf8"))
args = {f.name: len(f.args.args) - 1 for f in ast.walk(api) if isinstance(f, ast.FunctionDef)
        and f.name.startswith(("ai_", "px_"))}
control = aihelp.Control(None, lambda: False, lambda q: None)
store.put("ai_apps", [{"id": "editor", "name": "Editor", "lanes": {k: a[2] for k, a in aihelp.ACTIONS.items()}}])
store.put("ai_on", True)
state = control.state()
assert state["on"] and len(state["apps"]) == 1 and not state["ask"]
w = {"event": threading.Event(), "until": time.monotonic() + 60}
control.waits["new"] = w
assert not control.answer("old", True)
assert control.answer("new", False) and not control.answer("new", True) and not w["yes"]
w.update(event=threading.Event(), until=time.monotonic() - 1)
assert not control.answer("new", True)
control._changed()
assert w["closed"] and not control.answer("new", True)
assert control.lane("editor", "tidy", "yes")
with patch.object(control, "switch", return_value=""):
    assert not control.lane("editor", "search", "no")
    assert not control.connect("", "Second app")
    assert not control.forget("second-app")

subprocess.run(["node", str(src / "tests/lanes_pages.js")],
               input=json.dumps([args, state]).encode(), check=True)
