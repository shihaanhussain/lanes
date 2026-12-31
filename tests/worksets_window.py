"""Exercise Worksets in a real disposable Lanes WebView. Run from the repo root."""
import sys
from pathlib import Path
harness=Path(__file__).with_name("idle_laptop.py")
def fake_media():
    type(api).playback=lambda self,action=None,expected=None: dict(
        available=True,source="fixture",title="Very long track title "*10,
        artist="Synthetic",actions=["previous","pause","next"],playing=True)
    type(api).playback_art=lambda self,source: None

def test(page):
    run=page.send
    until(lambda:run("!!window.Worksets && !!S && !document.hidden"))
    def check(s):
        assert run(s),s
    run("if($('#classic-home').checked)$('#classic-home').click();true")
    until(lambda:run("!!$('#np [data-play=pause]')"))
    def theme(action, value):
        check(f"""$('{action}').click();localStorage.getItem('lanes-theme')==='{value}' &&
            $('#theme [data-v={value}]').getAttribute('aria-pressed')==='true' &&
            $('[data-lk=light][data-to={value.title()}]').getAttribute('aria-pressed')==='true' &&
            $('#header-theme').getAttribute('aria-checked')===String(document.documentElement.dataset.theme==='dark')""")
        until(lambda:lanes.load(g["UI_PREFS"],{}).get("theme")==value)
    theme("[data-lk=light][data-to=Light]", "light")
    theme("#header-theme", "dark")
    check("document.documentElement.dataset.theme==='dark'")
    theme("#header-theme", "light")
    check("document.documentElement.dataset.theme==='light'")
    theme("#theme [data-v=black]", "black")
    check("document.documentElement.hasAttribute('data-black')")
    theme("[data-lk=light][data-to=Auto]", "auto")
    check("""(()=>{ $('#pd-daily').click();const before=Productivity.schedule();$('#header-theme').click();
        return before && $('#pd-daily').checked && !Productivity.schedule() && document.documentElement.dataset.theme!==before })()""")
    run("$('#pd-daily').click();true")
    print("PASS header theme, Settings, Windows, True black, persistence and daily override",flush=True)
    for layout in ("sidebar","dock","compact"):
        run(f"document.querySelector('[data-workspace-choice={layout}]').click();true")
        for w in (940,1120,1360,1366,1920):
            api._window.resize(w,768)
            time.sleep(.28)
            check("""(()=>{
              const items=['#ws-search','#np','#header-theme','#worksets-open','#header-quit'].map(sel=>$(sel));
              if($('#h-clock').offsetWidth) items.push($('#h-clock'));
              const boxes=items.map(el=>el.getBoundingClientRect()).sort((a,b)=>a.x-b.x);
              return boxes.every((r,i)=>r.width>=34 && r.x>=0 && r.right<=innerWidth && (!i || boxes[i-1].right+3<=r.left))
                && $('#header-theme').nextElementSibling===$('#worksets-open')
                && $('#worksets-open').scrollWidth<=$('#worksets-open').clientWidth+1
                && [...items,$('#np [data-play=pause]')].every(el=>{const r=el.getBoundingClientRect();
                  return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})
            })()""")
            print("PASS header",layout,w,flush=True)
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
src=harness.read_text().replace("    api.guide(True)", "    api.guide(True)\n    fake_media()")
src=src.replace("    if quit_after_wake:\n        from types import SimpleNamespace", "    if True:\n        from types import SimpleNamespace")
a=src.index("        time.sleep(15)")
b=src.index("    except Exception:",a)
src=src[:a]+"        test(page)\n"+src[b:]
exec(compile(src,str(harness),"exec"))
