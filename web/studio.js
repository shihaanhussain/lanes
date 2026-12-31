"use strict";
function wireStudio(call,mode,add){
  const get=id=>document.getElementById(id);
  const bands=[31,62,125,250,500,1000,2000,4000,8000,16000];
  const presets={
    Flat:Array(10).fill(0),
    Speech:[-6,-5,-4,-2,1,2,3,2,0,-2],
    Bass:[5,4,3,1,0,0,0,0,0,0],
    Detail:[-1,-1,0,0,0,1,2,3,3,2]
  };
  const player=get("eq-player");
  player.volume=.3;
  let filters=[],headroom,context,url,spatial,dry,wet,values=presets.Flat.slice();
  function direction(){
    const enabled=get("eq-space").checked;
    const degrees=Number(get("eq-angle").value);
    get("eq-angle").disabled=!enabled;
    get("eq-degrees").textContent=degrees+"°";
    if(!spatial)return;
    dry.gain.setTargetAtTime(enabled?0:1,context.currentTime,.02);
    wet.gain.setTargetAtTime(enabled?1:0,context.currentTime,.02);
    const t=degrees*Math.PI/180;
    spatial.positionX.setTargetAtTime(Math.sin(t),context.currentTime,.02);
    spatial.positionZ.setTargetAtTime(-Math.cos(t),context.currentTime,.02);
  }
  get("eq-space").onchange=direction;
  get("eq-angle").oninput=direction;
  let mic=null,micGraph=null,timer=null,tick=null,attempt=0;
  function stopMic(reason){
    attempt++;
    clearTimeout(timer);clearInterval(tick);
    mic?.getTracks().forEach(t=>t.stop());mic=null;
    if(micGraph)micGraph.close().catch(()=>{});
    micGraph=null;
    get("noise-level").value=0;
    get("noise-note").textContent=reason;
    get("noise-start").disabled=false;get("noise-stop").disabled=true;
  }
  get("noise-stop").onclick=()=>stopMic("Stopped.");
  get("noise-start").closest("details").addEventListener("toggle",e=>{
    if(!e.target.open && !get("noise-stop").disabled)stopMic("Stopped.");
  });
  window.addEventListener("pagehide",()=>stopMic(""));
  window.addEventListener("lanes-media-hide",()=>stopMic(""));
  window.addEventListener("lanes-meeting-open",()=>{
    if(!get("noise-stop").disabled)stopMic("Stopped for Meeting Mode.");
  });
  document.addEventListener("visibilitychange",()=>{if(document.hidden)stopMic("");});
  get("noise-start").onclick=async()=>{
    if(document.querySelector("dialog.meeting210[open]"))return;
    const id=++attempt;
    const note=get("noise-note");
    get("noise-start").disabled=true;get("noise-stop").disabled=false;
    note.textContent="Waiting for microphone permission…";
    timer=setTimeout(()=>stopMic("Request timed out."),20000);
    try{
      micGraph=new AudioContext();
      const stream=await navigator.mediaDevices.getUserMedia({audio:{noiseSuppression:{exact:true},autoGainControl:false},video:false});
      if(id!==attempt){stream.getTracks().forEach(t=>t.stop());return;}
      mic=stream;
      if(mic.getAudioTracks()[0]?.getSettings().noiseSuppression!==true){
        stopMic("This microphone could not confirm noise suppression.");return;
      }
      const analyzer=micGraph.createAnalyser();analyzer.fftSize=1024;
      micGraph.createMediaStreamSource(mic).connect(analyzer);
      const samples=new Float32Array(1024);
      let peak=0;
      note.textContent="Suppression enabled for this test. Speak now.";
      clearTimeout(timer);
      timer=setTimeout(()=>stopMic("Finished. Peak level with suppression: "+peak+"%."),5000);
      tick=setInterval(()=>{
        analyzer.getFloatTimeDomainData(samples);
        let current=0;
        for(const sample of samples)current=Math.max(current,Math.abs(sample));
        get("noise-level").value=Math.min(100,Math.round(current*100));
        peak=Math.max(peak,get("noise-level").value);
      },80);
    } catch(e){if(id===attempt)stopMic("Microphone access or noise suppression unavailable. Check Windows microphone permissions.");}
  };
  const fields=bands.map((hz,i)=>{
    const label=document.createElement("label"),range=document.createElement("input"),gain=document.createElement("output");
    range.type="range"; range.min="-12"; range.max="12"; range.step="1";range.value="0";
    range.setAttribute("aria-label",hz+" Hz gain");
    label.className="toolrow";
    const name=document.createElement("span");name.style.minWidth="68px";name.textContent=hz+" Hz";
    label.append(name,range,gain);get("eq-bands").append(label);
    range.style.flex="1";gain.style.minWidth="50px";
    range.oninput=()=>{get("eq-presets").selectedIndex=-1;values[i]=Number(range.value);apply();};
    return {range,gain};
  });
  function apply(){
    const bypass=get("eq-bypass").checked;
    fields.forEach(({range,gain},i)=>{
      range.value=values[i]; gain.textContent=(values[i]>0?"+":"")+values[i]+" dB";
      if(filters[i])filters[i].gain.setTargetAtTime(bypass?0:values[i],context.currentTime,.015);
    });
    if(headroom)headroom.gain.setTargetAtTime(10**(-(bypass?0:Math.max(0,...values))/20),context.currentTime,.015);
  }
  get("eq-file").onchange=async e=>{
    const f=e.target.files[0]; if(!f)return;
    player.pause();
    if(url)URL.revokeObjectURL(url);
    if(!context){
      context=new AudioContext();
      let node=context.createMediaElementSource(player);
      headroom=context.createGain();node.connect(headroom);node=headroom;
      filters=bands.map(hz=>{
        const eq=context.createBiquadFilter();eq.type="peaking";eq.frequency.value=hz;eq.Q.value=1.41;
        node.connect(eq);node=eq;return eq;
      });
      const limiter=context.createDynamicsCompressor();
      limiter.threshold.value=-3;limiter.ratio.value=16;limiter.knee.value=2;
      spatial=context.createPanner();spatial.panningModel="HRTF";
      dry=context.createGain();wet=context.createGain();wet.gain.value=0;
      node.connect(dry).connect(limiter);
      node.connect(spatial).connect(wet).connect(limiter);
      limiter.connect(context.destination);
      direction();
      apply();
    }
    await context.resume();
    player.src=url=URL.createObjectURL(f);
  };
  player.onplay=()=>context?.resume();
  get("eq-bypass").onchange=apply;
  get("eq-presets").onchange=e=>{values=presets[e.target.value].slice();apply();};
  get("eq-close").onclick=()=>{
    player.pause();player.removeAttribute("src");player.load();
    if(url)URL.revokeObjectURL(url);
    url=null;get("eq-file").value="";
  };
  let eqRev=0,loadRev=0;
  for(const [button,action] of [["link","save"],["read","read"],["unlink","remove"]]){
    add("#eq-"+button,async()=>{
      const mine=++eqRev,target=mode();
      const r=await call("playback_eq",target,action,action==="save"?values.slice():null,get("eq-mix").value);
      if(mine!==eqRev)return;
      const profile=r.saved?"Mix "+r.mix+" · Saved bands in dB · "+r.saved.join(", "):"No playback profile";
      const file=r.matches?(r.active?"Active mode file verified":"Neutral file verified"):"No matching file";
      get("eq-live").textContent=target+" · "+profile+". "+file+". Check Include: Lanes-playback.txt in the Equalizer APO editor. Audio output is unverified.";
    });
  }
  add("#eq-export",async()=>{
    const file=await call("export_equalizer",values.slice(),get("eq-mix").value);
    get("eq-info").textContent="Exported "+file;
  });
  add("#eq-save",async()=>{
    const target=mode();await call("eq_profile",target,values);
    get("eq-info").textContent="Saved preview for "+target;
  });
  add("#eq-load",async()=>{
    const mine=++loadRev,target=mode(),loaded=await call("eq_profile",target);
    if(mine!==loadRev)return;
    values=loaded;
    get("eq-presets").selectedIndex=-1; get("eq-info").textContent="Loaded preview for "+target;apply();
  });
  apply();
}
