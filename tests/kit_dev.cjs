"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
const tools=new Map(), covered=new Set();
vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../web/kit_dev.js"),"utf8"),{
  URL, URLSearchParams, TextEncoder,
  register(category,name,fn,hint){
    assert.equal(category,"Developer");
    assert(!tools.has(name));
    assert.equal(typeof fn(hint.slice(hint.indexOf("\n")+1)),"string",name);
    tools.set(name,fn);
  }
});
function eq(name,source,want){
  const result=tools.get(name)(source);
  if(want instanceof RegExp)assert.match(result,want,name);
  else assert.equal(result,want,name);
  covered.add(name);
}
const bad=(name,source)=>assert.throws(()=>tools.get(name)(source),undefined,name);
eq("Unicode escapes","A🚀","\\u0041\\uD83D\\uDE80");
eq("Code points to text","0x41 U+1f680","A🚀");
bad("Code points to text","U+dfff");
bad("Code points to text","110000");
eq("Unicode inspector","🚀\u200Bx",/0\tU\+1F680\tF0 9F 9A 80\t🚀\n2\tU\+200B\tE2 80 8B\t\[hidden or combining\]\n3\tU\+0078/);
eq("ASCII converter","encode\nabc\r\n","97 98 99 13 10");
eq("ASCII converter","decode\n65 00 127","A\0\x7F");
bad("ASCII converter","decode\n128");
bad("ASCII converter","encode\nõ");
eq("ASCII table","65 65","Decimal\tHex\tBinary\tCharacter\n65\t41\t01000001\tA");
bad("ASCII table","41 0");
eq("Decode HTML entities","&#x1f680;&#65;&amp;lt;&aelig;&quot;",'🚀A&lt;&aelig;"');
bad("Decode HTML entities","&#55296;");
eq("Build query string",'[["tag","C++"],["tag","a b"],["foo",""]]','tag=C%2B%2B&tag=a+b&foo=');
bad("Build query string",'[["id",123]]');
eq("Escape regex literal","/[abc]*(def)+?|.\\$\n","\\/\\[abc\\]\\*\\(def\\)\\+\\?\\|\\.\\\\\\$\\u000A");
eq("Parse semantic version","1.20.4-beta.0+abc.01","Major 1\nMinor 20\nPatch 4\nPrerelease beta.0\nBuild abc.01");
for(const value of ["v2.0.1","1.0.0-01","0.00.1","2.3.4+x..y","1.2.3-abc.","0.0.1-","2.0.3.4"])bad("Parse semantic version",value);
eq("Bump semantic version","999999999999999999999.2.3 major","1000000000000000000000.0.0");
eq("Bump semantic version","1.9.8-rc.3 minor","1.10.0");
eq("Bump semantic version","1.9.8+abc patch","1.9.9");
bad("Bump semantic version","1.2.0 bugfix");
eq("GitHub URL parser","https://github.com/Example/Kit.git","Owner Example\nRepository Kit\nPath /");
eq("GitHub URL parser","https://github.com/Example/Kit/tree/topic/web","Owner Example\nRepository Kit\nPath tree/topic/web");
bad("GitHub URL parser","https://github.com.example/Owner/Repository");
bad("GitHub URL parser","https://user@github.com/Owner/Repository");
bad("GitHub URL parser","https://github.com/settings/profile");
bad("GitHub URL parser","https://github.com/orgs/openai/repositories");
eq("Git branch name","Feature\nJIRA-107 – Café / next!","feature/jira-107-cafe-next");
bad("Git branch name","fix\n...");
eq("Conventional commit title","feat docs\nadd overview","feat(docs): add overview");
eq("Conventional commit title","fix\nremove typo","fix: remove typo");
bad("Conventional commit title","fix test\nfoo\nbar");
for(const name of tools.keys()){
  bad(name,"X".repeat(65537));
  bad(name,"\udfff");
}
assert.equal(tools.size,13);
assert.equal(covered.size,tools.size);
console.log("PASS 13 offline developer tools, all examples, precision, rejection cases and size guards");
