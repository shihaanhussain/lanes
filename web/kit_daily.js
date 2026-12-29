// Daily tools run inside the on-demand worker. Keep all state local to a single call.
(() => {
  'use strict';
  function requireValue(ok, message) {
    if (!ok) throw new Error(message);
  }
  function add(group, title, calculate, hint) {
    register(group, title, input => {
      const text = input.trim();
      requireValue(text.length > 0, 'Enter some data first.');
      requireValue(text.length <= 250000, 'Use 250,000 characters or fewer.');
      return calculate(text);
    }, hint);
  }
  const business = (...args) => add('Business', ...args);
  const utility = (...args) => add('Utilities', ...args);
  const social = (...args) => add('Social', ...args);
  const numeric = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i;
  function number(s) {
    requireValue(numeric.test(s) && Number.isFinite(Number(s)), 'Use decimal numbers, with a dot for fractions.');
    return Number(s);
  }
  function fmt(n) {
    requireValue(Number.isFinite(n), 'Result outside the supported range.');
    return String(Number(n.toPrecision(12)));
  }
  function fields(s, count) {
    const parts = s.split(/\s+/);
    requireValue(parts.length === count, 'Enter ' + count + ' values separated by spaces.');
    return parts;
  }
  function values(s, count) {
    return fields(s, count).map(number);
  }
  function positive(...ns) {
    requireValue(ns.every(n => n > 0), 'Use values greater than zero.');
  }
  function nonnegative(...ns) {
    requireValue(ns.every(n => n >= 0), 'Use zero or positive values.');
  }
  function integer(n) {
    requireValue(Number.isSafeInteger(n), 'Use whole numbers within the safe integer range.');
    return n;
  }
  function lines(s) {
    const rows = s.split(/\r\n?|\n/).map(x => x.trim()).filter(Boolean);
    requireValue(rows.length <= 10000, 'Use at most 10,000 lines.');
    return rows;
  }

  business('Percentage change', s => {
    const [start, end] = values(s, 2);
    positive(start);
    return 'Change ' + fmt(end - start) + '\nPercentage change ' + fmt((end - start) / start * 100) + '%';
  }, 'Starting value and ending value — 100 125');
  business('Percentage of total', s => {
    const [part, total] = values(s, 2);
    positive(total);
    return fmt(part / total * 100) + '%';
  }, 'Part and total — 25 200');
  business('Discount calculator', s => {
    const [price, rate] = values(s, 2);
    nonnegative(price, rate);
    requireValue(rate <= 100, 'Discount cannot exceed 100%.');
    return 'Final price ' + fmt(price * ((100 - rate) / 100)) + '\nSavings ' + fmt(price * (rate / 100));
  }, 'Price and discount percent — 80 25');
  business('Margin and markup', s => {
    const [cost, price] = values(s, 2);
    positive(cost, price);
    const profit = price - cost;
    return 'Gross profit ' + fmt(profit) + '\nMargin ' + fmt(profit / price * 100) + '%\nMarkup ' + fmt(profit / cost * 100) + '%';
  }, 'Unit cost and sale price — 60 100');
  business('Break-even units', s => {
    const [fixed, unit, price] = values(s, 3);
    nonnegative(fixed, unit);
    requireValue(price > unit, 'Sale price must exceed unit cost.');
    // Integer cents avoid rounding a whole number of units up by one.
    const cents = [fixed, unit, price].map(n => {
      const scaled = integer(Math.round(n * 100));
      requireValue(scaled / 100 === n, 'Use at most two decimal places.');
      return BigInt(scaled);
    });
    const contribution = cents[2] - cents[1];
    return String((cents[0] + contribution - 1n) / contribution) + ' units';
  }, 'Fixed cost, unit cost and price — 1000 8 20');
  business('Unit price comparison', s => {
    const offers = lines(s).map((line, i) => {
      const [price, qty] = values(line, 2);
      nonnegative(price);
      positive(qty);
      return {index: i + 1, unit: price / qty};
    });
    return offers.sort((a, b) => a.unit - b.unit).map(x => 'Option ' + x.index + ' — ' + fmt(x.unit) + ' per unit').join('\n');
  }, 'One offer per line, price then quantity in the same units — 4.50 6');
  business('Weighted average', s => {
    let total = 0, weight = 0;
    for (const line of lines(s)) {
      const [v, w] = values(line, 2);
      nonnegative(w);
      total += v * w;
      weight += w;
    }
    positive(weight);
    return fmt(total / weight);
  }, 'One value and weight per line — 85 3');
  business('Goal progress', s => {
    const [current, target] = values(s, 2);
    positive(target);
    nonnegative(current);
    return fmt(current / target * 100) + '% complete\nRemaining ' + fmt(Math.max(0, target - current));
  }, 'Current value and goal — 900 1200');
  business('Campaign metrics', s => {
    const [cost, views, clicks, conversions] = values(s, 4);
    nonnegative(cost, views, clicks, conversions);
    [views, clicks, conversions].forEach(integer);
    positive(views);
    const perClick = n => clicks ? fmt(n / clicks) : 'N/A';
    return 'Cost per 1,000 impressions ' + fmt(cost / views * 1000) +
      '\nClick-through rate ' + fmt(clicks / views * 100) + '%\nCost per click ' + perClick(cost) +
      '\nConversions per click ' + (clicks ? perClick(conversions * 100) + '%' : 'N/A') +
      '\nCost per conversion ' + (conversions ? fmt(cost / conversions) : 'N/A');
  }, 'Spend, impressions, clicks and conversions — 50 2000 100 5');
  business('Billable hours', s => {
    let minutes = 0, amount = 0;
    for (const line of lines(s)) {
      const [hours, rateText] = fields(line, 2);
      const rate = number(rateText);
      nonnegative(rate);
      requireValue(/^\d{1,6}:[0-5]\d$/.test(hours), 'Use hours and minutes such as 2:30, then the hourly rate.');
      const [h, m] = hours.split(':').map(Number);
      minutes += h * 60 + m;
      amount += (h + m / 60) * rate;
    }
    return 'Total hours ' + fmt(minutes / 60) + '\nAmount ' + fmt(amount);
  }, 'Duration H:MM and hourly rate per line — 2:30 40');

  function units(title, scale, hint) {
    utility(title, s => {
      const [amount, from, to] = fields(s, 3);
      requireValue(Object.hasOwn(scale, from) && Object.hasOwn(scale, to), 'Units are case-sensitive. Choose from ' + Object.keys(scale).join(', '));
      const n = number(amount);
      nonnegative(n);
      return fmt(n * (scale[from] / scale[to])) + ' ' + to;
    }, hint + ' · ' + Object.keys(scale).join(', '));
  }
  units('Length converter', {mm:0.001, cm:0.01, m:1, km:1000, in:0.0254, ft:0.3048, yd:0.9144, mi:1609.344}, '1 mi km');
  units('Area converter', {cm2:0.0001, m2:1, km2:1e6, ft2:0.09290304, ha:10000, acre:4046.8564224}, '1 acre m2');
  units('Mass converter', {mg:0.001, g:1, kg:1000, t:1e6, oz:28.349523125, lb:453.59237}, '1 lb kg');
  units('Volume converter', {mL:1, L:1000, m3:1e6, USgal:3785.411784, UKgal:4546.09, USfloz:29.5735295625}, '2 USgal L');
  units('Speed converter', {'m/s':1, 'km/h':1/3.6, mph:0.44704, kn:1852/3600}, '60 mph km/h');
  units('Time converter', {ms:0.001, s:1, min:60, h:3600, d:86400, wk:604800}, '90 min h');
  units('Storage converter', {bit:0.125, B:1, kB:1e3, MB:1e6, GB:1e9, TB:1e12, KiB:1024, MiB:2**20, GiB:2**30, TiB:2**40}, '10 GB GiB');
  units('Bandwidth converter', {Kbps:1e3, Mbps:1e6, Gbps:1e9, 'MB/s':8e6, 'MiB/s':8*2**20}, '100 Mbps MB/s');
  utility('Temperature converter', s => {
    const [v, from, to] = fields(s, 3);
    const n = number(v);
    requireValue([from, to].every(u => ['C', 'F', 'K'].includes(u)), 'Use C, F or K.');
    const c = from === 'K' ? n - 273.15 : from === 'F' ? (n - 32) * 5 / 9 : n;
    requireValue(c >= -273.15, 'Below absolute zero.');
    return fmt(to === 'K' ? c + 273.15 : to === 'F' ? c * 9 / 5 + 32 : c) + ' ' + to;
  }, '32 F C · C, F, K');
  utility('Download time', s => {
    const [gb, mbps] = values(s, 2);
    positive(gb, mbps);
    let seconds = integer(Math.ceil(gb * 8000 / mbps));
    return Math.floor(seconds / 3600) + 'h ' + Math.floor(seconds / 60) % 60 + 'm ' + seconds % 60 + 's at constant speed';
  }, 'File size in decimal GB and speed in Mbps — 4 100');
  function date(s) {
    const d = new Date(s + 'T00:00:00Z');
    requireValue(/^\d{4}-\d{2}-\d{2}$/.test(s) && Number.isFinite(d.valueOf()) && d.toISOString().startsWith(s), 'Use a valid date in YYYY-MM-DD format.');
    return d;
  }
  utility('Days between dates', s => {
    const [a, b] = fields(s, 2).map(date);
    return String((b - a) / 86400000) + ' days';
  }, 'Start and end dates — 2024-02-28 2024-03-01');
  utility('Add days to date', s => {
    const [start, days] = fields(s, 2);
    const d = date(start);
    d.setUTCDate(d.getUTCDate() + integer(number(days)));
    requireValue(d.getUTCFullYear() >= 0 && d.getUTCFullYear() <= 9999, 'Date outside supported years.');
    return d.toISOString().slice(0, 10);
  }, 'Date and signed days — 2026-12-31 7');
  utility('Aspect ratio', s => {
    const [w, h] = values(s, 2).map(integer);
    positive(w, h);
    let a = w, b = h;
    while (b) [a, b] = [b, a % b];
    return w / a + ':' + h / a;
  }, 'Width and height — 1920 1080');
  utility('Resize proportionally', s => {
    const [w, h, width] = values(s, 3).map(integer);
    positive(w, h, width);
    return width + ' × ' + Math.max(1, integer(Math.round(h / w * width)));
  }, 'Width, height and new width — 1920 1080 1280');

  function link(raw) {
    let address;
    try { address = new URL(raw); } catch {}
    requireValue(address && /^https?:$/.test(address.protocol) && !address.username && !address.password, 'Enter a full HTTP or HTTPS link without credentials.');
    return address;
  }
  social('Campaign link builder', s => {
    const rows = lines(s);
    requireValue(rows.length === 4, 'Enter four lines with a URL, source, medium and campaign.');
    const url = link(rows[0]);
    ['source', 'medium', 'campaign'].forEach((key, i) => url.searchParams.set('utm_' + key, rows[i + 1]));
    return url.href;
  }, 'Four lines — page URL, source, medium and campaign name');
  social('Clean tracking links', s => lines(s).map(row => {
    const url = link(row);
    const keys = [...new Set(url.searchParams.keys())];
    requireValue(keys.length <= 512, 'Too many parameters in one link.');
    for (const key of keys) {
      if (/^(?:utm_.*|gclid|fbclid|msclkid|dclid|mc_cid|mc_eid|igshid|ttclid)$/i.test(key)) url.searchParams.delete(key);
    }
    return url.href;
  }).join('\n'), 'One public HTTP or HTTPS link per line. Avoid signed links.');
  function unique(tokens) {
    const seen = new Set(), result = [];
    for (const word of tokens) {
      const key = word.toLowerCase().normalize('NFC');
      if (!seen.has(key)) result.push(word);
      seen.add(key);
    }
    return result;
  }
  social('Hashtags from phrases', s => {
    const tags = s.split(/[,\r\n]+/).map(x => x.replace(/[^\p{L}\p{M}\p{N}_]/gu, '')).filter(Boolean);
    requireValue(tags.length, 'Include letters, digits or underscores.');
    return unique(tags).map(x => '#' + x).join(' ');
  }, 'Comma-separated phrases or one per line — PC gaming, Local AI');
  social('Extract hashtags', s => {
    const tags = s.match(/(?<![\p{L}\p{M}\p{N}_])#[\p{L}\p{M}\p{N}_]+/gu) || [];
    return unique(tags).join(' ') || 'No hashtags found.';
  }, 'Paste a caption containing #hashtags.');
  social('Extract mentions', s => {
    const names = s.match(/(?<![\p{L}\p{M}\p{N}_.+%-])@[\p{L}\p{M}\p{N}_]+(?:\.[\p{L}\p{M}\p{N}_]+)*/gu) || [];
    return unique(names).join('\n') || 'No mentions found.';
  }, 'Paste a post containing @mentions.');
  social('Caption length', s => {
    const count = Array.from(s).length;
    let visible = 0;
    for (const ignored of new Intl.Segmenter(undefined, {granularity:'grapheme'}).segment(s)) visible++;
    return 'Grapheme clusters ' + visible + '\nUnicode code points ' + count + '\nUTF-16 units ' + s.length + '\nUTF-8 bytes ' + new TextEncoder().encode(s).length;
  }, 'Paste a caption. Outer whitespace is trimmed. Platform counts may differ.');
  social('Split post into chunks', s => {
    const [limit, ...body] = s.split(/\r\n?|\n/);
    const n = integer(number(limit.trim()));
    requireValue(n >= 5 && n <= 10000 && body.join('').trim(), 'Enter 5 to 10,000 characters on line one and the post below.');
    const chunks = [];
    let part = '';
    for (const word of body.join(' ').trim().split(/\s+/)) {
      requireValue(word.length <= n, 'A word or link exceeds the limit.');
      if (part && part.length + 1 + word.length > n) {
        chunks.push(part);
        part = '';
      }
      part += (part ? ' ' : '') + word;
    }
    chunks.push(part);
    return chunks.join('\n\n');
  }, 'First line is the UTF-16 limit, e.g. 280. Paste the caption below. Spaces are normalized.');
  social('Spoken script duration', s => {
    const [rate, ...body] = s.split(/\r\n?|\n/);
    const wpm = number(rate.trim());
    positive(wpm);
    const words = body.join(' ').match(/\S+/g) || [];
    requireValue(words.length, 'Paste your script after the first line.');
    const seconds = integer(Math.ceil(words.length * 60 / wpm));
    return words.length + ' words\nAbout ' + Math.floor(seconds / 60) + 'm ' + seconds % 60 + 's';
  }, 'Words per minute on line one, e.g. 140. Paste a space-separated script below.');
})();
