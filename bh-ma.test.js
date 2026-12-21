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

console.log(n + " tests passed");
