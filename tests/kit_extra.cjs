"use strict";
const assert=require("node:assert/strict"), fs=require("node:fs"), vm=require("node:vm"), path=require("node:path");
const tools=new Map();
vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../web/kit_extra.js"),"utf8"),{
  TextEncoder,TextDecoder,register:(_,name,fn)=>tools.set(name,fn)
});
const cases=[
  ["Revenue calculator","2,5","10"], ["Commission calculator","150 10","15"],
  ["Annual pay from hourly rate","25 40 50","50000"],["Hourly rate from annual pay","50000 40 50","25"],
  ["Return on investment (%)","80 100","25"],["Freelance rate calculator","900 100 10","100"],
  ["Split a bill","60 20 4","18"],["Tip calculator","100 15","15"],
  ["Fuel cost","100 5 2","10"],["Electricity cost","300 10 2","6"],
  ["DPI from print size","900 3","300"],["Sales tax inclusive total","100 9","109"],
  ["Proportion solver","1 2 3","6"],["Date difference","2028-02-28 2028-03-01","2"],
  ["Working days calculator","2027-01-01 2027-01-11","6"],["Add or subtract days","2027-03-01 -1","2027-02-28"],
  ["Standard deviation","2 2 2","Population: 0\nSample: 0"],["Percentile calculator","25 0 100","25"],
  ["Text to binary","X","01011000"],["Binary to text","01011000","X"],
  ["Text to octal","X","130"],["Octal to text","130","X"],
  ["Sort JSON keys",'{"b":0,"a":1}','{\n  "a": 1,\n  "b": 0\n}'],["Validate JSON","{}","Valid JSON"],
  ["Extract numbers","2.0 and -3e2","2.0\n-3e2"],["Strikethrough text","A","A\u0336"],
  ["Fancy text to plain text","Ａ\u0336","A"],["Line count","a\r\n","2"]
];
assert.equal(tools.size,cases.length);
for(const [name,input,want] of cases)assert.equal(tools.get(name)(input),want,name);
for(const [name,input] of [["Split a bill","40 3 0"],["Binary to text","222"],["Octal to text","777"],
  ["Percentile calculator","110 2"],["Date difference","2027-02-29 2027-03-22"],["Validate JSON","["]])
  assert.throws(()=>tools.get(name)(input));
console.log("PASS 28 local Toolbox utilities and invalid input checks");
