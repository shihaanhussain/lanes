// Local writing operations. Results are plain strings, including Markdown and URLs.
(() => {
  "use strict";
  const fail = msg => { throw new Error(msg); };
  function tool(title, hint, transform) {
    register("Text", title, source => {
      if (typeof source !== "string" || source.length > 262144)
        fail("Paste up to 262,144 characters.");
      const result = transform(source.replace(/\r\n?/g, "\n"));
      if (result.length > 1048576) fail("The result is too long. Try a shorter selection.");
      return result;
    }, hint);
  }
  function lines(s) {
    const rows = s.split("\n");
    if (rows.length > 10001) fail("Use up to 10,000 lines.");
    if (!rows.at(-1)) rows.pop();
    if (rows.length > 10000) fail("Use up to 10,000 lines.");
    return rows;
  }
  const words = s => s.match(/[\p{L}\p{N}][\p{L}\p{M}\p{N}]*(?:['’][\p{L}\p{N}][\p{L}\p{M}\p{N}]*)*/gu) || [];
  const list = arr => Array.from(new Set(arr)).join("\n") || "No matches.";
  const parts = s => words(s.replace(/([\p{Ll}\p{N}])(\p{Lu})/gu,"$1 $2")
    .replace(/(\p{Lu})(\p{Lu}\p{Ll})/gu,"$1 $2")).map(w=>w.replace(/['’]/g,"").toLowerCase());
  for (const [name,delimiter] of [["CONSTANT_CASE","_"],["dot.case","."],["path/case","/"]])
    tool(name, "Split names or phrases.\nOrderXML document ID", s => {
      const result = parts(s).join(delimiter);
      return delimiter === "_" ? result.toUpperCase() : result;
    });

  tool("Literal find and replace","Search on line one, replacement on line two (blank deletes), then the text. Case sensitive.\ncat\ndog\nThe cat sat.", s => {
    const a = s.indexOf("\n"), b = s.indexOf("\n",a+1);
    if (a<1 || b<0) fail("Give a non-empty search, replacement and text on separate lines.");
    const key=s.slice(0,a), replacement=s.slice(a+1,b), body=s.slice(b+1);
    const chunks=body.split(key);
    if (body.length+(chunks.length-1)*(replacement.length-key.length)>1048576)
      fail("Too many replacements for this output size.");
    return chunks.join(replacement);
  });
  tool("Show whitespace","Make spaces, tabs, nonbreaking spaces, zero-width spaces and line endings visible.\nTwo  spaces\tand a tab", s =>
    s.replace(/[\t \u00a0\u200b\n]/g, c => ({" ":"·","\t":"⇥","\u00a0":"⍽","\u200b":"⟨ZW⟩","\n":"↵\n"})[c]));
  tool("Shuffle lines","Randomize the order and keep duplicates. For everyday lists only.\nTea\nCoffee\nWater", s=>{
    const rows=lines(s);
    for(let i=rows.length-1;i>0;i--){
      const j=Math.floor(Math.random()*(i+1));
      [rows[i],rows[j]]=[rows[j],rows[i]];
    }
    return rows.join("\n");
  });
  tool("Extract web links","Unique HTTP and HTTPS links from prose. Trailing sentence punctuation is trimmed. No links are opened.\nSee https://example.org/a.", s=>{
    const out=[];
    for(const [raw] of s.matchAll(/https?:\/\/[^\s<>"\x60]+/gi)){
      if (raw.length>8192) fail("A link is longer than 8,192 characters.");
      let end=raw.length;
      const balance = {"(":0,"[":0,"{":0}, pairs={")":"(","]":"[","}":"{"};
      for(const c of raw) {
        if (Object.hasOwn(balance,c)) balance[c]++;
        else if (pairs[c]) balance[pairs[c]]--;
      }
      while(end) {
        const c=raw[end-1], left=pairs[c];
        if (left && balance[left]<0) balance[left]++;
        else if(!/[.,!?;:’”»']/.test(c)) break;
        end--;
      }
      const link=raw.slice(0,end);
      try { if (new URL(link).hostname) out.push(link); } catch {}
    }
    return list(out);
  });
  tool("Extract email addresses","Common ASCII addresses from pasted text. No lookup or validation of ownership.\nAda <ada+info@example.org>", s=>{
    const out=[];
    const labels = /^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$/i;
    for (const [raw] of s.matchAll(/[a-z0-9._%+-]+@[a-z0-9.-]+|[a-z0-9._%+-]+/gi)){
      if(!raw.includes("@") || raw.length>255) continue;
      const [local,host]=raw.replace(/\.$/,"").split("@"), domain=host.toLowerCase().split(".");
      if (local.length>64 || local.startsWith(".") || local.endsWith(".") || local.includes("..")) continue;
      if(domain.length>1 && /^[a-z]{2,63}$/.test(domain.at(-1)) && domain.every(label=>label.length<=63 && labels.test(label)))
        out.push(local+"@"+domain.join("."));
    }
    return list(out);
  });

  tool("Find doubled words","Find adjacent repeated words, ignoring case within each line.\nThis is is a draft.", s=>{
    const out=[];
    lines(s).forEach((line,index)=>{
      let last="";
      const seen=new Set();
      for (const word of words(line.normalize("NFC").toLowerCase())) {
        if (last===word) seen.add(word);
        last=word;
      }
      if (seen.size) out.push("Line "+(index+1)+" · "+[...seen].join(", "));
    });
    return out.join("\n") || "No doubled words.";
  });
  tool("Find repeated phrases","Count adjacent pairs of words within each line. Shows up to 100 repeated pairs.\nWe can try. We can learn.",s=>{
    const counts=new Map();
    for (const line of lines(s.normalize("NFC").toLowerCase())){
      const tokens=words(line);
      for(let i=1;i<tokens.length;i++){
        const pair=tokens[i-1]+" "+tokens[i];
        counts.set(pair,(counts.get(pair)||0)+1);
        if(counts.size>30000) fail("Use a shorter excerpt with fewer distinct phrases.");
      }
    }
    return [...counts].filter(([,n])=>n>1).sort((a,b)=>b[1]-a[1]).slice(0,100)
      .map(([pair,n])=>n+" × "+pair).join("\n") || "No repeated pairs.";
  });
  const paragraphs = s => s.split(/\n[^\S\n]*\n/).map(v=>v.trim()).filter(Boolean);
  tool("Paragraph breakdown","Separate paragraphs with a blank line. Count the words in each.\nFirst paragraph.\n\nNext paragraph.",s=>{
    const rows=paragraphs(s);
    if(rows.length>10000) fail("Use up to 10,000 paragraphs.");
    return ["Paragraphs · "+rows.length,...rows.map((row,i)=>(i+1)+" · "+words(row).length+" words")].join("\n");
  });
  function sentences(s){
    if(s.length>32768) fail("Use up to 32,768 characters for sentence analysis.");
    const items=[];
    for(const {segment} of new Intl.Segmenter(undefined,{granularity:"sentence"}).segment(s)){
      const clean=segment.trim();
      if(clean) items.push(clean);
      if(items.length>5000) fail("Use up to 5,000 sentences.");
    }
    return items;
  }
  tool("Sentence breakdown","Check sentence boundaries using the system locale. Abbreviations can affect the count.\nIs it ready? Yes.",s=>{
    const rows=sentences(s);
    return ["Sentences · "+rows.length,...rows.map((row,i)=>(i+1)+". "+row)].join("\n");
  });
  tool("Writing analysis","Approximate word-based statistics and longest sentence, up to 32,768 characters.\nA short line. A much longer sentence.",s=>{
    const rows=sentences(s);
    if(!rows.length) fail("Paste a paragraph to analyze.");
    const sizes=rows.map(row=>words(row).length), peak=Math.max(...sizes), total=sizes.reduce((a,b)=>a+b,0);
    return ["Paragraphs · "+paragraphs(s).length,"Sentences · "+rows.length,"Words · "+total,
      "Words per sentence · "+(total/rows.length).toFixed(1),"Longest sentence · "+peak+" words",rows[sizes.indexOf(peak)]].join("\n");
  });

  // Recognize fenced blocks before looking for headings or links. No HTML parser.
  function prose(s) {
    let fence=null;
    return lines(s).filter(line=>{
      const mark=/^ {0,3}(\x60{3,}|~{3,})/.exec(line);
      if (fence) {
        if(mark && mark[1][0]===fence[0] && mark[1].length>=fence.length && !line.slice(mark[0].length).trim()) fence=null;
        return false;
      }
      if(mark) { fence=mark[1];return false; }
      return true;
    });
  }
  tool("Markdown table of contents","Plain # headings outside fenced code. Anchor rules may differ by site.\n# Overview\n## First steps", s=>{
    const used=new Set(), next=new Map(), out=[];
    for(const line of prose(s)){
      const m=/^ {0,3}(#{1,6})[ \t]+(.+)$/.exec(line);
      if(!m) continue;
      const title=m[2].trim().replace(/(?<!\S)#+$/,"").trim();
      if(!title) continue;
      const base=title.toLowerCase().replace(/[^\p{L}\p{M}\p{N}\s_-]/gu,"").trim().replace(/\s+/g,"-")||"section";
      let id=base,n=next.get(base)||1;
      while(used.has(id)) id=base+"-"+(n++);
      used.add(id);next.set(base,n);
      out.push("  ".repeat(m[1].length-1)+"- ["+title.replace(/[\\[\]]/g,"\\$&")+"](#"+id+")");
    }
    return out.join("\n") || "No headings.";
  });
  tool("Markdown links","Extract simple inline link destinations, including relative paths. Skips fenced blocks and images. No nested parentheses.\n[Docs](notes.md)", s=>{
    const out=[];
    for(const row of prose(s)) for(const m of row.matchAll(/(?<![!\\])\[[^\[\]]*\]\(([^()\s]+)\)/g)) out.push(m[1]);
    return list(out);
  });
})();
