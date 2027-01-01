// مفيش أي حاجة تخرج بره شاشة الموبايل، والصفحة نفسها ما تتسحبش بالعرض.
// scrollWidth لوحده مش كفاية: الصفحة عليها overflow-x:clip فالعنصر العريض بيتقص من غير ما الرقم يتغير.
// عشان كده بنقيس مكان كل عنصر ظاهر، على كل المقاسات × الاستراتيجيات × السوقين × اللغتين × كل التابات والتفاصيل مفتوحة.
// usage: node ci/mobile_overflow.mjs --site site --build abcdef1 --base /screener
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import puppeteer from 'puppeteer-core';

const arg = k => { const i = process.argv.indexOf('--' + k); return i > 0 ? process.argv[i + 1] : undefined; };
const SITE = path.resolve(arg('site') || 'site');
const BUILD = arg('build');
const BASE = arg('base') ?? '/screener';
const CHROME = arg('chrome') || process.env.CHROME_PATH || '/usr/bin/google-chrome';
const WIDTHS = [320, 375, 390, 428];
const fails = [];
const sleep = ms => new Promise(r => setTimeout(r, ms));
const ok = (cond, msg) => { console.log((cond ? 'ok   ' : 'FAIL ') + msg); if (!cond) fails.push(msg); };

// أسوأ نص ممكن: اسم شركة طويل وخبر فيه لينك من غير ولا مسافة
const LONG = 'https://example.com/' + 'averyveryverylongunbrokenheadline'.repeat(6);
function stress(buf) {
  const d = JSON.parse(buf);
  for (const s of (d.stocks || []).slice(0, 8)) { s.name = 'International Consolidated Biopharmaceutical Holdings Corporation Limited'; s.headline = LONG; }
  for (const s of d.picks || []) s.name = 'International Consolidated Biopharmaceutical Holdings Corporation Limited';
  return JSON.stringify(d);
}
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.json': 'application/json', '.png': 'image/png', '.webmanifest': 'application/manifest+json' };
const server = http.createServer((req, res) => {
  const u = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  const f = path.join(SITE, u.slice(BASE.length));
  if (!u.startsWith(BASE + '/') || !f.startsWith(SITE) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'Content-Type': TYPES[path.extname(f)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
  const body = fs.readFileSync(f);
  res.end(/\/scan\.json$/.test(f) ? stress(body) : body);
});
await new Promise(r => server.listen(0, '127.0.0.1', r));
const ORIGIN = `http://127.0.0.1:${server.address().port}`;

// العناصر اللي بره الشاشة. المسموح بس: اللي جوه حاوية بتتسحب بالعرض وهي نفسها جوه الشاشة.
function outside() {
  const W = document.documentElement.clientWidth, out = [];
  for (const e of document.querySelectorAll('body *')) {
    const r = e.getBoundingClientRect();
    if (!r.width || !r.height || (r.left >= -1 && r.right <= W + 1)) continue;
    let a = e.parentElement;
    while (a && a !== document.body && !/auto|scroll/.test(getComputedStyle(a).overflowX)) a = a.parentElement;
    if (a && a !== document.body) continue;
    out.push(`${e.tagName.toLowerCase()}${e.id ? '#' + e.id : ''}${e.classList.length ? '.' + [...e.classList].join('.') : ''} [${Math.round(r.left)}..${Math.round(r.right)}]`);
  }
  const sw = document.documentElement.scrollWidth;
  if (sw > W + 1) out.push(`page scrollWidth ${sw} > ${W}`);
  return out;
}

const browser = await puppeteer.launch({ executablePath: CHROME, args: ['--no-sandbox'] });
async function open(w) {
  const ctx = await browser.createBrowserContext();
  const p = await ctx.newPage();
  await p.setViewport({ width: w, height: 844, deviceScaleFactor: 1, isMobile: true, hasTouch: true });
  await p.setRequestInterception(true);
  p.on('request', r => (r.url().startsWith(ORIGIN) || r.url().startsWith('data:')) ? r.continue() : r.abort());
  await p.goto(`${ORIGIN}${BASE}/${BUILD}/index.html`, { waitUntil: 'networkidle2', timeout: 30000 });
  await p.waitForFunction(() => document.querySelectorAll('.tab').length > 2, { timeout: 15000 });
  await sleep(1500);
  return { ctx, p };
}

async function sweep(w) {
  const { ctx, p } = await open(w);
  const bad = [];
  let states = 0;
  for (const lang of ['ar', 'en']) for (const mkt of ['US', 'EGX']) for (const strat of mkt === 'US' ? ['simple', 'fade', 'advanced', 'accum', 'pre'] : ['simple', 'advanced', 'fade', 'accum']) {
    const in3 = mkt === 'US' && ['advanced', 'accum', 'pre'].includes(strat);   // قوايم جوه Day Trade
    for (const [id, v] of [['langSel', lang], ['mkt', mkt], ['stratSel', in3 ? 'day' : strat]]) {
      if (await p.$eval('#' + id, (e, x) => e.value !== x, v)) { await p.select('#' + id, v); await sleep(500); }
    }
    if (in3) { await p.evaluate(k => { document.querySelector(`.tab[data-k^=d]`)?.click(); document.querySelector(`#list [data-daystage=${k}]`).click(); }, strat); await sleep(400); }
    const n = await p.$$eval('.tab', e => e.length);
    for (let i = 0; i < n; i++) {
      await p.evaluate(k => { const t = document.querySelectorAll('.tab')[k]; if (t) t.click(); }, i);
      await sleep(80);
      await p.evaluate(() => {
        document.querySelectorAll('details').forEach(d => { d.open = true; });
        // سطر «فحص الأرقام» بيوصل متأخر من verify.json، فبنملاه بأطول نتيجة عشان يتقاس كل مرة
        const g = document.getElementById('gateLine');
        if (g) g.innerHTML = ' · <span class="chip good">number check: passed (1240 rows checked, 0 hard failures, 38 warnings, both markets)</span>';
      });
      await sleep(80);
      states++;
      const o = await p.evaluate(outside);
      if (o.length) bad.push(`${lang}/${mkt}/${strat}/tab${i}: ${o.slice(0, 3).join(', ')}`);
      // والكارت المفتوح كمان: الدوسة على أول سهم بتعرض تفاصيله
      if (await p.evaluate(() => { const b = document.querySelector('#list [data-qopen]'); if (b) b.click(); return !!b; })) {
        await sleep(80);
        await p.evaluate(() => document.querySelectorAll('#list details').forEach(d => { d.open = true; }));
        await sleep(80);
        states++;
        const q = await p.evaluate(outside);
        if (q.length) bad.push(`${lang}/${mkt}/${strat}/tab${i}/open: ${q.slice(0, 3).join(', ')}`);
        await p.evaluate(() => document.querySelector('#list .qback')?.click());
        await sleep(60);
      }
    }
  }
  ok(states >= 24 && !bad.length, `nothing leaves the screen at ${w}px (${states} views)` + (bad.length ? ` — ${bad.length} bad:\n       ` + bad.slice(0, 8).join('\n       ') : ''));
  await ctx.close();
}

try {
  await Promise.all(WIDTHS.map(sweep));

  const { p } = await open(390);
  // ---- قفل السحب على الآيفون: Chrome مابيعملش rubber-band، فبنتأكد إن القفل نفسه موجود ----
  const css = await p.evaluate(() => {
    const g = s => { const c = getComputedStyle(document.querySelector(s)); return { o: c.overscrollBehaviorX, t: c.touchAction, x: c.overflowX }; };
    return { html: g('html'), body: g('body'), tabs: g('.tabs') };
  });
  for (const k of ['html', 'body']) ok(css[k].o === 'none' && !/auto|pan-x|manipulation/.test(css[k].t) && css[k].x === 'clip', `${k} is locked sideways (${JSON.stringify(css[k])})`);
  ok(css.tabs.o === 'contain' && /pan-x|manipulation/.test(css.tabs.t), `the tab row keeps its own sideways swipe (${JSON.stringify(css.tabs)})`);

  // ---- سحب حقيقي بالصباع: الصفحة ثابتة، والتابات بتتحرك، والنزول شغال ----
  const cdp = await p.createCDPSession();
  await p.bringToFront();
  const touch = (type, x, y) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y }] });
  const swipe = async (sel, dx, dy) => {
    await p.evaluate(() => scrollTo(0, 0));
    const b = await p.$eval(sel, e => { const r = e.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; });
    await touch('touchStart', b.x, b.y);
    for (let k = 1; k <= 15; k++) { await touch('touchMove', b.x + dx * k / 15, b.y + dy * k / 15); await sleep(16); }
    await touch('touchEnd');
    await sleep(300);
    return p.evaluate(() => ({ x: scrollX + visualViewport.offsetLeft, y: scrollY, tabs: Math.abs(document.querySelector('.tabs').scrollLeft) }));
  };
  const l = await swipe('.hero img', 150, 0), r = await swipe('.hero img', -150, 0);
  ok(l.x === 0 && r.x === 0, `a sideways swipe does not move the page (${l.x}, ${r.x})`);
  const t = await swipe('.tabs', -150, 0);
  ok(t.tabs > 20 && t.x === 0, `a sideways swipe on the tabs moves the tabs only (${t.tabs}px)`);
  await p.setViewport({ width: 390, height: 400, deviceScaleFactor: 1, isMobile: true, hasTouch: true });   // اللستة بقت قصيرة: شاشة أقصر عشان يبقى فيه نزول
  await sleep(300);
  const d = await swipe('.tabs', 0, -200);   // اللوجو بقى صغير فوق خالص، فالسحب لفوق بيبدأ من تحته
  ok(d.y > 50, `an up/down swipe still scrolls the page (${d.y}px)`);

  await p.setViewport({ width: 390, height: 844, deviceScaleFactor: 1, isMobile: true, hasTouch: true });
  // ---- الاختبار نفسه بيمسك العيب: عنصر عريض لازم يتشاف رغم الـclip ----
  const caught = await p.evaluate(fn => {
    const e = document.createElement('div');
    e.id = 'wide'; e.style.cssText = 'width:560px;height:10px';
    document.querySelector('.panel .wrap').append(e);
    const o = (0, eval)('(' + fn + ')')();
    return o;
  }, outside.toString());
  ok(caught.some(x => x.startsWith('div#wide')), 'the check itself catches a 560px element');
  // ---- وحتى لو عنصر عريض فلت مستقبلاً: الصفحة نفسها ما تتحركش (قبل الإصلاح كانت بتتزق بعرض الزيادة) ----
  await sleep(300);
  const hero = async () => p.$eval('.hero', e => { const r = e.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.right)]; });
  const h0 = await hero(); await swipe('.hero img', 150, 0); const h1 = await hero(); await swipe('.hero img', -150, 0); const h2 = await hero();
  ok([h0, h1, h2].every(h => h[0] === 0 && h[1] === 390), `the page stays put even with a 560px element on it (${JSON.stringify([h0, h1, h2])})`);
} finally {
  await browser.close();
  server.close();
}
console.log(fails.length ? `\n${fails.length} mobile overflow check(s) failed` : '\nall mobile overflow checks passed');
process.exit(fails.length ? 1 : 0);
