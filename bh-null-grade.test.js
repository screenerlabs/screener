'use strict';
// node bh-null-grade.test.js — التقدير null (سهم من غير حقول مالية) ما يتحسبش C في الفلاتر ولا الترتيب.
const assert = require('assert');
const fs = require('fs');

const src = fs.readFileSync('site_index.html', 'utf8');
let n = 0;
const t = (name, fn) => { fn(); n++; console.log('ok  ' + name); };

// بنسحب تعريف inTab من الصفحة نفسها ونشغّله بدوال وهمية — الاختبار على الكود المنشور مش على نسخة
const line = src.split('\n').find(l => l.trim().startsWith('const inTab ='));
assert(line, 'inTab مش موجود في الصفحة');
const GR = { A: 3, B: 2, C: 1 };
const mk = (grade) => ({ x: { grade }, chg: 1, cat: "up" });
const env = {
  mOf: () => 'EGX', cfg: () => ({ mkt: 'EGX', minGrade: 'C' }), inBand: () => true,
  hawkSets: () => ({ count: new Set() }), hideNA: () => false, isW: () => false, GR,
};
const inTab = new Function('mOf', 'cfg', 'inBand', 'hawkSets', 'hideNA', 'isW', 'GR',
  line.replace(/^const inTab =/, 'return') + ';')(env.mOf, env.cfg, env.inBand, env.hawkSets, env.hideNA, env.isW, GR);

t('سهم من غير تقدير: مش في تبويب الفرص ولا الصاعد ولا الهابط', () => {
  const s = mk(null);
  for (const k of ['opps', 'up', 'down', 'near']) assert.strictEqual(inTab(s, k), false, 'ظهر في تبويب ' + k);
});
t('سهم من غير تقدير: بيظهر في «الكل» (بيتنشر بالسعر والشموع)', () => {
  assert.strictEqual(inTab(mk(null), 'all'), true);
});
t('سهم مقدّر C: لسه بيظهر في تبويب الصاعد', () => {
  assert.strictEqual(inTab(mk('C'), 'up'), true);
});
t('فلتر «A بس»: سهم من غير تقدير مش داخل', () => {
  const envA = Object.assign({}, env, { cfg: () => ({ mkt: 'EGX', minGrade: 'A' }) });
  const inTabA = new Function('mOf', 'cfg', 'inBand', 'hawkSets', 'hideNA', 'isW', 'GR',
    line.replace(/^const inTab =/, 'return') + ';')(envA.mOf, envA.cfg, envA.inBand, envA.hawkSets, envA.hideNA, envA.isW, GR);
  assert.strictEqual(inTabA(mk(null), 'all'), false);
  assert.strictEqual(inTabA(mk('A'), 'all'), true);
});
t('الكارت بيقول «بدون تقدير: المالية ناقصة» بدل «تقدير —»', () => {
  assert(src.includes('بدون تقدير: المالية ناقصة'), 'النص مش موجود في الكارت');
  assert(src.includes('No grade: financials missing'));
});
t('الترتيب: من غير تقدير آخر اللوحة', () => {
  const sortLine = src.split('\n').find(l => l.trim().startsWith('const SORTS ='));
  const SORTS = new Function('GR', sortLine.replace(/^const SORTS =/, 'return') + ';')(GR);
  const graded = { x: { grade: 'C' }, score: 1 }, ungraded = { x: { grade: null }, score: 99 };
  assert(SORTS.grade(graded) > SORTS.grade(ungraded), 'سهم من غير تقدير طلع فوق المقدَّر');
});
console.log(n + ' checks passed');
