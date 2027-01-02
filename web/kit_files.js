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

  // TIFF offsets are relative to this EXIF block only. Follow one GPS pointer
  // from IFD0, never the entry values, thumbnail links or nested directories.
  function gpsIndicator(tiff) {
    const invalid="Invalid EXIF directory in this JPEG.";
    const order=ascii(tiff,0,2), little=order==="II", v=view(tiff);
    const word=i=>v.getUint16(i,little), long=i=>v.getUint32(i,little);
    check(tiff.length>=8 && (little || order==="MM") && word(2)===42,invalid);
    function directoryEnd(offset) {
      check(offset>=8 && offset+2<=tiff.length,invalid);
      const end=offset+2+12*word(offset)+4;
      check(end<=tiff.length,invalid);
      return end;
    }
    const first=long(4), end=directoryEnd(first);
    let found=false;
    for(let i=first+2;i<end-4;i+=12) {
      if(word(i)!==0x8825) continue;
      check(!found && word(i+2)===4 && long(i+4)===1,invalid);
      const gps=long(i+8), gpsEnd=directoryEnd(gps);
      check((gps>=end || gpsEnd<=first) && word(gps)>0,invalid);
      found=true;
    }
    return found;
  }
  register("Security","JPEG photo metadata review",async(_,file)=>{
    limit(file);
    const a=new Uint8Array(await file.arrayBuffer()), v=view(a);
    const invalid="Choose a complete baseline or progressive JPEG with valid segment lengths.";
    check(a[0]===0xff && a[1]===0xd8,invalid);
    const found=new Set();
    const labels=["EXIF","EXIF GPS directory","XMP","JPEG comments","Photoshop resources","Other application segments"];
    let i=2, segments=0, components=0, scanned=false;
    while(i<a.length) {
      check(++segments<=4096,"Too many JPEG segments to review.");
      check(a[i]===0xff,invalid);
      while(a[i]===0xff) i++;
      const marker=a[i++];
      if(marker===0xd9) {
        check(scanned && i===a.length,invalid);
        return labels.map(label=>label+" · "+(found.has(label)?"detected":"not detected")).join("\n")+
          "\n\nOnly selected markers were checked. Other private information may remain. The file is unchanged.";
      }
      check(i+2<=a.length,invalid);
      const length=v.getUint16(i), end=i+length;
      check(length>=2 && end<=a.length,invalid);
      const block=a.subarray(i+2,end);
      i=end;
      if(marker>=0xe0 && marker<=0xef) {
        const starts=s=>ascii(block,0,s.length)===s;
        if(marker===0xe1 && starts("Exif")) {
          check(starts("Exif\0\0"),invalid);
          found.add("EXIF");
          if(gpsIndicator(block.subarray(6))) found.add("EXIF GPS directory");
        } else if(marker===0xe1 && (starts("http://ns.adobe.com/xap/1.0/\0") || starts("http://ns.adobe.com/xmp/extension/\0"))) {
          found.add("XMP");
        } else if(marker===0xed && starts("Photoshop 3.0\0")) found.add("Photoshop resources");
        else found.add("Other application segments");
      } else if(marker===0xfe) found.add("JPEG comments");
      else if([0xc0,0xc1,0xc2].includes(marker)) {
        check(!components && block[5] && length===8+3*block[5] &&
          (block[1] || block[2]) && (block[3] || block[4]),invalid);
        components=block[5];
      } else if(marker===0xda) {
        check(block[0]>0 && block[0]<=components && length===6+2*block[0],invalid);
        scanned=true;
        // Skip encoded pixels, treating stuffed FF bytes and restart markers
        // as scan data. Progressive JPEGs can carry metadata between scans.
        const start=i;
        for(;;) {
          const next=a.indexOf(0xff,i);
          check(next>=0,invalid);
          i=next+1;
          while(a[i]===0xff) i++;
          if(a[i]!==0 && !(a[i]>=0xd0 && a[i]<=0xd7)) {
            check(next>start,invalid);
            i=next;
            break;
          }
          i++;
        }
      } else check((marker===0xdb && length>=67) || (marker===0xc4 && length>=20) ||
        (marker===0xdd && length===4),invalid);
    }
    throw Error(invalid);
  },"Check EXIF, GPS, XMP and comments locally without showing their values. JPEG up to 24 MiB. This cannot rule out private information.",".jpg,.jpeg");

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
  register("Design","Code 128 barcode", async input => {
    // Code set B uses symbol 0 for space. Keep intentional leading/trailing spaces.
    check(input.length >= 1 && input.length <= 64 && !/[^\x20-\x7e]/.test(input),
      "Enter 1 to 64 printable ASCII characters on one line. Spaces count.");
    // ISO/IEC 15417 module masks, high bit first. Values 95–102 can occur
    // in the check digit even though the data here is printable ASCII only.
    const symbols = [
      0x6cc,0x66c,0x666,0x498,0x48c,0x44c,0x4c8,0x4c4,0x464,0x648,
      0x644,0x624,0x59c,0x4dc,0x4ce,0x5cc,0x4ec,0x4e6,0x672,0x65c,
      0x64e,0x6e4,0x674,0x76e,0x74c,0x72c,0x726,0x764,0x734,0x732,
      0x6d8,0x6c6,0x636,0x518,0x458,0x446,0x588,0x468,0x462,0x688,
      0x628,0x622,0x5b8,0x58e,0x46e,0x5d8,0x5c6,0x476,0x776,0x68e,
      0x62e,0x6e8,0x6e2,0x6ee,0x758,0x746,0x716,0x768,0x762,0x71a,
      0x77a,0x642,0x78a,0x530,0x50c,0x4b0,0x486,0x42c,0x426,0x590,
      0x584,0x4d0,0x4c2,0x434,0x432,0x612,0x650,0x7ba,0x614,0x47a,
      0x53c,0x4bc,0x49e,0x5e4,0x4f4,0x4f2,0x7a4,0x794,0x792,0x6de,
      0x6f6,0x7b6,0x578,0x51e,0x45e,0x5e8,0x5e2,0x7a8,0x7a2,0x5de,
      0x5ee,0x75e,0x7ae
    ];
    const data = Array.from(input, c => c.charCodeAt(0)-32);
    const checkValue = data.reduce((sum,n,i) => sum + n*(i+1),104) % 103;
    const unit = 4, margin = 10*unit;
    const bars = ((data.length+2)*11 + 13)*unit;
    const width = bars+2*margin, height = Math.max(192, Math.ceil(bars*.15));
    const canvas = new OffscreenCanvas(width, height+32);
    try {
      const c = canvas.getContext("2d");
      check(c,"The barcode canvas is unavailable.");
      c.fillStyle = "#fff";
      c.fillRect(0,0,width,canvas.height);
      c.fillStyle = "#000";
      let x = margin;
      function draw(mask, bits = 11) {
        for (let bit = bits-1; bit >= 0; bit--, x += unit)
          if (mask & (1 << bit)) c.fillRect(x,16,unit,height);
      }
      draw(0x690); // Start B
      for (const n of data) draw(symbols[n]);
      draw(symbols[checkValue]);
      draw(0x18eb,13); // Stop and final two-module bar
      return {blob:await canvas.convertToBlob({type:"image/png"}),name:"barcode.png"};
    } finally { canvas.width=canvas.height=1; }
  },"Make a Code 128-B PNG from 1 to 64 printable ASCII characters, e.g. BOX-1042. Spaces count. Keep the white margins when printing.");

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

  // Text-only subtitles. Fail the whole job on unsupported features so no
  // cue disappears and moving earlier never silently trims the first line.
  const srtTime=/^(\d{2}):([0-5]\d):([0-5]\d),(\d{3})$/;
  const vttTime=/^(?:(\d{2}):)?([0-5]\d):([0-5]\d)\.(\d{3})$/;
  function cueTime(token,vtt,n) {
    const fields=(vtt?vttTime:srtTime).exec(token);
    check(fields,"Check the timestamp in cue "+n+". Use "+(vtt?"HH:MM:SS.mmm.":"HH:MM:SS,mmm."));
    return Number(fields[1]||0)*3600000 + Number(fields[2])*60000 + Number(fields[3])*1000 + Number(fields[4]);
  }
  function cueStamp(ms,vtt) {
    const pad=n=>String(Math.floor(n)).padStart(2,"0");
    return pad(ms/3600000)+":"+pad(ms/60000%60)+":"+pad(ms/1000%60)+(vtt?".":",")+String(ms%1000).padStart(3,"0");
  }
  async function subtitles(input,file,shift,toVtt) {
    limit(file,2);
    const offset=input.trim();
    if (shift) {
      check(/^[+-]?\d{1,8}$/.test(offset) && Math.abs(Number(offset))<=86400000,
        "Enter a whole number of milliseconds within one day, e.g. +500 or -250.");
    } else check(!offset,"Leave the input empty to convert. Use Shift subtitle timing to adjust times.");
    const delta=Number(offset);
    let text;
    try {text=new TextDecoder("utf-8",{fatal:true}).decode(await file.arrayBuffer());}
    catch {throw Error("Choose a readable UTF-8 subtitle file.");}
    check(!/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(text),"Use plain UTF-8 captions without control codes.");
    const rows=text.replace(/\r\n?/g,"\n").split("\n",100001);
    check(rows.length<=100000,"Choose a subtitle file with at most 100,000 lines.");
    const vtt=/^WEBVTT[ \t]*$/.test(rows[0]);
    if (shift) toVtt=vtt;
    else check(toVtt!==vtt,toVtt?"Choose an SRT file.":"Choose WebVTT with a plain WEBVTT header.");
    let i=0;
    const blank=line=>/^[ \t]*$/.test(line);
    if (vtt) {
      check(rows.length>1 && blank(rows[1]),"Add a blank line after WEBVTT. Header metadata is unsupported.");
      i=2;
    }
    const output=toVtt?["WEBVTT\n\n"]:[];
    let n=0, previous=-1, lines=toVtt?3:1;
    while(i<rows.length) {
      if (blank(rows[i])) {i++; continue;}
      check(++n<=20000,"Choose a file with at most 20,000 cues.");
      let id="";
      if (/^\d{1,9}$/.test(rows[i])) id=rows[i++];
      const times=(rows[i++]||"").trim().split(/[ \t]+/,4);
      check(times.length===3 && times[1]==="-->","Check cue "+n+". Use plain timestamps without settings or named cues.");
      const start=cueTime(times[0],vtt,n)+delta, end=cueTime(times[2],vtt,n)+delta;
      check(start>=0 && end<360000000,"Cue "+n+" falls outside 00:00:00 to 99:59:59.999. Reduce the shift.");
      check(end>start && start>=previous,"Check cue "+n+". Starts must be in order and ends must follow starts.");
      previous=start;
      const first=i;
      while(i<rows.length && !blank(rows[i])) i++;
      check(i>first,"Add text to cue "+n+".");
      let body=rows.slice(first,i).join("\n");
      check(!/[<>]|\{\\/.test(body),"Use plain captions without tags, arrows or style codes. Check cue "+n+".");
      if (vtt) {
        check(!/&(?!amp;)/.test(body),"Only &amp; escapes are supported. Check cue "+n+".");
        body=body.replaceAll("&amp;","&");
      }
      if (toVtt) body=body.replaceAll("&","&amp;");
      const label=shift?id:toVtt?"":String(n);
      lines+=i-first+2+(label?1:0);
      check(lines<=100000,"The output exceeds 100,000 lines. Split the captions first.");
      output.push((label?label+"\n":"")+cueStamp(start,toVtt)+" --> "+cueStamp(end,toVtt)+"\n"+body+"\n\n");
    }
    check(n,"Choose a file with at least one caption.");
    const blob=new Blob([output.join("")],{type:toVtt?"text/vtt;charset=utf-8":"application/x-subrip"});
    check(blob.size<=2*1024*1024,"The output exceeds 2 MiB. Split the captions first.");
    return {blob,
      name:(shift?"shifted":"captions")+(toVtt?".vtt":".srt")};
  }
  const captionLimit=" Plain UTF-8 captions only, up to 2 MiB. No styling or named cues.";
  register("Media","SRT to WebVTT",(input,file)=>subtitles(input,file,false,true),
    "Choose an SRT file. Cue numbers are omitted."+captionLimit,".srt");
  register("Media","WebVTT to SRT",(input,file)=>subtitles(input,file,false,false),
    "Choose a VTT file. Cues are numbered from 1."+captionLimit,".vtt");
  register("Media","Shift subtitle timing",(input,file)=>subtitles(input,file,true),
    "Enter milliseconds, e.g. +500 for later or -250 for earlier. Keeps SRT or VTT format."+captionLimit,".srt,.vtt");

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
  wav("WAV waveform","See peak levels over time for each channel. Optional width from 8 to 64 columns, default 32.",(input,data,ch,hz)=>{
    const [width]=ints(input||"32",1);
    check(width>=8 && width<=64,"Choose 8 to 64 columns.");
    const frames=data.length/ch, columns=Math.min(width,frames);
    const lines=[frames+" frames · "+hz+" Hz · "+(frames/hz).toFixed(6)+" s",
      "Time runs left to right. Each bar shows the loudest sample in that interval.",
      "· silence   ▁ below −42 dBFS   █ above −6 dBFS"];
    for(let c=0;c<ch;c++){
      let trace="", peak=0, at=0, frame=0;
      // Partition whole frames, including any remainder. Never mix the two channels.
      for(let col=1;col<=columns;col++){
        const end=Math.floor(col*frames/columns);
        let level=0;
        for(;frame<end;frame++){
          const sample=Math.abs(data[frame*ch+c]);
          if(sample>peak){peak=sample;at=frame;}
          level=Math.max(level,sample);
        }
        const db=20*Math.log10(level/32768);
        trace+=level ? "▁▂▃▄▅▆▇█"[Math.max(0,7+Math.ceil(db/6))] : "·";
      }
      const label=ch===1?"Mono":c===0?"Left":"Right";
      const reading=peak ? "peak "+Number((20*Math.log10(peak/32768)).toFixed(2))+" dBFS at "+(at/hz).toFixed(6)+" s" : "silent";
      lines.push("",label+" · "+reading,trace);
    }
    return lines.join("\n");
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
