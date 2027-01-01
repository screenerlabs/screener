// عطل 22 ديسمبر في متصفح حقيقي، بالساعة متثبتة على 09:05 نيويورك يوم 22 ديسمبر 2026:
//   1) ملف ما قبل الفتح اللي اتنشر فعلاً (أرقام 21 ديسمبر): الصفحة تقول «مفيش بيانات» وما تعرضش 31.96% كأنها النهارده
//   2) ملف سليم: السعر ونسبة النهارده
//   3) صف محفوظ في المتصفح بسعر قديم بياخد السعر والنسبة المنشورين مع بعض
//   4) الملف الأساسي ناقص: آخر نسخة سليمة ومكتوب عليها قديمة من إمتى
//   5) بناء جديد مش مكتمل: صفحة الفتح تفتح آخر بناء مكتمل، والتاب المفتوح يفضل مكانه
//   6) الجذر المتخزن بيشاور على بناء قديم: مفيش لفة
//   7) بناء جديد مكتمل: التاب المفتوح بيتنقل عليه مرة واحدة
// usage: node ci/session_smoke.mjs --site site --build abcdef1 [--shots DIR]   (بيشتغل على نسخة من site)
import http from 'node:http';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import puppeteer from 'puppeteer-core';

const arg = k => { const i = process.argv.indexOf('--' + k); return i > 0 ? process.argv[i + 1] : undefined; };
const BUILD = arg('build'), SHOTS = arg('shots'), NOW = Date.parse('2026-12-22T14:05:00Z');
const SITE = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'bh-smoke-')), 'site');
fs.cpSync(path.resolve(arg('site')), SITE, { recursive: true });
const fails = [], sleep = ms => new Promise(r => setTimeout(r, ms));
const ok = (c, m) => { console.log((c ? 'ok   ' : 'FAIL ') + m); if (!c) fails.push(m); };

const write = (f, j) => { const p = path.join(SITE, f); fs.mkdirSync(path.dirname(p), { recursive: true }); fs.writeFileSync(p, typeof j === 'string' ? j : JSON.stringify(j)); };
const row = (t, price, chg, d) => ({ ticker: t, name: t, price, changePct: chg, volume: 9e6, avgVolume: 3e6, relVolume: 3, dollar20: 2e8, grade: 'A', fin: 82, newScore: 0.9, newRank: 0.95,
  atr: price * 0.03, plan: { entry: price, stop: +(price * 0.94).toFixed(2), target: +(price * 1.15).toFixed(2), rr: 2.5, maxDays: 20 }, close: price, levels: {}, priceDate: d, chgDate: d });
const names = Array.from({ length: 40 }, (_, i) => ['T' + String.fromCharCode(65 + (i % 26)) + String.fromCharCode(65 + (i / 26 | 0)), 5 + i / 4]);
const D21 = '2026-12-21', D22 = '2026-12-22';
const stocks = [row('CARS', 16.93, 31.96, D21), ...names.map(([t, p]) => row(t, p, 1.5, D21))];
const board = { generated_at: '2026-12-22T07:57:54Z', asOf: '2026-12-21 16:00 ET', session: 'closed', stocks, top5: [],
  picks: stocks.slice(0, 1).map(s => ({ t: s.ticker, name: s.name, price: s.price, chg: s.changePct, priceDate: D21, chgDate: D21, grade: 'A', newScore: .9, newRank: .95, atr: s.atr, stop: s.plan.stop, target: s.plan.target, rr: 2.5, horizon: 20, fin: 82, noData: false, levels: {} })),
  dataSession: { market: 'US', date: D21, phase: 'closed', priceTime: '2026-12-21T21:00:00Z', fetchedAt: '2026-12-22T07:57:54Z' } };
const asWas = { ...board, dataSession: undefined, generated_at: '2026-12-22T14:04:09Z', asOf: '2026-12-22 09:04 ET — بيانات جلسة ما قبل الافتتاح', session: 'premarket' };
const good = { ...asWas, asOf: '2026-12-22 09:00 ET — ما قبل الافتتاح', dataSession: { market: 'US', date: D22, phase: 'premarket', priceTime: '2026-12-22T14:00:00Z', fetchedAt: '2026-12-22T14:04:09Z' }, picks: [],
  stocks: [{ ...row('CARS', 16.98, 0.2953, D22), prevClose: 16.93, pmHigh: 17.1, pmLow: 16.8 }, { ...row('TAA', 6, 20, D22), prevClose: 5, pmHigh: 6.1, pmLow: 5.2 }, ...names.slice(1).map(([t, p]) => ({ ...row(t, p * 1.01, 1, D22), prevClose: p }))] };
const version = (v, at = 'x') => write('version.json', { v, commit: 'c', at, stocks: 41 });
const SCAN = 'data/api/scan.json', PRE = 'data/api/scan_preopen.json';
write(SCAN, board); write(PRE, asWas); version(BUILD);

let cachedRoot = null;                    // محاكاة كاش المتصفح: الجذر بيرجع بنسخته القديمة
const server = http.createServer((q, r) => {
  const u = new URL(q.url, 'http://x').pathname;
  let f = path.join(SITE, u.replace(/^\/screener/, ''));
  if (f.endsWith('/')) f += 'index.html';
  if (u === '/screener/' && cachedRoot) { r.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' }); return r.end(cachedRoot); }
  if (!u.startsWith('/screener/') || !fs.existsSync(f)) { r.writeHead(404); return r.end(); }
  r.writeHead(200, { 'Content-Type': f.endsWith('.html') ? 'text/html; charset=utf-8' : f.endsWith('.js') ? 'text/javascript' : 'application/json', 'Cache-Control': 'no-store' });
  fs.createReadStream(f).pipe(r);
});
await new Promise(r => server.listen(0, '127.0.0.1', r));
const O = `http://127.0.0.1:${server.address().port}/screener/`;
const browser = await puppeteer.launch({ executablePath: process.env.CHROME_PATH || '/usr/bin/google-chrome', args: ['--no-sandbox'] });
async function open(p0, { strat = 'simple', wait = 4500, seed } = {}) {
  const ctx = await browser.createBrowserContext(), p = await ctx.newPage(), navs = [], errs = [];
  await p.setViewport({ width: 420, height: 900 });
  await p.evaluateOnNewDocument((now, strat, seed) => {
    const R = Date, t0 = R.now();
    window.Date = class extends R { constructor(...a) { a.length ? super(...a) : super(now + R.now() - t0); } static now() { return now + R.now() - t0; } };
    if (localStorage.getItem('bh.strat') == null) { localStorage.setItem('bh.strat', strat); for (const k in seed || {}) localStorage.setItem(k, seed[k]); }
  }, NOW, strat, seed);
  await p.setRequestInterception(true);
  p.on('request', r => r.url().startsWith(O) ? r.continue() : r.abort());
  p.on('pageerror', e => errs.push(e.message));
  p.on('framenavigated', f => { if (f === p.mainFrame()) navs.push(f.url().slice(O.length)); });
  await p.goto(O + p0, { waitUntil: 'load' });
  await sleep(wait);
  if (strat === 'advanced') await p.evaluate(() => document.querySelector('#list [data-daystage=advanced]').click());   // قبل الفتح Day Trade بيفتح على Pre Market، والفحص ده على Gainers
  return { p, ctx, navs, errs, text: await p.evaluate(() => document.body.innerText).catch(() => '') };
}
const shot = async (a, n) => { if (SHOTS) await a.p.screenshot({ path: path.join(SHOTS, n + '.png'), fullPage: false }); };
const show = (a, sel) => a.p.evaluate(s => { const e = [...document.querySelectorAll('section,.pick')].find(x => x.innerText.includes(s)); if (e) e.scrollIntoView(); }, sel);
const other = BUILD === 'abcdef0' ? 'abcdef1' : 'abcdef0';
const shell = fs.readFileSync(path.join(SITE, BUILD, 'index.html'), 'utf8').replaceAll(BUILD, other);

try {
  let [a, b] = await Promise.all([open(BUILD + '/', { strat: 'advanced' }), open(BUILD + '/')]);
  ok(!a.errs.length && !b.errs.length, 'no JavaScript error ' + [...a.errs, ...b.errs].join(' | '));
  ok(a.text.includes('مفيش بيانات ما قبل الافتتاح'), 'the real 22 Dec file is refused: «مفيش بيانات ما قبل الافتتاح»');
  ok(!a.text.includes('31.96'), "yesterday's +31.96% is not shown as a pre-market gap");
  await show(a, 'مفيش بيانات ما قبل الافتتاح'); await shot(a, '1-refused');
  const i = b.text.indexOf('CARS'), card = b.text.slice(i, i + 400);
  ok(i >= 0 && /21\/12\s*\+31\.96%/.test(card), "the board card names the percent's session: " + JSON.stringify((card.match(/.*%.*/) || [''])[0]));
  await show(b, 'CARS'); await shot(b, '2-board-card');
  // 3: صف محفوظ بسعر ونسبة من جلسة أقدم
  const snap = await b.p.evaluate(() => { for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i), v = localStorage.getItem(k); if (v && v.includes('"snapV"')) return [k, v]; } return null; });
  ok(!!snap, 'the page keeps a snapshot');
  const s = JSON.parse(snap[1]); for (const x of s.stocks) if (x.t === 'CARS') Object.assign(x, { price: 12.83, chg: -2, priceDate: '2026-12-18', chgDate: '2026-12-18' });
  write(PRE, good);
  const last = fs.existsSync(path.join(SITE, 'data/last-good')); ok(last, 'the last good copy ships with the site');
  let c;
  [a, c] = await Promise.all([open(BUILD + '/', { strat: 'advanced' }), open(BUILD + '/', { seed: { [snap[0]]: JSON.stringify(s) } })]);
  ok(a.text.includes('TAA') && a.text.includes('+20.00%') && !a.text.includes('مفيش بيانات ما قبل الافتتاح'), "a file made of today's pre-market bars is shown");
  await show(a, 'TAA'); await shot(a, '3-good');
  const k = c.text.indexOf('CARS'), old = c.text.slice(k, k + 400);
  ok(old.includes('16.93') && !old.includes('12.83'), 'a row saved in the browser takes the published price and percent together');
  // 4
  fs.renameSync(path.join(SITE, SCAN), path.join(SITE, 'gone.json'));
  write('data/last-good/scan.json', { ...board, generated_at: '2026-12-21T21:05:00Z' });
  // 5: version.json بيشاور على بناء نصه بس وصل
  version(other); write(other + '/index.html', shell.slice(0, shell.length / 2));
  [a, b] = await Promise.all([open(BUILD + '/', { wait: 6000 }), open('', { wait: 6000 })]);
  ok(a.text.includes('CARS') && /قديمة من 2026-12-21/.test(a.text), 'missing board: the last good copy is shown with its stale-since time');
  await a.p.evaluate(() => scrollTo(0, 0)); await shot(a, '4-last-good');
  ok(a.navs.length === 1 && a.navs[0] === BUILD + '/', 'an open tab stays on its build while the new one is incomplete: ' + a.navs);
  ok(b.navs.length <= 3 && b.navs.at(-1) === BUILD + '/' && b.navs.filter(x => x === '').length === 1, 'the opening page falls back to its own complete build: ' + JSON.stringify(b.navs));
  // 6: الجذر المتخزن بتاع النهارده بالحرف (meta refresh على c29daa1)، وc29daa1 بقى بناء قديم
  fs.renameSync(path.join(SITE, 'gone.json'), path.join(SITE, SCAN)); version(BUILD);
  const rootHtml = fs.readFileSync(path.join(SITE, 'index.html'), 'utf8');
  cachedRoot = '<!doctype html><html><head><meta http-equiv="refresh" content="0;url=./0dcee49/"></head><body>old root</body></html>';
  b = await open('', { wait: 6000 }); cachedRoot = null;
  ok(b.navs.length === 3 && b.navs.at(-1) === BUILD + '/', 'a cached root pointing at an old build does not loop: ' + JSON.stringify(b.navs));
  // 7
  version(other); write(other + '/index.html', shell); write('index.html', rootHtml);
  b = await open(BUILD + '/', { wait: 7000 });
  ok(b.navs.join() === `${BUILD}/,${other}/`, 'an open tab moves once to a complete new build: ' + JSON.stringify(b.navs));
} finally { await browser.close(); server.close(); fs.rmSync(path.dirname(SITE), { recursive: true, force: true }); }
console.log(fails.length ? `\n${fails.length} session check(s) failed` : '\nall session checks passed');
process.exit(fails.length ? 1 : 0);
