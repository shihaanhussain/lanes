/* A single editor and set of saved rules behind three views. */
(() => {
  "use strict";
  const zones = {
    saved:["Saved position"], capture:["Current position"],
    full:["Full work area",0,0,1,1], left:["Left half",0,0,.5,1], right:["Right half",.5,0,1,1],
    wide:["Left 60%",0,0,.6,1], narrow:["Right 40%",.6,0,1,1],
    top:["Top right",.6,0,1,.5], bottom:["Bottom right",.6,.5,1,1],
    first:["First third",0,0,1/3,1], middle:["Middle third",1/3,0,2/3,1], last:["Last third",2/3,0,1,1]
  };
  const button=(action,label,style="")=>`<button type="button" class="btn ${style}" data-layout-do="${action}">${label}</button>`;
  const option=(v,label,current)=>`<option value="${esc(v)}" ${v===current?"selected":""}>${esc(label)}</option>`;
  window.openLayouts=async ()=>{
    if(document.querySelector(".wl-bg"))return;
    let view;
    try{view=localStorage.getItem("lanes-windows-layout");}catch{}
    if(!["saved","editor","rules"].includes(view))view="editor";
    const bg=document.createElement("div");
    bg.className="modal-bg wl-bg";
    bg.innerHTML=`<section class="wl-dialog" role="dialog" aria-label="Window layouts">
      <div class="wl-line"><h2>Window layouts</h2>${button("refresh","Refresh")}${button("close","Close")}</div>
      <p class="wl-feedback" role="status"></p>
      <div class="wl-main"></div>
      <div class="wl-foot"><span>Only open, resizable windows can move. Minimized, maximized and protected apps are skipped.</span>${button("undo","Undo last move")}</div>
    </section>`;
    const get=s=>bg.querySelector(s),main=get(".wl-main"),feedback=get(".wl-feedback");
    let state,draft,selected=0,dirty=false,busy=false,drag=-1;
    get('[data-layout-do="undo"]').disabled=true;
    const close=()=>{
      if(busy)return;
      if(dirty){ask("Discard unsaved changes?",unmount);return;}
      unmount();
    };
    const unmount=mountModal(bg,close,get('[data-layout-do="close"]'));
    const message=(text,bad=false)=>{
      feedback.textContent=text;
      feedback.classList.toggle("wl-error",bad);
    };
    let confirmAction;
    function ask(text,run){
      confirmAction=run;
      feedback.classList.remove("wl-error");
      feedback.innerHTML=esc(text)+" "+button("confirm","Confirm")+" "+button("keep","Keep editing");
      get('[data-layout-do="keep"]').focus();
    }
    function discard(run){
      if(dirty)ask("Discard unsaved changes?",run);else run();
    }
    const current=r=>state.windows.find(w=>w.id===(r.live||r.window));
    const monitor=(id)=>state.screens.find(d=>d.id===id);
    const displayName=(s)=>String(state.screens.indexOf(s)+1)+(s.primary?" · Main display":" · Display");
    const label=w=>{
      const group=state.windows.filter(x=>x.app===w.app);
      return w.app+(group.length>1?" "+(group.indexOf(w)+1):"");
    };
    const capture=w=>({window:w.id,live:w.id,app:w.app,device:w.device,zone:"capture"});
    function edit(layout,mode=""){
      draft=layout?JSON.parse(JSON.stringify(layout)):{
        id:"",name:mode?mode+" layout":"My layout",enabled:false,mode,rules:state.windows.slice(0,40).map(capture)
      };
      dirty=false;selected=0;render();message("");
    }
    async function refresh(id){
      state=await call("layouts_state");
      const next=state.layouts.find(l=>l.id===id) || state.layouts[0];
      if(view==="rules" && !next)edit(null,state.modes[0]||"");
      else edit(next);
    }
    function fractions(r){
      if(r.zone==="saved")return r.rect;
      if(r.zone!=="capture")return zones[r.zone].slice(1);
      const w=current(r),s=w&&monitor(w.device);
      if(!s)return [0,0,1,1];
      const [x,y,right,bottom]=s.area,[l,t,a,b]=w.box;
      return [(l-x)/(right-x),(t-y)/(bottom-y),(a-x)/(right-x),(b-y)/(bottom-y)];
    }
    function canvas(){
      return state.screens.map((s,n)=>{
        const [x,y,r,b]=s.area;
        const blocks=draft.rules.map((rule,i)=>{
          if(rule.device!==s.id)return "";
          const [l,t,right,bottom]=fractions(rule);
          const width=Math.min(1,right-l),height=Math.min(1,bottom-t);
          if(![l,t,right,bottom].every(Number.isFinite)||width<=0||height<=0)return "";
          const left=Math.max(0,Math.min(1-width,l)),top=Math.max(0,Math.min(1-height,t));
          const text=esc(current(rule)?label(current(rule)):rule.app);
          return `<button class="wl-block tone${i%5}" data-layout-do="select" data-index="${i}" draggable="true"
           aria-pressed="${i===selected}" title="${text}" style="left:${left*100}%;top:${top*100}%;width:${width*100}%;height:${height*100}%">${text}</button>`;
        }).join("");
        return `<div><div class="wl-line">${icon("monitor")}<b>${esc(displayName(s))}</b><small>${r-x} × ${b-y}</small></div>
           <div class="wl-screen" data-monitor="${n}">${blocks||'<small>Drop a window here</small>'}</div></div>`;
      }).join("")||"<p>No displays available.</p>";
    }
    function sidebar(){
      if(view==="editor")return "";
      if(view==="rules")return '<aside><h3>Activity modes</h3>'+state.modes.map((m,i)=>{
        const l=state.layouts.find(x=>x.mode===m&&x.enabled)||state.layouts.find(x=>x.mode===m);
        return `<button data-layout-do="mode" data-index="${i}" aria-pressed="${draft.mode===m}">${esc(m)}<small>${l?l.rules.length+" rules"+(l.enabled?" · On":" · Off"):"No rules"}</small></button>`;
      }).join("")+"</aside>";
      return '<aside><h3>Saved layouts</h3>'+state.layouts.map((l,i)=>
        `<button data-layout-do="saved" data-index="${i}" aria-pressed="${draft.id===l.id}">${esc(l.name)}<small>${l.rules.length} windows · ${l.enabled?esc(l.mode):"Manual"}</small></button>`
      ).join("")+button("new","+ New layout")+"</aside>";
    }
    function ruleRow(r,i){
      const w=current(r);
      return `<div class="wl-rule" data-index="${i}">
        <button data-layout-do="select" data-index="${i}" aria-pressed="${i===selected}">${esc(w?label(w):r.app)}${w?"":" · Unavailable"}</button>
        <select aria-label="Display for ${esc(r.app)}" data-edit="device" class="field">${monitor(r.device)?"":option(r.device,"Unavailable",r.device)}${state.screens.map(s=>option(s.id,displayName(s),r.device)).join("")}</select>
        <select aria-label="Zone for ${esc(r.app)}" data-edit="zone" class="field">${Object.keys(zones).filter(k=>k!=="saved"||r.rect).map(k=>option(k,zones[k][0],r.zone)).join("")}</select>
        <button aria-label="Remove ${esc(r.app)}" data-layout-do="remove" data-index="${i}">${icon("x")}</button>
      </div>`;
    }
    function render(){
      const available=state.windows.filter(w=>!draft.rules.some(r=>(r.live||r.window)===w.id));
      const canUseMain=state.screens.some(s=>s.primary) &&
        draft.rules.some(r=>!monitor(r.device) && r.live===r.window);
      main.dataset.view=view;
      main.innerHTML=sidebar()+`<div class="wl-content">
        <div class="wl-line">
          <select class="field" data-edit="layout" aria-label="Saved layout">${option("","New layout",draft.id)}${state.layouts.map(l=>option(l.id,l.name,draft.id)).join("")}</select>
          <input class="field" aria-label="Layout name" maxlength="60" data-edit="name" value="${esc(draft.name)}">
          ${button("save","Save layout")}${button("apply","Apply now","primary")}
          ${canUseMain?button("apply-main","Apply with main display fallback"):""}
        </div>
        <div class="wl-line">
          <select class="field" data-edit="mode" aria-label="Activity mode">${option("","No mode",draft.mode)}${state.modes.map(m=>option(m,m,draft.mode)).join("")}</select>
          <label><input type="checkbox" data-edit="enabled" ${draft.enabled?"checked":""} ${draft.mode?"":"disabled"}> Apply on mode start and restore on exit</label>
        </div>
        ${view==="rules"?"":`<div class="wl-canvas">${canvas()}</div>`}
        ${view==="editor"?"<p>Drag to the left, centre or right of a display, or choose a zone below.</p>":""}
        <div class="wl-line"><h3>Windows</h3>
          <select class="field" data-edit="add" aria-label="Add open window"><option value="">Add window…</option>${available.map(w=>option(w.id,label(w),"")).join("")}</select>
          ${button("capture","Capture current")}</div>
        <div class="wl-rules">${draft.rules.map(ruleRow).join("")||"<p>No eligible windows yet. Restore a window from the taskbar and refresh.</p>"}</div>
        ${draft.id?button("delete","Delete layout","ghost"):""}
      </div>`;
      get('[data-layout-do="undo"]').disabled=!state.undo;
      setButtons();
    }
    function setButtons(){
      get('[data-layout-do="apply"]').disabled=!draft.id||dirty;
      const fallback=get('[data-layout-do="apply-main"]');
      if(fallback)fallback.hidden=!draft.id||dirty;
      get('[data-layout-do="save"]').disabled=!draft.name.trim()||!draft.rules.length;
    }
    function change(){
      dirty=true;
      message("Save the layout before applying it.");
      render();
    }
    async function task(fn){
      if(busy)return;
      busy=true;main.inert=true;message("Working…");
      try{await fn();if(feedback.textContent==="Working…")message("");}
      catch(e){message(e.message||"Could not complete this action.",true);}
      finally{busy=false;main.inert=false;}
    }
    main.oninput=e=>{
      if(e.target.dataset.edit==="name"){
        draft.name=e.target.value;dirty=true;setButtons();
      }
    };
    main.onchange=e=>{
      const control=e.target,k=control.dataset.edit,v=control.value;
      if(k==="layout"){
        control.value=draft.id;
        return discard(()=>edit(state.layouts.find(l=>l.id===v)));
      }
      if(k==="mode"){draft.mode=v;if(!v)draft.enabled=false;}
      else if(k==="enabled")draft.enabled=control.checked;
      else if(k==="add"){
        const w=state.windows.find(w=>w.id===v);
        if(!w)return;
        if(draft.rules.length>=40){control.value="";message("A layout can include up to 40 windows.",true);return;}
        selected=draft.rules.push(capture(w))-1;
      }else if(k==="device"||k==="zone"){
        selected=Number(control.closest(".wl-rule").dataset.index);
        const r=draft.rules[selected];
        r[k]=v;
        if(r.zone==="capture"){
          if(k==="device")r.zone="full";
          else r.device=current(r)?.device||r.device;
        }
      }else return;
      const scroll=get(".wl-rules").scrollTop;
      change();
      get(".wl-rules").scrollTop=scroll;
      const next=(k==="device"||k==="zone")?get('.wl-rule[data-index="'+selected+'"] [data-edit="'+k+'"]'):get('[data-edit="'+k+'"]');
      next?.focus({preventScroll:true});
    };
    main.ondragstart=e=>{
      const b=e.target.closest(".wl-block");
      if(!b)return;
      drag=Number(b.dataset.index);e.dataTransfer.effectAllowed="move";e.dataTransfer.setData("text/plain",String(drag));
    };
    main.ondragend=()=>{drag=-1;};
    main.ondragover=e=>{if(drag>=0&&e.target.closest(".wl-screen"))e.preventDefault();};
    main.ondrop=e=>{
      const dest=e.target.closest(".wl-screen");
      if(drag<0||!dest)return;
      e.preventDefault();
      const rect=dest.getBoundingClientRect(),x=(e.clientX-rect.left)/rect.width;
      const r=draft.rules[drag];selected=drag;drag=-1;
      r.device=state.screens[Number(dest.dataset.monitor)].id;
      r.zone=x<.4?"left":x>.6?"right":"full";
      change();
    };
    bg.onclick=e=>{
      const b=e.target.closest("[data-layout-do]");
      if(!b||busy)return;
      const k=b.dataset.layoutDo,i=Number(b.dataset.index);
      if(k==="confirm"){message("");return confirmAction?.();}
      if(k==="keep"){message("");return;}
      if(k==="close")return close();
      if(k==="refresh")return discard(()=>task(()=>refresh(draft?.id)));
      if(k==="new")return discard(()=>edit(null));
      if(k==="saved")return discard(()=>edit(state.layouts[i]));
      if(k==="mode"){
        const mode=state.modes[i];
        return discard(()=>edit(state.layouts.find(l=>l.mode===mode&&l.enabled)||state.layouts.find(l=>l.mode===mode),mode));
      }
      if(k==="remove"){draft.rules.splice(i,1);selected=0;change();return;}
      if(k==="select"){
        selected=i;
        for(const n of main.querySelectorAll('[data-layout-do="select"]'))n.setAttribute("aria-pressed",String(Number(n.dataset.index)===i));
        get('.wl-rule[data-index="'+i+'"]').scrollIntoView({block:"nearest"});
        return;
      }
      if(k==="capture")return ask("Replace these rules with all current eligible window positions?",()=>task(async()=>{
        state=await call("layouts_state");
        draft.rules=state.windows.slice(0,40).map(capture);selected=0;change();
      }));
      if(k==="delete")return ask("Delete this saved layout?",()=>task(async()=>{
        await call("layouts_remove",draft.id);await refresh();
      }));
      if(k==="save")return task(async()=>{
        const id=await call("layouts_save",draft);await refresh(id);message("Layout saved.");
      });
      if(k==="apply"||k==="apply-main")return task(async()=>{
        const result=k==="apply-main"?await call("layouts_apply",draft.id,true):await call("layouts_apply",draft.id);
        await refresh(draft.id);message(result);
        const next=get('[data-layout-do="'+k+'"]')||get('[data-layout-do="apply"]');
        main.inert=false;
        next.focus({preventScroll:true});
      });
      if(k==="undo")return discard(()=>task(async()=>{
        const result=await call("layouts_undo");await refresh(draft.id);message(result);
      }));
    };
    await task(()=>refresh());
  };
})();
