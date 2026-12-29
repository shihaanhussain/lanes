"""Emulated Windows endpoints, per-game overrides and multi-adapter queue tests."""
from pathlib import Path
import sys, unittest, time
from types import SimpleNamespace as NS
from unittest.mock import call,patch,Mock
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
        with patch.object(audio,"radio_off",return_value=False),patch.object(audio,"lookup",return_value=None) as lookup:
            with self.assertRaises(ValueError):
                audio.bluetooth("f"*24,"auto")
            for key,action in [("x","auto"),("f"*25,"stop"),("0"*24,"unknown"),("0"*24,None)]:
                with self.assertRaises(ValueError):
                    audio.bluetooth(key,action)
            lookup.assert_called_once_with("f"*24)

    def test_retry_cutoff(self):
        # Both an absent endpoint and a failed driver request consume one check.
        key="1"*24
        for current in (None,({"connected":False},"id")):
            with self.subTest(current=current):
                stop=Mock(is_set=lambda:False,wait=Mock(return_value=False))
                session=audio.Reconnect("Headset",stop)
                with patch.dict(audio._watch,{key:session}),patch.object(audio,"radio_off",return_value=False), \
                        patch.object(audio,"lookup",return_value=current) as read, \
                        patch.object(audio,"connect",return_value=False) as attempt:
                    audio.watch(key,session)
                    self.assertEqual(read.call_args_list,[call(key)]*5)
                    self.assertEqual(attempt.call_args_list,[call(key,stop)]*5 if current else [])
                    self.assertEqual(stop.wait.call_args_list,[call(n) for n in (30,60,90,120)])
                    self.assertNotIn(key,audio._watch)

    def test_retry_original_endpoint_after_it_returns(self):
        key="2"*24
        stop=Mock(is_set=lambda:False)
        stop.wait.side_effect=[False,False,True]
        session=audio.Reconnect("Headset",stop)
        with patch.dict(audio._watch,{key:session}),patch.object(audio,"radio_off",return_value=False), \
                patch.object(audio,"lookup",side_effect=[None,({"connected":False},"id"),None]), \
                patch.object(audio,"connect",return_value=True) as attempt:
            audio.watch(key,session)
            attempt.assert_called_once_with(key,stop)
            self.assertEqual(stop.wait.call_args_list,[call(n) for n in (30,25,30)])
            self.assertNotIn(key,audio._watch)

    def test_retry_does_no_work_when_cancelled_or_radio_is_off(self):
        key="3"*24
        with patch.object(audio,"radio_off",return_value=True) as radio, \
                patch.object(audio,"lookup") as lookup,patch.object(audio,"connect") as attempt:
            session=audio.Reconnect("Headset")
            with patch.dict(audio._watch,{key:session}):
                audio.cancel_all()
                self.assertTrue(session.stop.is_set())
                audio.watch(key,session)
                radio.assert_not_called()
            with patch.dict(audio._watch,{key:audio.Reconnect("Headset")}):
                audio.watch(key,audio._watch[key])
                self.assertNotIn(key,audio._watch)
            lookup.assert_not_called()
            attempt.assert_not_called()

    def test_stalled_lookup_cannot_delay_stop_or_resurrect_a_cancelled_watcher(self):
        import threading
        first,second="1"*24,"2"*24
        previous=audio.Reconnect("Speaker")
        entered,release=threading.Event(),threading.Event()
        def stalled(key):
            entered.set()
            release.wait(3)
            return ({"name":"Headset"},"adapter")
        with patch.dict(audio._watch,{first:previous},clear=True),patch.dict(audio._starting,{},clear=True), \
                patch.object(audio,"radio_off",return_value=False),patch.object(audio,"lookup",stalled), \
                patch.object(audio.sound_modes,"audio",return_value=nullcontext(None)), \
                patch.object(audio,"endpoints",return_value=[]),patch.object(audio,"watch") as worker:
            start=threading.Thread(target=audio.bluetooth,args=(second,"auto"))
            stop=threading.Thread(target=audio.bluetooth,args=(first,"stop"))
            start.start()
            try:
                self.assertTrue(entered.wait(2))
                stop.start()
                self.assertTrue(previous.stop.wait(1))
                audio.cancel_all()
            finally:
                release.set()
                start.join(3)
                if stop.ident: stop.join(3)
            worker.assert_not_called()
            self.assertFalse(audio._watch)
            self.assertFalse(audio._starting)

    def test_failed_inventory_is_atomic_when_last_other_watcher_exits(self):
        first,second="a"*24,"b"*24
        sessions={first:audio.Reconnect("Speaker"),second:audio.Reconnect("Headset")}
        class ExitAfterInventoryLock:
            def __enter__(self):
                pass
            def __exit__(self,*args):
                if self.failed:
                    audio._watch.pop(second,None)
            failed=False
        lock=ExitAfterInventoryLock()
        def offline(_):
            lock.failed=True
            raise OSError
        with patch.dict(audio._watch,sessions,clear=True), patch.object(audio,"_lock",lock),                 patch.object(audio.sound_modes,"audio",return_value=nullcontext(None)),                 patch.object(audio,"endpoints",side_effect=offline):
            rows=audio.bluetooth(first,"stop")
            self.assertTrue(sessions[first].stop.is_set())
            self.assertFalse(audio._watch)
            self.assertEqual(rows,[dict(key=second,name="Headset",connected=None,auto=True)])
            self.assertIsNone(audio.bluetooth(second,"stop"))

    def test_missing_endpoint_can_be_stopped_from_quick_controls(self):
        key="4"*24
        visible={"key":key,"name":"Headset","connected":False}
        api=controls.Controls()
        with patch.object(audio.sound_modes,"audio",return_value=nullcontext(None)), \
                patch.object(audio,"endpoints",return_value=[(visible,"adapter")]) as endpoints, \
                patch.object(audio,"radio_off",return_value=False),patch.object(audio.threading,"Thread") as thread:
            self.addCleanup(audio.cancel_all)
            self.assertEqual(api.classic_audio(),[dict(visible,auto=False)])
            thread.assert_not_called()
            self.assertEqual(api.classic_audio(key,"auto"),[dict(visible,auto=True)])
            session=audio._watch[key]
            self.assertEqual(api.classic_audio(key,"auto"),[dict(visible,auto=True)])
            thread.return_value.start.assert_called_once()
            endpoints.return_value=[]
            self.assertEqual(api.classic_audio(),[dict(visible,connected=None,auto=True)])
            endpoints.side_effect=OSError
            self.assertEqual(api.classic_audio(),[dict(visible,connected=None,auto=True)])
            self.assertIsNone(api.classic_audio(key,"stop"))
            self.assertTrue(session.stop.is_set())
            self.assertNotIn(key,audio._watch)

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
