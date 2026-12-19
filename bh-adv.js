/* BessHawk ADVANCED mode rules (catalyst idea, from the backtest in backtest/catalyst/tweak_fix.py). One file for the server (Node / Worker) and the page.
   Idea: cheap liquid stocks ($1-20) right after a real catalyst:
     A) earnings: an 8-K with item 2.02 (results) and the stock is up >= 10% over two sessions (close of the day after the filing vs the close before it)
     B) insiders: 2+ different officers/directors bought on the open market (Form 4, code P) within 14 days, $100k+ in total
   Never buy if the company filed an offering (424B*, S-1, S-3, F-1, F-3) in the last 42 sessions (~60 days).
   Trade: $500 at the next open, stop 5% below entry (also on the entry day), exit at the close of session 20. Max 2 open trades. Earnings signals first (biggest jump first).
   Backtest 2019-2026 (with IBKR Tiered costs + spread): +$3,981 net on a $1,000 account, max drawdown -$669, 27% winners. Better than 20 random runs. Paper-trade first.
   Use:  Node/Worker: const A = require("./bh-adv.js")  |  page: <script> before the app, then window.BHAdv
   «أداة فحص وتصفية فقط، وليست توصية بالشراء أو البيع» */
(function (root, factory) {
  const A = factory();
  if (typeof module === "object" && module.exports) module.exports = A;
  else root.BHAdv = A;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";
  const num = v => { const x = typeof v === "string" ? parseFloat(v.replace(/[,$%]/g, "")) : v; return typeof x === "number" && isFinite(x) ? x : null; };

  /* ---------- settings (all from the backtest) ---------- */
  const RULES = {
    minPrice: 1, maxPrice: 20, minDollarVol: 1e6, needMA200: true,   // universe at the signal close; MA200 is checked only when 200+ bars are given
    earnJump: 0.10,                                                   // A: 2-session move after the results 8-K
    insWindowDays: 14, insMinOwners: 2, insMinValue: 1e5,             // B: Form 4 open-market buys (code P) by officers or directors
    insMinFiling: 5000, insMaxFiling: 5e8, insCooldownDays: 30,       // ignore tiny/garbage filings; one B signal per stock per 30 days
    spikeDay: 0.15, spike5: 0.25,                                     // B only: skip if up >= 15% today or >= 25% in 5 sessions
    offerBanSessions: 42,                                             // no buy if an offering was filed in the last 42 sessions (~60 days), A and B
    offerForms: ["424B1", "424B2", "424B3", "424B4", "424B5", "424B7", "424B8", "S-1", "S-3", "F-1", "F-3"],
    size: 500, stopPct: 0.05, maxDays: 20, slots: 2                   // trade
  };
  /* IBKR Tiered (US stocks): $0.0035/share, min $0.35, max 1% of trade value, + about $0.003/share exchange/clearing/regulatory.
     Spread + slippage: 0.30% a side under $5, 0.15% a side from $5. Same numbers as the backtest. */
  const feeSide = (sh, p) => Math.min(Math.max(0.35, 0.0035 * sh), 0.01 * sh * p) + 0.003 * sh;
  const spreadPct = p => (p < 5 ? 0.003 : 0.0015);
  function cost(sh, entry, exit) {
    return feeSide(sh, entry) + feeSide(sh, exit) + sh * entry * spreadPct(entry) + sh * exit * spreadPct(exit);
  }
  const pnl = (sh, entry, exit) => sh * (exit - entry) - cost(sh, entry, exit);

  /* ---------- helpers ---------- */
  /* bars: [[date, o, h, l, c, v], ...] or [{d,o,h,l,c,v}], oldest first, one row per session */
  function parseBars(raw) {
    if (!Array.isArray(raw)) return [];
    let b = raw.map(r => Array.isArray(r) ? { d: String(r[0] || "").slice(0, 10), o: num(r[1]), h: num(r[2]), l: num(r[3]), c: num(r[4]), v: num(r[5]) }
      : r && typeof r === "object" ? { d: String(r.d ?? r.date ?? "").slice(0, 10), o: num(r.o ?? r.open), h: num(r.h ?? r.high), l: num(r.l ?? r.low), c: num(r.c ?? r.close), v: num(r.v ?? r.volume) } : null)
      .filter(r => r && r.d && r.h != null && r.l != null && r.c != null && r.h >= r.l && r.c > 0);
    if (b.length > 1 && b[0].d > b[b.length - 1].d) b.reverse();
    return b;
  }
  const addDays = (d, k) => { const x = new Date(d + "T00:00:00Z"); x.setUTCDate(x.getUTCDate() + k); return x.toISOString().slice(0, 10); };
  // index of the first bar dated on/after `date` (the session where a filing is first tradable at the close); -1 if none
  function idxOnOrAfter(b, date) {
    let lo = 0, hi = b.length;
    while (lo < hi) { const m = (lo + hi) >> 1; if (b[m].d < date) lo = m + 1; else hi = m; }
    return lo < b.length ? lo : -1;
  }
  function dv20(b, i) {
    if (i < 19) return null;
    let s = 0; for (let k = i - 19; k <= i; k++) { if (b[k].v == null) return null; s += b[k].c * b[k].v; }
    return s / 20;
  }
  function inUniverse(b, i) {
    const c = b[i]?.c; if (c == null) return false;
    if (c < RULES.minPrice || c > RULES.maxPrice) return false;
    const dv = dv20(b, i); if (dv == null || dv < RULES.minDollarVol) return false;
    if (RULES.needMA200 && b.length >= 200 && i < 199) return false;     // MA200 needs 200 sessions (skipped when fewer bars are supplied)
    return true;
  }
  const ret = (b, i, k) => (i - k >= 0 ? b[i].c / b[i - k].c - 1 : null);
  function isSpike(b, i) { const r1 = ret(b, i, 1), r5 = ret(b, i, 5); return (r1 != null && r1 >= RULES.spikeDay) || (r5 != null && r5 >= RULES.spike5); }
  const isOfferForm = f => RULES.offerForms.includes(String(f || "").toUpperCase()) || /^424B/i.test(String(f || ""));
  // session indexes where an offering became known
  function offerIdx(b, offerings) {
    return (offerings || []).filter(o => isOfferForm(o.form)).map(o => idxOnOrAfter(b, String(o.filed || o.date || "").slice(0, 10))).filter(j => j >= 0);
  }
  function offerBanned(b, i, oIdx) { return oIdx.some(j => j <= i && j > i - RULES.offerBanSessions); }

  /* ---------- signals for one stock ----------
     stock: { t, bars, earnFilings: ["YYYY-MM-DD" 8-K item 2.02 filing dates], offerings: [{form, filed}], insiderBuys: [{owner, filed, value, officerOrDirector, code}] }
     Returns every signal session: [{ t, type:"earn"|"insider", date, i, r2?, owners?, value?, price }] (signal at that session's close, entry next open). */
  function signals(stock) {
    const b = parseBars(stock.bars), out = [], oIdx = offerIdx(b, stock.offerings);
    // A) earnings: the 8-K session j, signal at j+1 if close[j+1]/close[j-1]-1 >= 10%
    const seen = new Set();
    for (const fd of stock.earnFilings || []) {
      const j = idxOnOrAfter(b, String(fd).slice(0, 10)); if (j < 1 || j + 1 >= b.length) continue;
      const t = j + 1; if (seen.has(t)) continue; seen.add(t);
      const r2 = b[t].c / b[t - 2].c - 1;
      if (r2 >= RULES.earnJump && inUniverse(b, t) && !offerBanned(b, t, oIdx)) out.push({ t: stock.t, type: "earn", date: b[t].d, i: t, r2, price: b[t].c });
    }
    // B) insider cluster: at each qualifying filing, 2+ owners and $100k+ in the last 14 days; 30-day cooldown per stock
    const rows = (stock.insiderBuys || []).filter(r => (r.code == null || r.code === "P") && r.officerOrDirector !== false && num(r.value) != null && r.value >= RULES.insMinFiling && r.value < RULES.insMaxFiling)
      .map(r => ({ owner: String(r.owner), filed: String(r.filed).slice(0, 10), value: num(r.value) })).sort((a, z) => (a.filed < z.filed ? -1 : a.filed > z.filed ? 1 : 0));
    let last = null; const flagged = new Set();
    for (const r of rows) {
      const from = addDays(r.filed, -RULES.insWindowDays);
      const w = rows.filter(q => q.filed <= r.filed && q.filed > from);
      const owners = new Set(w.map(q => q.owner)).size, value = w.reduce((s, q) => s + q.value, 0);
      if (owners >= RULES.insMinOwners && value >= RULES.insMinValue && (last == null || r.filed > addDays(last, RULES.insCooldownDays))) {
        last = r.filed;
        const t = idxOnOrAfter(b, r.filed); if (t < 0 || flagged.has(t)) continue; flagged.add(t);
        if (inUniverse(b, t) && !isSpike(b, t) && !offerBanned(b, t, oIdx)) out.push({ t: stock.t, type: "insider", date: b[t].d, i: t, owners, value, price: b[t].c });
      }
    }
    return out.sort((a, z) => (a.date < z.date ? -1 : a.date > z.date ? 1 : 0));
  }
  // signals on the latest session only (what the live scan shows today)
  function todaySignals(stock) { const b = parseBars(stock.bars); if (!b.length) return []; const d = b[b.length - 1].d; return signals(stock).filter(s => s.date === d); }
  // order when there are more signals than free slots: earnings first (biggest 2-day jump first), then insiders; ties by ticker A-Z (same as the backtest)
  const rank = sigs => sigs.slice().sort((a, z) => (a.type === z.type ? 0 : a.type === "earn" ? -1 : 1) || (a.type === "earn" ? (z.r2 - a.r2) : 0) || (a.t < z.t ? -1 : a.t > z.t ? 1 : 0));


  /* why the latest session is (or is not) a signal, for the page. Returns { sig, why: [codes], last, r2, owners, value } */
  function diagnose(stock) {
    const b = parseBars(stock.bars), out = { sig: null, why: [], last: b.length ? b[b.length - 1].d : null };
    if (b.length < 25) { out.why.push("noBars"); return out; }
    const i = b.length - 1, c = b[i].c, dv = dv20(b, i);
    out.sig = todaySignals(stock)[0] || null;
    if (out.sig) return out;
    if (c < RULES.minPrice) out.why.push("under1"); if (c > RULES.maxPrice) out.why.push("over20");
    if (dv != null && dv < RULES.minDollarVol) out.why.push("lowLiq");
    if (offerBanned(b, i, offerIdx(b, stock.offerings))) out.why.push("offering");
    const ej = (stock.earnFilings || []).map(fd => idxOnOrAfter(b, String(fd).slice(0, 10))).filter(j => j >= 1);
    if (ej.some(j => j + 1 === i)) { out.r2 = b[i].c / b[i - 2].c - 1; if (out.r2 < RULES.earnJump) out.why.push("jumpSmall"); }
    else if (ej.some(j => j === i)) out.why.push("earnTomorrow");          // results today: the signal is at tomorrow's close
    else if (ej.some(j => j + 1 < i && j + 1 >= i - 5)) out.why.push("earnPassed");
    const from = addDays(b[i].d, -RULES.insWindowDays);
    const w = (stock.insiderBuys || []).filter(r => (r.code == null || r.code === "P") && r.officerOrDirector !== false && num(r.value) >= RULES.insMinFiling && String(r.filed).slice(0, 10) <= b[i].d && String(r.filed).slice(0, 10) > from);
    out.owners = new Set(w.map(r => String(r.owner))).size; out.value = w.reduce((s, r) => s + num(r.value), 0);
    if (w.length) { if (out.owners < RULES.insMinOwners) out.why.push("oneInsider"); else if (out.value < RULES.insMinValue) out.why.push("insSmall"); else if (isSpike(b, i)) out.why.push("spike"); else out.why.push("insOld"); }
    if (!ej.length && !w.length) out.why.push("noCatalyst");
    if (!out.why.length) out.why.push("noCatalyst");
    return out;
  }

  /* ---------- the trade plan for a signal ---------- */
  function plan(price) {
    const p = num(price); if (!p) return null;
    const shares = Math.floor(RULES.size / p);
    return { shares, cost: shares * p, stop: p * (1 - RULES.stopPct), maxDays: RULES.maxDays, maxLoss: shares * p * RULES.stopPct + cost(shares, p, p * (1 - RULES.stopPct)) };
  }

  /* ---------- paper trades (Advanced), exits exactly like run() in tweak_fix.py ----------
     Created at the signal. Entry = OPEN of the next session, shares = floor(500 / entry), stop = entry x 0.95 (checked from the entry day),
     exit at the close of session 20 (entry day = session 1). P/L includes IBKR fees and spread. */
  function paperFromSignal(sig, extra = {}) {
    const p = num(sig.price);
    return Object.assign({ id: "adv_" + sig.t + "_" + sig.date, type: "paper", side: "long", auto: true, strat: "advanced", t: sig.t, m: "US", name: sig.name || "",
      signalDate: sig.date, opened: sig.date, signalPrice: p, entry: p, shares: p ? Math.floor(RULES.size / p) : 0, stop: p ? p * (1 - RULES.stopPct) : null, target: null,
      maxDays: RULES.maxDays, pending: true, reason: sig.type === "earn" ? "advEarn" : "advInsider", grade: null,
      catalyst: sig.type === "earn" ? { r2: sig.r2 } : { owners: sig.owners, value: sig.value }, status: "open", days: 0, last: p, note: "" }, extra);
  }
  /* barsAfter: daily bars AFTER the signal date, oldest first. Returns an updated copy. */
  function paperStep(z, barsAfter) {
    z = Object.assign({}, z);
    const b = parseBars(barsAfter).filter(r => !z.signalDate || r.d > z.signalDate);
    if (!b.length) return z;
    if (z.pending || z.entry == null) {
      const o = b[0].o; if (o == null || o <= 0) return z;
      const sh = Math.floor(RULES.size / o); if (sh < 1) { z.status = "skipped"; return z; }
      Object.assign(z, { entry: o, shares: sh, stop: o * (1 - RULES.stopPct), opened: b[0].d, status: "open", pending: false });
    }
    for (let d = 1; d <= Math.min(b.length, RULES.maxDays); d++) {
      const { o, l, c } = b[d - 1]; let px = null, why = null;
      if (o != null && o <= z.stop) { px = o; why = "stop"; }
      else if (l <= z.stop) { px = z.stop; why = "stop"; }
      else if (d === RULES.maxDays) { px = c; why = "time"; }
      z.days = d; z.last = c;
      if (px != null) { Object.assign(z, { status: "closed", exit: px, closed: b[d - 1].d, closeWhy: why, pnlNet: pnl(z.shares, z.entry, px), retNet: pnl(z.shares, z.entry, px) / (z.shares * z.entry) }); break; }
    }
    return z;
  }
  // free slots for new Advanced trades
  const freeSlots = trades => Math.max(0, RULES.slots - (trades || []).filter(z => z.strat === "advanced" && z.status === "open").length);

  /* ---------- portfolio backtest (port of run() in tweak_fix.py, used by the tests) ----------
     stocks: like signals(); returns the trades taken with a $1,000 account, $500 each, 2 slots. */
  function simulate(stocks, opts = {}) {
    const start = opts.start || "2019-01-02";
    const B = new Map(), S = new Map();
    for (const s of stocks) {
      const b = parseBars(s.bars); B.set(s.t, new Map(b.map(r => [r.d, r])));
      for (const g of signals(s)) { if (!S.has(g.date)) S.set(g.date, []); S.get(g.date).push(g); }
    }
    const days = [...new Set([].concat(...[...B.values()].map(m => [...m.keys()])))].sort();
    const T = days.length, at = (t, d) => B.get(t).get(d);
    let open = []; const trades = [];
    const t0 = days.findIndex(d => d >= start);
    for (let k = Math.max(0, t0); k < T - 1; k++) {
      const d = days[k], keep = [];
      for (const p of open) {
        const r = at(p.t, d); let ex = null, why = null;
        if (k >= p.kIn && r) { if (r.o != null && r.o <= p.stop) { ex = r.o; why = "stop"; } else if (r.l <= p.stop) { ex = p.stop; why = "stop"; } }
        if (ex == null && k >= p.kIn + RULES.maxDays - 1 && r) { ex = r.c; why = "time"; }
        if (ex == null && k === T - 2 && r) { ex = r.c; why = "end"; }
        if (ex != null) trades.push({ t: p.t, src: p.src, signal: p.signal, entryDate: days[p.kIn], exitDate: d, entry: p.en, exit: ex, shares: p.sh, pnl: pnl(p.sh, p.en, ex), why });
        else keep.push(p);
      }
      open = keep;
      let free = RULES.slots - open.length; if (free <= 0) continue;
      const c = rank((S.get(d) || []).filter(g => !open.some(p => p.t === g.t)));
      for (const g of c.slice(0, free)) {
        const r = at(g.t, days[k + 1]); const en = r ? r.o : null;
        if (en == null || !(en > 0)) continue;
        const sh = Math.floor(RULES.size / en); if (sh < 1) continue;
        open.push({ t: g.t, kIn: k + 1, en, sh, stop: en * (1 - RULES.stopPct), src: g.type === "earn" ? "earn" : "ins", signal: d });
      }
    }
    return trades;
  }

  /* ---------- SEC EDGAR helpers (server side; data.sec.gov has no CORS for browsers) ----------
     submissions: JSON from https://data.sec.gov/submissions/CIK##########.json (send a User-Agent with a contact, max 10 requests/second)
     -> { earnFilings, offerings, form4: [{accession, filed, primaryDocument}] } */
  function parseSubmissions(j, since = "2000-01-01") {
    const r = j && j.filings && j.filings.recent ? j.filings.recent : j || {};
    const out = { earnFilings: [], offerings: [], form4: [] };
    (r.form || []).forEach((f, i) => {
      const fd = r.filingDate[i]; if (!fd || fd < since) return;
      if (f === "8-K" && String(r.items?.[i] || "").includes("2.02")) out.earnFilings.push(fd);
      if (isOfferForm(f)) out.offerings.push({ form: f, filed: fd });
      if (f === "4") out.form4.push({ accession: r.accessionNumber?.[i], filed: fd, primaryDocument: r.primaryDocument?.[i] });
    });
    out.earnFilings = [...new Set(out.earnFilings)].sort();
    return out;
  }
  /* Form 4 XML (the raw .xml, not the xsl HTML view): https://www.sec.gov/Archives/edgar/data/<cik>/<accession without dashes>/<file>.xml
     -> one row per filing: { owner, officerOrDirector, value (sum of code P, acquired, non-derivative), code: "P" } or null if no open-market buy */
  function parseForm4(xml, filed) {
    const tag = (s, n) => { const m = s.match(new RegExp("<" + n + ">\\s*(?:<value>)?\\s*([^<]*)", "i")); return m ? m[1].trim() : null; };
    const owner = tag(xml, "rptOwnerCik");
    const rel = (xml.match(/<reportingOwnerRelationship>([\s\S]*?)<\/reportingOwnerRelationship>/i) || [, ""])[1];
    const yes = n => /^(1|true)$/i.test(tag(rel, n) || "");
    let value = 0, any = false;
    for (const m of xml.matchAll(/<nonDerivativeTransaction>([\s\S]*?)<\/nonDerivativeTransaction>/gi)) {
      const t = m[1];
      if (tag(t, "transactionCode") !== "P" || tag(t, "transactionAcquiredDisposedCode") !== "A") continue;
      const sh = num(tag(t, "transactionShares")), px = num(tag(t, "transactionPricePerShare"));
      if (sh != null && px != null) { value += sh * px; any = true; }
    }
    return any ? { owner, officerOrDirector: yes("isDirector") || yes("isOfficer"), value, code: "P", filed: filed || null } : null;
  }

  return { RULES, cost, pnl, feeSide, spreadPct, parseBars, idxOnOrAfter, dv20, inUniverse, isSpike, signals, todaySignals, diagnose, rank, plan,
    paperFromSignal, paperStep, freeSlots, simulate, parseSubmissions, parseForm4 };
});
