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
const gb = D.parseBars(session(14, [5.9, 6.1, 6.0], 9000)); const t3 = gb[2].t + 300;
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

// a 15m range wider than 15% -> no trade
const wide = [5.0, 6.2, 5.6, 6.3];
chk("stop farther than 15% -> out", P.orb(D.parseBars(session(14, wide, 9000))).status === "stopTooWide", P.orb(D.parseBars(session(14, wide, 9000))));

chk("gainer without news -> out", P.gainers(Object.assign({}, g0, { news: [] })).why.includes("noNews"), 0);
chk("gainer with offering -> out", P.gainers(Object.assign({}, g0, { news: [{ title: "Acme announces $5M registered direct offering" }] })).why.some(w => w.startsWith("badNews")), 0);
chk("gap 6% -> out", P.gainers(Object.assign({}, g0, { prePrice: 5.3 })).why.includes("gapSmall"), 0);
chk("before the open -> watch list", P.gainers(Object.assign({}, g0, { session: "pre" })).status === "waitOpen", 0);
const rk = P.gainersRank([nb, g, w]);
chk("rank: bought / pending before out", rk[0].ok && !rk[2].ok, rk.map(r => r.status));

console.log(`${checks - bad}/${checks} playbook checks passed`, { gainer: [g.status, g.orHigh, g.orLow, g.plan && [g.plan.entry, g.plan.stop, g.plan.target, g.plan.shares]] });
process.exit(bad ? 1 : 0);
