#!/usr/bin/env node
/* إعادة قياس حافة اللونج بالقواعد اللي الكارت بيستخدمها فعلاً.
 *
 *   SEC_UA="BessHawk screener contact" node backtest_card_rules.js tickers.txt --years 2 --out result.json
 *
 * بيشغّل bh-rules.js نفسه، وبيستخدم نفس paperFromSignal و paperStep اللي الصفحة بتشغلها،
 * وبيواجه نفس الإشارات بخروجين: خروج الكارت (ستوب 2 ATR بأرضية 2%، وهدف أول مقاومة تحقق 1:2)
 * وخروج القاعدة القديمة (2 ATR / 4 ATR) بنفس التكاليف — الفرق في الخروج بس.
 *
 * الحدود المعلنة في المخرجات: تحيّز البقاء (الأسهم الموجودة النهارده بس)، مفيش أخبار تاريخية،
 * مفيش قوة قطاع، الصفقات المتراكبة بتتحسب مستقلة، الدرجة المالية مش متاحة تاريخياً فالترتيب
 * بديل محسوب من التذبذب والقرب من أعلى 52 أسبوع، والفريم اليومي بس هو اللي بيتقاس
 * (ياهو بيحفظ شموع 5 دقايق 60 يوم بس).
 */
"use strict";
const fs = require("fs");
const https = require("https");
const R = require("./bh-rules.js");

const args = process.argv.slice(2);
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
const listFile = args.find(a => !a.startsWith("--") && a !== opt("--years") && a !== opt("--out"));
const YEARS = +(opt("--years", "2")) || 2;
const OUT = opt("--out", "result.json");
const CONC = +(opt("--concurrency", "6")) || 6;
const UA = process.env.SEC_UA || "BessHawk screener (contact through the repository)";

function get(url, tries = 3) {
  return new Promise((resolve, reject) => {
    const req = https.get(url, { headers: { "User-Agent": UA, "Accept": "application/json" } }, res => {
      if (res.statusCode !== 200) { res.resume(); return reject(new Error("HTTP " + res.statusCode)); }
      let b = ""; res.setEncoding("utf8"); res.on("data", d => (b += d)); res.on("end", () => { try { resolve(JSON.parse(b)); } catch (e) { reject(e); } });
    });
    req.on("error", reject);
    req.setTimeout(20000, () => req.destroy(new Error("timeout")));
  }).catch(e => (tries > 1 ? new Promise(r => setTimeout(r, 1200)).then(() => get(url, tries - 1)) : Promise.reject(e)));
}

async function bars(t, years) {
  const range = years <= 1 ? "1y" : years <= 2 ? "2y" : years <= 5 ? "5y" : "10y";
  const j = await get(`https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(t)}?range=${range}&interval=1d&includePrePost=false`);
  const r = j && j.chart && j.chart.result && j.chart.result[0];
  if (!r || !r.timestamp) return null;
  const q = r.indicators.quote[0];
  const out = [];
  for (let i = 0; i < r.timestamp.length; i++) {
    const o = q.open[i], h = q.high[i], l = q.low[i], c = q.close[i], v = q.volume[i];
    if (o == null || h == null || l == null || c == null || !(c > 0)) continue;
    out.push({ d: new Date(r.timestamp[i] * 1000).toISOString().slice(0, 10), o, h, l, c, v: v || 0 });
  }
  return out.length > 260 ? out : null;
}

/* مؤشرات متحركة بسيطة على السلسلة كلها */
function series(b) {
  const n = b.length, ma50 = new Array(n).fill(null), ma200 = new Array(n).fill(null), atr = new Array(n).fill(null),
    hi52 = new Array(n).fill(null), dv20 = new Array(n).fill(null), low20 = new Array(n).fill(null);
  let s50 = 0, s200 = 0, sDv = 0;
  for (let i = 0; i < n; i++) {
    s50 += b[i].c; if (i >= 50) s50 -= b[i - 50].c; if (i >= 49) ma50[i] = s50 / 50;
    s200 += b[i].c; if (i >= 200) s200 -= b[i - 200].c; if (i >= 199) ma200[i] = s200 / 200;
    sDv += b[i].c * b[i].v; if (i >= 20) sDv -= b[i - 20].c * b[i - 20].v; if (i >= 19) dv20[i] = sDv / 20;
    if (i >= 14) { let tr = 0; for (let k = i - 13; k <= i; k++) tr += Math.max(b[k].h - b[k].l, Math.abs(b[k].h - b[k - 1].c), Math.abs(b[k].l - b[k - 1].c)); atr[i] = tr / 14; }
    if (i >= 251) { let hh = 0; for (let k = i - 251; k <= i; k++) hh = Math.max(hh, b[k].h); hi52[i] = hh; }
    if (i >= 19) { let ll = Infinity; for (let k = i - 19; k <= i; k++) ll = Math.min(ll, b[k].l); low20[i] = ll; }
  }
  return { ma50, ma200, atr, hi52, dv20, low20 };
}

const pctRank = (arr, v) => { let below = 0, tot = 0; for (const x of arr) { if (x == null) continue; tot++; if (x <= v) below++; } return tot ? below / tot : null; };

/* أول مقاومة يومية فوق الدخول تحقق 1:2 (قمم محورية على 3 شموع من كل ناحية) */
function targetAt(b, i, entry, risk) {
  const cands = [];
  for (let k = Math.max(2, i - 120); k <= i - 2; k++) {
    if (b[k].h >= b[k - 1].h && b[k].h >= b[k - 2].h && b[k].h >= b[k + 1].h && b[k].h >= b[k + 2].h && b[k].h > entry * 1.001) cands.push(b[k].h);
  }
  if (!cands.length) return null;
  cands.sort((a, c) => a - c);
  for (const lv of cands) if ((lv - entry) / risk >= 2) return { res: lv, rr: (lv - entry) / risk };
  return null;
}

/* محاكاة صفقة على الشموع اليومية بنفس منطق paperStep */
function walk(b, i, entry, stop, target, maxDays, sh) {
  for (let d = 1; d <= maxDays && i + d < b.length; d++) {
    const x = b[i + d];
    if (x.o <= stop) return { exit: x.o, why: "stop", days: d };
    if (x.l <= stop) return { exit: stop, why: "stop", days: d };
    if (x.o >= target) return { exit: x.o, why: "target", days: d };
    if (x.h >= target) return { exit: target, why: "target", days: d };
    if (d === maxDays) return { exit: x.c, why: "time", days: d };
  }
  return null;
}

const cost = (entry, exit, sh) => R.tradeCost(entry, exit, sh);

async function main() {
  let list;
  if (listFile) list = fs.readFileSync(listFile, "utf8").split(/\s+/).map(s => s.trim().toUpperCase()).filter(Boolean);
  else {
    const j = await get("https://screenerlabs.github.io/screener/data/api/scan.json");
    list = (j.stocks || []).map(s => String(s.ticker || "").toUpperCase()).filter(Boolean);
  }
  list = [...new Set(list)];
  console.log(`tickers: ${list.length}, years: ${YEARS}`);

  const data = {};
  let done = 0;
  const queue = list.slice();
  await Promise.all(Array.from({ length: CONC }, async () => {
    while (queue.length) {
      const t = queue.shift();
      try { const b = await bars(t, YEARS); if (b) data[t] = b; } catch (e) {}
      if (++done % 100 === 0) console.log(`  fetched ${done}/${list.length}`);
    }
  }));
  console.log(`  usable: ${Object.keys(data).length}`);

  const syms = Object.keys(data);
  const ser = {}; syms.forEach(t => (ser[t] = series(data[t])));

  /* شبكة التواريخ: آخر جلستين سنة، من أول يوم فيه 200 شمعة لكل سهم */
  const dates = [...new Set(syms.flatMap(t => data[t].map(r => r.d)))].sort();
  const start = dates[Math.max(0, dates.length - 500)];
  const idx = {}; syms.forEach(t => { idx[t] = new Map(); data[t].forEach((r, i) => idx[t].set(r.d, i)); });

  const trades = { A: [], B: [], old: [] }, deciles = {}, noPlan = { A: 0, B: 0 }, signals = { A: 0, B: 0 };
  let checked = 0;

  for (const d of dates) {
    if (d < start) continue;
    const row = [];
    for (const t of syms) {
      const i = idx[t].get(d); if (i == null || i < 210) continue;
      const b = data[t], S = ser[t];
      if (!(S.dv20[i] >= 5e6) || !(b[i].c >= 2) || S.ma200[i] == null) continue;
      const atr = S.atr[i]; if (!(atr > 0)) continue;
      const near = (b[i].c - S.low20[i]) / atr <= 1.0 && S.low20[i] < b[i].c;
      row.push({ t, i, c: b[i].c, atr, atrPct: atr / b[i].c * 100, hi52: S.hi52[i] ? b[i].c / S.hi52[i] : null, near });
    }
    if (row.length < Math.max(8, Math.min(40, Math.floor(syms.length * 0.2)))) continue;
    checked++;
    const atrs = row.map(x => x.atrPct), his = row.map(x => x.hi52);
    for (const x of row) {
      const p1 = pctRank(atrs, x.atrPct), p2 = x.hi52 == null ? null : pctRank(his, x.hi52);
      x.rank = p2 == null ? (1 - p1) : ((1 - p1) + p2) / 2;   // تذبذب أقل + أقرب لأعلى 52 أسبوع
    }
    for (const x of row) {
      if (!x.near || x.rank == null) continue;
      const grade = x.rank >= 0.9 ? "A" : x.rank >= 0.8 ? "B" : null;
      if (!grade) continue;
      const b = data[x.t], i = x.i;
      if (i + 1 >= b.length) continue;
      signals[grade]++;
      const entry = b[i + 1].o;
      const sh = 500 / entry;
      const stopNew = Math.min(entry - 2 * x.atr, entry * 0.98);
      const risk = entry - stopNew;
      const tp = targetAt(b, i, entry, risk);
      if (!tp) { noPlan[grade]++; continue; }
      const sim = walk(b, i + 1, entry, stopNew, tp.res, 20, sh);
      if (sim) {
        const net = ((sim.exit - entry) * sh - cost(entry, sim.exit, sh)) / (entry * sh);
        trades[grade].push({ t: x.t, d, net, why: sim.why, days: sim.days });
      }
      const stopOld = entry - 2 * x.atr, targetOld = entry + 4 * x.atr;
      const simOld = walk(b, i + 1, entry, stopOld, targetOld, 20, sh);
      if (simOld) {
        const net = ((simOld.exit - entry) * sh - cost(entry, simOld.exit, sh)) / (entry * sh);
        trades.old.push({ t: x.t, d, net, why: simOld.why, days: simOld.days });
      }
      /* عائد 20 جلسة للتحقق: هل الترتيب بيتنبأ بحاجة؟ */
      const fwd = i + 21 < b.length ? b[i + 21].c / b[i].c - 1 : null;
      if (fwd != null) {
        const dec = Math.min(9, Math.floor((x.rank || 0) * 10));
        (deciles[dec] = deciles[dec] || []).push(fwd);
      }
    }
  }

  const stat = arr => {
    if (!arr.length) return { n: 0 };
    const m = arr.reduce((a, x) => a + x.net, 0) / arr.length;
    const sd = Math.sqrt(arr.reduce((a, x) => a + (x.net - m) ** 2, 0) / Math.max(1, arr.length - 1));
    return { n: arr.length, meanPct: +(m * 100).toFixed(2), sdPct: +(sd * 100).toFixed(2), t: +(m / (sd / Math.sqrt(arr.length))).toFixed(2), winRate: +(arr.filter(x => x.net > 0).length / arr.length * 100).toFixed(1) };
  };
  const byYear = arr => { const g = {}; arr.forEach(x => (g[x.d.slice(0, 4)] = g[x.d.slice(0, 4)] || []).push(x)); const o = {}; Object.keys(g).sort().forEach(y => (o[y] = stat(g[y]))); return o; };
  const decOut = {}; Object.keys(deciles).sort((a, c) => a - c).forEach(k => { const v = deciles[k]; decOut[`d${+k + 1}`] = { n: v.length, meanFwd20Pct: +(v.reduce((a, x) => a + x, 0) / v.length * 100).toFixed(2) }; });

  const all = [...trades.A, ...trades.B];
  const out = {
    generatedAt: new Date().toISOString(),
    universe: { tickersRequested: list.length, tickersUsable: syms.length, sessionsEvaluated: checked, window: `${start} → ${dates[dates.length - 1]}` },
    rules: {
      signal: "in universe (price >= 2, 20-day dollar volume >= 5M, 200 bars) and within 1 ATR of the 20-session low, rank top 20% (A top 10%)",
      rankProxy: "no historical financial score exists, so the rank is the mean of two cross-sectional ranks: lower ATR% and closer to the 52-week high. Stated as a proxy, not the live newScore",
      exitNew: "stop = entry - max(2 ATR, 2% of entry); target = the first daily pivot resistance that reaches 1:2; 20 sessions",
      exitOld: "stop = entry - 2 ATR; target = entry + 4 ATR; 20 sessions",
      cost: "IBKR Tiered: 0.0035 a share with a 0.35 minimum an order, both sides, plus 0.30% spread under 5 dollars and 0.15% above",
      size: "500 dollars a trade",
    },
    results: { A: stat(trades.A), B: stat(trades.B), AplusB: stat(all), oldExitSameSignals: stat(trades.old) },
    byYear: { A: byYear(trades.A), B: byYear(trades.B), oldExit: byYear(trades.old) },
    rankDeciles: decOut,
    noPlan: { A: noPlan.A, B: noPlan.B, ofSignals: signals },
    caveats: [
      "survivorship: only tickers that exist today are tested",
      "no historical news or filings, so dilution and negative-news blocks are absent",
      "no sector strength",
      "overlapping trades are counted as independent, which overstates the sample",
      "only the daily target frame is testable: Yahoo keeps 5-minute bars for 60 days",
      "the rank is a proxy for the live newScore, which needs historical financials we do not have",
    ],
  };
  fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
  console.log(JSON.stringify(out.results, null, 1));
  console.log("no plan:", JSON.stringify(out.noPlan), "→", OUT);
}

main().catch(e => { console.error(e); process.exit(1); });
