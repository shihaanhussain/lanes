"use strict";
const assert=require("node:assert/strict"),vm=require("node:vm"),fs=require("node:fs"),path=require("node:path");
const tools=new Map();
vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../web/kit_writing.js"),"utf8"),{
  URL,register(group,name,fn,hint){
    assert.equal(group,"Text");
    assert(!tools.has(name));
    assert(hint.includes("\n"));
    tools.set(name,fn);
  }
});
assert.equal(tools.size,15);
const run=(name,s)=>tools.get(name)(s);
const eq=(name,s,value)=>assert.equal(run(name,s),value,name);
const bad=(name,s)=>assert.throws(()=>run(name,s),undefined,name);
eq("CONSTANT_CASE","getURLValue v2","GET_URL_VALUE_V2");
eq("dot.case","Hot soup_ID","hot.soup.id");
eq("path/case","API name Test12","api/name/test12");
eq("Literal find and replace","$\r\n$1\r\n$5","$15");
eq("Literal find and replace","xyz\n\nxyzABCxyz","ABC");
bad("Literal find and replace","\nx\nfirst");
bad("Literal find and replace","a\n"+"b".repeat(2000)+"\n"+"a".repeat(10000));
eq("Show whitespace"," \t\u00a0\u200b\r\n","·⇥⍽⟨ZW⟩↵\n");
const mixed=run("Shuffle lines","A\nB\nA\nC\n").split("\n").sort();
assert.deepEqual(mixed,["A","A","B","C"]);
bad("Shuffle lines","A\n".repeat(10001));
eq("Extract web links","See (https://example.org/wiki/File_(film)), https://example.org/wiki/File_(film) and https://[::1]/.","https://example.org/wiki/File_(film)\nhttps://[::1]/");
eq("Extract web links","not a url","No matches.");
eq("Extract web links","“https://example.org/report”.","https://example.org/report");
bad("Extract web links","https://"+"a".repeat(8192));
eq("Extract email addresses","Ada <ada+info@EXAMPLE.ORG>. ada+info@example.org.\nuser@domain user@-invalid.io test..addr@invalid.io","ada+info@example.org");
eq("Extract email addresses","a".repeat(100000),"No matches.");
eq("Find doubled words","This is IS is fine\nand And yes YES","Line 1 · is\nLine 2 · and, yes");
eq("Find repeated phrases","We can try\nwe CAN win","2 × we can");
eq("Find repeated phrases","A\nB\nA\nB","No repeated pairs.");
eq("Paragraph breakdown","a b\n  \nc d e","Paragraphs · 2\n1 · 2 words\n2 · 3 words");
eq("Sentence breakdown","Hello! Next?","Sentences · 2\n1. Hello!\n2. Next?");
eq("Writing analysis","One. Two more.","Paragraphs · 1\nSentences · 2\nWords · 3\nWords per sentence · 1.5\nLongest sentence · 2 words\nTwo more.");
bad("Writing analysis","   ");
bad("Sentence breakdown","a".repeat(32769));
eq("Markdown table of contents","# Root\n## One two! ##\n~~~js\n# hidden\n~~~\n# Root\n# Root-1\n# Root","- [Root](#root)\n  - [One two!](#one-two)\n- [Root](#root-1)\n- [Root-1](#root-1-1)\n- [Root](#root-2)");
eq("Markdown table of contents","# [Brackets]","- [\\[Brackets\\]](#brackets)");
eq("Markdown links","[sample](a.md) ![image](b.png)\n~~~\n[ignore](c)\n~~~\n[other](#title)","a.md\n#title");
eq("Markdown links","[".repeat(200000),"No matches.");
for(const name of tools.keys()){
  bad(name,"a".repeat(262145));bad(name,null);
}
console.log("PASS 15 writing tools, oversized inputs, markup, literal replacements and local text checks");
