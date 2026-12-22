#!/usr/bin/env node
/* Re-measures the Long edge with the rules the card publishes today, using bh-rules.js itself (the same file as the page and the server).

   What it does, per trading day, with only the data that existed that day:
   - universe and ranking: bh-rules technicals + SEC point-in-time fundamentals (usable from the day after filing, for 200 days; 400 for 20-F/40-F)
   - grade A/B exactly like gradeBuy (news is NOT available historically, so the "negative news" block is never applied: written in the output)
   - plan exactly like the card: stop max(2 ATR, 2%), target = first DAILY resistance with R:R >= 2 (pivots of 3 bars, clustered at 2%,
     over the last 126 sessions, like target_from_frames' daily frame); no 1:2 resistance -> no trade
   - trade: R.paperFromSignal + R.paperStep exactly as the page runs them (entry at the next open, the published stop and target
     distances moved to that open, 20 sessions), position = 50% of the 1,000$ book, IBKR + spread cost from R.tradeCost
   - for comparison, the same signals with the old exits (2 ATR / 4 ATR) and the same cost, so only the exit rule differs
   - and the question "does the rank predict anything": 20-session forward return by rank decile

   It does NOT test the hourly / 30 / 15 / 5-minute target frames: Yahoo keeps 5-minute bars for 60 days only, so a two-year test
   can only use the daily frame. Names with no 1:2 resistance on the daily frame but one on a smaller frame are missing here.

   Usage:
     SEC_UA="your-name your-contact" node backtest_card_rules.js tickers.txt [--years 2] [--out result.json] [--cache .bt_cache]
   tickers.txt: one symbol per line (for example the symbols of the published board). The universe is today's listed names, so the
   result carries survivorship bias; the output says so.  «أداة فحص وتصفية فقط، وليست توصية بالشراء أو البيع» */
"use strict";
const fs = require("fs"), path = require("path"), https = require("https");
const R = require("./bh-rules.js");

const args = process.argv.slice(2);
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
const listFile = args.find(a => !a.startsWith("--") && !args[args.indexOf(a) - 1]?.startsWith("--"));
if (!listFile) { console.error("usage: SEC_UA=\"name contact\" node backtest_card_rules.js tickers.txt [--years 2] [--out result.json]"); process.exit(2); }
const YEARS = +opt("--years", 2), OUT = opt("--out", ""), CACHE = opt("--cache", ".bt_cache");
const UA = process.env.SEC_UA;
if (!UA) { console.error("Set SEC_UA (SEC asks every automated client for a name and a contact). Nothing was fetched."); process.exit(2); }
fs.mkdirSync(CACHE, { recursive: true });

function get(url, headers, tries = 4) {
  return new Promise((res, rej) => {
    const go = k => https.get(url, { headers }, r => {
      if ((r.statusCode === 429 || r.statusCode >= 500) && k < tries) { r.resume(); return setTimeout(() => go(k + 1), 2000 * k); }
      if (r.statusCode !== 200) { r.resume(); return rej(new Error(url + " -> HTTP " + r.statusCode)); }
      let b = ""; r.setEncoding("utf8"); r.on("data", d => b += d); r.on("end", () => res(b));
    }).on("error", e => k < tries ? setTimeout(() => go(k + 1), 2000 * k) : rej(e));
    go(1);
  });
}
async function cached(name, fn) {
  const p = path.join(CACHE, name);
  if (fs.existsSync(p)) return JSON.parse(fs.readFileSync(p, "utf8"));
  const v = await fn(); fs.writeFileSync(p, JSON.stringify(v)); return v;
}
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function bars(sym) {
  const range = YEARS + 2 + "y";   // +2 years of warm-up for MA200, 52-week high and supports
  return cached("bars_" + sym + "_" + range + ".json", async () => {
    const j = JSON.parse(await get(`https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(sym)}?range=${range}&interval=1d&includePrePost=false`,
      { "User-Agent": "Mozilla/5.0", Accept: "application/json" }));
    const r = j.chart && j.chart.result && j.chart.result[0]; if (!r) return [];
    const q = r.indicators.quote[0], out = [];
    (r.timestamp || []).forEach((t, i) => {
      const o = q.open[i], h = q.high[i], l = q.low[i], c = q.close[i], v = q.volume[i];
      if ([o, h, l, c].every(x => x != null)) out.push([new Date(t * 1000).toISOString().slice(0, 10), o, h, l, c, v]);
    });
    await sleep(300); return out;
  });
}
async function secMap() {
  return cached("sec_tickers.json", async () => {
    const j = JSON.parse(await get("https://www.sec.gov/files/company_tickers.json", { "User-Agent": UA }));
    const m = {}; for (const v of Object.values(j)) m[String(v.ticker).toUpperCase()] = v.cik_str; return m;
  });
}
async function facts(cik) {
  return cached("cf_" + cik + ".json", async () => {
    await sleep(150);
    try { return JSON.parse(await get(`https://data.sec.gov/api/xbrl/companyfacts/CIK${String(cik).padStart(10, "0")}.json`, { "User-Agent": UA })); }
    catch (e) { return null; }
  });
}

/* SEC fundamentals as of a day, same logic as R.secFundamentals, but each filing date is computed once */
const dnum = s => Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10)) / 864e5;
function finTimeline(cf) {
  const rows = R.secRows(cf); if (!rows.length) return null;
  const dates = [...new Set(rows.filter(r => r[5] && r[4] && /^(10-|20-|40-)/.test(r[4])).map(r => dnum(r[5])))].filter(d => d >= dnum("2017-06-01")).sort((a, b) => a - b);
  const foreign = new Set(rows.filter(r => r[5] && /^(20-|40-)/.test(r[4] || "")).map(r => dnum(r[5])));
  return { rows, dates, foreign, memo: new Map() };
}
function finAt(tl, day, price) {
  if (!tl) return null;
  const today = dnum(day);
  for (let i = tl.dates.length - 1; i >= 0; i--) {
    const D = tl.dates[i];
    if (D + 1 > today) continue;
    if (today - (D + 1) > (tl.foreign.has(D) ? 400 : 200)) return null;
    if (!tl.memo.has(D)) tl.memo.set(D, R.fundamentalsAt(tl.rows, D));
    const r0 = tl.memo.get(D); if (!r0) continue;
    const r = Object.assign({}, r0), usd = !r.money || r.money === "USD";
    r.Z = r.zb != null && usd && price && r.sh && r.TL ? r.zb + 0.6 * (price * r.sh) / r.TL : null;
    r.dil = r.shg == null ? null : r.shg > .10;
    return r;
  }
  return null;
}

/* daily resistances like pivots(window 3) + cluster(tol 2%) on the server, over the last 126 sessions */
function resistances(b, upto) {
  const lo = Math.max(0, upto - 125), w = 3, lv = [];
  for (let i = lo + w; i <= upto - w; i++) {
    let hi = true, lw = true;
    for (let k = i - w; k <= i + w; k++) { if (b[k][2] > b[i][2]) hi = false; if (b[k][3] < b[i][3]) lw = false; }
    if (hi) lv.push(b[i][2]); if (lw) lv.push(b[i][3]);
  }
  lv.sort((a, c) => a - c);
  const groups = [];
  for (const v of lv) {
    const g = groups[groups.length - 1], m = g ? g.reduce((a, c) => a + c, 0) / g.length : null;
    if (g && Math.abs(v - m) / Math.max(m, 1e-9) <= 0.02) g.push(v); else groups.push([v]);
  }
  return groups.map(g => g.reduce((a, c) => a + c, 0) / g.length);
}

/* the card's plan, same as the server: stop = max(2 ATR, 2%), target = first resistance (nearest first, up to 8) with R:R >= 2 */
function cardPlan(entry, atr, levels) {
  if (!(entry > 0) || !(atr > 0)) return null;
  const dist = Math.max(2 * atr, 0.02 * entry);
  for (const lv of levels.filter(v => v > entry).sort((a, b) => a - b).slice(0, 8))
    if ((lv - entry) / dist >= 2) return { stop: entry - dist, target: lv };
  return null;
}
const BOOK = 1000, POS = 0.5;   // the US book and the 50% cap per position

const stats = xs => {
  const n = xs.length; if (!n) return { n: 0 };
  const m = xs.reduce((a, c) => a + c, 0) / n, sd = Math.sqrt(xs.reduce((a, c) => a + (c - m) ** 2, 0) / Math.max(1, n - 1));
  return { n, meanPct: +(m * 100).toFixed(3), hitPct: +(xs.filter(x => x > 0).length / n * 100).toFixed(1), sePct: +(sd / Math.sqrt(n) * 100).toFixed(3), t: +(m / (sd / Math.sqrt(n) || 1e9)).toFixed(2) };
};

(async () => {
  const syms = fs.readFileSync(listFile, "utf8").split(/\s+/).map(s => s.trim().toUpperCase()).filter(Boolean);
  const map = await secMap();
  const spy = await bars("SPY");
  const mean = a => a.reduce((x, y) => x + y, 0) / a.length;
  const fwdOf = (D, i, h) => (i + h < D.b.length ? D.b[i + h][4] / D.b[i][4] - 1 : null);
  const data = {};
  for (const s of syms) {
    try {
      const b = await bars(s); if (b.length < 300) continue;
      const cik = map[s.replace(/-/g, ".")] || map[s];
      data[s] = { b, idx: new Map(b.map((r, i) => [r[0], i])), tl: cik ? finTimeline(await facts(cik)) : null };
    } catch (e) { console.error("skip", s, e.message); }
  }
  const names = Object.keys(data);
  console.error(`loaded ${names.length} of ${syms.length} symbols`);
  const spyIdx = new Map(spy.map((r, i) => [r[0], i]));
  const start = spy.length - YEARS * 252;
  const card = { A: [], B: [] }, legacy = { A: [], B: [] }, byYear = {}, deciles = Array.from({ length: 10 }, () => []);
  /* سؤال المستخدم: هل ترتيب اللوحة بيمشي مع الأداء الحقيقي؟ أعلى 10% مقابل أقل 10%، على 5 و20 جلسة،
     والفرق عن SPY في نفس النافذة. بيقيس الترتيب نفسه اللي الصفحة بتعرضه (newRank)، من غير أي تغيير في القواعد. */
  const HZ = [5, 20];
  const topBot = {}; HZ.forEach(h => { topBot[h] = []; });
  const busyUntil = {}, busyLegacy = {};   // one open trade per name at a time (no stacking the same name)
  let noPlan = 0, skippedOpen = 0;
  for (let di = Math.max(260, start); di < spy.length - 1; di++) {
    const day = spy[di][0], spy20 = di >= 20 ? (spy[di][4] / spy[di - 20][4] - 1) * 100 : null;
    const U = [];
    for (const s of names) {
      const D = data[s], i = D.idx.get(day); if (i == null || i < 260) continue;
      const win = D.b.slice(Math.max(0, i - 299), i + 1);   // 300 sessions: enough for MA200, 252-day high, 126-day supports
      const x = R.technicals(win, { spy20d: spy20 });
      const f = finAt(D.tl, day, x.price);
      const fr = R.finScore(f ? { pm: f.pm, rg: f.rg, eg: f.eg, de: f.de, cr: f.cr, fcf: f.fcf, ocf: f.ocf, F: f.F, Z: f.Z, dil: f.dil } : {}, x);
      x.fin = fr.score; x.univ = R.inUniverse(x);
      U.push({ t: s, i, x, dilution: !!(f && f.dil) });
    }
    R.rankList(U);
    /* عائد كل نافذة للـSPY من نفس اليوم، عشان المقارنة تبقى على نفس الجلسات */
    const spyH = {}; HZ.forEach(h => { spyH[h] = di + h < spy.length ? spy[di + h][4] / spy[di][4] - 1 : null; });
    const ranked = U.filter(s => s.x.newRank != null);
    if (ranked.length >= 20) {
      const ord = ranked.slice().sort((a, b) => b.x.newRank - a.x.newRank);
      const k = Math.max(1, Math.floor(ord.length / 10));
      const topSet = ord.slice(0, k), botSet = ord.slice(ord.length - k);
      HZ.forEach(h => {
        const sp = spyH[h];
        if (sp == null) return;
        const rTop = [], rBot = [];
        for (const s of topSet) { const v = fwdOf(data[s.t], s.i, h); if (v != null) rTop.push(v); }
        for (const s of botSet) { const v = fwdOf(data[s.t], s.i, h); if (v != null) rBot.push(v); }
        if (!rTop.length || !rBot.length) return;
        topBot[h].push({ day, top: mean(rTop), bottom: mean(rBot), spy: sp, nTop: rTop.length, nBot: rBot.length });
      });
    }
    for (const s of U) {
      s.x.grade = R.gradeBuy(s);
      const D = data[s.t], j = s.i + 20;
      if (s.x.newRank != null && j < D.b.length) deciles[Math.min(9, Math.floor(s.x.newRank * 10))].push(D.b[j][4] / D.b[s.i][4] - 1);
      if (s.x.grade !== "A" && s.x.grade !== "B") continue;
      const after = D.b.slice(s.i + 1, s.i + 1 + R.RULES.maxDays);
      if (!after.length) continue;
      if (!(busyLegacy[s.t] >= s.i)) {   // the old rule on the same A/B signals, also one open trade per name
        const p0 = s.x.price, a0 = s.x.atr;
        const zl = R.paperStep(R.paperFromSignal({ t: s.t, x: Object.assign({}, s.x) }, day, { plan: { stop: p0 - 2 * a0, target: p0 + 4 * a0 }, shares: BOOK * POS / p0 }), after);
        if (zl.status === "closed") { legacy[s.x.grade].push(zl.retNet); busyLegacy[s.t] = s.i + zl.days; }
      }
      if (busyUntil[s.t] && busyUntil[s.t] >= s.i) continue;
      const pl = cardPlan(s.x.price, s.x.atr, resistances(D.b, s.i));
      if (!pl) { noPlan++; continue; }
      const z = R.paperStep(R.paperFromSignal({ t: s.t, x: Object.assign({}, s.x) }, day, { plan: pl, shares: BOOK * POS / s.x.price }), after);
      if (z.status === "skipped") { skippedOpen++; continue; }
      if (z.status !== "closed") continue;
      card[s.x.grade].push(z.retNet);
      (byYear[day.slice(0, 4)] = byYear[day.slice(0, 4)] || []).push(z.retNet);
      busyUntil[s.t] = s.i + z.days;
    }
  }
  const res = {
    at: new Date().toISOString(), symbols: names.length, years: YEARS, from: spy[Math.max(260, start)][0], to: spy[spy.length - 1][0],
    rules: "card: stop max(2 ATR, 2%), first daily resistance with 1:2, next-open entry, 20 sessions, 500$ position, IBKR + spread cost; legacy: 2 ATR / 4 ATR exits, same cost",
    card: { A: stats(card.A), B: stats(card.B), AB: stats(card.A.concat(card.B)) },
    legacy_same_signals: { A: stats(legacy.A), B: stats(legacy.B) },
    card_by_year: Object.fromEntries(Object.entries(byYear).map(([y, v]) => [y, stats(v)])),
    rank_deciles_fwd20: deciles.map((v, k) => Object.assign({ decile: k + 1 }, stats(v))),
    rank_top_bottom_vs_spy: Object.fromEntries(HZ.map(h => {
      const rowsH = topBot[h];
      const top = rowsH.map(r => r.top), bottom = rowsH.map(r => r.bottom), sp = rowsH.map(r => r.spy);
      const spread = rowsH.map(r => r.top - r.bottom), topEx = rowsH.map(r => r.top - r.spy), botEx = rowsH.map(r => r.bottom - r.spy);
      return [String(h), {
        sessions: h, days: rowsH.length,
        top: Object.assign(stats(top), { note: "أعلى 10% في الترتيب: متوسط عائد النافذة لكل يوم" }),
        bottom: Object.assign(stats(bottom), { note: "أقل 10% في الترتيب" }),
        spy: stats(sp),
        spread_top_minus_bottom: stats(spread),
        top_excess_vs_spy: stats(topEx),
        bottom_excess_vs_spy: stats(botEx),
        avg_names_top: rowsH.length ? +(rowsH.reduce((a, r) => a + r.nTop, 0) / rowsH.length).toFixed(1) : 0,
        avg_names_bottom: rowsH.length ? +(rowsH.reduce((a, r) => a + r.nBot, 0) / rowsH.length).toFixed(1) : 0
      }];
    })),
    signals_without_plan: noPlan, skipped_at_open: skippedOpen,
    caveats: ["universe = today's listed names: survivorship bias, results are too high",
      "news is not available historically, so the negative-news block is never applied",
      "sector strength is not available, so that part is left out of the financial score (as when it is missing live)",
      "daily resistance only: the smaller target frames cannot be tested on two years of free data",
      "trades of different names overlap in time; the t value treats them as independent, so it is too high"]
  };
  const txt = JSON.stringify(res, null, 1);
  if (OUT) fs.writeFileSync(OUT, txt);
  console.log(txt);
})().catch(e => { console.error(e); process.exit(1); });
