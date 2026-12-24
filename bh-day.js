/* BessHawk ADVANCED = day trading (enter and exit the same session). One file for the server (Node / Worker) and the page.
   Two tabs:
     LONG  "flying stocks": a finder, not a proven signal. $1-20 stocks up 10%+ on the day with a sudden volume burst
           (a 5-minute bar with 5x+ its usual 5-minute volume) that are still near the high of the day.
           The user picks the entry from the chart. Stop -5% ($25 on $500), target +20% ($100) = 1:4.
           Backtest (5,450 stocks, 5-min bars, Sep-Dec 2026): buying every such stock automatically lost $5-12 a trade
           after costs (target hit in 3-8% of trades, stop in 30-75%). So the tab only finds and draws; the journal
           measures whether the user's own picks beat that.
     SHORT "gap fade": stock opened 10%+ above yesterday's close, no fresh earnings, $3+ (no upper cap: with a $20 cap the rule lost money in 2023-26), $2M+ traded a day.
           Short at the open, stop = entry + 1 x ATR(14), target = entry - 4 x ATR(14), else cover before the close.
           Backtest 2019-2026 (daily bars, worst case when stop and target touch the same day, 2 a day, $25 max risk):
           +$2.9 a trade 2019-22, +$0.4 a trade 2023-26 (about break-even), 6 of 8 years positive, max drawdown -$1,320.
           Needs a margin account ($2,000+) and shares to borrow. Paper-trade it first.
   Day limits: $500 a trade and at most $25 at risk (fewer shares when the stop is far), 2 trades a day, the day locks after a $50 net loss (max profit is then about $200).
   Use:  Node/Worker: const D = require("./bh-day.js")  |  page: <script> before the app, then window.BHDay
   «أداة فحص وتصفية فقط، وليست توصية بالشراء أو البيع» */
(function (root, factory) {
  const D = factory();
  if (typeof module === "object" && module.exports) module.exports = D;
  else root.BHDay = D;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";
  const num = v => { const x = typeof v === "string" ? parseFloat(v.replace(/[,$%]/g, "")) : v; return typeof x === "number" && isFinite(x) ? x : null; };
  const r2 = v => Math.round(v * 100) / 100;

  const RULES = {
    size: 500, maxLoss: 25, maxTrades: 2, dayLossLock: 50, dayProfitCap: 200,
    long: { minPrice: 1, maxPrice: 20, minChg: 0.10, minRvol: 5, rvolBars: 3, nearHod: 0.03, minDollarVol: 1e6, stopPct: 0.05, targetPct: 0.20 },
    short: { minPrice: 3, maxPrice: Infinity, minGap: 0.10, minDollarVol: 2e6, stopATR: 1, targetATR: 4, fallbackStopPct: 0.05 }
  };

  /* ---------- IBKR Tiered (US stocks) ---------- */
  // commission per order: $0.0035/share, min $0.35, max 1% of the order value. On every sale (long exit or short entry)
  // add the SEC fee ($27.80 per $1M sold) and FINRA TAF ($0.000166/share, max $8.30).
  function fee(sh, px, sell) {
    if (!(sh > 0) || !(px > 0)) return 0;
    let c = Math.min(Math.max(0.35, 0.0035 * sh), 0.01 * sh * px);
    if (sell) c += 0.0000278 * sh * px + Math.min(0.000166 * sh, 8.3);
    return c;
  }
  const shares = (entry, size) => (entry > 0 ? Math.floor((size || RULES.size) / entry) : 0);

  /* ---------- the trade card ----------
     side "long": stop = entry x 0.95, target = entry x 1.20 (or the stop/target you type)
     side "short": stop = entry + ATR, target = entry - 4 x ATR (5% / 20% when ATR is unknown)
     borrow: the short borrow cost in $ for this trade (the field on the Short tab); 0 for longs */
  function plan(o) {
    o = o || {};
    const side = o.side === "short" ? "short" : "long", entry = num(o.entry), atr = num(o.atr), borrow = Math.max(0, num(o.borrow) || 0);
    if (!(entry > 0)) return null;
    let sh = num(o.shares) || shares(entry, o.size);
    let stop = num(o.stop), target = num(o.target);
    if (side === "long") {
      if (stop == null) stop = entry * (1 - RULES.long.stopPct);
      if (target == null) target = entry * (1 + RULES.long.targetPct);
      if (!(stop < entry && target > entry)) return null;
    } else {
      const useAtr = atr > 0 && atr < entry * 0.5;
      if (stop == null) stop = useAtr ? entry + RULES.short.stopATR * atr : entry * (1 + RULES.short.fallbackStopPct);
      if (target == null) target = useAtr ? entry - RULES.short.targetATR * atr : entry * (1 - 4 * RULES.short.fallbackStopPct);
      if (target <= 0) target = entry * 0.01;
      if (!(stop > entry && target < entry)) return null;
    }
    // never risk more than $25 before costs: fewer shares when the stop is far (volatile gap stocks)
    if (!num(o.shares)) { const R = Math.abs(entry - stop), ml = num(o.maxLoss) ?? RULES.maxLoss; if (R > 0 && sh * R > ml) sh = Math.floor(ml / R); }
    if (sh < 1) return null;
    const feeIn = fee(sh, entry, side === "short");
    const feeStop = fee(sh, stop, side === "long"), feeTarget = fee(sh, target, side === "long");
    const risk = sh * Math.abs(entry - stop), reward = sh * Math.abs(target - entry);
    const loss = risk + feeIn + feeStop + borrow, profit = reward - feeIn - feeTarget - borrow;
    const rp = v => (v >= 1 ? r2(v) : Math.round(v * 10000) / 10000);
    return { side, entry: rp(entry), shares: sh, value: r2(sh * entry), stop: rp(stop), target: rp(target), stopPct: r2(Math.abs(stop / entry - 1) * 100), targetPct: r2(Math.abs(target / entry - 1) * 100),
      feeIn: r2(feeIn), feeStop: r2(feeStop), feeTarget: r2(feeTarget), borrow: r2(borrow), loss: r2(loss), profit: r2(profit), rr: loss > 0 ? r2(profit / loss) : null };
  }
  /* net $ result of a closed (or marked) trade after both commissions and the borrow cost */
  function net(z, exit) {
    const e = num(z && z.entry), x = num(exit ?? (z && (z.exit ?? z.last))), sh = num(z && z.shares);
    if (!(e > 0) || !(x > 0) || !(sh > 0)) return null;
    const gross = z.side === "short" ? sh * (e - x) : sh * (x - e);
    return r2(gross - fee(sh, e, z.side === "short") - fee(sh, x, z.side !== "short") - Math.max(0, num(z.borrow) || 0));
  }

  /* ---------- bars ---------- */
  /* 5-min bars: [[time, o, h, l, c, v], ...] or [{t,o,h,l,c,v}], time = unix seconds, ms or ISO; oldest first. Regular session only. */
  function parseBars(raw) {
    if (!Array.isArray(raw)) return [];
    const tm = v => { if (typeof v === "number") return v < 1e11 ? v * 1000 : v; const d = Date.parse(v); return isFinite(d) ? d : null; };
    let b = raw.map(r => Array.isArray(r) ? { t: tm(r[0]), o: num(r[1]), h: num(r[2]), l: num(r[3]), c: num(r[4]), v: num(r[5]) }
      : r && typeof r === "object" ? { t: tm(r.t ?? r.time ?? r.d), o: num(r.o ?? r.open), h: num(r.h ?? r.high), l: num(r.l ?? r.low), c: num(r.c ?? r.close), v: num(r.v ?? r.volume) } : null)
      .filter(r => r && r.t != null && r.h != null && r.l != null && r.c != null && r.h >= r.l && r.c > 0);
    b.sort((a, c) => a.t - c.t);
    b = b.filter((r, i) => i === 0 || r.t !== b[i - 1].t);
    b.forEach((r, i) => { if (r.o == null) r.o = i ? b[i - 1].c : r.c; if (r.v == null) r.v = 0; });
    return b;
  }
  function vwap(b) {
    let pv = 0, vv = 0;
    return b.map(r => { const tp = (r.h + r.l + r.c) / 3; pv += tp * (r.v || 0); vv += r.v || 0; return vv > 0 ? pv / vv : tp; });
  }

  /* ---------- LONG: is this a "flying" stock right now? ---------- */
  /* stock: { t, prevClose, bars (today's 5-min bars), avgVol5m (average 5-min volume over the last 10 sessions), dv20 } */
  function momCheck(stock) {
    const R = RULES.long, b = parseBars(stock && stock.bars), pc = num(stock && stock.prevClose), avg = num(stock && stock.avgVol5m), dv = num(stock && stock.dv20);
    const why = [];
    if (b.length < 2 || !(pc > 0)) return { ok: false, why: ["noBars"] };
    const last = b[b.length - 1], price = last.c, chg = price / pc - 1;
    const hod = Math.max(...b.map(r => r.h)), lod = Math.min(...b.map(r => r.l));
    let rvol = null, burstAt = null;
    if (avg > 0) for (let i = Math.max(0, b.length - R.rvolBars); i < b.length; i++) { const x = b[i].v / avg; if (rvol == null || x > rvol) { rvol = x; burstAt = b[i].t; } }
    const dayVol = b.reduce((a, r) => a + (r.v || 0), 0);
    if (price < R.minPrice) why.push("under1");
    if (price > R.maxPrice) why.push("over20");
    if (chg < R.minChg) why.push("chgSmall");
    if (rvol == null) why.push("noAvgVol"); else if (rvol < R.minRvol) why.push("noBurst");
    if (price < hod * (1 - R.nearHod)) why.push("offHigh");
    if (dv != null && dv < R.minDollarVol && dayVol * price < R.minDollarVol) why.push("thin");
    return { ok: why.length === 0, why, price: r2(price), chg: r2(chg * 100), rvol: rvol == null ? null : r2(rvol), burstAt, hod: r2(hod), lod: r2(lod), fromHod: r2((price / hod - 1) * 100), dayVol };
  }
  const momRank = rows => rows.slice().sort((a, b) => (b.ok - a.ok) || ((b.rvol || 0) - (a.rvol || 0)) || ((b.chg || 0) - (a.chg || 0)));

  /* ---------- supports / resistances for the intraday chart ----------
     pivots: a bar whose high (low) is the highest (lowest) of the 2 bars on each side; levels closer than `tol` merge.
     Plus today's high (HOD) and low, yesterday's close / high / low and the pre-market high when known. */
  function levels(rawBars, ctx) {
    ctx = ctx || {};
    const b = parseBars(rawBars);
    if (!b.length) return { res: [], sup: [], vwap: [] };
    const price = b[b.length - 1].c;
    const avgRange = b.reduce((a, r) => a + (r.h - r.l), 0) / b.length;
    const tol = Math.max(price * 0.004, avgRange * 0.35);
    const raw = [];
    for (let i = 2; i < b.length - 2; i++) {
      const hs = [b[i - 2].h, b[i - 1].h, b[i + 1].h, b[i + 2].h], ls = [b[i - 2].l, b[i - 1].l, b[i + 1].l, b[i + 2].l];
      if (b[i].h >= Math.max(...hs)) raw.push({ p: b[i].h, k: "pivotHigh", t: b[i].t });
      if (b[i].l <= Math.min(...ls)) raw.push({ p: b[i].l, k: "pivotLow", t: b[i].t });
    }
    const hod = Math.max(...b.map(r => r.h)), lod = Math.min(...b.map(r => r.l));
    raw.push({ p: hod, k: "hod", w: 3 }, { p: lod, k: "lod", w: 2 });
    [["prevClose", ctx.prevClose], ["prevHigh", ctx.prevHigh], ["prevLow", ctx.prevLow], ["pmHigh", ctx.pmHigh]].forEach(([k, v]) => { v = num(v); if (v > 0) raw.push({ p: v, k, w: 2 }); });
    raw.sort((a, c) => a.p - c.p);
    const cl = [];
    for (const x of raw) {
      const g = cl[cl.length - 1];
      if (g && x.p - g.hi <= tol) { g.items.push(x); g.hi = x.p; } else cl.push({ lo: x.p, hi: x.p, items: [x] });
    }
    const out = cl.map(g => {
      const w = g.items.reduce((a, x) => a + (x.w || 1), 0);
      const key = g.items.find(x => x.k === "hod") || g.items.find(x => x.k === "pmHigh") || g.items.find(x => x.k === "prevClose") || g.items.find(x => x.k === "prevHigh") || g.items.find(x => x.k === "prevLow") || g.items.find(x => x.k === "lod");
      const p = key ? key.p : g.items.reduce((a, x) => a + x.p, 0) / g.items.length;
      return { p: r2(p), touches: g.items.filter(x => x.k === "pivotHigh" || x.k === "pivotLow").length, kinds: [...new Set(g.items.map(x => x.k))], w };
    }).filter(x => x.w >= 2 || x.kinds.includes("hod") || x.kinds.includes("lod"));
    const res = out.filter(x => x.p > price * 1.001).sort((a, c) => a.p - c.p).slice(0, 3);
    const sup = out.filter(x => x.p < price * 0.999).sort((a, c) => c.p - a.p).slice(0, 3);
    return { res, sup, vwap: vwap(b).map(r2), tol: r2(tol) };
  }

  /* ---------- chart patterns (drawing aids; NOT tested as signals) ---------- */
  function patterns(rawBars) {
    const b = parseBars(rawBars), out = [];
    if (b.length < 6) return out;
    const n = b.length, last = b[n - 1], vw = vwap(b);
    const avgRange = b.reduce((a, r) => a + (r.h - r.l), 0) / n;
    // swing points (1 bar each side)
    const sh = [], sl = [];
    for (let i = 1; i < n - 1; i++) { if (b[i].h >= b[i - 1].h && b[i].h >= b[i + 1].h) sh.push(i); if (b[i].l <= b[i - 1].l && b[i].l <= b[i + 1].l) sl.push(i); }
    // 1) bull flag: a pole (3%+ and 2x the average bar range within 2-6 bars), then 2-6 bars that pull back at most half the pole on lighter volume
    for (let end = n - 2; end >= Math.max(2, n - 9); end--) {
      let best = null;
      for (let st = Math.max(0, end - 6); st <= end - 1; st++) { const rise = b[end].h - b[st].l; if (!best || rise > best.rise) best = { st, rise }; }
      if (!best) continue;
      const poleLo = b[best.st].l, poleHi = Math.max(...b.slice(best.st, end + 1).map(r => r.h));
      const rise = poleHi - poleLo; if (rise < poleLo * 0.03 || rise < 2 * avgRange) continue;
      const flag = b.slice(end + 1), fl = flag.length; if (fl < 2 || fl > 6) continue;
      const flagLo = Math.min(...flag.map(r => r.l)), flagHi = Math.max(...flag.map(r => r.h));
      const poleVol = b.slice(best.st, end + 1).reduce((a, r) => a + r.v, 0) / (end - best.st + 1), flagVol = flag.reduce((a, r) => a + r.v, 0) / fl;
      if (flagLo >= poleHi - rise * 0.5 && flagHi <= poleHi * 1.002 && flagVol < poleVol) {
        out.push({ k: "bullFlag", side: "bull", from: b[best.st].t, to: last.t, trigger: r2(flagHi), stopHint: r2(flagLo), poleTop: r2(poleHi) });
        break;
      }
    }
    // 2) flat top: 2+ swing highs within tol in the last 15 bars, price under them
    const tol = Math.max(last.c * 0.005, avgRange * 0.3);
    const recentH = sh.filter(i => i >= n - 15);
    for (let a = 0; a < recentH.length; a++) {
      const grp = recentH.filter(i => Math.abs(b[i].h - b[recentH[a]].h) <= tol);
      if (grp.length >= 2 && last.c < Math.max(...grp.map(i => b[i].h)) && last.c > Math.max(...grp.map(i => b[i].h)) - 3 * tol) {
        out.push({ k: "flatTop", side: "bull", from: b[grp[0]].t, to: last.t, trigger: r2(Math.max(...grp.map(i => b[i].h))) }); break;
      }
    }
    // 3) double top: two swing highs within 1%, 3+ bars apart, a dip of 2%+ between; bearish once price closes under the dip
    for (let x = sh.length - 1; x > 0; x--) {
      const j = sh[x], i = sh.slice(0, x).reverse().find(k => j - k >= 3 && Math.abs(b[k].h / b[j].h - 1) <= 0.01);
      if (i == null) continue;
      const dip = Math.min(...b.slice(i, j + 1).map(r => r.l)), top = Math.max(b[i].h, b[j].h);
      if (dip <= top * 0.98 && j >= n - 20) { out.push({ k: "doubleTop", side: "bear", from: b[i].t, to: b[j].t, neckline: r2(dip), confirmed: last.c < dip, top: r2(top) }); break; }
    }
    // 4) VWAP: above / lost / reclaimed (last 3 bars)
    const above = last.c > vw[n - 1], was = b[n - 3].c > vw[n - 3];
    out.push({ k: above ? (was ? "aboveVwap" : "vwapReclaim") : (was ? "vwapLost" : "belowVwap"), side: above ? "bull" : "bear", vwap: r2(vw[n - 1]) });
    // 5) higher lows: last 3 swing lows rising
    if (sl.length >= 3) { const [a1, a2, a3] = sl.slice(-3); if (b[a1].l < b[a2].l && b[a2].l < b[a3].l && a3 >= n - 12) out.push({ k: "higherLows", side: "bull", from: b[a1].t, to: b[a3].t, lows: [b[a1].l, b[a2].l, b[a3].l].map(r2) }); }
    // 6) extended: price 15%+ above VWAP (chasing risk)
    if (last.c > vw[n - 1] * 1.15) out.push({ k: "extended", side: "bear", vwap: r2(vw[n - 1]) });
    return out;
  }

  /* ---------- SHORT: gap fade at the open ---------- */
  /* stock: { t, prevClose, open, price, atr14, dv20, earningsFresh (results filed after yesterday's close), shortable, borrowFee } */
  function gapShort(stock) {
    const R = RULES.short, pc = num(stock && stock.prevClose), op = num(stock && stock.open), atr = num(stock && stock.atr14), dv = num(stock && stock.dv20);
    const why = [];
    if (!(pc > 0) || !(op > 0)) return { ok: false, why: ["noBars"] };
    const gap = op / pc - 1;
    if (gap < R.minGap) why.push("gapSmall");
    if (op < R.minPrice) why.push("under3");
    if (op > R.maxPrice) why.push("tooHigh");
    if (dv == null || dv < R.minDollarVol) why.push("thin");
    if (stock.earningsFresh === true) why.push("earnings");
    if (stock.shortable === false) why.push("noBorrow");
    if (!(atr > 0)) why.push("noAtr"); else if (atr >= pc * 0.4) why.push("badAtr");   // ATR 40%+ of the price = broken data (split) or a wild stock; the backtest skipped these too
    const p = plan({ side: "short", entry: op, atr, borrow: stock.borrowFee });
    if (!p && !why.length) why.push("riskTooBig");   // even 1 share risks more than $25
    return { ok: why.length === 0, why, gap: r2(gap * 100), entry: r2(op), atr: atr > 0 ? r2(atr) : null, plan: p };
  }
  // biggest gap first, 2 a day
  const shortRank = rows => rows.filter(r => r.ok).sort((a, b) => b.gap - a.gap);

  /* ---------- the day's limits ----------
     trades: the saved trades; a day trade has kind "day". Counts trades OPENED on `date` (paper and real counted apart).
     Locked when 2 trades were opened, or the closed ones lost $50+ net. */
  function dayState(trades, date, type, kind) {   /* kind: دفتر الجاينرز (day) أو الأكثر نشاطاً (fade)، كل واحد بحده */
    const list = (trades || []).filter(z => z && z.kind === (kind || "day") && z.opened === date && (!type || z.type === type));
    const closed = list.filter(z => z.status === "closed");
    const pnl = r2(closed.reduce((a, z) => a + (net(z) || 0), 0));
    const lockLoss = pnl <= -RULES.dayLossLock, full = list.length >= RULES.maxTrades;
    return { n: list.length, open: list.length - closed.length, pnl, left: Math.max(0, RULES.maxTrades - list.length), locked: lockLoss || full, why: lockLoss ? "loss" : full ? "full" : null, capHit: pnl >= RULES.dayProfitCap };
  }


  /* ---------- multi-timeframe support / resistance rectangles + confluence entry ----------
     A support rectangle is drawn on a pivot low (lowest of k bars on each side): from the wick low up to the body bottom.
     A resistance rectangle is the mirror on a pivot high: from the body top up to the wick high.
     Timeframes: W (weekly, k=1), D (daily, k=2, last 160 sessions), 1h and 30m (built from 5-min bars of the last 11 sessions,
     blocks counted from 9:30 New York), 5m (last 3 sessions). Only bars that closed before now are used.
     Entry: the highest support rectangle under the price (within 15%) where rectangles from 3+ different timeframes overlap.
       buy limit = top of that rectangle, stop = 0.5% under the lowest overlapping rectangle, target = entry + 4 x (entry - stop).
       Skip when the stop is more than 5% away ($25 on $500) or less than 0.3%.
     5-min test (Sep-Dec 2026, flying stocks, IBKR costs): 240 trades, about -$0.3 a trade (chasing the same stocks: -$6 to -$11),
       first half +$0.9, second half -$1.6; 4+ timeframes: +$5.7 a trade but only 22 trades. Better than chasing, not proven.  */
  const NYF = (() => { try { return new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }); } catch (e) { return null; } })();
  function nyParts(ms) {
    if (!NYF) { const d = new Date(ms - 5 * 3600e3); return { day: d.toISOString().slice(0, 10), min: d.getUTCHours() * 60 + d.getUTCMinutes() }; }
    const p = {}; NYF.formatToParts(new Date(ms)).forEach(x => { p[x.type] = x.value; });
    return { day: `${p.year}-${p.month}-${p.day}`, min: (+p.hour % 24) * 60 + +p.minute };
  }
  function pivZones(rows, k) {
    const sup = [], res = [];
    for (let i = k; i < rows.length - k; i++) {
      let lo = true, hi = true;
      for (let j = i - k; j <= i + k; j++) { if (rows[j].l < rows[i].l) lo = false; if (rows[j].h > rows[i].h) hi = false; }
      if (lo) sup.push({ lo: rows[i].l, hi: Math.max(rows[i].l, Math.min(rows[i].o, rows[i].c)), t: rows[i].t ?? rows[i].d });
      if (hi) res.push({ lo: Math.min(rows[i].h, Math.max(rows[i].o, rows[i].c)), hi: rows[i].h, t: rows[i].t ?? rows[i].d });
    }
    return { sup, res };
  }
  /* 5-min bars -> blocks of `k` bars per session, counted from 9:30 New York */
  function blocks(b, k) {
    const out = [], map = new Map();
    for (const r of b) {
      const p = nyParts(r.t), slot = Math.floor((p.min - 570) / 5);
      if (slot < 0 || slot >= 78) continue;
      const key = p.day + "|" + Math.floor(slot / k);
      let g = map.get(key);
      if (!g) { g = { t: r.t, o: r.o, h: r.h, l: r.l, c: r.c, v: r.v || 0 }; map.set(key, g); out.push(g); }
      else { g.h = Math.max(g.h, r.h); g.l = Math.min(g.l, r.l); g.c = r.c; g.v += r.v || 0; }
    }
    return out;
  }
  /* drop the block that hasn't ended by `asOf`; the last block of the day ends at the 16:00 close */
  function closedBlocks(g, k, asOf) {
    return g.filter(x => {
      const slot = Math.floor((nyParts(x.t).min - 570) / 5), end = Math.min((Math.floor(slot / k) + 1) * k, 78);
      return x.t + (end - slot) * 300e3 <= asOf;
    });
  }
  /* Rectangles for DRAWING only (the plan keeps using mtfZones with the live price). Same rule as the TradingView indicator:
     only candles closed by `asOf`, picked with the last closed 5-minute close, and a rectangle stays while the price is inside it.
     price = used only when today has no closed candle yet (pre-market, weekend). */
  function drawZones(input) {
    input = input || {};
    const asOf = num(input.asOf) ?? Date.now();
    const b = parseBars(input.bars5m).filter(r => r.t + 300e3 <= asOf), last = b[b.length - 1];
    const price = last && nyParts(last.t).day === nyParts(asOf).day ? last.c : num(input.price) ?? (last ? last.c : null);
    const near = [];
    if (!(price > 0)) return { price: null, near };
    const Z = mtfZones({ bars5m: b, daily: input.daily, price, asOf }).zones;
    const closest = (list, far) => list.reduce((m, z) => (m && far(m) < far(z) ? m : z), null);   // on a tie the newer one wins
    for (const tf of TF_ORDER) {
      if (!Z[tf]) continue;
      const s = closest(Z[tf].sup.filter(z => z.lo < price && z.lo > price * 0.85), z => Math.max(price - z.hi, 0));
      const r = closest(Z[tf].res.filter(z => z.hi > price && z.hi < price * 1.2), z => Math.max(z.lo - price, 0));
      if (s) near.push({ tf, kind: "sup", lo: +s.lo.toFixed(4), hi: +s.hi.toFixed(4) });
      if (r) near.push({ tf, kind: "res", lo: +r.lo.toFixed(4), hi: +r.hi.toFixed(4) });
    }
    return { price, near };
  }
  function parseDaily(raw) {
    if (!Array.isArray(raw)) return [];
    return raw.map(r => Array.isArray(r) ? { d: String(r[0]).slice(0, 10), o: num(r[1]), h: num(r[2]), l: num(r[3]), c: num(r[4]) } : r && { d: String(r.d ?? r.date).slice(0, 10), o: num(r.o ?? r.open), h: num(r.h ?? r.high), l: num(r.l ?? r.low), c: num(r.c ?? r.close) })
      .filter(r => r && r.d && r.o != null && r.h != null && r.l != null && r.c != null).sort((a, c) => (a.d < c.d ? -1 : a.d > c.d ? 1 : 0));
  }
  function weekly(dly) {
    const out = [], map = new Map();
    for (const r of dly) {
      const x = new Date(r.d + "T00:00:00Z"), fri = new Date(x); fri.setUTCDate(x.getUTCDate() + ((5 - x.getUTCDay() + 7) % 7));
      const key = fri.toISOString().slice(0, 10);
      let g = map.get(key);
      if (!g) { g = { d: key, o: r.o, h: r.h, l: r.l, c: r.c }; map.set(key, g); out.push(g); }
      else { g.h = Math.max(g.h, r.h); g.l = Math.min(g.l, r.l); g.c = r.c; }
    }
    return out;
  }
  /* input: { bars5m: 5-min bars of the last 11 sessions up to now (today last), daily: daily bars before today (oldest first), price }
     output: { zones: {"5m":{sup,res}, "30m", "1h", "D", "W"}, best: {top, bot, tfs:[...]}|null, plan|null, status } */
  const TF_ORDER = ["5m", "30m", "1h", "D", "W"];
  function mtfZones(input) {
    input = input || {};
    const b = parseBars(input.bars5m), dly = parseDaily(input.daily).slice(-160);
    const asOf = num(input.asOf), done = (g, k) => asOf == null ? g : closedBlocks(g, k, asOf);   // asOf (drawings only): blocks still forming are left out
    const price = num(input.price) ?? (b.length ? b[b.length - 1].c : null);
    const Z = {};
    if (b.length) {
      const days = [...new Set(b.map(r => nyParts(r.t).day))];
      const last3 = new Set(days.slice(-3)), last11 = new Set(days.slice(-11));
      Z["5m"] = pivZones(b.filter(r => last3.has(nyParts(r.t).day)), 2);
      const b11 = b.filter(r => last11.has(nyParts(r.t).day));
      const m30 = done(blocks(b11, 6), 6), h1 = done(blocks(b11, 12), 12);
      if (m30.length > 5) Z["30m"] = pivZones(m30, 2);
      if (h1.length > 5) Z["1h"] = pivZones(h1, 2);
    }
    if (dly.length > 20) { Z["D"] = pivZones(dly, 2); Z["W"] = pivZones(weekly(dly), 1); }
    if (!(price > 0)) return { zones: Z, best: null, plan: null, status: "noBars" };
    const cand = [];
    for (const tf of TF_ORDER) for (const z of (Z[tf] ? Z[tf].sup : [])) if (z.hi < price && z.lo > price * 0.85) cand.push({ a: z.lo, b: z.hi, tf });
    let best = null;
    for (const c of cand) {
      const tfs = new Set([c.tf]), los = [c.a];
      for (const c2 of cand) if (c2.a <= c.b && c2.b >= c.a) { if (c2.tf !== c.tf) tfs.add(c2.tf); }
      if (tfs.size < 3) continue;
      for (const c2 of cand) if (tfs.has(c2.tf) && c2.a <= c.b && c2.b >= c.a) los.push(c2.a);
      const top = Math.min(c.b, price * 0.999), bot = Math.min(...los);
      if (!best || top > best.top) best = { top, bot, tfs: TF_ORDER.filter(t => tfs.has(t)) };
    }
    if (!best) return { zones: Z, best: null, plan: null, status: "noZone" };
    const px = v => (v >= 1 ? Math.round(v * 100) / 100 : Math.round(v * 10000) / 10000), dn = v => (v >= 1 ? Math.floor(v * 100) / 100 : Math.floor(v * 10000) / 10000);
    const entry = px(best.top), stop = dn(best.bot * 0.995), risk = (entry - stop) / entry;
    if (risk > RULES.long.stopPct) return { zones: Z, best, plan: null, status: "stopTooWide", riskPct: r2(risk * 100) };
    if (risk < 0.003) return { zones: Z, best, plan: null, status: "zoneTooThin", riskPct: r2(risk * 100) };
    return { zones: Z, best, status: "ok", riskPct: r2(risk * 100), plan: plan({ side: "long", entry, stop, target: px(entry + 4 * (entry - stop)) }) };
  }


  /* ---------- news / offering / bankruptcy ----------
     news: [{title, time, publisher, tone?}] (tone "pos"/"neg"/"neutral" when the data source already judged it)
     filings: [{form, filed:"YYYY-MM-DD", items:"1.03,8.01"}] from SEC for the last 30 days.
     tone by headline words when no tone is given. Offering = 424B*, S-1, S-3, F-1, F-3 (or 8-K item 3.02) in 30 days, or an offering headline.
     Bankruptcy = 8-K item 1.03, or a headline with Chapter 11 / bankruptcy / going concern / delisting notice. */
  const POS = /\b(beats?|tops|record|raises? (guidance|outlook)|upgrade[sd]?|approv(al|ed|es)|fda (clearance|approval)|clears?|wins?|awarded|contract|partnership|agreement with|acquire[sd]? by|to be acquired|buyout|merger|breakthrough|positive|surges?|soars?|jumps?|rall(y|ies)|launch(es|ed)?|expands?|profit(able)?|strong)\b/i;
  const NEG = /\b(miss(es|ed)?|cuts? (guidance|outlook)|downgrade[sd]?|reject(s|ed|ion)?|fail(s|ed|ure)?|halt(s|ed)?|investigation|lawsuit|sue[sd]?|recall|delay(s|ed)?|weak|loss(es)?|plunges?|tumbles?|sinks?|falls?|warning|resign(s|ed|ation)?|default|dilution|complete response letter|crl)\b/i;
  const OFFER_TXT = /\b(offering|private placement|registered direct|shelf registration|at[- ]the[- ]market|atm program|warrants? (exercise|inducement)|prices? .*public offering|priced .*offering)\b/i;
  const BANK_TXT = /\b(chapter 11|chapter 7|bankrupt(cy)?|insolven(t|cy)|going concern|delisting|deficiency notice|nasdaq notice|receivership)\b/i;
  const OFFER_FORMS = /^(424B\d|S-1|S-3|F-1|F-3)(\/A)?$/i;
  function catalyst(stock, asOf) {
    const news = Array.isArray(stock && stock.news) ? stock.news : [], fil = Array.isArray(stock && stock.filings) ? stock.filings : [];
    const ref = asOf ? Date.parse(asOf + "T23:59:59Z") : Date.now(), d30 = ref - 30 * 864e5;
    const recent = fil.filter(x => x && x.filed && Date.parse(x.filed) >= d30);
    let pos = 0, neg = 0; const heads = [];
    for (const it of news.slice(0, 8)) {
      const t = String(it && it.title || ""); if (!t) continue;
      const tone = it.tone === "pos" || it.tone === "neg" || it.tone === "neutral" ? it.tone : POS.test(t) && !NEG.test(t) ? "pos" : NEG.test(t) && !POS.test(t) ? "neg" : "neutral";
      if (tone === "pos") pos++; else if (tone === "neg") neg++;
      heads.push({ title: t.slice(0, 160), tone, time: it.time || null, url: it.url || null, publisher: it.publisher || null });
    }
    const offFil = recent.filter(x => OFFER_FORMS.test(String(x.form || "")) || (/^8-K/i.test(x.form || "") && /3\.02/.test(x.items || "")));
    const offering = offFil.length > 0 || heads.some(h => OFFER_TXT.test(h.title));
    const offeringAt = offFil.map(x => String(x.filed).slice(0, 10)).sort().pop() || null;   /* the latest offering filing; null when only a headline says so */
    const bankrupt = recent.some(x => /^8-K/i.test(x.form || "") && /1\.03/.test(x.items || "")) || heads.some(h => BANK_TXT.test(h.title));
    const tone = !heads.length ? null : pos && !neg ? "pos" : neg && !pos ? "neg" : pos || neg ? "mixed" : "neutral";
    return { hasNews: heads.length > 0, tone, pos, neg, offering, offeringAt, bankrupt, heads: heads.slice(0, 3), filings: recent.slice(0, 5) };
  }
  /* order the flying stocks: shared-support zone first, the closest to the price first; offering / bankruptcy last */
  function zoneRank(rows) {
    const d = r => (r.zone && r.zone.best && r.price > 0 ? (r.price - r.zone.best.top) / r.price : Infinity);
    const bad = r => (r.cat && (r.cat.offering || r.cat.bankrupt) ? 1 : 0);
    return rows.slice().sort((a, b) => (b.ok - a.ok) || (bad(a) - bad(b)) || ((a.zone && a.zone.status === "ok" ? 0 : 1) - (b.zone && b.zone.status === "ok" ? 0 : 1)) || (d(a) - d(b)) || ((b.rvol || 0) - (a.rvol || 0)));
  }


  /* ---------- helpers for the data the Worker sends ---------- */
  /* mean 5-min volume over the 10 sessions before the last one in `bars5m` */
  function avgVol5m(raw) {
    const b = parseBars(raw); if (!b.length) return null;
    const days = [...new Set(b.map(r => nyParts(r.t).day))]; if (days.length < 2) return null;
    const keep = new Set(days.slice(-11, -1)), v = b.filter(r => keep.has(nyParts(r.t).day)).map(r => r.v || 0);
    return v.length ? v.reduce((a, x) => a + x, 0) / v.length : null;
  }
  /* today's 5-min bars only (the last session in the list) */
  function todayBars(raw) { const b = parseBars(raw); if (!b.length) return []; const d = nyParts(b[b.length - 1].t).day; return b.filter(r => nyParts(r.t).day === d); }
  /* ATR(14) (simple mean of the true range) and 20-day mean $ volume from daily bars [[d,o,h,l,c,v]] that END YESTERDAY */
  function atr14(raw) {   // Wilder ATR(14), like the backtest (EWM alpha 1/14); give 60+ bars so it settles
    const b = parseDaily(raw); if (b.length < 15) return null;
    let a = b[1].h - b[1].l;
    for (let i = 1; i < b.length; i++) { const tr = Math.max(b[i].h - b[i].l, Math.abs(b[i].h - b[i - 1].c), Math.abs(b[i].l - b[i - 1].c)); a = i === 1 ? tr : a + (tr - a) / 14; }
    return a;
  }
  function dv20(raw) {
    if (!Array.isArray(raw)) return null; const rows = raw.filter(r => Array.isArray(r) && num(r[4]) > 0 && num(r[5]) != null).slice(-20);
    return rows.length >= 10 ? rows.reduce((a, r) => a + num(r[4]) * num(r[5]), 0) / rows.length : null;
  }
  /* results filed after yesterday's close (8-K item 2.02, 10-Q, 10-K, 20-F, 6-K); filings: [{form, items, accepted ISO}] */
  function earningsFresh(filings, prevSessionDay) {
    if (!Array.isArray(filings) || !prevSessionDay) return null;
    const from = Date.parse(prevSessionDay + "T21:00:00Z");   // 16:00 New York (EST); 15:00 in summer is earlier, so this never misses one
    return filings.some(x => x && Date.parse(x.accepted || x.filed) >= from && ((/^8-K/i.test(x.form || "") && /2\.02/.test(x.items || "")) || /^(10-Q|10-K|20-F)$/i.test(x.form || "")));
  }


  /* ---------- v2 (tested on 5-min bars Oct 2 – Dec 18 2026): what helped ----------
     1) daily uptrend: yesterday's close > 20-day average > 50-day average
     2) stock that OPENED 10%+ up, $1–20, first 5-min bar 5x+ its usual volume: buy-stop 1 cent over the first 5-min high,
        stop under the first 5-min low, target 4x the risk
     3) flying stock: buy-limit at VWAP on the first pullback, stop 3% under, target 4x (12%)
     4) entries only in the first 90 minutes (until 11:00 New York)
     Did NOT help: selling half at +10%, a confirming candle, small float, supports on daily/15m/5m only. */
  RULES.setup = { gapMin: 0.10, minPrice: 1, maxPrice: 20, openRvol: 5, lastSlot: 17, vwapStopPct: 0.03, rMult: 4 };
  const slotOf = t => Math.floor((nyParts(t).min - 570) / 5);   // 0 = the 9:30 bar, 17 = the 10:55 bar (last one in the first 90 minutes)
  const cents = v => Math.round(v * 100) / 100, centsDown = v => Math.floor(v * 100 + 1e-7) / 100;
  function trendUp(rawDaily) {
    const c = parseDaily(rawDaily).map(r => r.c);
    if (c.length < 50) return { ok: false, known: false };
    const mean = a => a.reduce((x, y) => x + y, 0) / a.length, last = c[c.length - 1], s20 = mean(c.slice(-20)), s50 = mean(c.slice(-50));
    return { ok: last > s20 && s20 > s50, known: true, close: r2(last), sma20: r2(s20), sma50: r2(s50) };
  }
  /* first bar (after 9:30) when the stock was "flying": $1–20, up 10%+, volume 5x+, close above the high so far. Returns its time or null */
  function flagBar(o) {
    const R = RULES.long, b = parseBars(o && o.bars), pc = num(o && o.prevClose), avg = num(o && o.avgVol5m);
    if (!(pc > 0) || !(avg > 0)) return null;
    let hod = -Infinity;
    for (let i = 0; i < b.length; i++) {
      const s = slotOf(b[i].t);
      if (i > 0 && s >= 1 && s <= 66 && b[i].c >= R.minPrice && b[i].c <= R.maxPrice && b[i].c / pc - 1 >= R.minChg && b[i].v >= R.minRvol * avg && b[i].c > hod) return b[i].t;
      hod = Math.max(hod, b[i].h);
    }
    return null;
  }
  /* opening-range break on a stock that opened 10%+ up. o: { bars (today), prevClose, avgVol5m } */
  function orbSetup(o) {
    const S = RULES.setup, b = parseBars(o && o.bars), pc = num(o && o.prevClose), avg = num(o && o.avgVol5m);
    if (!b.length || !(pc > 0)) return { gapper: false, why: ["noBars"], status: "none", plan: null };
    const b0 = b[0], why = [];
    if (slotOf(b0.t) !== 0) why.push("noOpenBar");
    const gap = b0.o / pc - 1;
    if (gap < S.gapMin) why.push("gapSmall");
    if (b0.o < S.minPrice) why.push("under1");
    if (b0.o > S.maxPrice) why.push("over20");
    if (!(avg > 0)) why.push("noAvgVol"); else if (b0.v < S.openRvol * avg) why.push("noOpenBurst");
    const orh = b0.h, orl = b0.l, entry = cents(orh + 0.01), stop = centsDown(orl * 0.995);
    let trigAt = null;
    for (let i = 1; i < b.length; i++) { const s = slotOf(b[i].t); if (s > S.lastSlot) break; if (b[i].h > orh) { trigAt = b[i].t; break; } }
    const lastSlot = slotOf(b[b.length - 1].t);
    const status = trigAt ? "triggered" : lastSlot >= S.lastSlot ? "expired" : "waiting";
    const p = why.length ? null : plan({ side: "long", entry, stop, target: entry + S.rMult * (entry - stop) });
    return { gapper: !why.length, why, gap: r2(gap * 100), orh: r2(orh), orl: r2(orl), status, trigAt, plan: p };
  }
  /* VWAP pullback on a flying stock. o: { bars (today), flagAt (ms, from flagBar) } */
  function vwapSetup(o) {
    const S = RULES.setup, b = parseBars(o && o.bars);
    if (b.length < 2) return { status: "none", plan: null };
    const vw = vwap(b), last = b[b.length - 1], v = vw[vw.length - 1], slot = slotOf(last.t);
    const flagAt = num(o && o.flagAt);
    let touchAt = null;
    if (flagAt != null) for (let i = 1; i < b.length; i++) { if (b[i].t <= flagAt) continue; if (slotOf(b[i].t) > S.lastSlot) break; if (b[i].l <= vw[i - 1]) { touchAt = b[i].t; break; } }
    const entry = cents(v), stop = centsDown(entry * (1 - S.vwapStopPct));
    const status = flagAt == null ? "noFlag" : slot > S.lastSlot ? "late" : touchAt ? "touched" : last.c > v ? "above" : "below";
    return { vwap: r2(v), status, touchAt, distPct: r2((last.c / v - 1) * 100), plan: plan({ side: "long", entry, stop, target: entry + S.rMult * (entry - stop) }) };
  }
  /* which plan the card shows: the opening-range break while it is live, else the VWAP pullback */
  function mainSetup(row) {
    if (row && row.orb && row.orb.gapper && row.orb.status !== "expired" && row.orb.plan) return "orb";
    if (row && row.vw && row.vw.plan && ["above", "touched", "below"].includes(row.vw.status)) return "vwap";
    return null;
  }
  /* order: no offering/bankruptcy first, daily uptrend first, a live setup first, then the closest to its entry */
  function setupRank(rows) {
    const bad = r => (r.cat && (r.cat.offering || r.cat.bankrupt) ? 1 : 0);
    const up = r => (r.trend && r.trend.ok ? 0 : 1), live = r => (mainSetup(r) ? 0 : 1);
    const dist = r => { const m = mainSetup(r), p = m === "orb" ? r.orb.plan : m === "vwap" ? r.vw.plan : null; return p && r.price > 0 ? Math.abs(r.price / p.entry - 1) : Infinity; };
    return rows.slice().sort((a, b) => (b.ok - a.ok) || (bad(a) - bad(b)) || (up(a) - up(b)) || (live(a) - live(b)) || (dist(a) - dist(b)) || ((b.rvol || 0) - (a.rvol || 0)));
  }

  /* ---------- pre-market watchlist (prepared before 9:30 New York; the entry stays after the open) ----------
     s: { prevClose, prePrice, preHigh, preLow, preVol, avgVol10d, floatShares, daily, news, filings } */
  function preCheck(s) {
    const S = RULES.setup, pc = num(s && s.prevClose), p = num(s && s.prePrice), why = [];
    if (!(pc > 0) || !(p > 0)) return { ok: false, why: ["noBars"] };
    const gap = p / pc - 1;
    if (gap < S.gapMin) why.push("gapSmall");
    if (p < S.minPrice) why.push("under1");
    if (p > S.maxPrice) why.push("over20");
    const avg = num(s.avgVol10d), pv = num(s.preVol);
    return { ok: !why.length, why, gap: r2(gap * 100), price: p >= 1 ? r2(p) : Math.round(p * 10000) / 10000, preHigh: num(s.preHigh), preLow: num(s.preLow), preVol: pv,
      preVolPct: avg > 0 && pv != null ? r2(pv / avg * 100) : null, float: num(s.floatShares) };
  }
  /* order: offering/bankruptcy last, daily uptrend first, positive news first, then the biggest gap */
  function preRank(rows) {
    const bad = r => (r.cat && (r.cat.offering || r.cat.bankrupt) ? 1 : 0), up = r => (r.trend && r.trend.ok ? 0 : 1);
    const nw = r => (r.cat && r.cat.tone === "pos" ? 0 : r.cat && r.cat.hasNews && r.cat.tone !== "neg" ? 1 : 2);
    return rows.slice().sort((a, b) => (b.ok - a.ok) || (bad(a) - bad(b)) || (up(a) - up(b)) || (nw(a) - nw(b)) || ((b.gap || 0) - (a.gap || 0)));
  }

  /* ---------- أنماط الشموع والرسوم كإشارات مسجّلة (مش حافة متحققة) ----------
     كل نمط بيتسجل باسمه على المرشح وعلى الصفقة عشان يتقاس لوحده بعدين. مش شرط دخول. */
  function rsi(closes, n) {
    n = n || 14;
    const out = new Array(closes.length).fill(null);
    if (closes.length < n + 1) return out;
    let g = 0, l = 0;
    for (let i = 1; i <= n; i++) { const d = closes[i] - closes[i - 1]; if (d > 0) g += d; else l -= d; }
    let ag = g / n, al = l / n;
    out[n] = al === 0 ? 100 : 100 - 100 / (1 + ag / al);
    for (let i = n + 1; i < closes.length; i++) {
      const d = closes[i] - closes[i - 1];
      ag = (ag * (n - 1) + Math.max(d, 0)) / n;
      al = (al * (n - 1) + Math.max(-d, 0)) / n;
      out[i] = al === 0 ? 100 : 100 - 100 / (1 + ag / al);
    }
    return out;
  }

  function patternSignals(rawBars, ctx) {
    ctx = ctx || {};
    const b = parseBars(rawBars), out = [];
    if (b.length < 6) return out;
    const n = b.length, last = b[n - 1], prev = b[n - 2], p2 = b[n - 3];
    const L = levels(b, ctx), sup = (L.sup || []).map(z => z.p), vw = vwap(b), vwl = vw[n - 1];
    const nearLevel = p => sup.some(s => Math.abs(p / s - 1) <= 0.006) || (vwl > 0 && Math.abs(p / vwl - 1) <= 0.006);
    const body = r => Math.abs(r.c - r.o), rng = r => Math.max(r.h - r.l, 1e-9);
    const avgBody = b.slice(-20).reduce((a, r) => a + body(r), 0) / Math.min(20, n);

    /* شموع */
    if (body(last) <= rng(last) * 0.35 && (Math.min(last.o, last.c) - last.l) >= 2 * body(last)
        && (last.h - Math.max(last.o, last.c)) <= Math.max(body(last), rng(last) * 0.02) && nearLevel(last.l))
      out.push({ name: "hammer", kind: "candle", side: "bull", at: last.t, price: r2(last.c) });
    if (prev.c < prev.o && last.c > last.o && last.o <= prev.c && last.c >= prev.o && body(last) > body(prev))
      out.push({ name: "bullEngulfing", kind: "candle", side: "bull", at: last.t, price: r2(last.c) });
    if (p2.c < p2.o && body(p2) > avgBody * 0.8 && body(prev) <= avgBody * 0.45 && last.c > last.o && last.c >= (p2.o + p2.c) / 2)
      out.push({ name: "morningStar", kind: "candle", side: "bull", at: last.t, price: r2(last.c) });
    if (body(last) <= rng(last) * 0.1 && nearLevel(last.l))
      out.push({ name: "dojiAtSupport", kind: "candle", side: "bull", at: last.t, price: r2(last.c) });

    /* رسوم: قيعان ورقاب */
    const sh = [], sl = [];
    for (let i = 1; i < n - 1; i++) {
      if (b[i].h >= b[i - 1].h && b[i].h >= b[i + 1].h) sh.push(i);
      if (b[i].l <= b[i - 1].l && b[i].l <= b[i + 1].l) sl.push(i);
    }
    const recentLows = sl.filter(i => i >= n - 26);
    /* قاع مزدوج: قاعان متقاربان، بينهم قمة، والتأكيد كسر القمة */
    for (let x = recentLows.length - 1; x > 0; x--) {
      const j = recentLows[x], i = recentLows.slice(0, x).reverse().find(k => j - k >= 3 && Math.abs(b[k].l / b[j].l - 1) <= 0.01);
      if (i == null) continue;
      const neck = Math.max(...b.slice(i, j + 1).map(r => r.h)), low = Math.min(b[i].l, b[j].l);
      if (neck < low * 1.02) continue;
      out.push({ name: "doubleBottom", kind: "chart", side: "bull", from: b[i].t, at: last.t,
                 neckline: r2(neck), confirmed: last.c > neck });
      break;
    }
    /* رأس وكتفين مقلوب: كتفان متقاربان ورأس أقل منهم */
    if (recentLows.length >= 3) {
      const [a, h, c] = recentLows.slice(-3);
      const shoulderGap = Math.abs(b[a].l / b[c].l - 1);
      if (b[h].l < Math.min(b[a].l, b[c].l) * 0.985 && shoulderGap <= 0.03) {
        const neck = Math.max(...b.slice(a, c + 1).map(r => r.h));
        out.push({ name: "invHeadShoulders", kind: "chart", side: "bull", from: b[a].t, at: last.t,
                   neckline: r2(neck), confirmed: last.c > neck });
      }
    }
    /* كأس ويد: قاع مدور، حافتان متقاربتان، ومقبض صغير — بيتسجل بس لما الشروط كلها تتحقق */
    if (n >= 22) {
      const win = b.slice(-Math.min(n, 40));
      const k = win.length, rimA = Math.max(...win.slice(0, Math.ceil(k * 0.2)).map(r => r.h));
      const rimB = Math.max(...win.slice(-Math.ceil(k * 0.2)).map(r => r.h));
      const bottom = Math.min(...win.map(r => r.l));
      const depth = Math.min(rimA, rimB) - bottom;
      const handle = win.slice(-5), handleLow = Math.min(...handle.map(r => r.l));
      const pull = (Math.min(rimA, rimB) - handleLow) / Math.max(depth, 1e-9);
      if (depth >= Math.min(rimA, rimB) * 0.08 && Math.abs(rimA / rimB - 1) <= 0.03 && pull <= 0.34 && last.c >= Math.min(rimA, rimB) * 0.99)
        out.push({ name: "cupHandle", kind: "chart", side: "bull", from: win[0].t, at: last.t, reliable: true,
                   neckline: r2(Math.min(rimA, rimB)), depth: r2(depth) });
    }
    return out;
  }

  /* ---------- تأكيدات الصعود الأربعة اللي وافق عليها ---------- */
  function confirmUp(rawBars, avgVol5m) {
    const b = parseBars(rawBars), items = [];
    if (b.length < 16) return { ok: false, items, why: "noBars" };
    const n = b.length, last = b[n - 1], vw = vwap(b);
    const R = rsi(b.map(r => r.c), 14);
    const priorHigh = Math.max(...b.slice(0, n - 1).map(r => r.h));
    const vols = b.slice(-20).map(r => r.v || 0), avgV = vols.reduce((a, x) => a + x, 0) / Math.max(vols.length, 1);
    const base = num(avgVol5m) > 0 ? num(avgVol5m) : avgV;
    const r1 = R[n - 1], r0 = R[n - 2];
    items.push({ k: "aboveVwap", ok: last.c > vw[n - 1], val: r2(vw[n - 1]) });
    items.push({ k: "brokeHigh", ok: last.c > priorHigh, val: r2(priorHigh) });
    items.push({ k: "rsiUp", ok: r1 != null && r0 != null && r1 > 50 && r1 >= r0, val: r1 == null ? null : r2(r1) });
    items.push({ k: "greenVol", ok: last.c > last.o && (last.v || 0) > base, val: r2(base) });
    return { ok: items.every(i => i.ok), items, passed: items.filter(i => i.ok).length };
  }

  /* ---------- أمر البيع المعلّق: المقاومة أو VWAP، الأقرب للسعر ---------- */
  function pendingShortEntry(rawBars, ctx) {
    const b = parseBars(rawBars);
    if (!b.length) return null;
    const price = b[b.length - 1].c, L = levels(b, ctx || {}), vw = vwap(b)[b.length - 1];
    const cands = [];
    const r0 = (L.res || [])[0];
    if (r0 && r0.p > price) cands.push({ kind: "resistance", level: r0.p });
    if (vw > price) cands.push({ kind: "vwap", level: r2(vw) });
    if (!cands.length) return null;
    cands.sort((a, c) => (a.level - price) - (c.level - price));
    const best = cands[0];
    return { kind: best.kind, level: r2(best.level), distPct: r2((best.level / price - 1) * 100), options: cands.map(c => ({ kind: c.kind, level: r2(c.level) })) };
  }

  /* ---------- الدخول المعلّق: الدعم أو VWAP، الأقرب للسعر ---------- */
  function pendingEntry(rawBars, ctx) {
    const b = parseBars(rawBars);
    if (!b.length) return null;
    const price = b[b.length - 1].c, L = levels(b, ctx || {}), vw = vwap(b)[b.length - 1];
    const cands = [];
    const s = (L.sup || [])[0];
    if (s && s.p > 0 && s.p < price) cands.push({ kind: "support", level: s.p });
    if (vw > 0 && vw < price) cands.push({ kind: "vwap", level: r2(vw) });
    if (!cands.length) return null;
    cands.sort((a, c) => (price - a.level) - (price - c.level));
    const best = cands[0];
    return { kind: best.kind, level: r2(best.level), distPct: r2((best.level / price - 1) * 100), options: cands.map(c => ({ kind: c.kind, level: r2(c.level) })) };
  }

  /* what the backtest says, for the journal comparison */
  const BASELINE = { longAuto: -6.0, random: -6.2, longZone: -0.3, shortRule2326: 0.4, shortRule1922: 2.9,
    chase: -7.5, orbUp: 4.7, orbUpN: 42, vwapUp90: -0.4, vwapUp90N: 85, bothUp: 0.5, bothUpN: 109, orbAll: -7.5, vwapAll: -4.0, partial: -8.3 };

  return { RULES, BASELINE, TF_ORDER, rsi, patternSignals, confirmUp, pendingEntry, pendingShortEntry, preCheck, preRank, trendUp, flagBar, orbSetup, vwapSetup, mainSetup, setupRank, slotOf, avgVol5m, todayBars, atr14, dv20, earningsFresh, catalyst, zoneRank, mtfZones, drawZones, pivZones, blocks, weekly, nyParts, fee, shares, plan, net, parseBars, vwap, momCheck, momRank, levels, patterns, gapShort, shortRank, dayState };
});
