"use strict";
(() => {
  const root = document.getElementById("lw-root");
  const extension = location.protocol === "chrome-extension:";
  const limit = 36000, suggestionLimit = extension ? 500 : 100;
  const limitLabel = limit.toLocaleString("en-US"), limitUnits = `${limitLabel} UTF-16 units`;
  const el = name => root.querySelector("#lw-" + name);
  const bridge = () => window.pywebview.api;
  root.innerHTML = `
    <div class="lw-top"><h2>Write</h2><label>Layout <select id="lw-layout">
    <option value="inline">Inline</option><option selected value="review">Review panel</option><option value="compare">Compare</option></select></label>
    <label>English <select id="lw-region"><option value="keep">Keep my spelling</option><option value="us">US</option><option value="gb">UK</option>
    <option value="ca">Canada</option><option value="au">Australia</option><option value="nz">New Zealand</option><option value="in">India</option></select></label></div>
    <div class="lw-top" id="lw-actions"><button id="lw-check" data-action="check">Check text</button><button data-action="polish">Polish</button>
    <button data-action="formal">More formal</button><button data-action="casual">Less formal</button><button data-action="shorten">Shorten</button></div>
    <div class="lw-grid"><div class="lw-main"><div class="lw-top"><label for="lw-text">Your draft</label>
    ${extension?'<button id="lw-selection">Use selection</button>':'<button id="lw-mic" hidden>Dictate</button><button id="lw-audio" hidden aria-describedby="lw-help">Transcribe audio</button>'}
    <label><input type="checkbox" id="lw-spoken"> Spoken text</label></div>
    <textarea id="lw-text" maxlength="${limit}" placeholder="Type or paste your text here…" autocomplete="off" autocorrect="off" spellcheck="false"></textarea>
    <div class="lw-top"><button id="lw-undo" disabled>Undo</button><button id="lw-copy">Copy draft</button><button id="lw-clear">Clear</button><small id="lw-count"></small></div>
    <div id="lw-inline"></div></div>
    <aside><div id="lw-status" role="status" aria-live="polite"></div><div id="lw-preview"></div><div id="lw-list"></div></aside></div>
    <small id="lw-help">Local English rules can miss errors. Review changes before using them. ${extension?"Closing the popup clears your draft. Paste private fields manually only if appropriate.":`Speech prefers your selected English, then US English or another installed English recognizer. Dictate listens for one short phrase. Transcribe audio works offline with up to 60 minutes of decoded audio and a source file up to 64 MiB. The transcript and your draft share a limit of ${limitUnits}. Some symbols, such as 😀, count as two units. Choose PCM WAV, or use installed FFmpeg for MP3, M4A, FLAC and OGG. Lanes keeps no audio copy.`}</small>`;
  const input=el("text"), list=el("list"), status=el("status"), layout=el("layout"), region=el("region");
  let seq=0, edits=[], history=[], listening="", busy=false, source="", request="", stopping="";
  const message=s=>status.textContent=s;
  function sync(){
    el("count").textContent=input.value.length.toLocaleString()+" / "+limitLabel;
    el("undo").disabled=!history.length;
    if(!extension){
      for(const name of ["mic","audio"]){
        const button=el(name);
        button.disabled=!!stopping || !!listening && listening!==name;
        button.textContent=stopping===name ? "Stopping…" : listening===name
          ? (name==="mic" ? "Cancel dictation" : "Cancel transcription")
          : (name==="mic" ? "Dictate" : "Transcribe audio");
      }
    }
    window.lanesWriteBusy=!!(input.value || history.length || listening || stopping || busy);
  }
  function stop(){
    if(!listening)return;
    const id=request, token=seq, recording=listening==="audio";
    stopping=listening; listening="";
    Promise.resolve().then(()=>bridge().write_cancel(id)).then(ok=>{
      if(!ok)throw Error();
      if(token===seq)message(recording?"Transcription cancelled.":"Dictation cancelled.");
    }).catch(()=>{
      if(!recording)message("Could not confirm microphone shutdown. Check the Windows microphone indicator. Dictation times out after 20 seconds.");
      else if(token===seq)message("Could not confirm that transcription stopped. The result will be ignored.");
    }).finally(()=>{stopping="";sync();});
  }
  // Reject late replies immediately. Keep a usable review until the draft changes.
  function supersede(){
    seq++; stop(); busy=false; sync();
    return seq;
  }
  function invalidate(){
    supersede(); edits=[]; source="";
    list.replaceChildren(); el("inline").replaceChildren(); el("preview").replaceChildren();
    message(input.value?"Choose a check to review your draft.":"Start with a draft.");
    sync();
  }
  function save(value){
    if(input.value!==value){history.push(input.value); if(history.length>20)history.shift();}
    input.value=value; invalidate();
  }
  function part(tag,text,cls){
    const n=document.createElement(tag); n.textContent=text; if(cls)n.className=cls; return n;
  }
  function revised(which){
    // Edits are sorted, non-overlapping offsets in the original draft.
    const parts=[];
    let pos=0;
    for(const item of which){
      parts.push(source.slice(pos,item.start),item.replacement);
      pos=item.end;
    }
    parts.push(source.slice(pos));
    return parts.join("");
  }
  function render(){
    root.dataset.layout=layout.value;
    const inline=el("inline"), preview=el("preview");
    list.replaceChildren(); inline.replaceChildren(); preview.replaceChildren();
    if(!edits.length)return;
    if(edits.length>=suggestionLimit){
      message("Showing up to "+suggestionLimit+" suggestions · Check again after reviewing these changes.");
    }else message(edits.length+" suggestion"+(edits.length===1?"":"s")+" · Review each change");
    let cursor=0;
    if(layout.value==="compare"){
      preview.append(part("b","Proposed revision"),part("p",revised(edits)));
    }
    const act=(item,apply)=>{
      if(source!==input.value){invalidate();return;}
      const position=edits.indexOf(item);
      if(position<0)return;
      if(apply){
        const remaining=edits.filter(e=>e!==item);
        const delta=item.replacement.length-(item.end-item.start);
        const text=revised([item]);
        if(text.length>limit){message("Shorten the draft before accepting this suggestion. The limit is "+limitUnits+".");return;}
        save(text); source=text;
        edits=remaining.map(e=>e.start>=item.end?{...e,start:e.start+delta,end:e.end+delta}:e);
      }else{
        supersede();
        edits=edits.filter(e=>e!==item);
      }
      render(); if(!edits.length)message("Review finished. Check again after editing.");
      (list.querySelectorAll(".lw-accept")[Math.min(position,edits.length-1)]||input).focus();
    };
    for(const [index,item] of edits.entries()){
      const card=part("div","","lw-card");
      const jump=part("button",item.original.trim()||"Space","lw-original");
      jump.title="Locate in draft";
      jump.onclick=()=>{input.focus();input.setSelectionRange(item.start,item.end);};
      const accept=part("button","Accept","lw-accept"), ignore=part("button","Ignore","lw-ignore");
      for(const b of [accept,ignore])b.setAttribute("aria-label",b.textContent+" "+item.category+" suggestion "+(index+1));
      accept.onclick=()=>act(item,true); ignore.onclick=()=>act(item,false);
      card.append(part("small",item.category),part("br",""),jump," → ",part("strong",item.replacement||"Remove"),part("p",item.reason),accept,ignore);
      list.append(card);
      if(layout.value==="inline"){
        const mark=part("button",item.original,"lw-original");
        mark.title=item.reason;mark.onclick=()=>{card.scrollIntoView({block:"nearest"});accept.focus();};
        inline.append(source.slice(cursor,item.start),mark); cursor=item.end;
      }
    }
    if(layout.value==="inline")inline.append(source.slice(cursor));
  }
  async function review(action,transcript=false){
    invalidate();
    const text=input.value, spoken=el("spoken").checked, area=region.value;
    if(!text.trim()){message("Type or paste some text first.");input.focus();return;}
    const token=seq; busy=true;sync(); message("Checking locally…");
    try{
      const reply=extension?{ok:true,items:window.LanesReview.review(text,{spoken,action,region:area})}:
        await bridge().write_review(text,spoken,action,area);
      if(token!==seq||text!==input.value)return;
      if(!reply?.ok||!Array.isArray(reply.items))throw Error();
      let end=0;
      for(const edit of reply.items){
        if(!Number.isInteger(edit.start)||!Number.isInteger(edit.end)||edit.start<end||edit.end<=edit.start||
           edit.end>text.length||text.slice(edit.start,edit.end)!==edit.original||typeof edit.replacement!=="string")throw Error();
        end=edit.end;
      }
      source=text; edits=reply.items; render();
      if(transcript)message("Transcript added" + (typeof transcript==="string" ? " ("+transcript+")" : "") +
        ". Check for missing or misheard words before using it.");
      else if(!edits.length)message("No suggestions from these rules. Your draft is unchanged.");
    }catch{if(seq===token)message("The local check failed. Your draft is still here.");}
    finally{if(token===seq){busy=false;sync();}}
  }
  for(const button of root.querySelectorAll("[data-action]"))button.onclick=()=>review(button.dataset.action);
  input.oninput=()=>{history=[];invalidate();};
  input.onpaste=e=>{
    let content;
    try{content=e.clipboardData?.getData("text/plain");}catch{}
    if(!content || typeof content!=="string"){
      e.preventDefault(); message("Could not read the clipboard. Paste plain text instead.");
      return;
    }
    const remaining=limit-input.value.length+input.selectionEnd-input.selectionStart;
    // CRLF occupies one UTF-16 unit in a textarea. Reject the entire paste
    // before the browser can silently clip it at maxlength.
    if(content.length>2*remaining || content.replace(/\r\n?/g,"\n").length>remaining){
      e.preventDefault(); message("Paste a shorter passage. The limit is "+limitUnits+".");
    }
  };
  // A drop's insertion point can differ from the current text selection.
  input.ondrop=e=>{
    e.preventDefault(); message("Paste plain text here instead of dropping files or text.");
  };
  el("clear").onclick=()=>{input.value="";history=[];invalidate();input.focus();};
  el("undo").onclick=()=>{if(history.length){input.value=history.pop();invalidate();}};
  el("copy").onclick=async()=>{
    if(!input.value)return;
    const token=seq;
    try{await navigator.clipboard.writeText(input.value);if(token===seq)message("Draft copied.");}
    catch{if(token!==seq)return;input.focus();input.select();message("Press Ctrl+C to copy the selected draft.");}
  };
  region.onchange=el("spoken").onchange=invalidate;
  if(!extension){
    try{const v=localStorage.getItem("lanes-write-layout");if(["inline","review","compare"].includes(v))layout.value=v;}catch{}
  }
  layout.onchange=()=>{render();if(!extension)try{localStorage.setItem("lanes-write-layout",layout.value);}catch{}};
  function append(text,spoken=false){
    const value=input.value+(input.value&&!/\s$/.test(input.value)?" ":"")+text;
    if(value.length>limit){message("The result exceeds "+limitUnits+". Your draft is unchanged.");return;}
    if(spoken)el("spoken").checked=true;
    save(value);review("check",spoken);
  }
  if(extension){
    el("selection").onclick=async()=>{
      const token=supersede();
      try{
        const text=await window.LanesSelection.selectedText();
        if(seq!==token)return;
        if(text)append(text);else message("Select up to "+limitUnits+" of ordinary page text or paste here. Form fields are excluded.");
      }catch{if(seq===token)message("Page selection unavailable. Paste the text instead.");}
    };
  }else{
    async function capture(name){
      if(stopping || (listening && listening!==name))return;
      const recording=name==="audio";
      if(listening){supersede();message(recording?"Stopping transcription…":"Stopping dictation…");return;}
      const token=supersede();
      const id=crypto.randomUUID(); request=id;
      listening=name; sync(); message(recording?"Preparing transcription…":"Preparing dictation…");
      try{
        const ready=await (recording ? bridge().write_prepare(id,"recording") : bridge().write_prepare(id));
        if(token!==seq){await bridge().write_cancel(id);return;}
        if(!ready)throw Error();
        message(recording?"Choose a recording for offline transcription. You can cancel while it runs.":"Listening for one phrase…");
        const reply=await (recording ? bridge().write_transcribe(id,region.value) : bridge().write_listen(id,region.value));
        if(token!==seq)return;
        listening=""; sync();
        if(!reply?.ok||typeof reply.text!=="string"||!reply.text.trim()){
          message(reply?.error||"No words detected. Try again.");return;
        }
        append(reply.text,reply.recognizer || true);
      }catch{
        if(token===seq)message(recording?"Local transcription unavailable. Check Windows speech support.":"Dictation unavailable. Check microphone access and Windows speech support.");
      }finally{if(token===seq){listening="";sync();}}
    }
    el("mic").onclick=()=>capture("mic");
    el("audio").onclick=()=>capture("audio");
    function showSpeechControls(){
      const api=window.pywebview?.api;
      const ready=typeof api?.write_prepare==="function" && typeof api?.write_cancel==="function";
      el("mic").hidden=!(ready && typeof api.write_listen==="function");
      el("audio").hidden=!(ready && typeof api.write_transcribe==="function");
    }
    showSpeechControls();
    window.addEventListener("pywebviewready",showSpeechControls,{once:true});
    window.cancelLanesWrite=()=>{if(listening)supersede();};
    document.addEventListener("visibilitychange",()=>{if(document.hidden)window.cancelLanesWrite();});
    addEventListener("pagehide",window.cancelLanesWrite);
    addEventListener("lanes-media-hide",window.cancelLanesWrite);
  }
  render();invalidate();
})();
