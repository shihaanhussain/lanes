/* Loaded on demand. The backend owns all paths, limits, queue state and writes. */
(() => {
  "use strict";
  const reserve = 512 * 1024 ** 2, pageSize = 60;
  const bytes = n => {
    if (!Number.isSafeInteger(n) || n < 0) return "Unknown";
    const i = n ? Math.min(4, Math.floor(Math.log2(n) / 10)) : 0;
    return (n / 1024 ** i).toLocaleString(undefined, {maximumFractionDigits: 2}) + " " + ["B","KiB","MiB","GiB","TiB"][i];
  };
  const btn = (action, text, primary=false) =>
    `<button type="button" class="btn${primary?" primary":""}" data-ar="${action}">${text}</button>`;
  const title = (name, note) =>
    `<div class="ar-title"><span class="ar-icon">${icon("layers")}</span><div><h2>${esc(name)}</h2><small>${esc(note)}</small></div></div>`;
  const statusNames = {waiting:"Waiting",running:"Extracting",done:"Complete",failed:"Failed",cancelled:"Cancelled"};
  const running = j => j.status==="waiting" || j.status==="running";

  window.openArchives = async (path=null) => {
    if (document.querySelector(".ar-bg")) return;
    let layout;
    try { layout=localStorage.getItem("lanes-archive-layout"); } catch {}
    if (!["quick","review","queue"].includes(layout)) layout="review";
    const bg=document.createElement("div");
    bg.className="modal-bg ar-bg";
    bg.innerHTML=`<section class="ar-panel" role="dialog" aria-label="Archives">
      <div class="ar-head">${icon("folder")} Files <span>/</span> Archives <div></div>
        ${btn("queue","Queue")}${btn("pick","Add archive")}${btn("close","Close")}
      </div>
      <div class="ar-feedback" role="status"></div><div class="ar-body"></div>
    </section>`;
    const get = selector => bg.querySelector(selector);
    const body=get(".ar-body"), feedback=get(".ar-feedback");
    let scan=null, destination="", free=null, selected=new Set(), files=[], visible=[], page=0;
    let busy=false, timer, viewingQueue=false, pollId=0, jobs=[];
    function discard(){
      if(scan?.id)api.archive_discard(scan.id).catch(()=>{});
      scan=null;
    }
    window.addEventListener("pagehide",discard,{once:true});
    const close = () => {
      if (busy) return;
      stopPolling();
      discard();
      window.removeEventListener("pagehide",discard);
      document.removeEventListener("visibilitychange", visibility);
      unmount();
    };
    const unmount=mountModal(bg,close,get('[data-ar="close"]'));
    const message=(text,bad=false)=>{
      feedback.textContent=text;
      feedback.classList.toggle("ar-error",bad);
    };
    function stopPolling(){
      clearTimeout(timer);
      pollId++;
    }
    function visibility(){
      stopPolling();
      if (viewingQueue && !document.hidden && !busy) refresh();
    }
    document.addEventListener("visibilitychange", visibility);
    function showQueue(){
      discard(); files=[]; selected.clear(); visible=[];
      viewingQueue=true;
      bg.classList.remove("ar-quick");
      get('[data-ar="queue"]').hidden=true;
      get('[data-ar="pick"]').hidden=false;
      body.innerHTML=`<div class="ar-line"><h2>Extraction queue</h2>${btn("refresh","Refresh")}</div>
        <p>One archive at a time. You can close this window while a job runs.</p><div class="ar-jobs"></div>`;
      drawJobs();
    }
    function drawJobs(){
      const area=get(".ar-jobs");
      const focus=document.activeElement?.closest(".ar-job")?.dataset.id;
      area.innerHTML=jobs.length?jobs.map((j,i)=>{
        const total=Number(j.total), done=Number(j.done);
        const progress=total>0 && done>=0 ? Math.min(100,Math.floor(100*done/total)) : null;
        return `<div class="ar-job" data-id="${esc(j.id)}">
          <div class="ar-line">${title(j.name,j.destination)}
            <b class="${j.status==="failed"?"ar-error":j.status==="done"?"ar-good":""}">${esc(statusNames[j.status]||"Unknown")}</b>
            ${running(j)?btn("cancel-"+i,"Cancel"):""}</div>
          ${j.status==="running"?`<progress aria-label="Extraction" max="100" ${progress===null?"":'value="'+progress+'"'}></progress>
            <small>${bytes(done)} of ${bytes(total)}${progress===null?"":" · "+progress+"%"}</small>`:""}
          ${j.message?`<p>${esc(j.message)}</p>`:""}</div>`;
      }).join(""):'<div class="ar-empty">Choose Add archive to open a ZIP, 7z or RAR file. For multipart archives, choose the first part.</div>';
      if (focus) [...area.children].find(n=>n.dataset.id===focus)?.querySelector("button")?.focus({preventScroll:true});
    }
    async function refresh(){
      stopPolling();
      if (!viewingQueue || !bg.isConnected || document.hidden || busy) return;
      const id=pollId;
      try {
        const result=await call("archive_jobs");
        if (id!==pollId || !bg.isConnected || !viewingQueue || document.hidden) return;
        if (!Array.isArray(result)) throw Error("Could not read the extraction queue.");
        jobs=result;
        drawJobs();
        if (jobs.some(running)) timer=setTimeout(refresh,900);
      } catch (err) {
        if (id===pollId) message(err.message||"Could not read the queue. Try Refresh.",true);
      }
    }
    function amount(){
      let sum=0;
      for (const index of selected) {
        const size=scan.rows[index].size;
        if (!Number.isSafeInteger(size)||size<0) return NaN;
        sum+=size;
      }
      return sum;
    }
    function update(){
      const total=amount(), count=selected.size;
      const error=!count?"Select a file to extract.":
        !Number.isSafeInteger(total)?"Size unavailable. Extraction is blocked.":
        !destination || !Number.isSafeInteger(free) || free<0?"Choose a folder with known free space.":
        total>free-reserve?"Choose a larger drive or fewer files. Lanes keeps 512 MiB free.":"";
      get(".ar-dest b").textContent=destination.replace(/[\\/]+$/,"")+"\\"+scan.folder;
      get(".ar-space").textContent=bytes(free)+" free";
      get(".ar-required").textContent=bytes(total)+" needed";
      get(".ar-issue").textContent=error;
      get(".ar-count").textContent=count+" of "+files.length+" files selected";
      const run=get('[data-ar="extract"]');
      run.disabled=!!error;
      run.textContent=(layout==="queue"?"Add to queue":"Extract")+" · "+bytes(total);
      const all=get(".ar-all");
      if (all) {
        const choices=visible.filter(i=>scan.rows[i].kind==="file");
        const included=choices.filter(i=>selected.has(i)).length;
        all.disabled=!choices.length;
        all.indeterminate=included>0 && included<choices.length;
        all.checked=!!included && included===choices.length;
      }
    }
    function drawRows(){
      const pages=Math.max(1,Math.ceil(visible.length/pageSize));
      const part=visible.slice(page*pageSize,(page+1)*pageSize);
      get(".ar-rows").innerHTML=part.map(i=>{
        const r=scan.rows[i], file=r.kind==="file", dir=r.kind==="dir";
        return `<label class="ar-row">
          <input type="checkbox" data-row="${i}" ${file?"":"disabled"} ${selected.has(i)?"checked":""}>
          ${icon(dir?"folder":"file")}<bdi>${esc(r.name)}</bdi><small>${dir?"Folder":file?bytes(r.size):"Blocked"}</small>
          </label>`;
      }).join("") || "<p>No matching files.</p>";
      get(".ar-pages").hidden=pages===1;
      get(".ar-pages small").textContent=(page+1)+" / "+pages;
      get('[data-ar="prev"]').disabled=page===0;
      get('[data-ar="next"]').disabled=page+1===pages;
      update();
    }
    function review(quick){
      viewingQueue=false;
      bg.classList.toggle("ar-quick",quick);
      get('[data-ar="queue"]').hidden=false;
      get('[data-ar="pick"]').hidden=true;
      const blocked=scan.rows.filter(r=>!["file","dir"].includes(r.kind)).length;
      body.innerHTML=`
        <div class="ar-line">${title(scan.name,files.length+" files · "+bytes(files.reduce((n,i)=>n+scan.rows[i].size,0))+" unpacked")}
        ${scan.parts>1?`<b class="ar-good">${esc(scan.parts)} parts found</b>`:""}</div>
        ${blocked?`<p class="ar-error">${blocked} blocked entries will be skipped.</p>`:""}
        <div class="ar-grid">
          ${quick?"":`<section><div class="ar-line"><h3>Contents</h3><input class="field ar-query" type="search" placeholder="Find a file" aria-label="Find a file"></div>
          <label class="ar-row"><input type="checkbox" class="ar-all"> Select all matching files</label>
          <div class="ar-rows"></div>
          <div class="ar-pages ar-line">${btn("prev","Previous")}<small></small>${btn("next","Next")}</div></section>`}
          <aside>
            <h3>${quick?"Extract files":"Extract selection"}</h3><small class="ar-count"></small>
            <h4>Extract to</h4><div class="ar-dest">${icon("folder")}<b></b>${btn("folder","Change")}</div>
            <div class="ar-line"><small class="ar-space"></small><small class="ar-required"></small></div>
            <p class="ar-issue ar-error" role="status"></p>
            <p class="ar-note">${icon("shield")} Unsafe paths are blocked. Existing files stay untouched.</p>
            ${quick?btn("review","Review files"):""}${btn("extract","Extract",true)}
          </aside>
        </div>`;
      visible=scan.rows.map((r,i)=>i);page=0;
      if (quick) update();else drawRows();
    }
    async function action(name){
      if (busy || !bg.isConnected) return;
      if (name==="close") return close();
      if (name==="next"||name==="prev") {page+=name==="next"?1:-1;drawRows();return;}
      if (name==="review") {review(false);return;}
      stopPolling();
      busy=true;
      bg.setAttribute("aria-busy","true");
      body.inert=true;
      message("");
      try {
        if (name==="queue") showQueue();
        if (name==="pick" || name==="open"){
          const chosen=name==="open"?path:await call("archive_pick");
          if (!chosen) return;
          message("Checking archive and available space…");
          const data=await call("archive_scan",chosen);
          if (!data?.id || !Array.isArray(data.rows)) throw Error(data?.error||"Could not inspect the archive.");
          scan=data;destination=data.destination;free=data.free;
          files=[];
          data.rows.forEach((r,i)=>{if (r.kind==="file") files.push(i);});
          selected=new Set(files);
          message("");
          review(layout==="quick");
        }
        if (name==="folder"){
          const folder=await call("archive_folder");
          if (folder){
            const available=await call("archive_free",folder);
            if (!Number.isSafeInteger(available)||available<0) throw Error("Cannot check the available space in this folder.");
            destination=folder;free=available;update();
          }
        }
        if (name==="extract"){
          if (get('[data-ar="extract"]').disabled) return;
          const job=await call("archive_add",scan.id,destination,[...selected].sort((a,b)=>a-b));
          if (!job) throw Error("Could not add this job. Check the destination and try again.");
          showQueue();
        }
        if (name.startsWith("cancel-")){
          const job=jobs[Number(name.slice(7))];
          const ok=await call("archive_cancel",job.id);
          message(ok?"Cancellation requested.":"This job can no longer be cancelled.",!ok);
        }
      } catch (err) {
        message(err.message||"Could not complete this operation.",true);
      } finally {
        busy=false;
        body.inert=false;
        bg.removeAttribute("aria-busy");
        if (viewingQueue) refresh();
      }
    }
    bg.onclick=e=>{
      const button=e.target.closest("[data-ar]");
      if (button) action(button.dataset.ar);
    };
    body.oninput=e=>{
      if (!e.target.matches(".ar-query")) return;
      const q=e.target.value.toLowerCase().trim();
      visible=[];
      scan.rows.forEach((r,i)=>{if (r.name.toLowerCase().includes(q)) visible.push(i);});
      page=0;drawRows();
    };
    body.onchange=e=>{
      const el=e.target;
      if (el.matches(".ar-all")){
        for (const i of visible) if (scan.rows[i].kind==="file") el.checked?selected.add(i):selected.delete(i);
        drawRows();
      } else if (el.matches("[data-row]")){
        const i=Number(el.dataset.row);
        if (scan.rows[i].kind==="file") el.checked?selected.add(i):selected.delete(i);
        update();
      }
    };
    showQueue();
    if (path) await action("open");
    else if (layout==="queue") await refresh();
    else await action("pick");
  };
})();
