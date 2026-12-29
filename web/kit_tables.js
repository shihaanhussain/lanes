// Shares validation and size limits with kit_text.js in the same dedicated worker.
(() => {
  "use strict";
  const { table, delimited, jsonFormat, check, lines, add } = globalThis.lanesTableHelpers;
  const fail = message => { throw new Error(message); };
  const csv = rows => delimited(rows, ",");
  const hint = "Use a header row. Example\nCity,Count\nYork,2\nBath,5";
  const tool = (name, fn, example = hint) => add("Data", name, fn, example);
  const isEmpty = value => !value.trim();
  function dataset(s) {
    const [header,...rows] = table(s,",");
    return { header, rows };
  }
  tool("CSV profile", s => {
    const {header, rows} = dataset(s);
    return csv([["Column","Header","Filled","Blank","Distinct nonblank"],
      ...header.map((label,i) => {
        const values = rows.map(row => row[i]).filter(v => !isEmpty(v));
        return [i+1,label,values.length,rows.length-values.length,new Set(values).size];
      })]);
  });
  function number(v) {
    const n = Number(v);
    return /^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(v.trim()) && Number.isFinite(n)
      && (!Number.isInteger(n) || Number.isSafeInteger(n)) ? n : null;
  }
  tool("CSV numeric statistics", s => {
    const {header,rows} = dataset(s);
    const result = [["Column","Header","Count","Min","Max","Mean","Median"]];
    header.forEach((label,i) => {
      const values = rows.map(row => row[i]).filter(v => !isEmpty(v)).map(number);
      if (!values.length || values.includes(null)) return;
      values.sort((a,b) => a-b);
      const n = values.length, mid = Math.floor(n/2);
      const mean = values.reduce((sum, v) => sum + v/n, 0);
      result.push([i+1,label,n,values[0],values[n-1],mean,n%2 ? values[mid] : values[mid-1]/2+values[mid]/2]);
    });
    if (result.length===1) fail("No numeric columns found. Use decimal numbers and a header row.");
    return csv(result);
  }, "Summarize numeric columns only. Blank cells are ignored.\nName,Price\nA,1\nB,2");
  tool("Trim CSV cells", s => csv(table(s,",").map(row => row.map(v => v.trim()))));
  tool("Find missing CSV values", s => {
    const {header,rows} = dataset(s);
    return csv([header, ...rows.filter(row => row.some(isEmpty))]);
  });
  tool("Remove empty CSV rows", s => {
    const {header,rows} = dataset(s);
    return csv([header, ...rows.filter(row => !row.every(isEmpty))]);
  });
  tool("Remove empty CSV columns", s => {
    const {header,rows} = dataset(s);
    const keep = header.map((_,i) => rows.some(row => !isEmpty(row[i])));
    if (!keep.includes(true)) fail("No populated columns found.");
    return csv([header,...rows].map(row => row.filter((_,i) => keep[i])));
  });
  function duplicates(s, showCounts) {
    const {header,rows} = dataset(s);
    const records = new Map();
    for (const row of rows) {
      const key = JSON.stringify(row);
      if (!records.has(key)) records.set(key,{row,n:0});
      records.get(key).n++;
    }
    return showCounts ? csv([["Occurrences",...header], ...[...records.values()].filter(r=>r.n>1).map(r=>[r.n,...r.row])])
      : csv([header,...[...records.values()].map(r=>r.row)]);
  }
  tool("Remove duplicate CSV rows", s => duplicates(s,false));
  tool("Count duplicate CSV rows", s => duplicates(s,true));
  function command(s) {
    const m = s.match(/^([^\n\r]+)(?:\r\n?|\n)/);
    if (!m) fail("Enter the command on the first line, then the CSV table.");
    return {...dataset(s.slice(m[0].length)), arg:m[1]};
  }
  function index(arg,header) {
    if (!/^\d+$/.test(arg) || +arg < 1 || +arg > header.length) fail("Choose a column number from 1 to " + header.length + ".");
    return Number(arg)-1;
  }
  tool("Select CSV columns", s => {
    const {header,rows,arg} = command(s);
    const fields = arg.split(",").map(v=>index(v.trim(),header));
    if (new Set(fields).size !== fields.length) fail("Specify each column only once.");
    return csv([header,...rows].map(row=>fields.map(i=>row[i])));
  }, "Column numbers on the first line, in output order.\n3,1\nCity,Name,Count\nYork,Lee,2");
  tool("Filter CSV by exact value", s => {
    const {header,rows,arg} = command(s);
    const eq = arg.indexOf("=");
    if (eq<1) fail("Enter column=value on the first line, for example 2=York.");
    const i = index(arg.slice(0,eq).trim(),header), target = arg.slice(eq+1);
    return csv([header,...rows.filter(row=>row[i]===target)]);
  }, "Column number and exact value on the first line.\n1=York\nCity,Count\nYork,2\nBath,5");
  tool("Sort CSV by column", s => {
    const {header,rows,arg} = command(s);
    const m = arg.trim().match(/^(\d+)(?:\s+(asc|desc))?$/i);
    if (!m) fail("Use a column number followed by asc or desc.");
    const i = index(m[1],header), dir = m[2]?.toLowerCase()==="desc" ? -1 : 1;
    const numeric = rows.every(row => isEmpty(row[i]) || number(row[i]) !== null);
    const compare = new Intl.Collator("en",{numeric:true}).compare;
    rows.sort((a,b) => {
      const x = a[i], y = b[i];
      if (isEmpty(x) || isEmpty(y)) return Number(isEmpty(x))-Number(isEmpty(y));
      return dir * (numeric ? number(x)-number(y) : compare(x,y));
    });
    return csv([header,...rows]);
  }, "Column number and direction on the first line.\n2 desc\nCity,Count\nYork,2\nBath,5");
  tool("CSV value frequency", s => {
    const {header,rows,arg} = command(s);
    const i = index(arg.trim(),header), counts = new Map();
    for (const row of rows) counts.set(row[i],(counts.get(row[i])||0)+1);
    return csv([[header[i],"Count"],...[...counts].sort((a,b)=>b[1]-a[1])]);
  }, "Column number on the first line.\n1\nCity,Count\nYork,2\nYork,5");
  tool("Markdown table to CSV", s => {
    const rows = lines(s.trim()).map(line=>{
      let v = line.trim(), field = "";
      if (v.startsWith("|")) v = v.slice(1);
      const cells = [];
      for (let i=0;i<v.length;i++) {
        if (v[i] === "\\" && (v[i+1] === "|" || v[i+1] === "\\")) field += v[++i];
        else if (v[i] === "|") { cells.push(field.trim()); field = ""; }
        else field+=v[i];
      }
      if (field || !v.endsWith("|")) cells.push(field.trim());
      return cells;
    });
    if (!rows[0]?.length || !rows[1]?.every(v=>/^:?-+:?$/.test(v)) ||
      rows.some(row=>row.length!==rows[0].length)) fail("Use a Markdown table with a divider and matching columns.");
    return csv([rows[0], ...rows.slice(2)]);
  }, "| Name | Age |\n| --- | --- |\n| Lee | 20 |");

  function inspect(source, list) {
    const root = JSON.parse(jsonFormat(source,false));
    const tally = {object:0,array:0,string:0,number:0,boolean:0,null:0};
    let depth = 0, out = "";
    function walk(v,path,n) {
      const kind = v === null ? "null" : Array.isArray(v) ? "array" : typeof v;
      tally[kind]++;
      depth = Math.max(depth,n);
      if (list) {
        out += JSON.stringify(path) + "\t" + kind + "\n";
        check(out);
      }
      if (kind === "object" || kind === "array") {
        for (const [k,item] of Object.entries(v)) {
          const next = list ? path + "/" + k.replace(/~/g,"~0").replace(/\//g,"~1") : "";
          walk(item,next,n+1);
        }
      }
    }
    walk(root,"",0);
    return list ? out.trimEnd() : JSON.stringify({maxDepth:depth,counts:tally},null,2);
  }
  add("Developer","JSON summary",s=>inspect(s,false),'{"items":[1,null,"text"]}');
  add("Developer","List JSON pointers",s=>inspect(s,true),"Show quoted JSON pointers and types, without scalar values.");
  add("Text","Compare lines",s=>{
    const input = lines(s);
    const cut = input.indexOf("---");
    if (cut<0) fail("Separate the two versions with --- on its own line.");
    const a=input.slice(0,cut), b=input.slice(cut+1);
    if ((a.length+1)*(b.length+1)>2000000) fail("Compare smaller sections, up to 1,400 lines each.");
    const d=Array.from({length:a.length+1},()=>new Uint16Array(b.length+1));
    for (let i=a.length-1;i>=0;i--) for (let j=b.length-1;j>=0;j--)
      d[i][j]=a[i]===b[j] ? d[i+1][j+1]+1 : Math.max(d[i+1][j],d[i][j+1]);
    const result=[];
    let i=0,j=0;
    while (i<a.length || j<b.length) {
      if (a[i]===b[j]) { result.push("  "+a[i++]); j++; }
      else if (j>=b.length || (i<a.length && d[i+1][j]>=d[i][j+1])) result.push("- "+a[i++]);
      else result.push("+ "+b[j++]);
    }
    return result.join("\n");
  }, "Paste two versions separated by a line containing only ---\nold\n---\nnew");
})();
