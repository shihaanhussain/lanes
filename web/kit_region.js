// Regional data tools share Lanes' existing bounded, quoted-field parser.
(() => {
  "use strict";
  const {table,delimited,add,check} = globalThis.lanesTableHelpers;
  const fail = message => { throw new Error(message); };
  const separators = new Map([["comma",","],["semicolon",";"],["tab","\t"],["pipe","|"]]);
  const getSep = name => separators.get(name) ?? fail("Choose comma, semicolon, tab or pipe.");
  function read(source) {
    const pos=source.search(/[\r\n]/);
    if(pos<1) fail("Enter the options on the first line and paste your data below.");
    return [source.slice(0,pos).trim(),source.slice(pos+(source.startsWith("\r\n",pos)?2:1))];
  }
  function headers(names){
    const seen=new Set();
    for(const [i,name] of names.entries()){
      const key=name.trim().normalize("NFC");
      if(!key) fail("Missing heading in column "+(i+1)+".");
      if(seen.has(key)) fail("Duplicate heading in column "+(i+1)+".");
      seen.add(key);
    }
  }
  function write(rows,sep){
    // Quote an empty single field so the final row survives another import.
    return check(rows.map(r=>r.length===1 && r[0]===""?'""':delimited([r],sep)).join("\r\n"));
  }
  const csv=(title,run,hint)=>add("Data",title,run,hint);
  csv("CSV delimiter converter",s=>{
    const [opts,body]=read(s);
    const pair=opts.toLowerCase().split(/\s+/);
    if(pair.length!==2) fail("Give the source and destination separators.");
    return write(table(body,getSep(pair[0])),getSep(pair[1]));
  },"First line: source and target, each comma, semicolon, tab or pipe. Then paste data.\nsemicolon comma\nID;Cost\n007;2,50");
  csv("Validate CSV",s=>{
    const [head,...rows]=table(s,",");
    headers(head);
    let blanks=0, formula=0;
    for(const row of [head,...rows]) for(const cell of row){
      if(!cell.trim()) blanks++;
      if(/^\s*[=+@-]/.test(cell) && !/^[+-]\d+(?:\.\d+)?$/.test(cell.trim())) formula++;
    }
    return ["Valid rectangular CSV",rows.length+" data rows",head.length+" columns",blanks+" blank cells",
      formula+" possible spreadsheet formulas (including headings)"].join("\n");
  },"Check comma-separated data with headings. Formula checks are advisory and never execute cells.");
  csv("Format CSV",s=>write(table(s,","),","),"Normalize quoting and row endings. Preserve cell contents, spaces and leading zeros.");
  csv("Split CSV column",s=>{
    const [opts,body]=read(s);
    const match=/^(\d+)\s+(\S+)$/u.exec(opts);
    if(!match) fail("Give a column number and separator.");
    const sep=match[2]==="space"?" ":match[2];
    const [head,...rows]=table(body,",");
    headers(head);
    const i=Number(match[1])-1;
    if(i<0||i>=head.length||sep.length>16) fail("Check the column number and separator.");
    let count=1;
    const parts=rows.map(row=>{
      const cells=row[i].split(sep,514);
      count=Math.max(count,cells.length);
      return cells;
    });
    if(count===1) fail("No separator found in that column.");
    if(head.length+count-1>512 || (head.length+count-1)*(rows.length+1)>120000)
      fail("Too many resulting cells. Split a smaller table.");
    if((head[i].length+6)*count>262144) fail("Use a shorter column name.");
    const replace=(row,fields)=>[...row.slice(0,i),...fields,...row.slice(i+1)];
    const names=replace(head,Array.from({length:count},(_,j)=>head[i]+" "+(j+1)));
    headers(names);
    return write([names,...rows.map((row,j)=>replace(row,parts[j].concat(Array(count-parts[j].length).fill(""))))],",");
  },"First line: column number and separator (use space for a blank).\n1 |\nName,ID\nSam|Lee,007");
  csv("Merge CSV columns",s=>{
    const [opts,body]=read(s);
    const m=/^(\d+)\s+(\d+)\s+(\S+)$/.exec(opts);
    if(!m) fail("Specify the first and last columns and the separator.");
    const a=Number(m[1])-1,b=Number(m[2])-1,sep=m[3]==="space"?" ":m[3];
    const rows=table(body,",");
    if(a<0||b<=a||b>=rows[0].length||sep.length>16) fail("Check the column range and separator.");
    headers(rows[0]);
    const merged=rows.map(row=>[...row.slice(0,a),row.slice(a,b+1).join(sep),...row.slice(b+1)]);
    headers(merged[0]);
    return write(merged,",");
  },"First line: first column, last column and separator. The range includes both ends.\n1 2 space\nFirst,Last,ID\nSam,Lee,007");

  // Require an explicit offset. Never silently pick one side of a daylight-saving fold.
  function instant(text){
    const m=/^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)(?::(\d\d)(?:\.(\d{1,3}))?)?(Z|[+-](\d\d):(\d\d))$/.exec(text);
    if(!m || +m[1]<1000 || +m[2]<1 || +m[2]>12 || +m[3]<1 ||
       +m[3]>new Date(Date.UTC(+m[1],+m[2],0)).getUTCDate() ||
       +m[4]>23 || +m[5]>59 || +m[6]>59 || +m[9]>23 || +m[10]>59)
      fail("Use a valid date and time with Z or an explicit offset such as +05:30.");
    return new Date(text);
  }
  function zones(date,raw){
    const names=raw.trim().split(/\s+/);
    if(!raw.trim()||names.length>25) fail("Choose one to 25 time zones.");
    return names.map(timeZone=>{
      let fmt;
      try{fmt=new Intl.DateTimeFormat("en-GB",{timeZone,weekday:"short",day:"2-digit",month:"short",
        year:"numeric",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23",timeZoneName:"longOffset"});}
      catch{fail("Unknown time zone: "+timeZone.slice(0,65));}
      return timeZone+"   "+fmt.format(date);
    }).join("\n");
  }
  const util=(name,fn,hint)=>register("Utilities",name,fn,hint);
  util("Time zone converter",s=>{
    const [start,targets]=read(s);
    return zones(instant(start),targets);
  },"First line: ISO time with offset. Then list destination zones.\n2026-06-01T09:00-04:00\nEurope/London Asia/Colombo Asia/Tokyo");
  util("World clock",s=>zones(new Date(),s.trim()||"UTC America/New_York Europe/London Asia/Colombo"),
    "List time zones separated by spaces. Run again to refresh. No background clock.");
  util("ISO 8601 formatter",s=>instant(s.trim()).toISOString(),"Enter an explicit offset to convert to UTC.\n2026-06-01T09:30+05:30");
  util("ISO week number",s=>{
    const d=instant(s.trim()+"T00:00Z");
    d.setUTCDate(d.getUTCDate()+4-(d.getUTCDay()||7));
    const year=d.getUTCFullYear();
    return year+"-W"+String(Math.ceil(((d-Date.UTC(year,0,1))/86400000+1)/7)).padStart(2,"0");
  },"Enter a date such as 2026-01-01. Monday starts the ISO week.");
  util("Regional number format",s=>{
    const [locale,values]=read(s);
    if(!Intl.NumberFormat.supportedLocalesOf([locale]).length) fail("Locale unavailable.");
    const rows=values.trim().split(/\r?\n/);
    if(rows.length>10000) fail("Limit the list to 10,000 numbers.");
    const formats=new Map();
    return rows.map((v,i)=>{
      const m=/^-?\d{1,20}(?:\.(\d{1,12}))?$/.exec(v.trim());
      if(!m) fail("Use ungrouped numbers with a decimal point. Check line "+(i+1)+".");
      const n=m[1]?.length||0;
      if(!formats.has(n)) formats.set(n,new Intl.NumberFormat(locale,{minimumFractionDigits:n,maximumFractionDigits:n}));
      return formats.get(n).format(m[0]);
    }).join("\n");
  },"Locale on line one, then one number per line. Retains decimal places.\nde-DE\n1234567.80\n-42.00");
})();
