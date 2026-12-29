"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs"), vm = require("node:vm"), path = require("node:path");
const tools = new Map();
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../web/kit_text.js"),"utf8"), {
  URL, URLSearchParams, TextDecoder, TextEncoder, atob, btoa,
  register(category, name, apply, hint) {
    assert(["Text","Developer","Data"].includes(category));
    assert(hint && !tools.has(name), name);
    tools.set(name, apply);
  }
});
const eq = (name, source, expected) => assert.equal(tools.get(name)(source), expected, name);
const bad = (name, source) => assert.throws(() => tools.get(name)(source), undefined, name);
const sample = "Lanes 👋 e\u0301 水 ";
for (const [encode,decode] of [["Text to Base64","Base64 to text"],["Text to hex","Hex to text"],
   ["Encode URL component","Decode URL component"],["Escape JSON string","Unescape JSON string"]]) {
  eq(decode,tools.get(encode)(sample),sample);
}
eq("Word count","Hi there","Words  2\nCharacters (code points)  8\nWithout spaces  7\nLines  1\nUTF-8 bytes  8\nReading time at 200 words/min  1 min");
eq("Word frequency","Hi HI! 🎲 Æ","2\thi\n1\tæ");
eq("Uppercase","ß","SS");
eq("Lowercase","HELLO","hello");
eq("Capitalize words","SHE's here","She's Here");
eq("Sentence case","HELLO! my name. hi","Hello! My name. Hi");
eq("Normalize whitespace"," a \t\n b ","a b");
eq("Trim each line","  a \r\n b ","a\nb");
eq("Remove blank lines","a\n \nb","a\nb");
eq("Remove duplicate lines","A\nB\nA","A\nB");
eq("Find duplicate lines","A\nB\nA","A");
eq("Sort lines naturally","File10\nFile2","File2\nFile10");
eq("Reverse line order","a\nb","b\na");
eq("Number lines","A\nB","1. A\n2. B");
eq("Straighten smart quotes","“Hi”",'"Hi"');
eq("Normalize Unicode","e\u0301","é");
eq("URL slug","Café 🌳 day ","cafe-day");
eq("camelCase","hello world","helloWorld");
eq("PascalCase","hello world","HelloWorld");
eq("snake_case","getURLPath","get_url_path");
eq("kebab-case","hello world","hello-world");
eq("Format JSON",'{"a":[],"b":1}','{\n  "a": [],\n  "b": 1\n}');
eq("Minify JSON",'[ 1234567890123456789, "a, b", 1e10 ]','[1234567890123456789,"a, b",1e10]');
eq("Escape HTML",'<&>',"&lt;&amp;&gt;");
eq("Integer base converter","0x0A","Decimal  10\nBinary  1010\nOctal  12\nHex  a");
eq("Unix seconds to UTC","0","1970-01-01T00:00:00.000Z");
assert.equal(JSON.parse(tools.get("Inspect URL")("https://example.com:8443/")).port,"8443");
assert.deepEqual(JSON.parse(tools.get("Query string to JSON")("x=%20&x=two")),[["x"," "],["x","two"]]);
const csv = 'name,score\r\n"Jane, ""A""",4\r\n"A\nB",6';
const records = tools.get("CSV to JSON")(csv);
assert.deepEqual(JSON.parse(records),[{name:'Jane, "A"',score:"4"},{name:"A\nB",score:"6"}]);
eq("JSON to CSV",records,csv);
eq("JSON to CSV",'[{"__proto__":"ok"},{"constructor":true}]',"__proto__,constructor\r\nok,\r\n,true");
eq("TSV to CSV",tools.get("CSV to TSV")(csv),csv);
assert.deepEqual(JSON.parse(tools.get("TSV to JSON")("a\tb\n1\t2")),[{a:"1",b:"2"}]);
eq("Transpose CSV","a,b\n1,2","a,1\r\nb,2");
eq("CSV to Markdown table","x,y\na,b","| x | y |\n| --- | --- |\n| a | b |");
eq("JSON Lines to array","1\n2","[\n1,\n2\n]");
eq("Number summary","1,5,2,2","Count  4\nSum  10\nMean  2.5\nMedian  2\nMinimum  1\nMaximum  5");
eq("Sort numbers","9,10,-1","-1\n9\n10");
for (const invalid of ['"unterminated','"a"x','a"a','x,x\n1,2','a,b\n1']) bad("CSV to JSON",invalid);
bad("JSON to CSV",'[{"x":9223372036854775807}]');
bad("JSON to CSV",'[{"x":[]}]');
bad("Format JSON","{a}");
bad("Format JSON","[".repeat(129)+"]".repeat(129));
bad("Number summary","NaN");
bad("Remove duplicate lines","a\n".repeat(10001));
bad("Text to hex","陸".repeat(150000));
bad("Uppercase","a".repeat(262145));
bad("Decode URL component","%");
bad("Base64 to text","/w==");
bad("Hex to text","ff");
bad("Unescape JSON string","null");
assert.equal(tools.size,46);
console.log("PASS",tools.size,"text, developer and data tools");
