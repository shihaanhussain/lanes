'use strict';
const vm = require('node:vm');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const tools = new Map();
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../web/kit_docs.js'), 'utf8'), {
  Blob,
  register(group, name, run, hint) {
    assert.equal(group, 'PDF');
    assert.ok(!tools.has(name));
    tools.set(name, {run, example: hint.slice(hint.indexOf('\n') + 1)});
  }
});
const run = (name, input) => tools.get(name).run(input);
async function validate({blob, name}, pages) {
  assert.ok(blob instanceof Blob);
  assert.equal(blob.type, 'application/pdf');
  assert.match(name, /^[a-z-]+\.pdf$/);
  const raw = await blob.text();
  assert.equal(raw.length, blob.size);
  assert.ok(raw.startsWith('%PDF-1.4\n'));
  const position = Number(raw.match(/startxref\n(\d+)\n%%EOF\n$/)[1]);
  const [xref, count, free, ...entries] = raw.slice(position).split('\n');
  assert.equal(xref, 'xref');
  assert.equal(count, '0 ' + (pages * 2 + 6));
  assert.equal(free, '0000000000 65535 f ');
  assert.equal(entries[pages * 2 + 5], 'trailer');
  for (let i = 0; i < pages * 2 + 5; i++) {
    assert.match(entries[i], /^\d{10} 00000 n $/);
    const offset = Number(entries[i].slice(0, 10));
    assert.ok(raw.slice(offset).startsWith((i + 1) + ' 0 obj\n'));
  }
  const streams = [...raw.matchAll(/<< \/Length (\d+) >>\nstream\n([\s\S]*?)endstream\n/g)];
  assert.equal(streams.length, pages);
  streams.forEach(([,size,body], i) => {
    assert.equal(Number(size), body.length);
    assert.ok(body.includes('(Page ' + (i + 1) + ' of ' + pages + ')'));
  });
  return raw;
}
async function main() {
  assert.equal(tools.size, 6);
  for (const [name, {example}] of tools) {
    const text = await validate(run(name, example), 1);
    if (name === 'Packing slip PDF') {
      assert.ok(text.includes('(Total units)'));
      assert.ok(!text.includes('USD'));
    } else if (name !== 'Text to PDF') assert.ok(text.includes('(USD 31.00)'));
    assert.throws(() => run(name, ''));
    assert.throws(() => run(name, 'a'.repeat(120001)));
    assert.throws(() => run(name, example + '🙂'));
  }
  const header = 'Sender\r\nBuyer\r\nA1 | 2024-02-29 | EUR\r\n';
  const invoice = data => run('Invoice PDF', data);
  const many = await validate(invoice(header + 'Pen | 3 | 0.10\n'.repeat(40)), 3);
  assert.equal(many.match(/\(Pen\)/g).length, 40);
  assert.equal(many.match(/\(Invoice total\)/g).length, 1);
  assert.ok(many.includes('(EUR 12.00)'));
  const escaped = await validate(invoice(header + 'Café € (a) \\ | 1 | 5'), 1);
  assert.ok(escaped.includes('Caf\\351 \\200 \\050a\\051 \\134'));
  const injection = await validate(run('Text to PDF', ') Tj ET (\\\nendstream\n'), 1);
  assert.ok(injection.includes('\\051 Tj ET \\050\\134'));
  await validate(run('Text to PDF', Array(46).fill('hi').join('\n')), 2);
  await validate(run('Text to PDF', 'a'.repeat(81 * 46)), 2);
  await validate(invoice(header + 'a'.repeat(240) + ' | 999999 | 999999999.99'), 1);
  for (const row of ['No columns', 'A|1|3.333','A|1|2.00|10','A|0|1','A|01|1','A|3|-1','A|3|NaN','A|3|1e5','A|3|','|3|2']) {
    assert.throws(() => invoice(header + row));
  }
  assert.throws(() => invoice(header.replace('2024','2023') + 'A|2|1'));
  assert.throws(() => invoice(header.replace('EUR','1EU') + 'A|2|1'));
  assert.throws(() => run('Packing slip PDF', header + 'A|1|2'));
  assert.throws(() => run('Text to PDF', 'a\n'.repeat(4501)));
  assert.throws(() => invoice(header + 'A|1|1\n'.repeat(2000)));
  console.log('PASS 6 PDF tools, examples, cross-references, pagination, precision, escaping and invalid input');
}
main().catch(err => {console.error(err);process.exitCode = 1;});
