'use strict';
// كل حالة غلط هنا اتقرت من الموقع الحي يوم 2026-12-22.
const assert = require('assert');
const { checkCard, dashes, otherCompany } = require('./card_rules.js');
const names = [['MP', 'MP Materials Corp.'], ['FLO', 'Flowers Foods, Inc.'], ['TGT', 'Target Corporation']];
const row = { plan: { stop: 64.53, target: 73.86 }, levels: { dS: [[65.94, 2]], dR: [] } };
const ctx = { rows: new Map([['RPRX', row], ['EW', { levels: { dS: [[103.24, 4]] } }]]), names, session: '2026-12-22',
  news: { tickers: { RPRX: { items: [{ headline: 'Royalty Pharma wins new Buy at Truist' }] }, WM: { items: [], note: 'instnews failed: The read operation timed out' } } } };
const tv = (s, i) => `https://www.tradingview.com/chart/?symbol=${encodeURIComponent(s)}&interval=${i || 'D'}`;
const rules = c => checkCard(c, ctx).map(x => x.rule).sort();
const SES = 'السعر: جلسة 2026-12-22 · التغيّر: مقابل إقفال 2026-12-21\n';

// كارت سليم = ولا مخالفة، والشرطة اللي في نص الجملة مش خانة فاضية
assert.deepStrictEqual(rules({ type: 'long', market: 'US', ticker: 'RPRX', name: 'Royalty Pharma plc', tv: tv('RPRX'), chart: { candles: 40, zones: 2 },
  plan: { stop: 64.53, target: 73.86 }, news: 'Royalty Pharma wins new Buy at Truist', text: SES + 'أرباحه 2027-02-09 — برّه مدة الصفقة.\nآخر خبر: Royalty Pharma wins' }), []);
assert.deepStrictEqual(dashes('مفيش خطة — مفيش دخول ولا هدف\nأقل اليوم\n—\nالحالة —\nبعيد —% عن الدعم'), ['أقل اليوم —', 'الحالة —', 'بعيد —% عن الدعم']);
assert.strictEqual(dashes('آخر سعر $67.28 · أعلى اليوم — وأقل —').length, 1);
assert.strictEqual(dashes('أقرب دعم — · أقرب مقاومة 1.98').length, 1);

// EW: أعلى سهم في اللوحة من غير شارت ولا أخبار
assert.deepStrictEqual(rules({ type: 'long', market: 'US', ticker: 'EW', tv: tv('EW'), chart: { candles: 0, zones: 0 }, text: SES }), ['chart', 'newsMissing']);
// أول الجلسة: 3 شموع كفاية لو ده كل اللي عدّى، وصفر شموع يفضل غلط
assert(!rules({ type: 'gainers', market: 'US', ticker: 'EW', tv: tv('EW'), minCandles: 3, chart: { candles: 3, zones: 1 }, text: SES }).includes('chart'));
assert(rules({ type: 'gainers', market: 'US', ticker: 'EW', tv: tv('EW'), minCandles: 1, chart: { candles: 0, zones: 1 }, text: SES }).includes('chart'));
assert.deepStrictEqual(rules({ type: 'long', market: 'US', ticker: 'EW', tv: tv('EW'), chart: { candles: 40, zones: 0 }, text: 'مفيش خبر' }), ['zones']);
assert.deepStrictEqual(rules({ type: 'long', market: 'US', ticker: 'WM', tv: tv('WM'), text: 'مفيش خبر في آخر 7 أيام' }), ['newsFailed']);
assert.deepStrictEqual(rules({ type: 'long', market: 'US', ticker: 'RPRX', tv: tv('RPRX'), plan: { stop: 60, target: 73.86 }, text: 'مفيش خبر' }), ['planMismatch']);
assert.deepStrictEqual(rules({ type: 'long', market: 'US', ticker: 'RPRX', tv: tv('RPRX'), text: SES.replace('2026-12-22', '2026-12-21') + 'مفيش خبر' }), ['session']);

// WULF، 30 ديسمبر: Most Active قال «مفيش خبر» والأخبار ما اتراجعتش
const act = (ticker, text) => rules({ type: 'active', market: 'US', ticker, tv: tv(ticker), chart: { candles: 40, zones: 1 }, text });
assert.deepStrictEqual(act('WULF', 'الخبر — مفيش خبر'), ['newsFalseNone']);
assert.deepStrictEqual(act('RPRX', 'الخبر — مفيش خبر'), ['newsFalseNone']);
assert.deepStrictEqual(act('WULF', 'الخبر — أخبار السهم ده لسه ما اتراجعتش'), []);

// التفاصيل: خبر على اللوحة و«لا يوجد خبر» جوه، ودرجتين، وROE بـ33502%
assert.deepStrictEqual(rules({ type: 'details', market: 'US', ticker: 'RPRX', score: 78, text: 'الدرجة المالية 87 من 100\nلا يوجد خبر حديث.' }), ['newsContradiction', 'scoreTwice']);
assert.deepStrictEqual(rules({ type: 'details', market: 'EGX', ticker: 'ACAMD', text: 'العائد على حقوق الملكية ROE\n33502.6%' }), ['ratio']);

// الجاينرز
const g = { type: 'gainers', market: 'US', tradeButton: true };
assert.deepStrictEqual(rules({ ...g, ticker: 'PEPG', name: 'PepGen Inc.', tv: tv('PEPG', 5), text: 'ما كسرش أعلى أول 15 دقيقة لحد 11:00' }), ['planContradiction']);
assert.deepStrictEqual(rules({ ...g, ticker: 'FLO', tv: tv('FLO', 5), plan: { entry: 5.39 }, text: '✓ فوق VWAP $5.22\nأمر شراء محدد عند الـ VWAP، الستوب تحته 3%' }), ['vwapLabel']);
assert.deepStrictEqual(rules({ ...g, ticker: 'UAMY', name: 'United States Antimony Corporat', tv: tv('UAMY', 5), news: 'MP Materials Is Up 7% as Traders Bet China Could Retaliate', text: 'x' }), ['wrongCompany']);
assert.strictEqual(otherCompany('Activist investor pushes for overhaul at Wonder bread maker', 'FLO', 'Flowers Foods, Inc.', names), null);
assert.strictEqual(otherCompany('Morgan Stanley Maintains Price Target on Royalty Pharma', 'RPRX', 'Royalty Pharma plc', names), null);

// لينك TradingView: المصري لازم EGX:
assert.deepStrictEqual(rules({ type: 'long', market: 'EGX', ticker: 'CCAP', tv: tv('CCAP'), text: 'x' }), ['tvLink']);
assert.deepStrictEqual(rules({ type: 'long', market: 'EGX', ticker: 'CCAP', tv: tv('EGX:CCAP'), text: 'x' }), []);
// COSG يوم 22/12: سعر النهارده مع مدى أمس
assert.ok(rules({ type: 'details', market: 'EGX', ticker: 'COSG', text: 'آخر سعر ج.م \u200e1.55 · أعلى اليوم 1.35 وأقل 1.28' }).includes('dayRange'));
assert.ok(!rules({ type: 'details', market: 'EGX', ticker: 'COSG', text: 'آخر سعر ج.م 1.55 · أعلى اليوم 1.58 وأقل 1.40' }).includes('dayRange'));
console.log('card_rules: all tests passed');
