"use strict";
function wirePower(call,add,mode,toast){
  const get=id=>document.getElementById(id);
  const choices={cooling:["Passive","Active"],boost:["Off","Enabled","Aggressive","Efficient","Efficient aggressive","Aggressive at guaranteed","Efficient aggressive at guaranteed"]};
  const options={cooling:["Cooling policy",""],boost:["Processor boost",""],epp:["Energy preference","%",0,100],cpu:["Maximum processor state","%",20,100],screen:["Turn screen off","min",0,1440],sleep:["Sleep after","min",0,1440]};
  let data,revision=0;
  const inputs={};
  const grid=get("power-grid");
  for(const [name,[label,unit,min,max]] of Object.entries(options)){
    const title=document.createElement("span");title.textContent=label;
    grid.append(title);
    for(const source of ["ac","dc"]){
      const k=source+"_"+name;
      const field=document.createElement("label"),input=document.createElement(choices[name]?"select":"input"),suffix=document.createElement("span");
      field.className="policy-field "+source;
      if(choices[name]){
        input.add(new Option("Keep",""));
        choices[name].forEach((text,i)=>input.add(new Option(text,String(i))));
      }else{
        input.type="number";input.min=min;input.max=max;input.step=1;input.placeholder="Keep";
      }
      input.className="field";
      input.setAttribute("aria-label",label+" "+(source==="ac"?"plugged in":"on battery")+(unit?" in "+unit:""));
      input.id="power-"+k;
      suffix.textContent=unit;
      field.append(input,suffix);grid.append(field);inputs[k]=input;
    }
  }
  function render(){
    if(!data)return;
    const m=mode(),baseline=m==="Baseline";
    const saved=data.saved[m]||{};
    grid.classList.toggle("ac-only",!data.battery);
    for(const [k,field] of Object.entries(inputs)){
      const now=data.current[k];
      field.value=saved[k]??"";
      const key=k.split("_")[1], list=choices[key];
      const absent=now==null || (list && !list[now]) || (key==="epp" && now>100);
      field.disabled=!!(baseline||absent);
      const hint=absent?"N/A":list?list[now]:["cpu","epp"].includes(key)?String(now):now===0?"Never":String(Math.round(now/6)/10);
      if(list)field.options[0].textContent=absent?"Unavailable":"Keep · "+hint;
      else field.placeholder=hint;
      field.title="Current plan · "+hint;
    }
    get("power-label").textContent=baseline?"Baseline keeps current settings.":m+" · Blank fields keep the plan value. Gray numbers show the current plan.";
    get("policy-draft").disabled=baseline;
    get("policy-save").disabled=baseline;
    get("policy-clear").disabled=baseline;
    get("power-note").textContent=data.report;
  }
  async function load(){
    const n=++revision;
    try{
      const result=await call("power_details");
      if(n!==revision)return;
      data=result;
      render();
      const b=result.battery;
      get("charge-panel").hidden=!b;
      if(!b)return;
      get("battery-level").textContent=b.pct+"% · "+(b.plugged?"Plugged in":"On battery");
      get("battery-bar").value=b.pct;
      get("charge-alert").value=String(result.alert);
      get("unplug-saver").checked=result.auto;
      call("charging_app").then(ok=>get("open-vantage").hidden=!ok).catch(()=>{});
    }catch(e){get("power-note").textContent="Power settings unavailable. Refresh to try again.";}
  }
  get("tool-mode").addEventListener("change",render);
  add("#policy-refresh",load);
  const drafts={quiet:[0,0,80],balanced:[1,3,50],responsive:[1,1,20]};
  get("policy-draft").onchange=e=>{
    const preset=drafts[e.target.value];
    if(!preset||!data)return;
    for(const source of ["ac","dc"]){
      ["cooling","boost","epp"].forEach((name,i)=>{
        const field=inputs[source+"_"+name];
        if(!field.disabled)field.value=String(preset[i]);
      });
    }
    get("power-note").textContent="Review the suggested processor settings, then save for this mode.";
    e.target.value="";
  };
  add("#policy-save",async()=>{
    if(!data)return;
    const m=mode(), rules={...data.saved[m]};
    for(const [k,input] of Object.entries(inputs)){
      if(input.disabled)continue;
      if(!input.reportValidity())return;
      if(input.value!=="")rules[k]=Number(input.value);else delete rules[k];
    }
    await call("power_limits",m,rules);
    data.saved[m]=rules;
    get("power-note").textContent="Saved for "+m+". Applies on next activation.";
    toast("Power settings saved");
  });
  add("#policy-clear",async()=>{
    const m=mode();
    await call("power_limits",m,{});
    delete data.saved[m];render();
    get("power-note").textContent="Removed saved overrides for "+m+".";
  });
  add("#battery-flow",async()=>{
    const note=get("flow-note");
    note.textContent="Reading battery sensors…";
    try{
      const rows=await call("battery_flow");
      note.textContent=rows.map(r=>[r.state,r.watts!=null?r.watts+" W":"",r.volts!=null?r.volts+" V":"",r.remaining!=null?r.remaining+" Wh remaining":""].filter(Boolean).join(" · ")).join(" / ")||"No battery readings available.";
    }catch{note.textContent="Windows could not report battery flow.";}
  });
  add("#charge-save",async()=>{
    const level=Number(get("charge-alert").value);
    await call("charge_reminder",level);
    toast(level?"Charge reminder saved":"Charge reminder off");
  });
  get("unplug-saver").onchange=async e=>{
    const box=e.target;box.disabled=true;
    try{await call("auto_saver",box.checked);toast(box.checked?"Battery Saver will start on the next unplug if no mode is active":"Automatic Battery Saver off");}
    catch{box.checked=!box.checked;}finally{box.disabled=false;}
  };
  add("#open-vantage",async()=>{if(!await call("charging_app",true))toast("Vantage is no longer installed.");});
  const canvas=get("fan-preview"),ctx=canvas.getContext("2d"),note=get("curve-note");
  let loaded=null,ticket=0;
  const fields=Array.from({length:5},(_,i)=>{
    const row=document.createElement("div");row.className="toolrow";
    get("fan-values").append(row);
    return ["°C","%"].map((unit,j)=>{
      const input=document.createElement("input");
      input.className="field";input.style.width="78px";input.type="number";
      input.min=j?"0":"1";input.max="100";input.step="1";
      input.setAttribute("aria-label","Point "+(i+1)+" "+(j?"fan percentage":"temperature"));
      input.oninput=()=>{ticket++;draw();note.textContent="Unsaved preview";};
      row.append(input,unit);return input;
    });
  });
  function points(){return fields.map(pair=>pair.map(el=>el.valueAsNumber));}
  function draw(sample){
    ctx.clearRect(0,0,320,145);
    ctx.strokeStyle="#8997b055";ctx.fillStyle=getComputedStyle(note).color;
    ctx.font="11px Segoe UI";
    for(let i=0;i<=100;i+=25){
      ctx.beginPath();ctx.moveTo(38,115-i);ctx.lineTo(288,115-i);ctx.stroke();
      ctx.fillText(i+"%",1,119-i);ctx.fillText(i+"°",33+2.5*i,134);
    }
    const pairs=points();
    if(!pairs.flat().every(Number.isFinite))return;
    ctx.beginPath();ctx.strokeStyle="#527aff";ctx.lineWidth=2;
    for(const [x,y] of pairs)ctx.lineTo(38+x*2.5,115-y);
    ctx.stroke();ctx.lineWidth=1;
    for(const [x,y] of pairs){ctx.fillStyle="#527aff";ctx.fillRect(35+x*2.5,112-y,6,6);}
    if(sample){ctx.fillStyle="#ec7820";ctx.beginPath();ctx.arc(38+2.5*sample.temp,115-sample.demand,5,0,2*Math.PI);ctx.fill();}
  }
  async function curve(action){
    const target=mode(),id=++ticket;
    if(action!=="load" && loaded!==target)return toast("Reload this mode first.");
    if(action==="load")loaded=null;
    if(action==="reset"&&!confirm("Remove saved curve for "+target+"?"))return;
    const result=await call("fan_design",target,action,action==="load"||action==="reset"?null:points());
    if(id!==ticket||target!==mode())return;
    loaded=target;
    result.points.forEach((pair,i)=>pair.forEach((v,j)=>fields[i][j].value=v));
    draw(action==="sample"?result:null);
    note.textContent=target+" · "+(result.path|| (action==="sample"?result.temp+" °C · simulated fan demand "+result.demand+"%":action==="save"?"Design saved":"Preview only"));
  }
  for(const action of ["load","reset","sample","save","export"])add("#curve-"+action,()=>curve(action));
  function refreshCurve(){
    if(get("curve-design").open)curve("load").catch(()=>note.textContent="Unable to load the design.");
  }
  get("curve-design").ontoggle=refreshCurve;
  get("tool-mode").addEventListener("change",refreshCurve);
  return load;
}
