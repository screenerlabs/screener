const assert = require("assert");
const MA = require("./bh-ma.js");
let n = 0;
const t = (name, fn) => { fn(); n++; console.log("ok  " + name); };

const row = (o) => Object.assign({ price: 10, dollar20: 2e8, relVolume: 1.5, changePct: 5, grade: "C", plan: null }, o);

t("C with a plan shows in Most Active and not in Gainers", () => {
  const c = row({ ticker: "CCC", grade: "C", plan: { stop: 9, target: 12 } });
  assert.deepStrictEqual(MA.rows([c]).map(r => r.ticker), ["CCC"]);
  assert.strictEqual(MA.inGainers(c), false);
});

t("A/B shows in both", () => {
  const a = row({ ticker: "AAA", grade: "A" });
  assert.deepStrictEqual(MA.rows([a]).map(r => r.ticker), ["AAA"]);
  assert.strictEqual(MA.inGainers(a), true);
});

t("a slow name is out of Most Active", () => {
  assert.strictEqual(MA.eligible(row({ changePct: 1.2 })), false);
  assert.deepStrictEqual(MA.gaps(row({ changePct: 1.2 })), ["move"]);
});

t("thin traded value is out", () => {
  assert.deepStrictEqual(MA.gaps(row({ dollar20: 5e7 })), ["dollar"]);
});

t("top N is ordered by traded value", () => {
  const list = [row({ ticker: "LOW", dollar20: 1.6e8 }), row({ ticker: "HIGH", dollar20: 9e8 }), row({ ticker: "MID", dollar20: 4e8 })];
  assert.deepStrictEqual(MA.rows(list).map(r => r.ticker), ["HIGH", "MID", "LOW"]);
  assert.deepStrictEqual(MA.rows(list, 2).map(r => r.ticker), ["HIGH", "MID"]);
});

t("one list from both rankings, each row tagged with where it came from", () => {
  const list = [
    row({ ticker: "STEADY", price: 10, volume: 1e7, dollar20: 9e8 }),    // 100M today
    row({ ticker: "SUDDEN", price: 10, volume: 5e7, dollar20: 4e7 }),    // 500M today
    row({ ticker: "BOTH", price: 10, volume: 3e7, dollar20: 2e8 }),      // 300M today
    row({ ticker: "THIN", price: 10, volume: 1e7, dollar20: 4e7 })];
  assert.deepStrictEqual(MA.rows(list).map(r => [r.ticker, r.maTag]), [["SUDDEN", "today"], ["BOTH", "both"], ["STEADY", "avg"]]);
  assert.strictEqual("maTag" in list[0], false);
});

t("each ranking keeps its own top N", () => {
  const list = [
    row({ ticker: "A1", volume: 1.6e7, dollar20: 9e8 }), row({ ticker: "A2", volume: 1.7e7, dollar20: 8e8 }),
    row({ ticker: "T1", volume: 9e7, dollar20: 1.6e8 }), row({ ticker: "T2", volume: 8e7, dollar20: 1.7e8 })];
  assert.deepStrictEqual(MA.rows(list, 1).map(r => [r.ticker, r.maTag]), [["T1", "today"], ["A1", "avg"]]);
});

t("no session volume: today's value is null, not zero, and the average still ranks", () => {
  const s = row({ ticker: "PRE", volume: null });
  assert.strictEqual(MA.dollarToday(s), null);
  assert.deepStrictEqual(MA.rows([s]).map(r => r.maTag), ["avg"]);
});

/* ---------- قراءة الكارت من صف البايلود المنشور ---------- */
const ROW = {
  ticker: "OHI", name: "Omega Healthcare", price: 48.0, changePct: 0.52, relVolume: 0.6,
  dollar20: 93146625.6, atr: 0.8886, atrPct: 1.8512, hi52: 0.9162, sma50: 47.03, fin: 93,
  levels: { dS: [[46.89, 16], [45.11, 16], [43.1, 7]], dR: [[49.39, 7], [52.39, 1]], wS: [], wR: [] },
  plan: { entry: 48.0, stop: 46.2229, target: 52.39, rr: 2.47, maxDays: 20, riskBudget: 50.0,
    size: { shares: 10.4167, risk: 18.51, capital: 500.0, est_round_trip_cost: 1.7 } },
  nextEarnings: "2027-02-03"
};

t("المستويات: دعم ومقاومة مرتبين، وأقرب مستوى على كل ناحية", () => {
  const lv = MA.levels(ROW);
  assert.strictEqual(lv.count, 5);
  assert.deepStrictEqual(lv.sup.map(x => x.v), [46.89, 45.11, 43.1]);
  assert.deepStrictEqual(lv.res.map(x => x.v), [49.39, 52.39]);
  assert.strictEqual(lv.nearestSup.v, 46.89);
  assert.strictEqual(lv.nearestRes.v, 49.39);
  assert.strictEqual(lv.sup[0].touches, 16);
  assert.strictEqual(lv.sup[0].tf, "1d");
});

t("المستويات: صف مفيهوش مستويات بيرجع صفر — الكارت بيكتب غير متاح", () => {
  const lv = MA.levels({ price: 10, levels: { dS: [], dR: [], wS: [], wR: [] } });
  assert.strictEqual(lv.count, 0);
  assert.strictEqual(lv.nearestSup, null);
  assert.strictEqual(MA.levels({}).count, 0);
});

t("الخطة: الستوب والهدف من الصف، والحجم على خسارة 25$ وبحد 500$", () => {
  const p = MA.plan(ROW);
  assert.strictEqual(p.entry, 48.0);
  assert.strictEqual(p.stop, 46.2229);
  assert.strictEqual(p.target, 52.39);
  assert.strictEqual(p.shares, 11);
  assert.strictEqual(p.rr, 2.47);
  assert.ok(Math.abs(p.loss - 19.55) < 0.01, "الخسارة");
  assert.ok(Math.abs(p.profit - 48.29) < 0.05, "المكسب " + p.profit);
  assert.ok(Math.abs(p.stopPct - 3.7) < 0.02, "نسبة الستوب");
  assert.ok(Math.abs(p.targetPct - 9.15) < 0.02, "نسبة الهدف");
  assert.strictEqual(MA.plan({ plan: null }), null);
  assert.strictEqual(MA.plan({}), null);
});

t("سعر دخول مختلف بيغيّر الحجم بس — الستوب والهدف بتوع الملف", () => {
  const p = MA.sizeAt(ROW, 60);
  assert.strictEqual(p.entry, 60);
  assert.strictEqual(p.stop, 46.2229);
  assert.strictEqual(p.target, 52.39);
  assert.ok(p.shares < 11, "الحجم لازم يقل لما الدخول يبعد عن الستوب");
  assert.ok(p.shares === 2 && Math.abs(p.loss - 27.55) < 0.01, "الخسارة على سقف المخاطرة " + p.loss);
  /* دخول تحت الستوب = مفيش صفقة منطقية: بترجع خطة الملف زي ما هي */
  assert.strictEqual(MA.sizeAt(ROW, 40).entry, 48.0);
});

t("خسارة 25$ لأعلى سهم صحيح: ستوب قريب = 500$، ستوب أبعد = صفقة أصغر، وستوب أبعد من 25% = الستوب بعيد", () => {
  /* ملف قديم مكتوب فيه حجم 500$ ومخاطرة 50$: الصفحة بتحسب الحجم بالقاعدة الجديدة */
  const at = stop => ({ price: 100, maPlan: { entry: 100, stop, target: 200, rr: 9, riskBudget: 50, size: { shares: 5, risk: 5 * (100 - stop), capital: 500 } } });
  const got = stop => { const p = MA.plan(at(stop)); return p && [p.shares, p.capital, p.loss, p.cut]; };
  assert.deepStrictEqual(got(98), [5, 500, 10, false]);
  assert.deepStrictEqual(got(95), [5, 500, 25, false]);
  assert.deepStrictEqual(got(90), [3, 300, 30, true]);
  assert.deepStrictEqual(got(75), [1, 100, 25, true]);
  assert.strictEqual(got(74), null);
  const why = s => { const z = MA.noSize(s); return z && [z.why, z.stop, z.pct]; };
  assert.deepStrictEqual(why(at(74)), ["far", 74, 26]);
  assert.strictEqual(why(at(75)), null);
  /* سهم غالي: سهم كامل بيعدي 50$ خسارة أو 1000$ = مفيش خطة، وتحتهم سهم واحد */
  const px = (entry, stop) => ({ maPlan: { entry, stop, target: entry * 2 } });
  assert.deepStrictEqual([MA.plan(px(900, 880)).shares, MA.plan(px(900, 880)).loss], [1, 20]);
  assert.deepStrictEqual([MA.plan(px(900, 840)), why(px(900, 840))[0]], [null, "big"]);
  assert.strictEqual(why(px(1200, 1190))[0], "big");
  for (let k = 1; k < 250; k++) { const p = MA.plan({ maPlan: { entry: 37.31, stop: 37.31 * (1 - k / 1000), target: 99 } }); const one = p.shares - 1, d = p.entry - p.stop; assert.ok(Number.isInteger(p.shares) && one * d <= 25.001 && one * p.entry <= 500.001 && p.loss <= 50, k + " " + p.loss + " " + p.capital); }
  /* الملف الجديد: maPlan فاضية، والسبب من المستويات اليومية */
  assert.deepStrictEqual(why({ price: 100, maPlan: null, levels: { dS: [[60, 1], [70, 2]], wS: [[95, 1]] } }), ["far", 70, 30]);
  assert.strictEqual(why({ price: 100, maPlan: null, levels: { dS: [[96, 1]] } }), null);
  assert.strictEqual(why({ price: 100, maPlan: null }), null);
  /* السهم فاضل في القايمة في كل الحالات */
  assert.strictEqual(MA.rows([row(Object.assign({ ticker: "FAR" }, at(74)))]).length, 1);
});

t("القراءات: المتوسطات والـ52 أسبوع والـATR من الصف", () => {
  const rd = MA.readings(ROW);
  assert.ok(Math.abs(rd.vsSma50Pct - 2.06) < 0.02, "فوق متوسط 50");
  assert.ok(Math.abs(rd.off52HighPct - 8.38) < 0.02, "بعيد عن أعلى 52");
  assert.strictEqual(rd.atrPct, 1.8512);
  const empty = MA.readings({ price: 10 });
  assert.strictEqual(empty.vsSma50Pct, null);
  assert.strictEqual(empty.off52HighPct, null);
  assert.strictEqual(empty.atrPct, null);
});

t("نتايج الشركة الجاية: التاريخ من السيرفر والعدد محسوب منه", () => {
  const e = MA.earnings(ROW, "2026-12-21");
  assert.strictEqual(e.date, "2027-02-03");
  assert.strictEqual(e.days, 44);
  assert.deepStrictEqual(MA.earnings({}, "2026-12-21"), { date: null, days: null });
  assert.deepStrictEqual(MA.earnings({ nextEarnings: "مش تاريخ" }, "2026-12-21"), { date: null, days: null });
});

console.log(n + " tests passed");
