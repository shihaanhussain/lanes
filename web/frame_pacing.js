/* On-demand cross-vendor analysis of existing game measurements. No hardware writes. */
const FramePacing = (() => {
  function valid(row) {
    const p = row?.pacing;
    if (!p || !Number.isSafeInteger(row.frames) || row.frames < 100 ||
        !Number.isFinite(row.seconds) || row.seconds <= 0 ||
        ![p.p50,p.p95,p.p99].every(v=>Number.isFinite(v) && v > 0 && v < 5000) ||
        p.p50 > p.p95 || p.p95 > p.p99 || !Number.isSafeInteger(p.long) ||
        p.long < 0 || p.long > row.frames || !p.met || typeof p.met !== "object") return false;
    const keys = Object.keys(p.met);
    let last = row.frames;
    return keys.length > 0 && keys.length <= 100 && keys.every(k=>{
      const n=p.met[k];
      if (!/^[1-9]\d{1,3}$/.test(k) || Number(k)>1000 || !Number.isSafeInteger(n) || n<0 || n>last) return false;
      last=n;
      return true;
    });
  }

  function analyse(row, target) {
    if (!valid(row) || !Object.hasOwn(row.pacing.met,target)) return null;
    const met=row.pacing.met[target], total=row.frames;
    const held=Object.keys(row.pacing.met).reverse().find(k=>row.pacing.met[k]*100 >= total*99);
    return {budget:1000/target, misses:total-met, hit:100*met/total,
      sustained:row.seconds>=60 && held ? Number(held) : null,
      hitches:row.pacing.long*60/row.seconds};
  }

  const percent = n => n>99.95 && n<100 ? ">99.9%" : n.toFixed(1)+"%";
  const duration = row => row.seconds < 1 ? "<1 s" : Math.round(row.seconds)+" s";
  function label(row) {
    const date=new Date(row.t*1000);
    const dateLabel=Number.isFinite(date.getTime()) ? date.toLocaleString() : "Undated";
    return dateLabel+" · "+row.mode+" · "+duration(row);
  }

  function show(game, history) {
    const el = id=>document.getElementById("pace"+(id?"-"+id:""));
    if (!el("")) return;
    el("").hidden=!game || !Array.isArray(history) || !history.length;
    if (el("").hidden) return;
    const runs=history.filter(valid).slice(-30).reverse();
    const rate=el("rate"), session=el("run"), base=el("base");
    const key="lanes-pace-target:"+game.toLowerCase();
    el("title").textContent=game;
    el("choices").hidden=el("body").hidden=!runs.length;
    el("result").textContent="No frame timing breakdown for this game yet. Finish a measured round with the updated Lanes helper.";
    if (!runs.length) return;
    session.replaceChildren(...runs.map((row,i)=>new Option(label(row),String(i))));
    let selected="60", saved=true;
    try { selected=localStorage.getItem(key)||selected; } catch { saved=false; }

    function draw() {
      const row=runs[Number(session.value)], p=row.pacing;
      const a=analyse(row, rate.value);
      el("result").textContent=percent(a.hit)+" within "+a.budget.toFixed(2)+" ms · "+
        a.misses.toLocaleString()+" of "+row.frames.toLocaleString()+" frames over budget";
      el("bar").style.width=a.hit+"%";
      const metrics=[["Median",p.p50.toFixed(2)+" ms"],["95th percentile",p.p95.toFixed(2)+" ms"],
        ["99th percentile",p.p99.toFixed(2)+" ms"],["50 ms or longer",p.long.toLocaleString()+" frames"]];
      el("grid").replaceChildren(...metrics.map(([title,value])=>{
        const card=document.createElement("div"), titleEl=document.createElement("span"), number=document.createElement("b");
        titleEl.className="small muted";titleEl.textContent=title;number.textContent=value;
        card.append(titleEl,number);return card;
      }));
      const other=base.value!=="" && runs[Number(base.value)];
      const b=other && analyse(other,rate.value);
      el("delta").hidden=!other;
      const signed=n=> Math.abs(n)<.05 ? "0.0" : (n>0?"+":"")+n.toFixed(1);
      el("delta").textContent=!other?"":!b?"Target unavailable for the comparison session.":
        "Selected vs comparison · "+signed(a.hit-b.hit)+" percentage points within budget · "+
        signed(a.hitches-b.hitches)+" long frames per minute. Compare similar game scenes.";
      const hints=[];
      if (row.seconds < 60) hints.push("Play at least one measured minute for a target estimate.");
      else if (a.sustained) hints.push(a.sustained+" FPS was the highest listed target met by 99% of frames."+
        (a.sustained<Number(rate.value) ? " Try a lower in-game limit or reduce graphics quality, then measure again." : ""));
      else hints.push("No listed target was met by 99% of frames. Check for loading pauses and compare another round.");
      if (row.slow_s>=30) hints.push("This session recorded thermal slowing. Check cooling before increasing load.");
      if(!saved)hints.push("Saving failed. This target lasts only while the view stays open.");
      el("tip").textContent=hints.join(" ");
    }
    function choose(){
      const i=Number(session.value), row=runs[i], targets=Object.keys(row.pacing.met);
      rate.replaceChildren(...targets.map(k=>new Option(k+" FPS",k)));
      if(targets.includes(selected))rate.value=selected;
      base.replaceChildren(new Option("No comparison",""), ...runs.flatMap((r,n)=>i===n?[]:[new Option(label(r),String(n))]));
      base.disabled=runs.length<2;
      draw();
    }
    rate.onchange=()=>{
      selected=rate.value;
      try{localStorage.setItem(key,selected);saved=true;}catch{saved=false;}
      draw();
    };
    base.onchange=draw;
    session.onchange=choose;
    choose();
  }
  return {valid,analyse,show};
})();
if(typeof module!=="undefined")module.exports=FramePacing;
if(typeof window!=="undefined")window.FramePacing=FramePacing;
