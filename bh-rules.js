/* BessHawk new scoring rules (from the backtest, besshawk_backtest.py). One file for the server (Node / Worker) and the page.
   Every number here matches the backtest: same financial score, same ATR, same 52-week high, same supports, same ranks,
   same A/B rules, same exits (stop 2 ATR, target 4 ATR, max 20 sessions, entry at the next open).
   Use:  Node/Worker: const R = require("./bh-rules.js")  or  import R from "./bh-rules.js"  |  page: add bh-rules.js as a script tag before the app, then use window.BHRules
   «أداة فحص وتصفية فقط، وليست توصية بالشراء أو البيع» */
(function (root, factory) {
  const R = factory();
  if (typeof module === "object" && module.exports) module.exports = R;
  else root.BHRules = R;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";
  const num = v => { const x = typeof v === "string" ? parseFloat(v.replace(/[,$%]/g, "")) : v; return typeof x === "number" && isFinite(x) ? x : null; };

  /* ---------- settings (all from the backtest) ---------- */
  const RULES = {
    minPrice: 2, minDollarVol: 5e6,          // universe: price >= $2 and 20-day average dollar volume >= $5M, and 200 bars (MA200) exist. No max price, no market-cap cap.
    gradeA: 0.9, gradeB: 0.8,                // newRank must be ABOVE these (backtest: rank > .9 / > .8)
    spikeDay: 15, spike5: 25,                // % ; spike = up >= 15% today or >= 25% in 5 sessions -> never buy
    stopATR: 2, stopFloorPct: 0.02, maxDays: 20,   // الستوب 2 ATR بأرضية 2%، والهدف أول مقاومة تحقق 1:2 (من السيرفر)، و20 جلسة
    cost: 0.002,                             // round-trip cost used in the backtest
    pivot: 5, supLook: 126                   // support = pivot low (5 bars each side) in the last 126 sessions
  };

  /* ---------- helpers ---------- */
  // numpy/pandas .round(): half to even (72.5 -> 72, 73.5 -> 74)
  function roundHalfEven(x) {
    if (x == null || !isFinite(x)) return null;
    const r = Math.round(x);
    return Math.abs(x % 1) === 0.5 && r % 2 !== 0 ? r - 1 : r;
  }
  // pandas rank(pct=True), method "average", NaN ignored. Returns array of 0..1 or null.
  function pctRanks(vals) {
    const ok = vals.map((v, i) => [num(v), i]).filter(p => p[0] != null).sort((a, b) => a[0] - b[0]);
    const out = vals.map(() => null), N = ok.length;
    for (let i = 0; i < N;) {
      let j = i; while (j + 1 < N && ok[j + 1][0] === ok[i][0]) j++;
      const avg = (i + 1 + j + 1) / 2;
      for (let k = i; k <= j; k++) out[ok[k][1]] = avg / N;
      i = j + 1;
    }
    return out;
  }
  function tier(v, steps) { if (v == null) return null; for (const [t, s] of steps) if (v > t) return s; return 0; }

  /* bars: [[date, o, h, l, c, v], ...] or [{d,o,h,l,c,v}], oldest first */
  function parseBars(raw) {
    if (!Array.isArray(raw)) return [];
    let b = raw.map(r => Array.isArray(r) ? { d: String(r[0] || ""), o: num(r[1]), h: num(r[2]), l: num(r[3]), c: num(r[4]), v: num(r[5]) }
      : r && typeof r === "object" ? { d: String(r.d ?? r.date ?? ""), o: num(r.o ?? r.open), h: num(r.h ?? r.high), l: num(r.l ?? r.low), c: num(r.c ?? r.close), v: num(r.v ?? r.volume) } : null)
      .filter(r => r && r.h != null && r.l != null && r.c != null && r.h >= r.l && r.c > 0);
    if (b.length > 1 && b[0].d && b[b.length - 1].d && b[0].d > b[b.length - 1].d) b.reverse();
    return b;
  }

  /* ---------- technicals, exactly like build() in the backtest ---------- */
  function atrSeries(b) {             // TR max of 3, Wilder EWM alpha 1/14, adjust=False, seeded with the first TR
    const A = []; let a = null;
    for (let i = 0; i < b.length; i++) {
      const tr = i === 0 ? b[i].h - b[i].l : Math.max(b[i].h - b[i].l, Math.abs(b[i].h - b[i - 1].c), Math.abs(b[i].l - b[i - 1].c));
      a = a == null ? tr : a + (tr - a) / 14; A.push(a);
    }
    return A;
  }
  const mean = a => a.reduce((x, y) => x + y, 0) / a.length;
  function sma(b, k) { return b.length >= k ? mean(b.slice(-k).map(z => z.c)) : null; }

  /* supports at the last bar (levels() in the backtest, piv 5, look 126) */
  function supportAtLast(b, atr) {
    const T = b.length, t = T - 1, piv = RULES.pivot, look = RULES.supLook, p = b[t].c, a = atr;
    const lows = [], highs = [];
    for (let j = piv; j + piv <= t; j++) {
      let ok = true, okh = true;
      for (let k = j - piv; k <= j + piv; k++) { if (b[k].l < b[j].l) ok = false; if (b[k].h > b[j].h) okh = false; }
      if (ok) lows.push([j, b[j].l]);
      if (okh) highs.push([j, b[j].h]);
    }
    let best = null, lastj = -1, lastv = null, res = null;
    for (const [j, v] of lows) if (j >= t - look) {
      if (v <= p + 0.5 * a && (best == null || v > best)) best = v;
      if (j > lastj) { lastj = j; lastv = v; }
    }
    for (const [j, v] of highs) if (j >= t - look && v > p && (res == null || v < res)) res = v;
    let touch = null;
    if (best != null) { touch = 0; for (const [j, v] of lows) if (j >= t - 250 && Math.abs(v - best) <= 0.5 * a) touch++; }
    const dist = best != null ? (p - best) / a : null;
    const broken = lastv != null && lastv > p + 0.5 * a;
    return { sup: best, res, lastLow: lastv, touch, dist, broken, near: best != null && dist < 1 && !broken };
  }

  /* All per-stock technicals. opt: {spy20d (%), sector20d (%), week52High (fallback when < 252 bars), sharesOut} */
  function technicals(rawBars, opt = {}) {
    const b = parseBars(rawBars), T = b.length, x = { bars: T };
    if (!T) return x;
    const C = b[T - 1].c, cl = i => b[T - 1 - i]?.c;
    x.price = C;
    const A = atrSeries(b); x.atr = A[T - 1]; x.atrPct = x.atr / C;           // fraction, like the backtest atrp
    x.ma50 = sma(b, 50); x.ma200 = sma(b, 200);
    x.ret1 = T > 1 ? C / cl(1) - 1 : null; x.ret5 = T > 5 ? C / cl(5) - 1 : null; x.ret20 = T > 20 ? C / cl(20) - 1 : null;
    x.dv20 = T >= 20 && b.slice(-20).every(z => z.v != null) ? mean(b.slice(-20).map(z => z.c * z.v)) : null;
    x.trendPts = x.ma200 == null ? null : ((C > x.ma50 ? 1 : 0) + (C > x.ma200 ? 1 : 0)) / 2;
    const spy = num(opt.spy20d);
    x.rsPts = (x.ret20 == null || spy == null) ? null : (x.ret20 * 100 > spy ? 1 : 0);   // مدخل ناقص = غير معروف، مش صفر
    const s20 = num(opt.sector20d);
    x.secRel = s20 != null && spy != null ? s20 - spy : null;
    x.secPts = x.secRel == null ? null : x.secRel > 0 ? 1 : 0;
    if (T >= 252) { x.hi52 = C / Math.max(...b.slice(-252).map(z => z.c)); x.hi52From = "bars"; }
    else {
      const w = num(opt.week52High ?? opt.high52w ?? opt.fiftyTwoWeekHigh);
      x.hi52 = w && w > 0 ? Math.min(1, C / w) : null; x.hi52From = x.hi52 != null ? "week52High" : null;
    }
    if (T >= 2 * RULES.pivot + 1) Object.assign(x, supportAtLast(b, x.atr));
    else Object.assign(x, { sup: null, res: null, near: false, broken: false, dist: null, touch: null });
    x.spike = (x.ret1 != null && x.ret1 * 100 >= RULES.spikeDay) || (x.ret5 != null && x.ret5 * 100 >= RULES.spike5);
    return x;
  }

  /* ---------- financial score = backtest fin (scoreOf WITHOUT forwardEps and analyst rating) ----------
     f: {pm, rg, eg, de, cr, fcf, ocf, F, Z, dil}  (fractions; F = Piotroski 0-9; Z = Altman Z; dil = shares up > 10% in a year or offering)
     x: {trendPts, rsPts, secPts} from technicals() */
  function finScore(f, x) {
    f = f || {}; x = x || {};
    const pm = num(f.pm), rg = num(f.rg), eg = num(f.eg), de = num(f.de), cr = num(f.cr), fcf = num(f.fcf), ocf = num(f.ocf), F = num(f.F), Z = num(f.Z);
    const g = [[.15, 1], [.05, .7], [0, .4]];
    const parts = [
      ["هامش الربح", tier(pm, g), 1.5],
      ["نمو الإيرادات", tier(rg, g), 1.5],
      ["نمو الأرباح", tier(eg, g), 1],
      ["الديون", de == null ? null : de < .5 ? 1 : de < 1 ? .7 : de < 2 ? .4 : 0, 1.5],
      ["السيولة", tier(cr, [[2, 1], [1.5, .8], [1, .5]]), 1],
      ["التدفق الحر", fcf == null ? null : fcf > 0 ? 1 : 0, 1.5],
      ["التدفق التشغيلي", ocf == null ? null : ocf > 0 ? 1 : 0, 1],
      ["اتجاه السعر", x.trendPts ?? null, 1],
      ["القوة النسبية", x.rsPts ?? null, .5],
      ["Piotroski F", F == null ? null : F >= 7 ? 1 : F >= 4 ? .5 : 0, 1.5],
      ["Altman Z", Z == null ? null : Z > 2.99 ? 1 : Z >= 1.81 ? .5 : 0, 1],
      ["قوة القطاع", x.secPts ?? null, .5]
    ];
    if (f.dil === true || f.dil === 1) parts.push(["خطر زيادة الأسهم", 0, 1]);
    const tot = parts.reduce((a, p) => a + p[2], 0), got = parts.filter(p => p[1] != null);
    const gw = got.reduce((a, p) => a + p[2], 0);
    if (gw < .4 * tot || gw === 0) return { score: null, parts };
    return { score: roundHalfEven(got.reduce((a, p) => a + p[1] * p[2], 0) / gw * 100), parts };
  }
  /* map the page's fields (fundPrompt JSON) to finScore input. Missing fields stay null; never 0. */
  function finFromBessHawk(d) {
    d = d || {}; const fu = d.fundamentals || {};
    return { pm: fu.profitMargin, rg: fu.revenueGrowth, eg: fu.earningsGrowth, de: fu.debtToEquity, cr: fu.currentRatio, fcf: fu.freeCashFlow, ocf: fu.operatingCashFlow,
      F: d.fScore, Z: d.altmanZ, dil: d.sec?.dilution === true || fu.dilutionRisk === true };
  }

  /* ---------- ranking across the universe ----------
     stocks: [{t, price?, chg?, bars, fin (object for finScore) | finScore (number), spy20d, sector20d, week52High, dilution, offering, newsNegative}]
     Adds s.x = technicals + fin + newScore (0-100) + newRank (0-1) + grade + plan. Returns the same array. */
  function inUniverse(x) { return x.price != null && x.price >= RULES.minPrice && x.dv20 != null && x.dv20 >= RULES.minDollarVol && x.ma200 != null; }
  function scoreUniverse(stocks, opt = {}) {
    for (const s of stocks) {
      const x = technicals(s.bars, { spy20d: s.spy20d ?? opt.spy20d, sector20d: s.sector20d, week52High: s.week52High ?? s.high52w });
      const fr = typeof s.finScore === "number" ? { score: s.finScore, parts: [] } : finScore(s.fin, x);
      x.fin = fr.score; x.finParts = fr.parts;
      x.univ = opt.requireUniverse === false ? x.price != null : inUniverse(x);
      s.x = Object.assign(s.x || {}, x);
    }
    rankList(stocks);
    for (const s of stocks) { s.x.grade = gradeBuy(s); s.x.plan = plan(s.x.price, s.x.atr, opt); }
    return stocks;
  }
  /* ranks only (also used by the page when the server did not send ranks). Uses s.x.{fin, atrPct, hi52, univ} */
  function rankList(stocks) {
    const U = stocks.filter(s => s.x && s.x.univ !== false);
    const rf = pctRanks(U.map(s => s.x.fin)), ra = pctRanks(U.map(s => s.x.atrPct == null ? null : -s.x.atrPct)), rh = pctRanks(U.map(s => s.x.hi52));
    U.forEach((s, i) => { s.x.newScoreRaw = rf[i] != null && ra[i] != null && rh[i] != null ? (rf[i] + ra[i] + rh[i]) / 3 * 100 : null; });
    const rn = pctRanks(U.map(s => s.x.newScoreRaw));
    U.forEach((s, i) => { s.x.newScore = s.x.newScoreRaw == null ? null : Math.round(s.x.newScoreRaw); s.x.newRank = rn[i]; s.x.rankN = U.length; });
    stocks.filter(s => s.x && s.x.univ === false).forEach(s => { s.x.newScore = null; s.x.newRank = null; });
    return stocks;
  }

  /* ---------- A / B / C ----------
     s.x: {fin, newRank, near, broken, spike, univ}; s.dilution / s.offering / s.newsNegative (page: x.dilution, newsVerdict === "negative") */
  function gradeBuy(s) {
    const x = s.x || {}, why = [];
    const dil = !!(s.dilution || s.offering || x.dilution || x.dil);
    const neg = !!(s.newsNegative || x.newsNegative);
    if (x.fin == null) why.push("noFin");
    if (x.univ === false) why.push("notUniverse");
    if (x.spike) why.push("spike");
    if (dil) why.push("dilution");
    if (neg) why.push("negNews");
    if (!x.near) why.push(x.broken ? "broken" : "notNear");
    const r = x.newRank;
    let g = "C";
    if (!why.length && r != null) g = r > RULES.gradeA ? "A" : r > RULES.gradeB ? "B" : "C";
    if (g === "C" && r != null && r <= RULES.gradeB) why.push("lowRank");
    x.gradeWhy = why; x.missingFin = x.fin == null;
    return g;
  }
  const WHY_AR = { noFin: "بيانات مالية ناقصة", notUniverse: "برة قايمة الفحص (سعر أقل من 2$ أو تداول أقل من 5 مليون$ أو شموع أقل من 200)", spike: "طلع جامد، ما تشتريش", dilution: "طرح أسهم أو زيادة أسهم", negNews: "خبر سلبي", broken: "كسر الدعم", notNear: "بعيد عن الدعم", lowRank: "التقدير الجديد مش في أعلى 20%" };
  const WHY_EN = { noFin: "Missing financial data", notUniverse: "Outside the scan universe (price < $2, dollar volume < $5M or < 200 bars)", spike: "Spiked, don't buy", dilution: "Offering or share dilution", negNews: "Negative news", broken: "Support broken", notNear: "Far from support", lowRank: "New score not in the top 20%" };

  /* ---------- plan: stop 2 ATR, target 4 ATR (1:2), 20 sessions, size on 2 ATR risk ---------- */
  /* الخطة بقت من السيرفر بس: الستوب 2 ATR بأرضية 2%، والهدف أول مقاومة تحقق 1:2.
     الدالة دي ما بتخترعش هدف 4 ATR؛ لو محدش باعت هدف، مفيش خطة. */
  function plan(entry, atr, opt = {}) {
    entry = num(entry); atr = num(atr);
    if (entry == null || atr == null || atr <= 0) return null;
    const stop = Math.min(entry - RULES.stopATR * atr, entry * (1 - RULES.stopFloorPct));
    const target = num(opt.target);
    if (!(stop > 0) || !(target > entry)) return null;
    const p = { entry, stop, target, rr: (target - entry) / (entry - stop), maxDays: RULES.maxDays, riskPerShare: entry - stop };
    const cap = num(opt.capital), rk = num(opt.riskPct);
    if (cap && cap > 0 && rk) {
      const riskAmt = cap * Math.max(.1, Math.min(10, rk)) / 100;
      let sh = Math.floor(riskAmt / p.riskPerShare); const mx = Math.floor(cap / entry); if (sh > mx) sh = mx;
      p.size = { shares: sh, value: sh * entry, risk: sh * p.riskPerShare, riskAmt };
    }
    return p;
  }

  /* ---------- picks ---------- */
  // the stocks that get the detailed analysis: A first, then B, then highest newScore. Spikes never (they go to the "don't buy" list).
  function pickTop(stocks, k = 12) {
    const G = { A: 2, B: 1 };
    return stocks.filter(s => s.x && s.x.univ !== false && s.x.newScore != null && !s.x.spike)
      .sort((a, b) => (G[b.x.grade] || 0) - (G[a.x.grade] || 0) || (b.x.newRank - a.x.newRank) || (b.x.newScoreRaw - a.x.newScoreRaw))
      .slice(0, k);
  }
  const spikeList = stocks => stocks.filter(s => s.x && s.x.spike).sort((a, b) => (b.x.ret1 ?? 0) - (a.x.ret1 ?? 0));

  /* ---------- paper trades (auto for A/B), exits exactly like _sim() in the backtest ----------
     Created at the signal. Entry = OPEN of the next session; stop = entry - 2 x ATR, target = entry + 4 x ATR (ATR of the signal day). */
  /* تكلفة IBKR Tiered + السبريد — نفس الموديل اللي في باقي النظام */
  function tradeCost(entry, exit, sh) {
    if (!(sh > 0) || !(entry > 0) || !(exit > 0)) return 0;
    const commission = 2 * Math.max(0.35, 0.0035 * sh);
    const spreadPct = entry < 5 ? 0.30 : 0.15;
    return commission + (entry + exit) * sh * spreadPct / 100;
  }
  /* الصفقة الورقية بتاخد خطة السيرفر المنشورة (ستوب 2 ATR بأرضية 2%، وهدف أول مقاومة تحقق 1:2).
     مفيش خطة منشورة → مفيش صفقة. الصفحة ما بتحسبش خطة من عندها. */
  function paperFromSignal(s, signalDate, extra = {}) {
    const x = s.x || {}, pl = extra.plan || null;
    const stop = num(pl && pl.stop), target = num(pl && pl.target);
    if (stop == null || target == null || !isFinite(stop) || !isFinite(target) || !(target > stop)) return null;
    const px = num(x.price) ?? num(s.price);
    return Object.assign({ id: "auto_" + (s.t || "") + "_" + signalDate, type: "paper", side: "long", auto: true, t: s.t, m: s.m || "US", name: s.name || "",
      signalDate, opened: signalDate, signalPrice: px, atr: x.atr, maxDays: RULES.maxDays,
      /* الدخول = فتح الجلسة الجاية، والستوب والهدف زي ما السيرفر نشرهم بالظبط */
      entry: px, stop, target, stopDist: px - stop, targetDist: target - px, pending: true,
      reason: x.grade === "A" ? "gradeA" : "gradeB", grade: x.grade, newScore: x.newScore, status: "open", days: 0, last: px, note: "" }, extra);
  }
  /* barsAfter: daily bars AFTER the signal date, oldest first. Returns an updated copy. */
  function paperStep(z, barsAfter) {
    z = Object.assign({}, z);
    const b = parseBars(barsAfter).filter(r => !z.signalDate || !r.d || r.d > z.signalDate);
    if (!b.length) return z;
    if (z.pending || z.entry == null) {
      const o = b[0].o; if (o == null || o <= 0) return z;
      /* نفس مسافة الستوب والهدف اللي السيرفر نشرهم، متحركة على سعر الفتح الفعلي — مش محسوبة من الـATR */
      z.entry = o;
      if (num(z.stopDist) > 0 && num(z.targetDist) > 0) { z.stop = o - num(z.stopDist); z.target = o + num(z.targetDist); }
      z.opened = b[0].d || z.opened; z.status = "open"; z.pending = false;
      if (!(z.stop < z.entry && z.target > z.entry)) { z.status = "skipped"; return z; }
    }
    const s = z.stop, g = z.target;
    for (let d = 1; d <= Math.min(b.length, RULES.maxDays); d++) {
      const { o, h, l, c } = b[d - 1]; let px = null, why = null;
      if (d > 1 && o != null && o <= s) { px = o; why = "stop"; }
      else if (l <= s) { px = s; why = "stop"; }
      else if (d > 1 && o != null && o >= g) { px = o; why = "target"; }
      else if (h >= g) { px = g; why = "target"; }
      else if (d === RULES.maxDays) { px = c; why = "time"; }
      z.days = d; z.last = c;
      if (px != null) {
        const sh = num(z.shares);
        const retNet = sh > 0 ? ((px - z.entry) * sh - tradeCost(z.entry, px, sh)) / (z.entry * sh) : (px / z.entry - 1 - 0.0035);
        Object.assign(z, { status: "closed", exit: px, closed: b[d - 1].d || null, closeWhy: why, retNet }); break;
      }
    }
    return z;
  }

  /* ---------- SEC companyfacts -> point-in-time fundamentals (port of build_fundamentals; works for 10-K, 20-F and 40-F) ----------
     cf: the JSON from https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json
     asOf: "YYYY-MM-DD" (default today). Fundamentals are usable from the day after filing and for 200 days (like the backtest ffill tolerance).
     IFRS filers (most 20-F): ifrs-full concepts are mapped to the US-GAAP names. If the money unit is not USD, ratios still work but
     Altman Z (needs market cap in USD) is left null, so the stock is scored on the other parts ("when data valid"). */
  const CONCEPTS = new Set(["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax",
    "NetIncomeLoss", "OperatingIncomeLoss", "NetCashProvidedByUsedInOperatingActivities", "PaymentsToAcquirePropertyPlantAndEquipment",
    "Assets", "AssetsCurrent", "Liabilities", "LiabilitiesCurrent", "StockholdersEquity", "LongTermDebt", "LongTermDebtNoncurrent",
    "RetainedEarningsAccumulatedDeficit", "GrossProfit", "WeightedAverageNumberOfDilutedSharesOutstanding", "CommonStockSharesOutstanding",
    "EntityCommonStockSharesOutstanding", "EarningsPerShareDiluted", "InterestExpense"]);
  const IFRS = { Revenue: "Revenues", RevenueFromContractsWithCustomers: "RevenueFromContractWithCustomerExcludingAssessedTax", ProfitLoss: "NetIncomeLoss",
    ProfitLossFromOperatingActivities: "OperatingIncomeLoss", CashFlowsFromUsedInOperatingActivities: "NetCashProvidedByUsedInOperatingActivities",
    PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities: "PaymentsToAcquirePropertyPlantAndEquipment", Assets: "Assets", CurrentAssets: "AssetsCurrent",
    Liabilities: "Liabilities", CurrentLiabilities: "LiabilitiesCurrent", Equity: "StockholdersEquity", NoncurrentPortionOfNoncurrentBorrowings: "LongTermDebtNoncurrent",
    LongtermBorrowings: "LongTermDebt", RetainedEarnings: "RetainedEarningsAccumulatedDeficit", GrossProfit: "GrossProfit",
    AdjustedWeightedAverageShares: "WeightedAverageNumberOfDilutedSharesOutstanding", NumberOfSharesOutstanding: "CommonStockSharesOutstanding" };
  const REV = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax"];
  const dt = s => Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10)) / 864e5;   // days
  const pyRound = x => { const f = Math.floor(x), d = x - f; return d > .5 ? f + 1 : d < .5 ? f : (f % 2 === 0 ? f : f + 1); };
  function secRows(cf) {   // -> [k, start, end, val, form, filed, unit] like fetch() in the backtest
    const out = [];
    for (const [ns, obj] of Object.entries((cf && cf.facts) || {})) for (const [k0, v] of Object.entries(obj || {})) {
      const k = ns === "ifrs-full" ? IFRS[k0] : k0;
      if (!k || !CONCEPTS.has(k)) continue;
      for (const [u, rows] of Object.entries(v.units || {})) for (const r of rows) out.push([k, r.start || null, r.end, r.val, r.form || null, r.filed || null, u]);
    }
    return out;
  }
  function fundamentalsAt(rows, Dd) {   // one backtest row for filing date D (days number), or null
    const first = new Map();
    for (const [k, st, en, v, form, filed, u] of rows) {
      if (!filed || form == null || !(form.startsWith("10-") || form.startsWith("20-") || form.startsWith("40-"))) continue;
      const key = k + "|" + st + "|" + en;
      if (!first.has(key) || filed < first.get(key)[1]) first.set(key, [v, filed, k, st, en, u]);
    }
    const facts = {}, unitOf = {};
    for (const [v, filed, k, st, en, u] of first.values()) {
      const dur = st ? dt(en) - dt(st) : null;
      (facts[k] = facts[k] || []).push([dt(en), dur, v, dt(filed)]);
      if (k === "Assets") unitOf.money = u;
    }
    const D = Dd;
    const ann = (k, n = 2) => {
      const L = (facts[k] || []).filter(f => f[3] <= D && f[1] && 340 <= f[1] && f[1] <= 380).sort((a, b) => b[0] - a[0]);
      const res = [];
      for (const f of L) { if (!res.length || res[res.length - 1][0] - f[0] > 300) res.push(f); if (res.length === n) break; }
      return res;
    };
    const annv = (k, i) => { const r = ann(k); return r.length > i ? r[i][2] : null; };
    const inst = (k, at) => {
      let L = (facts[k] || []).filter(f => f[3] <= D && f[1] == null);
      if (at != null) L = L.filter(f => Math.abs(f[0] - at) <= 20);
      if (!L.length) return null;
      let m = L[0]; for (const f of L) if (f[0] > m[0]) m = f; return m[2];
    };
    let rk = REV[0], best = -1e9;
    for (const k of REV) { const a = ann(k, 1), e = a.length ? a[0][0] : dt("1900-01-01"); if (e > best) { best = e; rk = k; } }
    const ra = ann(rk), ni1 = ann("NetIncomeLoss", 1);
    if (!ra.length && !ni1.length) return null;
    const fy0 = ra.length ? ra[0][0] : ni1[0][0];
    if (D - fy0 > 550) return null;
    const R0 = ra.length ? ra[0][2] : null, R1 = ra.length > 1 ? ra[1][2] : null;
    const q = (facts[rk] || []).filter(f => f[3] <= D && f[1] && 80 <= f[1] && f[1] <= 100).sort((a, b) => b[0] - a[0]);
    let qg = null;
    if (q.length) { const prev = q.filter(f => 350 <= q[0][0] - f[0] && q[0][0] - f[0] <= 380); if (prev.length && prev[0][2]) qg = q[0][2] / prev[0][2] - 1; }
    const NI0 = annv("NetIncomeLoss", 0), NI1 = annv("NetIncomeLoss", 1), OCF0 = annv("NetCashProvidedByUsedInOperatingActivities", 0);
    const CAP0 = annv("PaymentsToAcquirePropertyPlantAndEquipment", 0), OI0 = annv("OperatingIncomeLoss", 0), GP0 = annv("GrossProfit", 0), GP1 = annv("GrossProfit", 1);
    const fy1 = ra.length > 1 ? ra[1][0] : null;
    const TA = inst("Assets"), AC = inst("AssetsCurrent"), LC = inst("LiabilitiesCurrent"), EQ = inst("StockholdersEquity");
    let TL = inst("Liabilities");
    const LTD = inst("LongTermDebtNoncurrent") || inst("LongTermDebt") || 0, RE = inst("RetainedEarningsAccumulatedDeficit");
    if (TL == null && TA != null && EQ != null) TL = TA - EQ;
    const TA0 = inst("Assets", fy0), TA1 = fy1 != null ? inst("Assets", fy1) : null;
    const AC0 = inst("AssetsCurrent", fy0), LC0 = inst("LiabilitiesCurrent", fy0);
    const AC1 = fy1 != null ? inst("AssetsCurrent", fy1) : null, LC1 = fy1 != null ? inst("LiabilitiesCurrent", fy1) : null;
    const LD0 = inst("LongTermDebtNoncurrent", fy0) || inst("LongTermDebt", fy0) || 0;
    const LD1 = fy1 != null ? (inst("LongTermDebtNoncurrent", fy1) || inst("LongTermDebt", fy1) || 0) : null;
    const sh = ["EntityCommonStockSharesOutstanding", "CommonStockSharesOutstanding"].flatMap(k => (facts[k] || []).filter(f => f[3] <= D && f[1] == null && f[2])).sort((a, b) => b[0] - a[0]);
    const SH = sh.length ? sh[0][2] : null;
    let SHy = null; if (sh.length) { const p = sh.filter(f => 300 <= sh[0][0] - f[0] && sh[0][0] - f[0] <= 430); SHy = p.length ? p[0][2] : null; }
    const W0 = annv("WeightedAverageNumberOfDilutedSharesOutstanding", 0), W1 = annv("WeightedAverageNumberOfDilutedSharesOutstanding", 1);
    const ch = [], t = c => ch.push(c);
    if (NI0 != null && TA0) t(NI0 / TA0 > 0);
    if (OCF0 != null) t(OCF0 > 0);
    if (NI0 != null && NI1 != null && TA0 && TA1) t(NI0 / TA0 > NI1 / TA1);
    if (OCF0 != null && NI0 != null) t(OCF0 > NI0);
    if (TA0 && TA1 && LD1 != null) t(LD0 / TA0 <= LD1 / TA1);
    if (AC0 && LC0 && AC1 && LC1) t(AC0 / LC0 > AC1 / LC1);
    if (W0 && W1) t(W0 <= W1 * 1.005);
    if (GP0 != null && GP1 != null && R0 && R1) t(GP0 / R0 > GP1 / R1);
    if (R0 && R1 && TA0 && TA1) t(R0 / TA0 > R1 / TA1);
    const F = ch.length >= 7 ? pyRound(ch.filter(Boolean).length * 9 / ch.length) : null;
    return { pm: NI0 != null && R0 ? NI0 / R0 : null, rg: qg != null ? qg : (R0 && R1 ? R0 / R1 - 1 : null),
      eg: NI0 != null && NI1 ? (NI0 - NI1) / Math.abs(NI1) : null, de: EQ && EQ > 0 ? LTD / EQ : (EQ != null ? 9.0 : null),
      cr: AC && LC ? AC / LC : null, fcf: OCF0 != null ? OCF0 - (CAP0 || 0) : null, ocf: OCF0, F,
      zb: TA ? ((AC != null && LC != null ? 1.2 * (AC - LC) / TA : 0) + (RE != null ? 1.4 * RE / TA : 0) + (OI0 != null ? 3.3 * OI0 / TA : 0) + (R0 ? R0 / TA : 0)) : null,
      TL, sh: SH, shg: SH && SHy ? SH / SHy - 1 : null, rev: R0, money: unitOf.money || null };
  }
  /* latest usable row as of asOf, with Z and dilution. price: today's close (USD) for Altman Z market cap. */
  function secFundamentals(cf, price, asOf) {
    const rows = secRows(cf); if (!rows.length) return null;
    const today = dt(asOf || new Date().toISOString().slice(0, 10));
    const dates = [...new Set(rows.filter(r => r[5] && r[4] && /^(10-|20-|40-)/.test(r[4])).map(r => dt(r[5])))].filter(d => d >= dt("2017-06-01") && d + 1 <= today).sort((a, b) => b - a);
    const foreign = new Set(rows.filter(r => r[5] && /^(20-|40-)/.test(r[4] || "")).map(r => dt(r[5])));
    for (const D of dates) {
      // backtest: usable for 200 days after filing. Foreign filers (20-F / 40-F) file once a year, so they get 400 days instead of dropping out half the year.
      if (today - (D + 1) > (foreign.has(D) ? 400 : 200)) return null;
      const r = fundamentalsAt(rows, D);
      if (!r) continue;
      const P = num(price), usd = !r.money || r.money === "USD";
      r.Z = r.zb != null && usd && P && r.sh && r.TL ? r.zb + 0.6 * (P * r.sh) / r.TL : null;
      r.dil = r.shg == null ? null : r.shg > .10;
      r.filed = new Date((D) * 864e5).toISOString().slice(0, 10);
      return r;
    }
    return null;
  }

  return { RULES, WHY_AR, WHY_EN, num, roundHalfEven, pctRanks, parseBars, atrSeries, supportAtLast, technicals, finScore, finFromBessHawk,
    inUniverse, scoreUniverse, rankList, gradeBuy, plan, pickTop, spikeList, paperFromSignal, paperStep, tradeCost, secRows, fundamentalsAt, secFundamentals };
});
