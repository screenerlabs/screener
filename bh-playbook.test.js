/* node bh-playbook.test.js     -> checks the Gainers / Losers playbook on hand-made bars */
const P = require("./bh-playbook.js"), D = require("./bh-day.js");
let bad = 0, checks = 0;
const chk = (name, ok, info) => { checks++; if (!ok) { bad++; console.log("FAIL", name, JSON.stringify(info)); } };

/* ---------- news ---------- */
const nr = t => P.newsRead({ news: [{ title: t }] });
chk("fda -> high", nr("Acme receives FDA approval for its lead drug").main.type === "fda" && nr("Acme receives FDA approval").impact === "high", nr("Acme receives FDA approval"));
chk("contract -> medium", nr("Acme wins $40M contract with the Navy").main.type === "contract" && nr("Acme wins $40M contract with the Navy").impact === "medium", 0);
chk("offering kills both", nr("Acme prices $10M registered direct offering").killGainers.includes("offering") && nr("Acme prices $10M registered direct offering").killLosers.includes("offering"), 0);
chk("lawsuit kills Losers only", nr("Class action lawsuit filed against Acme").killLosers.includes("legal") && !nr("Class action lawsuit filed against Acme").killGainers.length, 0);
chk("S-3 filing = offering", P.newsRead({ news: [], filings: [{ form: "S-3", filed: new Date().toISOString().slice(0, 10) }] }).killGainers.includes("offering"), 0);
chk("no news", P.newsRead({ news: [] }).hasNews === false && P.newsRead({}).impact === "none", 0);

/* ---------- target: first resistance with R:R >= 2, 5m first, farther is fine ---------- */
const Z = { "5m": { res: [{ lo: 10.3, hi: 10.4 }] }, "30m": { res: [{ lo: 10.5, hi: 10.6 }, { lo: 11.2, hi: 11.3 }] }, "1h": { res: [] }, D: { res: [{ lo: 12, hi: 12.5 }] } };
let t = P.target(10, 9.5, Z, []);
chk("skips 10.3 / 10.5 (< 1:2), takes 11.2 on 30m", t && t.target === 11.2 && t.frame === "30m" && t.rr >= 2, t);
chk("no 1:2 anywhere -> null", P.target(10, 9, { "5m": { res: [{ lo: 11, hi: 11.1 }] } }, []) === null, 0);
t = P.target(10, 9.8, Z, [{ p: 10.45 }]);
chk("5m level wins when it gives 1:2", t && t.frame === "5m" && t.target === 10.45, t);

/* ---------- plan: 500$, loss capped at 25$ ---------- */
const bp = P.buildPlan(10, { level: 10, bottom: 9.6 }, Z, []);
chk("plan ok", bp.status === "ok" && bp.plan.shares <= 50 && bp.plan.shares * (bp.plan.entry - bp.plan.stop) <= 25 + 1e-9 && bp.plan.rrPrice >= 2, bp);
chk("stop too wide -> no plan", P.buildPlan(10, { level: 10, bottom: 9 }, Z, []).status === "stopTooWide", 0);

/* ---------- hand-made 5-minute sessions ---------- */
const ny0 = Date.UTC(2026, 11, 7, 14, 30);              // Mon 7 Dec 2026 09:30 New York (UTC-5)
const day = k => ny0 + k * 864e5;
function session(k, path, vol) { return path.map((c, i) => { const o = i ? path[i - 1] : c; return [(day(k) + i * 3e5) / 1000, o, Math.max(o, c) * 1.002, Math.min(o, c) * 0.998, c, vol]; }); }
const quiet = [];
for (let k = 0; k < 10; k++) if (new Date(day(k)).getUTCDay() % 6) quiet.push(...session(k, Array.from({ length: 78 }, (_, i) => 5 + 0.02 * Math.sin(i / 5)), 1000));
const daily = Array.from({ length: 40 }, (_, i) => [`2026-10-${String(1 + (i % 28)).padStart(2, "0")}`, 5, 5.1, 4.9, 5, 400000]).map((r, i) => { r[0] = new Date(Date.UTC(2026, 9, 1) + i * 864e5).toISOString().slice(0, 10); return r; });

// GAINERS: gap to 5.8 before the open, pull back to a level that is both a pivot and VWAP, then 1:2 room above
const gPath = [5.9, 6.3, 6.6, 6.5, 6.3, 6.15, 6.1, 6.15, 6.3, 6.45, 6.55, 6.4, 6.25, 6.15, 6.2];
const gToday = session(10 + 4, gPath, 9000);      // Fri 11 Dec is k=4; use a later Monday-like day that is a weekday
const g0 = { prevClose: 5.0, prePrice: 5.8, preHigh: 5.95, daily, news: [{ title: "Acme receives FDA approval for its lead drug" }], bars5m: quiet.concat(gToday) };
const g = P.gainers(g0);
chk("gainer picked (gap 16%, FDA news)", g.ok && g.gap === 16 && g.news.main.type === "fda", g.why);
chk("gainer: burst seen", g.rvol >= 5, g.rvol);
chk("gainer: support has 2+ kinds or is reported missing", (g.support && g.support.n >= 2) || g.status === "noConfluence", [g.status, g.supportCands]);
if (g.plan) chk("gainer plan: limit at support, 1:2+, frame named", g.order === "buyLimit" && g.plan.rrPrice >= 2 && !!g.plan.frame && g.plan.shares * (g.plan.entry - g.plan.stop) <= 25 + 1e-9, g.plan);
chk("gainer without news -> out", P.gainers(Object.assign({}, g0, { news: [] })).why.includes("noNews"), 0);
chk("gainer with offering -> out", P.gainers(Object.assign({}, g0, { news: [{ title: "Acme announces $5M registered direct offering" }] })).why.some(w => w.startsWith("badNews")), 0);
chk("gap 6% -> out", P.gainers(Object.assign({}, g0, { prePrice: 5.3 })).why.includes("gapSmall"), 0);
chk("before the open -> watch list", P.gainers(Object.assign({}, g0, { session: "pre" })).status === "waitOpen", 0);

// LOSERS: down 14%, falls to a level, then a green bar closes above the previous high on it
const lPath = [4.6, 4.5, 4.4, 4.35, 4.3, 4.32, 4.4, 4.38, 4.33, 4.3, 4.31, 4.29, 4.3, 4.42];
const lToday = session(14, lPath, 9000);
const l0 = { prevClose: 5.0, daily, news: [], bars5m: quiet.concat(lToday) };
const l = P.losers(l0);
chk("loser picked (down 11.6%, no news is fine)", l.ok && l.chg <= -10, [l.why, l.chg]);
chk("loser: never a buy before the bounce is confirmed", !l.plan || (l.bounce && l.bounce.ok), l.bounce);
chk("loser with a fraud probe -> out", P.losers(Object.assign({}, l0, { news: [{ title: "SEC opens fraud investigation into Acme" }] })).why.some(w => w.startsWith("badNews")), 0);
chk("loser down 4% -> out", P.losers(Object.assign({}, l0, { prevClose: 4.6 })).why.includes("dropSmall"), 0);
const falling = session(14, [4.6, 4.5, 4.4, 4.3, 4.2, 4.1], 9000);
const bc = P.bounceConfirmed(D.parseBars(falling), 4.3);
chk("still falling -> no bounce", bc.ok === false, bc);
const turned = session(14, [4.6, 4.5, 4.4, 4.31, 4.3, 4.45], 9000);
chk("touch + close above the previous high -> bounce", P.bounceConfirmed(D.parseBars(turned), 4.3).ok === true, P.bounceConfirmed(D.parseBars(turned), 4.3));

console.log(`${checks - bad}/${checks} playbook checks passed`, { gainer: [g.status, g.support && g.support.kinds, g.plan && [g.plan.entry, g.plan.stop, g.plan.target, g.plan.frame, g.plan.shares]], loser: [l.status, l.support && l.support.kinds, l.plan && [l.plan.entry, l.plan.stop, l.plan.target, l.plan.frame, l.plan.shares]] });
process.exit(bad ? 1 : 0);
