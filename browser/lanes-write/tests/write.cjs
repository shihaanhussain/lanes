"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs"), vm = require("node:vm"), path = require("node:path");
const read = name=>fs.readFileSync(path.join(__dirname,"..",name),"utf8");
const manifest = JSON.parse(read("manifest.json"));
assert.deepEqual(manifest.permissions,["activeTab","scripting"]);
assert.equal(manifest.manifest_version,3);
assert.equal(manifest.action.default_popup,"index.html");
for(const key of ["host_permissions","optional_host_permissions","background","content_scripts"]) assert(!manifest[key]);
const window = {};
vm.runInNewContext(read("review.js"),{window});
const {review}=window.LanesReview;
function apply(text,opts){
  const edits=review(text,opts);
  let pos=0,result="";
  for(const e of edits){
    assert(e.start>=pos && e.end>e.start && e.end<=text.length);
    assert.equal(e.original,text.slice(e.start,e.end));
    assert(e.category && e.reason && typeof e.replacement==="string");
    result+=text.slice(pos,e.start)+e.replacement;
    pos=e.end;
  }
  return result+text.slice(pos);
}
assert.equal(apply("teh teh colour is is nice ,thanks!"),"The colour is nice, thanks!");
assert.equal(apply("he are here. i dont know why."),"He is here. I don't know why.");
assert.equal(apply("she have arrived. they should of called."),"She has arrived. They should have called.");
assert.equal(apply("um, teh teh colour is is nice ,thanks!",{spoken:true,region:"us"}),"The color is nice, thanks!");
assert.equal(apply("Um, I uh need  help.",{spoken:true}),"I need help.");
assert.equal(apply("Um, I uh need help."),"Um, I uh need help.");
assert.equal(apply("i am ready to assist.",{action:"casual"}),"I'm ready to help.");
assert.equal(apply("i'm sure we can't.",{action:"formal"}),"I am sure we cannot.");
assert.equal(apply("Please let me know if you need help. Get in touch with us.",{action:"formal"}),
  "Please inform me if you require assistance. Contact us.");
assert.equal(apply("Please inform me if you require assistance. Do not hesitate to call.",{action:"casual"}),
  "Let me know if you need help. Feel free to call.");
assert.equal(apply("👩‍💻 I’ve sent it. She hasn’t replied. They weren’t ready.",{action:"formal"}),
  "👩‍💻 I have sent it. She has not replied. They were not ready.");
assert.equal(apply("I have sent it. She has not replied. We will not wait.",{action:"casual"}),
  "I've sent it. She hasn't replied. We won't wait.");
assert.equal(apply("We have already written back. I am not sure.",{action:"casual"}),
  "We've already written back. I'm not sure.");
assert.equal(apply("Please do not hesitate to call at your earliest convenience.",{action:"casual"}),
  "Please feel free to call when you can.");
for (const [action, samples] of [
  ["formal", ["Haven't we met?", "Wasn’t she there?", "I aren't ready.", "They wasn't sure.",
    "If you need help desk staff, call us.", "Please let me know-how.", "She haven't answered.",
    "He hasn't've called.", "Can you let me know soon?", "I’m\u0301 here."]],
  ["casual", ["I have a car.", "We have to go.", "They have time.", "You have left luggage.",
    "Is not he ready?", "She do not agree.", "We has not replied.", "I are not sure.",
    "They was not ready.", "We are but visitors.", "I will if you do.",
    "I do not hesitate to recommend her.", "I thank you.", "She made an assist.",
    "The note says “Please inform me”."]],
]) for(const text of samples) assert.equal(review(text,{action}).filter(e=>e.category==="Style").length,0,text);
for(const [draft,fixed] of [
  ["Does she knows the answer?", "Does she know the answer?"],
  ["Why doesn’t he goes home?", "Why doesn’t he go home?"],
  ["Did they already took it?", "Did they already take it?"],
  ["Will you came back?", "Will you come back?"],
  ["I did not knew. We did went.", "I did not know. We did go."],
  ["He doesn't likes rain.", "He doesn't like rain."],
  ["She can’t speaks French.", "She can’t speak French."],
  ["It should has worked.", "It should have worked."],
  ["They would never chose that.", "They would never choose that."],
  ["We cannot does it.", "We cannot do it."],
  ["😀 Done.\r\nThey can wrote.", "😀 Done.\r\nThey can write."],
  ["She aren’t late. We isn’t either.", "She isn’t late. We aren’t either."],
  ["They hasn't gone.", "They haven't gone."],
  ["It haven’t been easy.", "It hasn’t been easy."],
  ["I isn't sure.", "I am not sure."],
  ["You wasn't ready.", "You weren't ready."],
]){
  assert.equal(apply(draft),fixed);
  assert.equal(apply(fixed),fixed);
}
assert.equal(apply("She aren’t late.",{action:"formal"}),"She isn’t late.");
assert.equal(apply("She can’t speaks French.",{action:"formal"}),"She cannot speak French.");
assert.equal(apply("Um, she doesn’t wants this.",{spoken:true}),"She doesn’t want this.");
for(const text of [
  "Did you saw the board?", "Can we saw it in half?",
  "The work he did went well.", "The work she does has value.",
  "What I sent you wasn't a draft.", "The car I had ran well.",
  "She and I aren't late.", "If he weren't here, I would leave.",
  "Did he have time?", "Does she have any questions?",
  "Should we have gone?", "He must have taken it.",
  "Did you ever see it?", "She can read.", "Can you help?",
  "We do works of art.", "He can fish.", "I can can fruit.",
  "Does she knows-how?", "She can wrote\u0301.", "I can GOES.",
  "HE CAN GOES.", "We can took_notes.", "He wrote “Does she knows?”",
  "Call https://example.net/does-she-knows"
])assert.equal(apply(text),text);
assert.equal(apply("make sure it fits.",{action:"polish"}),"Ensure it fits.");
assert.equal(apply("in order to help, call on a daily basis.",{action:"shorten"}),"To help, call daily.");
assert.equal(apply("My favorite color.",{region:"gb"}),"My favourite colour.");
assert.equal(apply("Color Gray and the Honor Society.",{region:"gb"}),"Color Gray and the Honor Society.");
assert.equal(apply("The Labour Party and COLOUR.",{region:"us"}),"The Labour Party and COLOUR.");
for(const region of ["us","gb"]){
  const unchanged="We organize, recognise, apologize, organise, recognize and apologise.";
  assert.equal(apply(unchanged,{region}),unchanged);
}
const us="My neighborhood favors colorful flavors, honorable labor and behavioral humor.";
const gb="My neighbourhood favours colourful flavours, honourable labour and behavioural humour.";
assert.equal(apply(us,{region:"gb"}),gb);
assert.equal(apply(gb,{region:"us"}),us);
assert.equal(apply("My favourite colour.",{region:"keep"}),"My favourite colour.");
const indented="🍏 Done.\r\n\tThe options isn't clear.";
assert.equal(apply(indented),indented); // The popup treats tab-indented lines as code.
for(const text of ["We parked by the curb\r\nbit display at the horse show.",
    "We parked by the curb... bit display at the horse show."]){
  assert(!review(text,{region:"gb"}).some(edit=>edit.category==="Regional"),text);
}
assert.equal(review("🍏 teh")[0].start,3);
const boundary="🍏".repeat(17998)+" teh";
assert.equal(boundary.length,36000);
assert.equal(apply(boundary),"🍏".repeat(17998)+" the");
assert.equal(review("teh ".repeat(20000)).length,0);
assert.equal(review("teh. ".repeat(900)).length,500);
for(const [text,expected,action="check",spoken=false,region="keep"] of
    JSON.parse(read("../../tests/write_examples.json"))){
  assert.equal(apply(text,{action,spoken,region}),expected,text);
}
assert.equal(apply("Um, uh, maybe three.",{spoken:true}),"Maybe three.");
const tick=String.fromCharCode(96);
for (const s of ['"teh colour"',"'don't change teh colour'",'“teh colour”','‘don’t change teh colour’',
    'https://example.org/teh?color=teh','www.example.com/teh','teh@example.com',
    '[teh](./teh)','const foo = teh;','> teh teh',tick+'teh'+tick,
    tick.repeat(3)+'js\nteh colour\n'+tick.repeat(3),'foo_bar(teh)']){
  assert.equal(apply(s,{region:"us",spoken:true,action:"formal"}),s);
}
assert.equal(apply('Read "teh" and teh.'),'Read "teh" and the.');
for(const text of ["What did he do?", "She and he are late.", "They made it do tricks.",
    "He should of course go.", "Use i.e. here.", "Don’t you think?", "I give thanks.",
    "The ER doctor arrived.", "Here we are.", "What I sent you was correct.", "I had had enough.",
    "/home/teh/recieve.txt", String.raw`\\host\teh\recieve`, "teh.ca/recieve", "@teh", "#recieve",
    "[teh](./teh(with)recieve)", "configure(teh,fn(a))", "<code>teh</code>", "éhe are", "teh\u0301",
    "Do not.", "These are very very good.", "We can can tomatoes.", "I am.", "I said I am."]){
  for(const action of ["check","formal","casual","polish","shorten"])
    assert.equal(apply(text,{action,spoken:true}),text,action+" "+text);
}
assert.equal(apply("She don’t agree.",{action:"formal"}),"She doesn’t agree.");
assert.equal(apply("i has recieved the the mesage , thanks!"),"I have received the message, thanks!");
assert.equal(apply("I didn't went to teh shop."),"I didn't go to the shop.");
assert.equal(apply("Um, we should, uh, begin.",{spoken:true}),"We should begin.");
assert.equal(apply("See /home/teh and teh report."),"See /home/teh and the report.");
console.log("PASS review rules, styles, regions, protected spans, offsets and limits");

(async()=>{
  let calls=0, reads=0, unsafe=false, intersects=false, collapsed=false, denied=false;
  let selected="Selected text";
  const document={};
  const element={nodeType:1,getRootNode:()=>document,closest:()=>null,querySelectorAll:()=>[{}]};
  document.activeElement={...element,closest:s=>unsafe && s.includes("input")};
  document.getSelection=()=>({rangeCount:1,isCollapsed:collapsed,toString(){reads++;return selected;},
    getRangeAt:()=>({startContainer:element,endContainer:element,commonAncestorContainer:element,intersectsNode:()=>intersects})});
  const chrome={tabs:{query:async()=>{calls++;return [{id:8}];}},scripting:{executeScript:async({target,func})=>{
    assert.equal(JSON.stringify(target),'{"tabId":8}');
    if(denied)throw Error("Browser restriction");
    const result=vm.runInNewContext("("+func.toString()+")()",{document});
    return [{frameId:0,result}];
  }}};
  vm.runInNewContext(read("selection.js"),{window,chrome});
  assert.equal(calls,0);
  const {selectedText}=window.LanesSelection;
  assert.equal(await selectedText(),"Selected text");
  unsafe=true;assert.equal(await selectedText(),"");unsafe=false;
  intersects=true;assert.equal(await selectedText(),"");intersects=false;
  collapsed=true;assert.equal(await selectedText(),"");collapsed=false;
  element.isContentEditable=true;assert.equal(await selectedText(),"");element.isContentEditable=false;
  assert.equal(reads,1);
  selected="🍏".repeat(18000);
  assert.equal(await selectedText(),selected);
  selected+="a";
  assert.equal(await selectedText(),"");
  selected="x".repeat(35998)+"\r\nb";
  assert.equal(await selectedText(),"x".repeat(35998)+"\nb");
  selected="\r\n".repeat(36000);
  assert.equal(await selectedText(),"\n".repeat(36000));
  selected+="x";
  assert.equal(await selectedText(),"");
  denied=true;assert.equal(await selectedText(),"");
  assert.equal(reads,6);
  console.log("PASS no automatic read, top frame, private selection guards and restricted pages");
})().catch(e=>{console.error(e);process.exitCode=1;});

for (const [typo, correction] of Object.entries(JSON.parse(read("../../tests/write_spelling.json")))){
  assert.equal(apply("Check "+typo+"."), "Check "+correction+".");
  assert.equal(apply("Check "+correction+"."), "Check "+correction+".");
  assert.equal(apply("Check "+typo+"@example.org."), "Check "+typo+"@example.org.");
}
console.log("PASS shared spelling, corrected text and email guards");
