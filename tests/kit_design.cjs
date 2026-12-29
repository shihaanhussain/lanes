"use strict";
const vm=require("node:vm"),fs=require("node:fs"),path=require("node:path"),assert=require("node:assert/strict");
const tools=new Map();
vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../web/kit_design.js"),"utf8"),{
  register(category,name,operation,hint){
    assert.equal(category,"Design");
    assert.ok(!tools.has(name));
    const example=hint.split("\n").at(-1);
    assert.doesNotMatch(operation(example),/undefined|NaN|Infinity/);
    assert.throws(()=>operation(""));
    assert.throws(()=>operation("0".repeat(1025)));
    tools.set(name,operation);
  }
});
const test=(name,input,expected,invalid)=>{
  const f=tools.get(name);
  if(typeof expected==="string")assert.equal(f(input),expected);
  else assert.match(f(input),expected);
  assert.throws(()=>f(invalid),undefined,name);
};
test("Hex to RGB and HSL","f0f","#FF00FF\nrgb(255 0 255)\nhsl(300 100% 50%)","red");
assert.equal(tools.get("Hex to RGB and HSL")("#fff"),"#FFFFFF\nrgb(255 255 255)\nhsl(0 0% 100%)");
assert.match(tools.get("Hex to RGB and HSL")("00ff00"),/120 100% 50%/);
test("CSS box shadow","0 8 25 -4 #FFF 22","box-shadow: 0px 8px 25px -4px rgb(255 255 255 / 22%);","1 1 -1 0 fff 89");
test("CSS text shadow","-1 1 3 000 0","text-shadow: -1px 1px 3px rgb(0 0 0 / 0%);","0 1 2 #00ff00 105");
test("CSS corner radii","1 2 3 2","border-radius: 1px 2px 3px;","1 -2 3 4");
assert.equal(tools.get("CSS corner radii")("1 1 1 1"),"border-radius: 1px;");
assert.equal(tools.get("CSS corner radii")("1 2 1 2"),"border-radius: 1px 2px;");
assert.equal(tools.get("CSS corner radii")("1 2 3 4"),"border-radius: 1px 2px 3px 4px;");
test("CSS type scale","16 1.25 2","--type-0: 16px;\n--type-1: 20px;\n--type-2: 25px;","16 1.2 2.5");
test("CSS spacing scale","2.5 2","--space-1: 2.5px;\n--space-2: 5px;","1 1000");
test("CSS glass panel","#ffe 20 3 8",/backdrop-filter: blur\(3px\);/,"fff; 20 3 8");
test("CSS dot pattern","fff 000 4 10",/circle, #000000 2px, transparent 2px/,"fff 000 12 5");
test("CSS clamp generator","2 12 400 1400","clamp(2px, -2px + 1vw, 12px)","2 12 700 700");
test("Responsive font size","16 24 400 1200 16","font-size: clamp(1rem, 0.75rem + 1vw, 1.5rem);","22 14 400 1200 16");
test("Pixels to rem","-24 16","-1.5rem","10 0");
test("Viewport units","60 1200 600","5vw\n10vh\n10vmin\n5vmax","1 0 1");
test("Column grid","1200 12 16 24",/^\/\* Column width 81\.333333px \*\/\ndisplay: grid;/,"32 4 10 1");
test("Golden ratio split","100","Long section 61.803399px\nShort section 38.196601px","-1");
assert.equal(tools.size,14);
console.log("PASS 14 design tools, all hint examples, CSS output, numeric accuracy, bounds and malformed input");
