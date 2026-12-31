'use strict';
// قواعد فحص الكارت زي ما بيبان على الموقع الحي. كل قاعدة بتاخد كارت مقروء من الصفحة (نص وشارت ولينك)
// والملفات المنشورة، وبترجع مخالفات. مفيش متصفح هنا، فالقواعد نفسها بتتختبر في ci/card_rules.test.js.
//
// card = { type: long|details|gainers|active|premarket|egx-moves, market: US|EGX, ticker, name, text, news, chart: {candles, zones}|null, tv, tradeButton, clipped }
// ctx  = { rows: Map(ticker -> صف منشور), news: data/api/news.json, names: [[ticker, name]], session: تاريخ جلسة الملف }

const RULES = {
  dash: 'خانة فاضية (—) على الكارت',
  junk: 'نص برمجي على الكارت (NaN / undefined / null)',
  chart: 'الشارت مش بيترسم',
  zones: 'الشارت من غير دعوم ومقاومات مع إنها منشورة',
  newsMissing: 'مفيش أي سطر أخبار على الكارت',
  newsFalseNone: 'Most Active بيقول «مفيش خبر» وفيه خبر أو الأخبار ما اتراجعتش',
  newsFailed: 'مصدر الأخبار وقع والكارت بيقول «مفيش خبر»',
  newsContradiction: 'التفاصيل بتقول مفيش خبر واللوحة عليها خبر',
  wrongCompany: 'الخبر الرئيسي عن شركة تانية',
  session: 'السعر أو نسبة التغيّر من جلسة غير جلسة الملف',
  planMismatch: 'أرقام الخطة على الكارت غير المنشورة',
  planContradiction: 'الكارت عارض خطة وزرار صفقة، وحالته بتقول مفيش دخول',
  vwapLabel: 'مكتوب إن الدخول عند VWAP والرقم المعروض حاجة تانية',
  scoreTwice: 'درجتين ماليتين مختلفتين على نفس الكارت',
  ratio: 'نسبة مالية مستحيلة (أكتر من 1000%)',
  tvLink: 'لينك TradingView غلط',
  dayRange: 'السعر بره أعلى وأقل اليوم',
  clipped: 'كلام مقصوص برّه الشاشة'
};

const num = s => { const v = parseFloat(String(s == null ? '' : s).replace(/[^0-9.\-]/g, '')); return Number.isFinite(v) ? v : null; };
const esc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const GENERIC = new Set(('the inc corp co company companies corporation ltd limited plc holdings holding group international global united american america first national '
  + 'states general new energy financial partners trust technologies technology pharmaceuticals therapeutics health systems services industries resources capital and for of sa nv lp llc ag').split(' '));

// «—» جوه الجملة فاصلة عادية. الفاضية هي اللي مكان رقم: سطر لوحدها، أو آخر السطر، أو قبل % أو · أو قبل كلمة «وأقل»
const DASH = /^—$|\s—$|—%|\s—\s*·|\s—\s+وأقل|(?:^|\s)—\s+—(?:\s|$)/;
function dashes(text) {
  const L = String(text || '').split('\n').map(x => x.trim()).filter(Boolean);
  return L.map((l, i) => (DASH.test(l) ? (l === '—' && i ? L[i - 1] + ' —' : l).slice(0, 70) : null)).filter(Boolean);
}
const words = name => String(name || '').split(/[^A-Za-z0-9&]+/).filter(w => w.length >= 3 && !GENERIC.has(w.toLowerCase()));
const has = (hay, w) => new RegExp('(^|[^A-Za-z0-9])' + esc(w) + '([^A-Za-z0-9]|$)', 'i').test(hay);

/** الشركة التانية اللي العنوان بيتكلم عنها، أو null. لو العنوان ذاكر شركة الكارت نفسها يبقى سليم. */
function otherCompany(headline, ticker, name, names) {
  const h = String(headline || '');
  if (!h || new RegExp('(^|[^A-Za-z0-9])' + esc(ticker) + '([^A-Za-z0-9]|$)').test(h) || words(name).some(w => has(h, w))) return null;
  for (const [t, nm] of names || []) {
    if (t === ticker) continue;
    // أول كلمتين من الاسم مع بعض، عشان كلمة عادية زي «Target» أو «Gap» ما تتحسبش شركة
    const two = String(nm || '').replace(/,/g, '').split(/\s+/).slice(0, 2).join(' ');
    if (/\s/.test(two) && words(two).length && !/\b(inc|corp|co|plc|ltd)\.?$/i.test(two) && has(h, two)) return nm;
  }
  return null;
}

function checkCard(c, ctx) {
  const out = [], t = String(c.text || ''), row = ctx.rows && ctx.rows.get(c.ticker);
  const bad = (rule, why) => out.push({ rule, type: c.type, market: c.market, ticker: c.ticker, why });
  const d = dashes(t);
  if (d.length) bad('dash', `${d.length}: ${[...new Set(d)].slice(0, 4).join(' | ')}`);
  const j = t.match(/\b(NaN|undefined|null|Infinity)\b/);
  if (j) bad('junk', j[1]);
  if (c.clipped && c.clipped.length) bad('clipped', c.clipped[0].slice(0, 70));

  if (c.chart) {
    if (c.chart.candles < (c.minCandles || 5)) bad('chart', `${c.chart.candles} شمعة`);
    else if (!c.chart.zones) {
      const lv = (row && row.levels) || {};
      if (['dS', 'dR', 'wS', 'wR'].some(k => (lv[k] || []).length)) bad('zones', 'صفر مستويات مرسومة');
    }
  }

  if (c.type !== 'details') {
    const want = c.market === 'EGX' ? 'EGX:' + c.ticker : c.ticker.replace('-', '.');
    let u = null; try { u = new URL(c.tv); } catch (e) {}
    const iv = c.type === 'gainers' ? '5' : 'D';
    if (!u || u.hostname !== 'www.tradingview.com' || u.searchParams.get('symbol') !== want || u.searchParams.get('interval') !== iv) bad('tvLink', c.tv || 'مفيش لينك');
  }

  const rec = c.market === 'US' && ctx.news && ctx.news.tickers ? ctx.news.tickers[c.ticker] : null;
  const items = (rec && rec.items) || [];
  if (c.market === 'US') {
    if (c.type === 'long' && !/آخر خبر:|مفيش خبر|أخباره لسه ما اتراجعتش|ما قدرناش نراجع أخبار/.test(t)) bad('newsMissing', rec ? 'فيه سجل ومش معروض' : 'السهم مش في ملف الأخبار');
    // Most Active كان بيقول «مفيش خبر» على كل الأسهم وهو ما راجعش أخبارها (WULF، 30 ديسمبر)
    if (c.type === 'active' && /مفيش خبر/.test(t) && (!rec || items.length || rec.failed)) bad('newsFalseNone', !rec ? 'السهم مش في ملف الأخبار' : items.length ? items[0].headline.slice(0, 70) : (rec.note || '').slice(0, 60));
    if (c.type === 'long' && rec && !items.length && /failed/.test(rec.note || '') && /مفيش خبر/.test(t)) bad('newsFailed', rec.note.slice(0, 60));
    if (c.type === 'details' && items.length && /لا يوجد خبر حديث|بدون خبر/.test(t)) bad('newsContradiction', items[0].headline.slice(0, 70));
    const o = c.news && !/اسم الشركة( دي)? مش مكتوب في العنوان/.test(t) && otherCompany(c.news, c.ticker, c.name, ctx.names);
    if (o) bad('wrongCompany', `عن ${o}: ${c.news.slice(0, 80)}`);
  }

  const s = t.match(/السعر: جلسة (\d{4}-\d\d-\d\d) · التغيّر: مقابل إقفال (\d{4}-\d\d-\d\d)/);
  if (s && ctx.session && (s[1] !== ctx.session || s[2] >= s[1])) bad('session', `السعر ${s[1]} والتغيّر من ${s[2]} والملف ${ctx.session}`);

  if (c.type === 'long' && row && row.plan && row.plan.stop != null && c.plan) {
    for (const k of ['stop', 'target']) if (c.plan[k] == null || Math.abs(c.plan[k] - row.plan[k]) > Math.max(0.011, row.plan[k] * 0.0005)) bad('planMismatch', `${k}: ${c.plan[k]} والمنشور ${row.plan[k]}`);
  }

  if (c.type === 'gainers') {
    if (c.tradeButton && /ما كسرش أعلى أول 15 دقيقة|الفرصة دي خلصت/.test(t)) bad('planContradiction', 'الفرصة خلصت وزرار الصفقة موجود');
    const vw = t.match(/VWAP \$([\d.]+)/), en = c.plan && c.plan.entry;
    if (en && vw && /أمر شراء محدد عند الـ VWAP/.test(t) && Math.abs(en / num(vw[1]) - 1) > 0.005) bad('vwapLabel', `الدخول ${en} وVWAP ${vw[1]}`);
  }

  if (c.type === 'details') {
    const a = t.match(/الدرجة المالية (\d+(?:\.\d+)?) من 100/), b = c.score;
    if (a && b != null && num(a[1]) !== b) bad('scoreTwice', `${a[1]} و${b}`);
    // المدى والسعر من جلستين مختلفتين: COSG بسعر 1.55 ومدى اليوم 1.28–1.35 (بتاع أمس)
    const q = c.market === 'EGX' && t.match(/آخر سعر (?:ج\.م|\$)[\s\u200e]*([\d.,]+) · أعلى اليوم ([\d.,]+) وأقل ([\d.,]+)/), [px, hi, lo] = q ? q.slice(1).map(num) : [];
    if (q && (px > hi * 1.005 || px < lo * 0.995)) bad('dayRange', `السعر ${px} والمدى ${lo}–${hi}`);
    for (const m of t.matchAll(/(-?[\d.]+)%/g)) if (Math.abs(num(m[1])) > 1000) { bad('ratio', m[0]); break; }
  }
  return out;
}

module.exports = { RULES, checkCard, dashes, otherCompany };
