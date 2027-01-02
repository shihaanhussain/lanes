// node tests/kit_files.cjs
const assert=require("node:assert/strict"), vm=require("node:vm"), fs=require("node:fs"), path=require("node:path");
const tools=new Map();
let opens=0,closes=0;
const mock={
  register(category,name,run,hint,accept){
    assert(!tools.has(name));assert(hint);
    if(!accept) assert.equal(category,"Design");
    if(name==="JPEG photo metadata review") {
      assert.equal(category,"Security");
      assert.equal(accept,".jpg,.jpeg");
    }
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
async function checkJpegReview(){
  // A one-pixel grayscale JPEG with one-symbol DC and AC Huffman tables.
  const hex=s=>Buffer.from(s,"hex"), soi=hex("ffd8"), eoi=hex("ffd9");
  function segment(marker,...parts){
    const data=Buffer.concat(parts.map(p=>Buffer.from(p)));
    const header=Buffer.from([255,marker,0,0]);
    header.writeUInt16BE(data.length+2,2);
    return Buffer.concat([header,data]);
  }
  const tables=[
    segment(0xdb,[0],Buffer.alloc(64,1)),
    segment(0xc4,[0,1],Buffer.alloc(16),[16,1],Buffer.alloc(16))
  ];
  const frame=marker=>segment(marker,[8,0,1,0,1,1,1,17,0]);
  const scan=(start,end)=>segment(0xda,[1,1,0,start,end,0]);
  const image=[...tables,frame(0xc0),scan(0,63),hex("3f")];
  const jpeg=(...metadata)=>Buffer.concat([soi,...metadata,...image,eoi]);
  const review=bytes=>run("JPEG photo metadata review","",new File([bytes],"PRIVATE.jpg"));
  const plain=await review(jpeg());
  assert.equal(plain.match(/not detected/g).length,6);
  assert.match(plain,/private information may remain/);
  const exif=s=>segment(0xe1,"Exif\0\0",hex(s));
  const little="49492a0008000000010025880400010000001a00000000000000";
  const big="4d4d002a00000008000188250004000000010000001a00000000";
  for(const gps of [
    exif(little+"010001000200020000004e00000000000000"),
    exif(big+"000100010002000000024e00000000000000")
  ]) {
    const report=await review(jpeg(gps,segment(0xe1,"http://ns.adobe.com/xap/1.0/\0PRIVATE"),
      segment(0xed,"Photoshop 3.0\0PRIVATE"),segment(0xfe,"PRIVATE"),segment(0xe2,"PRIVATE")));
    assert.equal(report.match(/· detected/g).length,6);
    assert.doesNotMatch(report,/PRIVATE/);
  }
  const noGps=await review(jpeg(exif("49492a0008000000000000000000"),segment(0xfe,"Exif\0\0GPS")));
  assert.match(noGps,/EXIF · detected\nEXIF GPS directory · not detected/);
  // Escaped FF and restart codes in scan data must not hide later markers.
  const progressive=Buffer.concat([soi,...tables,frame(0xc2),scan(0,0),hex("7fff00e1ffd07f"),
    segment(0xe1,"http://ns.adobe.com/xmp/extension/\0PRIVATE"),scan(1,63),hex("7f"),eoi]);
  assert.match(await review(progressive),/XMP · detected/);
  const complete=jpeg();
  for(let n=0;n<complete.length;n++) await assert.rejects(review(complete.subarray(0,n)),/JPEG/);
  for(const bad of [hex("ffd8ffd9"),jpeg(hex("ffe1ffff")),jpeg(hex("fffe0001")),
    jpeg(frame(0xc0)),jpeg(exif("49492a00ffffffff")),jpeg(exif(little)),
    jpeg(exif(little.replace("1a000000","08000000"))),Buffer.concat([complete,hex("00")])])
    await assert.rejects(review(bad),/JPEG/);
  await assert.rejects(review(jpeg(...Array(4096).fill(segment(0xfe,"x")))),/Too many/);
  await assert.rejects(run("JPEG photo metadata review","",{size:24*1048576+1,slice(){}}),/24 MiB/);
  assert.equal(opens,0);
}
(async()=>{
  assert.equal(tools.size,28);
  await checkJpegReview();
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
  const waveform=(file,input="")=>run("WAV waveform",input,file);
  const stereo=Buffer.from(await audio.arrayBuffer());
  stereo.writeInt16LE(-32768,44);stereo.writeInt16LE(0,46);
  stereo.writeInt16LE(0,48);stereo.writeInt16LE(16384,50);
  const trace=await waveform(new Blob([stereo]));
  assert.match(trace,/Left · peak 0 dBFS at 0\.000000 s\n█·/);
  assert.match(trace,/Right · peak -6\.02 dBFS at 0\.000125 s\n·▇$/);
  const single=Buffer.alloc(44+2*65);
  stereo.copy(single,0,0,44);
  for(const [offset,value] of [[4,single.length-8],[28,16000],[40,130]]) single.writeUInt32LE(value,offset);
  single.writeUInt16LE(1,22);single.writeUInt16LE(2,32);
  assert.match(await waveform(new Blob([single])),/Mono · silent\n·{32}$/);
  single.writeInt16LE(-32768,single.length-2);
  assert.match(await waveform(new Blob([single]),"8"),/peak 0 dBFS at 0\.008000 s\n·{7}█$/);
  assert.match(await waveform(new Blob([single]),"64"),/·{63}█$/);
  for(const bad of ["7","65","1.5","12 13"]) await assert.rejects(waveform(audio,bad));
  await assert.rejects(waveform({size:24*1048576+1,slice(){}}),/24 MiB/);
  await assert.rejects(waveform(audio.slice(0,-1)),/Incomplete WAV/);
  stereo.writeUInt16LE(3,20);
  await assert.rejects(waveform(new Blob([stereo])),/16-bit PCM/);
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
