"use strict";
(()=>{
  const numbers=(s,n)=>{
    const a=s.trim().split(/[\s,]+/);
    if(!s.trim() || (n && a.length!==n) || a.some(x=>!Number.isFinite(Number(x))))throw Error("Check the number of values and use decimal numbers.");
    return a.map(Number);
  };
  const format=n=>{
    if(!Number.isFinite(n))throw Error("The result is undefined or too large.");
    return String(Number(n.toPrecision(12)));
  };
  const calc=(cat,name,hint,n,fn)=>register(cat,name,s=>format(fn(...numbers(s,n))),hint);
  calc("Business","Revenue calculator","Units sold, price per unit.",2,(n,p)=>n*p);
  calc("Business","Commission calculator","Total sales, commission percentage.",2,(n,p)=>n*p/100);
  calc("Business","Annual pay from hourly rate","Hourly rate, weekly hours, paid weeks per year.",3,(r,h,w)=>r*h*w);
  calc("Business","Hourly rate from annual pay","Annual gross salary, weekly hours, paid weeks.",3,(s,h,w)=>s/h/w);
  calc("Business","Return on investment (%)","Initial cost, final value including proceeds.",2,(c,v)=>100*(v-c)/c);
  calc("Business","Freelance rate calculator","Annual income target, expenses, billable hours. Before tax.",3,(a,b,c)=>(a+b)/c);
  calc("Utilities","Split a bill","Total, tip percentage, number of people. Returns cost per person.",3,(t,p,n)=>{
    if(!Number.isSafeInteger(n)||n<=0)throw Error("Enter a positive number of people.");
    return t*(1+p/100)/n;
  });
  calc("Utilities","Tip calculator","Bill amount, tip percentage.",2,(t,p)=>t*p/100);
  calc("Utilities","Fuel cost","Trip distance in km, litres per 100 km, price per litre.",3,(d,r,p)=>d*r*p/100);
  calc("Utilities","Electricity cost","Watts, hours, unit price per kWh.",3,(w,h,p)=>w*h*p/1000);
  calc("Utilities","DPI from print size","Pixel width, printed width in inches.",2,(pixels,inches)=>pixels/inches);
  calc("Utilities","Sales tax inclusive total","Pre-tax price, percentage tax.",2,(p,r)=>p*(1+r/100));
  calc("Utilities","Proportion solver","Solve a / b = c / x. Enter a, b and c.",3,(a,b,c)=>b*c/a);
  function day(s){
    if(!/^\d{4}-\d\d-\d\d$/.test(s))throw Error("Use YYYY-MM-DD.");
    const d=new Date(s+"T00:00:00Z");
    if(!Number.isFinite(+d)||d.toISOString().slice(0,10)!==s)throw Error("Invalid calendar date.");
    return +d/86400000;
  }
  for(const [name,work] of [["Date difference",false],["Working days calculator",true]]){
    register("Utilities",name,s=>{
      const a=s.trim().split(/\s+/).map(day);
      if(a.length!==2 || a[1]<a[0])throw Error("Enter start date followed by end date.");
      const span=a[1]-a[0];
      if(!work)return String(span);
      let n=Math.floor(span/7)*5;
      for(let i=0;i<span%7;i++)if(new Date((a[0]+i)*86400000).getUTCDay()%6)n++;
      return String(n);
    },"Enter two dates, e.g. 2027-01-01 2027-02-01. End date excluded."+(work?" Counts weekdays including public holidays.":""));
  }
  register("Utilities","Add or subtract days",s=>{
    const [d,n,...extra]=s.trim().split(/\s+/);
    if(extra.length||!Number.isSafeInteger(+n))throw Error("Enter a date and whole days.");
    const date=new Date((day(d)+Number(n))*86400000);
    if(!Number.isFinite(+date)||date.getUTCFullYear()<0||date.getUTCFullYear()>9999)throw Error("Date out of range.");
    return date.toISOString().slice(0,10);
  },"Example: 2027-02-01 -7");
  register("Data","Standard deviation",s=>{
    const data=numbers(s);
    const mean=data.reduce((a,x)=>a+x,0)/data.length;
    const sum=data.reduce((a,x)=>a+(x-mean)**2,0);
    return "Population: "+format(Math.sqrt(sum/data.length))+(data.length>1?"\nSample: "+format(Math.sqrt(sum/(data.length-1))):"");
  },"Space- or comma-separated numbers.");
  register("Data","Percentile calculator",s=>{
    const [p,...data]=numbers(s);
    if(!data.length||p<0||p>100)throw Error("Start with a percentile from 0 to 100.");
    data.sort((a,b)=>a-b);
    const i=p*(data.length-1)/100,j=Math.floor(i);
    return format(data[j]+(data[Math.ceil(i)]-data[j])*(i-j));
  },"Percentile then values, e.g. 90 10 20 30. Linear interpolation.");
  for(const [name,base,width] of [["binary",2,8],["octal",8,3]]){
    register("Developer","Text to "+name,s=>Array.from(new TextEncoder().encode(s),n=>n.toString(base).padStart(width,"0")).join(" "),"Encode text as UTF-8 bytes.");
    register("Developer",name[0].toUpperCase()+name.slice(1)+" to text",s=>{
      const bytes=s.trim().split(/\s+/).map(x=>{
        if(x.length!==width||[...x].some(c=>c<"0"||c>=String(base))||parseInt(x,base)>255)throw Error("Enter complete bytes.");
        return parseInt(x,base);
      });
      return new TextDecoder("utf-8",{fatal:true}).decode(Uint8Array.from(bytes));
    },"Space-separated UTF-8 bytes.");
  }
  register("Developer","Sort JSON keys",s=>JSON.stringify(JSON.parse(s),(_,v)=>
    v && typeof v==="object" && !Array.isArray(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v,2),"Sort object keys recursively. Integer keys follow JavaScript enumeration order.");
  register("Developer","Validate JSON",s=>{JSON.parse(s);return "Valid JSON";},"Check JSON syntax.");
  register("Text","Extract numbers",s=>(s.match(/[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?/gi)||[]).join("\n"),"One value per line. Decimal point notation.");
  register("Text","Strikethrough text",s=>Array.from(s,c=>/\s/.test(c)?c:c+"\u0336").join(""),"Adds a combining stroke to each non-space character.");
  register("Text","Fancy text to plain text",s=>s.normalize("NFKC").replace(/\u0336/g,""),"Normalizes compatible Unicode forms and removes combining strike marks.");
  register("Text","Line count",s=>String(s?s.split(/\r\n?|\n/).length:0),"Includes blank lines and the final empty line.");
  register("Security","Mask sensitive text",s=>{
    // Apply matches to the original input, so overlapping literals never expose a suffix.
    const raw=s.replace(/\r\n?/g,"\n"), divide=raw.indexOf("\n---\n");
    if(divide<1 || divide>32*256+31) throw Error("List exact phrases first, then a line with --- and the text.");
    const terms=raw.slice(0,divide).split("\n");
    const body=raw.slice(divide+5);
    if(!body || terms.length>32 || terms.some(t=>!t.trim() || t.length>256))
      throw Error("Include text and 1 to 32 nonblank phrases up to 256 characters each.");
    const ends=new Uint32Array(body.length);
    for(const term of terms){
      let pos=body.indexOf(term);
      if(pos<0)throw Error("A phrase was not found. Check spelling, spaces and case.");
      while(pos>=0){
        ends[pos]=Math.max(ends[pos],pos+term.length);
        pos=body.indexOf(term,pos+1);
      }
    }
    const parts=[];
    let start=0, end=0;
    for(let i=0;i<body.length;i++){
      if(!ends[i])continue;
      if(i>=end){parts.push(body.slice(start,i),"███");}
      start=end=Math.max(end,ends[i]);
    }
    parts.push(body.slice(start));
    return parts.join("");
  },"List exact, case-sensitive phrases on separate lines. Review the result before sharing. Other spellings remain visible. Clear afterwards.\nAlex\n---\nHi Alex");
})();
