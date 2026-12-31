"""Exercise Worksets in a real disposable Lanes WebView. Run from the repo root."""
import sys
from pathlib import Path
harness=Path(__file__).with_name("idle_laptop.py")
def test(page):
    run=page.send
    until(lambda:run("!!window.Worksets && !!S && !document.hidden"))
    def check(s):
        assert run(s),s
    run("if($('#classic-home').checked)$('#classic-home').click();true")
    for layout in ("sidebar","dock","compact"):
        run(f"document.querySelector('[data-workspace-choice={layout}]').click();true")
        for w in (940,1120,1360,1366,1920):
            api._window.resize(w,768)
            time.sleep(.28)
            check("""(()=>{const b=$('#worksets-open'),q=$('#header-quit'),r=b.getBoundingClientRect(),s=q.getBoundingClientRect();
             return r.width>=34 && b.scrollWidth<=b.clientWidth+1 && r.right+3<=s.left && s.right<=innerWidth && s.width>0 &&
             [b,q].every(el=>{const a=el.getBoundingClientRect();return el.contains(document.elementFromPoint(a.x+a.width/2,a.y+a.height/2))})})()""")
            print("PASS header",layout,w,run("[innerWidth,$('#worksets-open').offsetWidth,$('#header-quit').offsetWidth]"),flush=True)
            if w==1360 and layout=="sidebar":snap("header")
    run("document.querySelector('[data-workspace-choice=sidebar]').click();true")
    check("""document.dispatchEvent(new KeyboardEvent('keydown',{key:'k',ctrlKey:true,shiftKey:true,bubbles:true})); !!$('#worksets').open""")
    snap("worksets")
    check("""$('#worksets input').value='Review <b>items</b>'; $('#worksets [data-page=files]').click();$('#worksets [data-page=downloads]').click();$('#worksets form').requestSubmit();$('#workset-list').children.length===4&&!$('#workset-list b')""")
    check("""$('#worksets [data-close]').click();searchItems().find(i=>i.label.includes('Review <b>')).run();tab==='files'&&!$('#workset-bar').hidden""")
    check("""document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'2',altKey:true,bubbles:true}));tab==='downloads'""")
    snap("active-workset")
    check("""Worksets.open();$('#workset-list>div:last-child button:last-child').click();$('#workset-list').children.length===3&&$('#workset-bar').hidden""")
    check("""$('#worksets [data-undo]').click();$('#workset-list').children.length===4""")
    check("""$('#worksets input').value='Draft';$('#worksets [data-page=apps]').click();$('#workset-list>div:first-child button:last-child').click();$('#workset-list').children.length===4&&JSON.parse(localStorage.getItem('lanes-worksets-v1-draft')).name==='Draft'""")
    check("""$('#worksets [data-clear]').click();localStorage.getItem('lanes-worksets-v1-draft')===null""")
    print("PASS Worksets create, literal text, search, navigation, remove and undo",flush=True)
def snap(name):
    pass
src=harness.read_text()
a=src.index("        time.sleep(15)")
b=src.index("    except Exception:",a)
src=src[:a]+"        test(page)\n"+src[b:]
exec(compile(src,str(harness),"exec"))
