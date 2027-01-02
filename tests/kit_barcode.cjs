"use strict";
// Decode the raster rather than consulting the encoder's own lookup table.
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

let barcode, active;
class Canvas {
  constructor(width,height) {
    this.width = width;
    this.height = height;
    this.samples = new Uint8Array(width*height).fill(2);
    active = this;
  }
  getContext(kind) {
    assert.equal(kind,"2d");
    const {width,height,samples} = this;
    return {fillRect(x,y,w,h) {
      assert.ok([x,y,w,h].every(Number.isInteger));
      assert.ok(x>=0 && y>=0 && w>0 && h>0 && x+w<=width && y+h<=height);
      assert.ok(["#000","#fff"].includes(this.fillStyle));
      for (let i=y; i<y+h; i++) samples.fill(+(this.fillStyle==="#000"),i*width+x,i*width+x+w);
    }};
  }
  async convertToBlob({type}) {
    return {type,width:this.width,height:this.height,pixels:this.samples};
  }
}
vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../web/kit_files.js"),"utf8"),{
  OffscreenCanvas:Canvas,
  register(category,title,run,hint,accept) {
    if (title!=="Code 128 barcode") return;
    assert.equal(category,"Design");
    assert.match(hint,/64 printable ASCII/);
    assert.ok(!accept);
    barcode=run;
  }
});

// Every data and checksum value 0–102, as concatenated 11-bit strings.
// Independent reference fingerprint from ISO/IEC 15417 run lengths,
// cross-checked against BWIPP's code128 symbol encodings.
const fingerprint = "bb597bace9fb17cf9a1736c91a2af5f9c1020da3b916ef725050f3e6ed34105e";
const masks = new Map();
function remember(index,bits) {
  if (masks.has(index)) assert.equal(masks.get(index),bits);
  masks.set(index,bits);
}

async function scan(text) {
  const {blob,name}=await barcode(text);
  assert.equal(name,"barcode.png");
  assert.equal(blob.type,"image/png");
  assert.equal(active.width,1);
  assert.equal(active.height,1);
  const {pixels,width,height}=blob;
  assert.ok(!pixels.includes(2),"background must be opaque");
  const center = width*Math.floor(height/2);
  const row = pixels.subarray(center,center+width);
  const first=row.indexOf(1), last=row.lastIndexOf(1);
  const modules=(text.length+2)*11+13;
  const unit=(last-first+1)/modules;
  assert.ok(Number.isInteger(unit) && unit>0);
  assert.ok(first>=10*unit && width-last-1>=10*unit,"white quiet zones");
  let bits="";
  for(let x=first;x<=last;x+=unit) {
    assert.ok(row.subarray(x,x+unit).every(v=>v===row[x]));
    bits+=row[x];
  }
  assert.equal(bits.slice(0,11),"11010010000");
  assert.equal(bits.slice(-13),"1100011101011");
  let checksum=104;
  for(let i=1;i<=text.length;i++) {
    const value=text.charCodeAt(i-1)-32;
    checksum+=i*value;
    remember(value,bits.slice(i*11,i*11+11));
  }
  remember(checksum%103,bits.slice(-24,-13));
  return bits;
}

(async()=>{
  for(const text of ["", "A".repeat(65),"abc\n","\t","\x00","\x7f","café","🎉"])
    await assert.rejects(barcode(text),/printable ASCII/);
  assert.equal(active,undefined);
  // A B C have values 33 34 35. Start B + weighted sum is 310, check value 1.
  assert.equal(await scan("ABC"),"11010010000"+"10100011000"+"10001011000"+"10001000110"+"11001101100"+"1100011101011");
  const all=Array.from({length:95},(_,i)=>String.fromCharCode(32+i)).join("");
  await scan(all.slice(0,64));
  await scan(all.slice(64));
  await scan(" A ");
  for(let n=95;n<=102;n++) await scan(all[n-9]+all[4]);
  assert.equal(masks.size,103);
  const encoded=Array.from({length:103},(_,i)=>masks.get(i)).join("");
  assert.equal(crypto.createHash("sha256").update(encoded).digest("hex"),fingerprint);
  console.log("PASS Code 128-B printable ASCII, quiet zones, weighted check, all 103 masks and bounds");
})().catch(e=>{console.error(e);process.exitCode=1;});
