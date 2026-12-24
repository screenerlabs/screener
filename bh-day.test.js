// node bh-day.test.js   (needs day_fixture.json and zone_fixture.json next to it)
const D = require("./bh-day.js"), fs = require("fs"), path = require("path");
const F = JSON.parse(fs.readFileSync(path.join(__dirname, "day_fixture.json"))), Z = JSON.parse(fs.readFileSync(path.join(__dirname, "zone_fixture.json")));
let ok = 0, bad = 0; const fail = (m) => { bad++; if (bad < 15) console.log("FAIL", m); };
const eq = (a, b, tol, m) => (Math.abs(a - b) <= tol ? ok++ : fail(`${m}: ${a} vs ${b}`));
const is = (c, m) => (c ? ok++ : fail(m));
// 1) the card: $8 long, $8 short with ATR 0.60 (numbers in the report)
let p = D.plan({ side: "long", entry: 8 }); eq(p.shares, 62, 0, "long shares"); eq(p.stop, 7.6, 0, "long stop"); eq(p.target, 9.6, 0, "long target"); eq(p.loss, 25.52, 0.01, "long loss"); eq(p.profit, 98.47, 0.01, "long profit");
p = D.plan({ side: "short", entry: 8, atr: 0.6 }); eq(p.stop, 8.6, 0, "short stop"); eq(p.target, 5.6, 0, "short target"); eq(p.shares, 41, 0, "short shares capped by $25 risk"); eq(p.loss, 41 * 0.6 + 0.35 + 0.0000278 * 328 + 0.000166 * 41 + 0.35, 0.01, "short loss"); eq(p.profit, 41 * 2.4 - (0.35 + 0.0000278 * 328 + 0.000166 * 41) - 0.35, 0.01, "short profit");
p = D.plan({ side: "short", entry: 8, atr: 0.3, borrow: 2 }); eq(p.shares, 62, 0, "short full size when risk fits"); eq(p.loss, 62 * 0.3 + 0.37 + 0.35 + 2, 0.01, "borrow adds to loss"); eq(p.profit, 62 * 1.2 - 0.37 - 0.35 - 2, 0.01, "borrow cuts profit");
eq(D.fee(100, 3, false), 0.35, 1e-9, "min commission"); eq(D.fee(1000, 0.2, false), 2.0, 1e-9, "1% cap"); eq(D.fee(1000, 20, false), 3.5, 1e-9, "per share");
eq(D.net({ side: "long", entry: 10, shares: 50 }, 11), 50 - 0.35 - (0.35 + 0.0000278 * 550 + 0.000166 * 50), 0.006, "net long");
// 2) day limits
const T = [{ kind: "day", type: "real", opened: "2026-12-18", status: "closed", side: "long", entry: 10, shares: 50, exit: 9.5 }, { kind: "day", type: "real", opened: "2026-12-18", status: "closed", side: "long", entry: 10, shares: 50, exit: 9.6 }];
let s = D.dayState(T, "2026-12-18", "real"); is(s.locked && s.n === 2, "2 trades lock the day"); is(s.pnl < -40, "day pnl");
s = D.dayState(T.slice(0, 1).concat([{ kind: "day", type: "real", opened: "2026-12-18", status: "open", side: "long", entry: 5, shares: 100 }]), "2026-12-18", "real"); is(s.locked && s.why === "full", "full");
s = D.dayState([{ kind: "day", type: "real", opened: "2026-12-18", status: "closed", side: "long", entry: 10, shares: 50, exit: 8.9 }], "2026-12-18", "real"); is(s.locked && s.why === "loss", "loss lock after -$50");
s = D.dayState([1, 2].map(() => ({ kind: "fade", type: "paper", opened: "2026-12-22", status: "open", side: "long", entry: 5, shares: 100 })), "2026-12-22", "paper", "fade"); is(s.locked && s.n === 2, "Most Active has its own two-trade lock");
s = D.dayState(T, "2026-12-19", "real"); is(!s.locked && s.left === 2, "new day");
// 3) flying-stock filter vs the Python backtest (real 5-min bars)
for (const c of F.mom) { const r = D.momCheck(c); is(r.ok === c.exp.ok, `mom ok ${c.t} ${r.why}`); eq(r.chg, c.exp.chg, 0.011, "chg " + c.t); eq(r.rvol, c.exp.rvol, 0.011, "rvol " + c.t); eq(r.hod, c.exp.hod, 0.011, "hod " + c.t); }
// 4) gap short vs the Python rule (real daily rows 2026)
for (const c of F.short) { const r = D.gapShort(c); is(r.ok === c.exp.ok, `short ok ${c.t} ${c.date} ${r.why}`); eq(r.gap, c.exp.gap, 0.011, "gap " + c.t); if (r.ok && c.atr14 < c.open * 0.25) { is(Math.abs(r.plan.stop - (c.open + c.atr14)) < 0.006 && Math.abs(r.plan.target - (c.open - 4 * c.atr14)) < 0.006, "short plan " + c.t); } }
// 5) multi-timeframe rectangles + confluence vs the Python backtest
for (const c of Z) {
  const r = D.mtfZones({ bars5m: c.bars5m, daily: c.daily, price: c.price });
  is(r.status === c.exp.status, `zone status ${c.t} ${c.date}: ${r.status} vs ${c.exp.status}`);
  if (c.exp.entry != null && r.best) { eq(r.best.top, c.exp.entry, 1e-4, "zone entry " + c.t); eq(r.best.bot * 0.995, c.exp.stop, 1e-4, "zone stop " + c.t); eq(r.best.tfs.length, c.exp.ntf, 0, "zone tfs " + c.t); }
  if (r.plan) { is(r.plan.loss <= 25 + 1.2 && Math.abs((r.plan.target - r.plan.entry) / (r.plan.entry - r.plan.stop) - 4) < (r.plan.entry < 3 ? 0.06 : 0.02), "zone plan 1:4 " + c.t); }
}
// 5b) drawing-only rectangles: closed candles only, and a rectangle stays while the price is inside it
for (const c of Z) {
  const last = c.bars5m[c.bars5m.length - 1], asOf = last[0] * 1000 + 120e3;   // 2 minutes into the last 5-minute candle
  const base = JSON.stringify(D.drawZones({ bars5m: c.bars5m, daily: c.daily, price: c.price, asOf }));
  const wild = c.bars5m.slice(0, -1).concat([[last[0], last[1], last[1] * 1.3, last[1] * 0.7, last[1] * 1.1, last[5]]]);
  is(JSON.stringify(D.drawZones({ bars5m: wild, daily: c.daily, price: c.price * 1.1, asOf })) === base, "a forming candle moved a rectangle: " + c.t);
}
{
  const day = "2026-12-22", t0 = Date.parse(day + "T14:30:00Z") / 1000, B = [];
  const add = (o, h, l, cl) => B.push([t0 + B.length * 300, o, h, l, cl, 1000]);
  [[10, 10.1, 9.9, 10], [10, 10.2, 9.9, 10.1], [10.1, 10.8, 10, 10.5], [10.5, 10.6, 10.2, 10.3], [10.3, 10.4, 10.1, 10.2], [10.2, 10.65, 10.1, 10.6]].forEach(x => add(...x));
  const at = () => D.drawZones({ bars5m: B, daily: [], asOf: (t0 + B.length * 300) * 1000 }).near.find(z => z.tf === "5m" && z.kind === "res");
  is(at() && at().lo === 10.5 && at().hi === 10.8, "resistance stays while the price is inside it");
  add(10.6, 11, 10.6, 10.95); is(!at(), "resistance goes once a candle closes above it");
}
// 6) news, offering, bankruptcy
let k = D.catalyst({ news: [{ title: "Acme receives FDA approval for lead drug" }], filings: [] }, "2026-12-18"); is(k.hasNews && k.tone === "pos" && !k.offering && !k.bankrupt, "news pos");
k = D.catalyst({ news: [{ title: "Acme announces $10 million registered direct offering" }], filings: [] }, "2026-12-18"); is(k.offering, "offering headline");
k = D.catalyst({ news: [], filings: [{ form: "424B5", filed: "2026-12-10" }] }, "2026-12-18"); is(k.offering && !k.hasNews && k.tone === null && k.offeringAt === "2026-12-10", "offering filing, with its date");
k = D.catalyst({ news: [], filings: [{ form: "424B5", filed: "2026-10-01" }] }, "2026-12-18"); is(!k.offering, "old offering ignored");
k = D.catalyst({ news: [{ title: "Acme files for Chapter 11 protection" }], filings: [{ form: "8-K", filed: "2026-12-17", items: "1.03" }] }, "2026-12-18"); is(k.bankrupt, "bankruptcy");
k = D.catalyst({ news: [{ title: "Acme misses estimates, cuts guidance" }] }, "2026-12-18"); is(k.tone === "neg", "news neg");
const rk = D.zoneRank([{ t: "A", ok: true, price: 10, rvol: 9, zone: { status: "ok", best: { top: 9 } } }, { t: "B", ok: true, price: 10, rvol: 5, zone: { status: "ok", best: { top: 9.8 } } }, { t: "C", ok: true, price: 10, rvol: 20, zone: { status: "noZone" } }, { t: "D", ok: true, price: 10, rvol: 30, cat: { offering: true }, zone: { status: "ok", best: { top: 9.9 } } }]);
is(rk.map(r => r.t).join("") === "BACD", "rank by distance to the shared support, offerings last: " + rk.map(r => r.t).join(""));
// 7) patterns and levels run on real bars and return sane values
for (const c of F.mom.slice(0, 40)) { const L = D.levels(c.bars, { prevClose: c.prevClose }); const px = c.bars[c.bars.length - 1][4]; is(L.res.every(x => x.p > px) && L.sup.every(x => x.p < px), "levels side " + c.t); is(Array.isArray(D.patterns(c.bars)), "patterns " + c.t); }
// 8) v2 setups vs the Python study (real 5-min bars): flag bar, opening-range break, VWAP pullback, daily uptrend
const S = JSON.parse(fs.readFileSync(path.join(__dirname, "setup_fixture.json")));
for (const c of S) {
  const e = c.exp, all = c.bars, ts = i => all[i][0] * 1000;
  const fl = D.flagBar({ bars: all, prevClose: c.prevClose, avgVol5m: c.avgVol5m });
  is((fl == null ? -1 : all.findIndex(b => b[0] * 1000 === fl)) === e.flag, `flag ${c.t} ${c.date}`);
  const o = D.orbSetup({ bars: all, prevClose: c.prevClose, avgVol5m: c.avgVol5m });
  is(o.gapper === e.gap, `gapper ${c.t} ${c.date} ${o.why}`); eq(o.orh, e.orh, 0.006, "orh " + c.t); eq(o.orl, e.orl, 0.006, "orl " + c.t);
  is((o.trigAt == null ? null : all.findIndex(b => b[0] * 1000 === o.trigAt)) === e.trig, `orb trigger ${c.t} ${c.date}`);
  is(o.status === (e.trig != null ? "triggered" : "expired"), "orb status full day " + c.t);
  if (o.plan) { is(Math.abs(o.plan.entry - (e.orh + 0.01)) < 0.011 && o.plan.stop <= e.orl * 0.995 + 1e-9 && o.plan.loss - o.plan.feeIn - o.plan.feeStop <= 25 + 1e-9, "orb plan " + c.t); }
  const early = D.orbSetup({ bars: all.slice(0, 1), prevClose: c.prevClose, avgVol5m: c.avgVol5m }); is(early.status === "waiting", "orb waiting after the first bar " + c.t);
  const v = D.vwapSetup({ bars: all, flagAt: fl });
  is((v.touchAt == null ? null : all.findIndex(b => b[0] * 1000 === v.touchAt)) === e.touch, `vwap touch ${c.t} ${c.date}`);
  const vc = D.vwapSetup({ bars: all.slice(0, c.cut), flagAt: fl }); eq(vc.vwap, e.vwapAtCut, 0.006, "vwap value " + c.t);
  if (vc.plan) is(Math.abs(vc.plan.stop / vc.plan.entry - 0.97) < 0.01 && vc.plan.loss - vc.plan.feeIn - vc.plan.feeStop <= 25 + 1e-9, "vwap plan " + c.t);
  is(D.trendUp(c.daily).ok === e.trend, `trend ${c.t} ${c.date}`);
}
const sr = D.setupRank([{ t: "A", ok: true, price: 10, trend: { ok: false }, vw: { status: "above", plan: { entry: 9.9 } } }, { t: "B", ok: true, price: 10, trend: { ok: true }, vw: { status: "above", plan: { entry: 9 } } },
  { t: "C", ok: true, price: 10, trend: { ok: true }, orb: { gapper: true, status: "waiting", plan: { entry: 10.1 } } }, { t: "E", ok: true, price: 10, trend: { ok: true }, cat: { offering: true }, orb: { gapper: true, status: "waiting", plan: { entry: 10 } } }]);
is(sr.map(r => r.t).join("") === "CBAE", "setup rank: uptrend, live setup, closest; offerings last: " + sr.map(r => r.t).join(""));
// 9) pre-market watchlist
let pc = D.preCheck({ prevClose: 2, prePrice: 2.3, preHigh: 2.4, preVol: 500000, avgVol10d: 2e6 }); is(pc.ok && pc.gap === 15 && pc.preVolPct === 25, "pre ok");
is(!D.preCheck({ prevClose: 2, prePrice: 2.1 }).ok && D.preCheck({ prevClose: 2, prePrice: 2.1 }).why.includes("gapSmall"), "pre gap small");
is(D.preCheck({ prevClose: 20, prePrice: 25 }).why.includes("over20") && D.preCheck({ prevClose: 0.5, prePrice: 0.8 }).why.includes("under1"), "pre price band");
const pr = D.preRank([{ t: "A", ok: true, gap: 50, trend: { ok: false } }, { t: "B", ok: true, gap: 12, trend: { ok: true }, cat: { tone: "pos", hasNews: true } }, { t: "C", ok: true, gap: 30, trend: { ok: true } }, { t: "E", ok: true, gap: 80, trend: { ok: true }, cat: { offering: true } }, { t: "F", ok: false, gap: 5 }]);
is(pr.map(r => r.t).join("") === "BCAEF", "pre rank: uptrend, positive news, gap; offerings last: " + pr.map(r => r.t).join(""));
console.log(`${ok}/${ok + bad} checks passed`); process.exit(bad ? 1 : 0);
