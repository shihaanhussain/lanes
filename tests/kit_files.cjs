// node tests/kit_files.cjs
const assert=require("node:assert/strict"), vm=require("node:vm"), fs=require("node:fs"), path=require("node:path");
const tools=new Map();
let opens=0,closes=0;
const mock={
  register(category,name,run,hint,accept){
    assert(!tools.has(name));assert(hint);
    if(!accept) assert.equal(category,"Design");
    tools.set(name,run);
  },
  crypto:require("node:crypto").webcrypto,Blob,TextEncoder,CompressionStream,DecompressionStream,
  async createImageBitmap(){opens++;return {width:4,height:2,close(){closes++;}};},
  OffscreenCanvas:class {
    constructor(w,h){this.width=w;this.height=h;}
    getContext(){return {createLinearGradient(){return {addColorStop(){}};},drawImage(){},fillRect(){},translate(){},rotate(){},scale(){},getImageData(){return {data:[255,0,0,255,0,255,0,0]};}};}
    async convertToBlob({type="image/png"}={}){return new Blob([this.width+"x"+this.height],{type});}
  }
};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../web/kit_files.js"),"utf8"),mock);
const run=async(name,input="",file)=>tools.get(name)(input,file);
function wave(){
  const b=Buffer.alloc(52);
  b.write("RIFF"); b.write("WAVEfmt ",8); b.write("data",36);
  for(const [i,n] of [[4,44],[16,16],[24,8000],[28,32000],[40,8]]) b.writeUInt32LE(n,i);
  for(const [i,n] of [[20,1],[22,2],[32,4],[34,16],[44,-500],[46,100],[48,400],[50,0]]) b.writeInt16LE(n,i);
  return new File([b],"sample.wav");
}
(async()=>{
  assert.equal(tools.size,22);
  assert.equal(await run("Color scale","#000 #fff 3"),"#000000\n#808080\n#ffffff");
  assert.match(await run("Color contrast","#fff 000"),/^21.000:1/);
  await assert.rejects(run("Color contrast","bad-color #000"));
  await assert.rejects(run("Color scale","fff 000 128"));
  const file=new File(["abc"],"letters.txt");
  const checksum="ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";
  assert.equal(await run("SHA-256 checksum","",file),checksum);
  assert.equal(await run("SHA-256 checksum",checksum.toUpperCase(),file),"Match\n"+checksum);
  assert.match(await run("SHA-256 checksum","0".repeat(64),file),/^Mismatch/);
  assert.match(await run("Hex preview","1 2",file),/62 63.*bc/);
  assert.match(await run("Hex preview","",file),/61 62 63.*abc/);
  const gz=await run("Compress to GZIP","",file);
  assert.equal(await (await run("Unpack GZIP","",gz.blob)).blob.text(),"abc");
  await assert.rejects(run("Unpack GZIP","",file));
  await assert.rejects(run("Unpack GZIP","",new Blob([require("node:zlib").gzipSync(Buffer.alloc(33*1048576))])),/exceeds/);
  const read=async result=>Buffer.from(await result.blob.arrayBuffer());
  const audio=wave();
  const faded=await read(await run("Fade WAV in and out","0.000125 0",audio));
  assert.equal(faded.readInt16LE(44),0);assert.equal(faded.readInt16LE(46),0);assert.equal(faded.readInt16LE(48),400);
  await assert.rejects(run("Fade WAV in and out","1 1",audio));
  const quieter=await read(await run("WAV volume","-6",audio));
  assert.equal(quieter.readInt16LE(44),-251);
  await assert.rejects(run("WAV volume","40",audio));
  assert.match(await run("WAV details","",audio),/8000 Hz\nStereo/);
  await assert.rejects(run("WAV details","",file));
  await assert.rejects(run("Trim WAV","1 2",audio));
  const trimmed=await read(await run("Trim WAV","0.000125 0.00025",audio));
  assert.equal(trimmed.length,48); assert.equal(trimmed.readInt16LE(44),400);
  const mono=await read(await run("Stereo to mono","",audio));
  assert.equal(mono.readInt16LE(44),-200);assert.equal(mono.readInt16LE(46),200);
  assert.equal(mono.readUInt16LE(22),1);assert.equal(mono.readUInt32LE(40),4);
  const peak=await read(await run("Peak normalize WAV","0",audio));
  assert.equal(peak.readInt16LE(44),-32767);
  const picture=Buffer.from("89504e470d0a1a0a0000000d494844520000000400000002","hex");
  const png=new File([picture],"test.png");
  picture.writeUInt32BE(99999,16);
  await assert.rejects(run("Image to PDF","",new Blob([picture])),/megapixels/);
  await assert.rejects(run("Image to PDF","",file));
  assert.equal(opens,0);
  assert.equal(await (await run("Resize image","800 300",png)).blob.text(),"600x300");
  assert.equal(await (await run("Crop image","1 0 3 1",png)).blob.text(),"3x1");
  await assert.rejects(run("Crop image","1 0 4 1",png));
  assert.equal(await (await run("Rotate or flip","90",png)).blob.text(),"2x4");
  assert.equal((await run("Compress image","75 jpeg",png)).blob.type,"image/jpeg");
  assert.equal((await run("Remove photo metadata","",png)).blob.type,"image/png");
  assert.equal(await run("Image palette","",png),"#ff0000");
  const pdf=await (await run("Image to PDF","Letter",png)).blob.text();
  assert.match(pdf,/\/MediaBox \[0 0 792 612\]/);
  const offset=Number(pdf.match(/startxref\n(\d+)/)[1]);
  assert.equal(pdf.slice(offset,offset+4),"xref");
  const offsets=[...pdf.matchAll(/(\d{10}) 00000 n /g)];
  assert.equal(offsets.length,5);
  offsets.forEach(([_,pos],i)=>assert.equal(pdf.slice(+pos,+pos+7),(i+1)+" 0 obj"));
  assert.equal(await (await run("Gradient wallpaper","#123 #def 200 100")).blob.text(),"200x100");
  assert.equal((await run("Black out an area","0 0 2 1",png)).blob.type,"image/png");
  await assert.rejects(run("Black out an area","0 0 3 3",png));
  const sheet=await (await run("Photo print sheet","2 3",png)).blob.text();
  assert.equal(sheet.split("/I Do").length,7);
  await assert.rejects(run("Photo print sheet","0 1000",png));
  assert.equal(opens,closes);
  console.log("PASS",tools.size,"offline worker tools, limits, errors and resource cleanup");
})().catch(e=>{console.error(e);process.exitCode=1;});
