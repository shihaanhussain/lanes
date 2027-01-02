"""Actual disposable WebView and crop bridge, using generated files only."""
import json
from pathlib import Path
import sys
from media_crop_test import make_examples
from PIL import Image


def check_crop(page,wait,folder):
    import recorder, convert
    if not recorder.ffmpeg():
        raise RuntimeError("ffmpeg is required for the window exercise")
    gif,video=make_examples(folder,recorder.ffmpeg())
    send=page.send
    def click(selector):
        query=f"document.querySelector({json.dumps(selector)})"
        wait(lambda:send(f"!!{query}?.getClientRects().length && !{query}.disabled"))
        send(f"{query}.click();true")
    def field(selector,value):
        send("((s,v)=>{const el=document.querySelector(s);el.value=v;el.dispatchEvent(new Event('change'));return true})(..."+json.dumps([selector,value])+")")
    send("shellGo('convert');true")
    wait(lambda:send("typeof cvAdd==='function'"))
    send("cvAdd("+json.dumps([str(gif),str(video)])+"); true")
    for i,path in enumerate((gif,video)):
        orig=path.read_bytes()
        click("[data-media-crop]:not([hidden])")
        wait(lambda:send("document.querySelector('#mc-editor')?.hidden===false"))
        assert send("!window.lanesCanRest()")
        if i==0:
            assert send("document.getElementById('mc-layout').value==='A'")
        field("#mc-layout","A")
        click('[data-mc-r="0"]')
        assert send("document.getElementById('mc-size').textContent.includes('240')")
        send("document.querySelector('.mc-frame').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight'}));true")
        assert send("document.getElementById('mc-size').textContent.includes('Left 72')")
        field("#mc-layout","B")
        click('[data-mc-r="1"]')
        click('[data-mc-p="5"]')
        assert send("document.querySelectorAll('.mc-tiles canvas').length===4")
        field("#mc-layout","C")
        click("#mc-reset")
        for k,value in enumerate([80,84,200,20]):
            field('[data-mc-n="'+str([2,3,0,1][k])+'"]',value)
        field("#mc-seek","400")
        wait(lambda:send("document.getElementById('mc-clock').textContent==='0.4 s'"))
        assert send("document.querySelector('#mc-out').width===80 && document.querySelector('#mc-out').height===84")
        click("#mc-export")
        wait(lambda:send(f"!document.querySelector('#media-crop') && CV.s.rows[{i}].state==='done'"))
        assert orig==path.read_bytes()
        out=Path(convert.state()["rows"][i]["out"])
        if i==0:
            with Image.open(out) as anim:
                assert anim.n_frames==3 and anim.size==(80,84)
        else:
            info=recorder.info(recorder.ffmpeg(),out)
            assert (info["w"],info["h"])==(80,84)
    send("shellGo('overview');true")
    print("PASS live WebView video and GIF crops, all layouts, keyboard, seek, save, original files preserved",flush=True)


if __name__=="__main__":
    root=Path(__file__).resolve().parents[1]
    harness=root/"tests/idle_laptop.py"
    sys.argv=[str(harness),str(root),"--quick"]
    script=harness.read_text(encoding="utf8")
    start=script.index("        time.sleep(15)")
    end=script.index('        g["hide_window"]()',start)
    script=script[:start]+"""        until(lambda:page.send("typeof S !== 'undefined' && !!S && !document.hidden"))
        check_crop(page,until,Path(tmp))
"""+script[end:]
    exec(compile(script,str(harness),"exec"))
