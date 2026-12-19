/* node bh-adv.test.js adv_fixture.json -> compares bh-adv.js with the Python backtest (tweak_fix.py) on 90 stocks, 2019-2026 */
const A = require("./bh-adv.js"), fs = require("fs");
const fx = JSON.parse(fs.readFileSync(process.argv[2] || "adv_fixture.json", "utf8"));
let bad = 0, checks = 0;
const chk = (name, ok, info) => { checks++; if (!ok) { bad++; if (bad < 30) console.log("FAIL", name, JSON.stringify(info)); } };
const near = (a, b, tol = 1e-6) => Math.abs(a - b) <= tol * Math.max(1, Math.abs(b));
// 1) signals, day by day (from 2019-01-02; insider signals up to the end of the insider data)
for (const s of fx.stocks) {
  const sig = A.signals(s).filter(g => g.date >= "2019-01-02");
  const e = sig.filter(g => g.type === "earn").map(g => g.date), i = sig.filter(g => g.type === "insider" && g.date <= fx.insEnd).map(g => g.date);
  const ee = s.exp.earn.filter(d => d >= "2019-01-02"), ei = s.exp.ins.filter(d => d >= "2019-01-02" && d <= fx.insEnd);
  chk(s.t + " earn signals", JSON.stringify(e) === JSON.stringify(ee), { js: e.filter(d => !ee.includes(d)), py: ee.filter(d => !e.includes(d)) });
  chk(s.t + " insider signals", JSON.stringify(i) === JSON.stringify(ei), { js: i.filter(d => !ei.includes(d)), py: ei.filter(d => !i.includes(d)) });
}
// 2) the whole portfolio: same trades, same order, same P/L
const ins = fx.stocks.map(s => Object.assign({}, s, { insiderBuys: s.insiderBuys.filter(r => r.filed <= fx.insEnd) }));
const T = A.simulate(ins);
chk("trade count", T.length === fx.trades.length, [T.length, fx.trades.length]);
const key = z => [z.t, z.entryDate, z.exitDate].join("|");
const pk = new Map(fx.trades.map(z => [key(z), z]));
for (const z of T) {
  const q = pk.get(key(z));
  chk("trade " + key(z), !!q && near(z.entry, q.entry) && near(z.exit, q.exit) && z.shares === q.shares && near(z.pnl, q.pnl, 1e-6) && z.why === q.why, [z, q]);
}
const sum = a => a.reduce((x, z) => x + z.pnl, 0);
chk("total P/L", near(sum(T), sum(fx.trades), 1e-6), [sum(T), sum(fx.trades)]);
// 3) unit checks
const p = A.plan(4); chk("plan $4", p.shares === 125 && near(p.stop, 3.8) && p.maxDays === 20, p);
chk("IBKR min fee", near(A.feeSide(10, 10), 0.35 + 0.03), A.feeSide(10, 10));
chk("IBKR 1% cap", near(A.feeSide(1000, 0.2), 2 + 3), A.feeSide(1000, 0.2));
const bars = [["2026-01-02", 10, 10.5, 9.8, 10, 1e6]].concat(Array.from({ length: 21 }, (_, k) => [`2026-01-${String(k + 5).padStart(2, "0")}`, 10, 10.6, 9.6, 10.2, 1e6]));
let z = A.paperFromSignal({ t: "X", type: "earn", date: "2026-01-02", price: 10, r2: .12 });
z = A.paperStep(z, [["2026-01-05", 10, 10.3, 9.4, 9.9, 1e6]].concat(bars.slice(2)));
chk("paper stop on entry day", z.status === "closed" && z.closeWhy === "stop" && near(z.exit, 9.5) && z.days === 1 && z.shares === 50, z);
const bars2 = bars.map((b, k) => k ? [b[0], 10, 10.6, 9.9, 10.2, 1e6] : b);
z = A.paperStep(A.paperFromSignal({ t: "X", type: "insider", date: "2026-01-02", price: 10, owners: 2, value: 2e5 }), bars2.slice(1));
chk("paper time exit after 20 sessions", z.status === "closed" && z.closeWhy === "time" && z.days === 20 && near(z.exit, 10.2), z);
chk("free slots", A.freeSlots([{ strat: "advanced", status: "open" }, { strat: "simple", status: "open" }]) === 1, 0);
const sub = A.parseSubmissions({ filings: { recent: { form: ["8-K", "424B5", "4", "8-K"], filingDate: ["2026-05-01", "2026-04-01", "2026-04-02", "2026-03-01"], items: ["2.02,9.01", "", "", "7.01"], accessionNumber: ["a", "b", "c", "d"], primaryDocument: ["", "", "x.xml", ""] } } });
chk("parseSubmissions", JSON.stringify(sub.earnFilings) === '["2026-05-01"]' && sub.offerings.length === 1 && sub.form4.length === 1, sub);
const f4 = A.parseForm4(`<ownershipDocument><reportingOwner><reportingOwnerId><rptOwnerCik>0001</rptOwnerCik></reportingOwnerId><reportingOwnerRelationship><isDirector>1</isDirector></reportingOwnerRelationship></reportingOwner><nonDerivativeTable><nonDerivativeTransaction><transactionCoding><transactionCode>P</transactionCode></transactionCoding><transactionAmounts><transactionShares><value>1000</value></transactionShares><transactionPricePerShare><value>5.5</value></transactionPricePerShare><transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode></transactionAmounts></nonDerivativeTransaction></nonDerivativeTable></ownershipDocument>`, "2026-05-02");
chk("parseForm4", f4 && f4.owner === "0001" && f4.officerOrDirector && f4.value === 5500, f4);
console.log(`${checks - bad}/${checks} checks passed · trades JS ${T.length} / Python ${fx.trades.length} · P/L JS ${sum(T).toFixed(2)} / Python ${sum(fx.trades).toFixed(2)}`);
process.exit(bad ? 1 : 0);
