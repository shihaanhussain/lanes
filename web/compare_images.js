"use strict";
(() => {
  const root = document.getElementById("lc-root");
  const el = id => root.querySelector("#lc-" + id);
  root.innerHTML = `
    <div class="lc-row"><h2>Compare images</h2><button id="lc-reset">Clear images</button></div>
    <p>Choose two local PNG, JPEG or WebP files. Up to 24 MiB and 16 megapixels each. Only the layout is remembered. Animated files show a still frame.</p>
    <div class="lc-files">
      <label>Original<input type="file" accept=".png,.jpg,.jpeg,.webp" id="lc-before"><small id="lc-before-info"></small></label>
      <label>Edited<input type="file" accept=".png,.jpg,.jpeg,.webp" id="lc-after"><small id="lc-after-info"></small></label>
    </div>
    <div class="lc-row" role="group" aria-label="Comparison layout">
      <button data-lc-layout="split">Split view</button><button data-lc-layout="pair">Side by side</button>
      <button data-lc-layout="overlay">Overlay</button>
    </div>
    <div id="lc-stage" tabindex="0" role="group" aria-label="Image comparison" aria-describedby="lc-help" hidden>
      <div id="lc-layers"><canvas id="lc-left" width="1" height="1" aria-label="Original image"></canvas>
      <canvas id="lc-right" width="1" height="1" aria-label="Edited image"></canvas></div>
      <span id="lc-line" aria-hidden="true">↔</span>
    </div>
    <div id="lc-tools" hidden>
      <div class="lc-row" id="lc-cut"><label>Split position <input id="lc-wipe" type="range" value="50"></label>
        <output for="lc-wipe" id="lc-position"></output><button id="lc-center">Centre split</button></div>
      <div class="lc-row" id="lc-mix"><button id="lc-original">Original</button>
        <input id="lc-blend" type="range" value="65" aria-label="Edited opacity">
        <button id="lc-edited">Edited</button><output for="lc-blend" id="lc-opacity"></output></div>
      <div class="lc-row"><label>Linked zoom <input id="lc-zoom" type="range" min="1" max="8" step="0.25" value="1"></label>
        <output for="lc-zoom" id="lc-factor"></output><button id="lc-fit">Fit both</button></div>
      <small id="lc-help"></small>
    </div>
    <p role="status" id="lc-status"></p>`;

  // Validate the compressed header before invoking the browser decoder. Keep
  // the same format and pixel limits as Toolbox's image worker.
  function dimensions(bytes) {
    const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    if (bytes.length >= 24 && v.getUint32(0)===0x89504e47 && v.getUint32(4)===0x0d0a1a0a &&
        v.getUint32(8)===13 && v.getUint32(12)===0x49484452)
      return [v.getUint32(16),v.getUint32(20)];
    if (bytes.length >= 30 && v.getUint32(0)===0x52494646 && v.getUint32(8)===0x57454250) {
      const format = String.fromCharCode(...bytes.subarray(12,16));
      if (format==="VP8 ") return [v.getUint16(26,true)&16383,v.getUint16(28,true)&16383];
      if (format==="VP8L" && bytes[20]===47) {
        const n=v.getUint32(21,true);
        return [1+(n&16383),1+((n>>>14)&16383)];
      }
      if (format==="VP8X") return [1+(v.getUint32(24,true)&0xffffff),1+(v.getUint32(26,true)>>>8)];
    }
    if (bytes[0]===255 && bytes[1]===216) {
      for(let i=2;i+9<=bytes.length && bytes[i]===255;) {
        const marker=bytes[i+1], size=v.getUint16(i+2);
        if(marker===255){i++;continue;}
        if(size<2 || marker===218 || marker===217)break;
        if([192,193,194].includes(marker) && size>=8)return [v.getUint16(i+7),v.getUint16(i+5)];
        i+=size+2;
      }
    }
    return [0,0];
  }
  const fits = (w,h) => w>0 && h>0 && w<=8192 && h<=8192 && w*h<=16000000;
  const slots = ["before","after"].map(id=>({id,revision:0,bitmap:null,pending:false}));
  const stage=el("stage"), wipe=el("wipe"), blend=el("blend"), zoom=el("zoom");
  const canvases=[el("left"),el("right")], layouts=[...root.querySelectorAll("[data-lc-layout]")];
  const key="lanes-compare-layout";
  let layout="pair", x=.5, y=.5, drag=null;
  try {
    const saved=localStorage.getItem(key);
    if(layouts.some(b=>b.dataset.lcLayout===saved))layout=saved;
  } catch {}

  function updateMix() {
    stage.style.setProperty("--lc-cut",wipe.value+"%");
    el("position").textContent=wipe.value+"% original";
    el("opacity").textContent=blend.value+"% edited";
    canvases[1].style.opacity=layout==="overlay"?blend.value/100:1;
    canvases[0].style.opacity=layout==="overlay"?(100-blend.value)/100:1;
  }
  function paint() {
    if(stage.hidden)return;
    const z=+zoom.value;
    el("factor").textContent=z+"×";
    const margin=.5/z;
    const clamp=n=>Math.max(margin,Math.min(1-margin,n));
    x=clamp(x);y=clamp(y);
    for(const [i,canvas] of canvases.entries()){
      const {clientWidth:w,clientHeight:h}=canvas;
      if(!w||!h)continue;
      const ratio=Math.min(devicePixelRatio||1,2,2048/w,1440/h);
      const W=Math.max(1,Math.round(w*ratio)),H=Math.max(1,Math.round(h*ratio));
      if(canvas.width!==W)canvas.width=W;
      if(canvas.height!==H)canvas.height=H;
      const ctx=canvas.getContext("2d");
      if(!ctx){el("status").textContent="Image preview unavailable.";continue;}
      ctx.clearRect(0,0,W,H);
      const image=slots[i].bitmap;
      if(!image)continue;
      const scale=Math.min(W/image.width,H/image.height)*z;
      const width=image.width*scale,height=image.height*scale;
      ctx.drawImage(image,W/2-x*width,H/2-y*height,width,height);
    }
  }
  function refresh() {
    const ready=slots.every(s=>s.bitmap), pending=slots.some(s=>s.pending);
    window.lanesCompareBusy=pending || slots.some(s=>s.bitmap);
    root.dataset.layout=layout;
    for(const button of layouts)button.setAttribute("aria-pressed",String(button.dataset.lcLayout===layout));
    stage.hidden=el("tools").hidden=!ready;
    el("cut").hidden=layout!=="split";
    el("mix").hidden=layout!=="overlay";
    el("help").textContent=(layout==="split"?"Drag the divider. ":"Drag to pan when zoomed. ")+
      "Focus the images and use + or − to zoom, arrows to pan and 0 to fit.";
    const [a,b]=slots.map(s=>s.bitmap);
    el("status").textContent=slots.find(s=>s.error)?.error || (pending?"Reading image…":!ready?"Choose an original and an edit.":
      a.width!==b.width || a.height!==b.height?"Different dimensions. Each image fits its frame without stretching.":"Images aligned by their centres.");
    updateMix();paint();
  }
  function fit(){x=y=.5;zoom.value="1";paint();}
  function release(s){
    ++s.revision;
    s.bitmap?.close();s.bitmap=null;s.pending=false;s.error="";
    el(s.id+"-info").textContent="";
    for(const c of canvases)c.width=c.height=1;
    drag=null;
  }
  for(const s of slots){
    const input=el(s.id);
    input.onchange=async()=>{
      const file=input.files[0];
      release(s);
      const token=s.revision;
      if(!file){refresh();return;}
      s.pending=true;refresh();
      let bitmap, error="Choose a readable PNG, JPEG or WebP image.";
      try {
        if(file.size>24*1048576){error="Choose a file up to 24 MiB.";return;}
        const header=new Uint8Array(await file.slice(0,1048576).arrayBuffer());
        if(token!==s.revision)return;
        const [w,h]=dimensions(header);
        if(!w||!h)return;
        if(!fits(w,h)){error="Use at most 8192 pixels per side and 16 megapixels.";return;}
        bitmap=await createImageBitmap(file);
        if(token!==s.revision || !fits(bitmap.width,bitmap.height))return;
        el(s.id+"-info").textContent=bitmap.width+" × "+bitmap.height+" px";
        s.bitmap=bitmap;bitmap=null;
      } catch {} finally {
        bitmap?.close();
        if(token===s.revision){
          s.pending=false;
          if(!s.bitmap){s.error=error;input.value="";el(s.id+"-info").textContent=error;}
          refresh();
        }
      }
    };
  }
  for(const button of layouts)button.onclick=()=>{
    layout=button.dataset.lcLayout;drag=null;
    try{localStorage.setItem(key,layout);}catch{}
    refresh();
  };
  wipe.oninput=blend.oninput=updateMix;
  el("center").onclick=()=>{wipe.value="50";updateMix();};
  el("original").onclick=()=>{blend.value="0";updateMix();};
  el("edited").onclick=()=>{blend.value="100";updateMix();};
  zoom.oninput=paint;el("fit").onclick=fit;
  stage.onkeydown=e=>{
    if(e.altKey||e.metaKey||e.ctrlKey)return;
    const step=.1/zoom.value;
    switch(e.key){
      case "+":case "=": zoom.value=String(Math.min(8,+zoom.value+.25));break;
      case "-":zoom.value=String(Math.max(1,+zoom.value-.25));break;
      case "ArrowLeft":x-=step;break;
      case "ArrowRight":x+=step;break;
      case "ArrowUp":y-=step;break;
      case "ArrowDown":y+=step;break;
      case "0":fit();e.preventDefault();return;
      default:return;
    }
    e.preventDefault();paint();
  };
  function move(e){
    if(!drag || e.pointerId!==drag.id)return;
    if(layout==="split"){
      const rect=stage.getBoundingClientRect();
      wipe.value=String(Math.round(100*(e.clientX-rect.left)/rect.width));updateMix();
    }else{
      x=drag.x-(e.clientX-drag.left)/drag.width;
      y=drag.y-(e.clientY-drag.top)/drag.height;
      paint();
    }
  }
  stage.onpointerdown=e=>{
    if(!e.isPrimary||e.button!==0)return;
    const i=e.target===canvases[1]?1:0, image=slots[i].bitmap;
    if(!image)return;
    const scale=Math.min(canvases[i].clientWidth/image.width,canvases[i].clientHeight/image.height)*zoom.value;
    drag={id:e.pointerId,left:e.clientX,top:e.clientY,x,y,width:image.width*scale,height:image.height*scale};
    stage.setPointerCapture(e.pointerId);move(e);
  };
  stage.onpointermove=move;
  stage.onlostpointercapture=()=>{drag=null;};
  el("reset").onclick=()=>{
    for(const s of slots){release(s);el(s.id).value="";}
    wipe.value="50";blend.value="65";refresh();fit();
  };
  // Dispose on actual page teardown. A hidden tool or a suspended tray
  // window still owns its draft and must be able to restore it.
  window.addEventListener("pagehide",e=>{if(!e.persisted)el("reset").onclick();});
  new ResizeObserver(paint).observe(stage);
  refresh();
})();
