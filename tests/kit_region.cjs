const assert=require("node:assert/strict"), vm=require("node:vm"),fs=require("node:fs"),path=require("node:path");
const ops=new Map();
const env=vm.createContext({register:(c,n,fn)=>ops.set(n,fn)});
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
console.log("PASS 10 regional and data tools, including DST, large values, quotes and rejection cases");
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
