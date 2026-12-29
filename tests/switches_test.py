"""Crash boundaries with fake services, devices and processes only."""
import copy, json, os, sys, threading, time, unittest
from pathlib import Path
from unittest.mock import Mock, patch
sys.path.insert(0, sys.argv[1])
import lanes as l, tweaks as t, power_policy as power, mode_devices as device
import task_cleanup as tasks, service_cleanup as services, startup, store

class Cut(BaseException):
    pass

class Switch(unittest.TestCase):
    def test_ignore_stale_helper(self):
        for frozen in (True, False):
            with patch.object(sys, "frozen", frozen, create=True), patch.object(t, "admin_ready", return_value=True), patch.object(t, "admin_old", return_value=True) as old:
                with patch.object(t, "ADMIN_Q") as queue:
                    self.assertIsNone(t.admin("purge"))
                    old.assert_called_once()
                    queue.mkdir.assert_not_called()

    def setUp(self):
        l.HOME.mkdir(exist_ok=True)
        self.enterContext(patch.object(t,"ADMIN_STATE",l.HOME/"state.json"))
        self.enterContext(patch.object(t,"ADMIN_LOG",l.HOME/"admin_log.txt"))
        self.enterContext(patch.object(l,"ON_MODE",[None]))
        self.enterContext(patch.object(l,"_MODE_IDS",{},create=True))
        self.enterContext(patch.object(l,"_TOUCHED",{}))
        self.enterContext(patch.object(l,"_MODE_PRIO",{}))
        self.enterContext(patch.object(l,"recover_panel"))
        self.enterContext(patch.object(l,"protected",return_value=False))
        self.enterContext(patch.object(l,"riot_pids",return_value=set()))
        self.enterContext(patch.object(t,"_run",side_effect=AssertionError("no Windows commands")))
        self.enterContext(patch.object(t,"admin_ready",return_value=False))
        if self._testMethodName not in ("test_queue_clock", "test_ignore_stale_helper"):
            self.enterContext(patch.object(t,"admin",return_value=None))

    def test_unconfirmed(self):
        rec={}
        with patch.multiple(t,power_get=Mock(side_effect=[("A",""),("B","")]),power_plans=lambda:{"B":"b"},power_set=lambda _:False,
                            dnd_get=Mock(side_effect=[0,2]),dnd_set=lambda _:False):
            t.apply(dict(power_plan="B",dnd=True),rec)
        self.assertEqual(set(rec),{"power","dnd"})

    def test_signed_out(self):
        rec=dict(power=dict(old="A",new="B"),dnd=dict(old=0))
        pending={}
        with patch.multiple(t,power_get=lambda:(None,None),power_set=Mock(return_value=True),
                            dnd_get=lambda:None,dnd_set=Mock(return_value=True)):
            t.undo(rec,pending)
            self.assertEqual(pending,rec)
            t.power_set.assert_not_called()
            t.dnd_set.assert_not_called()
        with patch.multiple(t,power_get=lambda:("C",""),dnd_get=lambda:1,power_set=Mock(),dnd_set=Mock()):
            self.assertFalse(t.undo(pending))
            t.power_set.assert_not_called()
            t.dnd_set.assert_not_called()

    def test_cut(self):
        for at in range(1,8):
            state=["A",0]
            notes=[]
            steps=[]
            def step():
                steps.append(True)
                if len(steps)==at:
                    raise Cut
            def put(i,v):
                state[i]=v
                step()
                return True
            rec={}
            def keep():
                notes.append(copy.deepcopy(rec))
                step()
            with patch.multiple(t,power_get=lambda:(state[0],""),power_plans=lambda:{"B":"b"},
                    power_set=lambda v:put(0,v),dnd_get=lambda:state[1],dnd_set=lambda v:put(1,v)):
                try:
                    t.apply(dict(power_plan="B",dnd=True),rec,keep)
                    t.undo(notes[-1])
                except Cut:
                    pass
                t.undo(notes[-1])
                self.assertEqual(state,["A",0],at)

    def test_service_stop_cut(self):
        t.ADMIN_STATE.unlink(missing_ok=True)
        svc=t.UPDATE_SERVICES[0]
        with patch.object(t,"_svc_running",side_effect=lambda name:name==svc),patch.object(t,"_run",side_effect=Cut):
            with self.assertRaises(Cut):
                t._admin_do(dict(t=time.time(),cmd="updates_off"))
        with patch.object(t,"_run",return_value=Mock(returncode=0)) as run:
            t._admin_do(dict(t=time.time(),cmd="updates_on"))
            run.assert_called_once_with("sc","start",svc)

    def test_torn_admin(self):
        with patch.object(t,"_svc_running",side_effect=lambda name:name==t.UPDATE_SERVICES[0]),patch.object(t,"_run",return_value=Mock(returncode=0)) as run:
            t._admin_do(dict(t=time.time(),cmd="updates_off"))
            t.ADMIN_STATE.write_text("{")
            t._admin_do(dict(t=time.time(),cmd="updates_on"))
            run.assert_called_with("sc","start",t.UPDATE_SERVICES[0])

    def test_consent_exit_code(self):
        with patch.object(t.subprocess,"run",return_value=Mock(returncode=1)) as shell:
            self.assertFalse(t._elevated("exit 1"))
            args = shell.call_args.args[0]
            self.assertTrue(Path(args[0]).is_absolute())
            self.assertIn("-Verb RunAs", args[-1])
            self.assertIn("exit $child.ExitCode", args[-1])
            self.assertFalse(any(k.upper()=="PSMODULEPATH" for k in shell.call_args.kwargs["env"]))
            shell.return_value.returncode = 0
            self.assertTrue(t._elevated("exit 0"))

    def test_private_admin_notes(self):
        import cleaner
        self.assertEqual(t.ADMIN_NOTES.parent, t.ADMIN_DIR)
        root = l.HOME / "protected"
        root.mkdir()
        old = l.HOME / "clean_job.json"
        old.write_text("untouched")
        with patch.object(t,"ADMIN_NOTES",root),patch.object(t,"ADMIN_STATE",root/"state.json"), \
                patch.object(t,"ADMIN_LOG",root/"admin_log.txt"),patch.object(t.subprocess,"Popen") as launch:
            for i in range(2):
                t._admin_do(dict(t=time.time(),cmd="clean",ids=["invalid"]))
            jobs=[c.args[0][-1] for c in launch.call_args_list]
            self.assertEqual(len(set(jobs)),2)
            self.assertTrue(t.ADMIN_LOG.is_file())
            self.assertTrue(all((root/j).is_file() for j in jobs))
            with patch.object(cleaner, "clean", return_value={}) as clean:
                cleaner.run_job(root, "../clean_job.json")
                clean.assert_not_called()
                cleaner.run_job(root,jobs[0])
                cleaner.run_job(root,jobs[0])
                clean.assert_called_once()
                self.assertTrue((root/jobs[1]).exists())
                self.assertEqual(old.read_text(),"untouched")

    def test_interrupted_queue(self):
        with patch.object(t,"ADMIN_Q",l.HOME/"queue"),patch.object(t,"ADMIN_STATE",l.HOME/"queue.json"),patch.object(t,"ADMIN_LOG",l.HOME/"queue.log"),patch.object(t,"_run") as run:
            t.ADMIN_Q.mkdir()
            ids=[f"q{n:020}-abcdef123456" for n in range(4)]
            (t.ADMIN_Q/(ids[0]+".working")).write_text('{"cmd":"purge"}')
            (t.ADMIN_Q/(ids[1]+".working")).touch()
            t._save_admin({"results":{ids[1]:{"ok":True}}})
            (t.ADMIN_Q/(ids[2]+".json")).write_text("{")
            (t.ADMIN_Q/(ids[3]+".json")).write_text(json.dumps(dict(request=ids[3],cmd="unknown",t=time.time())))
            t._admin_queue()
            run.assert_not_called()
            replies=json.loads(t.ADMIN_STATE.read_text())["results"]
            self.assertIn("Interrupted",replies[ids[0]]["why"])
            self.assertTrue(replies[ids[1]]["ok"])
            self.assertEqual(replies[ids[2]]["why"],"Invalid request.")
            self.assertEqual(replies[ids[3]]["why"],"unknown command")
            self.assertFalse(list(t.ADMIN_Q.iterdir()))

    def test_queue_clock(self):
        order=[]
        with (patch.object(t,"HOME",l.HOME/".lanes"), patch.object(Path,"home",return_value=l.HOME),
              patch.object(t,"admin_ready",return_value=True), patch.object(t,"admin_old",return_value=False),
              patch.object(t,"_run"),patch.object(t,"_admin_do",side_effect=lambda req:order.append(req["cmd"])),
              patch.object(t.time,"time") as clock):
            for stamp,cmd in zip([2000,1000,1000],["updates_off","updates_on","net_restore"]):
                clock.return_value=stamp
                t.admin(cmd,wait=0)
            t._admin_queue()
        self.assertEqual(order,["updates_off","updates_on","net_restore"])

    def test_sleep_wait(self):
        proc=Mock()
        proc.create_time.return_value=22
        proc.wait.side_effect=l.psutil.AccessDenied(44)
        l.save(l.STATE,dict(daemon_pid=44,paused=[]))
        fake={k:Mock() for k in ("monitors","proxies","mode_eq","mode_devices","sound_modes","modelook","mouse_prog","hardware_controls","gamescreen")}
        with patch.dict(sys.modules,fake),patch.object(l.psutil,"Process",return_value=proc),patch.object(l,"recover",return_value={}) as restore:
            l.watch(44)
            restore.assert_not_called()
            fake["proxies"].recover.assert_not_called()

    def test_policy_retry(self):
        record=dict(plan="381b4222-f694-41f0-9685-ff5bb260df2e",changes={"ac_cpu":[100,60],"dc_cpu":[90,50]})
        state=dict(ac_cpu=60,dc_cpu=50)
        def put(plan,k,v):
            if k=="dc_cpu" and state[k]==50 and not retry:
                return False
            state[k]=v
            return True
        retry=False
        with patch.object(power,"read",side_effect=lambda _,k:state[k]),patch.object(power,"write",side_effect=put),patch.object(power,"refresh",return_value=True):
            self.assertFalse(power.restore(record))
            state["ac_cpu"]=60  # another tool chose 60 after Lanes put it back
            retry=True
            self.assertTrue(power.restore(record))
            self.assertEqual(state,dict(ac_cpu=60,dc_cpu=90))

    def test_policy_wake(self):
        record=dict(plan="381b4222-f694-41f0-9685-ff5bb260df2e",changes={"ac_cpu":[100,60]})
        with patch.object(power,"read",return_value=60),patch.object(power,"write",return_value=True),patch.object(t,"power_get",return_value=(None,None)):
            self.assertFalse(power.restore(record))

    def test_damaged(self):
        note=dict(daemon_pid=44,t=3,tweaks=dict(dnd=dict(old=1)),paused=[55])
        l.save(l.STATE,note)
        for text in ('{"daemon_pid":44,"tweaks":[]}','{"t":','[]','{}'):
            l.STATE.write_text(text)
            self.assertEqual(l.load(l.STATE,{}).get("tweaks"),note["tweaks"])

    def test_hook_order(self):
        entered,release=threading.Event(),threading.Event()
        done=[]
        def hook(old,new):
            if new=="A":
                entered.set()
                release.wait(2)
            done.append(new)
        with patch.object(l,"MODE_HOOKS",[hook]):
            a=threading.Thread(target=l.mode_changed,args=(None,"A",True))
            a.start()
            self.assertTrue(entered.wait(2))
            timer=threading.Timer(.08,release.set)
            timer.start()
            l.mode_changed("A","B",True)
            a.join()
            timer.join()
            self.assertEqual(done,["A","B"])

    def test_clock(self):
        with patch.object(l,"_WATCH_T",[10]),patch.object(l,"_watched",return_value=False),patch.object(l,"spawn_watcher") as launch,patch.object(l.time,"time",return_value=-1),patch.object(l.time,"monotonic",return_value=32):
            l.keep_watched()
            launch.assert_called_once()

    def test_priority_cut(self):
        p=Mock(pid=44)
        p.create_time.return_value=100
        p.nice.side_effect=[l.psutil.NORMAL_PRIORITY_CLASS,Cut()]
        with patch.object(l.psutil,"Process",return_value=p):
            l.save(l.STATE,dict(daemon_pid=44,t=3))
            with self.assertRaises(Cut):
                l.raise_priority(44,{})
            saved=l.load(l.STATE,{})
            self.assertEqual(saved["boosted"]["44"],l.psutil.NORMAL_PRIORITY_CLASS)
            p.nice.side_effect=None
            p.nice.return_value=l.psutil.HIGH_PRIORITY_CLASS
            l.recover(saved)
            p.nice.assert_called_with()
            p.create_time.return_value=101
            p.nice.reset_mock()
            l.recover(saved)
            p.nice.assert_not_called()

    def test_pause_cut(self):
        p=Mock(pid=88)
        p.create_time.return_value=33
        p.memory_info.return_value.rss=4
        p.suspend.side_effect=Cut
        with patch.object(l.psutil,"Process",return_value=p),patch.object(l,"trim"):
            l.save(l.STATE,dict(daemon_pid=9))
            with self.assertRaises(Cut):
                l.pause([88])
            l.recover(l.load(l.STATE,{}))
            p.resume.assert_called_once()
            p.status.return_value=l.psutil.STATUS_STOPPED
            p.suspend.reset_mock()
            self.assertFalse(l.pause([88]))
            p.suspend.assert_not_called()

    def test_job_priority(self):
        p=Mock(pid=65)
        p.create_time.return_value=33
        def priority(*args):
            if args:
                raise Cut
            return l.psutil.NORMAL_PRIORITY_CLASS
        p.nice.side_effect=priority
        with patch.object(l,"job_tree",return_value=[p]),patch.object(l.psutil,"Process",return_value=p):
            l.save(l.STATE,dict(daemon_pid=9))
            with self.assertRaises(Cut):
                l.set_priority(dict(pid=65),True)
            p.nice.side_effect=None
            p.nice.return_value=l.psutil.BELOW_NORMAL_PRIORITY_CLASS
            p.nice.reset_mock()
            l.recover(l.load(l.STATE,{}))
            p.nice.assert_called_with(l.psutil.NORMAL_PRIORITY_CLASS)

    def test_mouse_changed(self):
        current=dict(device="x",mode=1,slot=1,format=2,enabled=[1,2,3])
        rule=dict(device="x",format=2,slot=2)
        store.put("slot_rules",{"B":rule})
        l.ON_MODE[0]="B"
        with patch.object(device.hid,"_mouse",return_value=object()),patch.object(device.panel,"inspect",side_effect=[current,dict(current,slot=3)]),patch.object(device.panel,"select_profile",side_effect=[ValueError(),None]) as select:
            with self.assertRaises(ValueError):
                device.switch(None,"B")
            self.assertEqual(select.call_count,1)

    def test_task_cut(self):
        row=dict(name="Demo",enabled=True,exe="demo.exe",digest="on",identity="same")
        def change(*a,**kw):
            row.update(enabled=False,digest="off")
            raise Cut
        with patch.object(tasks,"eligible",return_value=True):
            # ps returns the row on scan and simulates a crash after the change.
            with patch.object(tasks.system_tools,"ps",side_effect=lambda cmd,**kw:[row] if cmd==tasks.SCAN else change()):
                with self.assertRaises(Cut):
                    tasks.manage(tasks.token(row))
                self.assertTrue(tasks.scan())
                row.update(identity="new",digest="other")
                self.assertFalse(tasks.scan())

    def test_service_changed(self):
        row=dict(name="Demo",display="Demo",exe="demo.exe",start="Auto",state="Stopped",stype="Own Process")
        with patch.object(services,"eligible",return_value=True),patch.object(services,"scan",side_effect=[{"a":row},{}]),patch.object(services,"backup_service_key"),patch.object(services.system_tools,"ps",return_value={"removed":True}) as remove:
            with self.assertRaises(ValueError):
                services.remove_orphan("a")
            remove.assert_not_called()

    def test_startup_verification(self):
        with patch.object(startup,"winreg") as reg,patch.object(startup,"apps",return_value=[dict(id="HKCU|Run|Demo",locked=False)]):
            reg.QueryValueEx.return_value=(bytes([2]),0)
            self.assertFalse(startup.set_enabled("HKCU|Run|Demo",False))

unittest.main(argv=sys.argv[:1])
