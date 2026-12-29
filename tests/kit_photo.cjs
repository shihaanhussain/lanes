// Run with node tests/kit_photo.cjs. Fixtures observe canvas operations without reading local photos.
const assert = require("node:assert/strict");
const fs = require("node:fs"), path = require("node:path"), vm = require("node:vm");
const tools = new Map(), calls = [];
let before = 0, after = 0, width = 400, height = 200;
const context = vm.createContext({
  Blob,
  register(cat,name,run,hint,accept) {
    assert(!tools.has(name));
    tools.set(name,{cat,run,hint,accept});
  },
  async createImageBitmap() {
    before++;
    return {width,height,close(){after++;}};
  },
  OffscreenCanvas:class {
    constructor(w,h){this.width=w;this.height=h;}
    getContext() {
      this.ctx={
        filter:"none",
        drawImage(...args){calls.push(args.slice(1));},
        fillRect(){}, clearRect(){}, strokeText(){}, fillText(s){calls.push(s);},
        getImageData(){return {data:new Uint8ClampedArray([100,100,100,255,110,110,110,255,100,100,100,255])};},
        putImageData({data}){calls.push([...data]);}
      };
      return this.ctx;
    }
    async convertToBlob({type}) {
      calls.push(this.ctx.filter);
      return new Blob([this.width+"x"+this.height],{type});
    }
  }
});
function load(script){
  vm.runInContext(fs.readFileSync(path.join(__dirname,"../web/"+script+".js"),"utf8"),context);
}
load("kit_files");
const beforePhoto=tools.size;
load("kit_photo");
function file(w,h) {
  const header=Buffer.from("89504e470d0a1a0a0000000d494844520000000000000000","hex");
  header.writeUInt32BE(w,16);
  header.writeUInt32BE(h,20);
  return new Blob([header],{type:"image/png"});
}
async function check(name,s,expected) {
  calls.length=0;
  const result=await tools.get(name).run(s,file(width,height));
  assert.equal(result.blob.type,"image/png");
  assert.equal(await result.blob.text(),expected);
}
(async()=>{
  const photos=[...tools].slice(beforePhoto);
  assert.equal(photos.length,25);
  for(const [name,{cat,hint,accept}] of photos) {
    assert.equal(accept,".png,.jpg,.jpeg,.webp");
    assert(hint);
    if(cat==="Social") {
      const [w,h]=hint.split(" pixels")[0].split(" × ");
      await check(name,"",w+"x"+h);
      assert.equal(calls[0].length,8);
      await check(name,"fit #aabbcc",w+"x"+h);
      assert.equal(calls[0].length,4);
    }
  }
  for (const [name,input,filter] of [
    ["Grayscale photo","","grayscale(100%)"],["Sepia photo","75","sepia(75%)"],
    ["Rotate hue","-90","hue-rotate(-90deg)"],["Invert colors","","invert(100%)"],
    ["Blur photo","3","blur(3px)"],["Adjust contrast","40","contrast(140%)"],
    ["Adjust saturation","0","saturate(0%)"],["Lighten or darken","-20","brightness(80%)"]
  ]) {
    await check(name,input,"400x200");
    assert.equal(calls.at(-1),filter);
  }
  await check("Photo border","20 #123456","440x240");
  assert.deepEqual(calls[0],[20,20]);
  await check("Text watermark","TEST","400x200");assert(calls.includes("TEST"));
  await check("Pixelate photo","8","400x200");assert.deepEqual(calls[0],[0,0,50,25]);
  await check("Fit or cover canvas","100 100 fit","100x100");assert.deepEqual(calls[0],[0,25,100,50]);
  await check("Fit or cover canvas","100 100 cover","100x100");assert.deepEqual(calls[0],[100,0,200,200,0,0,100,100]);
  for(const [name,input] of [
    ["Photo border","2049"],["Photo border","20 red"],["Text watermark","a\nb"],
    ["Pixelate photo","1"],["Blur photo","41"],["Fit or cover canvas","8192 8192"],
    ["Fit or cover canvas","0 10"],["Fit or cover canvas","100 50 stretch"],
    ["Instagram square image","fit #oops"]
  ]) await assert.rejects(tools.get(name).run(input,file(400,200)));
  width=3;height=1;
  await check("Sharpen photo","100","3x1");
  assert.deepEqual(calls[1],[90,90,90,255,130,130,130,255,90,90,90,255]);
  assert.equal(before,after);
  console.log("PASS",photos.length,"photo tools, presets, geometry, pixel math, malformed input and cleanup");
})().catch(e=>{console.error(e);process.exitCode=1;});
