/* node bh-market.test.js */
const assert = require("assert"), fs = require("fs"), M = require("./bh-market.js");
const at = h => new Date(Date.UTC(2027, 0, 13, 0, 0) + h * 3600e3).toISOString(), ev = (key, h, actual = null) => ({ key, at: at(h), values: [{ m: "yy", u: "%", actual, last: 3 }] });
const now = Date.parse(at(13)), E = [ev("claims", 13.5), ev("cpi", 13.5), ev("ppi", 14.2), ev("retail", 12, 1), ev("jobs", 40), ev("unknown", 13.2), { key: "gdp", at: "x" }];

// كل مفتاح في السيرفر ليه شرح هنا، وكل رقم ليه اسم
const py = fs.readFileSync(__dirname + "/econ_calendar.py", "utf8"), body = py.slice(py.indexOf("RELEASES = {"), py.indexOf("\n}\n"));
const keys = [...body.matchAll(/^ {4}"(\w+)": \[/gm)].map(m => m[1]), vals = [...body.matchAll(/", "(\w+)", "[^"]*"\)/g)].map(m => m[1]);
assert.deepStrictEqual(keys.sort(), Object.keys(M.NEWS).sort());
assert(vals.length >= keys.length && vals.every(v => M.VALUE[v]));
for (const k of keys) { const z = M.NEWS[k]; assert(M.IMPACT[z.imp] && [z.name, z.what, z.effect].every(t => t.length === 2 && t[0] && t[1])); assert(!/اشتري|بيع دلوقتي|\bbuy\b|\bsell\b/i.test([...z.what, ...z.effect].join(" "))); }

// تنبيه الساعة: اللي جوه الساعة بس، والأقوى الأول، واللي فات ميعاده لأ
assert.deepStrictEqual(M.soon(E, now).map(e => e.key), ["cpi", "claims"]);
assert.deepStrictEqual(M.soon(E, Date.parse(at(13.5))).map(e => e.key), ["ppi"]);
assert.deepStrictEqual(M.soon(null, now), []);
assert.deepStrictEqual([M.split(E, now).today.length, M.split(E, now).next.map(e => e.key)], [4, ["jobs"]]);

// سطر المؤشر: من غير رقم مفيش جملة
assert.strictEqual(M.trendLine({ close: 10, ma50: 9, ma200: 8, chg5: 1, chg20: -2 })[1], "above its 50- and 200-day averages · 5 sessions +1.00% · 20 sessions -2.00%");
assert.strictEqual(M.trendLine({ close: 10, ma50: 11, ma200: 8 })[1], "below its 50-day and above its 200-day average");
assert.deepStrictEqual(M.trendLine({ close: 10 }), ["", ""]);

// الخلاصة
const T = (a, b, c, s = "up") => [a, b, c].map(chg => ({ chg, state: s })), en = o => { const s = M.summary(o); return [s.title[1], ...s.lines.map(l => l[1])].join(" "); };
const a = en({ state: "up", vix: 14.8, tiles: T(1, .5, .2), events: E, now, open: true });
assert(/rising market with a positive session/.test(a) && /3 of 3/.test(a) && /14\.8: calm/.test(a) && /Major data is still due today: Inflation \(CPI\)\./.test(a));
assert(/session is down/.test(en({ state: "up", tiles: T(-1, -.5, -.2), events: [], now, open: true })));
assert(/No market-moving data is left/.test(en({ state: "side", tiles: T(1, -1, 0), events: [ev("cpi", 12, 3)], now, open: true })));
const off = en({ state: "up", tiles: T(1, 1, 1), events: [], now, open: false, last: true });
assert(/closed today/.test(off) && /up in the last session/.test(off) && !/left today/.test(off));
assert(/isn't available/.test(en({ state: "up", tiles: T(1, 1, 1), events: null, now, open: true })));
assert(/isn't known/.test(en({ state: null, tiles: [], events: undefined, now })));
console.log("bh-market: all checks passed");
