/* Pure, bounded snippets and calculations. Never interpret user-supplied CSS. */
(() => {
  "use strict";
  const requireInput = (ok, why) => { if (!ok) throw Error(why); };
  const rounded = x => Number(x.toFixed(6));
  const px = n => rounded(n)+"px";
  const series = (n, fn) => Array.from({length:n}, (_, i) => fn(i)).join("\n");
  function number(s, lo=0, hi=100000, integer=false) {
    requireInput(/^-?(?:\d{1,6}(?:\.\d{1,4})?|\.\d{1,4})$/.test(s), "Use plain numbers without units.");
    const n = Number(s);
    requireInput(n>=lo && n<=hi && (!integer || Number.isInteger(n)),
      "Enter "+(integer?"a whole number":"a number")+" from "+lo+" to "+hi+".");
    return n;
  }
  const count = (s, limit) => number(s,1,limit,true);
  function hex(s) {
    requireInput(/^#?(?:[a-f0-9]{3}|[a-f0-9]{6})$/i.test(s), "Choose a three- or six-digit hex color.");
    const digits=s.replace(/^#/,"").toUpperCase();
    return "#"+(digits.length===3 ? digits.replace(/./g,"$&$&") : digits);
  }
  const channels = s => hex(s).slice(1).match(/../g).map(x=>parseInt(x,16));
  const alpha = (color,percent) => "rgb("+channels(color).join(" ")+" / "+number(percent,0,100)+"%)";
  function design(title, help, example, run) {
    const n=example.split(" ").length;
    register("Design",title,source=>{
      requireInput(typeof source==="string" && source.length<=1024, "Use up to 1,024 characters.");
      const parts=source.trim().split(/\s+/);
      requireInput(parts.length===n && parts[0], "Check the values. Example: "+example);
      return run(...parts);
    },help+"\n"+example);
  }

  design("Hex to RGB and HSL","Enter a hex color.","#4255cc",color=>{
    const rgb=channels(color), [r,g,b]=rgb.map(n=>n/255);
    const max=Math.max(r,g,b), min=Math.min(r,g,b), delta=max-min, light=(max+min)/2;
    const saturation=delta===0?0:delta/(1-Math.abs(2*light-1));
    const sector=delta===0?0:max===r?(g-b)/delta:max===g?2+(b-r)/delta:4+(r-g)/delta;
    return [hex(color),"rgb("+rgb.join(" ")+")","hsl("+rounded((sector*60+360)%360)+" "+
      rounded(100*saturation)+"% "+rounded(100*light)+"%)"].join("\n");
  });
  design("CSS box shadow","X, Y, blur and spread in pixels, then hex color and opacity percent.","0 8 24 -4 #172446 18",
    (x,y,b,s,c,a)=>"box-shadow: "+[px(number(x,-100000)),px(number(y,-100000)),px(number(b)),
      px(number(s,-100000)),alpha(c,a)].join(" ")+";");
  design("CSS text shadow","X, Y and blur in pixels, then hex color and opacity percent.","1 2 4 #000 35",
    (x,y,b,c,a)=>"text-shadow: "+[px(number(x,-100000)),px(number(y,-100000)),px(number(b)),alpha(c,a)].join(" ")+";");
  design("CSS corner radii","Top left, top right, bottom right and bottom left in pixels.","16 16 6 6",(...args)=>{
    const [a,b,c,d]=args.map(x=>px(number(x)));
    const sizes=b!==d?[a,b,c,d]:a!==c?[a,b,c]:a!==b?[a,b]:[a];
    return "border-radius: "+sizes.join(" ")+";";
  });
  design("CSS type scale","Base in pixels, scale ratio and number of larger steps (1–10).","16 1.25 5",(base,ratio,steps)=>{
    const size=number(base,1,256), factor=number(ratio,1.001,2);
    return series(count(steps,10)+1,i=>"--type-"+i+": "+px(size*factor**i)+";");
  });
  design("CSS spacing scale","Spacing unit in pixels and number of steps (1–32).","4 8",(unit,steps)=>{
    const size=number(unit,0.01,1000);
    return series(count(steps,32),i=>"--space-"+(i+1)+": "+px(size*(i+1))+";");
  });
  design("CSS glass panel","Hex color, opacity percent, blur and radius in pixels.","#fff 65 18 16",(c,a,b,r)=>{
    const blur="blur("+px(number(b,0,100))+")";
    return ".glass { background-color: "+hex(c)+"; border-radius: "+px(number(r))+
      "; }\n@supports (backdrop-filter: blur(1px)) {\n  .glass { background-color: "+alpha(c,a)+"; backdrop-filter: "+blur+"; }\n}";
  });
  design("CSS dot pattern","Background, dot color, dot diameter and spacing in pixels.","#fff #405080 2 16",(bg,fg,d,pitch)=>{
    const size=number(pitch,1,1024),radius=number(d,0.1,size)/2;
    return "background-color: "+hex(bg)+";\nbackground-image: radial-gradient(circle, "+hex(fg)+" "+px(radius)+
      ", transparent "+px(radius)+");\nbackground-size: "+px(size)+" "+px(size)+";";
  });

  // Interpolate between two widths. Rem clamps follow the user's root size.
  function ramp(small,large,narrow,wide) {
    const a=number(small),b=number(large),lo=number(narrow,1),hi=number(wide,1);
    requireInput(b>a && hi>lo,"The second size and second width must each be larger than the first.");
    const slope=(b-a)/(hi-lo);
    return {a,b,slope,intercept:a-lo*slope};
  }
  function clamp({a,b,slope,intercept},root,unit) {
    const r=n=>Number(n.toFixed(10));
    const value=n=>r(n/root)+unit;
    return "clamp("+value(a)+", "+value(intercept)+" + "+r(100*slope)+"vw, "+value(b)+")";
  }
  design("CSS clamp generator","Minimum and maximum size, then narrow and wide viewport width. All in pixels.","8 32 320 1280",
    (...v)=>clamp(ramp(...v),1,"px"));
  design("Responsive font size","Small and large fonts, narrow and wide viewport, root font. All in pixels.","16 24 400 1200 16",
    (s,l,n,w,root)=>"font-size: "+clamp(ramp(s,l,n,w),number(root,1,512),"rem")+";");
  design("Pixels to rem","Pixel value and root font size in pixels.","24 16",
    (v,r)=>Number((number(v,-100000)/number(r,1,512)).toFixed(10))+"rem");
  design("Viewport units","Pixel value, screen width and height in pixels.","120 1440 900",(v,x,y)=>{
    const target=number(v,-100000)*100,w=number(x,1),h=number(y,1);
    return [rounded(target/w)+"vw",rounded(target/h)+"vh",rounded(target/Math.min(w,h))+"vmin",
      rounded(target/Math.max(w,h))+"vmax"].join("\n");
  });
  design("Column grid","Container width in pixels, columns (1–48), gap and each outer margin in pixels.","1200 12 16 24",(w,n,g,m)=>{
    const width=number(w,1),cols=count(n,48),gap=number(g),margin=number(m);
    const col=(width-2*margin-(cols-1)*gap)/cols;
    requireInput(col>0,"Reduce the margins or gaps to leave space for columns.");
    return "/* Column width "+px(col)+" */\ndisplay: grid;\ngrid-template-columns: repeat("+cols+
      ", minmax(0, 1fr));\ncolumn-gap: "+px(gap)+";\npadding-inline: "+px(margin)+";\nbox-sizing: border-box;";
  });
  design("Golden ratio split","Total length in pixels.","1440",s=>{
    const total=number(s,0.01),long=total*2/(1+Math.sqrt(5));
    return "Long section "+px(long)+"\nShort section "+px(total-long);
  });
})();
