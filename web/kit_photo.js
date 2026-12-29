// Photo utilities. Load after kit_files.js in the same worker.
(() => {
  "use strict";
  const picture = globalThis.kitPicture;
  function check(yes, message) {
    if (!yes) throw Error(message);
  }
  function value(input, fallback, low, high) {
    if (!input) return fallback;
    const n = Number(input);
    check(/^-?\d{1,5}$/.test(input) && n >= low && n <= high, "Enter a whole number from "+low+" to "+high+".");
    return n;
  }
  function effect(name, hint, filter) {
    picture("Images",name,hint,({input,image,surface,encode})=>{
      const style = filter(input);
      const c = surface();
      check("filter" in c, "This browser does not support image filters.");
      c.filter = style;
      check(c.filter !== "none", "Could not apply the requested filter.");
      c.drawImage(image,0,0);
      return encode();
    });
  }
  effect("Grayscale photo", "Strength 1 to 100. Default 100.", s=>"grayscale("+value(s,100,1,100)+"%)");
  effect("Sepia photo", "Strength 1 to 100. Default 80.", s=>"sepia("+value(s,80,1,100)+"%)");
  effect("Invert colors", "Invert RGB, preserving opacity.", ()=>"invert(100%)");
  effect("Blur photo", "Blur radius in pixels, 1 to 40. Default 5. Edges soften to transparent.", s=>"blur("+value(s,5,1,40)+"px)");
  effect("Lighten or darken", "Brightness change in percent, from -100 to 200. Default 20.", s=>"brightness("+(100+value(s,20,-100,200))+"%)");
  effect("Adjust contrast", "Contrast change in percent, from -100 to 200. Default 15.", s=>"contrast("+(100+value(s,15,-100,200))+"%)");
  effect("Adjust saturation", "Color intensity in percent, 0 to 300. Original 100. Default 125.", s=>"saturate("+value(s,125,0,300)+"%)");
  effect("Rotate hue", "Shift colors by -180 to 180 degrees. Default 90.", s=>"hue-rotate("+value(s,90,-180,180)+"deg)");

  picture("Images","Sharpen photo","Strength 1 to 100. Default 30.",({input,image,w,h,surface,encode})=>{
    const strength = value(input,30,1,100)/100;
    const c = surface();
    c.drawImage(image,0,0);
    // Reuse two original scanlines. This avoids allocating a second full-size pixel array.
    const pixels = c.getImageData(0,0,w,h), a = pixels.data, stride = 4*w;
    let prev = a.slice(0,stride), row = new Uint8ClampedArray(stride);
    for (let y=0; y<h; y++) {
      const offset = y*stride;
      row.set(a.subarray(offset,offset+stride));
      for (let x=0; x<stride; x+=4) {
        const left = Math.max(0,x-4), right = Math.min(stride-4,x+4);
        const bottom = Math.min(h-1,y+1)*stride+x;
        if (!row[x+3]) continue;
        // Transparent neighbors carry no useful color signal.
        for (let k=0; k<3; k++) {
          const center = row[x+k];
          const delta = (prev[x+3] ? center-prev[x+k] : 0)
            + (row[left+3] ? center-row[left+k] : 0)
            + (row[right+3] ? center-row[right+k] : 0)
            + (a[bottom+3] ? center-a[bottom+k] : 0);
          a[offset+x+k] = center + strength*delta;
        }
      }
      [row,prev] = [prev,row];
    }
    c.putImageData(pixels,0,0);
    return encode();
  });

  picture("Images","Pixelate photo","Block size in pixels, 2 to 256. Default 12.",({input,image,w,h,surface,encode})=>{
    const block = value(input,12,2,256);
    const x = Math.ceil(w/block), y = Math.ceil(h/block);
    const c = surface(), small = new OffscreenCanvas(x,y);
    try {
      const s = small.getContext("2d");
      check(s,"The temporary canvas is unavailable.");
      s.imageSmoothingQuality = "high";
      s.drawImage(image,0,0,x,y);
      c.imageSmoothingEnabled = false;
      c.drawImage(small,0,0,w,h);
    } finally { small.width = small.height = 1; }
    return encode();
  });
  function color(s) {
    check(/^#[a-f0-9]{6}$/i.test(s), "Use a six-digit hex color starting with #.");
    return s;
  }
  picture("Images","Photo border","Width in pixels and hex color, e.g. 16 #ffffff. Adds space outside the image.",({input,image,w,h,surface,encode})=>{
    const [width,hex="#ffffff",extra] = input.split(/\s+/);
    check(!extra,"Enter width and color only.");
    const n = value(width,16,1,2048), paint = color(hex);
    const a = w+2*n, b = h+2*n;
    const c = surface(a,b);
    c.fillStyle = paint;
    c.fillRect(0,0,a,b);
    c.clearRect(n,n,w,h);
    c.drawImage(image,n,n);
    return encode();
  });
  picture("Images","Text watermark","One line of text up to 80 characters. Adds a subtle mark at bottom right.",({input,image,w,h,surface,encode})=>{
    check(input && input.length<=80 && !/[\u0000-\u001f\u007f]/.test(input),"Enter one line with 1 to 80 characters.");
    check(w>=80 && h>=40,"Choose an image at least 80 by 40 pixels.");
    const c = surface();
    c.drawImage(image,0,0);
    const font = Math.max(10,Math.round(Math.min(w,h)/24));
    const pad = Math.ceil(font*.55);
    c.font = "600 "+font+"px sans-serif";
    c.textAlign = "right";
    c.textBaseline = "bottom";
    c.fillStyle = "rgba(255,255,255,.82)";
    c.lineJoin = "round";
    c.strokeStyle = "rgba(0,0,0,.58)";
    c.lineWidth = Math.max(1,font/10);
    c.strokeText(input,w-pad,h-pad,w-2*pad);
    c.fillText(input,w-pad,h-pad,w-2*pad);
    return encode();
  });

  function layout({w,h,surface,image,encode},width,height,mode="cover",background="#ffffff") {
    check(mode==="fit" || mode==="cover","Choose fit for padding or cover for center cropping.");
    const paint = color(background), c = surface(width,height);
    if (mode==="fit") {
      const scale = Math.min(width/w,height/h);
      const a = Math.max(1,Math.round(w*scale)), b = Math.max(1,Math.round(h*scale));
      c.fillStyle = paint;
      c.fillRect(0,0,width,height);
      c.drawImage(image,Math.floor((width-a)/2),Math.floor((height-b)/2),a,b);
    } else {
      const scale = Math.max(width/w,height/h);
      const a = width/scale, b = height/scale;
      c.drawImage(image,(w-a)/2,(h-b)/2,a,b,0,0,width,height);
    }
    return encode();
  }
  const hint = "Default cover crops the center. Use fit for padding, e.g. fit #ffffff.";
  picture("Images","Fit or cover canvas","Width and height followed by mode, e.g. 1280 720 fit #ffffff. "+hint,options=>{
    const [w,h,mode,bg,extra] = options.input.toLowerCase().split(/\s+/);
    check(w && h && !extra,"Enter width and height, with optional mode and padding color.");
    return layout(options,value(w,0,1,8192),value(h,0,1,8192),mode,bg);
  });
  // Starting dimensions are presets, independent of changing platform upload rules.
  for (const [label,w,h] of [
    ["Instagram square",1080,1080],
    ["Instagram portrait",1080,1350],
    ["Stories and TikTok",1080,1920],
    ["YouTube thumbnail",1280,720],
    ["YouTube banner",2560,1440],
    ["LinkedIn post",1200,627],
    ["X post",1600,900],
    ["Profile picture",800,800],
    ["LinkedIn profile banner",1584,396],
    ["X header",1500,500],
    ["Pinterest pin",1000,1500],
    ["Social link preview",1200,630]
  ]) {
    picture("Social",label+" image",w+" × "+h+" pixels. "+hint,options=>{
      const [mode,bg,extra] = (options.input || "cover").toLowerCase().split(/\s+/);
      check(!extra,"Enter the mode and an optional padding color.");
      return layout(options,w,h,mode,bg);
    });
  }
})();
