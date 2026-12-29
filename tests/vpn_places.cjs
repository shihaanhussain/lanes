"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs"), path = require("node:path"), vm = require("node:vm");
const context = {window: {}};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../web/vpn_places.js"), "utf8"), context);
const { list, guess, search } = context.window.VpnPlaces;
assert.equal(list.length, 249);
assert.equal(new Set(list.map(x => x.code)).size, 249);
assert.ok(Object.isFrozen(list));
const counts = {};
for (const place of list) {
  const {code, name, region} = place;
  assert.ok(Object.isFrozen(place));
  assert.match(code, /^[A-Z]{2}$/);
  assert.ok(name && name !== code);
  assert.equal(search(code.toLowerCase())[0].code, code);
  assert.equal(search(name)[0].code, code);
  assert.equal(guess(name), code);
  counts[region] = (counts[region] || 0) + 1;
}
assert.deepEqual(counts, {Africa:60, Americas:57, Antarctica:1, Asia:51, Europe:51, Oceania:29});
assert.equal(search("").length, 249);
assert.equal(search("not-a-place").length, 0);
for (const [q, code] of Object.entries({
  " U.K. ": "GB", usa:"US", "Holland":"NL", "UAE":"AE", "Türkiye":"TR", "Turkiye":"TR",
  "ivory coast":"CI", "Côte d'Ivoire":"CI", "Brasil":"BR", "대한민국":"KR", "日本":"JP",
  "Deutschland":"DE", "España":"ES", "香港":"HK", "Macau":"MO", "Viet Nam":"VN"
})) assert.equal(search(q)[0]?.code, code, q);
for (const [profile, code] of Object.entries({
  "Japan - Tokyo 01":"JP", "Test (U n i t e d States)":"", "Test (United States)":"US",
  "Provider • South Korea":"KR", "United Kingdom – London":"GB", "United States of America":"US",
  "South Sudan":"SS", "Papua New Guinea":"PG", "Hong Kong SAR China":"HK",
  "Democratic Republic of the Congo":"CD", "Germany or Finland":"", "INDIA-NA":"IN",
  "Indiana":"", "GuineaPig":"", "us-1":"", "IN":"", "USA":"", "Australia.vpn.example":"",
  "London":"", "New York":"", "United States / United Kingdom":"", "Work":"", "":""
})) assert.equal(guess(profile), code, profile);
assert.equal(guess(null),"");
console.log("PASS 249 country and territory labels, six regions, search aliases and explicit name matching");
