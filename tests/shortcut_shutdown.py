"""Shortcut callbacks delayed across Quit. Never launch a thread or access the desktop."""
import ast
from pathlib import Path
import threading
from types import SimpleNamespace
from unittest.mock import Mock


def run():
    path = Path(__file__).resolve().parents[1] / "lanes_app.pyw"
    tree = ast.parse(path.read_text("utf8"))
    tree.body = [fn for cls in tree.body if isinstance(cls, ast.ClassDef)
                 for fn in cls.body if isinstance(fn, ast.FunctionDef)
                 and fn.name in {"shot_key", "grab"}]
    assert sorted(fn.name for fn in tree.body) == ["grab", "shot_key"]
    methods = compile(tree, str(path), "exec")
    url = "https://example.invalid/synthetic"
    for action in ("shot", "page", "copied"):
        for timing in ("normal", "before", "during", "finished"):
            jobs = []
            lock = threading.Lock()
            quitting = [False]

            def schedule(*, target, **kwargs):
                return SimpleNamespace(start=lambda: jobs.append(target))

            def read(*args):
                if timing == "during":
                    assert lock.acquire(blocking=False)
                return False if action == "shot" else (url, None)

            api, recorder, links = Mock(), Mock(), Mock()
            api.shots_take.return_value = {}
            source = recorder.stop if action == "shot" else getattr(links, action)
            source.side_effect = read
            env = dict(QUITTING=quitting, _exit_lock=lock, threading=SimpleNamespace(Thread=schedule),
                       ctypes=Mock(), recorder=recorder, browserlink=links,
                       add_link=Mock(return_value=None), tell=Mock(), show_window=Mock())
            exec(methods, env)
            if action == "shot":
                env["shot_key"](api)
            else:
                env["grab"](api, action)
            assert len(jobs) == 1
            if timing == "before":
                assert lock.acquire(blocking=False)
            if timing == "finished":
                quitting[0] = True
            jobs.pop()()
            if timing == "normal":
                source.assert_called_once()
                if action == "shot":
                    api.shots_take.assert_called_once_with("area", ours=False)
                else:
                    env["add_link"].assert_called_once_with(url)
                continue
            if timing == "during":
                source.assert_called_once()
                assert lock.locked()
            else:
                source.assert_not_called()
            api.shots_take.assert_not_called()
            env["add_link"].assert_not_called()
            env["show_window"].assert_not_called()
            env["tell"].assert_not_called()
    print("PASS 12 scheduled capture, page and clipboard callbacks around shutdown")


if __name__ == "__main__":
    run()
