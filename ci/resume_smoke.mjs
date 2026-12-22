// الصفحة المفتوحة من أيقونة الموبايل: لما ترجع من الخلفية لازم تجيب آخر داتا وآخر نسخة على طول، مش بعد دقيقة.
// usage: node ci/resume_smoke.mjs --site site --build abcdef1 --base /screener
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import puppeteer from 'puppeteer-core';

const arg = k => { const i = process.argv.indexOf('--' + k); return i > 0 ? process.argv[i + 1] : undefined; };
const SITE = path.resolve(arg('site') || 'site'), BUILD = arg('build'), BASE = arg('base') ?? '/screener';
const CHROME = arg('chrome') || process.env.CHROME_PATH || '/usr/bin/google-chrome';
const NEXT = BUILD === 'fedcba9' ? 'fedcba8' : 'fedcba9', NEW_ASOF = '2031-01-02 10:15 ET — fresh';
const fails = [];
const sleep = ms => new Promise(r => setTimeout(r, ms));
const ok = (c, m) => { console.log((c ? 'ok   ' : 'FAIL ') + m); if (!c) fails.push(m); };
let fresh = false, build = BUILD;          // اللي «السيرفر» ناشره دلوقتي

const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.json': 'application/json', '.png': 'image/png' };
const server = http.createServer((req, res) => {
  const u = decodeURIComponent(new URL(req.url, 'http://x').pathname).slice(BASE.length);
  const send = (b, t) => { res.writeHead(200, { 'Content-Type': t, 'Cache-Control': 'no-store' }); res.end(b); };
  if (u === '/version.json') return send(JSON.stringify({ v: build, at: fresh ? '2031-01-02T15:20:00Z' : '2031-01-02T14:00:00Z' }), TYPES['.json']);
  const m = u.match(/^\/([0-9a-f]{7})\/(index\.html)?$/);
  if (m) {
    if (m[1] !== BUILD && m[1] !== NEXT) { res.writeHead(404); return res.end(); }
    return send(fs.readFileSync(path.join(SITE, BUILD, 'index.html'), 'utf8').replaceAll(BUILD, m[1]), TYPES['.html']);
  }
  const f = path.join(SITE, u);
  if (!f.startsWith(SITE) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); return res.end(); }
  if (u === '/data/api/scan.json' && fresh) return send(JSON.stringify({ ...JSON.parse(fs.readFileSync(f)), asOf: NEW_ASOF }), TYPES['.json']);
  send(fs.readFileSync(f), TYPES[path.extname(f)] || 'application/octet-stream');
});
await new Promise(r => server.listen(0, '127.0.0.1', r));
const ORIGIN = `http://127.0.0.1:${server.address().port}`;
const browser = await puppeteer.launch({ executablePath: CHROME, args: ['--no-sandbox'] });
try {
  const p = await browser.newPage();
  const errs = [];
  p.on('pageerror', e => errs.push(e.message));
  await p.setViewport({ width: 390, height: 844, isMobile: true, hasTouch: true });
  await p.setRequestInterception(true);
  p.on('request', r => (r.url().startsWith(ORIGIN) || r.url().startsWith('data:')) ? r.continue() : r.abort());
  await p.goto(`${ORIGIN}${BASE}/${BUILD}/index.html`, { waitUntil: 'networkidle2', timeout: 30000 });
  await sleep(5000);
  const has = () => p.evaluate(s => document.body.innerText.includes(s), NEW_ASOF);
  const visible = v => p.evaluate(v => {
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => !v });
    document.dispatchEvent(new Event('visibilitychange'));
  }, v);
  ok(!(await has()), 'the page starts on the older board');
  await visible(false);
  fresh = true;
  await sleep(1000);
  await visible(true);
  await sleep(2500);
  ok(await has(), 'coming back to the page shows the newest board within seconds');

  await visible(false);
  build = NEXT;
  await sleep(1500);
  await visible(true);
  await sleep(5000);
  ok(p.url().includes(`/${NEXT}/`), `coming back to the page moves to the newest build (${new URL(p.url()).pathname})`);
  ok(!errs.length, 'no JavaScript error' + (errs.length ? ': ' + errs.slice(0, 3).join(' | ') : ''));
} finally {
  await browser.close();
  server.close();
}
console.log(fails.length ? `\n${fails.length} resume check(s) failed` : '\nall resume checks passed');
process.exit(fails.length ? 1 : 0);
