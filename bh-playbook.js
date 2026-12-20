/* BessHawk day playbook: Gainers only, opening-range breakout (20 Dec 2026).
   LONG day trade on the 5-minute frame with a 500$ position. Technical only, no financials.
   The Losers (bounce) mode was removed: it lost money in every version of the backtest.

   GAINERS: stocks up 10%+ BEFORE the open (pre-market gap), 1-20$, with same-day news.
     1. pick: pre-market gap >= 10%, price 1-20$, liquid (20-day average >= 1M$ a day), and a headline. No news -> out.
        Offering or bankruptcy news -> out. Ranked by the news impact, then the gap.
     2. opening range: the high and low of the first 15 minutes (the 3 bars 09:30, 09:35, 09:40).
     3. entry: a BUY STOP at the 15-minute high. It fills at market when a later bar trades above it,
        up to the 11:00 bar. No break by then -> no trade.
     4. stop: the 15-minute low. Stop farther than 15% under the entry -> no trade.
     5. target: entry + 2 x risk (1:2). A trade not closed by the end of the day is sold at the close.
   Size: floor(500$ / entry) shares, cut so the loss at the stop is at most 25$ before costs (BHDay.plan does this).

   Backtest (Yahoo 5m, 12 Oct to 18 Dec 2026, US stocks, SEC filing on the day or the day before as the news proxy,
   0.2% slippage on the buy and 0.1% on the sell): 65 trades, 51% winners, +6.37$ net a trade, t = 1.98.
   December alone (10 trades): -2.88$ a trade. A small sample: run it as PAPER trades first.
   «أداة فحص وتصفية فقط، وليست توصية بالشراء أو البيع»

   Use: Node: const P = require("./bh-playbook.js") (needs bh-day.js next to it) | page: load bh-day.js, then bh-playbook.js, use window.BHPlay */
(function (root, factory) {
  const D = typeof module === "object" && module.exports ? require("./bh-day.js") : root.BHDay;
  const P = factory(D);
  if (typeof module === "object" && module.exports) module.exports = P;
  else root.BHPlay = P;
})(typeof globalThis !== "undefined" ? globalThis : this, function (D) {
  "use strict";
  const num = D.num || (v => { const x = typeof v === "string" ? parseFloat(v.replace(/[,$%]/g, "")) : v; return typeof x === "number" && isFinite(x) ? x : null; });
  const r2 = v => Math.round(v * 100) / 100, rp = v => (v >= 1 ? r2(v) : Math.round(v * 10000) / 10000);

  const RULES = {
    size: 500, maxLoss: 25,
    gainers: { minGap: 0.10, minPrice: 1, maxPrice: 20, minDollarVol: 1e6, needNews: true,
      orBars: 3,          // opening range = first 15 minutes (3 x 5m)
      lastSlot: 18,       // the break must come by the 11:00 bar (slot 18), as in the backtest
      minRR: 2, maxStopPct: 0.15 }
  };

  /* ---------- news: type and impact ---------- */
  const TYPES = [
    // type, regex, impact, kills Gainers
    ["bankruptcy", /\b(chapter 11|chapter 7|bankrupt(cy)?|insolven(t|cy)|going concern|delist(ing|ed)?|deficiency notice|receivership)\b/i, "high", true],
    ["offering", /\b(offering|private placement|registered direct|shelf registration|at[- ]the[- ]market|atm program|warrants? (exercise|inducement))\b/i, "high", true],
    ["legal", /\b(fraud|investigation|probe|subpoena|lawsuit|class action|sued|sues|short (seller )?report|restate(s|d|ment)?|sec charges)\b/i, "high", false],
    ["merger", /\b(to be acquired|acquired by|acquire[sd]?|acquisition|merger|merge|buyout|takeover|tender offer|go(ing)? private)\b/i, "high", false],
    ["fda", /\b(fda|phase (1|2|3|i{1,3})|clinical|trial|topline|data readout|approval|clearance|breakthrough designation|orphan drug|pdufa)\b/i, "high", false],
    ["earnings", /\b(earnings|results|eps|revenue|quarter(ly)?|q[1-4]|fiscal (year|q))\b/i, "high", false],
    ["guidance", /\b(guidance|outlook|forecast|preliminary)\b/i, "medium", false],
    ["contract", /\b(contract|awarded|award|partnership|collaboration|agreement|purchase order|deal|license)\b/i, "medium", false],
    ["analyst", /\b(upgrade[sd]?|downgrade[sd]?|price target|initiates?|coverage|reiterate[sd]?)\b/i, "low", false],
    ["product", /\b(launch(es|ed)?|unveil(s|ed)?|announces? new|release[sd]?|patent)\b/i, "low", false]
  ];
  const IMPACT = { high: 3, medium: 2, low: 1, none: 0 };
  /* stock: {news:[{title,time,url,publisher,tone?}], filings:[{form,filed,items}]}. Uses BHDay.catalyst for tone, offering and bankruptcy. */
  function newsRead(stock, asOf) {
    const c = D.catalyst(stock || {}, asOf);
    const found = [];
    for (const h of c.heads || []) {
      const t = TYPES.find(x => x[1].test(h.title));
      found.push({ type: t ? t[0] : "other", impact: t ? t[2] : "low", tone: h.tone, title: h.title, time: h.time, url: h.url, publisher: h.publisher });
    }
    if (c.offering && !found.some(f => f.type === "offering")) found.unshift({ type: "offering", impact: "high", tone: "neg", title: "SEC filing: offering", time: null });
    if (c.bankrupt && !found.some(f => f.type === "bankruptcy")) found.unshift({ type: "bankruptcy", impact: "high", tone: "neg", title: "SEC filing: bankruptcy", time: null });
    const main = found.slice().sort((a, b) => IMPACT[b.impact] - IMPACT[a.impact])[0] || null;
    const types = [...new Set(found.map(f => f.type))];
    const killG = types.filter(t => (TYPES.find(x => x[0] === t) || [])[3]);
    return { hasNews: found.length > 0, tone: c.tone, main, types, items: found.slice(0, 3), impact: main ? main.impact : "none",
      killGainers: killG, impactNote: "estimate by news type, not measured" };
  }

  /* ---------- opening range breakout on today's 5m bars ----------
     tb: today's regular-session bars [{t,o,h,l,c,v}], oldest first.
     returns {status, orHigh, orLow, order, plan, trigger}
       status: "buildingRange" (under 3 bars) | "waitBreak" (buy stop placed) | "triggered" | "noBreak" (past 11:00) | "stopTooWide" | "noShares" */
  function orb(tb) {
    const G = RULES.gainers;
    if (!tb || tb.length < G.orBars) return { status: "buildingRange", order: null, plan: null };
    const rng = tb.slice(0, G.orBars);
    const hi = Math.max(...rng.map(r => r.h)), lo = Math.min(...rng.map(r => r.l));
    const out = { orHigh: rp(hi), orLow: rp(lo) };
    const mk = entry => {
      const stop = lo, risk = entry - stop;
      if (!(risk > 0) || risk / entry > G.maxStopPct) return { status: "stopTooWide", riskPct: r2(risk / entry * 100) };
      const target = rp(entry + G.minRR * risk);
      const p = D.plan({ side: "long", entry, stop, target, size: RULES.size, maxLoss: RULES.maxLoss });
      if (!p) return { status: "noShares" };
      return { plan: Object.assign(p, { frame: "5m", rrPrice: G.minRR, orHigh: rp(hi), orLow: rp(lo) }), riskPct: r2(risk / entry * 100) };
    };
    for (let i = G.orBars; i < tb.length; i++) {
      const b = tb[i];
      if (D.slotOf(b.t) > G.lastSlot) break;
      if (b.h > hi) {                                   // the buy stop filled: at the 15m high, or at the open if it gapped over it
        const entry = rp(Math.max(hi, b.o));
        const m = mk(entry);
        return Object.assign(out, m, { status: m.plan ? "triggered" : m.status, order: m.plan ? "bought" : null, trigger: { i, t: b.t, price: entry } });
      }
    }
    const last = tb[tb.length - 1];
    if (D.slotOf(last.t) >= G.lastSlot) return Object.assign(out, { status: "noBreak", order: null, plan: null });
    const m = mk(rp(hi));                               // still waiting: a buy stop at the 15m high
    return Object.assign(out, m, { status: m.plan ? "waitBreak" : m.status, order: m.plan ? "buyStop" : null });
  }

  /* ---------- GAINERS ----------
     s: {prevClose, prePrice, preHigh, daily, news, filings, bars5m (when the session is open), session?} */
  function gainers(s, asOf) {
    const G = RULES.gainers, why = [];
    const pc = num(s && s.prevClose), pre = num(s && s.prePrice), dly = Array.isArray(s && s.daily) ? s.daily : [];
    if (!(pc > 0) || !(pre > 0)) return { ok: false, why: ["noPremarket"], stage: "pick" };
    const gap = pre / pc - 1;
    if (gap < G.minGap) why.push("gapSmall");
    if (pre < G.minPrice) why.push("under1");
    if (pre > G.maxPrice) why.push("over20");
    const dv = D.dv20(dly); if (dv == null) why.push("noVolume"); else if (dv < G.minDollarVol) why.push("thin");
    const nw = newsRead(s, asOf);
    if (G.needNews && !nw.hasNews) why.push("noNews");
    if (nw.killGainers.length) why.push("badNews:" + nw.killGainers.join(","));
    const out = { ok: false, why, stage: "pick", gap: r2(gap * 100), price: rp(pre), dv20: dv, news: nw };
    if (why.length) return out;
    // the session is open only when today's bars exist: s.session "pre" (the pre-market scan) or bars of an older day (asOf) -> wait
    let tb = s.session === "pre" ? [] : D.todayBars(s.bars5m || []);
    if (tb.length && asOf && D.nyParts(tb[tb.length - 1].t).day !== asOf) tb = [];
    if (!tb.length) return Object.assign(out, { ok: true, stage: "watch", status: "waitOpen" });
    const o = orb(tb);
    const stage = o.status === "triggered" ? "entry" : o.status === "waitBreak" ? "pending" : o.status === "buildingRange" ? "watch" : "done";
    if (o.status === "noBreak" || o.status === "stopTooWide" || o.status === "noShares") why.push(o.status);
    return Object.assign(out, { ok: !why.length, stage, status: o.status, orHigh: o.orHigh, orLow: o.orLow, riskPct: o.riskPct,
      order: o.order || null, plan: o.plan || null, trigger: o.trigger || null });
  }
  const gainersRank = rows => rows.slice().sort((a, b) => (b.ok - a.ok) || ((b.plan ? 1 : 0) - (a.plan ? 1 : 0))
    || (IMPACT[(b.news || {}).impact || "none"] - IMPACT[(a.news || {}).impact || "none"]) || ((b.gap || 0) - (a.gap || 0)));

  const WHY_AR = { noPremarket: "مفيش سعر قبل الافتتاح", gapSmall: "الفجوة أقل من 10%", under1: "السعر أقل من 1$", over20: "السعر أكتر من 20$",
    noVolume: "حجم التداول مش معروف", thin: "السيولة أقل من مليون دولار في اليوم", noNews: "مفيش خبر",
    waitOpen: "مستني الافتتاح", buildingRange: "بيتكوّن أعلى وأقل سعر في أول 15 دقيقة", waitBreak: "أمر شراء مستني كسر أعلى أول 15 دقيقة",
    triggered: "اتكسر أعلى أول 15 دقيقة: اتشرى", noBreak: "ما كسرش أعلى أول 15 دقيقة لحد 11:00", stopTooWide: "الستوب بعيد أوي (أكتر من 15%)",
    noShares: "الحجم صفر بعد حد الـ25$" };
  const NEWS_AR = { bankruptcy: "إفلاس/شطب", offering: "طرح أسهم", legal: "قضية/تحقيق", merger: "استحواذ/اندماج", fda: "FDA/تجارب", earnings: "نتايج أعمال",
    guidance: "توقعات", contract: "عقد/شراكة", analyst: "محللين", product: "منتج", other: "خبر تاني" };

  return { RULES, TYPES, IMPACT, newsRead, orb, gainers, gainersRank, WHY_AR, NEWS_AR };
});
