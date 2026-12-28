// فحص الكروت على الموقع الحي نفسه بعد النشر: بيفتح الصفحة في متصفح زي المستخدم، سوق سوق ونوع نوع،
// وبيقرا كل كارت زي ما بيبان ويطبق قواعد ci/card_rules.js. بيفشل لو أي نوع كارت فيه مخالفة.
// نوع مفيهوش كروت دلوقتي (زي ما قبل الفتح بالنهار) بيتكتب «ما اتفحصش»، عمره ما بيتحسب سليم.
// --page f.html: نفس بيانات الموقع الحي بس بصفحة من الفرع، عشان نشوف الإصلاح على كروت حقيقية قبل الدمج.
// usage: node ci/live_cards.mjs [--base https://…/screener/] [--out live-cards] [--report-only] [--issue]
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import puppeteer from 'puppeteer-core';

const require = createRequire(import.meta.url);
const { RULES, checkCard } = require('./card_rules.js');
const S = require('../bh-session.js');
const { gh } = require('../bh-watchdog.js');
const has = k => process.argv.includes('--' + k);
const arg = (k, d) => { const i = process.argv.indexOf('--' + k); return i > 0 ? process.argv[i + 1] : d; };
const BASE = arg('base', process.env.BH_LIVE || 'https://screenerlabs.github.io/screener/').replace(/\/*$/, '/');
const OUT = path.resolve(arg('out', 'live-cards'));
const PAGE = arg('page') ? fs.readFileSync(arg('page'), 'utf8') : null;
const DETAILS = { US: 12, EGX: 6 };           // كروت تفاصيل بتتفتح من كل سوق
const LABEL = 'bh-live-cards', TITLE = '[BessHawk] كروت الموقع الحي فيها مشاكل';
const TYPE_AR = { long: 'لوحة Long', details: 'كل التفاصيل', gainers: 'Gainers', active: 'الأكثر نشاطاً', premarket: 'ما قبل الفتح', 'egx-moves': 'صاعدة/نازلة مصر', page: 'الصفحة' };
const sleep = ms => new Promise(r => setTimeout(r, ms));
fs.mkdirSync(OUT, { recursive: true });

const found = [], skipped = [], counts = {};
const add = (rule, type, market, ticker, why) => found.push({ rule, type, market, ticker, why });
Object.assign(RULES, {
  wrongClose: 'التغيّر محسوب من إقفال جلسة غلط',
  noDate: 'مفيش سطر «آخر تحديث» بيوم وساعة البيانات',
  deadButton: 'زرار الصفقة الورقية بيندس ومفيش رد',
  jsError: 'خطأ JavaScript في الصفحة', oldList: 'قايمة جلسة فاتت محفوظة في المتصفح وبتتعرض على إنها دلوقتي', load: 'القسم ما حمّلش', staleSession: 'اللوحة من جلسة قديمة', mood: 'حالة السوق مش معروفة',
  mixedMarket: 'أسهم أمريكي بتظهر في لوحة مصر لو بدّلت السوق بسرعة', nearTab: 'تاب «قرب الدعم» فاضي وفيه أسهم لازقة في الدعم', wrongMarket: 'صفحة السوق المصري بتعرض قواعد وأسعار الأمريكي', missingFile: 'ملف الصفحة بتطلبه ومش منشور'
});

/* بيقرا الكروت اللي على الشاشة من غير ما يعتمد على كود الصفحة: نص، شارت، لينك، وأرقام الخطة */
const readCards = (sel, type, market) => [...document.querySelectorAll(sel)].map(el => {
  const q = s => el.querySelector(s), money = s => { const m = String(s || '').replace(/,/g, '').match(/\d+(\.\d+)?/); return m ? +m[0] : null; };
  const plan = {};
  for (const b of el.querySelectorAll('.keys > div')) {
    const k = (b.querySelector('small') || {}).innerText || '', v = money((b.querySelector('.num') || {}).innerText);
    if (/^(ادخل عند|الدخول)/.test(k)) plan.entry = v; else if (/^الستوب/.test(k)) plan.stop = v; else if (/^الهدف/.test(k)) plan.target = v;
  }
  const svgs = [...el.querySelectorAll('svg')], big = svgs.sort((a, b) => b.querySelectorAll('rect').length - a.querySelectorAll('rect').length)[0];
  const zones = el.querySelectorAll('[data-zone]').length || (big && type !== 'long' ? (big.textContent.match(/دعم|مقاومة/g) || []).length : 0);
  const wantsChart = type !== 'details';
  const np = [...el.querySelectorAll('p')].find(x => /^(آخر خبر:|الخبر\s)/.test(x.innerText.trim()));
  let news = '';
  if (np) {
    const cl = np.cloneNode(true); cl.querySelectorAll('.chip, b, small').forEach(x => x.remove()); news = cl.textContent.trim();
    // العنوان مقصوص على الكارت: الكامل موجود في لستة العناوين تحته
    news = [...el.querySelectorAll('.dayheads a, .dayheads span[dir]')].map(x => x.textContent.trim()).find(x => x.startsWith(news.slice(0, 60))) || news;
  }
  const clipped = [...el.querySelectorAll('.chip, .num, button, h3')].filter(x => {
    const r = x.getBoundingClientRect(); return r.width > 0 && (r.left < -1 || r.right > innerWidth + 1) && !x.closest('svg');
  }).map(x => x.innerText.replace(/\s+/g, ' '));
  const sc = q('.score > .num');
  return { type, market, ticker: ((q('span.tk span.tk') || q('div.tk span.tk') || q('.tk') || {}).innerText || '').trim(), name: ((q('.nm') || {}).innerText || '').trim(),
    text: el.innerText, news, plan: Object.keys(plan).length ? plan : null,
    chart: wantsChart ? { candles: big ? [...big.querySelectorAll('rect')].filter(r => 'candle' in r.dataset || (!r.dataset.zone && +r.getAttribute('width') < 30)).length : 0, zones } : null,
    tv: (q('a.tvl') || {}).href || '', tradeButton: !!q('[data-paper],[data-daylog]'), clipped, score: sc ? parseFloat(sc.innerText) : null };
});

const browser = await puppeteer.launch({ executablePath: process.env.CHROME_PATH || '/usr/bin/google-chrome', headless: true, args: ['--no-sandbox'] });
/* صفحة ومكتبات الفرع بدل المنشورة، والداتا كلها من الحي */
async function useBranchPage(p) {
  if (!PAGE) return;
  await p.setRequestInterception(true);
  p.on('request', r => {
    const u = new URL(r.url()), lib = u.pathname.match(/\/(bh-playbook\.js|bh_data\.js)$/);
    if (r.isNavigationRequest() && /\/[0-9a-f]{7}\/$/.test(u.pathname)) r.respond({ status: 200, contentType: 'text/html; charset=utf-8', body: PAGE.replace('<head>', `<head><base href="${BASE}">`) });
    else if (lib) r.respond({ status: 200, contentType: 'text/javascript; charset=utf-8', body: fs.readFileSync(new URL('../' + lib[1], import.meta.url), 'utf8') });
    else r.continue();
  });
}
const files = {};
async function open(market, strat) {
  const ctx = await browser.createBrowserContext(), p = await ctx.newPage(), missing = new Set();
  await p.setViewport({ width: 430, height: 930, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  await p.evaluateOnNewDocument(s => { try { localStorage.setItem('bh.strat', s); localStorage.setItem('bh.lang', 'ar'); } catch (e) {} }, strat);
  /* القايمة صف مدمج لكل سهم وكارته الكامل ورا الدوسة: الفحص بيقرا الكارت الكامل نفسه، فبنظهره مكان الصف */
  await p.evaluateOnNewDocument(css => document.addEventListener('DOMContentLoaded', () => { const e = document.createElement('style'); e.textContent = css; document.head.append(e); }),
    '#list .pick.qd>.q{display:none!important}#list .pick.qd{padding:14px!important}#list .pick.qd>:not(.q){display:revert!important}');
  p.on('pageerror', e => add('jsError', 'page', market, strat, e.message.slice(0, 120)));
  p.on('response', r => { if (r.status() === 404 && r.url().startsWith(BASE)) missing.add(new URL(r.url()).pathname.split('/').slice(2).join('/')); });
  await useBranchPage(p);
  await p.goto(BASE, { waitUntil: 'load', timeout: 60000 });
  await p.waitForFunction(() => document.querySelectorAll('.pick').length || document.getElementById('list')?.innerText.length > 40, { timeout: 40000 });
  await sleep(2500);
  if (market === 'EGX') { await p.select('#mkt', 'EGX'); await sleep(4000); }
  p.missing = missing;
  return p;
}
const done = async p => { await p.browserContext().close(); };
const tab = async (p, k) => { await p.evaluate(k => document.querySelector(`#tabs [data-k="${k}"]`)?.click(), k); await sleep(500); };
function judge(cards, market, type) {
  counts[`${market} ${type}`] = cards.length;
  const ctx = { rows: files[market].rows, news: files.news, names: files.names, session: files[market].date };
  for (const c of cards) found.push(...checkCard(c, ctx));
}
/* صورة من أول كارت لكل مخالفة في النوع ده */
async function shoot(p, sel, cards, type, market) {
  const seen = new Set(), els = await p.$$(sel);
  for (const f of found.filter(x => x.type === type && x.market === market)) {
    const i = cards.findIndex(c => c.ticker === f.ticker);
    if (seen.has(f.rule) || i < 0 || !els[i]) continue;
    seen.add(f.rule);
    try { f.shot = `${market}-${type}-${f.rule}-${f.ticker}.png`; await els[i].screenshot({ path: path.join(OUT, f.shot) }); } catch (e) { delete f.shot; }
  }
}

/* تبديل السوق والملف في السكة: أسهم سوق ما ينفعش تظهر في التاني */
async function switchFast() {
  await Promise.all([700, 900, 1300].map(async ms => {
    const c = await browser.createBrowserContext(), p = await c.newPage();
    try {
      await useBranchPage(p);
      await p.goto(BASE, { waitUntil: 'domcontentloaded', timeout: 40000 });
      await p.waitForFunction(() => document.querySelector('#tabs [data-k]'), { timeout: 40000 });
      await sleep(ms);
      await p.select('#mkt', 'EGX');
      await sleep(7000);
      await tab(p, 'all');
      const cards = await p.evaluate(readCards, '#list .pick', 'long', 'EGX');
      const alien = cards.filter(x => !files.EGX.rows.has(x.ticker) && files.US.rows.has(x.ticker));
      if (alien.length) { add('mixedMarket', 'page', 'EGX', alien.slice(0, 5).map(x => x.ticker).join(' '), `${alien.length} سهم أمريكي في لوحة مصر`); await p.screenshot({ path: path.join(OUT, 'EGX-mixedMarket.png') }); }
    } finally { await c.close(); }
  }));
}

async function longBoard(market) {
  const p = await open(market, 'simple');
  await tab(p, 'hawk');
  if ((await p.$eval('#list', e => e.innerText)).includes('حالة السوق لسه مش معروفة')) {
    add('mood', 'page', market, '-', 'مربع حالة السوق بيقول «اعمل فحص عشان أعرف»');
    await p.screenshot({ path: path.join(OUT, `${market}-mood.png`) });
  }
  const hawk = await p.$eval('#list', e => e.innerText);
  await dated(p, market, 'Long');
  if (/بعيد —%/.test(hawk)) add('dash', 'page', market, 'تحت المراقبة', 'بعيد —% عن الدعم');
  await tab(p, 'all');
  // فحص تلقائي ممكن يكون شغال بعد تبديل السوق: بنستنى الكروت قبل ما نقول إنها مش موجودة
  await p.waitForFunction(() => document.querySelector('#list .pick') && !document.querySelector('#status .spin'), { timeout: 30000, polling: 500 }).catch(() => {});
  // الصفحة بترسم اللوحة من جديد مع كل تحديث والشارت بيرجع مقفول: بنفتحه تاني لحد ما الكل يحمّل
  await p.waitForFunction(() => { document.querySelectorAll('#list details.chw:not([open])').forEach(d => { d.open = true; }); return !document.querySelector('#list .chbox .spin'); }, { timeout: 40000, polling: 500 }).catch(() => add('chart', 'long', market, '-', 'شارتات لسه بتحمّل بعد 40 ثانية'));
  const cards = await p.evaluate(readCards, '#list .pick', 'long', market);
  if (!cards.length) add('load', 'long', market, '-', 'مفيش ولا كارت');
  judge(cards, market, 'long');
  await shoot(p, '#list .pick', cards, 'long', market);
  const near = +(await p.$eval('#tabs [data-k="near"] .num', e => e.textContent).catch(() => 0));
  const close = cards.filter(c => { const m = c.text.match(/أقرب دعم يومي [\d.]+ \(بعيد ([\d.]+)%\)/); return m && +m[1] <= 1; });
  if (!near && close.length) add('nearTab', 'page', market, close.slice(0, 5).map(c => c.ticker).join(' '), `${close.length} سهم على بعد 1% أو أقل من الدعم والتاب صفر`);

  // عيّنة ثابتة موزعة على اللوحة كلها، مش أول كام كارت بس
  const step = Math.max(1, Math.floor(cards.length / DETAILS[market])), det = [];
  const want = new Set([...cards.filter((_, i) => i % step === 0).slice(0, DETAILS[market]), ...cards.filter(c => files.news?.tickers?.[c.ticker]?.items?.length).slice(0, 2)].map(c => c.ticker));
  for (const t of want) {
    await tab(p, 'all');
    await p.evaluate(t => document.querySelector(`#list [data-focus="${t}"]`)?.click(), t);
    await sleep(250);
    const [c] = await p.evaluate(readCards, '#list details.card', 'details', market);
    if (!c) { add('load', 'details', market, t, '«كل التفاصيل» ما فتحش'); continue; }
    c.ticker = t; det.push(c);
    const n = found.length; found.push(...checkCard(c, { rows: files[market].rows, news: files.news, names: files.names, session: files[market].date }));
    const fresh = found.slice(n).find(f => !found.slice(0, n).some(o => o.rule === f.rule && o.type === 'details' && o.market === market));
    if (fresh) { fresh.shot = `${market}-details-${fresh.rule}-${t}.png`; await (await p.$('#list details.card')).screenshot({ path: path.join(OUT, fresh.shot) }).catch(() => { delete fresh.shot; }); }
    await p.evaluate(() => document.querySelector('[data-unfocus]')?.click());
  }
  counts[`${market} details`] = det.length;
  for (const f of p.missing) if (market === 'US') add('missingFile', 'page', market, f, 'HTTP 404');
  await done(p);
}

/* كل مود لازم يقول بياناته من إمتى باليوم والساعة */
async function dated(p, market, name) {
  const t = await p.$eval('#staleBar', e => e.innerText).catch(() => '');
  if (!/آخر تحديث: \S+ \d{1,2} \S+ · \d{1,2}:\d{2} [صم] بتوقيت القاهرة/.test(t)) add('noDate', 'page', market, name, t.slice(0, 80) || 'السطر فاضي');
}

/* موبايل راجع من امبارح: القايمة المحفوظة بترجع بتاريخ الجلسة اللي فاتت وبسهم مش موجود، والمفروض ما تظهرش */
async function returning(p) {
  const at = Date.parse(S.prevSession('US', S.scanSession('US')) + 'T18:15:00Z'), old = 'ZZOLD';
  const seeded = await p.evaluate((at, old) => {
    const k = 'us-screener.v1', s = JSON.parse(localStorage.getItem(k) || '{}');
    if (!s.daylong || !s.daylong.rows.length) return false;
    s.daylong.at = at; s.daylong.date = new Date(at).toISOString().slice(0, 10); s.daylong.rows.forEach(r => { r.t = old; });
    const v = JSON.stringify(s); addEventListener('pagehide', () => localStorage.setItem(k, v)); return true;
  }, at, old);
  if (!seeded) { skipped.push('قايمة امبارح المحفوظة: مفيش قايمة نجرّب بيها دلوقتي'); return; }
  await p.goto(BASE, { waitUntil: 'load', timeout: 60000 });
  await p.waitForFunction(() => document.querySelector('#tabs [data-k="dlong"]'), { timeout: 40000 });
  await sleep(1000);
  if ((await p.$eval('#list', e => e.textContent)).includes(old)) { add('oldList', 'page', 'US', 'Gainers', 'فحص الجلسة اللي فاتت لسه معروض بعد ما الصفحة اتفتحت'); await p.screenshot({ path: path.join(OUT, 'US-oldList.png') }); }
}

/* شموع الـ5 دقايق اللي المفروض تكون اترسمت من الافتتاح: أول 25 دقيقة مفيش 5 شموع أصلاً */
const usMinCandles = () => { const m = S.clock('US').min; return m < 570 ? 5 : Math.min(5, Math.max(1, Math.floor((m - 570) / 5))); };
const usOpen = () => { const [d, t] = new Date().toLocaleString('en-GB', { timeZone: 'America/New_York', weekday: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).split(/,? /); return !/Sat|Sun/.test(d) && t >= '09:30' && t < '16:00'; };
async function usDay(strat, type, sel) {
  const p = await open('US', strat);
  await p.evaluate(() => document.getElementById('scan').click());
  await p.waitForFunction(s => document.querySelector(s) || (!document.getElementById('scan').textContent.includes('جاري') && document.querySelector('#list .empty')), { timeout: 60000, polling: 500 }, sel).catch(() => {});
  // شموع الأكثر نشاطاً بتيجي بعد الكارت: بنستنى رقم الشموع يكمل لحد 10 ثواني
  await sleep(1500);
  await p.waitForFunction(s => [...document.querySelectorAll(s)].every(c => [...c.querySelectorAll('svg')].some(v => v.querySelectorAll('rect:not([data-zone])').length >= 10)), { timeout: 10000, polling: 500 }, sel).catch(() => {});
  const cards = await p.evaluate(readCards, sel, type, 'US');
  await dated(p, 'US', TYPE_AR[type]);
  const status = await p.$eval('#status', e => e.innerText).catch(() => '');
  cards.forEach(c => { c.minCandles = usMinCandles(); });
  if (cards.length) { judge(cards, 'US', type); await shoot(p, sel, cards, type, 'US'); }
  else if (/على الشاشة|مفيش سهم مطابق/.test(status)) skipped.push(`${TYPE_AR[type]} (US): مفيش سهم مطابق دلوقتي`);
  // بين الجلستين القايمة أسعار بعد الإقفال، وعادي مايبقاش فيها سهم طالع 10%
  else if (/الفحص شاف 0 من [1-9]/.test(status) && !usOpen()) skipped.push(`${TYPE_AR[type]} (US): مفيش سهم مطابق برّه الجلسة`);
  else { add('load', type, 'US', '-', status.slice(0, 120) || 'الفحص ما رجعش'); await p.screenshot({ path: path.join(OUT, `US-${type}-load.png`) }); }
  // الصفقة بتتسجل في متصفح الفحص بس. أي رد مكتوب مقبول (اتسجلت أو مرفوضة بسبب)، السكوت هو العطل
  const answered = await p.evaluate(async () => {
    const b = document.querySelector('#list [data-daylog$=":paper"]'); if (!b) return null;
    b.click(); await new Promise(r => setTimeout(r, 300));
    const go = document.querySelector('#sheet[open] [data-paperok]'); if (go) go.click();   // خانة سعر الدخول: نأكد على سعر الخطة
    await new Promise(r => setTimeout(r, 900));
    return /سجّلت|مفيش صفقة|مقفول|مش اتحفظت/.test(document.getElementById('status').innerText);
  });
  if (answered === false) { add('deadButton', type, 'US', cards[0].ticker, 'دوسنا «صفقة ورقية» والصفحة ما قالتش حاجة'); await p.screenshot({ path: path.join(OUT, `US-${type}-deadButton.png`) }); }
  if (type === 'gainers') {
    const c = S.clock('US'), pre = S.isSession('US', c.date) && c.min >= 310 && c.min < 565;
    const pc = pre ? await p.evaluate(readCards, '.pick.pre', 'premarket', 'US') : [];
    // الإقفال على الكارت (من الـworker) قدام إقفال آخر جلسة في ملف ما قبل الفتح المنشور
    const closes = pc.length ? await p.evaluate(b => fetch(b + 'data/api/scan_preopen.json?t=' + Date.now()).then(r => r.json()).then(j => j.stocks.map(x => [x.ticker, x.prevClose])).catch(() => []), BASE) : [];
    for (const [t, close] of closes) {
      const m = (pc.find(c => c.ticker === t)?.text || '').match(/(?:آخر إقفال|إقفال امبارح) ([\d.]+)/);
      if (m && close > 0 && Math.abs(m[1] / close - 1) > 0.01) add('wrongClose', 'premarket', 'US', t, `الكارت ${m[1]} وآخر جلسة ${close}`);
    }
    if (pc.length) { judge(pc, 'US', 'premarket'); await shoot(p, '.pick.pre', pc, 'premarket', 'US'); }
    else skipped.push(pre ? 'ما قبل الفتح: مفيش سهم مطابق دلوقتي' : 'ما قبل الفتح: بيتفحص من 05:10 لـ 09:25 نيويورك بس');
    await returning(p);
  }
  await done(p);
}

async function egxDay(strat, name) {
  const p = await open('EGX', strat);
  await p.evaluate(() => document.querySelector('#tabs .tab')?.click());       // أول تاب: زي أي حد بيرجع له من «صفقاتي»
  await sleep(800);
  await dated(p, 'EGX', name);
  const t = await p.$eval('#list', e => e.innerText);
  if (/نيويورك|السوق الأمريكي|\d\$/.test(t)) { add('wrongMarket', 'egx-moves', 'EGX', name, t.replace(/\s+/g, ' ').slice(0, 90)); await p.screenshot({ path: path.join(OUT, `EGX-${name}.png`) }); }
  const cards = await p.evaluate(readCards, '#list article.pick', 'egx-moves', 'EGX');
  if (cards.length) { cards.forEach(c => { c.chart = null; }); judge(cards, 'EGX', 'egx-moves'); } else skipped.push(`${name} مصر: مفيش كروت دلوقتي`);
  await done(p);
}

let version = {};
try {
  const p = await open('US', 'simple');
  const got = await p.evaluate(async base => {
    const g = f => fetch(base + f + '?t=' + Date.now(), { cache: 'no-store' }).then(r => r.ok ? r.json() : null).catch(() => null);
    return { v: await g('version.json'), us: await g('data/api/scan.json'), eg: await g('data/api/egx/scan.json'), news: await g('data/api/news.json'), news2: await fetch('https://raw.githubusercontent.com/screenerlabs/screener/main/data/news.json?t=' + Date.now()).then(r => r.ok ? r.json() : null).catch(() => null) };
  }, BASE);
  await done(p);
  version = got.v || {};
  // الصفحة بتاخد أحدث نسخة أخبار من الاتنين (loadNews)، فالمقارنة لازم تبقى بنفس النسخة
  const at = x => Date.parse((x && (x.generated_at || x.updated)) || '') || 0;
  files.news = at(got.news2) > at(got.news) && got.news2.tickers ? got.news2 : got.news;
  files.names = ((got.us && got.us.stocks) || []).map(r => [r.ticker, r.name]);
  for (const [m, d] of [['US', got.us], ['EGX', got.eg]]) {
    files[m] = { rows: new Map(((d && d.stocks) || []).map(r => [r.ticker, Object.assign({}, r, m === 'US' ? { plan: r.plan } : {})])), date: S.sessionOf(d, m) };
    const st = S.boardStale(d, m, Date.now(), 60);
    if (st.stale) add('staleSession', 'page', m, '-', `جلسته ${st.date} والمفروض ${st.want}`);
  }
  // متوازيين اتنين اتنين: أسرع من غير ما الأرقام تتأثر
  const jobs = [['تبديل السوق', switchFast], ['Long US', () => longBoard('US')], ['Long EGX', () => longBoard('EGX')], ['Gainers', () => usDay('advanced', 'gainers', '[data-dayrow]')],
    ['Most Active', () => usDay('fade', 'active', '[data-marow]')], ['Gainers EGX', () => egxDay('advanced', 'Gainers')], ['Most Active EGX', () => egxDay('fade', 'الأكثر نشاطاً')]];
  const work = async () => { for (let j; (j = jobs.shift());) await j[1]().catch(e => add('load', 'page', '-', j[0], e.message.slice(0, 120))); };
  await Promise.all([work(), work(), work(), work()]);
} catch (e) { add('load', 'page', '-', 'الموقع', e.message.slice(0, 160)); }
await browser.close();

/* تجميع: سطر لكل قاعدة في كل نوع كارت */
const groups = new Map();
for (const f of found) { const k = `${f.market}|${f.type}|${f.rule}`; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(f); }
const lines = [...groups.values()].map(g => {
  const of = counts[`${g[0].market} ${g[0].type}`], tk = [...new Set(g.map(x => x.ticker))];
  return { key: `${g[0].market}|${g[0].type}|${g[0].rule}`, text: `${TYPE_AR[g[0].type]} (${g[0].market}): ${RULES[g[0].rule]}${of ? `، في ${tk.length} من ${of}` : ''} [${tk.slice(0, 8).join(' ')}${tk.length > 8 ? ' …' : ''}]. مثال: ${g[0].why}`, shot: (g.find(x => x.shot) || {}).shot };
});
const seen = Object.entries(counts).map(([k, v]) => `${k}: ${v}`).join('، ');
fs.writeFileSync(path.join(OUT, 'report.json'), JSON.stringify({ at: new Date().toISOString(), version, counts, skipped, groups: lines, found }, null, 1));
console.log(`البناء ${version.v} (كود ${version.commit}). الكروت اللي اتفتحت: ${seen}`);
for (const l of lines) console.log(`${has('report-only') ? '::warning' : '::error'} title=BessHawk live cards::${l.text}`);
for (const s of skipped) console.log(`::notice title=ما اتفحصش::${s}`);
if (process.env.GITHUB_STEP_SUMMARY) fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, [`البناء \`${version.v}\` · ${seen}`, '', ...lines.map(l => '- ❌ ' + l.text), ...skipped.map(s => '- ⏭️ ما اتفحصش: ' + s)].join('\n') + '\n');

if (has('issue')) {
  // issue واحد. تعليق جديد بس لما قايمة المشاكل نفسها تتغيّر، عشان ما يبقاش إيميل كل نشر
  const api = gh(globalThis.fetch, process.env.GITHUB_TOKEN, process.env.GITHUB_REPOSITORY);
  const sig = `<!-- sig:${lines.map(l => l.key).sort().join(',')} -->`;
  const body = `بناء ${version.v}، ${new Date().toISOString()}\n\n${lines.map(l => '- ❌ ' + l.text).join('\n')}\n\nاتفتح: ${seen}\n${skipped.map(s => '- ⏭️ ما اتفحصش: ' + s).join('\n')}\n\n${sig}`;
  const issue = (await api('GET', `/issues?state=open&labels=${LABEL}&per_page=100`)).find(i => i.title === TITLE);
  if (lines.length && !issue) await api('POST', '/issues', { title: TITLE, body, labels: [LABEL] });
  else if (lines.length && !issue.body.includes(sig)) { await api('PATCH', `/issues/${issue.number}`, { body }); await api('POST', `/issues/${issue.number}/comments`, { body: 'قايمة المشاكل اتغيّرت، والجديدة فوق.' }); }
  else if (!lines.length && issue) { await api('POST', `/issues/${issue.number}/comments`, { body: `كل الكروت اللي اتفتحت سليمة على بناء ${version.v}.` }); await api('PATCH', `/issues/${issue.number}`, { state: 'closed' }); }
}
console.log(lines.length ? `\n${lines.length} مشكلة على الموقع الحي` : '\nكل الكروت اللي اتفتحت سليمة');
process.exit(lines.length && !has('report-only') ? 1 : 0);
