// node bh-accuracy.test.js — تقييم توقعات الجهاز (bh_data.js) على شكل الشموع المنشور فعلاً
const fs = require("fs"), path = require("path");
let bad = 0;
const is = (a, b, m) => { if (JSON.stringify(a) !== JSON.stringify(b)) { bad++; console.log("FAIL", m, JSON.stringify(a), "!=", JSON.stringify(b)); } };
const bars = [["2026-12-22", 10, 11, 9, 10, 1], ["2026-12-23", 10, 10.5, 9.8, 10.2, 1], ["2026-12-24", 10.2, 12.1, 10, 12, 1]];
let tech = {};
global.window = {};
global.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
global.fetch = async () => ({ ok: true, status: 200, json: async () => tech });
new Function(fs.readFileSync(path.join(__dirname, "bh_data.js"), "utf8"))();
const ask = () => window.BH_ASK('Return {"results":[{"id":"","c1":null}]}\nItems: ' + JSON.stringify([{ id: "x", ticker: "ACME", market: "US", side: "long", from: "2026-12-22", target: 12, stop: 9 }]));
(async () => {
  tech = { bars };
  is((await ask()).results, [{ id: "x", c1: 10.2, c5: null, c20: null, first: "target" }], "published array bars are read");
  tech = { bars, dataSession: { date: "2026-12-24", phase: "open" } };
  is((await ask()).results[0].first, null, "a session still open is not evaluated");
  if (bad) process.exit(1);
  console.log("bh-accuracy: ok");
})();
