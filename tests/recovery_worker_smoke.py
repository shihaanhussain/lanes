import os,sys,subprocess,psutil,tempfile,time,json
from pathlib import Path
src=Path(sys.argv[1])
sys.path.insert(0,str(src))
with tempfile.TemporaryDirectory(dir=Path.cwd(),ignore_cleanup_errors=True) as t:
    base=Path(t).resolve()
    os.environ.update(LANES_HOME=str(base),LANES_DB=str(base/'test.db'),PYTHONPATH=str(src))
    import lanes
    assert lanes.HOME.resolve()==base
    def start(code,*args):
        return subprocess.Popen([sys.executable,'-B','-c',code,*args],cwd=base,creationflags=subprocess.CREATE_NO_WINDOW)
    worker=start('import time,math;last=time.time()\nwhile time.time()-last<50:\n sum(math.sin(i) for i in range(2000));time.sleep(.003)')
    try:
        p=psutil.Process(worker.pid)
        orig=p.nice()
        assert orig!=psutil.BELOW_NORMAL_PRIORITY_CLASS
        owner=start('import sys,os,psutil,lanes,time;from pathlib import Path;p=psutil.Process(int(sys.argv[1]));lanes.save(lanes.STATE,dict(daemon_pid=os.getpid(),profile="Code",t=time.time(),calmed={str(p.pid):int(p.nice())}));p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS);Path("ready").touch();time.sleep(2);os._exit(41)',str(worker.pid))
        for n in range(100):
            if (base/"ready").exists():break
            time.sleep(.05)
        assert p.nice()==psutil.BELOW_NORMAL_PRIORITY_CLASS
        watch=start('import sys,lanes;lanes.watch(int(sys.argv[1]))',str(owner.pid))
        assert owner.wait(timeout=10)==41
        assert watch.wait(timeout=20)==0
        st=lanes.load(lanes.STATE,{})
        result=dict(priority_restored=p.nice()==orig,worker_alive=worker.poll() is None,cleared=st.get('daemon_pid','absent') is None and st['profile'] is None and st['calmed']=={})
        print(result)
        assert all(result.values())
    finally:
        if worker.poll() is None:
            worker.terminate()
            worker.wait(timeout=5)
