'use strict';
// node bh-backup.test.js — دورة تصدير/استيراد كاملة على مخزن وهمي
const assert = require('assert');
const B = require('./bh-backup.js');
let n = 0;
const t = (name, fn) => { fn(); n++; console.log('ok  ' + name); };

function store(init) {
  const m = Object.assign({}, init);
  return { getItem: k => (k in m ? m[k] : null), setItem: (k, v) => { m[k] = String(v); }, _m: m };
}

t('تصدير: بيلم كل مفاتيح الإعدادات الموجودة', () => {
  const s = store({ 'us-screener.v1.capital': '1000', 'bh.theme': 'dark' });
  const d = B.build(s, { trades: [{ id: 'a', t: 'AAPL' }], watch: [{ m: 'US', t: 'SHOP' }] }, '2026-12-22T10:00:00Z');
  assert.strictEqual(d.app, 'besshawk');
  assert.strictEqual(d.version, 1);
  assert.strictEqual(d.local['us-screener.v1.capital'], '1000');
  assert.strictEqual(d.cloud.trades.length, 1);
  assert.strictEqual(d.exported_at, '2026-12-22T10:00:00Z');
});

t('ملخص الاستيراد: بيعد اللي في الملف قبل أي تأكيد', () => {
  const s = store({ 'bh.lang': 'en' });
  const d = B.build(s, { trades: [{ id: 'a' }, { id: 'b' }], watch: [{ m: 'US', t: 'X' }] });
  const sum = B.summarize(d);
  assert.strictEqual(sum.ok, true);
  assert.strictEqual(sum.settings, 1);
  assert.strictEqual(sum.trades, 2);
  assert.strictEqual(sum.watch, 1);
});

t('استيراد في متصفح فاضي: كل حاجة رجعت زي ما هي', () => {
  const src = store({ 'us-screener.v1.capital': '1000', 'bh.filt': '{"minGrade":"A"}' });
  const data = B.build(src, { trades: [{ id: 'a' }, { id: 'b' }], watch: [{ m: 'US', t: 'SHOP' }], log: [{ id: 'l1' }] });
  const empty = store({});
  const out = B.merge({ local: {}, cloud: {} }, data);
  Object.keys(out.local).forEach(k => empty.setItem(k, out.local[k]));
  assert.strictEqual(empty.getItem('us-screener.v1.capital'), '1000');
  assert.strictEqual(empty.getItem('bh.filt'), '{"minGrade":"A"}');
  assert.strictEqual(out.trades.length, 2);
  assert.strictEqual(out.watch.length, 1);
  assert.strictEqual(out.log.length, 1);
});

t('الاستيراد ما بيمسحش الموجود: بيضيف الناقص بس', () => {
  const data = B.build(store({}), { trades: [{ id: 'a' }, { id: 'b' }], watch: [{ m: 'US', t: 'SHOP' }] });
  const cur = { cloud: { trades: [{ id: 'b' }, { id: 'c' }], watch: [{ m: 'US', t: 'AAPL' }] } };
  const out = B.merge(cur, data);
  assert.deepStrictEqual(out.trades.map(x => x.id).sort(), ['a', 'b', 'c']);
  assert.deepStrictEqual(out.watch.map(x => x.t).sort(), ['AAPL', 'SHOP']);
  assert.strictEqual(out.added.trades, 1);
});

t('ملف غلط أو إصدار مش مدعوم: بيترفض برسالة', () => {
  assert.strictEqual(B.summarize({ app: 'other' }).ok, false);
  assert.strictEqual(B.summarize({ app: 'besshawk', version: 99 }).ok, false);
  assert.strictEqual(B.summarize(null).ok, false);
});

console.log(n + ' checks passed');
