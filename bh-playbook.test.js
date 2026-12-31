/* node bh-playbook.test.js  -> checks the Gainers opening-range-breakout playbook on hand-made bars */
const P = require("./bh-playbook.js"), D = require("./bh-day.js");
let bad = 0, checks = 0;
const chk = (name, ok, info) => { checks++; if (!ok) { bad++; console.log("FAIL", name, JSON.stringify(info)); } };

/* ---------- news ---------- */
const nr = t => P.newsRead({ news: [{ title: t }] });
chk("fda -> high", nr("Acme receives FDA approval for its lead drug").main.type === "fda" && nr("Acme receives FDA approval").impact === "high", nr("Acme receives FDA approval"));
chk("contract -> medium", nr("Acme wins $40M contract with the Navy").main.type === "contract" && nr("Acme wins $40M contract with the Navy").impact === "medium", 0);
chk("offering kills Gainers", nr("Acme prices $10M registered direct offering").killGainers.includes("offering"), 0);
chk("lawsuit does not kill Gainers", !nr("Class action lawsuit filed against Acme").killGainers.length, 0);
chk("S-3 filing = offering", P.newsRead({ news: [], filings: [{ form: "S-3", filed: new Date().toISOString().slice(0, 10) }] }).killGainers.includes("offering"), 0);
chk("no news", P.newsRead({ news: [] }).hasNews === false && P.newsRead({}).impact === "none", 0);
chk("Losers mode removed", P.losers === undefined && P.losersRank === undefined, Object.keys(P));

/* ---------- hand-made 5-minute sessions ---------- */
const ny0 = Date.UTC(2026, 11, 7, 14, 30);           // Mon 7 Dec 2026 09:30 New York (UTC-5)
const day = k => ny0 + k * 864e5;
function session(k, path, vol) { return path.map((c, i) => { const o = i ? path[i - 1] : c; return [(day(k) + i * 3e5) / 1000, o, Math.max(o, c) * 1.002, Math.min(o, c) * 0.998, c, vol]; }); }
const quiet = [];
for (let k = 0; k < 10; k++) if (new Date(day(k)).getUTCDay() % 6) quiet.push(...session(k, Array.from({ length: 78 }, (_, i) => 5 + 0.02 * Math.sin(i / 5)), 1000));
const daily = Array.from({ length: 40 }, (_, i) => [new Date(Date.UTC(2026, 9, 1) + i * 864e5).toISOString().slice(0, 10), 5, 5.1, 4.9, 5, 400000]);
const range = path => { const b = D.parseBars(session(14, path, 9000)).slice(0, 3); return { hi: Math.max(...b.map(r => r.h)), lo: Math.min(...b.map(r => r.l)) }; };

// breaks the 15-minute high on the 5th bar
const brk = [5.9, 6.1, 6.0, 6.05, 6.3, 6.4, 6.5];
const g0 = { prevClose: 5.0, prePrice: 5.8, preHigh: 5.95, daily, news: [{ title: "Acme receives FDA approval for its lead drug" }], bars5m: quiet.concat(session(14, brk, 9000)) };
const g = P.gainers(g0), R = range(brk);
chk("gainer picked (gap 16%, FDA news)", g.gap === 16 && g.news.main.type === "fda" && !g.why.some(w => w !== "noBreak"), g.why);
chk("15m range = first 3 bars", Math.abs(g.orHigh - R.hi) < 0.01 && Math.abs(g.orLow - R.lo) < 0.01, [g.orHigh, g.orLow, R]);
chk("break -> bought at the 15m high", g.ok && g.status === "triggered" && g.order === "bought" && g.trigger.i === 4 && Math.abs(g.plan.entry - R.hi) < 0.01, [g.status, g.trigger, g.plan]);
chk("stop = 15m low, target = 1:2", g.plan && Math.abs(g.plan.stop - R.lo) < 0.01 && Math.abs((g.plan.target - g.plan.entry) / (g.plan.entry - g.plan.stop) - 2) < 0.05, g.plan);
chk("size: 500$ and 25$ at most at the stop", g.plan && g.plan.shares * g.plan.entry <= 500 + 1e-9 && g.plan.shares * (g.plan.entry - g.plan.stop) <= 25 + 1e-9, g.plan);

// the bar after the range opens above the 15m high: filled at that open, not at the high
const gb = D.parseBars(session(14, [5.9, 6.1, 6.0], 9000)); const t3 = gb[2].t + 3e5;   // parseBars gives milliseconds
gb.push({ t: t3, o: 6.3, h: 6.4, l: 6.25, c: 6.35, v: 9000 });
const go = P.orb(gb);
chk("gap over the high -> filled at the open", go.status === "triggered" && go.plan.entry === 6.3 && go.plan.entry > go.orHigh, go);

// no break yet, before 11:00 -> buy stop waiting
const wait = [5.9, 6.1, 6.0, 6.05, 6.02];
const w = P.gainers(Object.assign({}, g0, { bars5m: quiet.concat(session(14, wait, 9000)) }));
chk("no break yet -> buy stop at the 15m high", w.status === "waitBreak" && w.order === "buyStop" && w.stage === "pending" && Math.abs(w.plan.entry - w.orHigh) < 0.01, [w.status, w.plan]);

// no break by 11:00 -> no trade
const flat = [5.9, 6.1, 6.0].concat(Array(20).fill(6.0));
const nb = P.gainers(Object.assign({}, g0, { bars5m: quiet.concat(session(14, flat, 9000)) }));
chk("no break by 11:00 -> out", nb.status === "noBreak" && !nb.ok && !nb.plan, [nb.status, nb.why]);

// a break after 11:00 does not count
const late = [5.9, 6.1, 6.0].concat(Array(17).fill(6.0), [6.5]);
chk("break after 11:00 -> out", P.orb(D.parseBars(session(14, late, 9000))).status === "noBreak", P.orb(D.parseBars(session(14, late, 9000))).status);

// first 15 minutes still forming
chk("under 3 bars -> building the range", P.gainers(Object.assign({}, g0, { bars5m: quiet.concat(session(14, [5.9, 6.1], 9000)) })).status === "buildingRange", 0);

// the live feed: the third candle is still forming, and the last trade comes as a bar of its own
const live = (path, sec, px) => D.parseBars(session(14, path, 9000).concat([[day(14) / 1000 + sec, px, px, px, px, 0]]));
chk("third candle still forming -> building the range", P.orb(D.parseBars(session(14, [5.9, 6.1, 6.0], 9000))).status === "buildingRange", 0);
chk("09:38 last-trade bar is not a third candle", P.orb(live([5.9, 6.1], 490, 6.2)).status === "buildingRange", P.orb(live([5.9, 6.1], 490, 6.2)));
chk("09:43 last-trade bar does not close the range", P.orb(live([5.9, 6.1, 6.0], 790, 6.2)).status === "buildingRange", P.orb(live([5.9, 6.1, 6.0], 790, 6.2)));
const at45 = P.orb(live([5.9, 6.1, 6.0], 905, 6.0));
chk("first trade after 09:45 closes the range", at45.status === "waitBreak" && Math.abs(at45.orHigh - R.hi) < 0.01, at45);

// a 15m range wider than 15% -> no trade
const wide = [5.0, 6.2, 5.6, 6.3];
chk("stop farther than 15% -> out", P.orb(D.parseBars(session(14, wide, 9000))).status === "stopTooWide", P.orb(D.parseBars(session(14, wide, 9000))));

chk("gainer without news -> out", P.gainers(Object.assign({}, g0, { news: [] })).why.includes("noNews"), 0);
chk("gainer with offering -> out", P.gainers(Object.assign({}, g0, { news: [{ title: "Acme announces $5M registered direct offering" }] })).why.some(w => w.startsWith("badNews")), 0);
chk("gap 6% -> out", P.gainers(Object.assign({}, g0, { prePrice: 5.3 })).why.includes("gapSmall"), 0);
chk("before the open -> watch list", P.gainers(Object.assign({}, g0, { session: "pre" })).status === "waitOpen", 0);
const rk = P.gainersRank([nb, g, w]);
chk("rank: bought / pending before out", rk[0].ok && !rk[2].ok, rk.map(r => r.status));

/* ---------- news explainer (display only) ---------- */
const KN = { name: "KNOT Offshore Partners LP", ticker: "KNOP" };
const ex = (titles, o) => P.explain(P.newsRead({ news: [].concat(titles).map(title => ({ title })) }), o || {});
const kd = (title, name, ticker) => { const x = ex(title, { name, ticker }); return x && x.kind; };
const knop = ["KNOT Offshore Receives $12.50-Per-Unit Cash Acquisition Offer From Knutsen NYK; Shares Up Pre-Bell",
  "KNOT Offshore Partners LP Receives Buyout Offer from Knutsen NYK Offshore Tankers AS for $12.50 Per Unit",
  "683 Capital Investor Group Agrees to Withdraw Director Nominations for KNOP Annual Meeting and to Sell Common Units to Knutsen NYK; Knutsen NYK Makes Buyout Offer to KNOP"];
const kx = ex(knop, Object.assign({ price: 11.75, prevClose: 10, target: 12.55 }, KN));
chk("KNOP 21 Dec: buyout target, offer 12.50", kx.kind === "buyoutTarget" && kx.offer === 12.5, kx);
chk("KNOP facts: 6.4% to the offer, 14.9% back, target above the offer", kx.facts.length === 4 && /6\.4%/.test(kx.facts[1][0]) && /14\.9%/.test(kx.facts[2][0]) && /12\.55/.test(kx.facts[3][0]), kx.facts);
for (const t of knop.slice(0, 2)) chk("KNOP each headline alone = target", kd(t, KN.name, KN.ticker) === "buyoutTarget", [t, kd(t, KN.name, KN.ticker)]);
chk("the long 683 Capital headline (cut at 160 letters) is never read as a buyer", kd(knop[2], KN.name, KN.ticker) !== "buyoutBuyer", kd(knop[2], KN.name, KN.ticker));
const cases = [
  ["Investor drops KNOP board fight; Knutsen NYK Makes Buyout Offer to KNOP", "KNOT Offshore Partners LP", "KNOP", "buyoutTarget"],
  ["Pfizer to acquire Acme Bio for $5 per share", "Acme Bio Inc", "ACME", "buyoutTarget"],
  ["Pfizer to acquire Acme Bio for $5 per share", "Pfizer Inc", "PFE", "buyoutBuyer"],
  ["Pfizer to acquire Acme Bio for $5 per share", "", "", "buyoutUnclear"],
  ["Acme Bio to be acquired by Pfizer", "Acme Bio Inc", "ACME", "buyoutTarget"],
  ["Acme Bio to be acquired by Pfizer", "Pfizer Inc", "PFE", "buyoutBuyer"],
  ["Acme completes acquisition of Beta Labs", "Acme Corp", "ACME", "buyoutBuyer"],
  ["Acme to acquire robotics business from Beta", "Acme Corp", "ACME", "buyoutUnclear"],
  ["Acme rejects unsolicited takeover offer from Beta", "Acme Corp", "ACME", "buyoutBroken"],
  ["Acme and Beta merger terminated", "Acme Corp", "ACME", "buyoutBroken"],
  ["Acme prices $10M public offering", "Acme Corp", "ACME", "offering"],
  ["Acme receives FDA approval for its lead drug", "Acme Corp", "ACME", "fda"],
  ["Acme wins $40M contract with the Navy", "Acme Corp", "ACME", "contract"],
  ["Why Acme stock is moving today", "Acme Corp", "ACME", "other"],
  ["Acme Shares Drop After CEO Stock Sale", "Acme Corp", "ACME", "insiderSale"],
  ["Acme Insider Sold Shares Worth $5,004,250, According to a Recent SEC Filing", "Acme Corp", "ACME", "insiderSale"],
  ["Acme CEO buys 100,000 shares", "Acme Corp", "ACME", "insiderBuy"],
  ["Acme CEO says demand is strong", "Acme Corp", "ACME", "other"],
  ["Acme completes $5.25 billion senior secured notes offering", "Acme Corp", "ACME", "debt"],
  ["Acme prices convertible senior notes offering", "Acme Corp", "ACME", "offering"]];
chk("display kinds don't change the news type the Gainers rules read", P.newsRead({ news: [{ title: "Acme CEO sells shares" }] }).main.type === "other" && P.newsRead({ news: [{ title: "Acme senior notes offering" }] }).killGainers.includes("offering"), 0);
for (const [t, nm, tk, want] of cases) chk("explain: " + t + " / " + (tk || "no name"), kd(t, nm, tk) === want, kd(t, nm, tk));
const MP = "MP Materials Is Up 7% as Traders Bet China Could Retaliate With Rare Earths. What Will It Take to Get MP Stock Back to $50?";
chk("headline about another company -> says the company isn't named", ex(MP, { name: "United States Antimony Corporat", ticker: "UAMY" }).kind === "notNamed" && ex(MP, { name: "MP Materials Corp", ticker: "MP" }).kind === "other" && ex(MP).kind === "other", 0);
chk("known news type without the company's name -> warns", ex("MP Materials reports quarterly results", { name: "United States Antimony", ticker: "UAMY" }).facts.length === 1 && ex("UAMY reports quarterly results", { ticker: "UAMY" }).facts.length === 0, 0);
chk("no headline -> no explanation", P.explain(P.newsRead({ news: [] })) === null && P.explain(null) === null, 0);
chk("every news type has a text", P.TYPES.every(t => t[0] === "merger" || P.EXPLAIN[t[0]]), 0);
const allTxt = Object.values(P.EXPLAIN).flatMap(e => [e.what, e.move, e.watch]);
chk("every text is Arabic + English", allTxt.every(t => t.length === 2 && /[؀-ۿ]/.test(t[0]) && /^[\x20-\x7e]+$/.test(t[1])), 0);
chk("no buy/sell advice in the texts", !allTxt.some(t => /اشتري|اشتروا|بيع السهم|ادخل|اخرج|\b(you should|buy now|sell now|we recommend)\b/i.test(t.join(" "))), 0);
// the pick, the plan and the rank stay the same; leaving takeover stocks out is a switch, off by default
const gk = Object.assign({}, g0, KN, { news: knop.map(title => ({ title })) });
chk("takeover stock: pick and plan unchanged by default", P.RULES.gainers.skipBuyoutTarget === false && P.gainers(gk).ok === g.ok && JSON.stringify(P.gainers(gk).plan) === JSON.stringify(g.plan), P.gainers(gk).why);
P.RULES.gainers.skipBuyoutTarget = true;
chk("switch on: takeover target is out, FDA stock and the buyer stay", P.gainers(gk).why.includes("buyoutTarget") && P.gainers(g0).ok && !P.gainers(Object.assign({}, gk, { name: "Knutsen NYK", ticker: "KNYK" })).why.includes("buyoutTarget"), P.gainers(gk).why);
P.RULES.gainers.skipBuyoutTarget = false;

// gap candle drawing: which old zones it finds
{ const t0 = Date.UTC(2026, 11, 22, 14, 30), bar = [{ t: t0, o: 10, h: 11, l: 9.5, c: 10.5, v: 1 }];
  const mk = ch => { const d = []; for (let i = 0; i < 60; i++) d.push(["d" + i, 5, 5.2, 4.8, 5.1]); for (const [i, r] of Object.entries(ch)) d[i] = ["d" + i, ...r]; return d; };
  // the days round a swing low sit above it, so it is a real low
  const dip = (at, r) => { const o = {}; for (let k = -3; k <= 3; k++) o[at + k] = [10.4, 10.5, 10.2, 10.3]; o[at] = r; return o; };
  const Z = d => P.gapZones({ bars: bar, daily: d, prevClose: 8 });
  const a = Z(mk(Object.assign(dip(10, [9.9, 10.1, 9.2, 10]), dip(30, [9.8, 10.1, 9.3, 9.9]))));
  chk("gap zones: most recent old support that crosses the candle low", a.sup && a.sup.date === "d30" && a.sup.cross && a.sup.lo === 9.3 && a.sup.hi === 9.8, a.sup);
  const b = Z(mk(dip(20, [9.1, 9.6, 8.7, 9.2])));
  chk("gap zones: none crosses -> the nearest one under it, marked as not crossing", b.sup && b.sup.cross === false && b.sup.hi === 9.1, b.sup);
  const c = Z(mk({ 25: [10.2, 11.5, 4.8, 10.8] }));
  chk("gap zones: old resistance that crosses the candle high", c.res && c.res.cross && c.res.lo === 10.8 && c.res.hi === 11.5, c.res);
  const e = Z(mk({}));
  chk("gap zones: nothing near -> none", e.sup === null && e.res === null, e);
  chk("gap zones: small gap or no data -> null", P.gapZones({ bars: bar, daily: [], prevClose: 9.5 }) === null && P.gapZones(null) === null && Z([]).sup === null, 0); }

console.log(`${checks - bad}/${checks} playbook checks passed`, { gainer: [g.status, g.orHigh, g.orLow, g.plan && [g.plan.entry, g.plan.stop, g.plan.target, g.plan.shares]] });
process.exit(bad ? 1 : 0);
