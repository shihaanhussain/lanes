"use strict";
// node tests/pdf_forms.cjs — synthetic controls and a mocked local PDF bridge.
const assert=require("node:assert/strict"),vm=require("node:vm"),path=require("node:path"),fs=require("node:fs");
const script=fs.readFileSync(path.join(__dirname,"../web/pdf_forms.js"),"utf8");
const stored=new Map();
const localStorage={setItem:(k,v)=>stored.set(k,v),getItem:k=>stored.get(k)};
function create(extra={},textOptions={},radios=[]){
  const nodes=new Map();
  class Element{
    constructor(tag){Object.assign(this,{tag,children:[],dataset:{},style:{},value:"",textContent:""});}
    set innerHTML(html){
      for(const [,tag,id] of html.matchAll(/<([a-z]+)[^>]* id="lf-([a-z]+)"/g))nodes.set(id,new Element(tag));
      nodes.get("layout").value="panel";
    }
    append(...items){this.children.push(...items);}
    replaceChildren(){this.children=[];this.textContent="";}
    querySelector(selector){
      if(selector==="[data-field]")return this.children[0].children[1];
      return nodes.get(selector.slice(4));
    }
    setAttribute(k,v){this[k]=v;}
    removeAttribute(k){delete this[k];}
    focus(){this.focused=true;}
    decode(){return Promise.resolve();}
    closest(selector){return selector.includes("hidden") && this.hidden ? this : null;}
    getClientRects(){return [this.getBoundingClientRect()];}
    getBoundingClientRect(){return {left:20,top:50,width:500,height:700};}
  }
  const root=new Element("div"),calls=[],saves=[];
  const fields=[
    {id:"f0",type:"text",page:0,label:"<b>Name</b>",maxLength:10,value:"Old",...textOptions},
    {id:"f1",type:"checkbox",page:0,label:"Check",value:false},
    {id:"f2",type:"choice",page:0,label:"Choose",value:"A",options:["A","B"],...extra},
    {id:"f3",type:"text",page:1,label:"Second",value:""},...radios
  ].map((f,i)=>({...f,x:.1,y:.1*i,w:.5,h:.05}));
  const api={async pdf_editor(action,options,source){
    calls.push({action,options});
    assert.equal(source,"UERG");
    if(action==="inspect")return {pages:[{width:400,height:600},{width:300,height:800}],fields};
    if(action==="preview")return {image:"data:image/png;base64,AAAA"};
    if(action==="fill")return {data:"COPY"};
    throw Error("Unknown action");
  }};
  const window=Object.assign(new EventTarget(),{pywebview:{api},savePDFCopy:async data=>{saves.push(data);return false;}});
  const document=Object.assign(new EventTarget(),{getElementById:()=>root,createElement:tag=>new Element(tag)});
  class MutationObserver{
    constructor(fn){this.fn=fn;}
    observe(){root.depart=this.fn;}
    disconnect(){delete root.depart;}
    takeRecords(){return [];}
  }
  class FileReader{readAsDataURL(){this.result="data:application/pdf;base64,UERG";this.onload();}}
  vm.runInNewContext(script,{window,document,FileReader,localStorage,MutationObserver,AbortController});
  const el=id=>nodes.get(id);
  function open(size=3){el("file").files=[{size}];return el("file").onchange();}
  function layout(value){el("layout").value=value;el("layout").onchange();}
  return {window,root,el,open,layout,calls,saves,api};
}
(async()=>{
  for(const initial of [[],["","C"]]){
    const trial=create({multiple:true,value:initial,options:["","<B>","C"],unselected:!initial.length});
    const {el,layout}=trial;
    await trial.open();
    const side=()=>el("fields").children.at(-1).children[1];
    const box=()=>el("overlays").children[2];
    const selected=field=>field.children.filter(o=>o.selected).map(o=>o.value);
    function choose(field,labels){
      field.children.forEach(o=>o.selected=labels.includes(o.value));
      field.onchange();
    }
    assert.equal(side().multiple,true);
    assert.equal(el("multi").hidden,false);
    assert.equal(side()["aria-describedby"],"lf-multi");
    assert.deepEqual(selected(side()),initial);
    assert.equal(side().children[0].textContent,"(Blank)");
    assert.equal(side().children[1].textContent,"<B>");
    assert.equal(box().textContent,initial.length?"(Blank)\nC":"");
    choose(side(),["<B>",""]);
    assert.equal(box().textContent,"(Blank)\n<B>");
    layout("page");
    assert.deepEqual(selected(box()),["","<B>"]);
    choose(box(),initial);
    await el("save").onclick();
    assert(!trial.calls.some(c=>c.action==="fill"));
    layout("steps");
    box().onclick();
    assert.deepEqual(selected(side()),initial);
    choose(side(),initial.length?[]:["C","<B>"]);
    layout("panel");
    assert.deepEqual(selected(side()),initial.length?[]:["<B>","C"]);
    await el("save").onclick();
    assert.deepEqual(Array.from(trial.calls.find(c=>c.action==="fill").options.values.f2),initial.length?[]:["<B>","C"]);
    await el("next").onclick();
    assert.equal(el("multi").hidden,true);
    el("clear").onclick();
  }
  for(const initial of ["","Yes"]){
    const trial=create({}, {},["Yes","<No>"].map(option=>({
      type:"radio",id:"f4",label:"Agree?",value:initial,option,page:0
    })));
    await trial.open();
    const {el,layout}=trial;
    const options=()=>el("overlays").children.slice(3);
    const group=()=>el("fields").children.at(-1);
    assert.equal(group().tag,"fieldset");
    assert.equal(group().children[0].textContent,"Agree?");
    assert.equal(el("progress").max,4);
    const [yes,no]=group().children.slice(1,3).map(label=>label.children[0]);
    assert.equal(yes.checked,!!initial);
    assert.equal(no.checked,false);
    assert.equal(no.type,"radio");
    assert.equal(no.name,yes.name);
    assert.match(no["aria-label"],/Agree.*<No>/);
    no.checked=true;no.onchange();
    assert.equal(yes.checked,false);
    assert.equal(options()[1]["aria-pressed"],"true");
    assert.equal(options()[0]["aria-pressed"],"false");
    layout("page");
    assert.equal(options()[1].checked,true);
    assert.equal(options()[1].value,"<No>");
    assert.equal(el("undo").children.length,initial?0:1);
    if(!initial)el("undo").children[0].onclick();
    else {options()[0].checked=true;options()[0].onchange();}
    assert.equal(options()[1].checked,false);
    assert.equal(options()[0].checked,!!initial);
    await el("save").onclick();
    assert(!trial.calls.some(c=>c.action==="fill"));
    layout("steps");
    options()[1].onclick();
    assert.equal(el("progress").value,4);
    assert.equal(group().tag,"fieldset");
    assert.equal(group().children[2].children[0].checked,true);
    if(!initial){
      group().children.at(-1).onclick();
      assert.equal(group().children[2].children[0].checked,false);
      options()[1].onclick();
    }
    layout("panel");
    assert.equal(group().children[2].children[0].checked,true);
    await el("save").onclick();
    assert.deepEqual({...trial.calls.find(c=>c.action==="fill").options.values},{f4:"<No>"});
    el("clear").onclick();
    assert.equal(el("undo").children.length,0);
  }
  {
    const trial=create({}, {multiline:true,maxLength:64,value:"Line 1\r\nLine 2"});
    await trial.open();
    const side=()=>trial.el("fields").children[0].children[1];
    const box=()=>trial.el("overlays").children[0];
    const original="Line 1\nLine 2", draft="First\n\n<Second>\n";
    assert.equal(side().tag,"textarea");
    assert.equal(side().maxLength,64);
    const rejected=(text,start,end)=>{
      let prevented=false;
      Object.assign(side(),{selectionStart:start,selectionEnd:end});
      side().onpaste({clipboardData:{getData:()=>text},preventDefault(){prevented=true;}});
      return prevented;
    };
    assert.equal(rejected("z".repeat(64),0,0),true);
    assert.match(trial.el("status").textContent,/64/);
    assert.equal(rejected("z".repeat(64),0,original.length),false);
    assert.equal(rejected("x".repeat(63)+"\r\n",0,original.length),false);
    assert.equal(rejected("x".repeat(63)+"\r\ny",0,original.length),true);
    assert.equal(side().value,original);
    assert.equal(box().textContent,original);
    side().value=draft;side().oninput();
    assert.equal(box().textContent,draft);
    trial.layout("page");
    assert.equal(box().tag,"textarea");
    assert.equal(box().value,draft);
    box().value=original;box().oninput();
    await trial.el("save").onclick();
    assert(!trial.calls.some(c=>c.action==="fill"),"restoring the original must undo the change");
    trial.layout("steps");
    assert.equal(side().tag,"textarea");
    assert.equal(side().value,original);
    side().value=draft;side().oninput();
    trial.el("forward").onclick();
    box().onclick();
    assert.equal(side().value,draft);
    await trial.el("save").onclick();
    assert.deepEqual({...trial.calls.find(c=>c.action==="fill").options.values},{f0:draft});
    trial.el("clear").onclick();
    trial.layout("panel");
    assert(![...stored.values()].includes(draft));
  }
  for (const reset of [true,false]){
    const trial=create({value:"",unselected:true,options:["", "Family plan"]});
    await trial.open();
    trial.layout("page");
    const choice=trial.el("overlays").children[2];
    assert.equal(choice.children.length,3);
    const initial=choice.children[0].value;
    assert.notEqual(initial,"");
    assert.equal(choice.value,initial);
    choice.value="Family plan";choice.onchange();
    choice.value=reset?initial:"";choice.onchange();
    trial.layout("panel");
    const input=trial.el("fields").children[0].children[1];
    input.value="New";input.oninput();
    await trial.el("save").onclick();
    const result=trial.calls.find(c=>c.action==="fill").options.values;
    assert.deepEqual({...result},reset?{f0:"New"}:{f0:"New",f2:""});
    trial.el("clear").onclick();
  }
  const {window,root,el,open,layout,calls,saves,api}=create();
  assert.equal(root.dataset.layout,"panel");
  assert.equal(window.lanesPDFBusy,false);
  await open(8*1024*1024+1);
  assert.match(el("status").textContent,/8 MiB/);
  assert.equal(calls.length,0);
  await open();
  assert.equal(window.lanesPDFBusy,true);
  assert.deepEqual(calls.map(x=>x.action),["inspect","preview"]);
  const first=()=>el("fields").children[0].children[1];
  assert.equal(first().maxLength,10);
  assert.equal(el("fields").children[0].children[0],"<b>Name</b>");
  first().value="Alice";first().oninput();
  assert.equal(el("overlays").children[0].textContent,"Alice");
  layout("page");
  const [text,check,choice]=el("overlays").children;
  assert.equal(text.value,"Alice");
  assert.equal(text.style.left,"10%");
  check.checked=true;check.onchange();
  choice.value="B";choice.onchange();
  layout("steps");
  assert.equal(el("fields").children.length,1);
  el("forward").onclick();
  assert.equal(first().checked,true);
  el("overlays").children[2].onclick();
  assert.equal(first().value,"B");
  await el("next").onclick();
  assert.equal(first().dataset.field,"f3");
  el("mark").value="A. Sample";el("mark").oninput();
  await el("save").onclick();
  assert.equal(saves.length,0);
  el("place").onclick();
  assert(el("save").disabled);
  el("target").onclick({detail:1,clientX:21,clientY:749});
  assert(!el("sign").hidden);
  await el("prev").onclick();
  assert(el("sign").hidden);
  window.savePDFCopy=async data=>{saves.push(data);throw Error("Activation expired");};
  await el("save").onclick();
  const fills=()=>calls.filter(c=>c.action==="fill");
  const {values,mark}=fills()[0].options;
  assert.deepEqual({...values},{f0:"Alice",f1:true,f2:"B"});
  assert.equal(mark.page,1);assert.equal(mark.x,0);assert(mark.y+mark.h<=1);
  assert.match(el("status").textContent,/retry/);
  window.savePDFCopy=async data=>{saves.push(data);return false;};
  const retry=el("save").onclick();
  assert.deepEqual(saves,["COPY","COPY"],"retry retains activation");
  await retry;
  assert.equal(fills().length,1);
  first().value="Bob";first().oninput();
  await el("save").onclick();
  assert.equal(fills()[1].options.values.f0,"Bob");
  layout("panel");
  await el("save").onclick();
  assert.equal(fills().length,3);
  el("remove").onclick();
  window.savePDFCopy=async()=>true;
  await el("save").onclick();
  assert.equal(fills()[3].options.mark,null);
  assert.match(el("status").textContent,/saved/);
  layout("steps");
  assert.equal(create().root.dataset.layout,"steps");
  assert.deepEqual([...stored.values()],["steps"]);
  el("clear").onclick();
  assert(!window.lanesPDFBusy && el("editor").hidden && !el("image").src);
  assert.equal(el("fields").children.length,0);
  let release;
  const bridge=api.pdf_editor;
  api.pdf_editor=(action,...args)=>action==="preview"?new Promise(resolve=>{release=resolve;}):bridge(action,...args);
  const loading=open();
  await new Promise(resolve=>setImmediate(resolve));
  el("clear").onclick();
  release({image:"data:image/png;base64,STALE"});
  await loading;
  assert(!window.lanesPDFBusy && !el("image").src);
  api.pdf_editor=(action,...args)=>action==="preview"?{error:"Render failed"}:bridge(action,...args);
  await open();
  assert(!el("retry").hidden && el("side").inert && el("mark").disabled && el("save").disabled);
  assert(!el("editor").inert,"page navigation and retry are still reachable");
  first().value="Unready";first().oninput();
  api.pdf_editor=bridge;
  await el("retry").onclick();
  assert(el("retry").hidden && !el("side").inert && !el("mark").disabled);
  assert.equal(first().value,"Old");
  window.savePDFCopy=async data=>{saves.push(data);return true;};
  let attempts=0;
  api.pdf_editor=action=>{
    assert.equal(action,"fill");attempts++;
    return new Promise(resolve=>{release=resolve;});
  };
  for(const [index,leave] of [
    ()=>{root.hidden=true;},()=>root.depart(),()=>window.dispatchEvent(new Event("lanes-media-hide"))
  ].entries()){
    first().value="Change"+index;
    first().oninput();
    const before=saves.length;
    const preparing=el("save").onclick();
    leave();
    release({data:"prepared"+index});
    await preparing;
    assert.equal(saves.length,before);
    assert.equal(el("save").textContent,"Save prepared copy");
    assert(!root.depart);
    root.hidden=false;
    const save=el("save").onclick();
    assert.equal(saves[before],"prepared"+index);
    await save;
    assert.equal(attempts,index+1);
  }
  el("clear").onclick();
  api.pdf_editor=async()=>({error:"Protected document"});
  await open();
  assert.equal(el("status").textContent,"Protected document");
  assert(!window.lanesPDFBusy);
  console.log("PASS PDF layouts, multi-selection, radio groups, field edits, mark bounds, save retry, invalidation, privacy, stale preview, retry and deferred picker");
})().catch(error=>{console.error(error);process.exitCode=1;});
