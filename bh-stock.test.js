// node bh-stock.test.js — مسار /stock في الـWorker (خانة «حلّل» في Gainers وMost Active)، من غير شبكة
const fs = require("fs"), os = require("os"), path = require("path"), { execFileSync } = require("child_process"), { pathToFileURL } = require("url");
let ok = 0, bad = 0;
const is = (c, m) => { if (c) ok++; else { bad++; console.log("FAIL", m); } };
const committed = fs.readFileSync(path.join(__dirname, "worker/worker-bundle.js"), "utf8");
execFileSync(process.execPath, [path.join(__dirname, "worker/build-worker.mjs")], { stdio: "ignore" });
is(fs.readFileSync(path.join(__dirname, "worker/worker-bundle.js"), "utf8") === committed, "worker-bundle.js is built from worker.js (npm run build:worker)");

const DAY = Date.UTC(2026, 11, 22) / 1000, at = (h, m) => DAY + (h + 5) * 3600 + m * 60;      // الثلاثاء 22 ديسمبر 2026، بتوقيت نيويورك
const bar = (ts, c) => [ts, c - 0.02, c + 0.05, c - 0.05, c, 1000];
const chart = (meta, rows) => ({ chart: { result: [{ meta, timestamp: rows.map(r => r[0]), indicators: { quote: [{ open: rows.map(r => r[1]), high: rows.map(r => r[2]), low: rows.map(r => r[3]), close: rows.map(r => r[4]), volume: rows.map(r => r[5]) }] } }] } });
const pre = [bar(at(8, 0), 2.4), bar(at(9, 0), 2.6)], reg = [bar(at(9, 30), 2.5), bar(at(9, 35), 2.55), bar(at(9, 40), 2.7)];
const daily = [bar(DAY - 4 * 86400 + 52200, 2.0), bar(DAY - 86400 + 52200, 2.2), bar(DAY + 52200, 2.7)];
const head = (title, h, m) => ({ title, providerPublishTime: at(h, m), publisher: "P", link: "https://x.test/" + h });

let S;                                                   // السيناريو الحالي
const reply = (b, s) => new Response(JSON.stringify(b), { status: s || 200 });
globalThis.fetch = async u => {
  u = String(u);
  if (u.includes("/v8/finance/chart/")) {
    if (S.none) return reply({}, 404);
    const meta = Object.assign({ currency: "USD", instrumentType: "EQUITY", longName: "Acme Mining Corp", regularMarketPrice: S.last, regularMarketTime: S.lastAt, chartPreviousClose: 2.2 }, S.meta);
    return reply(chart(meta, u.includes("interval=1d") ? daily : u.includes("range=15d") ? S.b5 : S.day));
  }
  if (u.includes("/v1/finance/search")) return S.newsDown ? reply({}, 500) : reply({ news: [head("Sector rallies on metals", 9, 20), head("Acme Mining wins contract", 8, 10)] });
  if (u.includes("instnews")) return S.newsDown ? reply({}, 500) : reply({ items: [{ title: "Acme Mining Wins Contract!", published: new Date(at(8, 5) * 1000).toISOString(), source: "W", link: "https://w.test" }, { title: "Acme Mining Announces $10 Million Registered Direct Offering", published: new Date((at(8, 5) - 12 * 86400) * 1000).toISOString(), source: "W", link: "https://w.test/o" }] });
  if (u.includes("cik.json")) return S.cikDown ? reply({}, 404) : reply({ ciks: { ACME: 77 } });
  if (u.includes("data/api/filings.json")) return S.feed || S.market ? reply({ stocks: S.feed ? { ACME: S.feed } : {}, market: S.market }) : reply({}, 404);
  if (u.includes("data.sec.gov") && S.secDown) return reply({}, 403);
  if (u.includes("company_tickers")) return reply({}, 403);
  if (u.includes("data.sec.gov/submissions/CIK0000000077")) return reply({ filings: { recent: { form: ["424B5"], filingDate: ["2026-12-21"], acceptanceDateTime: [null], items: [""] } } });
  throw new Error("unexpected " + u);
};
globalThis.caches = { default: { match: async () => null, put: async () => {} } };

(async () => {
  const f = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "bh-")), "w.mjs");
  const load = async tag => { fs.writeFileSync(f, committed); return (await import(pathToFileURL(f).href + "?" + tag)).default; };   // نسخة جديدة: قايمة الـCIK بتتحفظ جوه الموديول
  const get = async (w, now) => {
    const real = Date.now; Date.now = () => now * 1000;
    try { return await (await w.fetch(new Request("https://w.test/stock?t=ACME", { headers: { origin: "https://screenerlabs.github.io" } }), {})).json(); } finally { Date.now = real; }
  };
  const w = await load("a");

  S = { day: pre.concat(reg), b5: reg, last: 2.7, lastAt: at(9, 41) };
  let j = await get(w, at(9, 42)), s = j.stocks[0];
  is(j.ok && s.session === "open" && s.price === 2.7, "open: live price");
  is(s.prevClose === 2.2 && Math.abs(s.changePct - 22.727) < 0.01, "change is against yesterday's close, not today's bar");
  is(s.open === 2.48 && s.prePrice === undefined, "open: same fields as a Gainers row (no pre-market price)");
  is(s.daily.length === 2 && s.daily[1][0] === "2026-12-21", "daily bars end yesterday");
  is(s.dailyOld.length === 2 && s.dailyOld[0][0] === "2026-12-18", "the longer daily history for the gap-candle drawing");
  is(s.news.length === 2 && s.news[0].title.startsWith("Acme Mining"), "the company's own news first, duplicates merged");
  is(s.filings.length === 1 && !j.missing.length, "filings through the published CIK map");

  is(s.offerNews.length === 1 && /Registered Direct/.test(s.offerNews[0].title), "a 12-day-old offering headline is kept apart from the latest news");
  is(s.filingsAt === null, "live filings carry no scan time");
  const off = [{ form: "S-1", filed: "2026-12-20", accepted: null, items: "" }], iso = t => new Date(t * 1000).toISOString();
  S = { day: pre.concat(reg), b5: reg, last: 2.7, lastAt: at(9, 41), secDown: true, feed: { at: iso(at(8, 30)), rows: off } };
  j = await get(w, at(9, 42)); s = j.stocks[0];
  is(s.filings.length === 1 && s.filings[0].form === "S-1" && s.filingsAt === iso(at(8, 30)) && !j.missing.includes("filings"), "SEC refuses: the scheduled scan's filings, with their time");
  S.feed = { at: iso(at(8, 30) - 5 * 86400), rows: off };
  j = await get(w, at(9, 42));
  is(j.missing.includes("filings") && !j.stocks[0].filings.length, "a five-day-old reading is not used");
  S.feed = null; S.market = { at: iso(at(9, 7)), byCik: { 77: [["424B5", "2026-12-22", ""]] } };
  j = await get(w, at(9, 42)); s = j.stocks[0];
  is(s.filings[0].form === "424B5" && s.filingsAt === iso(at(9, 7)) && !j.missing.includes("filings"), "a stock the scan never covers: offering forms from the whole-market index");
  S.market.byCik = {};
  is(!(await get(w, at(9, 42))).missing.includes("filings"), "in the index with no offering: read, and empty");
  S.market.byCik = { 77: [["424B5", "2026-12-22", ""]] }; S.feed = { at: iso(at(8, 30)), rows: off };
  is((await get(w, at(9, 42))).stocks[0].filings.map(x => x.form).join() === "424B5,S-1", "scan reading and index are merged, newest first");
  S.feed = null; S.market = null;
  is((await get(w, at(9, 42))).missing.includes("filings"), "no published reading: filings stay missing");

  S = { day: pre, b5: [bar(at(9, 30) - 86400, 2.2)], last: 2.2, lastAt: at(16, 0) - 86400 };
  j = await get(w, at(9, 5)); s = j.stocks[0];
  is(s.session === "pre" && s.price === 2.6 && s.prePrice === 2.6 && s.preHigh === 2.65 && s.prevClose === 2.2, "pre-market price, high and yesterday's close");

  S = { day: pre.concat(reg), b5: reg, last: 2.7, lastAt: at(9, 41) };
  is((await get(w, at(20, 0) + 86400)).stocks[0].session === "closed", "an older session is never called open");

  S = { day: pre.concat(reg), b5: reg, last: 2.7, lastAt: at(9, 41), newsDown: true, cikDown: true };
  j = await get(await load("b"), at(9, 42));
  is(j.ok && j.missing.includes("news") && j.missing.includes("filings"), "a source that didn't answer is reported as missing, not as empty");

  S = { none: true }; is((await get(w, at(9, 42))).reason === "not_found", "unknown ticker");
  S = { day: reg, b5: reg, last: 2.7, lastAt: at(9, 41), meta: { instrumentType: "ETF" } }; is((await get(w, at(9, 42))).reason === "not_equity", "funds are refused");
  console.log(`${ok} passed, ${bad} failed`); process.exit(bad ? 1 : 0);
})();
