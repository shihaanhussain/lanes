"use strict";
(() => {
  const modes = ["focus", "filmstrip", "inspect"];
  const name = p => p.split(/[\\/]/).pop();
  const button = (key, text, title) => `<button data-iv="${key}" title="${title}" aria-label="${title}">${text}</button>`;
  let active = false;

  window.openImageViewer = async path => {
    if (active) return;
    active = true;
    const bg = document.createElement("div");
    bg.className = "modal-bg iv-viewer";
    bg.setAttribute("aria-label", "Image viewer");
    let layout = "filmstrip";
    try {
      const saved = localStorage.getItem("lanes-viewer-layout");
      if (modes.includes(saved)) layout = saved;
    } catch {}
    bg.innerHTML = `<div class="iv-shell">
      <div class="iv-head">${icon("image")}<span class="iv-name"></span>
        <select aria-label="Viewer layout"><option value="focus">Focus</option><option value="filmstrip">Filmstrip</option><option value="inspect">Inspect</option></select>
        ${button("rotate","↻","Rotate view clockwise (R)")}${button("full","⛶","Full screen (F)")}${button("exit",icon("x"),"Close viewer (Esc)")}</div>
      <div class="iv-main"><div class="iv-stage" tabindex="0" aria-label="Picture. Use arrow keys to navigate.">
        <img class="iv-picture" alt="" draggable="false" hidden>
        <span class="iv-message" role="status">Opening image…</span>
        ${button("prev","‹","Previous image (Left)")}${button("next","›","Next image (Right)")}</div>
        <aside class="iv-inspect"><b>Navigator</b><div class="iv-map"><img alt=""><span></span></div>
        <b>Image details</b><dl></dl>${button("show",icon("folder")+" Show in folder","Show in folder")}</aside></div>
      <div class="iv-strip" aria-label="Nearby images"></div>
      <div class="iv-foot"><span class="iv-count" aria-live="polite"></span>
        ${button("out","−","Zoom out (−)")}<input type="range" min="-5" max="3" step="0.01" aria-label="Zoom">
        ${button("in","+","Zoom in (+)")}<output></output>${button("fit","Fit","Fit image (0)")}<small></small></div></div>`;
    const find = q => bg.querySelector(q);
    const stage = find(".iv-stage"), picture = find(".iv-picture"), strip = find(".iv-strip");
    const message = find(".iv-message"), slider = find("input"), chooser = find("select");
    const map = find(".iv-map"), thumbs = new Map();
    let files = [], at = 0, extra = false, image, version = 0, closed = false;
    let scale = 1, x = 0, y = 0, degrees = 0, fitted = true, drag;
    chooser.value = bg.dataset.layout = layout;
    function close() {
      if (closed) return;
      closed = true; version++; active = false;
      observer.disconnect();
      if (document.fullscreenElement === bg) document.exitFullscreen().catch(()=>{});
      thumbs.clear(); picture.removeAttribute("src"); find(".iv-map img").removeAttribute("src");
      strip.replaceChildren(); unmount();
    }
    const unmount = mountModal(bg, close, stage);
    function paint() {
      if (!image || closed) return;
      const w = stage.clientWidth, h = stage.clientHeight;
      const [iw,ih] = degrees%180 ? [image.height,image.width] : [image.width,image.height];
      if (fitted) scale = Math.min(1, (w-24)/iw, (h-24)/ih);
      const dx = Math.max(0, (iw*scale-w)/2), dy = Math.max(0, (ih*scale-h)/2);
      x = Math.max(-dx, Math.min(x,dx)); y = Math.max(-dy, Math.min(y,dy));
      picture.style.width = image.width*scale+"px";
      picture.style.height = image.height*scale+"px";
      picture.style.transform = `translate(-50%,-50%) translate(${x}px,${y}px) rotate(${degrees}deg)`;
      slider.value = Math.log2(scale);
      find("output").textContent = Math.max(1,Math.round(scale*100))+"%";
      stage.classList.toggle("iv-pan", !!(dx||dy));
      const mapImage = find(".iv-map img");
      mapImage.style.transform = `rotate(${degrees}deg)`;
      // Keep the overview aligned with the same unrotated source.
      map.hidden = degrees%360!==0;
      const marker = find(".iv-map span");
      Object.assign(marker.style,{width:Math.min(1,w/(iw*scale))*100+"%",height:Math.min(1,h/(ih*scale))*100+"%",
        left:(dx-x)/(iw*scale)*100+"%",top:(dy-y)/(ih*scale)*100+"%"});
    }
    function fit(){fitted=true;x=y=0;paint();}
    function zoom(target, cx=0, cy=0){
      if(!image)return;
      fitted=false;
      const n=Math.min(8,Math.max(1/32,target));
      x=cx+(x-cx)*n/scale; y=cy+(y-cy)*n/scale; scale=n; paint();
    }
    const observer = new ResizeObserver(paint);
    observer.observe(stage);

    async function film(v){
      strip.replaceChildren();
      if (layout!=="filmstrip" || closed) return;
      const first=Math.max(0,Math.min(files.length-7,at-3));
      const queue=[];
      for(let i=first;i<Math.min(files.length,first+7);i++){
        const b=document.createElement("button");
        b.dataset.index=i;b.title=name(files[i]); b.setAttribute("aria-label",b.title);
        b.setAttribute("aria-current",String(i===at));
        const img=document.createElement("img"); img.alt="";
        b.append(img);strip.append(b);queue.push([i,img]);
      }
      for(const [i,img] of queue){
        if(closed||v!==version||layout!=="filmstrip")return;
        let src=thumbs.get(i);
        if(!src){
          try{src=(await api.viewer_read(files[i],true)).src;}catch{}
          if(closed||v!==version||layout!=="filmstrip")return;
          if(src){
            if(thumbs.size>=14)thumbs.delete(thumbs.keys().next().value);
            thumbs.set(i,src);
          }
        }
        if(src)img.src=src;
        else img.parentElement.textContent="—";
      }
    }
    async function load(index){
      if(index<0||index>=files.length||closed)return;
      at=index;
      const v=++version;
      image=null;degrees=x=y=0;drag=null;fitted=true;
      picture.hidden=true;picture.removeAttribute("src");
      message.textContent="Opening image…";
      strip.replaceChildren();
      find(".iv-name").textContent=name(files[at]);
      find(".iv-count").textContent=(at+1)+" of "+files.length+(extra?" shown":"");
      find('[data-iv="prev"]').disabled=at===0;
      find('[data-iv="next"]').disabled=at===files.length-1;
      find("dl").replaceChildren();map.hidden=true;
      find("output").textContent=find(".iv-foot small").textContent="";
      try{
        const data=await api.viewer_read(files[at],false);
        if(closed||v!==version)return;
        if(!data.src)throw new Error(data.error||"Cannot display this image.");
        image=data;
        const size=(data.bytes>1048576?(data.bytes/1048576).toFixed(1)+" MiB":Math.ceil(data.bytes/1024)+" KiB");
        const dimensions=data.width+" × "+data.height;
        find(".iv-foot small").textContent=dimensions+" · "+size+(data.first?" · First frame":"")+(data.sampled?" · Scaled preview":"");
        find("dl").innerHTML=[["Format",data.format],["Dimensions",dimensions],["File size",size],["Colour mode",data.mode]].map(([k,v])=>`<dt>${k}</dt><dd>${esc(v)}</dd>`).join("");
        picture.alt=name(files[at]);picture.src=data.src;
        find(".iv-map img").src=data.src;
        message.textContent="";picture.hidden=false;fit();
      }catch(e){
        if(closed||v!==version)return;
        message.textContent=e.message||"Cannot open this image.";
      }
      film(v);
    }
    chooser.onchange=()=>{
      layout=bg.dataset.layout=chooser.value;
      try{localStorage.setItem("lanes-viewer-layout",layout);}catch{}
      film(version);paint();stage.focus();
    };
    const actions={
      prev:()=>load(at-1),next:()=>load(at+1),exit:close,fit,
      in:()=>zoom(scale*1.25),out:()=>zoom(scale/1.25),rotate:()=>{degrees=(degrees+90)%360;fit();},
      show:()=>files[at]&&call("files_show",files[at]),
      full:()=>{const result=document.fullscreenElement===bg?document.exitFullscreen():bg.requestFullscreen();
        result.catch(()=>toast("Full screen is unavailable in this window."));}
    };
    bg.onclick=e=>{
      const b=e.target.closest("button");if(!b)return;
      if (b.dataset.index!==undefined){stage.focus();load(Number(b.dataset.index));}
      else actions[b.dataset.iv]?.();
    };
    bg.addEventListener("keydown",e=>{
      if(e.target===chooser||e.target===slider||e.ctrlKey||e.altKey||e.metaKey)return;
      const act={ArrowLeft:"prev",ArrowRight:"next","-":"out","+":"in","=":"in","0":"fit",r:"rotate",f:"full"}[e.key];
      if(act){e.preventDefault();e.stopPropagation();actions[act]();}
    });
    slider.oninput=()=>zoom(2**Number(slider.value));
    stage.onwheel=e=>{
      e.preventDefault();
      const box=stage.getBoundingClientRect();
      zoom(scale*(e.deltaY<0?1.15:1/1.15),e.clientX-box.left-box.width/2,e.clientY-box.top-box.height/2);
    };
    stage.ondblclick=e=>{if(!e.target.closest("button"))fitted?zoom(1):fit();};
    stage.onpointerdown=e=>{
      if(!image||e.button||e.target.closest("button"))return;
      stage.focus();drag=[e.clientX-x,e.clientY-y];stage.setPointerCapture(e.pointerId);
    };
    stage.onpointermove=e=>{if(drag){x=e.clientX-drag[0];y=e.clientY-drag[1];paint();}};
    stage.onlostpointercapture=()=>{drag=null;};
    try{
      const result=await api.viewer_list(path);
      if(closed)return;
      if(!result.items?.length)throw new Error(result.error||"No viewable images.");
      files=result.items;extra=result.more;
      await load(result.at);
    }catch(e){if(!closed)message.textContent=e.message||"Cannot read this folder.";}
  };
})();
