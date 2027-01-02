"use strict";
const fs=require("node:fs"),path=require("node:path"),vm=require("node:vm"),assert=require("node:assert/strict");
const source=fs.readFileSync(path.join(__dirname,"../web/compare_images.js"),"utf8");
const storage=new Map(), pending=[];
let decodes=0, closed=0;
const image=(width=20,height=10)=>({width,height,close(){closed++;}});
function mount(){
  const nodes={},window={addEventListener(name,fn){this[name]=fn;}},buttons={};
  function node(){
    return {dataset:{},style:{setProperty(k,v){this[k]=v;}},setAttribute(k,v){this[k]=v;},
      clientWidth:300,clientHeight:200,getBoundingClientRect(){return {left:10,width:300};},
      setPointerCapture(){},getContext(){return {clearRect(){},drawImage:(_, ...args)=>{this.draw=args;}};}};
  }
  const root={dataset:{},querySelector:s=>nodes[s.slice(4)],querySelectorAll:()=>Object.values(buttons),
    set innerHTML(markup){
      for(const [,id,attrs] of markup.matchAll(/id="lc-([\w-]+)"([^>]*)>/g)){
        nodes[id]=node();nodes[id].value=attrs.match(/value="(\d+)"/)?.[1]||"";
      }
      for(const [,name] of markup.matchAll(/data-lc-layout="(\w+)"/g)){
        buttons[name]=node();buttons[name].dataset.lcLayout=name;
      }
    }};
  vm.runInNewContext(source,{window,devicePixelRatio:2,document:{getElementById:()=>root},
    ResizeObserver:class{observe(){}},localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},
    createImageBitmap(file){
      decodes++;
      if(file.defer)return new Promise(resolve=>pending.push(resolve));
      if(file.fail)throw Error("private diagnostic");
      return file.large?image(5000,5000):image();
    }});
  return {root,window,buttons,nodes};
}
function png(w=20,h=10){
  const b=Buffer.from("89504e470d0a1a0a0000000d494844520000000000000000","hex");
  b.writeUInt32BE(w,16);b.writeUInt32BE(h,20);return b;
}
(async()=>{
  const {root,window,buttons,nodes:n}=mount();
  const choose=(id,data,options={})=>{
    n[id].files=[Object.assign(new Blob([data]),options)];
    return n[id].onchange();
  };
  assert.equal(root.dataset.layout,"pair");
  assert.equal(window.lanesCompareBusy,false);
  for(const data of [png(0),png(8193),png(5000,5000),Buffer.alloc(4),"<svg/>",Buffer.from("ffd8ffda00000000000000","hex")]){
    await choose("before",data);assert.equal(window.lanesCompareBusy,false);
  }
  n.before.files=[{size:24*1048576+1}];await n.before.onchange();
  assert.match(n.status.textContent,/24 MiB/);
  assert.equal(decodes,0);
  await choose("before",png(),{fail:true});assert.doesNotMatch(n.status.textContent,/private/);
  await choose("before",png(),{large:true});assert.equal(closed,1);
  await choose("before",png());assert.equal(window.lanesCompareBusy,true);assert.ok(n.stage.hidden);
  await choose("after",Buffer.from("ffd8ffc0000b08000a001401011100","hex"));
  assert.equal(n.stage.hidden,false);
  assert.deepEqual(n.left.draw,[0,50,600,300]);assert.deepEqual(n.left.draw,n.right.draw);
  const press=key=>n.stage.onkeydown({key,preventDefault(){}});
  press("+");press("ArrowRight");assert.ok(n.left.draw[0]<-75);
  assert.deepEqual(n.left.draw,n.right.draw);
  press("0");assert.equal(n.zoom.value,"1");
  buttons.split.onclick();
  n.stage.onpointerdown({isPrimary:true,button:0,clientX:85,pointerId:1});
  assert.equal(n.stage.style["--lc-cut"],"25%");
  n.center.onclick();assert.equal(n.wipe.value,"50");
  buttons.overlay.onclick();
  assert.equal(n.right.style.opacity,.65);
  assert.equal(n.left.style.opacity,.35);
  n.blend.value="99";n.blend.oninput();
  assert.equal(n.left.style.opacity,.01);assert.equal(n.right.style.opacity,.99);
  n.original.onclick();assert.equal(n.right.style.opacity,0);
  n.edited.onclick();assert.equal(n.left.style.opacity,0);
  assert.deepEqual([...storage.values()],["overlay"]);
  assert.equal(mount().root.dataset.layout,"overlay");
  const webp=Buffer.alloc(30);webp.write("RIFF");webp.write("WEBPVP8X",8);
  webp[24]=19;webp[27]=9;
  await choose("after",webp);
  assert.ok(!n.stage.hidden);
  const job=choose("before",png(),{defer:true});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(pending.length,1);
  n.reset.onclick();assert.equal(window.lanesCompareBusy,false);
  pending.shift()(image());await job;
  assert.equal(closed,5);assert.equal(n.left.width,1);assert.ok(n.stage.hidden);
  assert.equal(window.lanesCompareBusy,false);
  assert.equal(n.before.value+n.after.value,"");
  await choose("before",png());
  window.pagehide({persisted:true});assert.ok(window.lanesCompareBusy);
  window.pagehide({persisted:false});assert.equal(closed,6);assert.equal(window.lanesCompareBusy,false);
  console.log("PASS comparison limits, three formats, linked views, split, overlay, reset and stale bitmap disposal");
})().catch(e=>{console.error(e);process.exitCode=1;});
