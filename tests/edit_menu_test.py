"""Regression tests for the Windows WebView2 editing menu policy."""
import ctypes as ct
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from edit_menu_real import JobAccounting, ORIGIN, URL, fixture_assets, run_worker, temporary_profile, wait_for_job
from tray_page import TrayPage, _edit_menu_requested, _filter_edit_menu


HOME = "http://127.0.0.1:43210/index.html"


class Items(list):
    Count = property(len)
    RemoveAt = list.__delitem__


class Event(list):
    def __iadd__(self, handler):
        self.append(handler)
        return self


def request(commands, **target):
    return NS(Handled=False, MenuItems=Items(NS(Name=name, IsEnabled=enabled) for name, enabled in commands),
              ContextMenuTarget=NS(**({"IsEditable": True, "IsRequestedForMainFrame": True,
                                       "PageUri": HOME, "FrameUri": HOME} | target)))


class EditMenuTests(unittest.TestCase):
    def test_keeps_only_the_original_enabled_copy_and_paste_commands(self):
        args = request([(name, True) for name in ("cut", "copy", "paste", "pasteAndMatchStyle",
                                                  "selectAll", "reload", "print", "moreTools")])
        copy, paste = args.MenuItems[1:3]
        _filter_edit_menu(HOME, args)
        self.assertFalse(args.Handled)
        self.assertEqual(len(args.MenuItems), 2)
        self.assertIs(args.MenuItems[0], copy)
        self.assertIs(args.MenuItems[1], paste)

    def test_respects_native_copy_protection_and_unavailable_commands(self):
        for commands, expected in [([("copy", False), ("paste", True)], ["paste"]),
                                   ([("copy", True), ("paste", False)], ["copy"]),
                                   ([("copy", False), ("paste", False)], [])]:
            with self.subTest(commands=commands):
                args = request(commands)
                _filter_edit_menu(HOME, args)
                self.assertEqual([item.Name for item in args.MenuItems], expected)
                self.assertEqual(args.Handled, not expected)

    def test_suppresses_menus_outside_editable_fields_on_the_app_page(self):
        for target in [{"IsEditable": False}, {"IsRequestedForMainFrame": False},
                       {"FrameUri": "http://127.0.0.1:43210/other.html#downloads"},
                       {"PageUri": "https://example.invalid/index.html#downloads"}, {"FrameUri": None},
                       {"PageUri": HOME + "?other#downloads", "FrameUri": HOME + "?other#downloads"}]:
            with self.subTest(target=target):
                args = request([("copy", True), ("paste", True)], **target)
                _filter_edit_menu(HOME, args)
                self.assertTrue(args.Handled)

    def test_allows_a_fragment_change_in_the_main_document(self):
        docs = {"PageUri": HOME + "#downloads", "FrameUri": HOME + "#downloads"}
        args = request([("copy", True), ("paste", True)], **docs)
        _filter_edit_menu(HOME, args)
        self.assertFalse(args.Handled)
        self.assertEqual([item.Name for item in args.MenuItems], ["copy", "paste"])

    def test_verified_top_click_preserves_enabled_commands_with_false_frame_flag(self):
        args = request([("copy", True), ("paste", True)], IsRequestedForMainFrame=False)
        original_items = args.MenuItems[:]
        _filter_edit_menu(HOME, args, top_click=True)
        self.assertFalse(args.Handled)
        self.assertEqual(args.MenuItems, original_items)
        self.assertIs(args.MenuItems[1], original_items[1])

    def test_installs_on_initial_recreated_and_already_initialized_controls(self):
        def make_core():
            return NS(ContextMenuRequested=Event(), Settings=NS(AreDefaultContextMenusEnabled=False))

        class Browser:
            def __init__(self, form, window, user_data_folder):
                self.user_data_folder = user_data_folder
                self.webview = NS(CoreWebView2InitializationCompleted=Event(), CoreWebView2=None)

        form = NS()
        form.browser = Browser(form, None, "test")
        form.webview = form.browser.webview
        window = NS(native=form, real_url=HOME, events=NS(before_show=Event()))
        page = TrayPage(window, lambda: False, self.fail, auto=False, edit_menu=True)
        page._ui = lambda fn: fn(form)
        original = form.webview
        window.events.before_show[0]()
        for reopened in (False, True):
            if reopened:
                window.real_url = "https://example.invalid/index.html"
                page._open()
                self.assertIsNot(form.webview, original)
            control = form.webview
            core = control.CoreWebView2 = make_core()
            ready, = control.CoreWebView2InitializationCompleted
            ready(control, NS(IsSuccess=False))
            self.assertFalse(core.Settings.AreDefaultContextMenusEnabled)
            ready(control, NS(IsSuccess=True))
            self.assertTrue(core.Settings.AreDefaultContextMenusEnabled)
            handler, = core.ContextMenuRequested
            args = request([("copy", True)])
            handler(core, args)
            self.assertFalse(args.Handled)
            args = request([("copy", True)], PageUri=window.real_url + "?other")
            handler(core, args)
            self.assertTrue(args.Handled)

        core = make_core()
        control = NS(CoreWebView2InitializationCompleted=Event(), CoreWebView2=core)
        page._install_edit_menu(control)
        self.assertTrue(core.Settings.AreDefaultContextMenusEnabled)
        self.assertEqual(len(core.ContextMenuRequested), 1)

    def test_false_main_frame_flag_requires_live_top_document_confirmation(self):
        # Identical metadata can come from an ordinary top-level field or a
        # same-URL sandboxed frame already present when the handler is installed.
        for result, expected in [("true", [("copy", True), ("paste", True)]), ("false", []), (None, [])]:
            with self.subTest(result=result):
                args = request([("copy", True), ("paste", True)], IsRequestedForMainFrame=False)
                args.Location = NS(X=20, Y=40)
                deferral = Mock()
                args.GetDeferral = Mock(return_value=deferral)
                task = NS(IsCompleted=result is not None, IsFaulted=False, IsCanceled=False, Result=result)
                core = NS(ExecuteScriptAsync=Mock(return_value=task))
                timer = Mock()
                timer.Tick = Event()
                with (patch.dict(sys.modules, {"System.Windows.Forms": NS(Timer=lambda: timer)}),
                      patch("tray_page.time.monotonic", side_effect=[0, 1])):
                    _edit_menu_requested(HOME, core, args)
                    finish, = timer.Tick
                    self.assertTrue(args.Handled)
                    finish(None, None)
                core.ExecuteScriptAsync.assert_called_once_with(
                    f'window.lanesConfirmEditMenu?.("{HOME}", 20, 40) === true')
                self.assertEqual(args.Handled, not expected)
                if expected:
                    self.assertEqual([(item.Name, item.IsEnabled) for item in args.MenuItems], expected)
                timer.Dispose.assert_called_once()
                deferral.Complete.assert_called_once()

    def test_virtual_assets_only_include_fixture_files(self):
        assets = fixture_assets()
        kind, index = assets[URL]
        self.assertEqual(kind, "text/html; charset=utf-8")
        self.assertIn(b'id="dl-url"', index)
        self.assertIn(b"'frame ready'", index)
        self.assertIn(f"{ORIGIN}/app.js", assets)
        self.assertTrue(all(uri.startswith(ORIGIN + "/") for uri in assets))
        self.assertNotIn(f"{ORIGIN}/../lanes_app.pyw", assets)

    def test_worker_ignores_inherited_profile_and_rejects_direct_launch(self):
        script = Path(__file__).with_name("edit_menu_real.py")
        with tempfile.TemporaryDirectory() as tmp:
            existing = Path(tmp) / "existing"
            existing.mkdir()
            sentinel = existing / "sentinel"
            sentinel.write_text("keep", encoding="ascii")
            env = {"WEBVIEW2_USER_DATA_FOLDER": str(existing), "WEBVIEW2_BROWSER_EXECUTABLE_FOLDER": str(existing)}
            result = subprocess.run([sys.executable, "-B", str(script), "--worker"], input=b"start\n",
                                    env=os.environ | env, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 2)
            self.assertIn(b"unrecognized arguments: --worker", result.stderr)

            pipe = MagicMock()
            pipe.poll.return_value = True
            pipe.recv_bytes.return_value = b"start"
            fresh = Path(tmp) / "fixture"
            with patch.dict(os.environ, env), patch("edit_menu_real.exercise_webview") as exercise:
                run_worker(pipe, fresh, False)
                exercise.assert_called_once_with(str(fresh), False)
                self.assertEqual(os.environ["WEBVIEW2_USER_DATA_FOLDER"], str(fresh))
                self.assertNotIn("WEBVIEW2_BROWSER_EXECUTABLE_FOLDER", os.environ)
            self.assertEqual(list(existing.iterdir()), [sentinel])
            self.assertEqual(sentinel.read_text(encoding="ascii"), "keep")

    def test_job_cleanup_waits_for_webview_children(self):
        counts = iter((2, 1, 0))

        def query(_job, _info_class, output, _size, _returned):
            ct.cast(output, ct.POINTER(JobAccounting)).contents.active_processes = next(counts)
            return True

        kernel = NS(QueryInformationJobObject=Mock(side_effect=query))
        wait_for_job(kernel, None)
        self.assertEqual(kernel.QueryInformationJobObject.call_count, 3)

    def test_profile_cleanup_retries_locks_and_preserves_original_timeout(self):
        import shutil
        remove = shutil.rmtree
        def locked_once(path):
            if cleanup.call_count == 1:
                raise PermissionError("busy")
            remove(path)

        with patch("edit_menu_real.shutil.rmtree", side_effect=locked_once) as cleanup:
            with self.assertRaisesRegex(AssertionError, "job timeout"):
                with temporary_profile() as profile:
                    raise AssertionError("job timeout")
        self.assertEqual(cleanup.call_count, 2)
        self.assertFalse(profile.exists())

        with tempfile.TemporaryDirectory() as tmp:
            with (patch("edit_menu_real.tempfile.mkdtemp", return_value=tmp),
                  patch("edit_menu_real.shutil.rmtree", side_effect=PermissionError("busy")),
                  patch("edit_menu_real.time.monotonic", side_effect=[0, 9]),
                  patch("sys.stderr") as stderr):
                with self.assertRaisesRegex(AssertionError, "job timeout"):
                    with temporary_profile():
                        raise AssertionError("job timeout")
                self.assertIn(tmp, stderr.write.call_args_list[0].args[0])


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
