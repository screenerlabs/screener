'use strict';
// BessHawk Yahoo client: one cookie+crumb session shared by every request.
// On 401 / "Invalid Crumb" / "Invalid Cookie" it gets a NEW cookie+crumb first,
// then retries (re-sending the same request with the dead crumb never works).
// Node 18+ (global fetch). No dependencies.

const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36';

function cookiesFrom(res) {
  const h = res.headers;
  let list = typeof h.getSetCookie === 'function' ? h.getSetCookie() : [];
  if (!list.length) {
    const one = h.get('set-cookie');
    if (one) list = one.split(/,(?=\s*[A-Za-z0-9_.-]+=)/);
  }
  return list.map(c => c.split(';')[0].trim()).filter(Boolean).join('; ');
}

function createYahoo(opts = {}) {
  const fetchFn = opts.fetch || globalThis.fetch;
  const sleep = opts.sleep || (ms => new Promise(r => setTimeout(r, ms)));
  const maxTries = opts.maxTries || 5;
  const timeoutMs = opts.timeoutMs || 20000;
  const log = opts.log || (() => {});
  const stats = { requests: 0, sessions: 0, retries: 0, failures: 0 };
  let session = null;      // { cookie, crumb, at }
  let pending = null;      // in-flight session refresh, shared by concurrent callers

  const backoff = k => Math.min(30000, 1000 * 2 ** k) + Math.floor(Math.random() * 500);

  async function call(url, headers) {
    const ac = typeof AbortController === 'function' ? new AbortController() : null;
    const t = ac ? setTimeout(() => ac.abort(), timeoutMs) : null;
    try { return await fetchFn(url, { headers, redirect: 'manual', signal: ac && ac.signal }); }
    finally { if (t) clearTimeout(t); }
  }

  async function newSession() {
    stats.sessions++;
    const r1 = await call('https://fc.yahoo.com/', { 'User-Agent': UA });
    let cookie = cookiesFrom(r1);
    if (!cookie) {
      // fallback: the consent-free finance page also sets A1/A3
      const r1b = await call('https://finance.yahoo.com/', { 'User-Agent': UA });
      cookie = cookiesFrom(r1b);
    }
    if (!cookie) throw new Error('yahoo: no cookie');
    for (const host of ['query2', 'query1']) {
      const r2 = await call(`https://${host}.finance.yahoo.com/v1/test/getcrumb`, { 'User-Agent': UA, Cookie: cookie });
      const crumb = (await r2.text()).trim();
      if (r2.ok && crumb && crumb.length < 64 && !/[<{\s]/.test(crumb)) {
        log(`yahoo: new crumb via ${host}`);
        return { cookie, crumb, at: Date.now() };
      }
    }
    throw new Error('yahoo: getcrumb failed');
  }

  function getSession() {
    if (session) return Promise.resolve(session);
    if (!pending) pending = newSession().then(s => (session = s)).finally(() => { pending = null; });
    return pending;
  }
  // Drop the session only if it is the one that failed; concurrent 401s share one refresh.
  function invalidate(bad) { if (session && session === bad) session = null; }

  async function getJSON(path, { crumb = true } = {}) {
    let s = null, last = null;
    for (let k = 0; k < maxTries; k++) {
      if (k) { stats.retries++; await sleep(backoff(k - 1) * (last && last.status === 429 ? 3 : 1)); }
      if (crumb) {
        try { s = await getSession(); } catch (e) { last = e; log(e.message); continue; }
      }
      const host = k % 2 ? 'query2' : 'query1';
      const url = new URL(`https://${host}.finance.yahoo.com${path}`);
      if (s) url.searchParams.set('crumb', s.crumb);
      const headers = { 'User-Agent': UA, Accept: 'application/json' };
      if (s) headers.Cookie = s.cookie;
      stats.requests++;
      let res;
      try { res = await call(url.toString(), headers); }
      catch (e) { last = e; log(`yahoo net ${path}: ${e.message}`); continue; }
      if (res.ok) {
        try { return await res.json(); } catch (e) { last = e; continue; }
      }
      const body = await res.text().catch(() => '');
      last = new Error(`yahoo ${res.status} ${path}: ${body.slice(0, 160)}`);
      last.status = res.status;
      log(last.message);
      if (res.status === 401 || res.status === 403 || /invalid crumb|invalid cookie|unauthorized/i.test(body)) {
        invalidate(s); s = null; continue;               // fresh cookie+crumb next try
      }
      if (res.status === 429 || res.status >= 500) continue;
      break;                                              // 400/404: not retryable
    }
    stats.failures++;
    throw last || new Error(`yahoo: failed ${path}`);
  }

  function chart(sym, { interval = '1d', range = '5d', prepost = false } = {}) {
    const p = `/v8/finance/chart/${encodeURIComponent(sym)}?interval=${interval}&range=${range}&includePrePost=${prepost}`;
    return getJSON(p).then(j => {
      const r = j && j.chart && j.chart.result && j.chart.result[0];
      if (!r) { const e = new Error(`yahoo chart ${sym}: ${JSON.stringify(j && j.chart && j.chart.error)}`); e.status = 404; throw e; }
      return r;
    });
  }

  async function quote(symbols, { batch = 50, fields } = {}) {
    const out = [];
    for (let i = 0; i < symbols.length; i += batch) {
      const part = symbols.slice(i, i + batch).map(encodeURIComponent).join(',');
      let p = `/v7/finance/quote?symbols=${part}`;
      if (fields) p += `&fields=${fields.join(',')}`;
      const j = await getJSON(p);
      out.push(...((j && j.quoteResponse && j.quoteResponse.result) || []));
    }
    return out;
  }

  return { getJSON, chart, quote, stats, _reset() { session = null; } };
}

module.exports = { createYahoo, cookiesFrom, UA };
