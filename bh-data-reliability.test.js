'use strict';
// node bh-data-reliability.test.js   (no network, no dependencies)
const assert = require('assert');
const fs = require('fs'); const os = require('os'); const path = require('path');
const { createYahoo } = require('./bh-yahoo.js');
const B = require('./bh-data.js');
const { publish } = require('./bh-publish.js');
const { check } = require('./bh-watchdog.js');

let n = 0, failed = 0;
const tests = [];
const t = (name, fn) => tests.push([name, fn]);
const J = (o, status = 200, headers) => new Response(JSON.stringify(o), { status, headers });
const T = (s, status = 200, headers) => new Response(s, { status, headers });
const noSleep = () => Promise.resolve();

// ---------- Yahoo ----------
function yahooMock(plan) {
  const log = { cookie: 0, crumb: 0, calls: [] };
  let crumbN = 0;
  const fetch = async (url) => {
    url = String(url);
    log.calls.push(url);
    if (url.startsWith('https://fc.yahoo.com')) { log.cookie++; return T('', 404, [['set-cookie', `A3=c${log.cookie}; Path=/`]]); }
    if (url.includes('/v1/test/getcrumb')) { log.crumb++; return T(`crumb${++crumbN}`); }
    return plan(url, log);
  };
  return { fetch, log };
}
t('yahoo: 401 Invalid Crumb -> gets NEW cookie+crumb, then succeeds', async () => {
  const { fetch, log } = yahooMock(url => url.includes('crumb=crumb1')
    ? J({ finance: { error: { code: 'Unauthorized', description: 'Invalid Crumb' } } }, 401)
    : J({ quoteResponse: { result: [{ symbol: 'AAPL' }] } }));
  const y = createYahoo({ fetch, sleep: noSleep });
  const r = await y.quote(['AAPL']);
  assert.strictEqual(r[0].symbol, 'AAPL');
  assert.strictEqual(log.crumb, 2, 'crumb refreshed once');
  assert.ok(log.calls.some(u => u.includes('crumb=crumb2')), 'retried with the new crumb');
});
t('yahoo: 20 parallel requests hitting 401 share ONE crumb refresh', async () => {
  const { fetch, log } = yahooMock(url => url.includes('crumb=crumb1') ? T('Invalid Crumb', 401) : J({ chart: { result: [{ timestamp: [1] }] } }));
  const y = createYahoo({ fetch, sleep: noSleep });
  const syms = Array.from({ length: 20 }, (_, i) => 'S' + i);
  const r = await Promise.all(syms.map(s => y.chart(s)));
  assert.strictEqual(r.length, 20);
  assert.strictEqual(log.crumb, 2);
});
t('yahoo: 404 is not retried, 429/500 are', async () => {
  let hits = 0;
  const { fetch } = yahooMock(url => { hits++; return url.includes('BAD') ? T('Not Found', 404) : (hits < 3 ? T('', 429) : J({ chart: { result: [{}] } })); });
  const y = createYahoo({ fetch, sleep: noSleep });
  await assert.rejects(y.chart('BAD'), /404/);
  assert.strictEqual(hits, 1);
  await y.chart('OK');
  assert.strictEqual(hits, 3, '1 x 429 then ok');
});
t('yahoo: crumb endpoint down -> retries then throws a clear error', async () => {
  const fetch = async url => String(url).includes('getcrumb') ? T('<html>', 500) : T('', 404, [['set-cookie', 'A3=x']]);
  const y = createYahoo({ fetch, sleep: noSleep, maxTries: 3 });
  await assert.rejects(y.quote(['X']), /getcrumb failed/);
});

// ---------- page rules ----------
const NY_PRE = { tz: 'America/New_York', days: [1, 2, 3, 4, 5], from: '04:00', to: '09:30' };
t('data: validate needs a timestamp and enough rows', () => {
  assert.strictEqual(B.validate({ generated_at: '2026-12-21T09:55:00Z', rows: [1, 2] }, { minRows: 1 }).ok, true);
  assert.strictEqual(B.validate({ rows: [1] }, {}).ok, false);
  assert.strictEqual(B.validate({ ts: 1766310900, rows: [] }, { rows: 'rows', minRows: 1 }).ok, false);
  assert.strictEqual(B.validate({ meta: { generated_at: 1766310900000 }, list: [1] }, { time: 'meta.generated_at', rows: 'list' }).ok, true);
});
t('data: freshness live/stale inside window, closed outside', () => {
  const now = Date.parse('2026-12-21T10:51:00Z'); // 05:51 New York, Monday
  assert.deepStrictEqual(B.freshness(Date.parse('2026-12-21T09:55:00Z'), { window: NY_PRE, maxAgeMin: 10 }, now), { state: 'stale', age: 56 });
  assert.strictEqual(B.freshness(now - 4 * 60000, { window: NY_PRE, maxAgeMin: 10 }, now).state, 'live');
  assert.strictEqual(B.freshness(now - 99 * 60000, { window: NY_PRE }, Date.parse('2026-12-21T16:00:00Z')).state, 'closed');
  assert.strictEqual(B.inWindow(NY_PRE, Date.parse('2026-12-20T10:00:00Z')), false, 'Sunday');
  assert.strictEqual(B.inWindow({ ...NY_PRE, holidays: ['2026-12-25'] }, Date.parse('2026-12-25T10:00:00Z')), false, 'holiday');
  const EGX = { tz: 'Africa/Cairo', days: [0, 1, 2, 3, 4], from: '10:00', to: '14:30' };
  assert.strictEqual(B.inWindow(EGX, Date.parse('2026-12-20T09:00:00Z')), true, 'Sunday 11:00 Cairo');
});
t('data: URL always from the site root, never the version folder', () => {
  assert.strictEqual(B.resolveDataUrl('data/premarket.json', '/BessHawk/', 'https://o.github.io', 5), 'https://o.github.io/BessHawk/data/premarket.json?_=5');
  assert.strictEqual(B.resolveDataUrl('/data/x.json', '/BessHawk/', 'https://o.github.io'), 'https://o.github.io/BessHawk/data/x.json');
});
t('data: banner texts', () => {
  const tt = Date.parse('2026-12-21T09:55:00Z');
  assert.strictEqual(B.bannerText({ t: tt, state: 'stale', age: 56 }, 'ar', 'America/New_York'), 'البيانات قديمة: آخر تحديث 04:55 (منذ 56 دقيقة) · الفحص متأخر');
  assert.ok(B.bannerText({ t: tt, offline: true }, 'ar', 'UTC').includes('نسخة محفوظة'));
  assert.ok(B.bannerText({ t: tt, state: 'live', age: 1 }, 'en', 'UTC').startsWith('Live'));
});

// ---------- publish guard ----------
function site(files) {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'bhsite-'));
  for (const [f, o] of Object.entries(files)) { fs.mkdirSync(path.dirname(path.join(d, f)), { recursive: true }); fs.writeFileSync(path.join(d, f), typeof o === 'string' ? o : JSON.stringify(o)); }
  return d;
}
const liveFetch = files => async url => {
  const p = new URL(url).pathname.replace(/^\/BessHawk\//, '');
  return p in files ? J(files[p]) : T('nf', 404);
};
const MAN = { live: 'https://o.github.io/BessHawk/', files: [
  { key: 'us_pre', file: 'data/premarket.json', rows: 'rows', minRows: 1 },
  { key: 'egx', file: 'data/egx.json', rows: 'rows', minRows: 1 }] };
const at = m => new Date(Date.parse('2026-12-21T10:00:00Z') + m * 60000).toISOString();
const NOW = Date.parse('2026-12-21T10:30:00Z');

t('publish: new valid scan replaces live, status says ok', async () => {
  const d = site({ 'data/premarket.json': { generated_at: at(25), rows: [1] } });
  const { status, problems } = await publish({ manifest: MAN, site: d, expect: ['us_pre'], now: NOW, log: false,
    fetch: liveFetch({ 'data/premarket.json': { generated_at: at(0), rows: [1] }, 'data/egx.json': { generated_at: at(29), rows: [1] } }) });
  assert.deepStrictEqual(problems, []);
  assert.strictEqual(status.files.us_pre.source, 'this-run');
  assert.strictEqual(status.files.us_pre.ok, true);
  assert.strictEqual(JSON.parse(fs.readFileSync(path.join(d, 'data/egx.json'))).generated_at, at(29), 'EGX file copied from live, not lost');
  assert.ok(fs.existsSync(path.join(d, 'data/status.json')));
});
t('publish: broken/empty scan keeps the live file and reports the failure', async () => {
  const d = site({ 'data/premarket.json': { generated_at: at(25), rows: [] } });
  const { status, problems } = await publish({ manifest: MAN, site: d, expect: ['us_pre'], now: NOW, log: false,
    fetch: liveFetch({ 'data/premarket.json': { generated_at: at(0), rows: [1, 2] }, 'data/egx.json': { generated_at: at(29), rows: [1] } }) });
  assert.strictEqual(problems.length, 1);
  assert.strictEqual(status.files.us_pre.source, 'kept-live');
  assert.strictEqual(status.files.us_pre.ok, false);
  assert.match(status.files.us_pre.error, /only 0 rows/);
  assert.strictEqual(JSON.parse(fs.readFileSync(path.join(d, 'data/premarket.json'))).rows.length, 2);
});
t('publish: an EGX deploy carrying an OLD US file can not roll the US file back', async () => {
  const d = site({ 'data/egx.json': { generated_at: at(29), rows: [1] }, 'data/premarket.json': { generated_at: at(-60), rows: [1] } });
  const { status, problems } = await publish({ manifest: MAN, site: d, expect: ['egx'], now: NOW, log: false,
    fetch: liveFetch({ 'data/premarket.json': { generated_at: at(20), rows: [1] }, 'data/egx.json': { generated_at: at(0), rows: [1] } }) });
  assert.deepStrictEqual(problems, []);
  assert.strictEqual(status.files.us_pre.source, 'kept-live');
  assert.strictEqual(JSON.parse(fs.readFileSync(path.join(d, 'data/premarket.json'))).generated_at, at(20));
});
t('publish: live site down -> ships this run as is', async () => {
  const d = site({ 'data/premarket.json': { generated_at: at(25), rows: [1] }, 'data/egx.json': { generated_at: at(1), rows: [1] } });
  const { problems } = await publish({ manifest: MAN, site: d, expect: ['us_pre'], now: NOW, log: false, fetch: async () => { throw new Error('down'); } });
  assert.deepStrictEqual(problems, []);
});

t('publish: a file marked required:false that has no valid copy anywhere does not block the deploy', async () => {
  const man = { ...MAN, files: [...MAN.files, { key: 'opt', file: 'data/opt.json', time: 'generated_at', rows: 'rows', minRows: 1, required: false }] };
  const d = site({ 'data/premarket.json': { generated_at: at(25), rows: [1] }, 'data/egx.json': { generated_at: at(1), rows: [1] }, 'data/opt.json': { asOf: 'no stamp', rows: [1] } });
  const { status, problems } = await publish({ manifest: man, site: d, expect: ['us_pre'], now: NOW, log: false,
    fetch: liveFetch({ 'data/opt.json': { asOf: 'old, no stamp', rows: [1] } }) });
  assert.deepStrictEqual(problems, []);
  assert.strictEqual(status.files.opt.source, 'none');
  assert.strictEqual(status.files.opt.ok, false, 'still reported as not ok in status.json');
});
t('publish: the same file without required:false blocks the deploy', async () => {
  const man = { ...MAN, files: [...MAN.files, { key: 'opt', file: 'data/opt.json', time: 'generated_at', rows: 'rows', minRows: 1 }] };
  const d = site({ 'data/premarket.json': { generated_at: at(25), rows: [1] }, 'data/egx.json': { generated_at: at(1), rows: [1] }, 'data/opt.json': { asOf: 'no stamp', rows: [1] } });
  const { problems } = await publish({ manifest: man, site: d, expect: ['us_pre'], now: NOW, log: false, fetch: liveFetch({}) });
  assert.strictEqual(problems.length, 1);
});

// ---------- watchdog ----------
function ghMock(liveFiles, { runs = [], issues = [] } = {}) {
  const calls = [];
  const fetch = async (url, o = {}) => {
    url = String(url); const m = o.method || 'GET';
    if (url.startsWith('https://o.github.io')) return liveFetch(liveFiles)(url);
    calls.push(`${m} ${url.replace('https://api.github.com/repos/o/r', '')}`);
    if (url.includes('/issues?')) return J(issues);
    if (url.includes('/runs?')) return J({ workflow_runs: runs });
    if (url.includes('/dispatches')) return new Response(null, { status: 204 });
    return J({ number: 7 }, 201);
  };
  return { fetch, calls };
}
const WMAN = { live: 'https://o.github.io/BessHawk/', files: [
  { key: 'us_pre', file: 'data/premarket.json', rows: 'rows', minRows: 1, maxAgeMin: 12, window: NY_PRE, workflow: 'screener.yml', inputs: { market: 'us_pre' } }] };
const W_NOW = Date.parse('2026-12-21T10:51:00Z');

t('watchdog: stale in window -> dispatches the scan + opens an issue with the reason', async () => {
  const { fetch, calls } = ghMock({ 'data/premarket.json': { generated_at: '2026-12-21T09:55:00Z', rows: [1] },
    'data/status.json': { files: { us_pre: { ok: false, attempt_at: '2026-12-21T10:40:00Z', error: 'yahoo 401 Invalid Crumb' } } } });
  const r = await check({ manifest: WMAN, fetch, now: W_NOW, token: 'x', repo: 'o/r' });
  assert.strictEqual(r[0].state, 'stale');
  assert.match(r[0].why, /Invalid Crumb/);
  assert.ok(calls.some(c => c.startsWith('POST /actions/workflows/screener.yml/dispatches')));
  assert.ok(calls.some(c => c === 'POST /issues'));
});
t('watchdog: does not double-start a scan that is already running', async () => {
  const { fetch, calls } = ghMock({ 'data/premarket.json': { generated_at: '2026-12-21T09:55:00Z', rows: [1] } },
    { runs: [{ created_at: '2026-12-21T10:45:00Z' }] });
  const r = await check({ manifest: WMAN, fetch, now: W_NOW, token: 'x', repo: 'o/r' });
  assert.strictEqual(r[0].dispatched, 'already running');
  assert.ok(!calls.some(c => c.includes('/dispatches')));
});
t('watchdog: fresh again -> closes the open issue; outside window -> does nothing', async () => {
  const issue = { number: 7, title: '[BessHawk] us_pre data is stale', updated_at: '2026-12-21T10:00:00Z' };
  const g = ghMock({ 'data/premarket.json': { generated_at: '2026-12-21T10:48:00Z', rows: [1] } }, { issues: [issue] });
  const r = await check({ manifest: WMAN, fetch: g.fetch, now: W_NOW, token: 'x', repo: 'o/r' });
  assert.strictEqual(r[0].closedIssue, 7);
  assert.ok(g.calls.includes('PATCH /issues/7'));
  const g2 = ghMock({ 'data/premarket.json': { generated_at: '2026-12-21T14:30:00Z', rows: [1] } });
  const r2 = await check({ manifest: WMAN, fetch: g2.fetch, now: Date.parse('2026-12-21T20:00:00Z'), token: 'x', repo: 'o/r' });
  assert.strictEqual(r2[0].state, 'closed');
  assert.ok(!g2.calls.some(c => c.startsWith('POST')));
});

(async () => {
  for (const [name, fn] of tests) {
    n++;
    try { await fn(); console.log('ok  ', name); }
    catch (e) { failed++; console.log('FAIL', name, '\n     ', e.message); }
  }
  console.log(`\n${n - failed}/${n} passed`);
  process.exit(failed ? 1 : 0);
})();
