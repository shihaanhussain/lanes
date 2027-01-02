"use strict";
(() => {
  const root=document.getElementById("lf-root");
  const el=id=>root.querySelector("#lf-"+id);
  root.innerHTML=`
    <div class="lf-row"><h2>Fill a PDF form</h2>
      <label>Layout <select id="lf-layout">
        <option value="page">A · On the page</option><option value="panel" selected>B · Side panel</option>
        <option value="steps">C · Step by step</option>
      </select></label>
    </div>
    <div class="lf-row">
      <input type="file" id="lf-file" aria-label="Choose a local PDF up to 8 MiB" accept=".pdf,application/pdf">
      <button id="lf-clear">Clear</button><button id="lf-save">Save a copy</button>
    </div>
    <p id="lf-status" role="status"></p>
    <div id="lf-editor" hidden>
      <div class="lf-row">
        <button id="lf-retry" hidden>Retry preview</button>
        <button id="lf-prev">Previous page</button><strong id="lf-count"></strong><button id="lf-next">Next page</button>
      </div>
      <small id="lf-multi" hidden>In multiple-selection lists, hold Ctrl and click to select or deselect items. Hold Shift to select a range.</small>
      <div id="lf-undo"></div>
      <div class="lf-grid">
        <div id="lf-side">
          <strong id="lf-heading"></strong>
          <progress id="lf-progress" aria-label="Field progress"></progress>
          <div id="lf-fields"></div>
          <div class="lf-row" id="lf-walk"><button id="lf-back">Back</button><button id="lf-forward">Next field</button></div>
        </div>
        <div id="lf-stage"><div id="lf-paper">
          <img id="lf-image" alt="PDF page preview" draggable="false">
          <div id="lf-overlays"></div><span id="lf-sign"></span>
          <button id="lf-target" aria-label="Place visual signature here. Press Enter for the center." hidden></button>
        </div></div>
      </div>
      <div class="lf-row" id="lf-signing">
        <label>Visual signature <input id="lf-mark" type="text" maxlength="80" autocomplete="off" spellcheck="false" placeholder="Optional typed name"></label>
        <button id="lf-place">Place on page</button><button id="lf-remove">Remove</button>
        <small id="lf-position"></small>
      </div>
      <small>This mark does not verify identity. Positions are approximate. Check the saved copy before sharing it.</small>
    </div>`;
  const file=el("file"), layout=el("layout"), paper=el("paper"), image=el("image"), name=el("mark");
  const message=text=>el("status").textContent=text;
  const modes=["page","panel","steps"];
  try {
    const saved=localStorage.getItem("lanes-pdf-layout");
    if(modes.includes(saved)) layout.value=saved;
  } catch {}
  let revision=0, encoded="", doc=null, page=0, step=0, pending="", mark=null;
  let loading=false, saving=false, placing=false, ready=false;
  const values=new Map();
  const fields=()=>doc.fields.filter(f=>f.page===page);
  const multiline=f=>f.type==="text" && f.multiline===true;
  const multiple=f=>f.type==="choice" && f.multiple===true;
  const optionLabel=value=>value || "(Blank)";
  const originalValue=f=>multiline(f)?f.value.replace(/\r\n?/g,"\n"):f.value;
  const current=f=>values.has(f.id)?values.get(f.id):originalValue(f);
  const summary=f=>multiple(f)?current(f).map(optionLabel).join("\n"):current(f);
  function sync(){
    window.lanesPDFBusy=!!(doc || loading || saving || encoded || name.value);
    file.disabled=!!doc || loading || saving;
    el("clear").disabled=saving;
    layout.disabled=saving || loading;
    el("editor").inert=saving || loading;
    el("editor").hidden=!doc;
    el("side").inert=el("signing").inert=!ready;
    el("retry").hidden=!doc || ready || loading;
    name.disabled=!ready;
    el("save").disabled=!doc || !ready || loading || saving || placing;
    el("save").textContent=pending?"Save prepared copy":"Save a copy";
    el("prev").disabled=page===0;
    el("next").disabled=!doc || page+1>=doc.pages.length;
    el("remove").disabled=!ready || (!mark && !name.value && !placing);
    el("place").disabled=!ready;
    el("place").textContent=placing?"Cancel placement":mark?"Move mark":"Place on page";
    el("target").hidden=!placing;
    el("position").textContent=mark?"Mark on page "+(mark.page+1):"";
  }
  let ticket="";
  function discard(){
    if(ticket)window.pywebview.api.pdf_editor("discard",{ticket},"").catch(()=>{});
    pending=ticket="";
  }
  function reset(){
    if(saving) return;
    revision++;
    discard();encoded=file.value=name.value="";
    doc=mark=null;
    step=page=0;
    loading=placing=ready=false;
    values.clear();
    image.removeAttribute("src");
    for(const id of ["overlays","fields","undo","sign","count","heading"]) el(id).replaceChildren();
    root.dataset.layout=layout.value;
    message("Choose a local PDF up to 8 MiB. Only the layout preference is remembered.");
    sync();
  }
  function change(){
    discard();
    message("Changes are in this draft. Save a copy to keep them.");
    sync();
  }
  async function request(action,options){
    const reply=await window.pywebview.api.pdf_editor(action,options,encoded);
    if(!reply || reply.error) throw Error(reply?.error || "The local PDF editor is unavailable.");
    return reply;
  }
  function position(node,box){
    for(const [key,dim] of [["left","x"],["top","y"],["width","w"],["height","h"]]){
      node.style[key]=(box[dim]*100)+"%";
    }
  }
  function showMark(){
    const sign=el("sign");
    sign.hidden=!mark || mark.page!==page;
    sign.textContent=sign.hidden?"":mark.text;
    if(!sign.hidden){
      position(sign,mark);
      sign.style.fontSize=Math.min(3,46/mark.text.length)+"cqw";
    }
  }
  function fieldControl(f,mirror){
    const choice=f.type==="choice", check=f.type==="checkbox";
    const control=document.createElement(choice?"select":multiline(f)?"textarea":"input");
    control.dataset.field=f.id;
    control.setAttribute("aria-label",f.label);
    control.title=f.label;
    // The parser accepts printable ASCII only. Reserve a distinct UI value for Undo.
    const many=multiple(f);
    const unset = choice && !many && f.unselected;
    const original = unset ? "\u241f" : originalValue(f);
    if(choice){
      if(many){
        control.multiple=true;
        control.size=Math.min(6,Math.max(2,f.options.length));
        control.setAttribute("aria-describedby","lf-multi");
      }
      if(unset){
        const empty=document.createElement("option");
        empty.textContent="\u2014 No selection \u2014";
        empty.value=original;
        control.append(empty);
      }
      const selected=many?new Set(current(f)):null;
      for(const value of f.options){
        const option=document.createElement("option");
        option.textContent=optionLabel(value);
        if(many)option.selected=selected.has(value);
        option.value=value;
        control.append(option);
      }
    }else{
      if(multiline(f))control.rows=4;
      else control.type=check?"checkbox":"text";
      control.autocomplete="off";
      control.spellcheck=false;
      if(!check){
        control.maxLength=Math.min(f.maxLength || 512,512);
        control.onpaste=event=>{
          const text=event.clipboardData?.getData("text/plain");
          if(!text)return;
          const available=control.maxLength-control.value.length+control.selectionEnd-control.selectionStart;
          if(text.length>2*available || text.replace(/\r\n?/g,"\n").length>available){
            event.preventDefault();
            message("Paste cancelled. This field allows "+control.maxLength+" characters. You can paste "+available+" here.");
          }else if(!multiline(f) && /[\r\n]/.test(text)){
            event.preventDefault();
            message("Paste cancelled. This field accepts one line.");
          }
        };
      }
    }
    const prop=check?"checked":"value";
    // Assigning select.value would drop every selection after the first.
    if(!many)control[prop]=values.has(f.id)?current(f):original;
    control[check || choice?"onchange":"oninput"]=()=>{
      if(saving || loading || !ready)return;
      const value=many?Array.from(control.children).filter(o=>o.selected).map(o=>o.value):control[prop];
      const restored=many?value.length===original.length && value.every((label,i)=>label===original[i]):value===original;
      if(restored)values.delete(f.id);
      else values.set(f.id,value);
      if(mirror)mirror.textContent=check?(value?"✓":""):summary(f);
      change();
    };
    return control;
  }
  // A group has one saved value and one step, but each radio has its own page box.
  function radioGroup(group,index,direct,walk){
    const first=group[0], visible=!direct && (!walk || index===step);
    const controls=[], mirrors=[];
    let legendBox,undo;
    if(visible){
      legendBox=document.createElement("fieldset");
      const legend=document.createElement("legend");
      legend.textContent=first.label;
      legendBox.append(legend);
      el("fields").append(legendBox);
    }
    function update(){
      const selected=current(first);
      controls.forEach(input=>input.checked=input.value===selected);
      mirrors.forEach((button,i)=>{
        const checked=group[i].option===selected;
        button.textContent=checked?"\u25cf":"\u25cb";
        button.setAttribute("aria-pressed",String(checked));
      });
      if(undo)undo.hidden=!values.has(first.id);
    }
    function choose(value){
      if(saving || loading || !ready)return;
      if(value===first.value)values.delete(first.id);
      else values.set(first.id,value);
      update();
      change();
    }
    group.forEach(field=>{
      const title=field.label+" - "+field.option;
      let input,box;
      if(direct || visible){
        input=document.createElement("input");
        input.type="radio";
        input.name="lf-radio-"+field.id;
        input.dataset.field=field.id;
        input.value=field.option;
        input.title=title;
        input.setAttribute("aria-label",title);
        input.onchange=()=>{if(input.checked)choose(field.option);};
        controls.push(input);
        if(visible){
          const label=document.createElement("label");
          label.append(input,field.option);
          legendBox.append(label);
        }
      }
      if(direct)box=input;
      else{
        box=document.createElement("button");
        box.type="button";
        box.title=title;
        box.setAttribute("aria-label",title);
        box.dataset.radio="true";
        if(walk && visible)box.className="lf-active";
        box.onclick=()=>{
          if(saving || loading || !ready)return;
          choose(field.option);
          if(visible)input.focus();
          else goStep(index);
        };
        mirrors.push(box);
      }
      position(box,field);
      el("overlays").append(box);
    });
    if(!first.value && (direct || visible)){
      undo=document.createElement("button");
      undo.type="button";
      undo.textContent=direct?"Undo selection - "+first.label:"Undo selection";
      undo.onclick=()=>{
        choose(first.value);
        controls[0].focus();
      };
      (direct?el("undo"):legendBox).append(undo);
    }
    update();
  }
  function draw(){
    const rows=[], groups=new Map(), direct=layout.value==="page", walk=layout.value==="steps";
    for(const f of fields()){
      if(f.type!=="radio"){rows.push(f);continue;}
      if(!groups.has(f.id)){
        groups.set(f.id,[]);
        rows.push(f);
      }
      groups.get(f.id).push(f);
    }
    el("multi").hidden=!rows.some((field,index)=>multiple(field) && (!walk || step===index));
    el("undo").replaceChildren();
    root.dataset.layout=layout.value;
    el("count").textContent="Page "+(page+1)+" of "+doc.pages.length;
    el("side").hidden=direct;
    el("heading").textContent=!rows.length?"No editable fields on this page.":walk?
      "Field "+(step+1)+" of "+rows.length:"Form fields · "+rows.length;
    el("progress").hidden=el("walk").hidden=!walk || !rows.length;
    el("progress").max=rows.length || 1;
    el("progress").value=step+1;
    el("back").disabled=step===0;
    el("forward").disabled=step>=rows.length-1;
    const list=el("fields"), overlays=el("overlays");
    list.replaceChildren();
    overlays.replaceChildren();
    rows.forEach((f,i)=>{
      if(f.type==="radio"){
        radioGroup(groups.get(f.id),i,direct,walk);
        return;
      }
      let box;
      if(direct)box=fieldControl(f);
      else{
        box=document.createElement("button");
        box.type="button";
        box.title=f.label;
        box.setAttribute("aria-label","Edit "+f.label);
        box.textContent=f.type==="checkbox"?(current(f)?"✓":""):summary(f);
        let control;
        if(!walk || step===i){
          const label=document.createElement("label");
          control=fieldControl(f,box);
          label.append(f.label,control);
          list.append(label);
          if(walk)box.className="lf-active";
        }
        box.onclick=()=>{
          if(control)control.focus();
          else goStep(i);
        };
      }
      if(multiline(f) || multiple(f))box.dataset.multiline="true";
      position(box,f);
      overlays.append(box);
    });
    showMark();
    sync();
  }
  function goStep(index){
    step=index;
    draw();
    (el("fields").querySelector("input[type=radio]:checked") || el("fields").querySelector("[data-field]"))?.focus();
  }
  async function preview(index){
    if(!doc || loading || saving || index<0 || index>=doc.pages.length)return;
    const token=++revision;
    page=index;step=0;loading=true;placing=ready=false;
    const size=doc.pages[page];
    paper.style.aspectRatio=size.width+" / "+size.height;
    image.removeAttribute("src");
    paper.hidden=true;
    draw();
    message("Rendering page "+(page+1)+"…");
    try{
      const result=await request("preview",{page});
      if(token!==revision)return;
      if(typeof result.image!=="string" || !result.image.startsWith("data:image/png;base64,"))throw Error("Invalid page preview.");
      image.src=result.image;
      await image.decode();
      if(token!==revision)return;
      paper.hidden=false; ready=true;
      message(fields().length?"Edit the highlighted fields or place a visual signature.":"No editable fields here. You can place a visual signature.");
    }catch(error){
      if(token===revision)message(error.message || "Unable to preview this page.");
    }finally{
      if(token===revision){loading=false;sync();}
    }
  }
  file.onchange=async()=>{
    const selected=file.files[0];
    if(!selected || loading || saving || doc)return;
    if(!selected.size || selected.size>8*1024*1024){
      file.value="";message("Choose a nonempty PDF up to 8 MiB.");return;
    }
    const token=++revision;
    loading=true;sync();message("Reading PDF locally…");
    try{
      const url=await new Promise((resolve,reject)=>{
        const reader=new FileReader();
        reader.onload=()=>resolve(reader.result);
        reader.onerror=reader.onabort=()=>reject(Error("Could not read this file."));
        reader.readAsDataURL(selected);
      });
      if(token!==revision)return;
      encoded=url.slice(url.indexOf(",")+1);
      const info=await request("inspect",{});
      if(token!==revision)return;
      if(!Array.isArray(info.pages) || !info.pages.length || !Array.isArray(info.fields))
        throw Error("This PDF has no readable pages.");
      doc=info;loading=false;
      await preview(0);
    }catch(error){
      if(token===revision){reset();message(error.message || "Unable to open this PDF.");}
    }
  };
  layout.onchange=()=>{
    if(saving || loading)return;
    if(!modes.includes(layout.value))layout.value="panel";
    try {localStorage.setItem("lanes-pdf-layout",layout.value);}catch{}
    placing=false;discard();
    if(doc)draw();else root.dataset.layout=layout.value;
  };
  el("retry").onclick=()=>preview(page);
  el("prev").onclick=()=>preview(page-1);
  el("next").onclick=()=>preview(page+1);
  el("back").onclick=()=>goStep(step-1);
  el("forward").onclick=()=>goStep(step+1);
  name.oninput=()=>{
    if(saving || loading || !ready)return;
    placing=false;
    if(mark)mark=name.value.trim()?{...mark,text:name.value.trim()}:null;
    showMark();change();
  };
  const validName=()=>/^[ -~]{1,80}$/.test(name.value.trim());
  el("place").onclick=()=>{
    if(saving || loading || !ready)return;
    if(!placing && !validName()){
      message("Type a name using up to 80 printable ASCII characters.");name.focus();return;
    }
    placing=!placing;sync();
    message(placing?"Click the page where the mark should go or press Enter to center it.":"Placement cancelled.");
    if(placing)el("target").focus();
  };
  el("target").onclick=event=>{
    if(!placing || !validName())return;
    const rect=paper.getBoundingClientRect();
    const w=.32,h=.055;
    const center=(pos,start,size,extent)=>Math.max(0,Math.min(1-extent,(event.detail?(pos-start)/size:.5)-extent/2));
    mark={page,text:name.value.trim(),w,h,x:center(event.clientX,rect.left,rect.width,w),y:center(event.clientY,rect.top,rect.height,h)};
    placing=false;showMark();change();el("place").focus();
  };
  el("remove").onclick=()=>{
    if(saving || loading || !ready)return;
    mark=null;name.value="";placing=false;showMark();change();
  };
  // A slow fill must not surprise the user with a picker in another view.
  // Track departures even if they return before the bridge answers.
  const visible=()=>!document.hidden && !root.closest("[hidden],[inert]") && root.getClientRects().length>0;
  async function prepare(){
    let left=false;
    const pause=()=>{left=true;};
    const observer=new MutationObserver(pause);
    const events=new AbortController();
    try{
      observer.observe(root,{attributes:true,attributeFilter:["hidden"]});
      const view=root.closest(".view");
      if(view)observer.observe(view,{attributes:true,attributeFilter:["class","hidden"]});
      document.addEventListener("visibilitychange",pause,{signal:events.signal});
      window.addEventListener("lanes-media-hide",pause,{signal:events.signal});
      window.addEventListener("pagehide",pause,{signal:events.signal});
      const result=await request("fill",{values:Object.fromEntries(values),mark});
      if(!result.data)throw Error("Could not prepare a PDF copy.");
      pending=result.data;ticket=result.ticket || "";
      return !left && !observer.takeRecords().length;
    }finally{
      observer.disconnect();
      events.abort();
    }
  }
  el("save").onclick=async()=>{
    if(saving || loading || !doc || !ready || placing || !visible())return;
    if(name.value && (!mark || !validName())){
      message("Place a valid visual signature on the page or remove the typed name.");name.focus();return;
    }
    if(!values.size && !mark){message("Edit a field or place a visual signature first.");return;}
    saving=true;sync();
    try{
      if(!pending){
        message("Preparing a copy…");
        if(!await prepare() || !visible()){
          message("Your copy is ready. Choose Save prepared copy when you return.");
          return;
        }
      }
      // On retry this call must run synchronously inside the user's click.
      const saved=await window.savePDFCopy(pending);
      if(saved){pending=ticket="";message("Copy saved. Clear the draft when finished.");}
      else message("Save cancelled. Your draft is still here.");
    }catch(error){
      if(error.expired)discard();
      message((error.message || "Could not save this PDF.")+(pending?" Choose Save prepared copy to retry.":""));
    }finally{
      saving=false;sync();
    }
  };
  el("clear").onclick=reset;
  reset();
})();
