// اختبار smoke على الصفحة المبنية نفسها، في متصفح حقيقي، من موقع تجريبي (ci/make_fixture_site.py).
// بيتأكد من الحاجات اللي التقرير قال إنها اتكشفت بالعين بس:
//   1) مفيش خطأ JavaScript، ومفيش إعادة تحميل متكررة على جهاز جديد (من غير نسخة محفوظة)
//   2) مكتبة القواعد اللي في الصفحة = bh-rules.js اللي السيرفر بيشغّله
//   3) أرقام الخطة على الكارت = أرقام الخطة المنشورة (الصفحة بتعرض بس، مش بتحسب)
//   4) لو الملف المنشور مش موجود، الصفحة بتقول كده صريح (مفيش fallback صامت)
// usage: node ci/page_smoke.mjs --site site --build abcdef1 --base /screener --ref '{"ticker":"REFA",...}'
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import puppeteer from 'puppeteer-core';

const require = createRequire(import.meta.url);
const arg = k => { const i = process.argv.indexOf('--' + k); return i > 0 ? process.argv[i + 1] : undefined; };
const SITE = path.resolve(arg('site') || 'site');
const BUILD = arg('build');
const BASE = arg('base') ?? '/screener';
const REF = JSON.parse(arg('ref'));
const CHROME = arg('chrome') || process.env.CHROME_PATH || '/usr/bin/google-chrome';
const ROOT = path.dirname(path.dirname(new URL(import.meta.url).pathname));
const fails = [];
const sleep = ms => new Promise(r => setTimeout(r, ms));
// صفحة بتعيد تحميل نفسها بتهد سياق التنفيذ — بنحاول كذا مرة بدل ما الاختبار نفسه يقع
async function safeEval(p, fn, arg) { for (let k = 0; k < 8; k++) { try { return await p.evaluate(fn, arg); } catch (e) { await sleep(250); } } return null; }
const ok = (cond, msg) => { console.log((cond ? 'ok   ' : 'FAIL ') + msg); if (!cond) fails.push(msg); };

const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.json': 'application/json', '.png': 'image/png', '.webmanifest': 'application/manifest+json' };
const server = http.createServer((req, res) => {
  let u = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  if (!u.startsWith(BASE + '/')) { res.writeHead(404); return res.end(); }
  let f = path.join(SITE, u.slice(BASE.length));
  if (f.endsWith('/')) f += 'index.html';
  if (!f.startsWith(SITE) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'Content-Type': TYPES[path.extname(f)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
  fs.createReadStream(f).pipe(res);
});
await new Promise(r => server.listen(0, '127.0.0.1', r));
const ORIGIN = `http://127.0.0.1:${server.address().port}`;
const browser = await puppeteer.launch({ executablePath: CHROME, args: ['--no-sandbox'] });

/* خبر ثابت للسهم المرجعي، عشان دوسة علامة الخبر تتجرب من غير ما تعتمد على أخبار اليوم */
const NEWS = JSON.stringify({ generated_at: new Date().toISOString(), days: 7, tickers: { [REF.ticker]: { items: [{ headline: 'Fixture wins supply contract', link: 'https://example.com/story', source: 'Test', at: '2026-01-02T10:00:00Z' }] } },
  market: { 'MARKET-US': { checked: new Date().toISOString(), items: [
    { headline: 'Fixture stocks end lower', link: 'https://example.com/market', source: 'Test', at: new Date(Date.now() - 2 * 36e5).toISOString(), ai: { imp: 'high', dir: 'down', basis: 'headline', at: new Date().toISOString(), why_ar: 'سبب قصير', why_en: 'Short reason', more_ar: 'شرح أطول <b>للتجربة</b>', more_en: 'A longer one' } },
    { headline: 'Fixture old story', link: 'javascript:alert(1)', source: 'Test', at: new Date(Date.now() - 10 * 864e5).toISOString(), brief: 'What the source itself says about it' }] } } });

/* خبر شطب ثابت للسهم المرجعي: التحذير لازم يبان على الصف المقفول وعلى الكارت المفتوح */
const DELIST = JSON.stringify({ checked: { us: new Date().toISOString() }, us: { [REF.ticker]: { level: 'risk', kind: 'notice', ex: 'Nasdaq', why: ['bid'], date: '2026-01-02', url: 'javascript:alert(1)', src: 'SEC 8-K' } }, egx: {} });
const TODAY = new Date().toISOString().slice(0, 10);
const OFFERS = JSON.stringify({ checked: { us: new Date().toISOString() }, us: { [REF.ticker]: { level: 'now', kind: 'priced', px: 2.5, date: TODAY, url: 'javascript:alert(1)', src: 'SEC 424B5' } } });

/* «خطر عالي» ثابت للسهم المرجعي */
const DANGER = JSON.stringify({ asOf: new Date(Date.now() - 864e5).toISOString().slice(0, 10), test: { from: 2020, to: 2026, down: 20.2, up: 15.6, cleanDown: 1.9 }, us: { [REF.ticker]: { f: ['loss', 'wild', 'weak'], net: -38.2, day: 7.5, year: -57 }, ZZFEW: { f: ['loss'], net: -1 } } });

/* ملف «ليه نزل من القمة» للسهم المرجعي: يوم بخبر طرح، ويوم من غير سبب، ولينك خطر لازم يترمي */
const DROP = JSON.stringify({ t: REF.ticker, at: new Date().toISOString(), read: true, peak: { d: '2025-10-01', p: 9999 }, last: { d: '2025-12-30', p: 1 }, pct: -90, mkt: 4, sum: -30,
  days: [{ d: '2025-11-03', c: -20, w: [{ k: 'filing', t: 'Fixture Announces Pricing of Public Offering of Common Stock', u: 'https://example.com/8k', s: 'SEC 8-K' }, { k: 'news', t: 'Fixture shares drop', u: 'javascript:alert(1)', s: 'Test' }] }, { d: '2025-12-01', c: -12, m: -1.6, w: [] }] });

async function open(now) {
  const ctx = await browser.createBrowserContext();          // جهاز جديد: مفيش localStorage ولا نسخة محفوظة
  const p = await ctx.newPage();
  if (now) await p.evaluateOnNewDocument(t => { const D = Date, off = t - D.now(); window.Date = class extends D { constructor(...a) { if (a.length) super(...a); else super(D.now() + off); } static now() { return D.now() + off; } }; }, Date.parse(now));
  await p.setRequestInterception(true);
  p.on('request', r => r.url().includes(`/data/api/drops/us/${REF.ticker}.json`) ? r.respond({ contentType: 'application/json', body: DROP }) : r.url().includes('/data/api/delist.json') ? r.respond({ contentType: 'application/json', body: DELIST }) : r.url().includes('/data/api/offers.json') ? r.respond({ contentType: 'application/json', body: OFFERS }) : r.url().includes('/data/api/danger.json') ? r.respond({ contentType: 'application/json', body: DANGER }) : r.url().includes('/data/api/news.json') ? r.respond({ contentType: 'application/json', body: NEWS }) : (r.url().startsWith(ORIGIN) || r.url().startsWith('data:')) ? r.continue() : r.abort());
  const errs = [], navs = [];
  p.on('pageerror', e => errs.push(e.message));
  p.on('framenavigated', f => { if (f === p.mainFrame()) navs.push(f.url()); });
  await p.goto(`${ORIGIN}${BASE}/${BUILD}/index.html`, { waitUntil: 'networkidle2', timeout: 30000 });
  await sleep(6000);
  const text = (await safeEval(p, () => document.body.innerText)) || '';
  return { p, ctx, errs, navs, text };
}

/* Get Ready وPre Market وGainers الأمريكي قوايم جوه Day Trade: بنختار المود وبعدين القايمة */
const setSel = (id, v) => { const el = document.getElementById(id), in3 = id === 'stratSel' && document.getElementById('mkt').value === 'US' && ['accum', 'pre', 'advanced'].includes(v); el.value = in3 ? 'day' : v; el.dispatchEvent(new Event('change', { bubbles: true })); if (in3) document.querySelector(`#list [data-daystage=${v}]`).click(); };

try {
  // ---- 1..3: اللوحة المنشورة موجودة ----
  const a = await open();
  ok(a.errs.length === 0, 'no JavaScript error on load' + (a.errs.length ? ': ' + a.errs.slice(0, 3).join(' | ') : ''));
  ok(a.navs.length === 1, `no reload loop on a fresh device (${a.navs.length} navigation(s) in 6s)`);
  const dl = await safeEval(a.p, t => [...document.querySelectorAll('#list .dls')].map(e => ({ t: e.closest('.pick,details.card').innerText.includes(t), txt: e.innerText, on: e.getBoundingClientRect().height > 0, box: e.closest('.pick,details.card').querySelector('.dlbox')?.innerHTML || '' })), REF.ticker);
  ok(dl && dl.length > 0 && dl.every(x => x.t && x.on && /شطب من Nasdaq/.test(x.txt)), `delisting warning visible on ${REF.ticker} and on no other stock (${dl && dl.length})`);
  ok(dl && dl.every(x => x.box && !/javascript:/.test(x.box)), 'delisting box on the full card, unsafe link dropped');
  const of = await safeEval(a.p, t => [...document.querySelectorAll('#list .ofs')].map(e => ({ t: e.closest('.pick,details.card').innerText.includes(t), txt: e.innerText, on: e.getBoundingClientRect().height > 0, box: e.closest('.pick,details.card').querySelector('.ofbox')?.innerHTML || '', n: e.closest('.pick,details.card').querySelectorAll('.ofs,.ofbox').length })), REF.ticker);
  ok(of && of.length > 0 && of.every(x => x.t && x.on && x.n === 2 && /طرح أسهم جديدة/.test(x.txt) && !/\$|202\d/.test(x.txt)), `short share offering mark on ${REF.ticker} only, next to the delisting one (${of && of.length})`);
  ok(of && of.every(x => /\$2\.5/.test(x.box) && !/javascript:/.test(x.box)), 'offering details are in the open card, unsafe link dropped');
  const rk = await safeEval(a.p, t => [...document.querySelectorAll('#list .rks')].map(e => { const c = e.closest('.pick,details.card'); return { t: c.innerText.includes(t), txt: e.innerText, on: e.getBoundingClientRect().height > 0, one: c.querySelectorAll('.rks').length === 1 && c.querySelectorAll('.rkbox').length === 1, dl: c.querySelectorAll('.dlbox:not(.rkbox)').length === 1, box: c.querySelector('.rkbox')?.textContent || '' }; }), REF.ticker);
  ok(rk && rk.length > 0 && rk.every(x => x.t && x.on && x.one && x.dl && /خطر عالي/.test(x.txt) && /3 علامات من 4/.test(x.box) && /20\.2%/.test(x.box) && !/undefined|NaN/.test(x.box)), `high-risk warning on ${REF.ticker} only, beside the delisting one (${rk && rk.length})`);
  // ---- 4أ: وضع standalone (زي ما الصفحة بتتفتح من الأيقونة على الشاشة الرئيسية) ----
  const cdp = await a.p.createCDPSession();
  for (const w of [360, 390]) {
    await cdp.send('Emulation.setEmulatedMedia', { features: [{ name: 'display-mode', value: 'standalone' }] });
    await a.p.setViewport({ width: w, height: 780, deviceScaleFactor: 3, isMobile: true, hasTouch: true });
    await sleep(1200);
    const m = await safeEval(a.p, () => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth,
      sa: getComputedStyle(document.body).paddingLeft }));
    ok(m && m.sw <= m.cw + 1, `no horizontal scroll in standalone at ${w}px (scrollWidth ${m && m.sw} vs clientWidth ${m && m.cw}, body pad ${m && m.sa})`);
  }
  await cdp.send('Emulation.setEmulatedMedia', { features: [] });

  // ---- 4: مفيش سحب أفقي: الموبايل 390px والديسكتوب 1280px ----
  for (const [w, h] of [[390, 844], [1280, 800]]) {
    await a.p.setViewport({ width: w, height: h, deviceScaleFactor: w < 500 ? 3 : 1, isMobile: w < 500, hasTouch: w < 500 });
    await sleep(1500);
    const m = await safeEval(a.p, () => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth }));
    ok(m && m.sw <= m.cw + 1, `no horizontal scroll at ${w}px (scrollWidth ${m && m.sw} vs clientWidth ${m && m.cw})`);
  }
  // ---- النصوص التعريفية مخفية في كل مود، وزرار i بيظهرها كلها ويرجّعها ----
  await safeEval(a.p, `window.__set = ${setSel}`);
  for (const st of ['simple', 'advanced', 'fade', 'accum', 'pre']) {
    const r = await safeEval(a.p, async st => {
      __set('stratSel', st);
      await new Promise(r => setTimeout(r, 400));
      const vis = () => [...document.querySelectorAll('#stratNote,.rules,.xinfo,footer')].filter(e => e.getClientRects().length).length;
      const total = document.querySelectorAll('#stratNote,.rules,.xinfo,footer').length, b = document.getElementById('infoBtn');
      const before = vis(); b.click(); const on = vis(); b.click();
      const one = document.getElementById('one'), sb = document.getElementById('searchBtn'), seen = () => one.getClientRects().length > 0;
      const hid = !seen(); sb.click(); const shown = seen(); sb.click();   // خانة «حلّل سهم» ورا زرار البحث
      const ctl = (hid && shown ? [] : ['one']).concat(['scan', 'staleBar', 'tabs']).filter(id => !document.getElementById(id).getClientRects().length);
      return { total, before, on, after: vis(), ctl };
    }, st);
    ok(r && r.before === 0 && r.after === 0 && r.on === r.total && r.ctl.length === 0, `explainer text hidden in ${st}, info button shows it, controls stay (${JSON.stringify(r)})`);
  }
  // ---- زرار الفلتر بيفتح الخانات في كل مود وسوق، والمحفوظ لكل مود لوحده ----
  for (const mk of ['US', 'EGX']) for (const st of ['simple', 'advanced', 'fade', 'accum', ...(mk === 'US' ? ['pre'] : [])]) {
    const r = await safeEval(a.p, async ([mk, st]) => {
      const f = document.getElementById('filt'); f.open = false; __set('mkt', mk); __set('stratSel', st); await new Promise(r => setTimeout(r, 300));
      const click = () => document.querySelector('[data-qfilt]').click(), seen = () => [...f.querySelectorAll('input,select')].filter(e => e.getClientRects().length).map(e => e.id);
      click(); const on = seen(); click(); return { on, off: seen(), dlg: document.getElementById('sheet').open };
    }, [mk, st]);
    ok(r && ['minP', 'maxP', 'minDV', ...(st === 'pre' ? ['preNews', 'preChg', 'preRel'] : ['minRel'])].every(k => r.on.includes(k)) && r.on.includes('preNews') === (st === 'pre') && r.on.includes('minRel') === (st !== 'pre') && !r.off.length && !r.dlg, `the filter button opens the filter fields in ${mk} ${st} (${JSON.stringify(r)})`);
  }
  const kept = await safeEval(a.p, () => {
    const max = document.getElementById('maxP'), out = [];
    __set('mkt', 'US'); __set('stratSel', 'fade'); out.push(max.value); __set('maxP', '37'); __set('stratSel', 'simple'); out.push(max.value); __set('stratSel', 'fade'); out.push(max.value);
    localStorage.removeItem('bh.filt'); __set('stratSel', 'simple'); __set('stratSel', 'fade'); out.push(max.value); return out;
  });
  ok(JSON.stringify(kept) === '["","","37",""]', `each mode keeps its own filter (${JSON.stringify(kept)})`);
  await safeEval(a.p, () => { const el = document.getElementById('stratSel'); el.value = 'simple'; el.dispatchEvent(new Event('change', { bubbles: true })); });
  // ---- «حلّل» على المصري: سهم بره اللوحة بيفتح كارته في كل مود، ورمز غلط بيرد برسالة، وسهم اللوحة زي ما هو ----
  for (const st of ['simple', 'advanced', 'fade', 'accum']) {
    const r = await safeEval(a.p, async st => {
      __set('mkt', 'EGX'); __set('stratSel', st);
      const list = document.getElementById('list'), stat = document.getElementById('status'), wait = ms => new Promise(r => setTimeout(r, ms));
      const go = async t => { document.getElementById('one').value = t; document.getElementById('oneBtn').click(); await wait(900); return stat.innerText; };
      const st1 = await go('OFFA'), off = list.innerText.includes('1.66') && st1.includes('OFFA'), why = !!list.querySelector('[data-off]')?.getClientRects().length;
      render(); await wait(300);
      const kept = !!document.getElementById('c-OFFA'), bad = await go('QQQQ');
      return { off, why, kept, bad, gone: !document.getElementById('c-OFFA') };
    }, st);
    ok(r && r.off && r.why && r.kept && r.gone && /QQQQ.*مفيش سهم بالرمز ده/.test(r.bad), `an Egyptian stock outside the board opens from Analyze in ${st}, and a wrong ticker gets an answer (${JSON.stringify(r)})`);
  }
  await safeEval(a.p, () => { __set('mkt', 'US'); __set('stratSel', 'simple'); });
  await sleep(1500);
  // ---- «اسأل الصقر»: خانة واحدة على كل كارت، واللينك فيه السؤال وأرقام الخطة المنشورة وقاعدة «من غير نصيحة»، والسؤال بيفضل بعد أي رسمة ----
  const ask = await safeEval(a.p, async t => {
    document.querySelector('.tab[data-k=all]')?.click(); await new Promise(r => setTimeout(r, 300));
    const cards = [...document.querySelectorAll('#list .pick')], n = cards.filter(c => c.querySelectorAll('.askhawk').length === 1).length;
    const box = () => [...document.querySelectorAll('#list .askhawk')].find(b => b.dataset.ask === t);
    if (!box()) return null;
    const stop = e => { if (e.target.closest('[data-askgo]')) e.preventDefault(); };
    window.addEventListener('click', stop, true);
    const go = () => { const l = box().querySelector('[data-askgo]'); l.click(); return l.href; };
    box().open = true; await new Promise(r => setTimeout(r, 50));
    const i = box().querySelector('[data-askin]'); i.value = 'سؤال تجربة'; i.dispatchEvent(new Event('input', { bubbles: true }));
    const url = go();
    render(); await new Promise(r => setTimeout(r, 50));
    const kept = box().open && box().querySelector('[data-askin]').value === 'سؤال تجربة';
    box().querySelector('[data-askcmp]').click();
    const p = box().querySelector('[data-askpeer]'); p.value = 'zzzz'; p.dispatchEvent(new Event('input', { bubbles: true }));
    const cmp = go();
    window.removeEventListener('click', stop, true);
    return { cards: cards.length, n, url, kept, cmp };
  }, REF.ticker);
  const askQ = ask && new URL(ask.url).searchParams.get('q') || '', usd = v => '$' + Number(v).toFixed(2);
  ok(ask && ask.cards > 0 && ask.n === ask.cards, `one Ask the Hawk box on every card (${ask && ask.n}/${ask && ask.cards})`);
  ok(ask && ask.url.startsWith('https://claude.ai/new?q=') && ask.url.length <= 7000 && askQ.startsWith('سؤال تجربة') && askQ.includes(usd(REF.stop)) && askQ.includes(usd(REF.target)) && askQ.includes('من غير نصيحة شراء أو بيع'),
    `the Claude link carries the question, the published stop and target, and the no-advice rule (${ask && ask.url.length} chars)`);
  ok(ask && ask.kept, 'a typed question survives a redraw of the board');
  ok(ask && /ZZZZ مش على اللوحة/.test(new URL(ask.cmp).searchParams.get('q')), 'comparing with a stock that is not on the board says so');
  const rules = await safeEval(a.p, () => window.BHRules && JSON.stringify(window.BHRules.RULES));
  ok(rules === JSON.stringify(require(path.join(ROOT, 'bh-rules.js')).RULES), 'the page runs the same bh-rules.js as the server');
  ok(!!(await safeEval(a.p, () => !!(window.BHAdv && window.BHDay))), 'bh-adv.js and bh-day.js are loaded');
  // ---- اللستة: كل كارت صف مدمج، والدوسة على السهم بتفتح كارته كامل لوحده، والرجوع بيرجّع اللستة ----
  const row = await safeEval(a.p, async t => {
    const wait = () => new Promise(r => setTimeout(r, 200)), list = document.getElementById('list');
    const vis = () => [...list.querySelectorAll('.pick')].filter(e => e.getClientRects().length);
    const el = () => vis().find(e => e.querySelector('span.tk').textContent.trim() === t);
    const n = vis().length, rows = list.querySelectorAll('.pick.qd>.q').length, short = el().innerText;
    const tv = el().querySelector('.q a').href, paper = !!el().querySelector('.q [data-paper]');
    const cash = [...el().querySelectorAll('.q2 b')].map(b => b.textContent).join(' ');
    el().querySelector('.qid').click(); await wait();
    const open = vis().length, text = el().innerText, amt = k => el().querySelector(`[data-${k}]`).textContent;
    const money = [cash.includes(amt('gain')), cash.includes(amt('loss').replace('−', '-'))].join();
    render(); await wait();
    const kept = vis().length === 1 && !!el();
    list.querySelector('.qback').click(); await wait();
    return { n, rows, short, money, tv, paper, open, text, kept, back: vis().length };
  }, REF.ticker);
  ok(row && row.n > 0 && row.rows === row.n, `every card is a compact row (${row && row.rows}/${row && row.n})`);
  ok(row && [REF.target, REF.stop].every(v => row.short.includes(Number(v).toFixed(2))) && row.paper && row.tv.includes('tradingview.com'), 'the row shows the published target and stop, the paper-trade button and the TradingView link');
  ok(row && row.open === 1 && row.kept && row.back === row.n, `tapping a row opens that stock alone, it survives a redraw, and back restores the list (${row && [row.open, row.kept, row.back]})`);
  ok(row && row.money === 'true,true', `the row's gain and loss are the card's own amounts (${row && row.money})`);
  // ---- «ليه نزل من القمة؟»: ملخص واحد جوه التفاصيل بمصدره، واليوم اللي مالوش سبب بيتقال، ومفيش طلب قبل ما السهم يتفتح ----
  const drop = await safeEval(a.p, async t => {
    const wait = ms => new Promise(r => setTimeout(r, ms)), list = document.getElementById('list');
    const el = [...list.querySelectorAll('.pick')].find(e => e.querySelector('span.tk').textContent.trim() === t);
    el.querySelector('.qid').click(); await wait(800);
    const b = [...list.querySelectorAll('.dropbox')].filter(e => e.getClientRects().length), out = { n: b.length, open: b[0]?.open, text: b[0]?.innerText || '', html: b[0]?.innerHTML || '' };
    b[0].querySelector('.dpm').open = true; await wait(100); render(); await wait(300);
    const again = [...list.querySelectorAll('.dropbox')].find(e => e.getClientRects().length); out.kept = !!again?.querySelector('.dpm[open]'); out.more = again?.innerText || '';
    list.querySelector('.qback').click(); await wait(200); return out;
  }, REF.ticker);
  ok(drop && drop.n === 1 && drop.open && /طرح أسهم جديدة/.test(drop.text) && /يوم من غير سبب معلن/.test(drop.text), `the open card says why the stock fell, and says when no reason was found (${drop && drop.text.slice(0, 260)})`);
  ok(drop && drop.kept && /ملقيناش سبب|S&P 500/.test(drop.more) && drop.html.includes('https://example.com/8k') && !/javascript:/.test(drop.html), 'the list of days survives a redraw, links to the filing and drops an unsafe link');
  // ---- علامة الخبر بتفتح الخبر وشرحه من غير ما تفتح الكارت، وقفل الصفقة بيسأل على السعر ----
  const act = await safeEval(a.p, async t => {
    const wait = () => new Promise(r => setTimeout(r, 200)), $ = id => document.getElementById(id), list = $('list');
    const sheet = $('sheet'), el = () => [...list.querySelectorAll('.pick')].find(e => e.querySelector('span.tk').textContent.trim() === t);
    el().querySelector('[data-qnews]').click(); await wait();
    const tag = el().querySelector('.q .qn i').textContent, news = { tag, open: sheet.open, text: $('sheetBody').innerText, link: !!$('sheetBody').querySelector('a[href="https://example.com/story"]'), kind: $('sheetBody').querySelector('[data-newsx]')?.dataset.newsx, card: !!list.querySelector('.qback') };
    sheet.close();
    el().querySelector('.q [data-paper]').click(); await wait();
    const put = v => { $('paPx').value = v; $('paPx').dispatchEvent(new Event('input', { bubbles: true })); }, okb = () => $('sheetBody').querySelector('[data-paperok]');
    const plan = Number($('paPx').value), mine = +(plan * 0.995).toFixed(2), paper = { open: sheet.open, plan, mine };
    put('0.01'); paper.refused = okb().disabled && !!$('paOut').querySelector('.down');
    put(String(mine).replace(/\d/g, d => '٠١٢٣٤٥٦٧٨٩'[d])); paper.gap = $('paOut').innerText;
    okb().click(); okb()?.click(); await wait();
    const saved = Object.values(JSON.parse(localStorage.getItem('bh.db.trades') || '{}'));
    paper.shut = !sheet.open; paper.n = saved.length; paper.trade = saved[0] && { entry: saved[0].entry, stop: saved[0].stop, target: saved[0].target, last: saved[0].last };
    document.querySelector('.tab[data-k=wl]').click(); await wait();
    const sn = () => list.querySelector('.snap'); await wait();
    paper.row = { text: sn().innerText, tv: sn().querySelector('.q2 a').href, n: list.querySelectorAll('.snap .q').length };
    sn().querySelector('.qid').click(); await wait(); await wait();
    paper.card = { text: sn().innerText, chart: sn().querySelectorAll('.chbox svg rect').length, live: sn().querySelectorAll('input,button,[data-chart]').length, rows: sn().querySelectorAll('.q,.askhawk').length, tv: !!sn().querySelector('a.tvl') };
    list.querySelector('[data-snapback]').click(); await wait(); paper.back = list.querySelectorAll('.snap .q').length;
    document.querySelector('.tab[data-k=trades]').click(); await wait();
    const btn = () => list.querySelector('[data-tclose]');
    // تعديل صفقة مفتوحة زي ما اتنفذت: دخول تحت ستوب الخطة بيترفض لحد ما الستوب يتغير أو يتمسح، والعدد بيتعدل
    const rows = () => JSON.parse(localStorage.getItem('bh.db.trades')), id = Object.keys(rows())[0];
    list.querySelector('[data-tentry]').click(); await wait(); put(String(plan)); okb().click(); await wait();
    paper.fixed = { entry: rows()[id].entry, card: !!rows()[id].card, shut: !sheet.open };
    const set = (i, v) => { $(i).value = v; $(i).dispatchEvent(new Event('input', { bubbles: true })); };
    const low = +(saved[0].stop * 0.98).toFixed(2);
    list.querySelector('[data-tentry]').click(); await wait(); set('paPx', String(low)); set('paSh', '300');
    paper.off = { refused: okb().disabled, low };
    set('paSt', ''); paper.off.ok = !okb().disabled; set('paSh', '0'); paper.off.zero = okb().disabled; set('paSh', '٣٠٠'); okb().click(); await wait();
    { const z = rows()[id]; Object.assign(paper.off, { entry: z.entry, shares: z.shares, stop: z.stop, target: z.target === saved[0].target, card: !!z.card, shut: !sheet.open, open: z.status }); }
    list.querySelector('[data-tentry]').click(); await wait(); set('paPx', String(plan)); set('paSt', String(saved[0].stop)); okb().click(); await wait(); paper.off.back = rows()[id].stop === saved[0].stop;
    btn().click(); await wait();
    const asked = sheet.open && !!btn(), type = v => { $('clPx').value = v; $('clPx').dispatchEvent(new Event('input', { bubbles: true })); };
    type(''); $('sheetBody').querySelector('[data-tcloseok]').click(); await wait();
    const blank = sheet.open && !!btn();
    type('١١٠٫٥'); const calc = $('clOut').textContent;
    $('sheetBody').querySelector('[data-tcloseok]').click(); await wait();
    // الصفقة اتقفلت: كارتها بيختفي من «قائمتي» لوحده، وسجلها بيفضل
    document.querySelector('.tab[data-k=wl]').click(); await wait(); paper.gone = list.querySelectorAll('.snap').length === 0 && !!rows()[id];
    document.querySelector('.tab[data-k=trades]').click(); await wait();
    const done = { open: sheet.open, still: !!btn(), row: list.querySelector('.trow').innerText };
    list.querySelector('[data-tdel]').click(); await wait();
    const left = list.querySelectorAll('.trow').length;
    document.querySelector('.tab[data-k=all]').click(); await wait();
    return { news, paper, asked, blank, calc, done, left };
  }, REF.ticker);
  ok(act && act.news.open && act.news.kind === 'contract' && act.news.link && act.news.text.includes('Fixture wins supply contract') && !act.news.card, `the news tag opens the story, its link and its explanation, not the card (${act && act.news.kind})`);
  ok(act && act.news.text.includes('قديم'), 'a story from days ago is marked as old');
  ok(act && act.news.tag === 'إيجابي', `the news tag says whether the story is positive, negative or neutral (${act && act.news.tag})`);
  const pt = act && act.paper;
  ok(pt && pt.open && pt.plan > 0 && pt.refused && /0\.5%/.test(pt.gap), `a paper trade asks for the entry price, refuses one under the stop and shows the gap to the current price (${pt && pt.gap})`);
  ok(pt && pt.shut && pt.n === 1 && pt.trade.entry === pt.mine && pt.trade.stop === Number(REF.stop) && pt.trade.target === Number(REF.target) && pt.trade.last === pt.plan, `the paper trade is logged once at the typed entry (${pt && JSON.stringify(pt.trade)})`);
  ok(pt && pt.row && pt.row.n === 1 && pt.back === 1 && pt.row.tv.includes('tradingview.com') && [REF.ticker, pt.mine.toFixed(2), Number(REF.target).toFixed(2), Number(REF.stop).toFixed(2)].every(v => pt.row.text.includes(v)), `My list shows the trade as a board row with its own entry and a TradingView link (${pt && pt.row && pt.row.tv})`);
  ok(pt && pt.gone, 'closing the trade takes its card off My list and keeps its record');
  ok(pt && pt.card && pt.card.text.includes(Number(REF.target).toFixed(2)) && pt.card.chart > 5 && pt.card.tv && !pt.card.live && !pt.card.rows, `tapping it opens the frozen card (${pt && pt.card && [pt.card.chart, pt.card.live, pt.card.rows]})`);
  ok(pt && pt.fixed && pt.fixed.entry === pt.plan && pt.fixed.card && pt.fixed.shut, `the entry of an open paper trade can be corrected and keeps its card (${pt && JSON.stringify(pt.fixed)})`);
  ok(pt && pt.off && pt.off.refused && pt.off.ok && pt.off.zero && pt.off.entry === pt.off.low && pt.off.shares === 300 && pt.off.stop === null && pt.off.target && pt.off.card && pt.off.shut && pt.off.open === 'open' && pt.off.back, `an open paper trade can be edited to what really happened: entry under the plan's stop, share count, no stop (${pt && JSON.stringify(pt.off)})`);
  ok(act && act.asked && act.blank, 'closing a trade asks for the price first, and a blank price keeps it open');
  ok(act && /%/.test(act.calc) && !act.done.open && !act.done.still && act.done.row.includes('110.50') && act.left === 0, `the trade closes at the typed price, Arabic digits included (${act && act.calc})`);
  // ---- مود «تجميع» (المصري بس): الكارت بخطته ونتيجة الاختبار مكتوبة عليه، والصفقة الورقية بتتحسب على السعر المكتوب وبتبان في صفقات المود بس ----
  const off = await safeEval(a.p, async () => { __set('mkt', 'US'); __set('stratSel', 'accum'); await new Promise(r => setTimeout(r, 600));
    const list = document.getElementById('list'), cards = [...list.querySelectorAll('[data-ready]')], top = cards[0], one = cards[1];   // الأول = «قوي من بدري»
    return { n: list.querySelectorAll('.acb').length, mark: list.querySelector('[data-readymark]')?.dataset.readymark, top: top?.innerText || '', mlog: !!list.querySelector('[data-readymlog]'), rows: cards.length, first: one?.dataset.ready, text: one?.innerText || '', html: !!list.querySelector('.nm b'), test: !!list.querySelector('[data-readytest]') && !list.querySelector('[data-readytest]').getClientRects().length && !!list.querySelector('[data-readysay]')?.innerText.includes('في الاختبار'), log: list.querySelector('[data-readylog]')?.innerText || '', trades: !!document.querySelector('.tab[data-k=trades]'), tab: document.querySelector('.tab[data-k=daccum] .num')?.textContent, name: document.getElementById('stratSel').selectedOptions[0].text, lang: document.documentElement.lang }; });
  ok(off && !off.n && off.rows === 21 && off.mark === '1' && /Early Strength/.test(off.top) && off.top.includes('$5.40') && off.mlog && off.first === 'RDYY' && /نتايج/.test(off.text) && !off.html && off.test && /RDYA/.test(off.log) && off.trades && off.tab === '21' && off.name === 'Day Trade' && off.lang === 'ar', `inside Day Trade, Get Ready shows the strong-early name on top, then 20 names, earnings first, the test result and what happened to the last list (${JSON.stringify(off)})`);
  for (const [mk, lost, sh] of [['EGX', false, 2893]]) {
    const r = await safeEval(a.p, async mk => {
      const wait = ms => new Promise(r => setTimeout(r, ms)), $ = id => document.getElementById(id), list = $('list');
      __set('mkt', mk); __set('stratSel', 'accum'); await wait(1200);
      const card = () => list.querySelector('.acb'), out = { n: list.querySelectorAll('.acb').length, text: card()?.innerText || '', chart: !!card()?.querySelector('svg polyline'), rows: list.querySelectorAll('.q').length, old: list.querySelector('[data-accold]')?.innerText };
      const before = Object.keys(JSON.parse(localStorage.getItem('bh.db.trades') || '{}'));
      card().querySelector('[data-accpaper]').click(); await wait(300);
      const px = Number($('paPx').value), e = +(px * 1.01).toFixed(2);
      $('paPx').value = String(e); $('paPx').dispatchEvent(new Event('input', { bubbles: true }));
      $('sheetBody').querySelector('[data-paperok]').click(); await wait(600);
      const z = Object.entries(JSON.parse(localStorage.getItem('bh.db.trades') || '{}')).filter(([k]) => !before.includes(k)).map(([, v]) => v);
      Object.assign(out, { px, e, made: z.length, z: z[0] && { strat: z[0].strat, m: z[0].m, entry: z[0].entry, stop: z[0].stop, target: z[0].target, shares: z[0].shares, atr: z[0].atr > 0, card: !!z[0].card } });
      document.querySelector('.tab[data-k=trades]').click(); await wait(200); out.mine = list.querySelectorAll('.trow').length;
      __set('stratSel', 'simple'); document.querySelector('.tab[data-k=trades]').click(); await wait(200); out.other = list.querySelectorAll('.trow').length;
      __set('stratSel', 'accum'); document.querySelector('.tab[data-k=trades]').click(); await wait(200); list.querySelector('[data-tdel]').click(); await wait(200);
      document.querySelector('.tab[data-k=daccum]').click(); await wait(200);
      return out;
    }, mk);
    const z = r && r.z;
    ok(r && r.n === 1 && r.chart && !r.rows && r.text.includes('ACUM') && r.text.includes(String(sh)) && /OLDX/.test(r.old || '') && (/خسرت في اختبار/.test(r.text) === lost) && /2025–2026/.test(r.text), `the accumulation mode shows its ${mk} card with the plan and its test result (${r && r.text.replace(/\s+/g, ' ').slice(0, 260)})`);
    ok(z && r.made === 1 && z.strat === 'accum' && z.m === mk && z.entry === r.e && z.stop < z.entry && Math.abs(z.target - z.entry - 1.5 * (z.entry - z.stop)) < 1e-6 && z.atr && z.card && r.mine === 1 && r.other === 0, `its ${mk} paper trade follows the typed entry and stays in its own trades (${JSON.stringify(z)}, ${r && [r.mine, r.other]})`);
  }
  // ---- مود Pre Market (الأمريكي بس): A للي عليه خبر، B للي مفيش عليه، ومصدر ما ردش = من غير تقدير ----
  const pre = await safeEval(a.p, async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms)), list = document.getElementById('list');
    __set('mkt', 'US'); __set('stratSel', 'pre'); __set('mkt', 'EGX'); await wait(400); const eg = document.getElementById('stratSel').value === 'advanced' && !list.querySelector('.prb,[data-daystage]');
    __set('mkt', 'US'); __set('stratSel', 'pre'); await wait(1200);
    const of = t => [...list.querySelectorAll('[data-pre]')].find(c => c.querySelector('.tk .tk').textContent === t), c = t => ({ g: of(t)?.dataset.pre, text: of(t)?.innerText || '', note: of(t)?.querySelector('[data-prenote]')?.dataset.prenote });
    const out = { eg, order: [...list.querySelectorAll('[data-pre]')].map(x => x.dataset.pre).join(''), a: c('PREA'), b: c('PREB'), q: c('PREQ'), html: !!of('PREA').querySelector('.prn b'), name: document.getElementById('stratSel').selectedOptions[0].text };
    out.def = document.getElementById('minP').value + '-' + document.getElementById('maxP').value; __set('minP', '10'); await wait(200); out.filt = list.querySelectorAll('[data-pre]').length; __set('minP', '2');
    const left = () => [...list.querySelectorAll('[data-pre]')].map(x => x.dataset.pre).join('');
    out.news = ['A', 'B', '?'].map(v => { __set('preNews', v); return left(); }).join(); out.says = list.innerText.includes(document.getElementById('preNews').selectedOptions[0].textContent);
    __set('stratSel', 'fade'); __set('stratSel', 'pre'); await wait(200); out.kept = left(); __set('preRel', '3'); out.none = left();
    list.querySelector('[data-preclear]').click(); await wait(200); out.cleared = left(); list.querySelector('[data-preband="2"]').click(); await wait(200); out.band = left() + document.getElementById('minP').value + '-' + document.getElementById('maxP').value; list.querySelector('[data-preband="4"]').click(); await wait(200); out.all = left(); list.querySelector('[data-preband="0"]').click(); await wait(200); out.tab = document.querySelector('.tab[data-k=dpre] .num').textContent;
    of('PREB').querySelector('[data-preone]').click(); await wait(500); out.go = document.getElementById('stratSel').value; localStorage.removeItem('bh.filt'); return out;
  });
  ok(pre && pre.eg && pre.order === 'A?B' && pre.name === 'Day Trade' && pre.a.text.includes('wins contract') && pre.a.text.includes('$12.0M') && pre.b.note === 'none' && pre.q.note === 'unsure' && !pre.html && pre.filt === 1 && pre.news === 'A,B,?' && pre.says && pre.kept === '?' && pre.none === '' && pre.cleared === 'A?B' && pre.def === '2-20' && pre.band === 'B20-50' && pre.all === 'A?BB' && pre.tab === '3' && pre.go === 'fade', `Pre Market lists A with its news, B without, and leaves an unanswered source ungraded (${JSON.stringify(pre)})`);
  // ---- مود Day Trade: سهم واحد عدّى الحد، واللي ناقصه نقطة اسمه بس، والحسبة بأرقام المستخدم، والمستوى اللي السعر عدّاه بيتعلّم ----
  const df = JSON.parse(fs.readFileSync(path.join(SITE, 'data', 'api', 'daytrade.json'), 'utf8')), dp = await open(new Date(Date.parse(df.generated_at) + 2 * 60e3).toISOString());
  await safeEval(dp.p, `window.__set = ${setSel}`);
  const dtr = await safeEval(dp.p, async () => {
    const wait = ms => new Promise(r => setTimeout(r, ms)), list = document.getElementById('list'), F0 = window.fetch; let px = 11.2;
    const pday = (await F0('/screener/data/api/premarket.json').then(r => r.json())).dataSession.date;   // Get Ready لنفس جلسة Pre Market وفيها PREA، عشان علامات القوايم تتجرب
    window.fetch = (u, o) => String(u).includes('scanner.tradingview.com') ? Promise.resolve(new Response(JSON.stringify({ data: [{ d: ['DAYA', px, 12, Date.now() / 1000] }] })))
      : String(u).includes('ready.json') ? F0(u, o).then(r => r.json()).then(j => new Response(JSON.stringify({ ...j, for: pday, stocks: [{ ...j.stocks[0], t: 'PREA' }, ...j.stocks.slice(1)] }))) : F0(u, o);
    __set('mkt', 'EGX'); await wait(300); const out = { eg: ![...document.getElementById('stratSel').options].some(o => o.value === 'day') };
    __set('mkt', 'US'); __set('stratSel', 'day'); await wait(1200);
    Object.assign(out, { stage: list.querySelector('[data-daystage][aria-pressed=true]').dataset.daystage, now: list.querySelector('[data-daystage] i')?.parentElement.dataset.daystage, top: !!(list.querySelector('.dtc').compareDocumentPosition(list.querySelector('[data-daystage]')) & 4), opts: [...document.getElementById('stratSel').options].map(o => o.value).join() });
    __set('stratSel', 'accum'); document.getElementById('scan').click(); await wait(600);
    __set('stratSel', 'pre'); await wait(300); Object.assign(out, { track: list.querySelector('[data-dayt]')?.dataset.dayt, both: list.querySelectorAll('.dtc').length === 1 && list.querySelectorAll('[data-pre]').length > 0 }); render(); out.stay = list.querySelector('[data-daystage][aria-pressed=true]').dataset.daystage; __set('stratSel', 'day');
    const c = () => list.querySelector('.dtc'), plan = () => c().querySelector('[data-dtplan]').innerText.replace(/\s+/g, ' '), put = (k, v) => { const i = c().querySelector(`[data-dtin=${k}]`); i.value = v; i.dispatchEvent(new Event('input', { bubbles: true })); };
    Object.assign(out, { n: list.querySelectorAll('.dtc').length, t: c().dataset.dt, px: c().querySelector('.px').innerText, why: c().querySelector('.dtw').innerText, plan: plan(), near: list.innerText.includes('DAYB'), since: !!c().querySelector('[data-dtsince]'), exit: !!c().querySelector('[data-dtexit]'), say: !!list.querySelector('[data-dtsay]').getClientRects().length,
      hid: !list.querySelector('[data-dttest]').getClientRects().length && !c().querySelector('[data-dtdet]').getClientRects().length, html: !!c().querySelector('.nm b'), off: list.innerText.includes('DAYC'), rows: list.querySelectorAll('.q').length });
    c().querySelector('[data-dtcalc]').click(); await wait(100); put('e', '10.2'); out.bad = !!c().querySelector('.dtbad') && !c().querySelector('[data-dtout]'); put('s', '10'); put('n', '40'); out.mine = plan();
    px = 10.3; document.getElementById('scan').click(); await wait(900); out.broke = c().querySelector('[data-dtz=sup]').className; out.kept = plan().includes('10.20');
    c().querySelector('[data-dtmore]').click(); await wait(200); out.det = [c().querySelectorAll('svg [data-zone]').length > 0, !!c().querySelector('[data-dtdet] .askhawk'), !c().querySelector(':scope>.askhawk,:scope>.dropbox')];
    c().querySelector('[data-dtreset]').click(); await wait(100); out.reset = plan().includes('11.00'); window.fetch = F0; localStorage.removeItem('bh.dtme'); return out;
  });
  ok(!dp.errs.length && dtr && dtr.eg && dtr.stage === 'advanced' && dtr.now === 'advanced' && dtr.top && dtr.opts === 'day,simple,fade' && dtr.track === 'accum,pre' && dtr.both && dtr.stay === 'pre' && dtr.n === 1 && dtr.t === 'DAYA' && dtr.px.includes('11.20') && /40 مليون دولار/.test(dtr.why) && dtr.why.includes('$10.00') && /6\.0.*ضعف/.test(dtr.why) && dtr.plan.includes('10.48') && / 45 /.test(dtr.plan) && !dtr.near && dtr.since && dtr.exit && !dtr.off && dtr.say && dtr.hid && !dtr.html && !dtr.rows && dtr.bad && /40 /.test(dtr.mine) && dtr.mine.includes('$8.7') && dtr.broke === 'x' && dtr.kept && dtr.det.every(Boolean) && dtr.reset, `Day Trade shows only the stock over the bar, explains it, and recalculates on typed numbers (${JSON.stringify(dtr)} ${dp.errs[0] || ''})`);
  // مراجعة جلسة فاتت: بتتعرض باسم يومها بعد ما تخلص، ويوم الجلسة الجاية قبل القايمة ما بتتعرضش على إنها بتاعته
  const last = fs.readFileSync(new URL('../data/daytrade_last.json', import.meta.url), 'utf8'), seen = {};
  for (const [k, at] of [['old', '2027-01-02T12:00:00Z'], ['early', '2027-01-04T13:00:00Z']]) {
    const q = await open(at); await safeEval(q.p, `window.__set = ${setSel}`);
    seen[k] = await safeEval(q.p, async body => { const F0 = window.fetch; window.fetch = (u, o) => String(u).includes('daytrade.json') ? Promise.resolve(new Response(body)) : F0(u, o);
      __set('mkt', 'US'); __set('stratSel', 'day'); await new Promise(r => setTimeout(r, 1200)); return document.getElementById('list').innerText.slice(0, 220); }, last);
    await q.ctx.close();
  }
  ok(/31/.test(seen.old) && /مفيش سهم كان قوي/.test(seen.old) && seen.early.includes('أقوى أسهم اليوم') && !seen.early.includes('كان قوي'), `a past session shows under its own date and never as today's (${JSON.stringify(seen)})`);
  // خطة قبل الفتح: 8:35 نيويورك في يوم القايمة. PREA عليه ورق طرح، وPREQ أخباره مش مؤكدة، فالخطة لـ PREB بس
  const pf = JSON.parse(fs.readFileSync(path.join(SITE, 'data', 'api', 'premarket.json'), 'utf8')), pp = await open(new Date(Date.parse(pf.generated_at) + 5 * 60e3).toISOString());
  await safeEval(pp.p, `window.__set = ${setSel}`);
  const plan = await safeEval(pp.p, async () => {
    __set('mkt', 'US'); __set('stratSel', 'pre'); await new Promise(r => setTimeout(r, 1500));
    const of = t => [...document.querySelectorAll('#list .prb')].find(c => c.querySelector('.tk .tk').textContent === t)?.querySelector('[data-preplan]');
    return { a: of('PREA')?.dataset.preplan, q: of('PREQ')?.dataset.preplan, b: of('PREB')?.dataset.preplan, nums: [...(of('PREB')?.querySelectorAll('.num') || [])].map(x => x.textContent).join(' '), note: !!document.querySelector('#list [data-preplannote]'),
      hid: [...document.querySelectorAll('#list .softnote')].every(e => !e.getClientRects().length), says: !!of('PREB')?.innerText.includes('ما كسبتش في الاختبار') };   // الشرح مخفي زي باقي المودات، ونتيجة الاختبار على الكارت نفسه
  });
  ok(!pp.errs.length && plan && plan.a === 'news' && plan.q === 'unsure' && plan.b === 'ok' && plan.nums === '$15.68 $15.36 $16.32 31' && plan.note && plan.hid && plan.says, `the pre-market plan shows before the open, and not on an offering or unconfirmed news (${JSON.stringify(plan)} ${pp.errs[0] || ''})`);
  // حركات لسه بادئة: قرايتين من المصدر بينهم 6 دقايق، وPREN لسه تحت حد سيولة القايمة. الساعة بتتقدم من غير استنى
  const st = await safeEval(pp.p, async cols => {
    const t0 = Date.now(), D0 = Date.now, F0 = window.fetch, at = (px, v) => ({ data: [{ d: cols.map(c => ({ name: 'PREN', description: 'PREN <b>x</b>', type: 'stock', typespecs: ['common'], close: 4, premarket_close: px, premarket_change: (px / 4 - 1) * 100, premarket_volume: v, premarket_high: px, premarket_low: 4, average_volume_10d_calc: 1e6, premarket_time: t0 / 1000 })[c] ?? null) },
      { d: cols.map(c => ({ name: 'PREB', description: 'PREB', type: 'stock', typespecs: ['common'], close: 15, premarket_close: 15, premarket_change: 1, premarket_volume: 9e5, premarket_high: 15, premarket_low: 15, average_volume_10d_calc: 1e6, premarket_time: t0 / 1000 })[c] ?? null) }] });
    let feed = at(4.1, 20000); window.fetch = (u, o) => String(u).includes('scanner.tradingview.com') ? Promise.resolve(new Response(JSON.stringify(feed))) : F0(u, o);
    const q = () => document.querySelector('#list [data-prestarts]'), load = async () => { document.getElementById('scan').click(); await new Promise(r => setTimeout(r, 1200)); };
    const out = { off: q()?.dataset.prestarts }; await load(); out.wait = q()?.dataset.prestarts;
    Date.now = () => D0() + 6 * 60e3; feed = at(4.6, 80000); await load();
    Object.assign(out, { on: q()?.dataset.prestarts, st: q()?.querySelector('[data-prestart]')?.dataset.prestart, text: q()?.querySelector('[data-prestart]')?.innerText || '', note: !!q()?.querySelector('[data-prestartnote]'), hid: !q()?.querySelector('[data-prestartnote]')?.getClientRects().length, says: !!q()?.innerText.includes('خسر في الاختبار') });
    Date.now = D0; window.fetch = F0; return out;
  }, pf.live.body.columns);
  ok(!pp.errs.length && st && st.off === 'off' && st.wait === 'wait' && st.on === 'on' && st.st === 'on' && st.text.includes('PREN') && st.text.includes('$4.10') && st.note && st.hid && st.says, `a move that is just starting shows before the open (${JSON.stringify(st)} ${pp.errs[0] || ''})`);
  await pp.ctx.close();
  // يوم إجازة: الصفحة بتقول مفيش خطط ليه وإمتى الجاية
  const ph = await open('2027-01-01T17:00:00Z'); await safeEval(ph.p, `window.__set = ${setSel}`);
  const shut = await safeEval(ph.p, async () => { __set('mkt', 'US'); __set('stratSel', 'pre'); await new Promise(r => setTimeout(r, 1500)); const e = document.querySelector('#list [data-prenext]'); return { d: e?.dataset.prenext, t: e?.innerText, h: e?.getBoundingClientRect().height > 0 }; });
  ok(shut && shut.d === '2027-01-04' && /إجازة/.test(shut.t) && /11:00/.test(shut.t) && shut.h, `on a market holiday Pre Market says why there are no plans and when the next ones start (${JSON.stringify(shut)})`);
  await ph.ctx.close();
  await safeEval(a.p, () => { __set('mkt', 'US'); __set('stratSel', 'simple'); });
  await sleep(600);
  // ---- الجرس: البيان اللي فاضل عليه أقل من ساعة بيتعد عليه، وبيفتح تفاصيله ومنها تاب السوق ----
  const bell = await safeEval(a.p, async () => {
    const b = document.getElementById('bellBtn'), d = document.getElementById('sheet'), out = { n: b.dataset.n, on: b.classList.contains('dotted') };
    b.click(); out.text = d.innerText; d.querySelector('[data-econgo]')?.click(); await new Promise(r => setTimeout(r, 300));
    out.shut = !d.open; out.tab = document.querySelector('.tab[aria-selected=true]')?.dataset.k; return out;
  });
  ok(bell && bell.on && bell.n === '1' && bell.text.includes('CPI') && bell.shut && bell.tab === 'all', `the bell counts data due within the hour, explains it and opens the Market tab (${bell && bell.n})`);
  // ---- تاب «السوق»: النبذة بتتفتح في أي وضع من غير ما الوضع يتغيّر، والتابات تحت بتاعة الوضع بس ----
  const mkt = await safeEval(a.p, async () => {
    const wait = () => new Promise(r => setTimeout(r, 300)), out = {};
    const tab = k => document.querySelector(`.tab[data-k=${k}]`), on = () => document.querySelector('.tab[aria-selected=true]')?.dataset.k;
    for (const m of ['advanced', 'fade', 'accum', 'pre', 'simple']) {
      __set('stratSel', m); await wait();
      const home = on(); document.querySelector('[data-qone]').click(); const opened = !document.getElementById('oneBox').hidden;
      tab('all').click(); await wait(); out.box = (out.box ?? true) && opened && document.getElementById('oneBox').hidden;
      out[m] = { home, mode: localStorage.getItem('bh.strat'), on: on(), brief: !!document.querySelector('#list .mkt .mks b'), stocks: document.querySelectorAll('#list .pick').length, tabs: [...document.querySelectorAll('#tabs .tab')].map(b => b.dataset.k).join() };
    }
    return out;
  });
  ok(mkt && ['advanced', 'fade', 'accum', 'pre', 'simple'].every(m => mkt[m].mode === m && mkt[m].on === 'all' && mkt[m].brief), `the Market tab shows the brief and keeps the chosen mode (${mkt && JSON.stringify(mkt)})`);
  // ---- أخبار السوق في تاب «السوق»: جديد وقديم، شرح بيتفتح، ونص المصدر ما بيتنفذش ----
  const mn = await safeEval(a.p, () => { const e = [...document.querySelectorAll('#list .mkt [data-mnews]')], d = e[0]?.querySelector('details.nmore'); if (d) d.open = true;
    return { n: e.length, cls: e.map(x => x.className).join('|'), age: e.map(x => x.querySelector('.nage')?.textContent), more: d?.innerText, html: !!d?.querySelector('p b'), brief: e[1]?.innerText, links: e.map(x => x.querySelector('.nhd a')?.href || ''), ask: e.map(x => !!x.querySelector('[data-explain]')).join() }; });
  ok(mn && mn.n === 2 && mn.cls === 'nit new|nit old' && mn.age[0].startsWith('جديد') && mn.age[1].startsWith('قديم'), `the Market tab marks its news as new or old (${mn && mn.age})`);
  ok(mn && mn.more.includes('شرح أطول') && !mn.html && mn.brief.includes('What the source itself says') && mn.ask === 'false,true' && mn.links.join() === 'https://example.com/market,', 'each market story has an explanation or a way to get one, and unsafe text and links stay inert');
  ok(mkt && mkt.box, 'the Analyze box opens from its button and closes when another tab is opened');
  ok(mkt && mkt.advanced.tabs === 'dlong,trades,wl,all' && mkt.fade.tabs === 'dfade,trades,wl,all' && !mkt.advanced.stocks && !mkt.fade.stocks && mkt.simple.stocks > 0 && [mkt.advanced.home, mkt.fade.home, mkt.simple.home].join() === 'dlong,dfade,hawk', 'each mode shows only its own tabs and stocks');
  const i = a.text.indexOf(REF.ticker);
  ok(i >= 0, `the published pick ${REF.ticker} is on the board`);
  const card = row ? row.text : '';
  const money = v => '$' + Number(v).toFixed(2);
  ok(card.includes(money(REF.target)), `card target = published target ${money(REF.target)}`);
  ok(card.includes(money(REF.stop)), `card stop = published stop ${money(REF.stop)}`);
  ok(card.includes(Number(REF.rr).toFixed(2) + '×'), `card rr = published rr ${REF.rr}`);
  ok(!a.text.includes('نسخة محفوظة'), 'the board is the published file, not a saved copy');
  // ---- 5: رقم النسخة ظاهر على الصفحة + أدوات النسخ الاحتياطي موجودة ----
  const bv = await safeEval(a.p, () => { const e = document.getElementById('buildv'); return e ? { shown: e.textContent.trim(), title: e.title } : null; });
  ok(!!bv && bv.shown && BUILD.startsWith(bv.shown), `the page shows its build number (${bv && bv.shown} vs build ${BUILD})`);
  ok(!!(await safeEval(a.p, () => !!(document.getElementById('bkExport') && document.getElementById('bkImport') && window.BHBackup && window.BHPage && window.BHPage.exportData && window.BHPage.importData))),
    'export/import controls, BHBackup and BHPage are on the page');
  // ---- 6: دورة تصدير→استيراد كاملة في المتصفح: الإعدادات بترجع زي ما هي ----
  const rt = await safeEval(a.p, () => {
    const B = window.BHBackup;
    localStorage.setItem('bh.lang', 'en');
    localStorage.setItem('us-screener.v1.capital', '1234');
    const d = B.build(localStorage, { trades: [{ id: 'x1', t: 'AAPL' }], watch: [{ m: 'US', t: 'SHOP' }], log: [] }, '2026-01-01T00:00:00Z');
    const json = JSON.stringify(d);
    localStorage.clear();
    const sum = B.summarize(JSON.parse(json));
    const out = B.merge({ local: {}, cloud: {} }, JSON.parse(json));
    Object.keys(out.local).forEach(k => localStorage.setItem(k, out.local[k]));
    return { cap: localStorage.getItem('us-screener.v1.capital'), lang: localStorage.getItem('bh.lang'),
      trades: out.trades.length, watch: out.watch.length, sumOk: sum.ok, sumSettings: sum.settings };
  });
  ok(!!rt && rt.sumOk && rt.cap === '1234' && rt.lang === 'en' && rt.trades === 1 && rt.watch === 1,
    'export -> import round trip in a browser restores settings, trades and watchlist');
  // ---- 6ب: نفس الدورة من الزرار نفسه: تصدير → ملف → استيراد في جهاز فاضي ----
  await a.p.evaluate(() => { localStorage.setItem('us-screener.v1.capital', '4321'); localStorage.setItem('bh.theme', 'light'); });
  await a.p.click('#menuBtn');
  await a.p.click('#infoBtn');   // أدوات النسخ الاحتياطي في الفوتر، والفوتر ورا زرار i
  await a.p.click('#bkExport');
  await sleep(800);
  const exported = await a.p.evaluate(() => { const t = document.getElementById('bkText'); return t && t.value ? t.value : null; });
  ok(!!exported && JSON.parse(exported).app === 'besshawk', 'the export button produces a BessHawk backup JSON');
  const c2 = await browser.createBrowserContext();
  const p2 = await c2.newPage();
  await p2.setRequestInterception(true);
  p2.on('request', r => (r.url().startsWith(ORIGIN) || r.url().startsWith('data:')) ? r.continue() : r.abort());
  await p2.goto(`${ORIGIN}${BASE}/${BUILD}/index.html`, { waitUntil: 'networkidle2', timeout: 30000 });
  await sleep(5000);
  const ui = await p2.evaluate(async (txt) => {
    window.confirm = () => true;                                  // زي ما المستخدم دوس «نكمّل»
    const f = new File([txt], 'besshawk-backup.json', { type: 'application/json' });
    const dt = new DataTransfer(); dt.items.add(f);
    const inp = document.getElementById('bkImport'); inp.files = dt.files;
    inp.dispatchEvent(new Event('change'));
    await new Promise(r => setTimeout(r, 1500));
    return { cap: localStorage.getItem('us-screener.v1.capital'), theme: localStorage.getItem('bh.theme'),
      msg: (document.getElementById('bkmsg') || {}).textContent || '' };
  }, exported);
  ok(ui && ui.cap === '4321' && ui.theme === 'light', `importing the exported file in a fresh device restores the settings (capital ${ui && ui.cap})`);
  ok(!!ui && /تم:|Done:/.test(ui.msg), 'the import reports what it did');
  await c2.close();
  // ---- 7: أمان الشاشة (safe-area) مش صفر: 44px فوق و34px تحت — مفيش سحب أفقي ----
  for (const w of [360, 390]) {
    await a.p.setViewport({ width: w, height: 780, deviceScaleFactor: 3, isMobile: true, hasTouch: true });
    await a.p.evaluate(() => {
      let st = document.getElementById('sa-test'); if (st) return;
      st = document.createElement('style'); st.id = 'sa-test';
      st.textContent = '.wrap{padding-left:44px;padding-right:44px;padding-bottom:34px}.hero{padding-top:calc(18px + 44px)}';
      document.head.appendChild(st);
    });
    await sleep(600);
    const m = await safeEval(a.p, () => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth }));
    ok(m && m.sw <= m.cw + 1, `no horizontal scroll with 44/34 safe-area at ${w}px (scrollWidth ${m && m.sw} vs clientWidth ${m && m.cw})`);
  }
  await a.p.evaluate(() => { const st = document.getElementById('sa-test'); if (st) st.remove(); });
  // ---- دقة السكرينر برة Claude: من ملف السيرفر، ودوسة «قيّم» لازم ترد جنب الزرار ----
  const acc = await safeEval(a.p, async () => {
    const wait = () => new Promise(r => setTimeout(r, 900));
    document.getElementById('menuBtn').click(); document.querySelector('[data-menu="acc"]').click(); await wait();
    const box = () => document.querySelector('#list .acc'), nums = box() ? box().querySelectorAll('.big .num').length : 0;
    const b = document.querySelector('[data-accsrv]'); if (b) { b.click(); await wait(); }
    const sum = (document.querySelector('.acc .accsum') || {}).innerText || '';
    return { nums, sum: sum.length > 40 && !/NaN|undefined|null/.test(sum), msg: box() ? (box().querySelector('[role="status"]') || {}).innerText : null };
  });
  ok(acc && acc.sum && acc.nums === 4 && /\d/.test(acc.msg || ''), 'the accuracy tab shows the server result and the evaluate button answers: ' + JSON.stringify(acc));
  await a.ctx.close();

  // ---- يوم إجازة البورصة: مكتوب فوق في كل مود إن السوق مقفول والأسعار من أنهي جلسة، ومفيش كلام «النهارده» عن السوق ----
  const [hol, day] = await Promise.all([open('2026-12-25T15:00:00Z'), open('2026-12-22T16:00:00Z')]);
  for (const m of ['simple', 'advanced', 'fade', 'accum', 'pre']) {
    await safeEval(hol.p, `(${setSel})('stratSel', '${m}')`); await sleep(800);
    const h = await safeEval(hol.p, () => ({ note: document.getElementById('closedNote').innerText, text: document.body.innerText }));
    ok(h && /مقفولة النهارده/.test(h.note) && /الاثنين 28 ديسمبر/.test(h.note), `${m}: a market holiday is announced with the next session`);
    ok(h && !/السوق النهارده|صيد النهارده|500 النهارده/.test(h.text), `${m}: a market holiday is not described as a session of today`);
  }
  ok(hol.errs.length === 0, 'no JavaScript error on a market holiday');
  ok((await safeEval(day.p, () => document.getElementById('closedNote').innerText)) === '', 'an open day shows no closed-market note');
  await hol.ctx.close(); await day.ctx.close();

  // ---- 4: الملف المنشور مش موجود: لازم الصفحة تقول كده ----
  const scan = path.join(SITE, 'data/api/scan.json');
  const keep = scan + '.smoke';
  fs.renameSync(scan, keep);
  try {
    const b = await open();
    ok(b.errs.length === 0, 'no JavaScript error when the published file is missing');
    ok(b.navs.length === 1, 'no reload loop when the published file is missing');
    ok(!b.text.includes(REF.ticker), 'no board is invented when the published file is missing');
    ok(/مش قادر أجيب الملف|Could not fetch|could not fetch/.test(b.text), 'the page says it could not read the published file');
    await b.ctx.close();
  } finally { fs.renameSync(keep, scan); }
} finally {
  await browser.close();
  server.close();
}
console.log(fails.length ? `\n${fails.length} smoke check(s) failed` : '\nall smoke checks passed');
process.exit(fails.length ? 1 : 0);
