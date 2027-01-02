"""Exercise the save bridge without displaying a real picker or reading user files."""
import base64
import os
from pathlib import Path
import runpy
import sys
import tempfile
from unittest.mock import Mock, patch

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root), str(root / "audio_vendor")]
import pdf_editor

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    base = Path(tmp)
    os.environ.update(LANES_HOME=tmp, LANES_DB=str(base/"test.db"), LOCALAPPDATA=tmp, APPDATA=tmp)
    api = runpy.run_path(str(root/"lanes_app.pyw"))["API"]
    window = api._window = Mock()
    api._editor_visible = Mock(return_value=True)
    picker = window.create_file_dialog
    raw = b"%PDF-1.7\n%%EOF"
    data = base64.b64encode(raw).decode("ascii")
    destination = base/"output.pdf"
    def prepare():
        with patch.object(pdf_editor, "run", return_value={"data": data}):
            return api.pdf_editor("fill", {}, "input")["ticket"]

    assert api.pdf_save_copy(data)["expired"]
    def clear_during_preview(*args):
        api.pdf_editor("discard", {"ticket": active}, "")
        return {"image": "preview"}
    active = prepare()
    with patch.object(pdf_editor, "run", side_effect=clear_during_preview):
        assert api.pdf_editor("preview", {}, "")["image"]
    assert api.pdf_save_copy(data)["expired"]
    stale = prepare()
    ticket = prepare()
    api.pdf_editor("discard", {"ticket": stale}, "")
    for bad in [data + "A", "é", None, 3, "X" * 11184813]:
        assert api.pdf_save_copy(bad)["expired"]
    picker.assert_not_called()
    api._editor_visible.side_effect = [True, False]
    picker.return_value = [str(destination)]
    assert api.pdf_save_copy(data) == {"saved": False}
    assert not destination.exists()
    api._editor_visible.side_effect = None
    api.pdf_editor("discard", {"ticket": ticket}, "")
    assert api.pdf_save_copy(data)["expired"]
    prepare()
    with patch.object(pdf_editor, "run", return_value={"error": "Bad PDF"}):
        api.pdf_editor("inspect", {}, "")
    assert api.pdf_save_copy(data)["expired"]
    prepare()
    token = prepare()
    def cleared(*args, **kwargs):
        api.pdf_editor("discard", {"ticket": token}, "")
        return str(destination)
    picker.side_effect = cleared
    assert api.pdf_save_copy(data)["expired"] and not destination.exists()
    prepare()
    def busy(*args, **kwargs):
        assert "error" in api.pdf_save_copy(data)
        return str(destination)
    picker.side_effect = busy
    assert api.pdf_save_copy(data) == {"saved": True}
    assert destination.read_bytes() == raw
    assert api.pdf_save_copy(data)["expired"]
    assert picker.call_count == 3
    print("PASS stale or changed drafts, rejected reentry, visibility and one-use native PDF save")
