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
  if (u.includes("/screener/predefined/")) return reply({ finance: { result: [{ quotes: S.quotes || [] }] } });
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
  const get = async (w, now, route) => {
    const real = Date.now; Date.now = () => now * 1000;
    try { return await (await w.fetch(new Request("https://w.test" + (route || "/stock") + (/\?/.test(route || "") ? "" : "?t=ACME"), { headers: { origin: "https://screenerlabs.github.io" } }), {})).json(); } finally { Date.now = real; }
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
  /* قبل فتح 22 ديسمبر Yahoo بيبعت شمعة 21 من غير إقفال: التغيّر لازم يتحسب من إقفال 21 (2.2)، مش 18 (2.0) */
  const kept = daily.splice(0), y21 = DAY - 86400;
  daily.push(kept[0], [kept[1][0], 2.18, 2.25, 2.15, null, 1000]);
  const quote = (o) => Object.assign({ symbol: "ACME", quoteType: "EQUITY", marketState: "PRE", regularMarketPrice: 2.2, regularMarketPreviousClose: 2.0 }, o);
  S = { day: pre, b5: reg, last: 2.2, lastAt: y21 + 21 * 3600, quotes: [quote()] };
  j = await get(w, at(9, 5)); s = j.stocks[0];
  is(s.session === "pre" && s.prevClose === 2.2 && s.daily.at(-1)[0] === "2026-12-21" && Math.abs(s.changePct - 18.18) < 0.01, "pre-market: change is against the last session's close");
  j = await get(await load("p1"), at(9, 5), "/preScan"); s = j.stocks[0];
  is(j.session === "pre" && s.prevClose === 2.2 && Math.abs(s.preChgPct - 18.18) < 0.01 && s.daily.at(-1)[4] === 2.2, "pre-market list: change is against the last session's close");
  S.quotes = [quote({ regularMarketPrice: 2.5 })];
  is((await get(await load("p2"), at(9, 5), "/preScan")).stocks.length === 0, "pre-market list: up 30% on two days but 4% since the close is not a gainer");
  const eve = [bar(at(16, 5), 3.0), bar(at(16, 10), 3.1)];
  S = { day: pre.concat(reg, eve), b5: reg, last: 2.7, lastAt: at(16, 0), quotes: [quote({ marketState: "POST", regularMarketPrice: 2.7, regularMarketPreviousClose: 2.2 })] };
  j = await get(await load("p3"), at(16, 15), "/preScan"); s = j.stocks[0];
  is(j.session === "post" && s.prevClose === 2.7 && s.preLow === 2.95 && Math.abs(s.preChgPct - 14.81) < 0.01, "after hours: today's close, and only the evening's high and low");
  /* وقت الجلسة شمعة امبارح بتيجي فاضية: لازم تتجمع من شموع الـ5 دقايق، ومن غيرها التغيّر كان بيتحسب من أول امبارح */
  const yreg = [bar(y21 + 52200, 2.1), bar(y21 + 52500, 2.3), bar(y21 + 52800, 2.25)];
  daily.splice(0); daily.push(kept[0], [kept[1][0], null, null, null, null, null], kept[2]);
  S = { day: reg, b5: yreg.concat(reg), last: 2.7, lastAt: at(9, 41), quotes: [quote({ marketState: "REGULAR", regularMarketPrice: 2.7, regularMarketPreviousClose: 2.2, regularMarketChangePercent: 22.7, regularMarketVolume: 9e6 })] };
  j = await get(w, at(9, 42)); s = j.stocks[0];
  is(s.prevClose === 2.2 && s.daily.at(-1)[0] === "2026-12-21" && Math.abs(s.daily.at(-1)[2] - 2.35) < 1e-9 && Math.abs(s.daily.at(-1)[3] - 2.05) < 1e-9, "session: yesterday's empty candle is rebuilt, with the official close");
  j = await get(await load("m1"), at(9, 42), "/momScan"); s = j.stocks[0];
  is(s.daily.at(-1)[0] === "2026-12-21" && s.daily.at(-1)[4] === 2.2, "Gainers: the same rebuilt candle");
  const many = Array.from({ length: 11 }, (_, i) => quote({ symbol: "AC" + String.fromCharCode(65 + i), regularMarketPrice: 5, regularMarketPreviousClose: 4, regularMarketChangePercent: 30 - i, regularMarketVolume: 9e6 }));
  S.quotes = many.concat(quote({ symbol: "DEAD", regularMarketPrice: 5, regularMarketChangePercent: 90, regularMarketVolume: 1000 }));
  const m2 = await load("m2"), first = await get(m2, at(9, 42), "/momScan?t=X&w=ACME"), rest = await get(m2, at(9, 42), "/momScan?t=X&from=8&w=ACME");
  is(first.universe === 12 && !first.stocks.concat(rest.stocks).some(x => x.ticker === "DEAD"), "a stock with almost no trading doesn't take a place");
  is(new Set(first.stocks.concat(rest.stocks).map(x => x.ticker)).size === 12, "every matching stock is reachable through from=");
  is(first.stocks.concat(rest.stocks).some(x => x.ticker === "ACME" && x.prevClose === 2.2), "a pre-market name missing from Yahoo's lists stays, priced from its own chart");
  daily.splice(0); daily.push(...kept);

  /* ---------- /read: Claude يقرا الأخبار وقت الطلب ---------- */
  const readBody = { summary_ar: "ملخص", summary_en: "Summary", items: [
    { title: "wrong title", url: "https://www.news.test/a/?utm=1", publisher: "N", date: "2026-12-26", about: "company", imp: "high", dir: "down", why_ar: "سبب", why_en: "why" },
    { title: "Invented", url: "https://fake.test/x", publisher: "F", date: "", about: "company", imp: "high", dir: "up", why_ar: "سبب", why_en: "why" }] };
  const calls = [], stock = globalThis.fetch, store = new Map();
  let claude;
  globalThis.fetch = async (u, o) => String(u).includes("api.anthropic.com") ? (calls.push(JSON.parse(o.body)), claude(calls.length)) : stock(u, o);
  globalThis.caches = { default: { match: async k => store.get(k.url) && new Response(store.get(k.url)), put: async (k, r) => { store.set(k.url, await r.text()); } } };
  const rw = await load("read"), sat = Date.UTC(2026, 11, 26, 3);                          // السبت بالليل: السوقين مقفولين
  const env = { ANTHROPIC_API_KEY: "k", READ_PASS: "سر 1" };
  const read = async (q, pass, e) => {
    const real = Date.now; Date.now = () => sat;
    try { return await (await rw.fetch(new Request("https://w.test/read?" + q, { headers: Object.assign({ origin: "https://screenerlabs.github.io" }, pass ? { "x-bh-key": encodeURIComponent(pass) } : {}) }), e || env)).json(); } finally { Date.now = real; }
  };
  const search = { type: "web_search_tool_result", content: [{ type: "web_search_result", url: "https://news.test/a", title: "Acme files for bankruptcy" }] };
  const done = { stop_reason: "end_turn", content: [search, { type: "text", text: JSON.stringify(readBody) }] };
  claude = n => reply(n === 1 ? { stop_reason: "pause_turn", content: [search] } : done);
  is((await read("t=ACME", "سر 1", {})).reason === "not_set_up", "read: says so when the server has no key");
  is((await read("t=ACME")).reason === "need_pass" && (await read("t=ACME", "x")).reason === "need_pass" && !calls.length, "read: nothing is spent without the password");
  let q = await read("t=ACME", "سر 1");
  is(q.ok && q.items.length === 1 && q.items[0].title === "Acme files for bankruptcy", "read: only news with a real source, titled by the source, while both markets are closed");
  is(calls.length === 2 && calls[1].messages.length === 2 && calls[1].messages[1].role === "assistant", "read: a paused search is resumed");
  is(calls[0].messages[0].content.includes("424B5"), "read: SEC filings are given to Claude");
  await read("t=ACME", "سر 1"); is(calls.length === 2, "read: the same stock within 10 minutes costs nothing");
  is((await read("t=ACME")).reason === "need_pass", "read: a cached reading needs the password too");
  await read("t=ACME&fresh=1", "سر 1"); is(calls.length === 3, "read: \"read again\" really reads again");
  q = await read("t=COMI&m=EGX", "سر 1"); is(q.ok && q.market === "EGX" && calls[3].messages[0].content.includes("Egyptian Exchange"), "read: Egyptian stocks too");
  claude = () => reply({ error: { message: "Your credit balance is too low" } }, 400);
  is((await read("t=ZZZ", "سر 1")).reason === "no_credit", "read: out of credit is said plainly");
  claude = () => reply({ stop_reason: "end_turn", content: [{ type: "web_search_tool_result", content: { type: "web_search_tool_result_error", error_code: "unavailable" } }, { type: "text", text: JSON.stringify(readBody) }] });
  is((await read("t=ZZZ", "سر 1")).reason === "unavailable", "read: a failed search is not \"no news\"");
  claude = () => reply({ stop_reason: "max_tokens", content: [] });
  is((await read("t=ZZZ", "سر 1")).ok === false && ![...store.keys()].some(k => k.includes("ZZZ")), "read: an unfinished reading is an error, not \"no news\", and isn't cached");

  console.log(`${ok} passed, ${bad} failed`); process.exit(bad ? 1 : 0);
})();
