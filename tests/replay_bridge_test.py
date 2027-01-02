"""Exercise consent and expiry without opening a dialog or recording."""
import os
from pathlib import Path
import runpy
import sys
import tempfile
from unittest.mock import Mock, patch

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root), str(root / "audio_vendor")]
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    os.environ.update(LANES_HOME=tmp, LANES_DB=str(Path(tmp)/"test.db"), LOCALAPPDATA=tmp, APPDATA=tmp)
    fake = Mock()
    fake.status.return_value = fake.stop.return_value = {"active": False}
    fake.start.return_value = {"active": True}
    fake.busy.return_value = False
    with patch.dict(sys.modules, replay=fake):
        api = runpy.run_path(str(root/"lanes_app.pyw"))["API"]
    g = api.replay_start.__globals__
    api._window = Mock()
    api._window.native.Handle.ToInt64.return_value = 1
    api._editor_visible = Mock(return_value=True)
    dialog = Mock(return_value=7)
    g["in_game"] = Mock(return_value=False)
    g["tray_refresh"] = Mock(side_effect=RuntimeError)
    with patch.object(g["ctypes"].windll.user32, "MessageBoxW", dialog):
        assert api.replay_start(True)["why"]
        assert api.replay_start(121)["why"]
        assert api.replay_start(15, "ultra")["why"]
        dialog.assert_not_called()
        assert api.replay_start(15)["why"]
        fake.start.assert_not_called()
        assert dialog.call_args.args[3] & 0x100
        dialog.return_value = 6
        assert api.replay_start(30, "high")["active"]
        assert "1080p, 30 fps" in dialog.call_args.args[1]
        assert fake.start.call_args.args[2] == "high"
        allowed = fake.start.call_args.args[1]
        assert allowed()
        fake.busy.return_value = True
        with patch.object(g["recorder"], "start") as rec:
            assert api.rec_start("area")
            rec.assert_not_called()
        api._editor_visible.return_value = False
        assert not allowed() and api.replay_save(5)["why"]
        fake.save.assert_not_called()
        api._editor_visible.return_value = True
        api._replay_until = 0
        api.replay_status(True)
        assert not allowed()
        fake.busy.return_value = False
        dialog.side_effect = lambda *_: (api.replay_stop(), 6)[1]
        assert api.replay_start(60)["why"]
        fake.start.assert_called_once()
        assert not allowed()
        dialog.side_effect = None
        dialog.return_value = 7
        assert api.replay_start(120)["why"]
        assert "120 seconds" in dialog.call_args.args[1]
        fake.start.assert_called_once()
        dialog.return_value = 6
        assert api.replay_start(120)["active"]
        assert fake.start.call_args.args[0] == 120
        assert api.replay_save(121)["why"]
        fake.save.assert_not_called()
        api.replay_save(120)
        fake.save.assert_called_once_with(120)
        api.replay_stop()
print("PASS replay consent, cancellation, expiry, visibility and mutual exclusion")
