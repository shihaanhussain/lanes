// Imported on demand by the Lanes tools worker. Each operation is self-contained.
(() => {
  "use strict";
  const MAX_INPUT = 262144, MAX_OUTPUT = 1048576, MAX_ROWS = 10000;
  function fail(message) { throw new Error(message); }
  function check(s) {
    if (s.length > MAX_OUTPUT) fail("Result is too long. Try a smaller selection.");
    return s;
  }
  function add(category, name, transform, hint) {
    register(category, name, source => {
      if (typeof source !== "string") fail("Paste text to continue.");
      if (source.length > MAX_INPUT) fail("Use up to 262,144 characters per run.");
      return check(transform(source));
    }, hint);
  }
  const text = (name, fn, hint = "Paste text here.") => add("Text", name, fn, hint);
  const dev = (name, fn, hint) => add("Developer", name, fn, hint);
  const data = (name, fn, hint) => add("Data", name, fn, hint);
  function lines(s) {
    const rows = s.split(/\r\n|[\r\n]/);
    if (!rows.at(-1)) rows.pop();
    if (rows.length > MAX_ROWS) fail("Use up to 10,000 lines at once.");
    return rows;
  }
  const rowsHint = "Paste one item per line.";
  const tokenize = s => s.match(/[\p{L}\p{N}][\p{M}\p{L}\p{N}]*(?:['’][\p{L}\p{N}][\p{M}\p{L}\p{N}]*)*/gu) || [];
  const terms = s => tokenize(s.replace(/([\p{Ll}\p{N}])(\p{Lu})/gu, "$1 $2")
    .replace(/(\p{Lu})(\p{Lu}\p{Ll})/gu, "$1 $2")).map(t => t.toLowerCase());
  const capital = word => word.replace(/^./u, c => c.toUpperCase());
  text("Word count", s => {
    const words = tokenize(s).length;
    return ["Words  " + words, "Characters (code points)  " + Array.from(s).length,
      "Without spaces  " + Array.from(s.replace(/\s+/gu, "")).length,
      "Lines  " + (s ? s.split(/\r\n|[\r\n]/).length : 0),
      "UTF-8 bytes  " + new TextEncoder().encode(s).length,
      "Reading time at 200 words/min  " + Math.ceil(words / 200) + " min"].join("\n");
  });
  text("Word frequency", s => {
    const counts = new Map();
    for (const word of tokenize(s.normalize("NFC").toLowerCase()))
      counts.set(word, (counts.get(word) || 0) + 1);
    return [...counts].sort((a,b) => b[1] - a[1]).map(([word,n]) => n + "\t" + word).join("\n");
  });
  text("Uppercase", s => s.toUpperCase());
  text("Lowercase", s => s.toLowerCase());
  text("Capitalize words", s => s.toLowerCase().replace(/\p{L}[\p{L}\p{M}'’]*/gu, capital));
  text("Sentence case", s => {
    let start = true, end = false, out = "";
    for (const c of s.toLowerCase()) {
      if (/\s/u.test(c)) {
        if (end || c === "\n" || c === "\r") start = true;
      } else if (/[.!?]/.test(c)) end = true;
      else if (/\p{L}/u.test(c)) {
        out += start ? c.toUpperCase() : c;
        start = end = false;
        continue;
      }
      out += c;
    }
    return out;
  }, "Lowercases text, including names, and capitalizes sentence starts.");
  text("Normalize whitespace", s => s.trim().replace(/\s+/gu, " "), "Combine all whitespace and line breaks into single spaces.");
  text("Trim each line", s => lines(s).map(line => line.trim()).join("\n"), rowsHint);
  text("Remove blank lines", s => lines(s).filter(line => line.trim()).join("\n"), rowsHint);
  text("Remove duplicate lines", s => [...new Set(lines(s))].join("\n"), "Keep the first exact match for each line.");
  text("Find duplicate lines", s => {
    const seen = new Set(), repeats = new Set();
    for (const line of lines(s)) {
      if (seen.has(line)) repeats.add(line);
      seen.add(line);
    }
    return [...repeats].join("\n");
  }, rowsHint);
  text("Sort lines naturally", s => {
    const collator = new Intl.Collator("en", {numeric:true, sensitivity:"base"});
    return lines(s).sort(collator.compare).join("\n");
  }, rowsHint);
  text("Reverse line order", s => lines(s).reverse().join("\n"), rowsHint);
  text("Number lines", s => lines(s).map((v,i) => (i+1) + ". " + v).join("\n"), rowsHint);
  text("Straighten smart quotes", s => s.replace(/[‘’‚‛]/g,"'").replace(/[“”„‟]/g,'"'));
  text("Normalize Unicode", s => s.normalize("NFC"), "Combine equivalent Unicode sequences using NFC.");
  text("URL slug", s => terms(s.normalize("NFKD").replace(/\p{M}+/gu,"")).join("-"), "Example: My Summer Trip 2026");
  dev("camelCase", s => terms(s).map((v,i) => i ? capital(v) : v).join(""), "Example: user profile ID");
  dev("PascalCase", s => terms(s).map(capital).join(""), "Example: user profile ID");
  dev("snake_case", s => terms(s).join("_"), "Example: userProfileID");
  dev("kebab-case", s => terms(s).join("-"), "Example: userProfileID");

  // Formatting only changes whitespace. Keep numeric literals and original string escapes intact.
  function jsonFormat(source, pretty) {
    try { JSON.parse(source); } catch { fail("Invalid JSON. Check quotes, brackets and commas."); }
    let depth = 0, quoted = false, escaped = false, result = "", last = "";
    const newline = () => pretty ? "\n" + "  ".repeat(depth) : "";
    for (const c of source) {
      if (quoted) {
        result += c;
        if (escaped) escaped = false;
        else if (c === "\\") escaped = true;
        else if (c === '"') quoted = false;
        continue;
      }
      if (/\s/.test(c)) continue;
      if (c === "}" || c === "]") {
        depth--;
        if (last !== "{" && last !== "[") result += newline();
      } else if (last === "{" || last === "[" || last === ",") result += newline();
      if (c === "{" || c === "[") {
        if (++depth > 128) fail("Use JSON with at most 128 levels of nesting.");
      }
      if (c === '"') quoted = true;
      result += c === ":" && pretty ? ": " : c;
      check(result);
      last = c;
    }
    return result;
  }
  dev("Format JSON", s => jsonFormat(s, true), '{"name":"Lanes","items":[1,2]}');
  dev("Minify JSON", s => jsonFormat(s, false), "Paste JSON. Preserve numeric precision and key order.");
  dev("Escape JSON string", s => JSON.stringify(s), "Escape text and include the surrounding quotes.");
  dev("Unescape JSON string", s => {
    let value;
    try { value = JSON.parse(s); } catch { fail("Paste a valid double-quoted JSON string."); }
    return typeof value === "string" ? value : fail("Expected a double-quoted string.");
  }, '"Line one\\nLine two"');
  dev("Encode URL component", s => encodeURIComponent(s), "Encode one value for use in a URL.");
  dev("Decode URL component", s => {
    try { return decodeURIComponent(s); } catch { fail("Invalid URL encoding or UTF-8."); }
  }, "red%20%26%20blue");
  dev("Inspect URL", s => {
    let u;
    try { u = new URL(s.trim()); } catch { fail("Paste an absolute URL including the scheme."); }
    return JSON.stringify({scheme:u.protocol.slice(0,-1),host:u.hostname,port:u.port,
      path:u.pathname,query:[...u.searchParams],fragment:u.hash.slice(1)}, null, 2);
  }, "https://example.com/path?size=2#start");
  dev("Query string to JSON", s => JSON.stringify([...new URLSearchParams(s.trim())], null, 2),
    "name=Sam&tag=one&tag=two");
  dev("Escape HTML", s => s.replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]),
    "Escape plain text for an HTML text node.");
  function decodeBytes(bytes) {
    try { return new TextDecoder("utf-8", {fatal:true,ignoreBOM:true}).decode(bytes); }
    catch { fail("These bytes do not contain valid UTF-8 text."); }
  }
  dev("Text to Base64", s => {
    const bytes = new TextEncoder().encode(s);
    let binary = "";
    for (let i=0;i<bytes.length;i+=8192) binary += String.fromCharCode(...bytes.subarray(i,i+8192));
    return btoa(binary);
  }, "Encode UTF-8 text as standard Base64.");
  dev("Base64 to text", s => {
    let binary;
    try { binary = atob(s); } catch { fail("Paste standard Base64 text."); }
    return decodeBytes(Uint8Array.from(binary, c => c.charCodeAt(0)));
  }, "SGVsbG8=");
  dev("Text to hex", s => Array.from(new TextEncoder().encode(s), v => v.toString(16).padStart(2,"0")).join(" "),
    "Show the UTF-8 bytes as hexadecimal.");
  dev("Hex to text", s => {
    const hex = s.replace(/\s/g, "");
    if (/[^\da-f]/i.test(hex) || hex.length % 2) fail("Use pairs of hexadecimal digits.");
    return decodeBytes(Uint8Array.from(hex.match(/../g) || [], v => parseInt(v,16)));
  }, "48 65 6c 6c 6f");
  dev("Unix seconds to UTC", s => {
    if (!/^-?\d{1,13}(?:\.\d{1,3})?$/.test(s.trim())) fail("Enter Unix seconds, with up to three decimal places.");
    const time = new Date(Math.round(Number(s) * 1000));
    return Number.isFinite(time.getTime()) ? time.toISOString() : fail("Date outside supported range.");
  }, "1700000000");
  dev("Integer base converter", s => {
    const v = s.trim();
    if (v.length > 1024 || !/^(?:-?\d+|0x[0-9a-f]+|0b[01]+|0o[0-7]+)$/i.test(v))
      fail("Enter a decimal integer or use 0x, 0b or 0o prefixes.");
    const n = BigInt(v);
    return ["Decimal  " + n, "Binary  " + n.toString(2), "Octal  " + n.toString(8), "Hex  " + n.toString(16)].join("\n");
  }, "255 or 0xff");

  // Quoted delimiters and embedded line breaks are data. Reject malformed rows.
  function table(source, separator) {
    const s = source.replace(/^\uFEFF/,""), rows = [];
    let row = [], field = "", quoted = false, closed = false;
    function cell() {
      if (row.length >= 512) fail("Use up to 512 columns.");
      row.push(field);
      field = "";
      closed = false;
    }
    function finish() {
      cell();
      if (rows.length >= MAX_ROWS) fail("Use up to 10,000 rows.");
      if (rows.length && row.length !== rows[0].length)
        fail("Check the column count in row " + (rows.length + 1) + ".");
      rows.push(row);
      row = [];
    }
    for (let i=0; i<s.length; i++) {
      const c = s[i];
      if (quoted) {
        if (c !== '"') field += c;
        else if (s[i+1] === '"') { field += '"'; i++; }
        else { quoted = false; closed = true; }
      } else if (c === separator) cell();
      else if (c === "\n" || c === "\r") {
        if (c === "\r" && s[i+1] === "\n") i++;
        finish();
      } else if (closed) fail("Unexpected character after a quoted field.");
      else if (c === '"') {
        if (field) fail("Quote the entire field when it contains double quotes.");
        quoted = true;
      } else field += c;
    }
    if (quoted) fail("Close the last quoted field.");
    if (row.length || field || closed) finish();
    if (!rows.length) fail("Paste a table first.");
    return rows;
  }
  function delimited(rows, separator) {
    function format(value) {
      const s = String(value ?? "");
      return s.includes(separator) || /["\r\n]/.test(s) ? '"' + s.replace(/"/g,'""') + '"' : s;
    }
    return rows.map(row => row.map(format).join(separator)).join("\r\n");
  }
  function records(s, separator) {
    const [keys, ...rows] = table(s, separator);
    if (keys.some(k => !k.trim()) || new Set(keys).size !== keys.length)
      fail("Each column needs a distinct, non-empty header.");
    let out = "[";
    for (const values of rows) {
      const record = Object.fromEntries(keys.map((k,i) => [k,values[i]]));
      out += (out.length > 1 ? ",\n" : "\n") + JSON.stringify(record);
      check(out);
    }
    return out+"\n]";
  }
  const csvHint = 'name,score\nAda,9\nLin,10';
  data("CSV to JSON", s => records(s, ","), csvHint);
  data("TSV to JSON", s => records(s, "\t"), "Paste a tab-separated table with unique headers.");
  data("CSV to TSV", s => delimited(table(s,","),"\t"), csvHint);
  data("TSV to CSV", s => delimited(table(s,"\t"),","), "Paste a tab-separated table.");
  data("Transpose CSV", s => {
    const rows = table(s,",");
    return delimited(rows[0].map((_,i) => rows.map(row => row[i])),",");
  }, csvHint);
  data("CSV to Markdown table", s => {
    const [first,...rows] = table(s,",");
    const format = row => "| " + row.map(v => v.replace(/&/g,"&amp;").replace(/</g,"&lt;")
      .replace(/\\/g,"\\\\").replace(/\|/g,"\\|").replace(/\r\n?|\n/g,"<br>")).join(" | ") + " |";
    return [format(first),format(first.map(() => "---")),...rows.map(format)].join("\n");
  }, csvHint);
  data("JSON to CSV", s => {
    let rows;
    try { rows = JSON.parse(s); } catch { fail("Paste a JSON array of flat records."); }
    if (!Array.isArray(rows) || !rows.length || rows.length > MAX_ROWS)
      fail("Provide an array of 1 to 10,000 records.");
    const keys = new Set();
    for (const row of rows) {
      if (row === null || Array.isArray(row) || typeof row !== "object") fail("Each row must be an object.");
      for (const [k,v] of Object.entries(row)) {
        if (v !== null && typeof v === "object") fail("Nested arrays and objects need flattening first.");
        if (typeof v === "number" && (!Number.isFinite(v) || (Number.isInteger(v) && !Number.isSafeInteger(v))))
          fail("Use quoted strings for large numbers to preserve precision.");
        keys.add(k);
      }
    }
    if (!keys.size || keys.size > 512 || keys.size * rows.length > 150000)
      fail("Use 1 to 512 columns and at most 150,000 cells.");
    const cols = [...keys];
    return delimited([cols,...rows.map(row => cols.map(k => Object.hasOwn(row,k) ? row[k] : ""))], ",");
  }, '[{"name":"Ada","score":9},{"name":"Lin","score":10}]');
  data("JSON Lines to array", s => {
    const items = lines(s).filter(line => line.trim()).map(line => jsonFormat(line,false));
    return "[\n" + items.join(",\n") + "\n]";
  }, '{"name":"Ada"}\n{"name":"Lin"}');
  function numbers(s) {
    const input = s.trim();
    if (!input) fail("Enter numbers separated by spaces or commas.");
    const parts = input.split(/[\s,]+/);
    if (parts.length > 50000) fail("Use up to 50,000 values.");
    return parts.map(p => {
      const n = Number(p);
      if (!/^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(p) || !Number.isFinite(n))
        fail("Use finite numbers with a decimal point and spaces or commas between values.");
      return n;
    });
  }
  data("Number summary", s => {
    const values = numbers(s).sort((a,b)=>a-b);
    const n = values.length, mid = Math.floor(n/2), sum = values.reduce((t,v) => t+v,0);
    if (!Number.isFinite(sum)) fail("Total is too large.");
    const median = n%2 ? values[mid] : values[mid-1]/2 + values[mid]/2;
    return ["Count  " + n, "Sum  " + sum, "Mean  " + sum/n, "Median  " + median,
      "Minimum  " + values[0], "Maximum  " + values.at(-1)].join("\n");
  }, "10, 15, 20, 25");
  data("Sort numbers", s => numbers(s).sort((a,b)=>a-b).join("\n"), "10, -3, 20, 1");
  globalThis.lanesTableHelpers = Object.freeze({ table, delimited, jsonFormat, check, lines, add });
})();
