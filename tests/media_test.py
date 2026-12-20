import sys, asyncio, tempfile, os, unittest
from unittest.mock import AsyncMock, Mock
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

if __name__=="__main__":
    unittest.main(argv=sys.argv[:1])
