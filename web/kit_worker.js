"use strict";
// Only this local, short-lived worker imports the tool implementations.
const catalog = [];
const modules = {
  text: ["kit_text.js","kit_tables.js"],
  region: ["kit_text.js","kit_region.js"],
  design: ["kit_design.js"],
  developer: ["kit_dev.js"],
  writing: ["kit_writing.js"],
  everyday: ["kit_daily.js"],
  documents: ["kit_docs.js"],
  additions: ["kit_extra.js"],
  files: ["kit_files.js","kit_photo.js"]
};
let group="core";
function register(category, name, run, hint = "", accept = "") {
  catalog.push({group, category, name, run, hint, accept});
}

register("Security", "Random password", input => {
  const size = Number(input.trim() || 24);
  if (!Number.isInteger(size) || size < 16 || size > 128) throw Error("Choose 16 to 128 characters.");
  const alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
  return Array.from(crypto.getRandomValues(new Uint8Array(size)), n=>alphabet[n & 63]).join("");
}, "Length in characters, 16 to 128. Leave empty for 24. Clear the result after use.");
register("Security", "Random identifiers", input => {
  const count = Number(input.trim() || 1);
  if (!Number.isInteger(count) || count < 1 || count > 1000) throw Error("Choose 1 to 1,000 identifiers.");
  return Array.from({length:count},()=>crypto.randomUUID()).join("\n");
}, "Number of random UUIDs to generate, up to 1,000.");
// Native jobs accept an explicitly selected PDF. The worker only lists them.
for (const [operation,name,help] of [
  ["inspect","Inspect PDF metadata and page sizes","See document details, dimensions and orientation."],
  ["select","Extract and reorder PDF pages","Enter page numbers or ranges in the desired order, e.g. 4, 3-1, 2."],
  ["exclude","Delete PDF pages","Enter pages to omit from a new copy, e.g. 2, 5-7."],
  ["duplicate","Duplicate PDF pages","Enter pages to repeat immediately, e.g. 1, 3-4."],
  ["reverse","Reverse PDF pages","Reverse the page order."],
  ["odd","Extract odd PDF pages","Keep pages 1, 3, 5 and so on."],
  ["even","Extract even PDF pages","Keep pages 2, 4, 6 and so on."],
  ["rotate","Rotate PDF pages","Enter 90, 180 or 270 degrees clockwise."],
  ["compress","Compress PDF","Compress page streams without resampling images. A smaller copy may not be possible."],
  ["numbers","Add PDF page numbers","Add page numbers at the bottom centre. Check for overlap."],
  ["booklet","Print a PDF booklet","Enter A4 (default) or Letter. Print landscape, double-sided, flip on short edge, then fold the stack. Pads with blank pages. Flatten links and annotations first."],
  ["watermark","Watermark PDF","Enter up to 60 printable ASCII characters. This overlays text in the centre and does not redact content."]
]) catalog.push({group:"nativePdf",category:"PDF",name,operation,accept:".pdf",
   hint:help+" Up to 8 MiB and 400 pages."+ (operation==="inspect"?"":" Plain documents only. Page copies may lose bookmarks and other interactive features.")});
onmessage = async ({data}) => {
  try {
    // The metadata pass loads once when opened. Each subsequent job imports
    // only the selected family. The host terminates this worker after one run.
    const loaded = new Set();
    for (const [key,sources] of Object.entries(modules)) {
      if (data.list || data.group===key) {
        group=key;
        const files=sources.filter(file=>!loaded.has(file));
        importScripts(...files);
        files.forEach(file=>loaded.add(file));
      }
    }
    if (data.list) return postMessage({list:catalog.map(({run,...meta},id)=>({...meta,id}))});
    const tool = catalog.find(t=>t.group===data.group && t.name===data.name && t.category===data.category);
    if (tool?.operation) throw Error(data.file?"Use the desktop PDF tool.":"Choose a file first.");
    if (!tool || typeof tool.run!=="function") throw Error("Select a tool.");
    if (data.text.length>262144) throw Error("Limit input to 262,144 characters.");
    if (tool.accept && !data.file) throw Error("Choose a file first.");
    if (data.file && data.file.size>64*1024*1024) throw Error("Choose a file up to 64 MiB.");
    const result=await tool.run(data.text,data.file);
    if (typeof result==="string" && result.length<=1048576) postMessage({text:result});
    else if (result?.blob instanceof Blob && result.blob.size<=64*1024*1024) postMessage({blob:result.blob,name:result.name});
    else throw Error("Result too large. Try a smaller input.");
  } catch(e) {postMessage({error:String(e.message || "Check your input.").slice(0,350)});}
};
