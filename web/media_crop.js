"use strict";
window.openMediaCrop = function(row) {
  if (document.getElementById("media-crop")) return;
  const dlg=document.createElement("dialog"), q=sel=>dlg.querySelector(sel), all=sel=>dlg.querySelectorAll(sel);
  const type=/\.gif$/i.test(row.name)?"GIF":"MP4", preference="lanes-media-crop-layout";
  dlg.id="media-crop";
  dlg.setAttribute("aria-labelledby","mc-heading");
  dlg.innerHTML=`
    <div class="mc-row"><h2 id="mc-heading">Crop media</h2>
      <select class="field" id="mc-layout" aria-label="Crop layout">
        <option value="A">A · Free frame</option><option value="B">B · Format board</option><option value="C">C · Precision</option>
      </select><button class="btn" id="mc-close">Cancel</button>
    </div>
    <p id="mc-name"></p>
    <div id="mc-editor" hidden>
      <div class="mc-work">
        <section class="mc-editor"><div id="mc-source"></div>
          <div class="mc-row" id="mc-time">
            <button class="btn" id="mc-play">Play samples</button>
            <input type="range" id="mc-seek" aria-label="Sample time" min="0" value="0" step="100">
            <output id="mc-clock">0.0 s</output>
          </div>
          <p class="small" id="mc-help"></p>
        </section>
        <section id="mc-side"></section>
      </div>
      <p class="small">Only this file will be converted. The crop replaces the size limit. Embedded details are removed. <span id="mc-format"></span></p>
      <div class="mc-row"><button class="btn" id="mc-reset">Reset crop</button>
        <output id="mc-size"></output><button class="btn primary" id="mc-export"></button>
      </div>
    </div>
    <p id="mc-status" role="status">Reading the first frame…</p>`;
  const layout=q("#mc-layout"), seek=q("#mc-seek"), save=q("#mc-export"), play=q("#mc-play"), status=q("#mc-status");
  try {layout.value=localStorage.getItem(preference)||"A";} catch {}
  if(!layout.value) layout.value="A";
  q("#mc-name").textContent=row.name;
  q("#mc-format").textContent=type==="GIF"?"GIF uses a new palette per frame.":"MP4 keeps the first audio track, if present.";
  save.textContent="Save new "+type;
  document.body.append(dlg);
  dlg.showModal();
  let W,H,img,tag="",rect,anchor=4,index=0,playing=false,busy=false,saving=false,timer=0;
  const ratios=[[1,1],[9,16],[4,5],[16,9]];
  const clamp=(n,min,max)=>Math.max(min,Math.min(Math.floor(max/2)*2,Math.round(n/2)*2));
  const fit=(ratio,place)=>{
    const [a,b]=ratio,k=Math.floor(Math.min(W/a,H/b)/2)*2;
    if(!k || k*Math.min(a,b)<16) return null;
    const w=a*k,h=b*k;
    return [clamp((W-w)*(place%3)/2,0,W-w),clamp((H-h)*Math.floor(place/3)/2,0,H-h),w,h];
  };
  function paint(canvas,box) {
    const [x,y,w,h]=box, scale=Math.min(960/w,540/h,1);
    canvas.width=Math.max(1,Math.round(w*scale));
    canvas.height=Math.max(1,Math.round(h*scale));
    canvas.getContext("2d").drawImage(img,x/W*img.naturalWidth,y/H*img.naturalHeight,
      w/W*img.naturalWidth,h/H*img.naturalHeight,0,0,canvas.width,canvas.height);
  }
  function update() {
    const [x,y,w,h]=rect, mask=q(".mc-mask");
    if(mask) Object.assign(mask.style,{left:x/W*100+"%",top:y/H*100+"%",width:w/W*100+"%",height:h/H*100+"%"});
    paint(q("#mc-out"),rect);
    q("#mc-size").textContent=w+" × "+h+" px · Left "+x+" · Top "+y;
    all("[data-mc-n]").forEach(el=>{
      const n=Number(el.dataset.mcN);
      el.max=Math.floor([W-w,H-h,W-x,H-y][n]/2)*2;
      el.value=rect[n];
    });
    all("[data-mc-r]").forEach(button=>{
      const n=Number(button.dataset.mcR),box=fit(ratios[n],anchor);
      button.disabled=!box;
      button.setAttribute("aria-pressed",layout.value==="B"?n===index:w*ratios[n][1]===h*ratios[n][0]);
      if(box && button.querySelector("canvas"))paint(button.querySelector("canvas"),box);
    });
    all("[data-mc-p]").forEach(b=>{
      const n=Number(b.dataset.mcP),box=fit(ratios[index],n);
      b.disabled=!box || (W-w<2 && n%3!==1) || (H-h<2 && Math.floor(n/3)!==1);
      b.setAttribute("aria-pressed",!b.disabled && box.join()===rect.join());
    });
  }
  function edit(values,resize) {
    const [x,y,w,h]=values;
    rect=resize?[x,y,clamp(w,16,W-x),clamp(h,16,H-y)]:[clamp(x,0,W-w),clamp(y,0,H-h),w,h];
    update();
  }
  function bindFrame(frame) {
    if(!frame) return;
    frame.style.aspectRatio=W+"/"+H;
    frame.style.maxWidth=(46*W/H)+"vh";
    frame.prepend(img);
    let start;
    frame.onpointerdown=e=>{
      if(e.button!==0)return;
      frame.focus();frame.setPointerCapture(e.pointerId);
      const r=frame.getBoundingClientRect(),[x,y,w,h]=rect;
      if(!e.target.closest(".mc-mask"))edit([(e.clientX-r.left)/r.width*W-w/2,(e.clientY-r.top)/r.height*H-h/2,w,h],false);
      start={x:e.clientX,y:e.clientY,box:[...rect],resize:e.target.tagName==="B"};
    };
    frame.onpointermove=e=>{
      if(!start || !frame.hasPointerCapture(e.pointerId))return;
      const r=frame.getBoundingClientRect(),v=[...start.box],k=start.resize?2:0;
      v[k]+=(e.clientX-start.x)/r.width*W;
      v[k+1]+=(e.clientY-start.y)/r.height*H;
      edit(v,start.resize);
    };
    frame.onlostpointercapture=()=>{start=null};
    frame.onkeydown=e=>{
      if(!e.key.startsWith("Arrow"))return;
      e.preventDefault();
      const v=[...rect];
      v[(e.shiftKey?2:0)+(e.key==="ArrowUp"||e.key==="ArrowDown"?1:0)]+=(e.key==="ArrowLeft"||e.key==="ArrowUp"?-1:1)*(e.altKey?2:12);
      edit(v,e.shiftKey);
    };
  }
  function render() {
    const source=q("#mc-source"),side=q("#mc-side");
    const frame='<div class="mc-frame" role="group" tabindex="0" aria-label="Crop frame"><div class="mc-mask"><b></b></div></div>';
    const output='<div class="mc-result"><canvas id="mc-out" aria-label="Crop preview"></canvas></div>';
    const presets=ratios.map(([a,b],i)=>'<button class="btn" data-mc-r="'+i+'">'+(layout.value==="B"?'<canvas></canvas>':'')+a+':'+b+'</button>').join("");
    if(layout.value==="B"){
      const box=fit(ratios[index],anchor);
      if(box) rect=box;
      source.innerHTML='<h3>Choose a format</h3><div class="mc-tiles">'+presets+'</div>';
      side.innerHTML='<h3>Selected crop</h3>'+output+'<h3>Keep this area</h3><div class="mc-pad">'+
        ["↖","↑","↗","←","●","→","↙","↓","↘"].map((v,i)=>'<button class="btn" data-mc-p="'+i+'" aria-label="'+
          ["Top left","Top centre","Top right","Centre left","Centre","Centre right","Bottom left","Bottom centre","Bottom right"][i]+'">'+v+'</button>').join("")+'</div>';
      q("#mc-help").textContent="Compare the same sample across four formats. Ratios too small for this source are disabled.";
    } else {
      const precision=layout.value==="C";
      source.innerHTML=precision?'<div class="mc-duo"><div><h3>Original</h3>'+frame+'</div><div><h3>Result</h3>'+output+'</div></div>':frame;
      side.innerHTML=precision?'<h3>Crop in pixels</h3><div class="mc-nums">'+["Left","Top","Width","Height"].map((s,i)=>
        '<label>'+s+'<input class="field" type="number" min="'+(i<2?0:16)+'" step="2" data-mc-n="'+i+'"></label>').join("")+'</div><button class="btn" id="mc-centre">Centre frame</button>':
        '<h3>Result</h3>'+output+'<div class="mc-presets">'+presets+'</div><label>Width<input type="range" min="16" step="2" data-mc-n="2"></label><label>Height<input type="range" min="16" step="2" data-mc-n="3"></label>';
      if(precision)q("#mc-centre").onclick=()=>edit([(W-rect[2])/2,(H-rect[3])/2,...rect.slice(2)],false);
      q("#mc-help").textContent="Drag the box or its corner. Arrow keys move it. Shift + arrows resize. Values snap to even pixels.";
      bindFrame(q(".mc-frame"));
    }
    all("[data-mc-n]").forEach(el=>{
      el[el.type==="range"?"oninput":"onchange"]=()=>{
        const n=Number(el.dataset.mcN),v=[...rect];
        if(el.value && Number.isFinite(+el.value))v[n]=+el.value;
        edit(v,n>=2);
      };
    });
    all("[data-mc-r]").forEach(b=>b.onclick=()=>{
      index=+b.dataset.mcR;rect=fit(ratios[index],layout.value==="B"?anchor:4);update();
    });
    all("[data-mc-p]").forEach(b=>b.onclick=()=>{anchor=+b.dataset.mcP;rect=fit(ratios[index],anchor);update();});
    update();
  }
  function stop(){
    clearTimeout(timer);
    playing=false;
    play.textContent="Play samples";
  }
  async function sample(ms) {
    if(busy || !dlg.open)return;
    busy=true;
    save.disabled=seek.disabled=true;
    status.textContent="Loading sample…";
    try {
      const data=await api.convert_crop_frame(row.id,ms,tag);
      if(!dlg.open)return;
      if(data.error){
        stop();status.textContent=data.error;return;
      }
      const next=new Image();
      next.draggable=false;next.alt="Source frame";
      next.src=data.image;await next.decode();
      if(!dlg.open)return;
      const first=!tag;
      tag=data.tag;
      W=data.width;H=data.height;
      if(first){
        rect=row.media_box && row.media_box[0]+row.media_box[2]<=W && row.media_box[1]+row.media_box[3]<=H
          ? [...row.media_box] : [0,0,clamp(W,16,W),clamp(H,16,H)];
        seek.max=Math.max(0,Math.floor((data.duration-100)/100)*100);
        q("#mc-time").hidden=+seek.max===0;
        q("#mc-editor").hidden=false;
      }
      if(img?.isConnected)img.replaceWith(next);
      img=next;
      seek.value=ms;
      q("#mc-clock").textContent=(ms/1000).toFixed(1)+" s";
      if(first)render();else update();
      status.textContent="";
      if(playing){
        if(ms>=+seek.max)stop();
        else timer=setTimeout(()=>sample(Math.min(+seek.max,ms+500)),450);
      }
    } catch {
      stop();status.textContent="Unable to load this sample.";
    } finally {
      busy=false;
      save.disabled=seek.disabled=false;
    }
  }
  layout.onchange=()=>{
    try{localStorage.setItem(preference,layout.value);}catch{}
    if(img)render();
  };
  play.onclick=()=>{
    if(playing)return stop();
    if(busy)return;
    playing=true;play.textContent="Pause samples";
    sample(+seek.value>=+seek.max?0:Math.min(+seek.max,+seek.value+500));
  };
  seek.oninput=()=>{stop();q("#mc-clock").textContent=(+seek.value/1000).toFixed(1)+" s";};
  seek.onchange=()=>sample(+seek.value);
  q("#mc-reset").onclick=()=>{
    anchor=4;index=0;
    rect=[0,0,clamp(W,16,W),clamp(H,16,H)];

    render();
  };
  function hide(){if(document.hidden)stop();}
  document.addEventListener("visibilitychange",hide);
  dlg.oncancel=e=>{if(saving)e.preventDefault();};
  dlg.onclose=()=>{stop();document.removeEventListener("visibilitychange",hide);dlg.remove();};
  q("#mc-close").onclick=()=>{if(!saving)dlg.close();};
  save.onclick=async()=>{
    if(busy || saving || !tag)return;
    stop();saving=true;save.disabled=true;
    try{
      const why=await call("convert_crop_start",row.id,tag,[...rect]);
      if(why){status.textContent=why;return;}
      dlg.close();await loadConvert();
    } finally {
      saving=false;save.disabled=false;
    }
  };
  sample(0);
};
