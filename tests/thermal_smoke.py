"""Exercise the native API only on an inactive clone. Never activate the clone."""
import sys,uuid,subprocess,os,tempfile
from pathlib import Path
sys.path.insert(0,sys.argv[1])
with tempfile.TemporaryDirectory(dir=Path.cwd(),ignore_cleanup_errors=True) as tmp:
    os.environ.update(LANES_HOME=tmp,LANES_DB=str(Path(tmp)/'trial.db'))
    import power_policy as p
    current=p.tweaks.power_get()[0]
    uuid.UUID(current)
    guid=str(uuid.uuid4())
    def run(*args):
        subprocess.run([str(Path(os.environ["SystemRoot"])/"System32"/"powercfg.exe"),*args],check=True,capture_output=True)
    run('/duplicatescheme',current,guid)
    try:
        def inactive():
            assert p.tweaks.power_get()[0]==current and guid!=current
        rec=dict(plan=guid,changes={})
        for source in ("ac","dc"):
            for setting,limit in [("cooling",1),("boost",6),("epp",100)]:
                k=source+"_"+setting
                old=p.read(guid,k)
                assert old is not None and 0<=old<=limit
                v=(old+1)%(limit+1)
                inactive()
                rec['changes'][k]=[old,v]
                assert p.write(guid,k,v) and p.read(guid,k)==v
        inactive()
        assert p.restore(rec)
        assert all(p.read(guid,k)==values[0] for k,values in rec['changes'].items())
        print('PASS six native write, readback and restore checks on inactive plan')
    finally:
        inactive()
        run('/delete',guid)
        assert p.read(guid,'ac_boost') is None
        print('PASS active plan unchanged and disposable plan removed')
