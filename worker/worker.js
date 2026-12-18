/**
 * BessHawk data worker — Cloudflare Worker
 *
 * - يتكلم مع Yahoo بس، وعلى مسارات محددة. مفيش أي URL جاي من الطلب.
 * - بيقبل الطلبات من أصل موقعنا بس (Origin/Referer)، وأي أصل تاني بياخد رفض.
 * - كاش على حافة Cloudflare دقايق قليلة، عشان مينضربش Yahoo بطلبات كتير.
 * - لو Yahoo رفض أو وقع: بيرجع {ok:false, reason:"unavailable"} والحقول null.
 */

const ALLOWED_ORIGIN = "https://screenerlabs.github.io";
const SYMBOL_RE = /^[A-Z0-9.\-]{1,12}$/;
const TTL = { quote: 120, candles: 300, fund: 1800, tech: 300 };
const YAHOO = "https://query1.finance.yahoo.com";

function cors(extra) {
  return Object.assign({
    "access-control-allow-origin": ALLOWED_ORIGIN,
    "access-control-allow-methods": "GET, OPTIONS",
    "access-control-allow-headers": "content-type",
    "vary": "Origin",
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store"
  }, extra || {});
}

function json(body, status, extra) {
  return new Response(JSON.stringify(body), { status: status || 200, headers: cors(extra) });
}

function forbidden(reason) {
  return json({ ok: false, reason: reason || "forbidden", error: "origin not allowed" }, 403);
}

function originOk(req) {
  const o = req.headers.get("origin");
  const r = req.headers.get("referer") || "";
  if (o) return o === ALLOWED_ORIGIN;
  if (r) return r.indexOf(ALLOWED_ORIGIN + "/") === 0 || r === ALLOWED_ORIGIN;
  return false;
}

const UA = "Mozilla/5.0 (compatible; BessHawk/1.0; +https://screenerlabs.github.io/screener/)";

/* Yahoo بقت بتطلب كوكي وcrumb للـ quoteSummary — بنجيبهم مرة ونحتفظ بيهم */
let YC = { cookie: null, crumb: null, at: 0 };
async function yahooCrumb(force) {
  const now = Date.now();
  if (!force && YC.crumb && now - YC.at < 1800000) return YC;
  try {
    const r1 = await fetch("https://fc.yahoo.com", { headers: { "user-agent": UA }, redirect: "manual" });
    const sc = r1.headers.get("set-cookie") || "";
    const cookie = sc.split(";")[0];
    const r2 = await fetch(YAHOO + "/v1/test/getcrumb", { headers: { "user-agent": UA, cookie } });
    const crumb = (await r2.text()).trim();
    if (cookie && crumb && crumb.length < 40) YC = { cookie, crumb, at: now };
  } catch (e) { /* نسيب القيم القديمة */ }
  return YC;
}

async function yget(url, ms, cookie) {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), ms || 8000);
  try {
    const h = { "user-agent": UA, "accept": "application/json" };
    if (cookie) h.cookie = cookie;
    const r = await fetch(url, { signal: ctl.signal, headers: h, cf: { cacheTtl: 0 } });
    if (!r.ok) throw new Error("yahoo " + r.status);
    return await r.json();
  } finally {
    clearTimeout(t);
  }
}

/* ---------- حساب المؤشرات من الشموع ---------- */
function sma(vals, n) {
  if (vals.length < n) return null;
  const s = vals.slice(-n).reduce((a, b) => a + b, 0);
  return s / n;
}
function rsi14(bars) {
  if (bars.length < 15) return null;
  let gain = 0, loss = 0;
  for (let i = 1; i < bars.length; i++) {
    const d = bars[i].c - bars[i - 1].c;
    if (i > bars.length - 15) { if (d > 0) gain += d; else loss -= d; }
  }
  if (gain + loss === 0) return 50;
  const rs = (gain / 14) / (loss / 14 || 1e-9);
  return Math.round((100 - 100 / (1 + rs)) * 10) / 10;
}
function atr14(bars) {
  if (bars.length < 15) return null;
  let sum = 0;
  for (let i = bars.length - 14; i < bars.length; i++) {
    const p = bars[i - 1].c;
    sum += Math.max(bars[i].h - bars[i].l, Math.abs(bars[i].h - p), Math.abs(bars[i].l - p));
  }
  return Math.round((sum / 14) * 10000) / 10000;
}
/* دعوم ومقاومات من قمم وقيعان حقيقية (نافذة 5 شموع) */
function levels(bars, price) {
  const sup = [], res = [];
  for (let i = 3; i < bars.length - 3; i++) {
    const b = bars[i];
    const isHigh = bars.slice(i - 3, i + 4).every(x => x.h <= b.h);
    const isLow = bars.slice(i - 3, i + 4).every(x => x.l >= b.l);
    if (isHigh && b.h > price) res.push(b.h);
    if (isLow && b.l < price) sup.push(b.l);
  }
  const uniq = a => [...new Set(a.map(v => Math.round(v * 100) / 100))];
  const near = a => uniq(a).sort((x, y) => Math.abs(x - price) - Math.abs(y - price));
  return {
    dailySupport: near(sup).filter(v => v < price).slice(0, 3).sort((a, b) => b - a),
    dailyResistance: near(res).filter(v => v > price).slice(0, 3).sort((a, b) => a - b)
  };
}

function chartUrl(sym, range, interval) {
  return YAHOO + "/v8/finance/chart/" + encodeURIComponent(sym) +
    "?range=" + encodeURIComponent(range) + "&interval=" + encodeURIComponent(interval) + "&includePrePost=false";
}
function toBars(j) {
  const r = (((j || {}).chart || {}).result || [])[0];
  if (!r) return null;
  const ts = r.timestamp || [];
  const q = (((r.indicators || {}).quote || [])[0]) || {};
  const bars = [];
  for (let i = 0; i < ts.length; i++) {
    const c = (q.close || [])[i], o = (q.open || [])[i], h = (q.high || [])[i], l = (q.low || [])[i], v = (q.volume || [])[i];
    if (c == null || h == null || l == null) continue;
    bars.push({ d: new Date(ts[i] * 1000).toISOString().slice(0, 10), o: o == null ? c : o, h: h, l: l, c: c, v: v == null ? null : v });
  }
  return bars;
}

async function candles(sym, range) {
  const j = await yget(chartUrl(sym, range || "1y", "1d"));
  const bars = toBars(j);
  if (!bars || !bars.length) throw new Error("no candles");
  const meta = ((((j || {}).chart || {}).result || [])[0] || {}).meta || {};
  return { bars, meta };
}


/* ---------- /db: تخزين محمي ---------- */
const DB_COLLECTIONS = ["log", "cfg", "watch", "trades"];

async function sha256hex(txt) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(txt));
  return [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, "0")).join("");
}

async function dbAuthorised(req, env) {
  const key = req.headers.get("x-bh-key") || "";
  if (!key || !env.DB_KEY_HASH) return false;
  return (await sha256hex(key)) === env.DB_KEY_HASH;
}

async function dbHandle(req, env, url) {
  if (!(await dbAuthorised(req, env))) {
    return json({ ok: false, reason: "unauthorised" }, 401);
  }
  if (!env.BESSHAWK_DB) return json({ ok: false, reason: "no_store" }, 503);
  const col = url.searchParams.get("c") || "";
  if (DB_COLLECTIONS.indexOf(col) < 0) return json({ ok: false, reason: "bad_collection" }, 400);
  const id = url.searchParams.get("id") || "";

  if (req.method === "GET") {
    if (id) {
      const v = await env.BESSHAWK_DB.get(col + "/" + id);
      return json({ ok: true, exists: v != null, data: v ? JSON.parse(v) : null });
    }
    const list = await env.BESSHAWK_DB.list({ prefix: col + "/", limit: 1000 });
    const out = [];
    for (const k of list.keys) {
      const v = await env.BESSHAWK_DB.get(k.name);
      if (v) out.push({ id: k.name.slice(col.length + 1), data: JSON.parse(v) });
    }
    return json({ ok: true, docs: out });
  }
  if (req.method === "PUT" || req.method === "POST") {
    if (!id) return json({ ok: false, reason: "no_id" }, 400);
    const body = await req.text();
    if (body.length > 100000) return json({ ok: false, reason: "too_big" }, 413);
    await env.BESSHAWK_DB.put(col + "/" + id, body);
    return json({ ok: true });
  }
  if (req.method === "DELETE") {
    if (!id) return json({ ok: false, reason: "no_id" }, 400);
    await env.BESSHAWK_DB.delete(col + "/" + id);
    return json({ ok: true });
  }
  return json({ ok: false, reason: "method" }, 405);
}

/* ---------- المسارات ---------- */
async function routeQuote(sym) {
  const { bars, meta } = await candles(sym, "5d");
  const last = bars[bars.length - 1];
  const prev = bars.length > 1 ? bars[bars.length - 2].c : null;
  return {
    ok: true,
    symbol: sym,
    price: last.c,
    previousClose: prev,
    changePct: prev ? Math.round((last.c / prev - 1) * 10000) / 100 : null,
    volume: last.v,
    currency: meta.currency || null,
    exchange: meta.exchangeName || null
  };
}

async function routeCandles(sym, range) {
  const { bars } = await candles(sym, range || "1y");
  return { ok: true, symbol: sym, bars };
}

async function routeTech(sym) {
  const { bars, meta } = await candles(sym, "1y");
  const closes = bars.map(b => b.c);
  const price = closes[closes.length - 1];
  return {
    ok: true,
    symbol: sym,
    bars,
    ma50: sma(closes, 50),
    ma200: sma(closes, 200),
    atr14: atr14(bars),
    rsi14: rsi14(bars),
    currency: meta.currency || null,
    levels: levels(bars, price)
  };
}

/* ---------- SEC: هوية واضحة + طلبات قليلة ---------- */
const SEC_UA = "BessHawk research screenerlabs@users.noreply.github.com";
const SEC_FORMS = ["S-1", "S-1/A", "S-3", "S-3/A", "424B3", "424B5", "424B4", "424B2", "F-1", "F-3"];
let SEC_CIK = null;

async function secCik(sym) {
  if (!SEC_CIK) {
    const r = await fetch("https://www.sec.gov/files/company_tickers.json", { headers: { "user-agent": SEC_UA, "accept": "application/json" } });
    if (!r.ok) throw new Error("sec tickers " + r.status);
    const j = await r.json();
    const map = {};
    Object.values(j).forEach(o => { map[String(o.ticker).toUpperCase()] = String(o.cik_str).padStart(10, "0"); });
    SEC_CIK = map;
  }
  return SEC_CIK[String(sym).toUpperCase()] || null;
}

async function routeSec(sym) {
  const cik = await secCik(sym);
  if (!cik) return { ok: true, symbol: sym, filings: [], note: "مش لاقي الشركة في SEC" };
  const r = await fetch("https://data.sec.gov/submissions/CIK" + cik + ".json", { headers: { "user-agent": SEC_UA, "accept": "application/json" } });
  if (!r.ok) throw new Error("sec submissions " + r.status);
  const j = await r.json();
  const rec = ((j.filings || {}).recent) || {};
  const forms = rec.form || [], dates = rec.filingDate || [], acc = rec.accessionNumber || [], docs = rec.primaryDocument || [];
  const cutoff = new Date(Date.now() - 90 * 864e5).toISOString().slice(0, 10);
  const out = [];
  for (let i = 0; i < forms.length && out.length < 40; i++) {
    if (dates[i] < cutoff) continue;
    if (SEC_FORMS.indexOf(forms[i]) < 0) continue;
    out.push({ form: forms[i], date: dates[i],
      url: "https://www.sec.gov/Archives/edgar/data/" + cik.replace(/^0+/, "") + "/" + String(acc[i]).replace(/-/g, "") + "/" + (docs[i] || "") });
  }
  const dilution = out.length > 0;
  return { ok: true, symbol: sym, cik: cik, count: out.length, dilution: dilution, filings: out,
    note: dilution ? "فيه إيداعات طرح في آخر 90 يوم" : "مفيش إيداعات طرح في آخر 90 يوم" };
}

async function routeFund(sym) {
  /* السعر والشموع متاحة دايماً. البيانات المالية من quoteSummary وبتفشل كتير،
     فبترجع null بأمانة بدل ما تخترع أرقام. */
  const { bars, meta } = await candles(sym, "1y");
  const closes = bars.map(b => b.c);
  const price = closes[closes.length - 1];
  const prev = closes.length > 1 ? closes[closes.length - 2] : null;
  const out = {
    ok: true,
    symbol: sym,
    name: meta.longName || meta.shortName || sym,
    priceA: { value: price },
    priceB: { value: price },
    changePct: prev ? Math.round((price / prev - 1) * 10000) / 100 : null,
    volume: bars[bars.length - 1].v,
    avgVolume: (() => {
      const vs = bars.slice(-20).map(b => b.v).filter(v => v != null);
      return vs.length ? Math.round(vs.reduce((a, b) => a + b, 0) / vs.length) : null;
    })(),
    dayHigh: bars[bars.length - 1].h,
    dayLow: bars[bars.length - 1].l,
    week52High: Math.max(...bars.slice(-252).map(b => b.h)),
    week52Low: Math.min(...bars.slice(-252).map(b => b.l)),
    marketCap: null,
    float: null,
    fundamentals: {},
    levels: Object.assign({ weeklySupport: [], weeklyResistance: [] }, levels(bars, price)),
    levelsBasis: "قمم وقيعان حقيقية من شموع السنة المنتهية / real swing highs and lows from the last year of daily candles",
    fScore: null,
    altmanZ: null,
    insider: null,
    sources: ["Yahoo Finance chart API via BessHawk worker"]
  };
  try {
    let sum = null;
    for (let attempt = 0; attempt < 2 && !sum; attempt++) {
      const yc = await yahooCrumb(attempt === 1);
      if (!yc.crumb) break;
      try {
        sum = await yget(YAHOO + "/v10/finance/quoteSummary/" + encodeURIComponent(sym) +
          "?modules=defaultKeyStatistics,financialData,summaryDetail,price&crumb=" + encodeURIComponent(yc.crumb), 6000, yc.cookie);
        if (!(((sum || {}).quoteSummary || {}).result || [])[0]) sum = null;
      } catch (e) { sum = null; }
    }
    if (!sum) throw new Error("no quoteSummary");
    const r = (((sum || {}).quoteSummary || {}).result || [])[0] || {};
    const fd = r.financialData || {}, ks = r.defaultKeyStatistics || {}, sd = r.summaryDetail || {}, pr = r.price || {};
    const raw = v => (v && typeof v === "object" && "raw" in v) ? v.raw : (typeof v === "number" ? v : null);
    out.marketCap = raw(pr.marketCap) ?? raw(sd.marketCap);
    out.float = raw(ks.floatShares);
    out.name = raw(pr.longName) || (pr.longName) || out.name;
    out.fundamentals = {
      profitMargin: raw(fd.profitMargins),
      revenueGrowth: raw(fd.revenueGrowth),
      earningsGrowth: raw(fd.earningsGrowth),
      debtToEquity: raw(fd.debtToEquity),
      currentRatio: raw(fd.currentRatio),
      freeCashFlow: raw(fd.freeCashflow),
      operatingCashFlow: raw(fd.operatingCashflow),
      forwardEpsGrowth: null,
      analystRating: (fd.recommendationKey || null)
    };
    out.sources.push("Yahoo Finance quoteSummary");
  } catch (e) {
    /* البيانات المالية مش متاحة — الحقول تفضل null */
  }
  return out;
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: cors({ "access-control-allow-headers": "content-type, x-bh-key", "access-control-allow-methods": "GET, PUT, POST, DELETE, OPTIONS" }) });
    if (!originOk(req)) return forbidden("origin");

    const path = url.pathname.replace(/\/+$/, "");
    if (path === "/db") return await dbHandle(req, env, url);
    const sym = String(url.searchParams.get("t") || "").toUpperCase();
    if (!SYMBOL_RE.test(sym)) return json({ ok: false, reason: "bad_symbol" }, 400);

    const cache = caches.default;
    const cacheKey = new Request(ALLOWED_ORIGIN + "/__bh_cache/" + path + "/" + sym + "/" + (url.searchParams.get("range") || ""), { method: "GET" });
    const hit = await cache.match(cacheKey);
    if (hit) {
      const body = await hit.text();
      return new Response(body, { status: 200, headers: cors({ "x-bh-cache": "hit" }) });
    }

    let body, ttl = 300;
    try {
      if (path === "/quote") { body = await routeQuote(sym); ttl = TTL.quote; }
      else if (path === "/candles") { body = await routeCandles(sym, url.searchParams.get("range")); ttl = TTL.candles; }
      else if (path === "/tech") { body = await routeTech(sym); ttl = TTL.tech; }
      else if (path === "/fund") { body = await routeFund(sym); ttl = TTL.fund; }
      else if (path === "/sec") { body = await routeSec(sym); ttl = 3600; }
      else return json({ ok: false, reason: "unknown_route" }, 404);
    } catch (e) {
      return json({ ok: false, reason: "unavailable", message: "upstream did not answer", detail: String((e && e.message) || e).slice(0, 120), price: null }, 200);
    }

    const res = new Response(JSON.stringify(body), {
      status: 200,
      headers: cors({ "cache-control": "public, max-age=" + ttl, "x-bh-cache": "miss" })
    });
    try {
      if (body && body.ok === true) await cache.put(cacheKey, new Response(JSON.stringify(body), {
        status: 200,
        headers: { "content-type": "application/json; charset=utf-8", "cache-control": "public, max-age=" + ttl }
      }));
    } catch (e) {}
    return res;
  }
};
