// Convert: a list of files, what each should become, and one button.
const CV = { s: null, crop: null, sig: "", helper: "" };
const CV_Q = { high: "High quality", medium: "Medium quality", small: "Small files" };
const CV_SIDE = { 0: "Full size", 3840: "Up to 4K", 1920: "Up to 1920", 1280: "Up to 1280" };
const CV_NAME = { DOCX: "Word (DOCX)", DOC: "Old Word (DOC)", XLSX: "Excel (XLSX)", XLS: "Old Excel (XLS)", PPTX: "PowerPoint (PPTX)", PPT: "Old PowerPoint", TXT: "Plain text", HTML: "Web page" };
const CV_SOUND = ["MP3", "M4A", "WAV", "FLAC", "Opus", "OGG", "AAC", "AIFF", "WMA"];
const cvKinds = r => {  // a film's kinds in two groups, so sound only is easy to find
  const opt = l => l.map(t => `<option value="${esc(t)}" ${t === r.to ? "selected" : ""}>${esc(CV_NAME[t] || t)}</option>`).join(""), snd = r.can.filter(t => CV_SOUND.includes(t));
  return r.kind === "video" ? `<optgroup label="Video">${opt(r.can.filter(t => !snd.includes(t)))}</optgroup><optgroup label="Only the sound">${opt(snd)}</optgroup>` : opt(r.can);
};
const loadConvert = pagePoll("convert", 400, () => call("convert_state"), s => {
  CV.s = s;
  cvDraw();
  return s.running || s.helper.busy;
});
const cvState = r => r.state === "done" ? `${fmtB(r.after)}<button class="btn sm ghost" data-show="${esc(r.id)}">Show</button><button class="btn sm" data-open="${esc(r.id)}">Open</button>`
  : r.state === "working" ? (r.kind === "image" || !r.pct ? "Working…" : `${r.pct}%<div class="st-track"><i style="width:${r.pct}%"></i></div>`) : r.state === "waiting" ? (CV.s.waiting ? "After your game" : "Waiting") : r.state === "failed" ? esc(r.error) : r.state === "stopped" ? "Stopped" : "";
function cvDraw() {
  const s = CV.s, rows = s.rows, todo = rows.filter(r => ["ready", "failed", "stopped"].includes(r.state)), h = s.helper;
  if (CV.helper && !h.busy && h.msg) toast(h.msg, h.ok ? 3200 : 7000);
  CV.helper = h.busy;
  $("#cv-drop").classList.toggle("less", !!rows.length);
  $("#cv-need").hidden = s.ffmpeg || !rows.some(r => ["audio", "video"].includes(r.kind));
  $("#cv-office").hidden = !rows.some(r => r.short); $("#cv-libre").disabled = !!h.busy; $("#cv-libre").textContent = h.busy === "libreoffice" ? "Getting it…" : "Get LibreOffice…";
  $("#cv-get").disabled = !!h.busy; $("#cv-get").textContent = h.busy === "ffmpeg" ? "Getting it…" : "Get ffmpeg…";
  const sig = JSON.stringify(rows.map(r => [r.id, r.to, r.can, r.name, r.size, r.kind, r.media_box]));
  if (sig !== CV.sig) {  // the list itself changed; otherwise only the last column moves
    CV.sig = sig; const had = document.activeElement?.dataset?.to;
    $("#cv-list").innerHTML = rows.map(r => { const live = ["waiting", "working"].includes(r.state), id = esc(r.id); return `<div class="cv-r" data-id="${id}">${r.kind === "audio" ? icon("music") : ["doc", "sheet", "slides"].includes(r.kind) ? icon("file") : `<span class="fx-t" data-cvpic="${id}"></span>`}<span><b title="${esc(r.name)}">${esc(r.name)}</b><small>${{ image: "Picture", audio: "Sound", video: "Video", doc: "Document", sheet: "Spreadsheet", slides: "Slides", pdf: "PDF" }[r.kind]} · ${fmtB(r.size)}${r.media_box ? " · Crop "+esc(r.media_box.slice(2).join(" × ")) : ""}</small>${r.kind==="video" || /\.gif$/i.test(r.name) ? '<button class="btn sm" data-media-crop="'+id+'">Crop…</button>' : ""}</span>
      <label class="cv-to">to<select class="field" data-to="${id}" aria-label="What ${esc(r.name)} becomes" ${live ? "disabled" : ""}>${cvKinds(r)}</select></label><span class="cv-st"></span><button class="cv-x" data-rm="${id}" aria-label="Take ${esc(r.name)} off the list" ${live ? "disabled" : ""}>×</button></div>`; }).join("");
    CV.nodes = $$(".cv-r", $("#cv-list")).map(row => ({ status: $(".cv-st", row), to: $("select", row), crop: $("[data-media-crop]", row), remove: $("[data-rm]", row) }));
    if (had) CV.nodes.find(n => n.to.dataset.to === had)?.to.focus({ preventScroll: true });
    $$("[data-cvpic]").forEach(async e => { const u = await api.convert_picture(+e.dataset.cvpic).catch(() => ""); if (u) e.style.backgroundImage = `url("${u}")`; });
  }
  rows.forEach((r, i) => {
    const { status, to, remove } = CV.nodes[i], live = ["waiting", "working"].includes(r.state);
    if (to.disabled !== live) to.disabled = remove.disabled = live;
    const cropButton=CV.nodes[i].crop;
    if(cropButton) {cropButton.hidden=r.state==="done";cropButton.disabled=s.running;}
    setVal(status, cvState(r));
    status.classList.toggle("bad", r.state === "failed");
  });
  $("#cv-go").hidden = !rows.length;
  $("#cv-start").textContent = s.running ? "Stop" : todo.length ? `Convert ${todo.length === 1 ? "1 file" : `${todo.length} files`}` : "All done";
  $("#cv-start").disabled = !!CV.starting || (!s.running && !todo.length); $("#cv-start").classList.toggle("primary", !s.running);
  $("#cv-quality").textContent = CV_Q[s.options.quality];
  $("#cv-folder").textContent = s.options.folder ? `Save to ${s.options.folder.replace(/\\+$/, "").split("\\").pop()}` : "Save next to the originals"; $("#cv-folder").title = s.options.folder;
  if (!rows.length) CV.crop=null;
  const cropSize=s.running ? s.crop : CV.crop?.size;
  $("#cv-more").textContent = (cropSize ? "Center crop "+cropSize.join(" × ") : CV_SIDE[s.options.side] ?? `Up to ${s.options.side} px`) + (s.options.clean ? ", details removed" : "");
  $("#cv-more").disabled = $("#cv-quality").disabled = $("#cv-folder").disabled = $("#cv-clear").disabled = s.running;
  const did = rows.filter(r => r.state === "done"), was = did.reduce((a, r) => a + r.size, 0), now = did.reduce((a, r) => a + r.after, 0);
  setVal($("#cv-said"), s.waiting ? "Waiting for your game to end" : !s.running && did.length && now < was ? `${fmtB(was - now)} smaller than the originals` : "");
}
async function cvAdd(paths) { const why = await call("convert_add", paths); if (why) toast(why); loadConvert(); }
const cvDrop = $("#cv-drop"), cvPage = $("#v-convert");
cvDrop.onclick = e => busy(e.currentTarget, async () => { const why = await call("convert_pick"); if (why) toast(why); loadConvert(); });
cvPage.addEventListener("dragover", e => { if (e.dataTransfer.types.includes("Files")) { e.dataTransfer.dropEffect = "copy"; cvDrop.classList.add("over"); } });
for (const t of ["dragleave", "drop"]) cvPage.addEventListener(t, () => cvDrop.classList.remove("over"));  // the paths come from Windows: see filesDropped
$("#cv-get").onclick = async e => { if (await busy(e.currentTarget, async () => { const why = await getHelper("ffmpeg"); if (why) toast(why); return 1; })) loadConvert(); };
$("#cv-libre").onclick = async e => { if (await busy(e.currentTarget, async () => { const why = await getHelper("libreoffice"); if (why) toast(why); return 1; })) loadConvert(); };
$("#cv-more").onclick = e => {
  const set = (k,v) => async () => {
    const why = await call("convert_option", k, v);
    if (why) toast(why);
    else if(k==="side") CV.crop=null;
    loadConvert();
  };
  const side = CV.s.options.side;
  const custom = async () => {
    const reply = await modal({title:"Custom size",ok:"Use size",
      body:"Limit the longest side of pictures and video without enlarging them. Use an even number from 64 to 8192.",
      fields:[{label:"Longest side in pixels",value:String(side || 1920)}]});
    if (!reply) return;
    const text = reply[0].trim(), pixels = Number(text);
    if (!/^[0-9]{2,4}$/.test(text) || pixels<64 || pixels>8192 || pixels%2)
      return toast("Enter an even number from 64 to 8192.");
    await set("side",pixels)();
  };
  const exact = async () => {
    const pending=CV.s.rows.filter(r=>["ready","failed","stopped"].includes(r.state));
    if(!pending.length || pending.some(r=>r.kind!=="image" || r.to==="ICO" || /\.ico$/i.test(r.name)))
      return toast("Choose a batch of still pictures without icons first.");
    const size=CV.crop?.size || [1280,720];
    const reply=await modal({title:"Exact center crop",ok:"Use crop",
      body:"Trim edges and resize still pictures for this batch only. Smaller pictures and animations will show as failed. Retrying uses normal sizing unless you choose a crop again. Convert camera files to PNG first. Use even sizes from 64 to 8192 pixels, up to 16 megapixels.",
      fields:[{label:"Width in pixels",value:String(size[0])},{label:"Height in pixels",value:String(size[1])}]});
    if(!reply)return;
    const dims=reply.map(v=>Number(v.trim()));
    if(reply.some(v=>!/^[0-9]{2,4}$/.test(v.trim())) || dims.some(n=>n<64 || n>8192 || n%2) || dims[0]*dims[1]>16000000)
      return toast("Use even dimensions from 64 to 8192 pixels, up to 16 megapixels.");
    CV.crop={size:dims,ids:pending.map(r=>r.id)};
    cvDraw();
  };
  popMenu(e.currentTarget, [{head:"Picture and video size"},
    ...[0,3840,1920,1280].map(n=>({label:CV_SIDE[n],on:!CV.crop && side===n,run:set("side",n)})),
    {label:CV_SIDE[side]?"Custom size…":`Custom size · ${side} px`,on:!CV.crop && !CV_SIDE[side],run:custom},
    {label:"Exact center crop…",on:!!CV.crop,run:exact},
    "-",{label:"Remove hidden details, like the place",on:CV.s.options.clean,run:set("clean",!CV.s.options.clean)}]);
};
$("#cv-start").onclick = async e => {
  const b = e.currentTarget;
  if (!CV.s || CV.starting) return;
  CV.starting = b.disabled = true;
  try {
    if (CV.s.running) await call("convert_stop");
    else {
      const crop=CV.crop;
      const why=crop ? await call("convert_start",crop.size,crop.ids) : await call("convert_start");
      if(why)toast(why);
      else if(CV.crop===crop)CV.crop=null;
    }
    await loadConvert();
  } finally {
    CV.starting = false;
    b.disabled = !CV.s.running && !CV.s.rows.some(r => ["ready", "failed", "stopped"].includes(r.state));
  }
};
$("#cv-clear").onclick = async e => { if (await busy(e.currentTarget, async () => { await call("convert_remove"); return 1; })) loadConvert(); };
$("#cv-quality").onclick = e => popMenu(e.currentTarget, Object.entries(CV_Q).map(([k, t]) => ({ label: t, on: CV.s.options.quality === k, run: async () => { await call("convert_option", "quality", k); loadConvert(); } })));
$("#cv-folder").onclick = e => popMenu(e.currentTarget, [{ label: "Next to the originals", on: !CV.s.options.folder, run: async () => { await call("convert_option", "folder", ""); loadConvert(); } },
  { label: "Choose a folder…", on: !!CV.s.options.folder, run: async () => { const p = await call("pick_folder"); if (p) { const why = await call("convert_option", "folder", p); if (why) toast(why); loadConvert(); } } }]);
$("#cv-list").addEventListener("change", async e => {
  const id = +e.target.dataset.to, to = e.target.value, r = CV.s.rows.find(x => x.id === id); if (!r) return;
  await call("convert_to", id, to); if (!await loadConvert()) return;
  if (CV.s.rows.find(x => x.id === id)?.to !== to) return;
  const more = CV.s.rows.filter(x => x.id !== id && x.kind === r.kind && x.to !== to && x.can.includes(to) && !["waiting", "working"].includes(x.state));
  if (more.length) {
    setVal($("#cv-said"), `<button class="btn sm ghost" id="cv-all">Set ${more.length} more to ${esc(to)}</button>`);
    $("#cv-all").onclick = e => busy(e.currentTarget, async () => {
      for (const x of more) await call("convert_to", x.id, to);
      await loadConvert();
    });
  }
});
$("#cv-list").addEventListener("click", e => {
  const b = e.target.closest("button"), d = b?.dataset; if (!d) return;
  busy(b, async () => {
    if (d.mediaCrop) {
      const row = CV.s.rows.find(r=>r.id===Number(d.mediaCrop));
      if (!row || CV.s.running) return;
      if (!window.openMediaCrop) {
        const style=document.createElement("link");
        style.rel="stylesheet";style.href="media_crop.css";document.head.append(style);
        await new Promise(resolve=>{
          const script=document.createElement("script");
          script.src="media_crop.js";
          script.onload=script.onerror=resolve;
          document.head.append(script);
        });
      }
      if (!window.openMediaCrop) return toast("Couldn't load Crop. Try again.");
      return window.openMediaCrop(row);
    }
    if (d.rm) { await call("convert_remove", +d.rm); return loadConvert(); }
    const id = d.open || d.show; if (id) { const why = await call("convert_open", +id, !!d.show); if (why) toast(why); }
  });
});
