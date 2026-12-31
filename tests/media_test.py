import sys, asyncio, tempfile, os, unittest
from unittest.mock import AsyncMock, Mock, patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
scratch=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["LANES_HOME"]=scratch.name
import quick

class Playback(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.s=Mock(source_app_user_model_id="demo")
        info=self.s.get_playback_info.return_value
        info.playback_status.name="PLAYING"
        info.controls.is_next_enabled=False
        info.controls.is_previous_enabled=True
        info.controls.is_pause_enabled=True
        self.s.try_pause_async=AsyncMock(return_value=True)
        self.s.try_get_media_properties_async=AsyncMock(return_value=None)

    async def test_empty(self):
        self.assertFalse((await quick.media_session(None))["available"])

    async def test_disappearing_session_during_read(self):
        manager = Mock()
        manager.get_current_session.return_value = self.s
        invalid = OSError("Invalid pointer")
        invalid.winerror = -2147467261
        request = AsyncMock(side_effect=[invalid, invalid, manager, manager, manager])
        control = Mock(GlobalSystemMediaTransportControlsSessionManager=Mock(request_async=request))
        with patch.dict(sys.modules, {"winrt.windows.media.control": control}):
            self.assertEqual(await quick.media(), {"available":False})
            self.assertIsNone(await quick.media_art(quick.token("demo")))
            self.s.try_get_media_properties_async.side_effect = [invalid, invalid, None]
            self.assertEqual(await quick.media(), {"available":False})
            self.assertIsNone(await quick.media_art(quick.token("demo")))
            self.assertTrue((await quick.media())["available"])
        self.assertEqual(request.await_count, 5)
        self.s.try_pause_async.assert_not_awaited()

    async def test_command_error_not_retried_or_reported_as_success(self):
        manager = Mock()
        manager.get_current_session.return_value = self.s
        request = AsyncMock(return_value=manager)
        self.s.try_pause_async.side_effect = OSError("Invalid pointer")
        control = Mock(GlobalSystemMediaTransportControlsSessionManager=Mock(request_async=request))
        with patch.dict(sys.modules, {"winrt.windows.media.control": control}):
            with self.assertRaises(OSError):
                await quick.media("pause", quick.token("demo"))
        request.assert_awaited_once()
        self.s.try_pause_async.assert_awaited_once()

    async def test_commands(self):
        result=await quick.media_session(self.s)
        self.assertEqual(result["actions"],["previous","pause"])
        await quick.media_session(self.s,"pause",result["source"])
        self.s.try_pause_async.assert_awaited_once()

    async def test_stale_and_unsupported(self):
        for key,source in [("next",quick.token("demo")),("pause","another"),("record",quick.token("demo"))]:
            with self.assertRaises(ValueError):
                await quick.media_session(self.s,key,source)
        self.s.try_pause_async.assert_not_awaited()

    async def test_picture(self):  # only real pictures reach the page, whatever the player calls them
        self.assertTrue(quick.picture_url(b"\x89PNG\r\n\x1a\n1").startswith("data:image/png;base64,"))
        self.assertTrue(quick.picture_url(b"\xff\xd8\xff1").startswith("data:image/jpeg;base64,"))
        self.assertTrue(quick.picture_url(b"RIFF1234WEBP").startswith("data:image/webp;base64,"))
        for data in (b"", b"<svg onload=alert(1)>", b"RIFF1234WAVE"):
            self.assertIsNone(quick.picture_url(data))

if __name__=="__main__":
    unittest.main(argv=sys.argv[:1])
