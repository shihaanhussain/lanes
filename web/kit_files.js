// Offline utilities for the on-demand worker. No file leaves this worker except as an explicit result.
(() => {
  "use strict";
  const pictures = ".png,.jpg,.jpeg,.webp", anyFile = "*/*";
  function check(condition, message) {
    if (!condition) throw Error(message);
  }
  function limit(file, mib = 24) {
    check(file && typeof file.slice === "function", "Choose a file first.");
    check(file.size <= mib * 1048576, "Choose a file of at most " + mib + " MiB.");
  }
  function ints(value, min, max = min) {
    const a = value.trim().split(/[\s,]+/);
    check(a.length >= min && a.length <= max && a.every(x => /^\d{1,6}$/.test(x)), "Check the number of values. Use whole numbers separated by spaces.");
    return a.map(Number);
  }
  const hex = bytes => Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
  const ascii = (bytes, i, n) => String.fromCharCode(...bytes.subarray(i, i + n));
  const view = a => new DataView(a.buffer, a.byteOffset, a.byteLength);

  // Read dimensions before invoking the bitmap decoder, including for compressed images.
  function dimensions(a) {
    const v = view(a);
    if (a.length >= 24 && hex(a.subarray(0, 8)) === "89504e470d0a1a0a" && ascii(a, 12, 4) === "IHDR")
      return [v.getUint32(16), v.getUint32(20)];
    if (a.length >= 30 && ascii(a, 0, 4) === "RIFF" && ascii(a, 8, 4) === "WEBP") {
      switch (ascii(a, 12, 4)) {
        case "VP8 ": return [v.getUint16(26, true) & 16383, v.getUint16(28, true) & 16383];
        case "VP8L": {
          const n = v.getUint32(21, true);
          return [(n & 16383) + 1, ((n >>> 14) & 16383) + 1];
        }
        case "VP8X": return [(v.getUint32(24, true) & 0xffffff) + 1, (v.getUint32(26, true) >>> 8) + 1];
      }
    }
    if (a[0] === 255 && a[1] === 216) {
      for (let i = 2; i + 9 <= a.length && a[i] === 255;) {
        const marker = a[i + 1];
        if (marker === 255) { i++; continue; }
        if ([192, 193, 194].includes(marker)) return [v.getUint16(i + 7), v.getUint16(i + 5)];
        if (marker === 218 || marker === 217) break;
        const n = v.getUint16(i + 2);
        if (n < 2) break;
        i += n + 2;
      }
    }
    throw Error("Choose a valid PNG, JPEG or WebP image with dimensions in the first MiB.");
  }
  function bounds(w, h) {
    check(w > 0 && h > 0 && w <= 8192 && h <= 8192 && w * h <= 16000000,
      "Use dimensions up to 8192 per side and 16 megapixels in total.");
  }
  function picture(category, label, hint, handler) {
    register(category, label, async (input, file) => {
      limit(file);
      bounds(...dimensions(new Uint8Array(await file.slice(0, 1048576).arrayBuffer())));
      const image = await createImageBitmap(file);
      let canvas;
      try {
        const {width:w, height:h} = image;
        bounds(w,h);
        function surface(width = w, height = h, white = false) {
          bounds(width, height);
          canvas = new OffscreenCanvas(width, height);
          const c = canvas.getContext("2d");
          check(c, "The image canvas is unavailable.");
          c.imageSmoothingQuality = "high";
          if (white) { c.fillStyle = "white"; c.fillRect(0, 0, width, height); }
          return c;
        }
        function encode(type = "png", quality) {
          return canvas.convertToBlob({type:"image/" + type, quality}).then(blob => {
            check(blob.type === "image/" + type, "This format is unavailable.");
            return {blob, name:"result." + (type === "jpeg" ? "jpg" : type)};
          });
        }
        return await handler({input:input.trim(), image, w, h, surface, encode});
      } finally {
        image.close();
        if (canvas) canvas.width = canvas.height = 1;
      }
    }, hint + " PNG, JPEG or WebP. First frame only, up to 16 MP and 24 MiB.", pictures);
  }
  // Shared by kit_photo.js to enforce one decoder and allocation policy.
  globalThis.kitPicture = picture;
  picture("Images", "Resize image", "Width or maximum width and height, e.g. 1200 800. Keeps proportions.", ({input,w,h,image,surface,encode}) => {
    const [x,y] = ints(input,1,2);
    const scale = Math.min(x/w, y === undefined ? Infinity : y/h);
    check(scale > 0, "Use positive dimensions.");
    const a = Math.max(1,Math.round(scale*w)), b = Math.max(1,Math.round(scale*h));
    surface(a,b).drawImage(image,0,0,a,b);
    return encode();
  });
  picture("Images", "Crop image", "Left, top, width, height in pixels, e.g. 0 0 640 480.", ({input,w,h,image,surface,encode}) => {
    const [x,y,a,b] = ints(input,4);
    check(x+a <= w && y+b <= h, "The crop must fit inside the image.");
    surface(a,b).drawImage(image,x,y,a,b,0,0,a,b);
    return encode();
  });
  picture("Images", "Rotate or flip", "Enter 90, 180, 270 clockwise, horizontal or vertical.", ({input,w,h,image,surface,encode}) => {
    const v = input.toLowerCase();
    check(["90","180","270","horizontal","vertical"].includes(v), "Choose a listed rotation or flip.");
    const [a,b] = v === "90" || v === "270" ? [h,w] : [w,h];
    const c = surface(a,b);
    c.translate(a/2,b/2);
    if (v === "horizontal") c.scale(-1,1);
    else if (v === "vertical") c.scale(1,-1);
    else c.rotate(Number(v)*Math.PI/180);
    c.drawImage(image,-w/2,-h/2);
    return encode();
  });
  picture("Images", "Compress image", "Quality from 1 to 100 and format, e.g. 80 webp or 85 jpeg. JPEG uses a white background.", ({input,w,h,image,surface,encode}) => {
    const match = /^(\d{1,3})(?:\s+(jpeg|jpg|webp))?$/i.exec(input || "80 webp");
    check(match && +match[1] >= 1 && +match[1] <= 100, "Use a quality from 1 to 100 followed by webp or jpeg.");
    const jpeg = /^j/i.test(match[2] || "");
    surface(w,h,jpeg).drawImage(image,0,0);
    return encode(jpeg ? "jpeg" : "webp", +match[1]/100);
  });
  picture("Images", "Remove photo metadata", "Rebuild pixels as a new PNG without original metadata.", ({image,surface,encode}) => {
    surface().drawImage(image,0,0);
    return encode();
  });
  picture("Design", "Image palette", "Enter 1 to 12 swatches, or leave blank for 6.", ({input,image,w,h,surface}) => {
    const [count] = ints(input || "6",1);
    check(count >= 1 && count <= 12, "Choose 1 to 12 colors.");
    const a = Math.min(w,128), b = Math.min(h,128), c = surface(a,b);
    c.drawImage(image,0,0,a,b);
    const data = c.getImageData(0,0,a,b).data, bins = new Map();
    for (let i=0; i<data.length; i+=4) {
      if (data[i+3] < 128) continue;
      const key = (data[i]>>5)*64 + (data[i+1]>>5)*8 + (data[i+2]>>5);
      const bin = bins.get(key) || [0,0,0,0];
      for (let j=0;j<3;j++) bin[j] += data[i+j];
      bin[3]++;
      bins.set(key,bin);
    }
    check(bins.size, "No sufficiently opaque pixels.");
    return [...bins.values()].sort((a,b)=>b[3]-a[3]).slice(0,count).map(row => "#" + hex(row.slice(0,3).map(v=>Math.round(v/row[3])))).join("\n");
  });

  function rgb(s) {
    check(/^#?(?:[\da-f]{3}|[\da-f]{6})$/i.test(s), "Enter a 3 or 6 digit hex color.");
    const h=s.replace("#","");
    return (h.length === 3 ? h.replace(/./g,"$&$&") : h).match(/../g).map(v=>parseInt(v,16));
  }
  register("Design","Color contrast",input => {
    const pair = input.trim().split(/\s+/);
    check(pair.length === 2, "Enter two hex colors.");
    const [a,b] = pair.map(t=>rgb(t).reduce((sum,v,i)=>{
      const x = v/255;
      return sum+[.2126,.7152,.0722][i]*(x<=.04045 ? x/12.92 : ((x+.055)/1.055)**2.4);
    },.05));
    const r = Math.max(a/b,b/a);
    return r.toFixed(3) + ":1\nNormal text AA " + (r>=4.5?"passes":"fails") +
      "\nLarge text AA " + (r>=3?"passes":"fails") + "\nNormal text AAA " + (r>=7?"passes":"fails");
  },"Two solid hex colors, e.g. #202038 #fff.");
  register("Design","Color scale",input => {
    const parts=input.trim().split(/\s+/);
    check(parts.length===3, "Enter two colors and a step count.");
    const a=rgb(parts[0]), b=rgb(parts[1]), [n]=ints(parts[2],1);
    check(n>=2 && n<=64,"Choose 2 to 64 steps.");
    return Array.from({length:n},(_,i)=>"#"+hex(a.map((x,j)=>Math.round(x+(b[j]-x)*i/(n-1))))).join("\n");
  },"Start and end hex colors plus number of steps, e.g. #fff #235fff 8.");

  picture("Images", "Black out an area", "Enter left top width height per line. Check the exported PNG before sharing.", ({input,w,h,image,surface,encode}) => {
    const rows=input.split(/\r?\n/);
    check(rows.length<=100,"Enter at most 100 rectangles.");
    const c=surface();
    c.drawImage(image,0,0);
    c.fillStyle="#000";
    for (const row of rows) {
      const [x,y,a,b]=ints(row,4);
      check(a && b && x+a<=w && y+b<=h,"Each rectangle must fit inside the image.");
      c.fillRect(x,y,a,b);
    }
    return encode();
  });
  register("Design","Gradient wallpaper", async input=>{
    const parts=input.trim().split(/\s+/);
    check(parts.length===4,"Enter two hex colors followed by width and height.");
    const [w,h]=ints(parts.slice(2).join(" "),2);
    bounds(w,h);
    const colors=parts.slice(0,2).map(s=>"#"+hex(rgb(s)));
    const canvas=new OffscreenCanvas(w,h);
    try {
      const c=canvas.getContext("2d");
      const gradient=c.createLinearGradient(0,0,w,h);
      colors.forEach((color,i)=>gradient.addColorStop(i,color));
      c.fillStyle=gradient;
      c.fillRect(0,0,w,h);
      return {blob:await canvas.convertToBlob(),name:"gradient.png"};
    } finally { canvas.width=canvas.height=1; }
  },"Diagonal PNG gradient. Two hex colors and size, e.g. #131943 #93bffd 1920 1080.");

  // One-page PDF. Only numeric layout values and the freshly encoded JPEG enter the document.
  picture("PDF", "Image to PDF", "Enter A4 or Letter. Automatically selects orientation.", options => photoPage(options,false));
  picture("PDF", "Photo print sheet", "Repeat one image on portrait A4. Enter columns and rows, e.g. 2 3.", options => photoPage(options,true));
  async function photoPage({input,image,w,h,surface,encode}, sheet) {
    let pw=595,ph=842,cols=1,rows=1;
    if(sheet) {
      [cols,rows]=ints(input || "2 3",2);
      check(cols>0 && cols<=10 && rows>0 && rows<=10, "Use 1 to 10 columns and rows.");
    } else {
      check(/^(a4|letter)?$/i.test(input),"Choose A4 or Letter.");
      if (/^letter$/i.test(input)) [pw,ph]=[612,792];
      if (w>h) [pw,ph]=[ph,pw];
    }
    surface(w,h,true).drawImage(image,0,0);
    const {blob} = await encode("jpeg",.94);
    const parts=[], offsets=[];
    let bytes=0;
    function add(part) { parts.push(part); bytes+=typeof part==="string" ? part.length : part.size; }
    function obj(...data) {
      offsets.push(bytes);
      add(offsets.length+" 0 obj\n");
      data.forEach(add);
      add("\nendobj\n");
    }
    const cellWidth=(pw-36)/cols, cellHeight=(ph-36)/rows;
    const gap=sheet ? 6 : 0;
    const scale=Math.min((cellWidth-gap)/w,(cellHeight-gap)/h);
    let draw="";
    for(let y=0;y<rows;y++) for(let x=0;x<cols;x++) {
      const left=18+(x+.5)*cellWidth-scale*w/2;
      const bottom=18+(y+.5)*cellHeight-scale*h/2;
      draw+="q\n"+[scale*w,0,0,scale*h,left,bottom].map(x=>x.toFixed(4)).join(" ")+" cm\n/I Do\nQ\n";
    }
    add("%PDF-1.4\n");
    obj("<< /Type /Catalog /Pages 2 0 R >>");
    obj("<< /Type /Pages /Count 1 /Kids [3 0 R] >>");
    obj("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 "+pw+" "+ph+"] /Resources << /XObject << /I 4 0 R >> >> /Contents 5 0 R >>");
    obj("<< /Type /XObject /Subtype /Image /Width "+w+" /Height "+h+" /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length "+blob.size+" >>\nstream\n",blob,"\nendstream");
    obj("<< /Length "+draw.length+" >>\nstream\n"+draw+"endstream");
    const xref=bytes;
    add("xref\n0 6\n0000000000 65535 f \n");
    offsets.forEach(n=>add(String(n).padStart(10,"0")+" 00000 n \n"));
    add("trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n"+xref+"\n%%EOF\n");
    return {blob:new Blob(parts,{type:"application/pdf"}),name:sheet?"sheet.pdf":"photo.pdf"};
  }

  function wav(label, hint, effect) {
    register("Media",label, async (input,file)=>{
      limit(file);
      const a=new Uint8Array(await file.arrayBuffer()), v=view(a);
      const supported="Choose a mono or stereo 16-bit PCM WAV up to 24 MiB.";
      check(ascii(a,0,4)==="RIFF" && ascii(a,8,4)==="WAVE",supported);
      const length=v.getUint32(4,true)+8;
      check(length<=a.length,"Incomplete WAV file.");
      let hz, channels, samples;
      for (let pos=12;pos+8<=length;) {
        const key=ascii(a,pos,4), n=v.getUint32(pos+4,true);
        pos+=8;
        check(pos+n<=length,"Invalid WAV chunk.");
        if (key==="fmt ") {
          check(!hz && n>=16 && v.getUint16(pos,true)===1 && v.getUint16(pos+14,true)===16,supported);
          channels=v.getUint16(pos+2,true);
          hz=v.getUint32(pos+4,true);
          check([1,2].includes(channels) && v.getUint16(pos+12,true)===channels*2 && hz>0 && hz<=384000,supported);
        }
        if (key==="data") {
          check(!samples && n>0 && n%(channels*2)===0,supported);
          samples=new Int16Array(a.buffer,pos,n/2);
        }
        pos+=n+(n%2);
      }
      check(samples,supported);
      const result=effect(input.trim(),samples,channels,hz);
      if(typeof result==="string") return result;
      const [data,ch]=result, b=new Uint8Array(44), header=view(b);
      const word=(i,s)=>b.set(new TextEncoder().encode(s),i);
      word(0,"RIFF"); word(8,"WAVEfmt "); word(36,"data");
      for(const [i,n] of [[4,data.byteLength+36],[16,16],[24,hz],[28,hz*ch*2],[40,data.byteLength]]) header.setUint32(i,n,true);
      for(const [i,n] of [[20,1],[22,ch],[32,ch*2],[34,16]]) header.setUint16(i,n,true);
      return {blob:new Blob([b,data],{type:"audio/wav"}), name:"result.wav"};
    },hint+" Mono or stereo PCM 16-bit WAV, up to 24 MiB.",".wav");
  }
  wav("Trim WAV","Start and end times in seconds, e.g. 0.5 10.",(s,data,ch,hz)=>{
    const nums=s.split(/[\s,]+/);
    check(nums.length===2 && nums.every(x=>/^\d+(\.\d+)?$/.test(x)), "Enter two times in seconds.");
    const [start,end]=nums.map(x=>Math.round(+x*hz)*ch);
    check(start<end && end<=data.length,"Choose a nonempty range inside the audio.");
    return [data.subarray(start,end),ch];
  });
  wav("Stereo to mono","Mix left and right equally.",(_,data,ch)=>{
    check(ch===2,"Choose a stereo file.");
    for(let i=0;i<data.length;i+=2) data[i/2]=Math.round((data[i]+data[i+1])/2);
    return [data.subarray(0,data.length/2),1];
  });
  wav("Peak normalize WAV","Peak in dBFS between -60 and 0, e.g. -3.",(s,data,ch)=>{
    const db=Number(s||"-3");
    check(db>=-60 && db<=0,"Choose a peak between -60 and 0 dBFS.");
    let max=0;
    for(let i=0;i<data.length;i++) max=Math.max(max,Math.abs(data[i]));
    check(max,"The file is silent.");
    const scale=32767*10**(db/20)/max;
    for(let i=0;i<data.length;i++) data[i]=Math.round(data[i]*scale);
    return [data,ch];
  });
  wav("WAV volume","Enter a gain from -60 to 12 dB. Lower the gain if the result would clip.",(s,data,ch)=>{
    const gain=Number(s);
    check(s && Number.isFinite(gain) && gain>=-60 && gain<=12,"Use -60 to 12 dB.");
    const multiplier=10**(gain/20);
    for(let i=0;i<data.length;i++){
      const sample=Math.round(data[i]*multiplier);
      check(sample>=-32768 && sample<=32767,"The gain would clip. Use a smaller value.");
      data[i]=sample;
    }
    return [data,ch];
  });
  wav("Fade WAV in and out","Enter fade-in and fade-out seconds, e.g. 1 2. Use zero to skip a fade.",(s,data,ch,hz)=>{
    const durations=s.split(/[\s,]+/);
    check(durations.length===2 && durations.every(t=>/^\d+(\.\d+)?$/.test(t)),"Enter two non-negative durations.");
    const [a,b]=durations.map(t=>Math.round(Number(t)*hz)), frames=data.length/ch;
    check(a+b>0 && a+b<=frames,"Choose fades that fit in the recording.");
    for(let i=0;i<a+b;i++){
      const at=i<a?i:frames-1-(i-a);
      const gain=i<a?i/a:(i-a)/b;
      for(let c=0;c<ch;c++)data[at*ch+c]=Math.round(data[at*ch+c]*gain);
    }
    return [data,ch];
  });
  wav("WAV details","Check duration, sample rate, channels and peak.",(_,data,ch,hz)=>{
    let max=0;
    for(let i=0;i<data.length;i++) max=Math.max(max,Math.abs(data[i]));
    return (data.length/ch/hz).toFixed(3)+" seconds\n"+hz+" Hz\n"+(ch===1?"Mono":"Stereo")+"\nPeak "+(max?(20*Math.log10(max/32768)).toFixed(2)+" dBFS":"silent");
  });
  register("Files","SHA-256 checksum",async(input,file)=>{
    limit(file,64);
    const expected=input.trim().toLowerCase();
    check(!expected || /^[a-f0-9]{64}$/.test(expected),"Enter a SHA-256 digest with 64 hex digits.");
    const actual=hex(new Uint8Array(await crypto.subtle.digest("SHA-256",await file.arrayBuffer())));
    return (expected?(expected===actual?"Match\n":"Mismatch\n"):"")+actual;
  },"Optional expected SHA-256 checksum. Files up to 64 MiB.",anyFile);
  register("Files","Hex preview",async(input,file)=>{
    limit(file,Number.MAX_SAFE_INTEGER);
    const [start,size=256]=input.trim()?ints(input,1,2):[0,256];
    check(start<file.size && size>=1 && size<=4096,"Choose a starting byte inside the file and a length of 1 to 4096.");
    const bytes=new Uint8Array(await file.slice(start,start+size).arrayBuffer()), lines=[];
    for(let i=0;i<bytes.length;i+=16) {
      const row=bytes.subarray(i,i+16);
      lines.push((i+start).toString(16).padStart(8,"0")+"  "+hex(row).match(/../g).join(" ").padEnd(47)+"  "+ascii(row,0,16).replace(/[^\x20-\x7e]/g,"."));
    }
    return lines.join("\n");
  },"Optional decimal byte offset and length, e.g. 0 256. Max offset 999999.",anyFile);
  for (const unpack of [false,true]) {
    register("Files", unpack?"Unpack GZIP":"Compress to GZIP",async(_,file)=>{
      limit(file);
      const codec=unpack?new DecompressionStream("gzip"):new CompressionStream("gzip");
      const reader=file.stream().pipeThrough(codec).getReader();
      const chunks=[];
      let size=0;
      try {
        for (;;) {
          const {done,value}=await reader.read();
          if (done) break;
          size+=value.byteLength;
          if (size>32*1048576) { await reader.cancel(); throw Error("Output exceeds 32 MiB."); }
          chunks.push(value);
        }
      } finally { reader.releaseLock(); }
      return {blob:new Blob(chunks,{type:unpack?"application/octet-stream":"application/gzip"}),name:unpack?"unpacked.bin":"compressed.gz"};
    },"A single file up to 24 MiB. Output limit 32 MiB."+(unpack?" Rename the .bin output to the original extension.":""),unpack?".gz,.gzip":anyFile);
  }
})();
