const assert=require("node:assert/strict"), vm=require("node:vm"),fs=require("node:fs"),path=require("node:path");
const ops=new Map();
const sheet="CSV timesheet summary";
let sheetExample;
const po="Purchase order",importSheet="Import CSV timesheet";
let poExample;
const env=vm.createContext({TextDecoder,register(c,n,fn,hint,accept){
  if(n===importSheet || n===po) assert.equal(c,"Business");
  if(n===importSheet) assert.equal(accept,".csv");
  if(n===po) poExample=hint.split("\n").slice(1).join("\n");
  if(n===sheet){
    assert.equal(c,"Business");
    sheetExample=hint.split("\n").slice(1).join("\n");
  }
  ops.set(n,fn);
}});
for(const f of ["kit_text","kit_region"])vm.runInContext(fs.readFileSync(path.join(__dirname,"../web/"+f+".js"),"utf8"),env);
const run=(name,s)=>ops.get(name)(s);
const bad=(name,s)=>assert.throws(()=>run(name,s));
const eq=(name,s,want)=>assert.equal(run(name,s),want);
const conv="CSV delimiter converter";
eq(conv,'semicolon comma\r\nID;Cost;City\r\n007;2,50;"A;B"','ID,Cost,City\r\n007,"2,50",A;B');
eq(conv,'pipe tab\nA|B\n"a""b"|"multi\nline"','A\tB\r\n"a""b"\t"multi\nline"');
eq("Format CSV",'\ufeff"x"\n""','x\r\n""');
eq("Split CSV column","1 |\nFull,ID\nSam|Lee,007\nBen,002","Full 1,Full 2,ID\r\nSam,Lee,007\r\nBen,,002");
eq("Merge CSV columns","1 2 space\nFirst,Last,ID\nSam,Lee,007","First Last,ID\r\nSam Lee,007");
assert.match(run("Validate CSV","A,B\n=1+2,-2"),/1 possible/);
bad("Validate CSV","a,a\n1,2");
bad("Validate CSV","a,b\n1");
bad(conv,'comma pipe\nx,y\n"unclosed,z');
bad("Split CSV column","1 |\nA,A 1\na|b,5");
bad("Split CSV column","1 |\nA\n"+"|".repeat(520));
bad("Merge CSV columns","1 3 space\nA,B\nx,y");
eq("ISO week number","2021-01-01","2020-W53");
eq("ISO week number","2024-12-30","2025-W01");
eq("ISO 8601 formatter","2024-02-29T01:00+05:30","2024-02-28T19:30:00.000Z");
bad("ISO 8601 formatter","2025-02-29T00:00Z");
bad("ISO 8601 formatter","2025-10-26T02:00");
bad("Time zone converter","2026-12-01T04:00Z\nNot/AZone");
assert.match(run("Time zone converter","2025-03-09T06:59Z\nAmerica/New_York"),/01:59:00/);
assert.match(run("Time zone converter","2025-03-09T07:00Z\nAmerica/New_York"),/03:00:00/);
assert.match(run("World clock","Asia/Kathmandu"),/05:45/);
eq("Regional number format","de-DE\n1234567.80\n-42.00","1.234.567,80\n-42,00");
eq("Regional number format","en-IN\n123456789.00","12,34,56,789.00");
eq("Regional number format","en-US\n9007199254740993.50","9,007,199,254,740,993.50");
bad("Regional number format","en-US\n2,5");
const header="Date,Start,End,BreakMinutes\n";
const summary="Date,Shifts,GrossMinutes,BreakMinutes,NetMinutes\r\n";
eq(sheet,sheetExample,summary+"2026-06-01,1,510,30,480\r\n2026-06-02,1,225,0,225\r\nTotal,2,735,30,705");
// Out-of-order and adjacent shifts, leap day, and wall times across a clock change.
eq(sheet,"\ufeff"+header.trim()+"\r\n2025-03-09,01:30,03:30,0\r\n"+
  '2024-02-29,"12:00",12:01,0\r\n2024-02-29,00:00,12:00,29\r\n',
  summary+"2024-02-29,2,721,29,692\r\n2025-03-09,1,120,0,120\r\nTotal,3,841,29,812");
eq(sheet,header+"2026-01-01,00:00,23:59,0\n2026-01-02,00:00,23:59,1437",
  summary+"2026-01-01,1,1439,0,1439\r\n2026-01-02,1,1439,1437,2\r\nTotal,2,2878,1437,1441");
const shift="2026-06-01,09:00,10:00,0";
for(const input of ["",header,shift,"Date,End,Start,BreakMinutes\n"+shift,
  'Date,"Start,End",BreakMinutes\n2026-06-01,"09:00,10:00",0',header+shift+",extra",
  header+shift+"\n\n"+shift,header+'2026-06-01,"09:00,10:00,0']) bad(sheet,input);
for(const date of ["1900-02-29","2024-04-31","2026-13-01","2026-00-01","2026-6-1","2026-06-01Z"])
  assert.throws(()=>run(sheet,header+date+",09:00,10:00,0"),/date in row 2/);
for(const time of ["9:00","09:60","24:00","09:00Z","09:00:00","=1+2"," 09:00",""])
  assert.throws(()=>run(sheet,header+"2026-06-01,"+time+",10:00,0"),/HH:MM/);
for(const end of ["09:00","01:00","24:00","17:60"]) bad(sheet,header+"2026-06-01,09:00,"+end+",0");
for(const pause of ["","-1","1.5","1e1","60","61","12345","0x10","=0"," 5"])
  assert.throws(()=>run(sheet,header+"2026-06-01,09:00,10:00,"+pause),/break minutes/);
assert.throws(()=>run(sheet,header+shift+"\n"+shift),/overlap in rows 2 and 3/);
assert.throws(()=>run(sheet,header+shift+"\n2026-06-02,10:00,11:00,0\n2026-06-01,08:00,09:01,60"),
  /overlap in rows 4 and 2/);
assert.throws(()=>run(sheet,header+(shift+"\n").repeat(10000)),/10,000 rows/);
assert.throws(()=>run(sheet," ".repeat(262145)),/262,144 characters/);
console.log("PASS regional tools, wall-clock shifts, DST and CSV validation");
// All sixteen delimiter pairs must preserve the original grid, including
// embedded newlines, alternate decimal separators and empty trailing values.
const choices={comma:",",pipe:"|",tab:"\t",semicolon:";"};
const values=["", "  padded ", "a|b", "12,99", "x;y", "007", 'a"b', "a\r\nb", "あ\tい", "✓"];
const grid=values.map((_,i)=>values.map((v,j)=>values[(i+j)%values.length]));
const {table,delimited}=env.lanesTableHelpers;
for(const [src,from] of Object.entries(choices))for(const [dst,to] of Object.entries(choices)){
  const output=run(conv,src+" "+dst+"\n"+delimited(grid,from));
  assert.equal(JSON.stringify(table(output,to)),JSON.stringify(grid));
}
console.log("PASS 16 delimiter round trips with multilingual cells");
eq(po,poExample,"PURCHASE ORDER PO-104\nDate  2026-06-01\nBuyer  Oak Studio\nSupplier  North Supply\nCurrency  USD\n\n"+
  "1. Pens, blue\n   3 × 1.25 = 3.75\n2. Notebook\n   2 × 4.50 = 9.00\n\nTotal  USD 12.75");
const purchase=(code,items)=>'001,2024-02-29,'+code+',"Smith, Inc.",Acme\r\n'+items;
assert.match(run(po,purchase("USD","A,3,0.1\nB,7,0.01")),/Total  USD 0\.37$/);
assert.match(run(po,purchase("KWD","A,3,0.001")),/Total  KWD 0\.003$/);
assert.match(run(po,purchase("JPY","A,2,5")),/Total  JPY 10$/);
assert.match(run(po,purchase("usd","A,100,999999999999999.99")),/Total  USD 99999999999999999\.00$/);
for(const row of ["","A,1","A,0,1","A,1.5,1","A,1,-2","A,1,1e6","A,1,1.234","A,1,=1+2",
    '"A\nTotal",1,1',"A,1,2\n".repeat(501)]) bad(po,purchase("USD",row));
bad(po,purchase("ZZZ","A,1,0"));
bad(po,purchase("JPY","A,1,0.1"));
bad(po,poExample.replace("2026-06-01","2026-02-29"));
console.log("PASS purchase orders with exact minor units and quoted descriptions");
(async()=>{
  const load=content=>ops.get(importSheet)("",new Blob([content]));
  assert.equal(await load("\uFEFF"+sheetExample.replaceAll("\n","\r\n")),run(sheet,sheetExample));
  await assert.rejects(load(header+shift+"\n"+shift),/overlap/);
  await assert.rejects(load(new Uint8Array([255])),/UTF-8/);
  await assert.rejects(ops.get(importSheet)("",{size:262145}),/256 KiB/);
  console.log("PASS UTF-8 timesheet imports, overlaps and file limits");
})().catch(error=>{ console.error(error); process.exitCode=1; });
