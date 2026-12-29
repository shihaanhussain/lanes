"use strict";
(() => {
  const el = id => document.getElementById("kit-"+id);
  const category=el("category"), search=el("search"), select=el("tool"), file=el("file");
  const input=el("input"), output=el("output"), status=el("status");
  let tools=[], worker=null, timer, result=null, saving=false;
  const guard=()=>{window.lanesKitBusy=!!(worker || saving || result || output.value || file.files.length || input.value);};
  const stop=()=>{
    clearTimeout(timer);
    worker?.terminate();
    worker=null;
    el("cancel").hidden=true;
    for(const control of [search,category,select,input,file,el("clear"),el("save"),el("run")])
      control.disabled=saving;
    el("run").disabled=saving || !select.value;
    guard();
  };
  function clearOutput(){
    result=null;
    output.value=status.textContent="";
    el("save").hidden=el("copy").hidden=output.hidden=true;
    guard();
  }
  function changed(){
    if(!result && !output.value) status.textContent="";
    const t=tools[select.value];
    el("hint").textContent=t?.hint || "";
    file.hidden=!t?.accept;
    if(file.accept!==(t?.accept||"")) file.value="";
    file.accept=t?.accept || "";
    el("run").disabled=!t;
    if(!t && !result) status.textContent="No matching tools.";
    guard();
  }
  function filter(){
    const q=search.value.toLowerCase().trim();
    const list=tools.filter(t=>(!category.value||t.category===category.value) && (t.name+" "+t.category).toLowerCase().includes(q));
    select.replaceChildren(...list.map(t=>new Option(t.category+" / "+t.name,String(t.id))));
    changed();
  }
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
      for(const control of [search,category,select,input,file,el("clear"),el("run")]) control.disabled=true;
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
          category.replaceChildren(new Option("All categories",""),...[...new Set(tools.map(t=>t.category))].sort().map(c=>new Option(c,c)));
          el("controls").hidden=false;
          filter();
        }else if(r.blob){
          result={...r,sourceName:data.file?.name};el("save").hidden=false;
          status.textContent="Ready to save · "+r.name+" · "+r.blob.size.toLocaleString()+" bytes";
        }else{
          output.value=r.text;output.hidden=el("copy").hidden=false;
          status.textContent=r.text.length.toLocaleString()+" characters";
        }
        stop();
      };
      worker.postMessage(data);
    } catch {fail("Could not start the local worker.");}
  }
  window.openToolbox=()=>{if(!tools.length) start({list:true});};
  category.onchange=search.oninput=filter;
  select.onchange=changed;
  file.onchange=input.oninput=guard;
  el("run").onclick=()=>{
    const tool=tools[select.value];
    if(tool) start({group:tool.group,category:tool.category,name:tool.name,text:input.value,file:file.files[0]||null});
  };
  el("cancel").onclick=()=>{stop();status.textContent="Cancelled.";};
  el("clear").onclick=()=>{input.value=file.value="";clearOutput();input.focus();};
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
