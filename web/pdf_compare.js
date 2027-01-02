"use strict";
(() => {
  const root = document.getElementById("pc-root");
  const el = id => root.querySelector("#pc-" + id);
  root.innerHTML = `
    <div class="pc-row"><h2>Compare PDFs</h2>
      <label>Layout <select id="pc-layout">
        <option value="facing">A · Facing pages</option>
        <option value="swipe">B · Swipe</option>
        <option value="list">C · Change list</option>
      </select></label>
      <button id="pc-clear">Clear</button>
    </div>
    <p>Choose local, unsigned PDFs up to 8 MiB and 400 pages each. Encrypted files, active links and certain annotations are unsupported. Compares previews by page number. Compare text reads embedded words on demand, including hidden content. Reading order may differ and forms or images may be missed. Clear both PDFs to let Lanes release this window in the tray.</p>
    <div class="pc-pair">
      <div><button id="pc-before">Choose original</button> <bdi id="pc-name0"></bdi></div>
      <div><button id="pc-after">Choose revision</button> <bdi id="pc-name1"></bdi></div>
    </div>
    <div class="pc-row" id="pc-nav" hidden>
      <button id="pc-prev">Previous</button><label>Page <input id="pc-page" type="number" min="1"> <span id="pc-count"></span></label>
      <button id="pc-next">Next</button><button id="pc-retry" hidden>Retry</button>
      <button id="pc-text" aria-controls="pc-text-result" hidden>Compare text</button>
      <label><input type="checkbox" id="pc-mark" checked> Highlight changes</label>
    </div>
    <p id="pc-status" role="status"></p>
    <section id="pc-text-result" hidden aria-label="Embedded text changes"></section>
    <div id="pc-stage"></div>`;
  const layout = el("layout"), stage = el("stage"), status = el("status");
  const key = "lanes-pdf-compare-layout";
  try { layout.value = localStorage.getItem(key) || "facing"; } catch {}
  if (!layout.value) layout.value = "facing";
  const docs = [null, null];
  let current = 0, revision = 0, busy = false, view = null, split = 50;
  const count = () => docs.every(Boolean) ? Math.max(...docs.map(d => d.pages.length)) : 0;
  function controls() {
    const n = count();
    window.lanesPdfCompareBusy = busy || docs.some(Boolean);
    el("before").disabled = el("after").disabled = el("page").disabled = busy;
    el("nav").hidden = !n;
    el("page").value = current + 1;
    el("page").max = n;
    el("count").textContent = "of " + n;
    el("prev").disabled = busy || !current;
    el("next").disabled = busy || current >= n - 1;
    el("text").disabled = busy;
    el("text").hidden = !view || !docs.every(d => d?.pages[current]);
    el("text").setAttribute("aria-expanded", String(!result.hidden));
    el("retry").hidden = busy || !!view;
    for (const [i,d] of docs.entries()) {
      el("name"+i).textContent = d ? d.name + " · " + d.pages.length + " pp." : "";
    }
  }
  function reset() {
    ++revision;
    clearText();
    docs.fill(null);
    view = null;
    // Keep the picker disabled until the discarded bridge call releases its lock.
    current = 0;
    stage.replaceChildren();
    status.textContent = "Choose two PDFs to begin.";
    controls();
  }
  function node(parent, tag, cls, text) {
    const child = document.createElement(tag);
    child.className = cls;
    if (text) child.textContent = text;
    parent.append(child);
    return child;
  }
  const result = el("text-result");
  function clearText() {
    result.replaceChildren();
    result.hidden = true;
    el("text").textContent = "Compare text";
  }

  // Compare whitespace-separated tokens. Bound both alignment memory and DOM work.
  function changes(a,b,budget = {cells:1000000, rows:100}) {
    let start = 0, endA = a.length, endB = b.length;
    while (start < endA && a[start] === b[start]) start++;
    while (endA > start && endB > start && a[endA-1] === b[endB-1]) { endA--; endB--; }
    const rows = [], width = endB-start+1, cells = (endA-start+1)*width;
    const lengths = cells <= budget.cells ? new Uint16Array(cells) : null;
    if (lengths) {
      budget.cells -= cells;
      for (let i=endA-1; i>=start; i--) for (let j=endB-1; j>=start; j--) {
        const at = (i-start)*width + j-start;
        lengths[at] = a[i] === b[j] ? 1+lengths[at+width+1] : Math.max(lengths[at+width],lengths[at+1]);
      }
    }
    let i=start,j=start;
    while (i<endA || j<endB) {
      if (i<endA && j<endB && a[i] === b[j]) { i++; j++; continue; }
      const x=i,y=j, contextStart=rows.length ? rows.at(-1).end : 0;
      const grouped = !lengths || rows.length >= budget.rows-1;
      if (grouped) { i=endA; j=endB; }
      else while (i<endA || j<endB) {
        if (i<endA && j<endB && a[i] === b[j]) break;
        const at = (i-start)*width + j-start;
        if (j===endB || (i<endA && lengths[at+width] >= lengths[at+1])) i++;
        else j++;
      }
      rows.push({x,y,end:i,before:a.slice(x,i),after:b.slice(y,j),context:a.slice(Math.max(contextStart,x-3),x),grouped});
    }
    return rows;
  }
  // Refine one word at a time, sharing one extra alignment and DOM budget per page.
  function detail(before,after,budget) {
    if (before.length !== 1 || after.length !== 1 || !budget.rows || !globalThis.Intl?.Segmenter) return null;
    const words = [before[0],after[0]];
    if (!words.some(w => [...w].length >= 12 ||
      /[\p{Regional_Indicator}\p{Script=Hangul}\p{Script=Han}\p{Script=Thai}\p{Script=Hiragana}\p{Script=Katakana}\p{M}\p{Extended_Pictographic}]/u.test(w))) return null;
    budget.splitter ??= new Intl.Segmenter(undefined,{granularity:"grapheme"});
    const [a,b] = words.map(w => Array.from(budget.splitter.segment(w),part => part.segment));
    const edits = changes(a,b,budget);
    budget.rows -= edits.length;
    return {a,b,edits};
  }
  function inline(line,tag,{a,b,edits}) {
    const original = tag === "del", parts = original ? a : b;
    const text = node(line,"bdi","");
    text.dir = "auto";
    let cursor = 0;
    for (const edit of edits) {
      const start = original ? edit.x : edit.y;
      const changed = original ? edit.before : edit.after;
      if (cursor < start) text.append(parts.slice(cursor,start).join(""));
      if (changed.length) node(text,tag,"",changed.join(""));
      cursor = start + changed.length;
    }
    if (cursor < parts.length) text.append(parts.slice(cursor).join(""));
  }
  el("text").onclick = async () => {
    if (busy || !view || !docs.every(d => d?.pages[current])) return;
    if (!result.hidden) { clearText(); controls(); return; }
    const token = ++revision;
    busy = true;
    result.hidden = false;
    el("text").textContent = "Hide text changes";
    controls();
    const note = node(result,"p","","Reading embedded text locally...");
    note.setAttribute("role","status");
    try {
      const pages = [];
      for (const doc of docs) {
        const reply = await window.pywebview.api.pdf_editor("text",{page:current},doc.data);
        if (token !== revision) return;
        if (reply?.error || typeof reply?.text !== "string" || [...reply.text].length > 12000) throw Error();
        pages.push(reply.text.match(/\S+/gu) || []);
      }
      if (!pages.every(p => p.length)) {
        note.textContent = "No embedded text found on one or both pages. Scans may need OCR.";
        return;
      }
      const rows = changes(...pages);
      note.textContent = rows.length ? "Text changes on page " + (current+1) :
        "No differences in extracted words. Spacing and line breaks are ignored.";
      let grouped = rows.at(-1)?.grouped;
      const budget = {cells:1000000,rows:100};
      for (const {before,after,context} of rows) {
        const refined = detail(before,after,budget);
        if (refined?.edits.at(-1)?.grouped) grouped = true;
        const row = node(result,"div","pc-text-row");
        if (context.length) node(row,"bdi","",context.join(" ")+" ...");
        for (const [label,tag,words] of [["Original","del",before],["Revision","ins",after]]) {
          const line = node(row,"div","",label+" ");
          if (refined) inline(line,tag,refined);
          else node(line,words.length ? tag : "span","",words.length ? words.join(" ") : "(none)").dir = "auto";
        }
      }
      if (grouped) note.textContent += " (large changes grouped together)";
    } catch {
      if (token === revision) note.textContent = "Could not read this page. Text comparison supports up to 12,000 characters per page. The previews remain available.";
    } finally {
      busy = false;
      controls();
    }
  };
  async function render(doc, index) {
    if (!doc.pages[index]) return null;
    const reply = await window.pywebview.api.pdf_editor("preview", {page:index}, doc.data);
    if (reply.error || !reply.image?.startsWith("data:image/png;base64,")) throw Error();
    const img = new Image();
    img.src = reply.image;
    await img.decode();
    // The 100-unit probe and final Windows render round independently at fractional DPI.
    if (Math.max(img.naturalWidth,img.naturalHeight) > 1410 || Math.min(img.naturalWidth,img.naturalHeight) < 136) throw Error();
    return img;
  }
  function compare(images) {
    const width = Math.max(...images.map(img => img?.naturalWidth || 0));
    const height = Math.max(...images.map(img => img?.naturalHeight || 0));
    // Keep the renderer's aspect ratio, top-left aligned on a common white sheet.
    const pixels = images.map(img => {
      if (!img) return null;
      const canvas = document.createElement("canvas");
      canvas.width = width;
      canvas.height = height;
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#fff";
      ctx.fillRect(0,0,width,height);
      ctx.drawImage(img,0,0);
      return new Uint32Array(ctx.getImageData(0,0,width,height).data.buffer);
    });
    const areas = [];
    if (!images.every(Boolean)) areas.push({left:0,top:0,right:width,bottom:height});
    else for (let y=0; y<height; y++) {
      let left = width, right = 0;
      for (let x=0,i=y*width; x<width; x++,i++) {
        if (pixels[0][i] !== pixels[1][i]) {
          if (x < left) left = x;
          right = x+1;
        }
      }
      if (!right) continue;
      // Group nearby scan lines, bounding the number of markers for noisy pages.
      const last = areas.at(-1);
      if (!last || (y-last.bottom >= 5 && areas.length < 50)) {
        areas.push({left,top:y,right,bottom:y+1});
      } else {
        last.left = Math.min(last.left,left);
        last.right = Math.max(last.right,right);
        last.bottom = y+1;
      }
    }
    return {images,width,height,areas};
  }
  function summary() {
    const [a,b] = docs.map(d => d.pages[current]);
    if (!a || !b) return a ? "Page removed from revision." : "Page added in revision.";
    const n = view.areas.length;
    const size = a.width !== b.width || a.height !== b.height
      ? " Page size changed from " + a.width + " × " + a.height + " to " + b.width + " × " + b.height + " pt." : "";
    return (n ? n + " changed " + (n===1?"area":"areas") + " on this page." : "No visible pixel differences on this page.") + size;
  }
  function draw() {
    stage.replaceChildren();
    if (!view) return;
    const {width:w,height:h,images,areas} = view;
    stage.className = "pc-" + layout.value;
    const names = ["Original","Revision"];
    function sheet(label) {
      const figure = node(stage,"figure","pc-figure");
      node(figure,"figcaption","",label);
      const paper = node(figure,"div","pc-paper");
      paper.style.aspectRatio = w + "/" + h;
      paper.style.maxWidth = 80*w/h + "vh";
      paper.style.marginInline = "auto";
      return paper;
    }
    function layer(paper,i) {
      const img = images[i];
      const pane = node(paper,"div","pc-layer",img ? "" : "No page in " + names[i].toLowerCase());
      if (img) {
        img.alt = names[i] + ", page " + (current+1);
        img.style.width = 100*img.naturalWidth/w + "%";
        pane.append(img);
      }
      return pane;
    }
    function mark(paper) {
      return areas.map(({left,top,right,bottom}) => {
        const box = node(paper,"div","pc-box");
        Object.assign(box.style,{left:100*left/w+"%",top:100*top/h+"%",width:100*(right-left)/w+"%",height:100*(bottom-top)/h+"%"});
        return box;
      });
    }
    if (layout.value === "facing") {
      names.forEach((label,i) => {
        const paper = sheet(label);
        layer(paper,i);
        if (images[i]) mark(paper);
      });
    } else if (layout.value === "swipe") {
      const paper = sheet("Original on the left · Revision on the right");
      layer(paper,0);
      const overlay = layer(paper,1);
      mark(paper);
      const line = node(paper,"div","pc-line");
      const range = node(paper,"input","pc-slider");
      range.type = "range";
      range.setAttribute("aria-label","Original page percentage");
      range.value = split;
      range.oninput = () => {
        split = Number(range.value);
        overlay.style.clipPath = "inset(0 0 0 " + split + "%)";
        line.style.left = split + "%";
      };
      range.oninput();
    } else {
      const i = images[1] ? 1 : 0;
      const paper = sheet(names[i]);
      layer(paper,i);
      const boxes = mark(paper);
      const list = node(stage,"div","pc-changes");
      node(list,"h3","","Changes on page " + (current+1));
      if (!areas.length) node(list,"p","",summary());
      const crop = node(list,"div","pc-crops");
      const buttons = areas.map(({left,top,right,bottom},k) => {
        const button = node(list,"button","","Area " + (k+1) + " · " + Math.floor(top*100/h) + "–" + Math.ceil(bottom*100/h) + "% down");
        button.onclick = () => {
          boxes.forEach((box,j) => box.classList.toggle("pc-selected",k===j));
          buttons.forEach((b,j) => b.setAttribute("aria-pressed",String(k===j)));
          crop.replaceChildren();
          images.forEach((img,j) => {
            if (!img) return;
            node(crop,"div","",names[j]);
            const canvas = node(crop,"canvas","");
            const x = Math.max(0,left-10), y = Math.max(0,top-10);
            canvas.width = Math.min(w,right+10)-x;
            canvas.height = Math.min(h,bottom+10)-y;
            canvas.setAttribute("aria-label",names[j] + " area " + (k+1));
            canvas.getContext("2d").drawImage(img,-x,-y);
          });
        };
        return button;
      });
      buttons[0]?.click();
    }
  }
  async function run(index, pick) {
    if (busy) return;
    const token = ++revision;
    busy = true;
    controls();
    try {
      if (pick !== undefined) {
        status.textContent = "Choose a local PDF…";
        const result = await window.pywebview.api.pdf_compare_pick();
        if (token !== revision) return;
        if (result.cancelled || result.error || !result.pages?.length) {
          status.textContent = (result.error || "Selection cancelled.") + (view ? " Previous comparison retained. " + summary() : "");
          return;
        }
        docs[pick] = result;
      }
      clearText();
      current = index;
      view = null;
      stage.replaceChildren();
      controls();
      if (!count()) {
        status.textContent = "Choose the other PDF to compare.";
        return;
      }
      status.textContent = "Rendering page " + (index+1) + " locally…";
      const images = [];
      for (const doc of docs) {
        images.push(await render(doc,index));
        if (token !== revision) return;
      }
      view = compare(images);
      draw();
      status.textContent = summary();
    } catch {
      if (token === revision) status.textContent = view ? "Could not load that PDF. Previous comparison retained." : "Could not display this page. Try another page or PDF.";
    } finally {
      busy = false;
      controls();
    }
  }
  el("before").onclick = () => run(0,0);
  el("after").onclick = () => run(0,1);
  el("prev").onclick = () => run(current-1);
  el("next").onclick = () => run(current+1);
  el("retry").onclick = () => run(current);
  el("page").onchange = event => {
    const n = event.target.valueAsNumber;
    if (Number.isInteger(n) && n >= 1 && n <= count()) run(n-1);
    else controls();
  };
  el("clear").onclick = reset;
  el("mark").onchange = () => root.classList.toggle("pc-unmarked",!el("mark").checked);
  layout.onchange = () => {
    try { localStorage.setItem(key,layout.value); } catch {}
    draw();
  };
  reset();
})();
