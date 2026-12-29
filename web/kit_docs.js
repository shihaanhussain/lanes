// Self-contained PDF 1.4 writer. Only literal strings carry input. Octal escapes
// keep the byte count identical to the JS string length for cross-reference offsets.
(() => {
  'use strict';
  const extra = '€\0‚ƒ„…†‡ˆ‰Š‹Œ\0Ž\0\0‘’“”•–—˜™š›œ\0žŸ';
  function check(ok, message) {
    if (!ok) throw new Error(message);
  }
  function printable(text) {
    check(text.length <= 120000, 'Use at most 120,000 characters.');
    check(text.trim(), 'Enter some text to print.');
    const s = text.normalize('NFC').replace(/\r\n?/g, '\n').replace(/\t/g, '    ');
    for (const c of s) {
      const n = c.codePointAt(0);
      if (c === '\n' || (n >= 32 && n < 127) || (n >= 160 && n <= 255) || (n > 255 && extra.includes(c))) continue;
      throw new Error('This PDF format supports Western European text. Remove unsupported character U+' + n.toString(16).toUpperCase() + '.');
    }
    return s;
  }
  function literal(s) {
    return '(' + s.replace(/[()\\]|[^ -~]/g, c => {
      const n = c.charCodeAt(0);
      return '\\' + (n <= 255 ? n : 128 + extra.indexOf(c)).toString(8).padStart(3, '0');
    }) + ')';
  }
  function pdf(name, pages) {
    check(pages.length > 0 && pages.length <= 100, 'Keep the document within 100 pages.');
    const ids = pages.map((_, i) => 6 + i * 2);
    const objects = [
      '<< /Type /Catalog /Pages 2 0 R >>',
      '<< /Type /Pages /Count ' + ids.length + ' /Kids [' + ids.map(id => id + ' 0 R').join(' ') + '] >>',
      ...['Helvetica', 'Helvetica-Bold', 'Courier'].map(font =>
        '<< /Type /Font /Subtype /Type1 /BaseFont /' + font + ' /Encoding /WinAnsiEncoding >>')
    ];
    pages.forEach((stream, i) => {
      objects.push('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> /Contents ' + (ids[i] + 1) + ' 0 R >>');
      objects.push('<< /Length ' + stream.length + ' >>\nstream\n' + stream + 'endstream');
    });
    let body = '%PDF-1.4\n';
    const offsets = [];
    objects.forEach((obj, i) => {
      offsets.push(body.length);
      body += (i + 1) + ' 0 obj\n' + obj + '\nendobj\n';
    });
    const start = body.length, count = offsets.length + 1;
    body += 'xref\n0 ' + count + '\n0000000000 65535 f \n';
    for (const offset of offsets) body += String(offset).padStart(10, '0') + ' 00000 n \n';
    body += 'trailer\n<< /Size ' + count + ' /Root 1 0 R >>\nstartxref\n' + start + '\n%%EOF\n';
    return {name, blob: new Blob([body], {type: 'application/pdf'})};
  }
  const ink = '0.08 0.14 0.24', blue = '0.15 0.28 0.66', slate = '0.28 0.34 0.44';
  function text(x, y, s, font = 3, size = 10, color = ink) {
    return 'BT /F' + font + ' ' + size + ' Tf ' + color + ' rg ' + x + ' ' + y + ' Td ' + literal(s) + ' Tj ET\n';
  }
  function line(y) {
    return '0.81 0.85 0.91 RG 0.6 w 48 ' + y + ' m 564 ' + y + ' l S\n';
  }
  function footer(p, total) {
    return line(53) + text(48, 34, 'Generated locally with Lanes', 1, 9, slate)
      + text(480, 34, 'Page ' + p + ' of ' + total, 1, 9, slate);
  }
  function wrap(s, width) {
    const parts = [];
    let pos = 0;
    while (pos + width < s.length) {
      const lastSpace = s.slice(pos, pos + width).lastIndexOf(' ');
      const end = pos + (lastSpace > 0 ? lastSpace + 1 : width);
      parts.push(s.slice(pos, end));
      pos = end;
    }
    parts.push(s.slice(pos));
    return parts;
  }
  const charset = 'Western European text only.';
  register('PDF', 'Text to PDF', input => {
    const rows = printable(input).split('\n').flatMap(s => wrap(s, 81));
    const count = Math.ceil(rows.length / 45);
    check(count <= 100, 'Keep the document within 100 pages.');
    const pages = [];
    for (let p = 0; p < count; ++p) {
      let stream = line(751);
      rows.slice(p * 45, (p + 1) * 45).forEach((row, i) => {
        stream += text(48, 724 - i * 14.5, row, 3, 10.5);
      });
      pages.push(stream + footer(p + 1, count));
    }
    return pdf('text.pdf', pages);
  }, 'Paste plain text. ' + charset + ' Lines wrap automatically.\nProject notes\nReview the draft on Monday.');

  function amount(cents) {
    return (cents / 100n).toString() + '.' + (cents % 100n).toString().padStart(2, '0');
  }
  function readItem(row, packing, i) {
    const cols = row.split('|').map(x => x.trim());
    const prefix = 'Item ' + (i + 1) + ' — ';
    check(cols.length === (packing ? 2 : 3), prefix + (packing ? 'use item | quantity.' : 'use item | quantity | unit price.'));
    const [label, quantity, unit] = cols;
    check(label.length && label.length <= 240, prefix + 'use a description of 1 to 240 characters.');
    check(/^[1-9]\d{0,5}$/.test(quantity), prefix + 'use a whole quantity from 1 to 999999.');
    let cents = 0n;
    if (!packing) {
      check(/^\d{1,9}(?:\.\d{1,2})?$/.test(unit), prefix + 'enter a nonnegative unit price with at most two decimal places.');
      const [whole, fraction = ''] = unit.split('.');
      cents = BigInt(whole) * 100n + BigInt(fraction.padEnd(2, '0'));
    }
    return {labels: wrap(label, packing ? 69 : 40), quantity, cents, total: BigInt(quantity) * cents};
  }
  function document(input, title, file, packing, totalLabel) {
    const rows = printable(input).split('\n').map(x => x.trim()).filter(Boolean);
    check(rows.length >= 4, 'Enter sender, recipient, reference and at least one item on separate lines.');
    const [sender, recipient, head, ...rest] = rows;
    check(sender.length <= 76 && recipient.length <= 76, 'Keep sender and recipient lines within 76 characters each.');
    const parts = head.split('|').map(s => s.trim());
    check(parts.length === (packing ? 2 : 3), packing ? 'Use reference | YYYY-MM-DD.' : 'Use reference | YYYY-MM-DD | currency code.');
    const [ref, date, currency] = parts;
    check(ref && ref.length <= 35, 'Use a reference of 1 to 35 characters.');
    const d = new Date(date + 'T00:00:00Z');
    check(/^\d{4}-\d{2}-\d{2}$/.test(date) && Number.isFinite(d.getTime()) && d.toISOString().startsWith(date), 'Use a valid date such as 2026-01-31.');
    check(packing || /^[A-Z]{3}$/.test(currency), 'Use a three-letter currency code such as USD.');
    const chunks = [[]];
    let used = 0, total = 0n;
    rest.forEach((row, i) => {
      const item = readItem(row, packing, i);
      const height = item.labels.length * 14 + 10;
      if (used + height > 455) {
        chunks.push([]);
        check(chunks.length <= 100, 'Keep the document within 100 pages.');
        used = 0;
      }
      chunks[chunks.length - 1].push(item);
      total += packing ? BigInt(item.quantity) : item.total;
      used += height;
    });
    return pdf(file, chunks.map((items, p) => {
      const qtyRight = packing ? 558 : 342;
      let stream = text(48, 725, title, 2, 25, ink)
        + text(488, 727, date, 3, 11, blue)
        + text(48, 693, 'Ref   ' + ref, 3, 10, slate)
        + text(48, 673, 'From  ' + sender)
        + text(48, 656, 'To    ' + recipient)
        + line(638) + text(48, 616, 'Description', 2, 10, blue)
        + text(qtyRight - 18, 616, 'Qty', 2, 10, blue);
      if (!packing) stream += text(393, 616, 'Unit price', 2, 10, blue) + text(479, 616, 'Amount (' + currency + ')', 2, 10, blue);
      stream += line(605);
      let y = 585;
      for (const item of items) {
        stream += text(qtyRight - item.quantity.length * 6, y, item.quantity);
        if (!packing) {
          const unit = amount(item.cents), sum = amount(item.total);
          stream += text(440 - unit.length * 6, y, unit) + text(558 - sum.length * 6, y, sum);
        }
        for (const label of item.labels) {
          stream += text(48, y, label);
          y -= 14;
        }
        stream += line(y + 3);
        y -= 10;
      }
      if (p === chunks.length - 1) {
        const result = packing ? total.toString() : currency + ' ' + amount(total);
        stream += text(48, 89, totalLabel, 2, 14, blue) + text(558 - result.length * 7.8, 89, result, 3, 13);
      } else stream += text(48, 89, 'Continued on next page', 1, 10, slate);
      return stream + footer(p + 1, chunks.length);
    }));
  }

  const formats = [
    ['Quote', 'quote.pdf', 'Quoted total', 'Studio North', 'River Shop', 'Q-204', 'Design session'],
    ['Invoice', 'invoice.pdf', 'Invoice total', 'Studio North', 'River Shop', 'INV-204', 'Design session'],
    ['Receipt', 'receipt.pdf', 'Amount received', 'River Shop', 'Taylor Lee', 'R-204', 'Notebook'],
    ['Packing slip', 'packing-slip.pdf', 'Total units', 'River Shop', 'Taylor Lee', 'P-204', 'Notebook'],
    ['Expense report', 'expense-report.pdf', 'Reported expenses', 'Taylor Lee', 'Studio North', 'E-204', 'Train ticket']
  ];
  for (const [title, file, label, from, to, ref, item] of formats) {
    const packing = file === 'packing-slip.pdf';
    const hint = 'Sender, recipient, reference and items on separate lines. ' +
      (packing ? 'Use item | quantity. ' : 'Use item | quantity | unit price. Two decimal places. ') +
      charset + '\n' + from + '\n' + to + '\n' + ref + ' | 2026-04-15' +
      (packing ? '' : ' | USD') + '\n' + item + ' | 2' + (packing ? '' : ' | 15.50');
    register('PDF', title + ' PDF', input => document(input, title, file, packing, label), hint);
  }
})();
