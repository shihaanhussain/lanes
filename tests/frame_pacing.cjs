const assert=require("node:assert/strict");
const {analyse,valid}=require("../web/frame_pacing.js");
const row={frames:10000,seconds:100,pacing:{met:{"144":9700,"90":9900,"60":9950},long:3,p50:6,p95:6.5,p99:9.1}};
const a=analyse(row,144);
assert.equal(a.budget,1000/144);
assert.equal(a.hit,97);
assert.equal(a.misses,300);
assert.equal(a.hitches,1.8);
assert.equal(a.sustained,90);
assert.equal(analyse({...row,seconds:59},60).sustained,null);
assert.equal(analyse(row,999),null);
assert.equal(analyse({frames:10},60),null);
for(const prop of [{long:-1},{p99:3},{met:{60:10001}},{met:{60:10,90:20}},{met:{oops:0}},{met:{}}])
  assert(!valid({...row,pacing:{...row.pacing,...prop}}));
console.log("PASS frame budgets, comparison rates, sample duration, invalid sessions")
