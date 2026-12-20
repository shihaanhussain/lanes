"""No persisted driver edits, task deletion or system settings on the test machine."""
import sys,unittest,tempfile,hashlib,base64
from pathlib import Path
from unittest.mock import patch,Mock
from types import SimpleNamespace as NS
from contextlib import nullcontext
sys.path.insert(0,sys.argv[1])
import lanes,store,quick,task_cleanup as tasks,sound_modes as audio,nvidia_caps as caps

class Tests(unittest.TestCase):
    def setUp(self):
        for key in ("nvidia_caps","cap_pending","paused_orphan_tasks"):store.delete(key)

    def test_native_layout(self):
        self.assertEqual([caps.c.sizeof(x) for x in [caps.App,caps.Profile,caps.Setting]],[12296,4116,12320])

    def test_frame_limit(self):
        path=r"C:\Programs\Demo.exe"
        current=dict(app="demo.exe",profile="Demo",fps=None,default=True,location=3)
        capped=dict(current,fps=90,default=False,location=0)
        with patch.object(caps.graphics_pref,"preference",return_value=dict(path=path)),patch.object(caps,"snapshot",return_value=current) as read,patch.object(caps,"update",return_value=capped) as change:
            v=caps.control(path)
            for val in [True,19,1234,-1,"90"]:
                with self.assertRaises(ValueError):caps.control(path,v["token"],val)
            with self.assertRaises(ValueError):caps.control(path,"wrong",90)
            change.assert_not_called()
            applied=caps.control(path,v["token"],90)
            self.assertTrue(applied["undo"])
            read.return_value=dict(capped,fps=120)
            with self.assertRaises(ValueError):caps.control(path,applied["token"],undo=True)
            read.return_value=capped
            change.return_value=current
            self.assertFalse(caps.control(path,applied["token"],undo=True)["undo"])
            change.assert_called_with(path,capped,None)

    def test_reject_shared(self):
        def fake(code,h,*args):
            if code==0xeee566b2:
                args[1][0]=33
                args[2].contents.name="demo.exe"
            elif code==0x61cd6fd6:
                p=args[1].contents
                p.name="Demo"
                p.apps=2
            else:args[0][0]=11
        with self.assertRaisesRegex(ValueError,"Shared"):
            caps.resolve(fake,None,r"C:\Games\demo.exe")

    def test_taskbar(self):
        with patch.object(quick,"bar_message",side_effect=[2,3,3]) as m:
            self.assertTrue(quick.taskbar(False))
            self.assertEqual(m.call_args_list[1].args,(3,))
        with patch.object(quick,"bar_message",return_value=1) as m:
            with self.assertRaises(ValueError):quick.taskbar(False)
            m.assert_called_once_with()

    def test_quick_volume(self):
        vol=NS(level=.26,GetMute=lambda:False)
        vol.GetMasterVolume=lambda:vol.level
        vol.SetMasterVolume=lambda v,_:setattr(vol,"level",v)
        with patch.object(audio,"audio",return_value=nullcontext(None)),patch.object(audio,"sessions",return_value=[("a","audio",vol)]):
            self.assertEqual(audio.quick_sessions("a",26,45)[0]["volume"],45)
            for args in [("a",26,60),("b",45,60),("a",45,101)]:
                with self.assertRaises(ValueError):audio.quick_sessions(*args)
            self.assertEqual(vol.level,.45)

    def test_task_archive(self):
        xml='<?xml version="1.0" encoding="UTF-16"?><Task/>'
        digest=base64.b64encode(hashlib.sha256(xml.encode()).digest()).decode()
        row=dict(name="Trial",exe="absent.exe",digest=digest,enabled=False)
        token=tasks.token(row)
        with tempfile.TemporaryDirectory() as d,patch.object(lanes,"HOME",Path(d)),patch.object(tasks,"scan",return_value={token:row}),patch.object(tasks,"eligible",return_value=True),patch.object(tasks.system_tools,"ps") as ps:
            with self.assertRaises(ValueError):tasks.remove_disabled(token)
            ps.assert_not_called()
            store.put("paused_orphan_tasks",{"Trial":token})
            ps.return_value=dict(name="Trial",xml=xml+"!")
            with self.assertRaises(RuntimeError):tasks.remove_disabled(token)
            self.assertEqual(ps.call_count,1)
            ps.side_effect=[dict(name="Trial",xml=xml),dict(removed=True)]
            backup=Path(tasks.remove_disabled(token))
            self.assertEqual(backup.read_text(encoding="utf-16"),xml)
            self.assertFalse(store.get("paused_orphan_tasks"))
            self.assertEqual(ps.call_args.args[0],tasks.REMOVE)

unittest.main(argv=sys.argv[:1])
