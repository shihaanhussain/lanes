"""Exercise actual lifecycle routes with a fake recorder. No frames or real tray icon."""
import os
from pathlib import Path
import runpy
import sys
import tempfile
from unittest.mock import Mock, patch

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root), str(root / "audio_vendor")]
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    os.environ.update(LANES_HOME=tmp, LANES_DB=str(Path(tmp)/"replay.db"), LOCALAPPDATA=tmp, APPDATA=tmp)
    engine = Mock()
    engine.busy.return_value = False
    with patch.dict(sys.modules, replay=engine):
        api = runpy.run_path(str(root/"lanes_app.pyw"))["API"]
    g = api.replay_start.__globals__
    api.write_cancel = Mock()
    api._window = Mock()
    g["TRAY"] = []
    g["log_crash"] = Mock()
    g["hide_window"]()
    api._window.minimize.assert_called_once()
    api.write_cancel.assert_called_once()
    engine.stop.assert_not_called()

    # A modal confirmation may still be pending when the window disappears.
    prior = api._replay_epoch
    with api._replay_lock:
        g["stop_private_inputs"]()
    assert prior is not api._replay_epoch
    engine.stop.assert_called_once()
    engine.busy.return_value = True
    assert g["page_busy"]()
    api._replay_until = 500
    g["stop_private_inputs"]()
    assert api._replay_until == 0
    assert engine.stop.call_count == 2

    # Tray callback must only stop recording, never initiate a capture.
    import pystray
    # Exercise the pinned Win32 serializer without starting a tray or loading Pillow.
    with patch.dict(sys.modules, PIL=None):
        probe = pystray.Icon("test", g["_tray_artwork"]())
        try:
            probe._assert_icon_handle()
            assert probe._icon_handle
        finally:
            probe._release_icon()
    with patch.object(pystray, "Icon"), patch.object(g["threading"], "Thread"):
        g["tray_thread"]()
        from io import BytesIO
        icon = pystray.Icon.call_args.args[1]
        with BytesIO() as stream:
            icon.save(stream, format="ICO")
            assert stream.getvalue() == g["ICON"].read_bytes()
        bad = Path(tmp) / "broken.ico"
        bad.write_bytes(b"bad")
        with patch.dict(g, ICON=bad):
            with g["_tray_artwork"]() as fallback:
                assert fallback.size == (64, 64)
            with patch.dict(g, LOGO=bad), g["_tray_artwork"]() as plain:
                assert plain.getpixel((0, 0)) == (62, 99, 221)
        menu = pystray.Icon.call_args.args[-1]
        item = next(item for item in menu.items if item.text == "Stop instant replay")
        assert item.visible
        item(None)
        engine.busy.return_value = False
        assert not item.visible
    assert engine.stop.call_count == 3
    engine.busy.return_value = True
    engine.stop.side_effect = RuntimeError("simulated cancellation failure")
    g["stop_private_inputs"]()
    engine.shutdown.assert_called_once()
    assert api.write_cancel.call_count == 4
    engine.start.assert_not_called()
    print("PASS replay privacy, pending consent, tray stop and fallback termination")
