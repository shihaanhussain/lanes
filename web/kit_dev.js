// Local transformations only. Every result is plain text.
(() => {
  "use strict";
  const fail = message => { throw Error(message); };
  function tool(name, hint, fn, limit = 65536) {
    register("Developer", name, source => {
      if (typeof source !== "string" || source.length > limit) fail("Use up to "+limit+" characters.");
      if (/[\uD800-\uDFFF]/u.test(source)) fail("Input contains an unpaired surrogate.");
      const text=fn(source);
      if (text.length > 1048576) fail("Result too large. Try less input.");
      return text;
    }, hint);
  }
  function scalar(n) {
    if (n > 0x10ffff || (n >= 0xd800 && n <= 0xdfff)) fail("Expected a Unicode scalar value.");
    return String.fromCodePoint(n);
  }
  const hex=(n,width)=>n.toString(16).toUpperCase().padStart(width,"0");
  tool("Unicode escapes", "Convert text to JavaScript UTF-16 escape sequences.\nHello 🌍", s => {
    let out="";
    for(let i=0;i<s.length;i++) out+="\\u"+hex(s.charCodeAt(i),4);
    return out;
  });
  tool("Code points to text","Enter space-separated hexadecimal code points.\nU+0041 U+1F30D",s =>
    s.trim().split(/\s+/).map(token=>{
      const m=/^(?:U\+|0x)?([0-9A-F]{1,6})$/i.exec(token);
      if(!m) fail("Use hexadecimal code points like U+0041.");
      return scalar(parseInt(m[1],16));
    }).join(""));
  tool("Unicode inspector","See every code point, its UTF-16 position and UTF-8 bytes.\nCafé 👋",s=>{
    const rows=["Offset\tCode point\tUTF-8\tCharacter"];
    const encoder=new TextEncoder();
    let offset=0;
    for(const c of s){
      const n=c.codePointAt(0);
      const label=/[\p{C}\p{Z}\p{M}]/u.test(c)?"[hidden or combining]":c;
      rows.push([offset,"U+"+hex(n,4),Array.from(encoder.encode(c),x=>hex(x,2)).join(" "),label].join("\t"));
      offset+=c.length;
    }
    return rows.join("\n");
  },10000);
  tool("ASCII converter","First line: encode or decode. Use decimal codes for decoding.\ndecode\n76 97 110 101 115",s=>{
    const m=/^(encode|decode)\r?\n([\s\S]+)$/i.exec(s);
    if(!m) fail("Start with encode or decode on its own line.");
    if(m[1].toLowerCase()==="encode"){
      if(/[^\x00-\x7F]/.test(m[2])) fail("ASCII supports codes 0 to 127.");
      return Array.from(m[2],c=>c.charCodeAt(0)).join(" ");
    }
    return m[2].trim().split(/\s+/).map(x=>{
      if(!/^\d{1,3}$/.test(x)||Number(x)>127) fail("Use decimal codes from 0 to 127.");
      return String.fromCharCode(Number(x));
    }).join("");
  });
  tool("ASCII table","Leave empty for the full table or enter a decimal range.\n32 126",s=>{
    const bounds=s.trim()?s.trim().split(/\s+/):["0","127"];
    if(bounds.length!==2 || bounds.some(x=>!/^\d{1,3}$/.test(x)||Number(x)>127) || +bounds[1]<+bounds[0])
      fail("Enter two ascending codes from 0 to 127.");
    const controls="NUL SOH STX ETX EOT ENQ ACK BEL BS HT LF VT FF CR SO SI DLE DC1 DC2 DC3 DC4 NAK SYN ETB CAN EM SUB ESC FS GS RS US SPACE".split(" ");
    const rows=["Decimal\tHex\tBinary\tCharacter"];
    for(let n=+bounds[0];n<=+bounds[1];n++)
      rows.push([n,hex(n,2),n.toString(2).padStart(8,"0"),controls[n] || (n===127?"DEL":String.fromCharCode(n))].join("\t"));
    return rows.join("\n");
  },128);
  const entities=new Map(Object.entries({amp:"&",lt:"<",gt:">",quot:'"',apos:"'",nbsp:"\u00A0",copy:"©",reg:"®",hellip:"…",mdash:"—",ndash:"–"}));
  tool("Decode HTML entities","Decode numeric and common named entities once. Unknown names stay intact.\nFish &amp; chips &#x1F35F;",s=>
    s.replace(/&(#[0-9]{1,7}|#[xX][\da-fA-F]{1,6}|[A-Za-z]{2,12});/g,(token,key)=>{
      if(!key.startsWith("#")) return entities.get(key)??token;
      return scalar(/^#x/i.test(key)?parseInt(key.slice(2),16):Number(key.slice(1)));
    }));
  tool("Build query string","Paste JSON pairs. Repeated keys and empty values are preserved.\n[[\"city\",\"New York\"],[\"id\",\"007\"]]",s=>{
    const pairs=JSON.parse(s);
    if(!Array.isArray(pairs)||pairs.some(pair=>!Array.isArray(pair)||pair.length!==2||pair.some(x=>typeof x!=="string"||/[\uD800-\uDFFF]/u.test(x))))
      fail("Use a JSON list of two-string pairs.");
    return new URLSearchParams(pairs).toString();
  });
  tool("Escape regex literal","Escape text for use as a standalone literal outside a character class. No expression is executed.\nprice (USD) + tax?",s=>
    s.replace(/[.*+?^$()|[\]{}\\/\n\r\u2028\u2029]/g,c=>/[\n\r\u2028\u2029]/.test(c)?"\\u"+hex(c.charCodeAt(0),4):"\\"+c));
  function version(s) {
    const m=/^(\d+)\.(\d+)\.(\d+)(?:-([a-zA-Z0-9.-]+))?(?:\+([a-zA-Z0-9.-]+))?$/.exec(s);
    if(!m||m.slice(1,4).some(x=>/^0\d/.test(x))||
       (m[4]&&m[4].split(".").some(x=>!x||/^0\d+$/.test(x)))||
       (m[5]&&m[5].split(".").some(x=>!x)))
      fail("Use major.minor.patch with optional prerelease and build metadata.");
    return m.slice(1);
  }
  tool("Parse semantic version","Enter a SemVer value without an initial v.\n1.72.0-rc.2+build.008",s=>{
    const [major,minor,patch,pre,build]=version(s.trim());
    return ["Major "+major,"Minor "+minor,"Patch "+patch,"Prerelease "+(pre||"—"),"Build "+(build||"—")].join("\n");
  },512);
  tool("Bump semantic version","Increment the selected component and drop prerelease and build labels.\n1.72.0 minor",s=>{
    const parts=s.trim().split(/\s+/);
    const index=["major","minor","patch"].indexOf(parts[1]);
    if(parts.length!==2||index<0) fail("Enter a version followed by major, minor or patch.");
    return version(parts[0]).slice(0,3).map((n,i)=>i<index?n:i===index?String(BigInt(n)+1n):"0").join(".");
  },512);
  tool("GitHub URL parser","Check GitHub repository URL syntax offline. Existence is not verified. Branch and file portions remain together.\nhttps://github.com/owner/project/tree/main/src",s=>{
    const url=new URL(s.trim());
    if(url.origin!=="https://github.com"||url.username||url.password) fail("Use a public-format HTTPS github.com URL without credentials.");
    const [,owner,repo,...rest]=url.pathname.split("/");
    if(/^(settings|orgs|users|organizations|features|topics|collections|marketplace|sponsors|enterprise|search|login|account|notifications|codespaces|discussions|explore|trending|apps|issues|pulls|security|events|dashboard|contact|about)$/i.test(owner))
      fail("Enter a repository link instead of a GitHub site page.");
    if(!owner || !repo || !/^[a-z0-9-]+$/i.test(owner) || !/^[a-z0-9_.-]+$/i.test(repo) || repo===".git") fail("Include the owner and repository.");
    return ["Owner "+owner,"Repository "+repo.replace(/\.git$/,""),"Path "+(rest.join("/")||"/")].join("\n");
  },4096);
  tool("Git branch name","Turn a short task description into an ASCII branch name. Use a prefix on the first line.\nfeature\nLAN-21 Add file previews",s=>{
    const parts=s.trim().split(/\r?\n/);
    if(parts.length!==2 || !/^[a-z][a-z0-9-]{0,30}$/i.test(parts[0])) fail("Enter a short prefix and the task on the next line.");
    const slug=parts[1].normalize("NFKD").replace(/\p{M}/gu,"").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-|-$/g,"");
    if(!slug||slug.length>180) fail("Use a short description with Latin letters or digits.");
    return parts[0].toLowerCase()+"/"+slug;
  },512);
  tool("Conventional commit title","Enter the type and optional scope, then the description on line two.\nfix player\nrestore subtitle selection",s=>{
    const m=/^([a-z]+)(?: ([a-z0-9_-]+))?\r?\n([^\r\n]+)$/.exec(s.trim());
    if(!m || !m[3].trim()) fail("Use a lowercase type, optional scope and a description on the next line.");
    return m[1]+(m[2]?"("+m[2]+")":"")+": "+m[3].trim();
  },512);
})();
