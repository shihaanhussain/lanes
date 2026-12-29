const assert = require("node:assert/strict");
const {period,records} = require("../web/productivity.js");
const rule={enabled:true,light:"07:00",dark:"19:00"};
for(const [hour,minute,expected] of [[6,59,"dark"],[7,0,"light"],[18,59,"light"],[19,0,"dark"],[0,0,"dark"]]){
  const date=new Date(2026,0,1,hour,minute);
  assert.equal(period(rule,date),expected);
  assert.notEqual(period({...rule,light:"19:00",dark:"07:00"},date),expected);
}
for(const invalid of [null,{}, {...rule,light:"24:00"}, {...rule,dark:"07:00"}, {...rule,enabled:false}])assert.equal(period(invalid),null);
const row={key:"sig",text:"Line 1\nLine 2"};
assert.deepEqual(records([null,{},row,{...row,text:" "},{...row,key:"a".repeat(49)}]),[row]);
assert.equal(records(Array(101).fill(row)).length,100);
console.log("PASS daily schedule boundaries, overnight schedules, shortcuts and storage limits");
