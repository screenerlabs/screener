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
  /* Newey-West: نوافذ 20 جلسة بتتداخل كل يوم، فالـt العادي مضخّم. بنصححه ببيانات بارتليت. */
  const nwT = (xs, lag) => {
    const n = xs.length; if (n < 5) return null;
    const m = xs.reduce((a, c) => a + c, 0) / n;
    let g0 = 0; for (const x of xs) g0 += (x - m) * (x - m); g0 /= n;
    let v = g0;
    for (let l = 1; l <= lag; l++) {
      let gl = 0; for (let i = l; i < n; i++) gl += (xs[i] - m) * (xs[i - l] - m); gl /= n;
      v += 2 * (1 - l / (lag + 1)) * gl;
    }
    const se = Math.sqrt(Math.max(v, 0) / n);
    return se ? +(m / se).toFixed(2) : null;
  };
  const statsNW = (xs, lag) => Object.assign(stats(xs), { tNW: nwT(xs, lag), nwLag: lag });
  const pctRank = vals => {
    const ok = vals.map((v, i) => [v, i]).filter(p => p[0] != null && isFinite(p[0])).sort((a, b) => a[0] - b[0]);
    const out = vals.map(() => null), N = ok.length;
    for (let i = 0; i < N;) { let j = i; while (j + 1 < N && ok[j + 1][0] === ok[i][0]) j++;
      const avg = (i + 1 + j + 1) / 2; for (let k = i; k <= j; k++) out[ok[k][1]] = avg / N; i = j + 1; }
    return out;
  };
  const Y1_END = "2025-12-17";   // التظبيط على السنة الأولى، والقياس على التانية (من غير أي اختيار بعد رؤية النتيجة)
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
  const gradeDays = { A: [], B: [], AB: [] };
  /* سؤال المستخدم: هل ترتيب اللوحة بيمشي مع الأداء الحقيقي؟ أعلى 10% مقابل أقل 10%، على 5 و20 جلسة،
     والفرق عن SPY في نفس النافذة. بيقيس الترتيب نفسه اللي الصفحة بتعرضه (newRank)، من غير أي تغيير في القواعد. */
  const HZ = [5, 20];
  const topBot = {}; HZ.forEach(h => { topBot[h] = []; });
  /* كل مكوّن لوحده على نفس العينة ونفس النوافذ، ومعاه خط أساس عشوائي ببذرة ثابتة:
     من غيره مفيش طريقة نعرف الانعكاس حقيقي ولا ضوضاء. */
  /* اتجاه كل مكوّن زي ما الترتيب بيستخدمه بالظبط: rankList = (pct(fin) + pct(-atrPct) + pct(hi52)) / 3
     فـ atrp_inv (الأقل تقلباً) هو اللي الترتيب بيكافئه، و atrp الخام مقلوب عنه ومكتوب هنا للمقارنة بس. */
  const COMPS = { fin: s => s.x.fin, atrp_inv: s => (s.x.atrPct == null ? null : -s.x.atrPct),
                  atrp_raw: s => s.x.atrPct, hi52: s => s.x.hi52, random: null };
  /* مرشحين الترتيب (محاكاة جوه الاختبار، مش تغيير في القواعد): نفس وزن rankList بالحرف */
  const CANDS = { no_hi52: ["fin", "atrp_inv"], inv_hi52: ["fin", "atrp_inv", "hi52_inv"] };
  const candDays = {}; Object.keys(CANDS).forEach(k => { candDays[k] = []; });
  const compDays = {}; Object.keys(COMPS).forEach(k => { compDays[k] = []; });
  const geom = { top: [], bottom: [] };
  let rngState = 123456789;
  const rnd = () => { rngState = (rngState * 1664525 + 1013904223) >>> 0; return rngState / 4294967296; };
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
      /* مكوّنات الترتيب: أعلى 10% وأقل 10% لكل مكوّن، ونفس الحجم للخط العشوائي */
      const f5 = s => fwdOf(data[s.t], s.i, 5), f20 = s => fwdOf(data[s.t], s.i, 20);
      if (spyH[5] != null && spyH[20] != null) {
        for (const [cname, fn] of Object.entries(COMPS)) {
          let tSet, bSet;
          if (!fn) {
            const sh = ranked.slice();
            for (let q = sh.length - 1; q > 0; q--) { const j = Math.floor(rnd() * (q + 1)); const tmp = sh[q]; sh[q] = sh[j]; sh[j] = tmp; }
            tSet = sh.slice(0, k); bSet = sh.slice(sh.length - k);
          } else {
            const arr = ranked.filter(s => fn(s) != null).sort((a, b) => fn(b) - fn(a));
            if (arr.length < 20) continue;
            tSet = arr.slice(0, k); bSet = arr.slice(arr.length - k);
          }
          const t5 = tSet.map(f5).filter(v => v != null), b5 = bSet.map(f5).filter(v => v != null);
          const t20 = tSet.map(f20).filter(v => v != null), b20 = bSet.map(f20).filter(v => v != null);
          if (!t5.length || !t20.length) continue;
          compDays[cname].push({ day, top5: mean(t5), bot5: b5.length ? mean(b5) : null,
            top20: mean(t20), bot20: b20.length ? mean(b20) : null, spy5: spyH[5], spy20: spyH[20] });
        }
        /* المرشحين: نفس العينة ونفس الحجم، بوزن متساوي زي rankList */
        for (const [cname, parts] of Object.entries(CANDS)) {
          const src = { fin: s => s.x.fin, atrp_inv: s => (s.x.atrPct == null ? null : -s.x.atrPct), hi52_inv: s => (s.x.hi52 == null ? null : -s.x.hi52) };
          const cols = parts.map(p => pctRank(ranked.map(src[p])));
          const sc = ranked.map((s, i) => (cols.every(c => c[i] != null) ? cols.reduce((a, c) => a + c[i], 0) / cols.length : null));
          const arr = ranked.map((s, i) => ({ s, v: sc[i] })).filter(o => o.v != null).sort((a, b) => b.v - a.v);
          if (arr.length < 20) continue;
          const tSet = arr.slice(0, k).map(o => o.s), bSet = arr.slice(arr.length - k).map(o => o.s);
          const t5 = tSet.map(f5).filter(v => v != null), t20 = tSet.map(f20).filter(v => v != null);
          const b5 = bSet.map(f5).filter(v => v != null), b20 = bSet.map(f20).filter(v => v != null);
          if (!t5.length || !t20.length) continue;
          candDays[cname].push({ day, top5: mean(t5), top20: mean(t20),
            bot5: b5.length ? mean(b5) : null, bot20: b20.length ? mean(b20) : null, spy5: spyH[5], spy20: spyH[20] });
        }
        /* هندسة الستوب: القمة بتتختار قريبة من الدعم فالستوب قريب؟ (2 ATR لكل سهم) */
        for (const [side, set] of [["top", ord.slice(0, k)], ["bottom", ord.slice(ord.length - k)]]) {
          for (const s of set) {
            const atr = s.x.atr, px = s.x.price;
            if (!atr || !px) continue;
            const D = data[s.t], stopPx = px - 2 * atr;
            let hit = false;
            for (let j = s.i + 1; j <= Math.min(s.i + 20, D.b.length - 1); j++) { if (D.b[j][3] <= stopPx) { hit = true; break; } }
            const sup = s.x.levels && s.x.levels.dS ? (px - s.x.levels.dS) / px * 100 : null;
            geom[side].push({ stopPct: 2 * atr / px, hit: hit ? 1 : 0, supPct: sup == null ? null : sup / 100 });
          }
        }
      }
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
      if (s.x.grade === "A" || s.x.grade === "B") {
        const g5 = fwdOf(D, s.i, 5), g20 = fwdOf(D, s.i, 20);
        if (g5 != null && g20 != null) gradeDays[s.x.grade].push({ day, r5: g5, r20: g20 });
      }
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
    candidate_rankings: (() => {
      const out = {};
      for (const [k2, days] of Object.entries(candDays)) {
        const seg = d => d.day < Y1_END;
        const calc = rows => {
          const e5 = rows.map(d => d.top5 - d.spy5), e20 = rows.map(d => d.top20 - d.spy20);
          return { days: rows.length, top5: statsNW(rows.map(d => d.top5), 4), top20: statsNW(rows.map(d => d.top20), 19),
                   top5_excess_vs_spy: statsNW(e5, 4), top20_excess_vs_spy: statsNW(e20, 19) };
        };
        out[k2] = { all: calc(days), y1_fit: calc(days.filter(seg)), y2_test: calc(days.filter(d => !seg(d))) };
      }
      return out;
    })(),
    components_vs_spy_and_random: (() => {
      const out = {};
      const rndByDay = Object.fromEntries((compDays.random || []).map(d => [d.day, d]));
      for (const [k2, days] of Object.entries(compDays)) {
        const ex5 = [], ex20 = [], rnd5 = [], rnd20 = [];
        for (const d of days) {
          ex5.push(d.top5 - d.spy5); ex20.push(d.top20 - d.spy20);
          const r = rndByDay[d.day];
          if (r && k2 !== "random") { rnd5.push(d.top5 - r.top5); rnd20.push(d.top20 - r.top20); }
        }
        const seg = d => d.day < Y1_END;
        const side = (rows) => {
          const r5 = rows.map(d => d.top5), r20 = rows.map(d => d.top20);
          const s5 = rows.map(d => d.top5 - d.spy5), s20 = rows.map(d => d.top20 - d.spy20);
          const rr = rows.map(d => (rndByDay[d.day] ? d.top5 - rndByDay[d.day].top5 : null)).filter(v => v != null);
          const rr20 = rows.map(d => (rndByDay[d.day] ? d.top20 - rndByDay[d.day].top20 : null)).filter(v => v != null);
          return { days: rows.length, top5: statsNW(r5, 4), top20: statsNW(r20, 19),
                   top5_excess_vs_spy: statsNW(s5, 4), top20_excess_vs_spy: statsNW(s20, 19),
                   top5_minus_random: k2 === "random" ? { n: 0 } : statsNW(rr, 4),
                   top20_minus_random: k2 === "random" ? { n: 0 } : statsNW(rr20, 19) };
        };
        out[k2] = Object.assign(side(days), { y1_fit: side(days.filter(seg)), y2_test: side(days.filter(d => !seg(d))),
          bottom5: stats(days.filter(d => d.bot5 != null).map(d => d.bot5)) });
      }
      return out;
    })(),
    grades_forward: (() => {
      const sp = {}; HZ.forEach(h => { sp[h] = new Map(topBot[h].map(r => [r.day, r.spy])); });
      const one = (rows, label) => {
        const r5 = [], r20 = [], e5 = [], e20 = [];
        for (const r of rows) { r5.push(r.r5); r20.push(r.r20); const s5 = sp[5].get(r.day), s20 = sp[20].get(r.day);
          if (s5 != null) e5.push(r.r5 - s5); if (s20 != null) e20.push(r.r20 - s20); }
        return { label, n: rows.length, h5: stats(r5), h20: stats(r20), h5_excess_vs_spy: stats(e5), h20_excess_vs_spy: stats(e20) };
      };
      return { A: one(gradeDays.A, "A"), B: one(gradeDays.B, "B"), AB: one(gradeDays.A.concat(gradeDays.B), "A+B") };
    })(),
    stop_geometry: {
      top: { n: geom.top.length, stopPct: stats(geom.top.map(g => g.stopPct)), hitRate: stats(geom.top.map(g => g.hit)),
             supportDistPct: stats(geom.top.filter(g => g.supPct != null).map(g => g.supPct)) },
      bottom: { n: geom.bottom.length, stopPct: stats(geom.bottom.map(g => g.stopPct)), hitRate: stats(geom.bottom.map(g => g.hit)),
                supportDistPct: stats(geom.bottom.filter(g => g.supPct != null).map(g => g.supPct)) }
    },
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
