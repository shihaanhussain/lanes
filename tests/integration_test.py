"""Emulated Windows endpoints, per-game overrides and multi-adapter queue tests."""
from pathlib import Path
import sys, unittest, threading, time
from types import SimpleNamespace as NS
from unittest.mock import patch,Mock
sys.path.insert(0,sys.argv[1])
import graphics_cards as cards, endpoint_tools as audio, thermal_panel as therm
import graphics_pref as prefs, store, controls, ai_launch, lanes, psutil
from contextlib import nullcontext

class Volume:
    def __init__(self):
        self.levels=[-2,0]
        self.fail=False
    def Count(self):return len(self.levels)
    def Range(self,i):return (-10,6,0.5)
    def Read(self,i):return self.levels[i]
    def Write(self,i,v,context):
        if self.fail and i==1: raise OSError()
        self.levels[i]=v

class Tests(unittest.TestCase):
    def test_driver(self):
        v=Volume()
        for value in (100,True,1.1):
            with self.assertRaises(ValueError):audio.set_band(v,[value,0],[-2,0])
        v.fail=True
        with self.assertRaises(OSError):audio.set_band(v,[1,1],[-2,0])
        self.assertEqual(v.levels,[-2,0])
        v.fail=False
        audio.set_band(v,[2,2],[-2,0])
        with self.assertRaises(ValueError):audio.set_band(v,[1,1],[-2,0])
        self.assertEqual(v.levels,[2,2])

    def test_tone_undo(self):
        import win_audio
        v=Volume()
        speakers=NS(id="one",FriendlyName="speaker",_dev=None)
        A=NS(GetSpeakers=lambda:speakers)
        with patch.object(audio.sound_modes,"audio",return_value=nullcontext(A)),patch.object(win_audio,"tone_controls",return_value={"Bass":(5,v)}):
            result=audio.tone()
            uid=result["device"]
            applied=audio.tone(uid,"Bass",2,False,[-2,0])
            self.assertTrue(applied["rows"]["Bass"]["undo"])
            speakers.id="two"
            with self.assertRaises(ValueError):audio.tone(uid,"Bass",None,True,[2,2])
            speakers.id="one"
            self.assertFalse(audio.tone(uid,"Bass",None,True,[2,2])["rows"]["Bass"]["undo"])
            self.assertEqual(v.levels,[-2,0])

    def test_identity(self):
        self.assertTrue(audio.classic_adapter(r"\\?\BTHENUM#abc"))
        self.assertFalse(audio.classic_adapter(r"\\?\USB#Audio_BTHENUM#abc"))
        self.assertFalse(audio.classic_adapter("BTHENUM"))
        with patch.object(audio,"lookup",return_value=None):
            with self.assertRaises(ValueError):audio.bluetooth("gone","auto")
        with self.assertRaises(ValueError):audio.bluetooth("x","unknown")

    def test_retry_cutoff(self):
        stop=Mock(is_set=lambda:False)
        audio._watch["x"]=stop
        with patch.object(audio,"lookup",return_value=({"connected":False},"id")),patch.object(audio,"connect",return_value=False) as attempt:
            audio.watch("x",stop)
            self.assertEqual(attempt.call_count,5)
            self.assertEqual(stop.wait.call_count,4)
            self.assertNotIn("x",audio._watch)
        event=threading.Event()
        audio._watch["x"]=event
        audio.cancel_all()
        self.assertTrue(event.is_set())

    def test_connection_verification(self):
        import win_audio
        A=Mock()
        endpoint=dict(key="one",connected=False)
        with patch.object(audio.sound_modes,"audio",return_value=nullcontext(A)),patch.object(audio,"endpoints",return_value=[(endpoint,"a")]),patch.object(win_audio,"request_reconnect") as request,patch.object(audio,"lookup",return_value=(endpoint,"a")) as lookup,patch.object(audio.time,"sleep"):
            self.assertFalse(audio.connect("one"))
            self.assertEqual(lookup.call_count,6)
            lookup.return_value=({"connected":True},"a")
            self.assertTrue(audio.connect("one"))
            with self.assertRaises(ValueError):audio.connect("wrong")
            self.assertEqual(request.call_count,2)

    def test_memory(self):
        targets=[dict(luid=f"0x00000000_0x0000000{i}",identity=name,total=size) for i,(name,size) in enumerate([("AMD",8),("Intel",2),("NVIDIA",16)])]
        keys=["luid_"+t["luid"]+"_phys_0" for t in targets]
        stats=dict(engine={"pid_1_"+keys[0]+"_eng_2_engtype_3D":65,"pid_2_"+keys[0]+"_eng_2_engtype_3D":30,
                           keys[1]+"_eng_2_engtype_3D":12},vram={keys[0]:3*2**30,keys[1]:2**30})
        a,b,c=cards.combine(targets,stats)
        self.assertEqual((a["free"],a["load"],b["free"],b["load"]),(5,95,1,12))
        self.assertIsNone(c["free"])
        targets[2]["identity"]="AMD"
        self.assertFalse(cards.combine(targets,stats)[0]["selectable"])
        stats["vram"][keys[1]+"_duplicate"]=1
        self.assertIsNone(cards.combine(targets,stats)[1]["used"])

    def test_queue_gpu(self):
        ident="1002:0001:00000000"
        q=[dict(kind="AI",created=1,video_gb=4,adapter=ident),dict(kind="CPU",created=2)]
        with patch.object(cards,"available",return_value=dict(name="AMD",total=8,free=5)) as get,patch.object(lanes,"submit") as submit:
            ai_launch.queue(dict(key="custom",exe=sys.executable,adapter=ident,video=5))
            self.assertEqual(submit.call_args.kwargs["adapter"],ident)
            r=lanes.video_reservations([dict(adapter="other",started=time.time(),video_gb=3),dict(adapter=ident,started=time.time()-40,video_gb=6)])
            self.assertIs(lanes.pick(q,100,False,{},pending_video=r),q[0])
            for k in (ident,""):
                self.assertIs(lanes.pick(q,100,False,{},pending_video={k:2}),q[1])
            get.return_value=None
            self.assertIs(lanes.pick(q,100,False,{}),q[1])
            with self.assertRaises(ValueError):ai_launch.queue(dict(key="custom",exe=sys.executable,adapter=ident,video=1))
        job=dict(q[0],id="t",cmd=["a"])
        self.assertTrue(lanes._job_ok(job))
        self.assertFalse(lanes._job_ok(dict(job,adapter="unknown")))

    def test_keyboard(self):
        with patch.object(therm,"supported",return_value=True),patch.object(therm.system_tools,"ps",return_value=1) as w:
            for old,new in [(1,1),(2,1),(True,0),(1,-1)]:
                with self.assertRaises(ValueError):therm.switch_light(old,new)
            w.assert_not_called()
            self.assertEqual(therm.read_light(),1)
            with self.assertRaises(RuntimeError):therm.switch_light(1,0)
            therm.switch_light(0,1)
            w.return_value=2
            self.assertIsNone(therm.read_light())

    def test_task_cleanup(self):
        import task_cleanup as task
        enabled=dict(enabled=True,name="Example",exe="x",digest="v1")
        disabled=dict(enabled,enabled=False,digest="v2")
        changed=dict(disabled,digest="different")
        with patch.object(task,"eligible",return_value=True),patch.object(task.system_tools,"ps") as ps:
            ps.side_effect=[[enabled],disabled,[disabled]]
            result=task.manage(task.token(enabled))
            self.assertFalse(result[0]["enabled"])
            ps.side_effect=[[changed]]
            with self.assertRaises(ValueError):task.manage(task.token(disabled))
            ps.side_effect=[[disabled],enabled,[enabled]]
            result=task.manage(task.token(disabled))
            self.assertTrue(result[0]["enabled"])
            ps.side_effect=[[disabled]]
            self.assertEqual(task.manage(),[])
        self.assertFalse(task.eligible(dict(enabled,exe=r"C:\\Windows\\system32\\test.exe")))
        self.assertFalse(task.eligible(dict(enabled,name="folder/name")))

    def test_armed_session(self):
        from contextlib import ExitStack
        current={"tester.exe":[3]}
        ticks=[current,current,current,{}]
        rules=[("c:/games/tester.exe","capture"),("c:/games/tester.exe","capture"),
               ("c:/games/tester.exe","light"),None]
        gaming=dict(lanes.DEFAULT_PROFILES["Gaming"],auto_games=False,measure=False,trigger=["unrelated.exe"])
        with ExitStack() as st:
            def replace(obj,name,**values):
                return st.enter_context(patch.object(obj,name,**values))
            for name,value in [("mode_changed",None),("pause",{}),("mouse",None),("resume",set()),
                    ("game_mouse",None),("named_pids",set()),("restore_priority",None),("queue_read",[]),
                    ("profiles",{"Gaming":gaming}),("save",None),("load",{}),("auto_games",[])]:
                replace(lanes,name,return_value=value)
            st.enter_context(patch.object(lanes,"ACTIVE","Gaming"))
            st.enter_context(patch.object(lanes,"ONE_MATCH",True))
            replace(lanes,"by_name",side_effect=ticks)
            replace(prefs,"match",side_effect=rules)
            stopper=replace(lanes,"STOP")
            stopper.is_set.side_effect=[False,False,False,False,True]
            errors=replace(lanes,"log")
            apply=replace(lanes.tweaks,"apply")
            undo=replace(lanes.tweaks,"undo",return_value=[])
            sessions=replace(store,"add_session")
            lanes.loop([],set(),{},{})
            errors.assert_not_called()
            self.assertEqual([x.args[0]["power"] for x in apply.call_args_list],[True,False])
            self.assertEqual(undo.call_count,2)
            self.assertEqual([x.args[0]["game_rule"] for x in sessions.call_args_list],["capture","light"])
            self.assertIsNone(lanes.ACTIVE)

    def test_game_rules(self):
        original=lanes.DEFAULT_PROFILES["Gaming"]
        self.assertTrue(prefs.tune(original,"capture")["power"])
        self.assertFalse(prefs.tune(original,"capture")["pause"])
        self.assertFalse(prefs.tune(original,"light")["power"])
        self.assertTrue(original["power"])
        path=r"c:\games\tester.exe"
        store.put("game_rules",{path:"capture"})
        with patch.object(psutil,"Process") as proc:
            proc.return_value.exe.return_value=r"C:\Other\tester.exe"
            self.assertIsNone(prefs.match({"tester.exe":[3]}))
            proc.return_value.exe.return_value=path.upper()
            self.assertEqual(prefs.match({"tester.exe":[3]}),(path,"capture"))
            proc.side_effect=psutil.AccessDenied(3)
            self.assertIsNone(prefs.match({"tester.exe":[3]}))
        self.assertFalse(controls.Controls().game_rules(path))

unittest.main(argv=sys.argv[:1])
