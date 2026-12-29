"use strict";
(() => {
  const el = id => document.getElementById("kit-"+id);
  const browser=el("browser"), search=el("search"), file=el("file");
  const input=el("input"), output=el("output"), status=el("status");
  let tools=[], worker=null, timer, result=null, saving=false;
  const guard=()=>{window.lanesKitBusy=!!(worker || saving || result || output.value || file.files.length || input.value);};
  const stop=()=>{
    clearTimeout(timer);
    worker?.terminate();
    worker=null;
    browser.inert=saving;
    el("cancel").hidden=true;
    for(const control of [search,input,file,el("clear"),el("save"),el("run")])
      control.disabled=saving;
    el("run").disabled=saving || !selected;
    guard();
  };
  function clearOutput(){
    result=null;
    output.value=status.textContent="";
    el("save").hidden=el("copy").hidden=output.hidden=true;
    guard();
  }
  const key="lanes-toolbox-favourites", editor=el("editor");
  const symbols={Developer:"code",Text:"file",Data:"layers",Images:"crop",Design:"palette",PDF:"file",Files:"folder",Media:"rec",Utilities:"clock",Business:"apps",Social:"net",Security:"shield"};
  const identity=t=>t.category+"/"+t.name;
  let selected, group="Developer", favourites=[], matches=[];
  function row(t,pinned){
    const on=favourites.includes(t);
    return `<div class="kit-row"><button data-open="${t.id}">${pinned?icon(symbols[t.category]||"layers"):""}${esc(t.name)}</button>
      <button data-star="${t.id}" aria-label="Favourite ${esc(t.name)}" aria-pressed="${on}">${on?"★":"☆"}</button></div>`;
  }
  const controls=el("controls");
  let drill=false;
  controls.addEventListener("layoutchange",()=>{drill=false;if(tools.length)browse();});
  function browse(){
    const q=search.value.trim().toLowerCase();
    controls.classList.toggle("kit-drill",drill||!!q);
    matches=tools.filter(t=>q?(t.name+" "+t.category).toLowerCase().includes(q):t.category===group);
    for(const b of el("groups").children)b.setAttribute("aria-pressed",String(!q&&b.dataset.group===group));
    el("stars").innerHTML=favourites.map(t=>row(t,true)).join("") || '<span class="small muted">Select the star beside a tool to keep it here.</span>';
    el("heading").textContent=(q?"Search results":group)+" · "+matches.length;
    el("list").innerHTML=matches.map(t=>row(t,false)).join("") || '<span class="muted">No matching tools. Try a different search.</span>';
  }
  function populate(){
    const groups=[...new Set(tools.map(t=>t.category))], order=Object.keys(symbols);
    groups.sort((a,b)=>order.indexOf(a)-order.indexOf(b));
    if(!groups.includes(group))group=groups[0];
    el("groups").innerHTML=groups.map(c=>`<button data-group="${esc(c)}">${icon(symbols[c]||"layers")}${esc(c)}<small>${tools.filter(t=>t.category===c).length}</small><span>${tools.filter(t=>t.category===c).slice(0,3).map(t=>esc(t.name)).join(" · ")}</span></button>`).join("");
    try{
      const saved=JSON.parse(localStorage.getItem(key));
      if(Array.isArray(saved))favourites=[...new Set(saved)].map(id=>tools.find(t=>identity(t)===id)).filter(Boolean);
    }catch{}
    browse();
  }
  function choose(t){
    if(!t||worker||saving)return;
    if(t!==selected){
      if(result||output.value||file.files.length){
        editor.open=true;
        status.textContent="Save or copy your work, then clear it before switching tools.";
        el("clear").focus();
        return;
      }
      selected=t;
      el("name").textContent=t.name;
      el("hint").textContent=t.hint||"";
      file.hidden=!t.accept;
      file.accept=t.accept||"";
      status.textContent="";
      el("run").disabled=false;
    }
    editor.hidden=false;
    editor.open=true;
    editor.scrollIntoView({block:"nearest"});
    (file.hidden?input:file).focus();
  }
  browser.onclick=e=>{
    const b=e.target.closest("button");
    if(!b || worker || saving)return;
    const {group:c,star,open}=b.dataset;
    if(b===el("back")){
      drill=false;search.value="";browse();
      el("groups").querySelector('[aria-pressed=true]')?.focus();
      return;
    }
    if(c){
      group=c;search.value="";drill=true;browse();
      if(controls.dataset.layout==="catalogue")el("heading").focus();
      return;
    }
    if(open!==undefined)return choose(tools[open]);
    const t=tools[star];
    if(!t)return;
    const parent=b.closest("#kit-stars,#kit-list");
    const index=favourites.indexOf(t);
    if(index<0)favourites.push(t);else favourites.splice(index,1);
    try{localStorage.setItem(key,JSON.stringify(favourites.map(identity)));}
    catch{status.textContent="Favourites will last until this window closes.";}
    browse();
    (parent.querySelector(`[data-star="${star}"]`)||el("list").querySelector(`[data-star="${star}"]`)||search).focus({preventScroll:true});
  };
  search.oninput=()=>{drill=false;browse();};
  search.onkeydown=e=>{
    if(e.key==="Enter"&&!e.isComposing&&(search.value.trim()||drill||controls.dataset.layout!=="catalogue")){e.preventDefault();choose(matches[0]);}
  };
  function start(data){
    if(worker || saving) return;
    if(!data.list && data.text.length>262144){
      status.textContent="Limit input to 262,144 characters.";
      return;
    }
    clearOutput();
    status.textContent=data.list?"Loading tools…":"Working locally…";
    function fail(msg){status.textContent=msg;stop();}
    try{
      worker=new Worker("kit_worker.js");
      guard();
      browser.inert=true;
      for(const control of [search,input,file,el("clear"),el("run")]) control.disabled=true;
      el("cancel").hidden=false;
      const current=worker;
      timer=setTimeout(()=>fail("Time limit reached. Try a smaller input."),20000);
      worker.onerror=e=>{e.preventDefault(); if(worker===current) fail("Tools could not load. Reopen Toolbox to retry.");};
      worker.onmessage=({data:r})=>{
        if(worker!==current) return;
        if(r.error) return fail(r.error);
        if(r.list){
          tools=r.list;
          el("description").textContent=tools.length+" tools · Runs on this PC. Clear your work when finished to let the tray release memory.";
          status.textContent="";
          populate();
          el("controls").hidden=false;
        }else if(r.blob){
          result={...r,sourceName:data.file?.name};el("save").hidden=false;
          status.textContent="Ready to save · "+r.name+" · "+r.blob.size.toLocaleString()+" bytes";
        }else{
          output.value=r.text;output.hidden=el("copy").hidden=false;
          status.textContent=r.text.length.toLocaleString()+" characters";
        }
        stop();
        if(r.list)openPending();
      };
      worker.postMessage(data);
    } catch {fail("Could not start the local worker.");}
  }
  function openPending(){
    const id=window.pendingTool;
    if(!id||!tools.length)return;
    window.pendingTool=null;
    const tool=tools.find(t=>identity(t)===id);
    if(worker||saving){toast("Finish the current tool first.");return;}
    if(tool)choose(tool);
  }
  window.openToolbox=()=>{if(!tools.length)start({list:true});else openPending();};
  let revision=0;
  function invalidate(){
    revision++;
    if(worker)stop();
    clearOutput();
  }
  file.onchange=input.oninput=invalidate;
  async function runPdf(tool){
    const source=file.files[0], options=input.value, request=revision;
    clearOutput();
    if(!source || source.size>8*1024*1024){status.textContent="Choose a PDF up to 8 MiB.";return;}
    saving=true; stop(); status.textContent="Reading PDF locally...";
    try{
      const url=await new Promise((resolve,reject)=>{
        const reader=new FileReader();
        reader.onload=()=>resolve(reader.result);
        reader.onerror=reader.onabort=()=>reject(Error("Unable to read the selected file."));
        reader.readAsDataURL(source);
      });
      if(request!==revision)return;
      const r=await api.toolbox_pdf(tool.operation,options,url.slice(url.indexOf(",")+1));
      if(request!==revision)return;
      if(r.error)throw Error(r.error);
      if(r.text){
        output.value=r.text;
        output.hidden=el("copy").hidden=false;
        status.textContent="PDF information ready.";
      }else{
        const bytes=Uint8Array.from(atob(r.encoded),ch=>ch.charCodeAt(0));
        result={blob:new Blob([bytes],{type:"application/pdf"}),name:r.name,sourceName:source.name};
        el("save").hidden=false;
        status.textContent="Ready to save "+r.name+" ("+bytes.length.toLocaleString()+" bytes)";
      }
    }catch(e){if(request===revision)status.textContent=e.message||"PDF processing failed.";}
    finally{saving=false;stop();}
  }
  el("run").onclick=()=>{
    const tool=selected;
    if(tool?.group==="nativePdf")return runPdf(tool);
    if(tool) start({group:tool.group,category:tool.category,name:tool.name,text:input.value,file:file.files[0]||null});
  };
  el("cancel").onclick=()=>{stop();status.textContent="Cancelled.";};
  el("clear").onclick=()=>{input.value=file.value="";invalidate();input.focus();};
  el("copy").onclick=async()=>{
    try{await navigator.clipboard.writeText(output.value);status.textContent="Copied.";}
    catch{output.select();status.textContent="Press Ctrl+C to copy.";}
  };
  el("save").onclick=async()=>{
    if(!result || saving) return;
    saving=true;stop();
    let stream;
    try{
      const target=await window.showSaveFilePicker({suggestedName:result.name});
      if(target.name.toLowerCase()===result.sourceName?.toLowerCase())
        throw Error("Choose a different name to keep the original.");
      stream=await target.createWritable();
      await stream.write(result.blob);
      await stream.close();
      status.textContent="Saved "+target.name;
      result=null;el("save").hidden=true;
    }catch(e){
      if(stream) await stream.abort().catch(()=>{});
      status.textContent=e.name==="AbortError"?"Save cancelled.":e.message;
    }finally{saving=false;stop();}
  };
})();
