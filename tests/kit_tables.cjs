"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs"), path = require("node:path"), vm = require("node:vm");
const tools = new Map();
const context = vm.createContext({
  register(category,name,fn,hint) {
    assert(["Developer","Text","Data"].includes(category));
    assert(hint && !tools.has(name), name);
    tools.set(name,fn);
  }
});
for (const file of ["kit_text.js","kit_tables.js"])
  vm.runInContext(fs.readFileSync(path.join(__dirname,"../web",file),"utf8"),context);
const eq = (name,s,expected) => assert.equal(tools.get(name)(s),expected,name);
const bad = (name,s) => assert.throws(()=>tools.get(name)(s),undefined,name);
const rows = 'name,n\r\n"Lee, Ann",5\r\nBob,3\r\nBob,3\r\nEli,';
eq("CSV profile",rows,"Column,Header,Filled,Blank,Distinct nonblank\r\n1,name,4,0,3\r\n2,n,3,1,2");
eq("CSV numeric statistics","Name,x\nA,2\nB,4\nC,","Column,Header,Count,Min,Max,Mean,Median\r\n2,x,2,2,4,3,3");
eq("Trim CSV cells"," a ,b\n  X , y ","a,b\r\nX,y");
eq("Find missing CSV values",rows,"name,n\r\nEli,");
eq("Remove empty CSV rows","a,b\n, \n1,","a,b\r\n1,");
eq("Remove empty CSV columns","a,b,c\n,1,\n ,2,","b\r\n1\r\n2");
eq("Remove duplicate CSV rows",rows,'name,n\r\n"Lee, Ann",5\r\nBob,3\r\nEli,');
eq("Count duplicate CSV rows",rows,"Occurrences,name,n\r\n2,Bob,3");
eq("Select CSV columns","2,1\nA,B\n\"X\nY\",5",'B,A\r\n5,"X\nY"');
eq("Filter CSV by exact value","1=Bob\n"+rows,"name,n\r\nBob,3\r\nBob,3");
eq("Sort CSV by column","2 desc\n"+rows,rows);
eq("Sort CSV by column","1\r\nN\n2\n10\n-3\n1.1","N\r\n-3\r\n1.1\r\n2\r\n10");
eq("CSV value frequency","1\n"+rows,'name,Count\r\nBob,2\r\n"Lee, Ann",1\r\nEli,1');
eq("Markdown table to CSV","|x| y |\n| :--- | ---: |\n|a\\|b|x,y|",'x,y\r\na|b,"x,y"');
eq("List JSON pointers",'{"a/b~":[1,null]}','""\tobject\n"/a~1b~0"\tarray\n"/a~1b~0/0"\tnumber\n"/a~1b~0/1"\tnull');
assert.deepEqual(JSON.parse(tools.get("JSON summary")('{"a":[false,1,null,"x"]}')),
  {maxDepth:2,counts:{object:1,array:1,string:1,number:1,boolean:1,null:1}});
eq("Compare lines","a\nb\nc\n---\na\nx\nc","  a\n- b\n+ x\n  c");
eq("Compare lines","---\nb","+ b");
eq("Compare lines","a\n---","- a");
bad("CSV profile","a,b\n1");
bad("CSV numeric statistics","a\nb");
bad("Remove empty CSV columns","name\n ");
bad("Select CSV columns","1,1\n"+rows);
bad("Select CSV columns","0\n"+rows);
bad("Filter CSV by exact value","xx\n"+rows);
bad("Sort CSV by column","2 str\n"+rows);
bad("CSV value frequency","3\n"+rows);
bad("Markdown table to CSV","a|b\nxx|xx\n1|2");
bad("JSON summary","{");
bad("List JSON pointers",'{"'+"a".repeat(40000)+'":['+"1,".repeat(40)+'2]}');
bad("Compare lines","none");
bad("Compare lines","a\n".repeat(1500)+"---\n"+"b\n".repeat(1500));
bad("CSV profile","a".repeat(262145));
assert.equal(tools.size,62);
console.log("PASS 16 additional table, inspection and diff tools.");
