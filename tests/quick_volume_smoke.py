"""Isolate a silent Windows playback session. Only that session can be adjusted."""
import sys,os,wave,time,tempfile,winsound,hashlib,json
from unittest.mock import patch
from pathlib import Path
src=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(src))
with tempfile.TemporaryDirectory(dir=Path.cwd(),ignore_cleanup_errors=True) as tmp:
    os.environ.update(LANES_HOME=tmp,LANES_DB=str(Path(tmp)/'audio.db'))
    import sound_modes as s,store
    path=Path(tmp)/'silence.wav'
    with wave.open(str(path),'wb') as file:
        file.setparams((1,2,44100,44100,'NONE','not compressed'))
        file.writeframes(bytes(88200))
    with s.audio() as A:
        before={d.InstanceIdentifier for d in A.GetAllSessions()}
        winsound.PlaySound(str(path),winsound.SND_FILENAME|winsound.SND_ASYNC|winsound.SND_LOOP|winsound.SND_NODEFAULT)
        try:
            for i in range(25):
                time.sleep(.1)
                rows=[d for d in A.GetAllSessions() if d.ProcessId==os.getpid() and d.InstanceIdentifier not in before]
                if len(rows)==1:break
            assert len(rows)==1, "No isolated playback session. No volume change attempted."
            test=rows[0]
            key=hashlib.sha256(test.InstanceIdentifier.encode('utf8')).hexdigest()
            ctl=test.SimpleAudioVolume
            initial=ctl.GetMasterVolume()
            volume=round(initial*100)
            assert volume>=10
            original=s.sessions
            def isolate(api):
                return [row for row in original(api) if row[0]==key]
            assert len(isolate(A))==1
            target=volume-7
            with patch.object(s,'sessions',side_effect=isolate):
                store.put("sound_profiles",{"Test":{"ceiling":target}})
                try:
                    assert len(s.quick_sessions())==1
                    applied=s.quick_sessions(key,volume,target)[0]["volume"]
                    assert applied==target and round(ctl.GetMasterVolume()*100)==target
                    after=s.quick_sessions(key,target,volume)[0]["volume"]
                    assert after==volume and round(ctl.GetMasterVolume()*100)==volume
                    print("PASS live tray mixer",volume,applied,after)
                finally:
                    if abs(ctl.GetMasterVolume()-initial)>0.00001:
                        ctl.SetMasterVolume(initial,None)
        finally:
            winsound.PlaySound(None,0)
