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

  const sheetHeader="Date,Start,End,BreakMinutes";
  function timesheet(s){
    const [head,...rows]=table(s,",");
    if(head.length!==4 || head.join(",")!==sheetHeader || !rows.length)
      fail("Use the header "+sheetHeader+" followed by at least one shift.");
    function minutes(time,row){
      if(!/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(time))
        fail("Use 24-hour HH:MM times in row "+row+".");
      return Number(time.slice(0,2))*60+Number(time.slice(3));
    }
    const days=new Map();
    for(const [i,[day,from,to,pause]] of rows.entries()){
      const row=i+2;
      // Validate the calendar date in UTC. Shift lengths use only wall-clock minutes.
      try { instant(day+"T00:00Z"); }
      catch { fail("Use a valid YYYY-MM-DD date in row "+row+" (years 1000 to 9999)."); }
      const start=minutes(from,row), end=minutes(to,row);
      if(end<=start) fail("End must be later on the same day in row "+row+".");
      if(!/^\d{1,4}$/.test(pause) || Number(pause)>=end-start)
        fail("Enter whole break minutes from 0 to "+(end-start-1)+" in row "+row+".");
      if(!days.has(day)) days.set(day,[]);
      days.get(day).push({start,end,pause:Number(pause),row});
    }
    const result=[["Date","Shifts","GrossMinutes","BreakMinutes","NetMinutes"]];
    let totalGross=0,totalBreaks=0;
    for(const day of [...days.keys()].sort()){
      const shifts=days.get(day).sort((a,b)=>a.start-b.start);
      let gross=0,breaks=0,previous;
      for(const shift of shifts){
        if(previous && shift.start<previous.end)
          fail("Shifts overlap in rows "+previous.row+" and "+shift.row+".");
        gross+=shift.end-shift.start;
        breaks+=shift.pause;
        previous=shift;
      }
      result.push([day,shifts.length,gross,breaks,gross-breaks]);
      totalGross+=gross;
      totalBreaks+=breaks;
    }
    result.push(["Total",rows.length,totalGross,totalBreaks,totalGross-totalBreaks]);
    return delimited(result,",");
  }
  add("Business","CSV timesheet summary",timesheet,"Paste one schedule. Use same-day shifts with no overlaps, 24-hour times (HH:MM) and whole break minutes. No daylight saving adjustment.\n"+
    sheetHeader+"\n2026-06-01,09:00,17:30,30\n2026-06-02,08:15,12:00,0");
  register("Business","Import CSV timesheet",async(_,file)=>{
    if(!file || file.size>262144) fail("Choose a UTF-8 CSV file up to 256 KiB.");
    const bytes=await file.arrayBuffer();
    let source;
    try { source=new TextDecoder("utf-8",{fatal:true}).decode(bytes); }
    catch { fail("Save the timesheet as UTF-8 CSV and try again."); }
    return check(timesheet(source));
  },"Choose a UTF-8 CSV up to 256 KiB. Use non-overlapping same-day shifts in 24-hour time. No daylight saving adjustment.\n"+
    sheetHeader+"\n2026-06-01,09:00,17:30,30",".csv");

  add("Business","Purchase order",source=>{
    const [first,items]=read(source);
    const [meta]=table(first,",");
    if(meta.length!==5) fail("Enter order number, date, currency, buyer and supplier on the first line.");
    function label(value){
      if(!value.trim() || value.length>160 || /[\p{Cc}\p{Bidi_Control}\u2028\u2029]/u.test(value))
        fail("Use names, descriptions and order numbers of 1–160 characters without control characters.");
      return value.trim();
    }
    const [order,date,code,buyer,supplier]=meta.map(label);
    try { instant(date+"T00:00Z"); }
    catch { fail("Enter a valid order date in YYYY-MM-DD format."); }
    const currency=code.toUpperCase();
    if(!Intl.supportedValuesOf("currency").includes(currency)) fail("Enter a supported currency code such as USD.");
    const digits=new Intl.NumberFormat("en",{style:"currency",currency}).resolvedOptions().maximumFractionDigits;
    const scale=10n**BigInt(digits);
    const amount=n=>digits ? (n/scale)+"."+(n%scale).toString().padStart(digits,"0") : n.toString();
    const rows=table(items,",");
    if(!rows.length || rows.length>500 || rows[0].length!==3)
      fail("Enter 1–500 items with description, quantity and unit price.");
    const output=["PURCHASE ORDER "+order,"Date  "+date,"Buyer  "+buyer,"Supplier  "+supplier,"Currency  "+currency,""];
    let total=0n;
    for(const [i,[description,qty,price]] of rows.entries()){
      if(!/^[1-9]\d{0,8}$/.test(qty)) fail("Use a positive whole quantity up to 9 digits for item "+(i+1)+".");
      const match=/^(\d{1,15})(?:\.(\d+))?$/.exec(price);
      if(!match || (match[2]?.length||0)>digits)
        fail("Use a nonnegative unit price with up to 15 whole digits and "+digits+" decimal places for item "+(i+1)+".");
      const unit=BigInt(match[1])*scale+BigInt((match[2]||"0").padEnd(digits,"0"));
      const line=unit*BigInt(qty);
      total+=line;
      output.push((i+1)+". "+label(description),"   "+qty+" × "+amount(unit)+" = "+amount(line));
    }
    output.push("","Total  "+currency+" "+amount(total));
    return output.join("\n");
  },"Enter order number, date, currency, buyer and supplier. Then one CSV row per item with description, quantity and unit price. No extra tax or shipping is added.\n"+
    'PO-104,2026-06-01,USD,Oak Studio,North Supply\n"Pens, blue",3,1.25\nNotebook,2,4.50');
})();
