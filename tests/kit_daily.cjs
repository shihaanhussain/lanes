'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const tools = new Map();
const groups = new Map();
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../web/kit_daily.js'), 'utf8'), {
  URL, TextEncoder,
  register(group, title, fn, hint) {
    assert.ok(['Business','Utilities','Social'].includes(group));
    assert.equal(tools.has(title), false);
    assert.ok(hint.length > 0);
    tools.set(title, fn);
    groups.set(group, (groups.get(group) || 0) + 1);
  }
});
const good = [
  ['Percentage change','100 125','Change 25\nPercentage change 25%'],
  ['Percentage of total','25 200','12.5%'],
  ['Discount calculator','80 25','Final price 60\nSavings 20'],
  ['Margin and markup','80 100','Gross profit 20\nMargin 20%\nMarkup 25%'],
  ['Break-even units','0.3 0.1 0.2','3 units'],
  ['Break-even units','1000 8 20','84 units'],
  ['Unit price comparison','4 2\r\n9 10','Option 2 — 0.9 per unit\nOption 1 — 2 per unit'],
  ['Weighted average','80 2\n100 3','92'],
  ['Goal progress','12 10','120% complete\nRemaining 0'],
  ['Campaign metrics','50 2000 100 5','Cost per 1,000 impressions 25\nClick-through rate 5%\nCost per click 0.5\nConversions per click 5%\nCost per conversion 10'],
  ['Billable hours','2:30 40\n1:15 20','Total hours 3.75\nAmount 125'],
  ['Length converter','1 mi km','1.609344 km'],
  ['Area converter','1 acre ft2','43560 ft2'],
  ['Mass converter','1 lb oz','16 oz'],
  ['Volume converter','2 USgal L','7.570823568 L'],
  ['Speed converter','60 mph km/h','96.56064 km/h'],
  ['Time converter','90 min h','1.5 h'],
  ['Storage converter','1 GiB MiB','1024 MiB'],
  ['Bandwidth converter','100 Mbps MB/s','12.5 MB/s'],
  ['Temperature converter','32 F C','0 C'],
  ['Temperature converter','-40 C F','-40 F'],
  ['Download time','4 100','0h 5m 20s at constant speed'],
  ['Days between dates','2024-02-28 2024-03-01','2 days'],
  ['Add days to date','2026-12-31 7','2027-01-07'],
  ['Add days to date','2024-03-01 -1','2024-02-29'],
  ['Aspect ratio','1920 1080','16:9'],
  ['Resize proportionally','1920 1080 1280','1280 × 720'],
  ['Campaign link builder','https://example.org/?id=1#top\r\nsocial\r\nfeed\r\nNew year','https://example.org/?id=1&utm_source=social&utm_medium=feed&utm_campaign=New+year#top'],
  ['Clean tracking links','https://example.org/?id=1&uTM_source=s&fbclid=2#top','https://example.org/?id=1#top'],
  ['Hashtags from phrases','PC gaming, #local AI, pcgaming\n春天','#PCgaming #localAI #春天'],
  ['Extract hashtags','Using #Java and #java #香水','#Java #香水'],
  ['Extract mentions','a@b.io @alice.fox @bob @Bob!','@alice.fox\n@bob'],
  ['Caption length','👑','Grapheme clusters 1\nUnicode code points 1\nUTF-16 units 2\nUTF-8 bytes 4'],
  ['Split post into chunks','9\r\nA quick brown fox','A quick\n\nbrown fox'],
  ['Spoken script duration','120\nOne two three four','4 words\nAbout 0m 2s']
];
for (const [title, data, expected] of good) assert.equal(tools.get(title)(data), expected, title);
assert.equal(new Set(good.map(r => r[0])).size, tools.size);
assert.equal(tools.size, 32);
assert.match(tools.get('Campaign metrics')('100 4000 0 0'), /Cost per click N\/A/);
for (const fn of tools.values()) {
  assert.throws(() => fn('   '));
  assert.throws(() => fn('x'.repeat(250001)));
}
const bad = [
  ['Percentage change','0 4'], ['Percentage of total','4 0'], ['Discount calculator','5 200'],
  ['Margin and markup','a b'], ['Break-even units','2 2 2'], ['Break-even units','1.234 1 2'],
  ['Weighted average','4 0'], ['Campaign metrics','1 4 -2 0'], ['Billable hours','0:64 5'],
  ['Length converter','1 m constructor'], ['Length converter','Infinity m km'],
  ['Storage converter','1 mb B'], ['Download time','2 0'], ['Temperature converter','-1 K F'],
  ['Days between dates','2023-02-29 2023-03-02'], ['Add days to date','2026-09-13 0.5'],
  ['Aspect ratio','1280 0'], ['Campaign link builder','javascript:alert()\na\nb\nc'],
  ['Clean tracking links','https://user:pass@example.org/'], ['Clean tracking links','file:///a'],
  ['Split post into chunks','6\nverylongword'], ['Spoken script duration','0\na']
];
for (const [title, input] of bad) assert.throws(() => tools.get(title)(input), undefined, title);
console.log('PASS', Object.fromEntries(groups), good.length, 'positive cases,', bad.length, 'invalid cases and input limits');
