const assert=require("node:assert/strict");
const src=require("fs").readFileSync(process.argv[2]||require("path").join(__dirname,"..","web","app.js"),"utf8");
const code=src.slice(src.indexOf("  let watchId=0"),src.indexOf('  add("#route-check"'));
const elements=new Map();
const $=key=>{
  if(!elements.has(key))elements.set(key,{children:[],append(str){this.textContent+=str},prepend(el){this.children.unshift(el.textContent)},replaceChildren(){this.children=[]}});
  return elements.get(key);
};
const results=[{online:true,name:"Ethernet",ms:12},{online:false},{online:true,name:"Wi-Fi",ms:20},{online:true,name:"Ethernet",ms:11}];
let clock=0,next,end,requests=0;
const schedule=(fn,ms)=>{if(ms===90000)end=fn;else next=fn;return fn;};
new Function("$","window","document","setTimeout","clearTimeout","call","Date",code)($,{addEventListener(){}},{createElement(){return {}}},schedule,()=>{},async()=>results[requests++],{now:()=>clock});
async function run(){
 $("#path-watch").onclick();
 await Promise.resolve();
 for(let i=1;i<4;i++){
  clock+=4000;await next();
 }
 const rows=$("#path-history").children;
 console.log(rows);
 assert.equal(rows.length,4);
 assert.match(rows[1],/Wi-Fi.*4 s/);
 assert.match(rows[0],/Ethernet/);
 end();
 assert.equal($("#path-watch").disabled,false);
 assert.equal($("#path-stop").hidden,true);
 assert.match($("#path-summary").textContent,/3\/4 verified/);
 $("#path-watch").onclick();$("#path-stop").onclick();
 await Promise.resolve();
 assert.match($("#path-summary").textContent,/Stopped/);
 assert.equal($("#path-history").children.length,0);
 console.log("PASS recovery timing, event order, stop and late response");
}
run().catch(e=>{console.error(e);process.exitCode=1;});

