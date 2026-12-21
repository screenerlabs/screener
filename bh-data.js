/* BessHawk data loader + freshness rules.
 * Browser: <script src="/<root>/bh-data.js"> then BHData.watch({...}).
 * Node:    require('./bh-data.js') (used by bh-publish.js / bh-watchdog.js and tests).
 * It only decides WHICH copy of a data file to show and HOW OLD it is.
 * It never touches the analysis: onData(data) gets the exact JSON the scanner wrote. */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.BHData = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const TIME_KEYS = ['generated_at', 'generatedAt', 'updated_at', 'updatedAt', 'updated', 'asOf', 'as_of',
    'ts', 'time', 'timestamp', 'meta.generated_at', '_meta.generated_at', 'meta.ts', 'meta.updated'];

  function getPath(o, p) {
    if (!p) return undefined;
    return String(p).split('.').reduce((a, k) => (a == null ? undefined : a[k]), o);
  }
  function parseTime(v) {
    if (v == null || v === '') return NaN;
    if (typeof v === 'number') return v < 1e12 ? v * 1000 : v;     // seconds or ms
    if (/^\d+(\.\d+)?$/.test(String(v))) return parseTime(Number(v));
    const t = Date.parse(v);
    return Number.isFinite(t) ? t : NaN;
  }
  function dataTime(data, field) {
    const keys = field ? [field] : TIME_KEYS;
    for (const k of keys) { const t = parseTime(getPath(data, k)); if (Number.isFinite(t)) return t; }
    return NaN;
  }
  function rowCount(data, field) {
    if (field) { const v = getPath(data, field); return Array.isArray(v) ? v.length : (v && typeof v === 'object' ? Object.keys(v).length : -1); }
    if (Array.isArray(data)) return data.length;
    if (data && typeof data === 'object') for (const k of Object.keys(data)) if (Array.isArray(data[k])) return data[k].length;
    return -1;
  }
  // spec: { time, rows, minRows, maxFutureMin }
  function validate(data, spec = {}, now = Date.now()) {
    if (data == null || typeof data !== 'object') return { ok: false, error: 'not JSON object' };
    const t = dataTime(data, spec.time);
    if (!Number.isFinite(t)) return { ok: false, error: `no timestamp (${spec.time || 'auto'})` };
    if (t - now > (spec.maxFutureMin == null ? 10 : spec.maxFutureMin) * 60000) return { ok: false, t, error: 'timestamp in the future' };
    const rows = rowCount(data, spec.rows);
    const min = spec.minRows == null ? 0 : spec.minRows;
    if (spec.rows && rows < 0) return { ok: false, t, error: `no rows at ${spec.rows}` };
    if (rows >= 0 && rows < min) return { ok: false, t, rows, error: `only ${rows} rows (< ${min})` };
    return { ok: true, t, rows };
  }
  const ageMin = (t, now = Date.now()) => Math.max(0, Math.floor((now - t) / 60000));

  function hm(date, tz) {
    const parts = new Intl.DateTimeFormat('en-GB', { timeZone: tz, hour: '2-digit', minute: '2-digit', weekday: 'short', hour12: false }).formatToParts(date);
    const g = n => (parts.find(p => p.type === n) || {}).value;
    const wd = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 }[g('weekday')];
    return { day: wd, min: (+g('hour') % 24) * 60 + +g('minute') };
  }
  const toMin = s => { const [h, m] = String(s).split(':').map(Number); return h * 60 + (m || 0); };
  // window: { tz, days:[0..6], from:'HH:MM', to:'HH:MM', holidays:['YYYY-MM-DD'] }
  function inWindow(window, now = Date.now()) {
    if (!window) return true;
    const d = new Date(now);
    const { day, min } = hm(d, window.tz || 'UTC');
    if (window.days && !window.days.includes(day)) return false;
    if (window.holidays && window.holidays.length) {
      const ymd = new Intl.DateTimeFormat('en-CA', { timeZone: window.tz || 'UTC' }).format(d);
      if (window.holidays.includes(ymd)) return false;
    }
    return min >= toMin(window.from || '00:00') && min < toMin(window.to || '24:00');
  }
  // Freshness decision. maxAgeMin applies only while the window is open;
  // outside it the last file of the session is the right file (state 'closed').
  function freshness(t, spec = {}, now = Date.now()) {
    if (!Number.isFinite(t)) return { state: 'unknown', age: null };
    const age = ageMin(t, now);
    if (!inWindow(spec.window, now)) return { state: 'closed', age };
    return { state: age > (spec.maxAgeMin || 10) ? 'stale' : 'live', age };
  }
  // Root of the site, never the folder of the current version.
  function siteRoot(doc) {
    if (doc && doc.querySelector) {
      const m = doc.querySelector('meta[name="bh-root"]');
      if (m && m.content) return m.content.endsWith('/') ? m.content : m.content + '/';
    }
    return '/';
  }
  function resolveDataUrl(path, rootPath, origin, bust) {
    if (/^https?:\/\//.test(path)) return path;
    const base = new URL(rootPath || '/', origin || 'http://localhost');
    const u = new URL(String(path).replace(/^\/+/, ''), base);
    if (bust != null) u.searchParams.set('_', String(bust));
    return u.toString();
  }

  const TXT = {
    ar: {
      live: (h, a) => `بيانات حية · آخر تحديث ${h} (منذ ${a} د)`,
      stale: (h, a) => `البيانات قديمة: آخر تحديث ${h} (منذ ${a} دقيقة) · الفحص متأخر`,
      closed: (h) => `خارج وقت الفحص · آخر تحديث ${h}`,
      offline: (h) => `دي نسخة محفوظة (${h}) — مش قادر أجيب الملف الحالي`,
      none: () => 'مش قادر أجيب ملف البيانات',
      lastFail: (h, e) => `آخر محاولة فحص فشلت ${h}: ${e}`,
      retry: 'حاول تاني'
    },
    en: {
      live: (h, a) => `Live · updated ${h} (${a} min ago)`,
      stale: (h, a) => `Stale data: last update ${h} (${a} min ago) · scan is late`,
      closed: (h) => `Outside scan hours · last update ${h}`,
      offline: (h) => `Saved copy (${h}) — can't fetch the current file`,
      none: () => "Can't load the data file",
      lastFail: (h, e) => `Last scan attempt failed ${h}: ${e}`,
      retry: 'Retry'
    }
  };
  function fmtClock(t, tz) {
    return new Intl.DateTimeFormat('en-GB', { timeZone: tz, hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(t));
  }
  function bannerText(view, lang = 'ar', tz) {
    const L = TXT[lang] || TXT.ar;
    if (!view || !Number.isFinite(view.t)) return L.none();
    const h = fmtClock(view.t, tz);
    if (view.offline) return L.offline(h);
    return (L[view.state] || L.live)(h, view.age);
  }

  // ---------------- browser part ----------------
  // spec: { url, time, rows, minRows, maxAgeMin, window, pollSec=60, statusUrl='data/status.json',
  //         statusKey, el (banner element or selector), lang, tz, onData(data, meta), onState(view) }
  function watch(spec) {
    const W = typeof window !== 'undefined' ? window : null;
    if (!W) throw new Error('BHData.watch needs a browser');
    const doc = W.document;
    const rootPath = spec.root || siteRoot(doc);
    const cacheKey = 'bh-data:' + rootPath + spec.url;
    const el = typeof spec.el === 'string' ? doc.querySelector(spec.el) : spec.el;
    let cur = null;               // { data, t }
    let offline = false, lastStatus = null, timer = null, busy = false, fails = 0;

    function view() {
      const f = cur ? freshness(cur.t, spec, Date.now()) : { state: 'unknown', age: null };
      return { t: cur ? cur.t : NaN, state: f.state, age: f.age, offline, status: lastStatus };
    }
    function render() {
      const v = view();
      if (el) {
        el.hidden = false;
        el.dataset.state = v.offline ? 'offline' : v.state;
        el.textContent = '';
        const span = doc.createElement('span');
        span.textContent = bannerText(v, spec.lang, spec.tz);
        el.appendChild(span);
        const st = v.status;
        if (st && st.ok === false && st.attempt_at) {
          const s2 = doc.createElement('div');
          s2.className = 'bh-data-fail';
          s2.textContent = (TXT[spec.lang] || TXT.ar).lastFail(fmtClock(parseTime(st.attempt_at), spec.tz), String(st.error || '').slice(0, 120));
          el.appendChild(s2);
        }
        if (v.offline || v.state === 'stale' || !cur) {
          const b = doc.createElement('button');
          b.type = 'button';
          b.textContent = (TXT[spec.lang] || TXT.ar).retry;
          b.onclick = () => refresh(true);
          el.appendChild(b);
        }
      }
      if (spec.onState) spec.onState(v);
    }
    function accept(data, t, fromCache) {
      if (cur && t <= cur.t) return false;          // never go back to an older copy
      cur = { data, t };
      if (!fromCache) { try { W.localStorage.setItem(cacheKey, JSON.stringify(data)); } catch (e) {} }
      if (spec.onData) spec.onData(data, { t, fromCache: !!fromCache });
      return true;
    }
    async function getJSON(path) {
      const url = resolveDataUrl(path, rootPath, W.location.origin, Date.now());
      const ac = new AbortController();
      const to = setTimeout(() => ac.abort(), 15000);
      try {
        const r = await fetch(url, { cache: 'no-store', signal: ac.signal });
        if (!r.ok) throw new Error(`${r.status} ${url}`);
        return await r.json();
      } finally { clearTimeout(to); }
    }
    async function refresh(manual) {
      if (busy) return; busy = true;
      try {
        const data = await getJSON(spec.url);
        const v = validate(data, spec);
        if (!v.ok) throw new Error('invalid data: ' + v.error);
        accept(data, v.t, false);
        offline = false; fails = 0;
      } catch (e) {
        offline = true; fails++;
        if (W.console) W.console.warn('[BHData]', spec.url, e.message);
      }
      try {
        const st = await getJSON(spec.statusUrl || 'data/status.json');
        lastStatus = (st && st.files && st.files[spec.statusKey || spec.url]) || null;
      } catch (e) { /* status is optional */ }
      busy = false;
      render();
      schedule();
    }
    function schedule() {
      clearTimeout(timer);
      const base = (spec.pollSec || 60) * 1000;
      const wait = offline ? Math.min(base, 5000 * 2 ** Math.min(fails - 1, 4)) : base;
      timer = setTimeout(() => { if (doc.visibilityState !== 'hidden') refresh(); else schedule(); }, wait);
    }
    // 1) cached copy first, clearly marked offline until the network answers
    try {
      const c = JSON.parse(W.localStorage.getItem(cacheKey) || 'null');
      const v = c && validate(c, spec);
      if (v && v.ok) { offline = true; accept(c, v.t, true); render(); }
    } catch (e) {}
    // 2) age text keeps moving even with no new fetch
    setInterval(render, 30000);
    doc.addEventListener('visibilitychange', () => { if (doc.visibilityState === 'visible') refresh(); });
    W.addEventListener('online', () => refresh());
    W.addEventListener('pageshow', e => { if (e.persisted) refresh(); });   // back/forward cache
    refresh();
    return { refresh: () => refresh(true), view, get data() { return cur && cur.data; } };
  }

  return { TIME_KEYS, getPath, parseTime, dataTime, rowCount, validate, ageMin, inWindow, freshness,
    siteRoot, resolveDataUrl, bannerText, fmtClock, TXT, watch };
});
