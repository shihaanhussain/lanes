"""Screen text recognition with a drawn desktop, mocked Tk, and a fake OCR process."""
import base64
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageTk

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import boxes
import lanelook
import shots
import tkinter as tk


class ScreenWordsTests(unittest.TestCase):
    def test_enter_reads_only_the_monitor_under_the_pointer(self):
        self.run_picker("<Return>", (0, 0, 80, 60), pointer=(-35, 20))
        self.run_picker("<Return>", (80, 0, 160, 60), pointer=(0, 20))

    def test_click_reads_only_the_window(self):
        self.run_picker("<ButtonRelease-1>", (20, 5, 70, 30))

    def test_escape_skips_recognition(self):
        self.run_picker("<Escape>", None)

    def run_picker(self, event, crop, pointer=(-35, 20)):
        def monitor_at(x, y):
            self.assertTrue(-80 <= x < 80 and 0 <= y < 60)
            return (-80, 0, 0, 60, 1) if x < 0 else (0, 0, 80, 60, 2)

        screen = Image.new("RGB", (160, 60), "red")
        screen.paste("blue", (80, 0, 160, 60))
        # The window under the pointer is smaller than its monitor.
        windows = [(-60, 5, -10, 30, 1)]
        root, base, dim, tip = Mock(), Mock(), Mock(), Mock()
        tip.winfo_reqwidth.return_value = 40
        tip.winfo_reqheight.return_value = 15
        expected_text = "<b>sample</b>\nsecond line"
        with (
            patch.object(shots, "grab") as grab,
            patch.object(shots, "pointer", return_value=pointer),
            patch.object(shots, "monitor", side_effect=monitor_at) as monitor,
            patch.object(shots, "scale_at", return_value=1),
            patch.object(shots, "front"),
            patch.object(shots, "aware"),
            patch.object(boxes, "hidden_root", return_value=root),
            patch.object(lanelook, "fonts", return_value=("Fake font",)),
            patch.object(tk, "Toplevel", side_effect=[base, dim, tip]),
            patch.object(tk, "Canvas"),
            patch.object(tk, "Label") as label,
            patch.object(ImageTk, "PhotoImage"),
            patch.object(shots, "save_png") as save,
            patch.object(shots, "copy_text") as copy,
            patch.object(shots.subprocess, "run",
                         return_value=Mock(stdout=json.dumps(expected_text).encode("utf-8"))) as ocr,
            patch.object(sys, "stdin", Mock(readline=lambda: '{"do":"words","out":""}')),
            patch.object(sys, "stdout", Mock()) as output,
        ):
            picker = shots.Picker("words", "", (screen, -80, 0, windows))
            keys = {call.args[0]: call.args[1] for call in dim.bind.call_args_list}
            self.assertIn("Enter", label.call_args.kwargs["text"])
            def interact():
                if event == "<ButtonRelease-1>":
                    keys["<ButtonPress-1>"](None)
                monitor.reset_mock()  # Ignore the hover hint's initial placement.
                keys[event](None)
                if event == "<Return>":
                    monitor.assert_called_once_with(*pointer)

            root.mainloop.side_effect = interact
            with patch.object(shots, "Picker", return_value=picker):
                shots.worker_main()
            root.destroy.assert_called_once()
            grab.assert_not_called()
            save.assert_not_called()
            copy.assert_not_called()
            answer = json.loads(output.write.call_args_list[0].args[0])
            if crop is None:
                ocr.assert_not_called()
                self.assertEqual(answer, {})
                return
            ocr.assert_called_once()
            png = base64.b64decode(ocr.call_args.kwargs["input"].strip(), validate=True)
            with Image.open(io.BytesIO(png)) as image:
                expected = screen.crop(crop)
                self.assertEqual(image.size, expected.size)
                self.assertEqual(image.tobytes(), expected.tobytes())
            self.assertEqual(answer, {"words": expected_text})

    def test_game_guard_prevents_even_starting_the_picker(self):
        with patch.object(shots, "busy", [lambda: True]), patch.object(shots, "_spawn") as spawn:
            self.assertIn("game", shots.pick("words")["error"])
        spawn.assert_not_called()


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
