import sys,os,tempfile,unittest,threading,time,shutil,subprocess
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,sys.argv[1])
import setup_files as s

class Upgrade(unittest.TestCase):
    def test_blocked_launch_rolls_back(self):
        with tempfile.TemporaryDirectory() as d:
            dest=Path(d)/"Lanes.exe"
            source=Path(d)/"setup.exe"
            link=Path(d)/"Lanes.lnk"
            source.write_bytes(b"new")
            for error in [PermissionError("blocked"),subprocess.TimeoutExpired("probe",45),None]:
                dest.write_bytes(b"previous")
                link.write_bytes(b"old link")
                with patch.object(subprocess,"run",side_effect=error,return_value=subprocess.CompletedProcess([],1)),patch.object(s,"register") as register:
                    with self.assertRaisesRegex(OSError,"Update cancelled"):
                        s.commit({dest:source},[link],lambda p:p.write_bytes(b"new link"),"test",{},probe=True)
                    register.assert_not_called()
                self.assertEqual(dest.read_bytes(),b"previous")
                self.assertEqual(link.read_bytes(),b"old link")
            with patch.object(subprocess,"run",return_value=subprocess.CompletedProcess([],42)) as run,patch.object(s,"register") as register:
                s.commit({dest:source},[],None,"test",{},probe=True)
                self.assertEqual(run.call_args.args[0],[str(dest),"--verify-install"])
                register.assert_called_once()
            self.assertEqual(dest.read_bytes(),b"new")

    def test_handoff(self):
        with tempfile.TemporaryDirectory() as d:
            exe=Path(d)/"Lanes.exe"
            called=threading.Event()
            stop=threading.Event()
            thread=threading.Thread(target=s.listen_for_upgrade,args=(exe,called.set,stop.is_set),daemon=True)
            thread.start()
            try:
                self.assertFalse(s.request_quit(exe.with_name("Other.exe"),[os.getpid()]))
                for _ in range(50):
                    if s.request_quit(exe,[os.getpid()]):
                        break
                    time.sleep(.02)
                self.assertTrue(called.wait(2))
            finally:
                stop.set()
                thread.join(2)
            self.assertFalse(thread.is_alive())

    def test_real_lock(self):
        with tempfile.TemporaryDirectory() as d:
            dest=Path(d)/"Lanes.exe"
            source=Path(d)/"replacement.exe"
            shutil.copy2(Path(os.environ["SystemRoot"])/"System32"/"ping.exe",dest)
            source.write_bytes(b"new test payload")
            proc=subprocess.Popen([str(dest),"-n","3","127.0.0.1"],stdout=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                self.assertIn(proc.pid,s.running(dest))
                self.assertNotIn(proc.pid,s.running(dest.parent/"other"/dest.name))
                with self.assertRaises(PermissionError) as locked:
                    os.replace(source,dest)
                self.assertIn(locked.exception.winerror,(5,32,33))
                s.replace_file(source,dest)
                self.assertEqual(dest.read_bytes(),b"new test payload")
            finally:
                proc.wait(timeout=6)

    def test_legacy_upgrade_while_running(self):
        with tempfile.TemporaryDirectory() as d:
            dest=Path(d)/"Lanes.exe"
            source=Path(d)/"replacement.exe"
            shutil.copy2(Path(os.environ["SystemRoot"])/"System32"/"ping.exe",dest)
            old=s.digest(dest)
            source.write_bytes(b"verified replacement")
            proc=subprocess.Popen([str(dest),"-n","60","127.0.0.1"],stdout=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                with patch.object(s,"register") as register:
                    with self.assertRaisesRegex(OSError,"still running"):
                        s.commit({dest:source},[],None,"test",{})
                    register.assert_not_called()
                self.assertEqual(s.digest(dest),old)
                self.assertIsNone(proc.poll())
            finally:
                proc.terminate()  # the test's own stand-in process
                proc.wait(timeout=7)
            with patch.object(s,"register") as register:
                s.commit({dest:source},[],None,"test",{})
                register.assert_called_once()
            self.assertEqual(s.digest(source),s.digest(dest))
            s.cleanup_retired(dest.parent)
            self.assertFalse(list(dest.parent.glob(".lanes-*")))

    def test_keeps_existing_installation(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            src=base/"new"
            old=base/"Lanes.exe"
            src.write_bytes(b"new")
            old.write_bytes(b"old")
            error=PermissionError("locked")
            error.winerror=5
            with patch.object(s.os,"replace",side_effect=error),patch("time.sleep"),patch.object(s,"register") as register:
                with self.assertRaisesRegex(PermissionError,"retry"):
                    s.commit({old:src},[],None,"test",{})
                register.assert_not_called()
            self.assertEqual(old.read_bytes(),b"old")
            self.assertFalse(list(base.glob(".lanes-*")))

if __name__=="__main__":
    unittest.main(argv=sys.argv[:1])
