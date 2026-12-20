/* node bh-rules.test.js fixture.json  -> compares bh-rules.js with the Python backtest output (fixture made by make_fixture.py) */
const R = require("./bh-rules.js"), fs = require("fs");
const fx = JSON.parse(fs.readFileSync(process.argv[2] || "fixture.json", "utf8"));
let bad = 0, checks = 0;
const eq = (a, b, tol = 1e-9) => (a == null && b == null) || (a != null && b != null && Math.abs(a - b) <= tol * Math.max(1, Math.abs(b)));
const chk = (name, ok, info) => { checks++; if (!ok) { bad++; if (bad < 30) console.log("FAIL", name, JSON.stringify(info)); } };
const st = fx.stocks.map(s => ({ t: s.t, bars: s.bars, sector20d: s.sector20d, fin: s.fin, dilution: s.fin.dil, exp: s.exp }));
R.scoreUniverse(st, { spy20d: fx.spy20d });
for (const s of st) {
  const x = s.x, e = s.exp;
  chk(s.t + " univ", x.univ === e.univ, [x.univ, e.univ]);
  if (!e.univ) continue;
  chk(s.t + " fin", eq(x.fin, e.fin), [x.fin, e.fin]);
  chk(s.t + " atrPct", eq(x.atrPct, e.atrp, 1e-7), [x.atrPct, e.atrp]);
  chk(s.t + " hi52", eq(x.hi52, e.hi52), [x.hi52, e.hi52]);
  chk(s.t + " near", (x.near ? 1 : 0) === e.near, [x.near, e.near]);
  chk(s.t + " sup", eq(x.sup, e.sup), [x.sup, e.sup]);
  chk(s.t + " spike", x.spike === e.spike, [x.spike, e.spike]);
  chk(s.t + " newScore", eq(x.newScoreRaw, e.new, 1e-9), [x.newScoreRaw, e.new]);
  chk(s.t + " newRank", eq(x.newRank, e.rank), [x.newRank, e.rank]);
  chk(s.t + " grade", (x.grade === "A") === e.A && (x.grade === "A" || x.grade === "B") === e.B, [x.grade, e.A, e.B, x.gradeWhy]);
}
for (const q of fx.sim) {
  const s = fx.stocks.find(y => y.t === q.t);
  const after = s.bars.filter(b => b[0] > q.signalDate);
  if (q.ret == null) continue;
  const plan = { stop: 1 - 2 * q.atr, target: 1 + 4 * q.atr };   // الخطة المنشورة: 2 ATR ستوب و4 ATR هدف من سعر الإشارة
  const z = R.paperStep(R.paperFromSignal({ t: q.t, x: { atr: q.atr, price: 1, grade: "A" } }, q.signalDate, { plan }), after);
  chk(q.t + " sim ret", eq(z.exit / z.entry - 1, q.ret, 1e-9), [z.exit / z.entry - 1, q.ret, z.closeWhy, q.kind]);
  chk(q.t + " sim days", z.days === q.days && (z.closeWhy === "target" ? 1 : z.closeWhy === "stop" ? -1 : 0) === q.kind, [z.days, q.days, z.closeWhy, q.kind]);
}
// unit checks
chk("rank ties", JSON.stringify(R.pctRanks([1, 2, 2, null, 3])) === JSON.stringify([0.25, 0.625, 0.625, null, 1]), R.pctRanks([1, 2, 2, null, 3]));
chk("half even", R.roundHalfEven(72.5) === 72 && R.roundHalfEven(73.5) === 74, 0);
const p = R.plan(10, 0.5, { capital: 10000, riskPct: 1, target: 12 });   // الهدف بقى من السيرفر، مش 4 ATR
chk("plan", p.stop === 9 && p.target === 12 && Math.abs(p.rr - 2) < 1e-9 && p.maxDays === 20 && p.size.shares === 100, p);
chk("plan needs a target", R.plan(10, 0.5, { capital: 10000, riskPct: 1 }) === null, 0);
chk("plan 2% floor", Math.abs(R.plan(10, 0.01, { target: 12 }).stop - 9.8) < 1e-9, R.plan(10, 0.01, { target: 12 }));
const g = { x: { fin: null, univ: true, near: true, newRank: .99, spike: false } }; R.gradeBuy(g);
chk("no fin -> no A/B", R.gradeBuy(g) === "C" && g.x.gradeWhy.includes("noFin"), g.x.gradeWhy);
const n = { x: { fin: 70, univ: true, near: true, newRank: .95 }, newsNegative: true };
chk("neg news -> C", R.gradeBuy(n) === "C", n.x.gradeWhy);
const top = R.pickTop(st, 12);
chk("pickTop 12, no spikes", top.length === 12 && top.every(s => !s.x.spike && s.x.newScore != null), top.map(s => s.t));
const counts = { A: st.filter(s => s.x.grade === "A").length, B: st.filter(s => s.x.grade === "B").length, near: st.filter(s => s.x.near && s.x.univ).length };
console.log(`${checks - bad}/${checks} checks passed`, counts);
process.exit(bad ? 1 : 0);
