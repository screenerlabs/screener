/* تيست رسم حقيقي للكروت: بيحمّل سكربت الصفحة نفسه في sandbox من غير متصفح،
   وبيرسم كارت الجاينرز وكارت الأكثر نشاطاً لنفس السهم ويقارن الأقسام قسم بقسم. */
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const DIR = __dirname;
const page = fs.readFileSync(path.join(DIR, "site_index.html"), "utf8");
const blocks = [...page.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const main = blocks.reduce((a, b) => (a.length > b.length ? a : b));

function elem() {
  return new Proxy({}, {
    get(t, k) {
      if (k === "style") return new Proxy({}, { get: () => "", set: () => true });
      if (k === "classList") return { add() {}, remove() {}, toggle() {}, contains() { return false; } };
      if (k === "dataset") return {};
      if (k === "value" || k === "textContent" || k === "innerHTML") return "";
      if (k === "children" || k === "options" || k === "selectedOptions" || k === "files") return [];
      if (k === "querySelector" || k === "closest") return () => elem();
      if (k === "querySelectorAll") return () => [];
      if (k === "appendChild" || k === "addEventListener" || k === "removeEventListener" ||
          k === "setAttribute" || k === "remove" || k === "focus" || k === "click") return () => {};
      if (k === "isConnected") return false;
      if (typeof k === "symbol") return undefined;
      return elem();
    },
    set() { return true; }
  });
}
function noop() {}
const ctx = {
  console: { log: noop, warn: noop, error: noop, info: noop },
  setTimeout, clearTimeout, setInterval: () => 0, clearInterval: noop,
  Promise, Date, Math, JSON, Intl, Number, String, Object, Array, RegExp, Error, isFinite, parseFloat, parseInt,
  encodeURIComponent, decodeURIComponent, URL, URLSearchParams, TextEncoder, TextDecoder,
  document: { getElementById: () => elem(), querySelector: () => elem(), querySelectorAll: () => [], addEventListener: noop, createElement: () => elem(), body: elem(), documentElement: elem(), cookie: "" },
  location: { pathname: "/screener/", href: "https://screenerlabs.github.io/screener/", search: "", hash: "" },
  navigator: { userAgent: "node", language: "ar" },
  localStorage: { getItem: () => null, setItem: noop, removeItem: noop },
  fetch: () => Promise.reject(new Error("offline")),
  matchMedia: () => ({ matches: false, addEventListener: noop }),
  Notification: function () { return {}; },
  addEventListener: noop, removeEventListener: noop, dispatchEvent: noop
};
ctx.window = ctx; ctx.self = ctx; ctx.globalThis = ctx;
vm.createContext(ctx);
process.on("unhandledRejection", noop);
for (const f of ["bh-session.js", "bh-rules.js", "bh-adv.js", "bh-day.js", "bh-playbook.js", "bh-ma.js", "bh-market.js"]) {
  vm.runInContext(fs.readFileSync(path.join(DIR, f), "utf8"), ctx, { filename: f });
}
/* نسخة اختبار: نفس السكربت + سطر واحد في آخره بيفتح state وloadEvents للتيست (الصفحة نفسها ما اتلمستش) */
const k = main.lastIndexOf("}");
const mainTest = main.slice(0, k) + "\n;globalThis.__bhState = state; globalThis.__bhLoadEvents = loadEvents; globalThis.__bhTrades = v => { TR = v; trLoaded = true; db = { doc: () => ({ set: async () => {} }) }; }; globalThis.__bhTR = () => TR; globalThis.trSave = trSave; globalThis.dayRowOld = dayRowOld; globalThis.egMovesOld = egMovesOld; globalThis.qCalc = qCalc; globalThis.qCalcHTML = qCalcHTML; globalThis.paperOpen = async s => { let q = null; paperAsk = o => { q = { o, done: null }; const p = o.at(globalThis.__bhAsk ?? o.entry); q.why = p.why; if (!p.why) q.done = o.save(p); }; await paperOpen(s); if (q) await q.done; return q; }; globalThis.__bhShares = (k, r, v) => { if (v) DAY_SH.set(entKey(k, r), v); else DAY_SH.delete(entKey(k, r)); }; globalThis.__bhLog = logTrade; globalThis.__bhType = (k, r, v) => { v == null ? DAY_ENT.delete(entKey(k, r)) : DAY_ENT.set(entKey(k, r), v); }; globalThis.dayDollar = dayDollar; globalThis.gainersPaper = gainersPaper; globalThis.__bhLayout = v => { TV_LAYOUT = v; };\n" + main.slice(k);
try { vm.runInContext(mainTest, ctx, { filename: "site_index.html" }); } catch (e) { if (process.env.BH_DEBUG) console.log("init threw:", String(e && e.message).slice(0,160)); }

/* ---------- صف البايلود المنشور لنفس السهم (OHI) ---------- */
function payloadRow(over) {
  return Object.assign({
    ticker: "OHI", name: "Omega Healthcare Investors", price: 48.0, changePct: 0.52,
    relVolume: 1.9, dollar20: 93146625.6, atr: 0.8886, atrPct: 1.8512, hi52: 0.9162, sma50: 47.03,
    grade: "C", fin: 93, gradeWhy: ["notNear"], headline: "", newsUrl: null,
    levels: { dS: [[46.89, 16], [45.11, 16]], dR: [[49.39, 7], [52.39, 1]], wS: [], wR: [] },
    plan: { entry: 48.0, stop: 46.2229, target: 52.39, rr: 2.47, maxDays: 20, riskBudget: 50.0,
      size: { shares: 10.4167, risk: 18.51, capital: 500.0, est_round_trip_cost: 1.7 } },
    planWhy: null, nextEarnings: "2027-02-03"
  }, over || {});
}
/* نفس السهم زي ما بييجي من فحص الجاينرز (شموع 5 دقايق + خبر) */
function scanRow(over) {
  const bars = [];
  for (let k = 0; k < 12; k++) bars.push([1766000100 + k * 300, 48 + k * 0.01, 48.2 + k * 0.01, 47.9 + k * 0.01, 48.1 + k * 0.01, 1000 + k * 10]);
  return Object.assign({
    t: "OHI", name: "Omega Healthcare Investors", price: 48.0, chg: 0.52, ok: true, why: [],
    g: { news: { main: { type: "earnings", title: "Omega Healthcare beats on revenue", publisher: "Wire", url: "https://example.com/n1" }, impact: "high", items: [], hasNews: true, tone: "pos" },
         plan: { entry: 48.0, stop: 46.2229, target: 52.39 }, status: "triggered", orHigh: 48.2, orLow: 47.1 },
    cat: { hasNews: true, tone: "pos", offering: false, bankrupt: false, heads: [{ title: "Omega Healthcare beats on revenue", tone: "pos", url: "https://example.com/n1", time: null }] },
    bars: bars, vwap: [48.1, 48.3, 48.4],
    zone: { status: "ok", best: { bot: 46.8, top: 46.9, tfs: ["D", "W"] }, near: [{ tf: "D", kind: "sup", lo: 46.8, hi: 46.9 }, { tf: "D", kind: "res", lo: 53, hi: 53.2 }] },
    conf: { items: [{ k: "aboveVwap", val: 48.1, ok: true }] }, pats: [{ k: "bullFlag", side: "bull" }],
    pats2: null, pend: null, main: "orb",
    orb: { plan: { entry: 48.0, stop: 46.2229, target: 52.39, shares: 10.4, loss: 18.5, profit: 45.7, rr: 2.47, stopPct: 3.7, targetPct: 9.15, feeIn: 0.85, feeTarget: 0.85 }, orHigh: 48.2, orLow: 47.1, gapper: false, status: "triggered" },
    vw: { plan: null }, x: { close: 48, sma20: 47.65, sma50: 47.03 }
  }, over || {});
}
/* صف اللوزرز (قبل الفتح) */
function fadeRow(over) {
  return Object.assign({
    t: "OHI", name: "Omega Healthcare Investors", price: 8.2, chg: -12.4, prevClose: 9.36,
    session: "pre", preHigh: 8.6, preLow: 8.0,
    sev: { lvl: 1, label: "خبر عام", title: "Omega Healthcare cuts guidance", src: "Wire", at: null },
    fin: { score: 70 }, cov: { ok: false, rvol: 1.2, turn: 0.1 }, ok: true, why: [],
    tp: { src: "res", res: 8.9, tf: "1d", rr: 2.1 },
    plan: { entry: 8.2, stop: 7.9, target: 8.9, shares: 60, loss: 18, profit: 42, rr: 2.33, stopPct: 3.66, targetPct: 8.54, feeIn: 0.8, feeTarget: 0.8 }
  }, over || {});
}

(async () => {
let n = 0;
const t = async (name, fn) => { await fn(); n++; console.log("ok  " + name); };

const BOARD = payloadRow();
const HEADLINE_ROW = payloadRow({ headline: "Omega Healthcare beats on revenue", newsUrl: "https://example.com/n1" });
function setBoard(rows) { ctx.applyPicks([], { stocks: rows, picks: [] }); }   /* نفس مسار الصفحة اللي بيحمّل اللوحة المنشورة */
setBoard([BOARD]);

const SECTIONS = [
  ["signal", 'class="small sigline"'],
  ["top", 'class="top"'],
  ["news", "newsx"],
  ["catalyst", 'class="small dayheads"'],
  ["setup", null],
  ["chart", 'class="chart"'],
  ["plan", 'class="keys"'],
  ["earnings", 'class="small earnline"'],
  ["form", "data-dayentry="],
  ["tradingview", 'class="tvl"'],
  ["paper", ":paper"],
  ["real", ":real"]
];
const present = (html, mark) => mark && html.indexOf(mark) >= 0;
const order = (html) => SECTIONS.filter(([, m]) => present(html, m)).map(([k]) => k);

await t("نفس السهم: كارت الأكثر نشاطاً فيه كل أقسام كارت الجاينرز بنفس الترتيب", () => {
  const gainers = ctx.dayLongCard(scanRow(), 0, "long");
  const mostActive = ctx.maCard(HEADLINE_ROW, 0);   /* نفس السهم بنفس الخبر عشان المقارنة تكون عادلة */
  const gOrder = order(gainers), mOrder = order(mostActive);
  assert.ok(gOrder.length >= 8, "كارت الجاينرز مرسومش كامل: " + gOrder.join(","));
  assert.deepStrictEqual(mOrder, gOrder, "ترتيب الأقسام مختلف");
});

await t("الفرق الوحيد: التقدير وسببه ظاهرين على كارت الأكثر نشاطاً بس", () => {
  const gainers = ctx.dayLongCard(scanRow(), 0, "long");
  const mostActive = ctx.maCard(HEADLINE_ROW, 0);
  assert.ok(mostActive.indexOf('class="grade C"') >= 0, "التقدير C مش ظاهر");
  assert.ok(mostActive.indexOf("تقدير C") >= 0, "سبب التقدير مش مكتوب");
  assert.ok(gainers.indexOf('class="grade C"') < 0, "كارت الجاينرز مابيعرضش تقدير");
});

await t("مربع الخبر بيظهر على التلات كروت لما فيه خبر", () => {
  assert.ok(ctx.maCard(payloadRow({ headline: "Omega Healthcare beats on revenue", newsUrl: "https://example.com/n1" }), 0).indexOf("newsx") >= 0, "الأكثر نشاطاً");
  assert.ok(ctx.dayLongCard(scanRow(), 0, "long").indexOf("newsx") >= 0, "الجاينرز");
  assert.ok(ctx.fadeCard(fadeRow(), 0).indexOf("newsx") >= 0, "اللوزرز");
});

await t("لما مفيش خبر الكارت بيقول «مفيش خبر» مش بيسكت", () => {
  ctx.__bhState.news = { days: 7, tickers: { OHI: { items: [] } } };
  const ma = ctx.maCard(payloadRow(), 0);
  ctx.__bhState.news = null;
  assert.ok(ma.indexOf("مفيش خبر في آخر 7 أيام") >= 0, "كارت الأكثر نشاطاً");
  assert.ok(ma.indexOf("newsx") < 0, "مفيش مربع شرح من غير خبر");
  const g = ctx.dayLongCard(scanRow({ g: { news: { hasNews: false, main: null, items: [], impact: "none" }, plan: null, status: null } }), 0, "long");
  assert.ok(g.indexOf("مفيش خبر") >= 0, "كارت الجاينرز");
  const f = ctx.fadeCard(fadeRow({ sev: { lvl: 0, label: "مفيش خبر", title: "", src: "", at: null } }), 0);
  assert.ok(f.indexOf("مفيش خبر") >= 0, "كارت اللوزرز");
  assert.ok(f.indexOf("newsx") < 0, "مربع شرح من غير خبر على اللوزرز");
});

await t("WULF 30 ديسمبر: خبر بيع المدير التنفيذي بيظهر من ملف الأخبار، ومن غير مراجعة الكارت ما بيقولش «مفيش خبر»", () => {
  const w = payloadRow({ ticker: "WULF", name: "TeraWulf Inc.", price: 9.79 }), card = news => { ctx.__bhState.news = news; const h = ctx.maCard(w, 0); ctx.__bhState.news = null; return h; };
  const it = headline => ({ headline, link: "https://example.com/w", source: "Wire", at: "2026-12-30T17:10:00Z" });
  const html = card({ days: 7, tickers: { WULF: { items: [it("TeraWulf Shares Drop After CEO Stock Sale"), it("TeraWulf Sinks 8% With the Market"), it("TeraWulf Is Worth $5.4 Billion"),
    it("Terawulf Insider Sold Shares Worth $5,004,250"), it("Terawulf completes $5.25 billion senior secured notes offering")] } } });
  assert.ok(html.includes("TeraWulf Shares Drop After CEO Stock Sale") && html.includes('data-newsx="insiderSale"'), "الخبر أو شرحه مش على الكارت");
  assert.ok(html.includes("$5,004,250"), "باقي العناوين لازم تبان كلها");
  assert.ok(!html.includes("مفيش خبر") && !html.includes("طرح أسهم"), "سندات الديون مش طرح أسهم");
  assert.ok(card({ days: 7, tickers: { WULF: { items: [it("TeraWulf prices public offering of common stock")] } } }).includes("طرح أسهم"), "طرح الأسهم الحقيقي لازم يفضل ظاهر");
  const sec = card({ days: 7, tickers: { WULF: { items: [], sec: [{ form: "4", filed: "2026-12-29", at: "2026-12-30T01:15:56Z", url: "https://www.sec.gov/x", side: "sell", usd: 5004250, who: "CEO <b>" }, { form: "8-K", filed: "2026-12-28", items: ["1.01", "2.03"], url: "javascript:alert(1)" }] } } });
  assert.ok(sec.includes('data-secnews="2"') && sec.includes("$5.0M") && /<li><span>بيع أسهم[^]*?<\/span> <small>/.test(sec) && sec.includes("CEO &lt;b&gt;") && sec.includes("اتفاق كبير جديد، دين جديد") && !sec.includes("javascript:"), "إفصاحات SEC");
  const old = card({ days: 7, tickers: { WULF: { items: [], older: { at: "2026-12-18T13:56:00+00:00", headline: "TeraWulf <b> expects merger", link: "javascript:x", source: "Wire" } } } });
  assert.ok(old.includes("مفيش خبر في آخر 7 أيام") && /data-oldernews>[^]*TeraWulf &lt;b&gt; expects merger/.test(old) && !old.includes("javascript:"), "آخر خبر مهم قديم بتاريخه");
  assert.ok(card({ days: 7, tickers: { WULF: { items: [], secFailed: true } } }).includes("إفصاحات SEC ما اتقرتش"), "SEC وقعت");
  for (const [k, news] of [["الملف ما وصلش", null], ["السهم مش في الملف", { days: 7, tickers: {} }], ["المصدر وقع", { days: 7, tickers: { WULF: { items: [], failed: true } } }]])
    assert.ok(!card(news).includes("مفيش خبر"), k);
});

await t("نتايج الشركة الجاية بتظهر على التلات كروت من البايلود", () => {
  for (const [name, html] of [["Most Active", ctx.maCard(payloadRow(), 0)],
                              ["Gainers", ctx.dayLongCard(scanRow(), 0, "long")],
                              ["Losers", ctx.fadeCard(fadeRow(), 0)]]) {
    assert.ok(html.indexOf('class="small earnline"') >= 0, name + ": السطر مش موجود");
    assert.ok(html.indexOf("2027-02-03") >= 0, name + ": التاريخ مش ظاهر");
  }
});

await t("ولو التاريخ مش منشور، التلات كروت بتقول غير متاح", () => {
  setBoard([payloadRow({ nextEarnings: null })]);
  for (const [name, html] of [["Most Active", ctx.maCard(payloadRow({ nextEarnings: null }), 0)],
                              ["Gainers", ctx.dayLongCard(scanRow(), 0, "long")],
                              ["Losers", ctx.fadeCard(fadeRow(), 0)]]) {
    assert.ok(html.indexOf("غير متاح — التاريخ مش منشور") >= 0, name + ": مفيش «غير متاح»");
  }
  setBoard([BOARD]);
});

await t("الحقول اللي اتوصلت النهارده كلها على كارت الأكثر نشاطاً", () => {
  const html = ctx.maCard(payloadRow(), 0);
  for (const [label, mark] of [["hi52", "بعيد عن أعلى 52 أسبوع"], ["atr", "ATR "], ["atrPct", "1.85%"],
                               ["sma50", "متوسط 50 يوم"], ["dollar20", "$93.1M"], ["levels.dS", "$46.89"],
                               ["levels.dR", "$49.39"], ["أقرب دعم", "أقرب دعم تحت السعر"],
                               ["الهدف", "$52.39"], ["الستوب", "$46.22"], ["TradingView", "tradingview.com/chart"]]) {
    assert.ok(html.indexOf(mark) >= 0, "الحقل " + label + " مش على الكارت");
  }
});

await t("قيمة الجلسة والمتوسط جنب بعض، والعلامة بتقول السهم جه من أنهي ترتيب", () => {
  const html = o => ctx.maCard(payloadRow(Object.assign({ volume: 1e7 }, o)), 0);
  const s = html({ maTag: "today" });
  assert.ok(s.includes("$480.0M") && s.includes("$93.1M") && s.includes("5.2×"), "الرقمين مش على الكارت");
  assert.ok(s.includes('class="mvt today">مفاجئ'), "علامة المفاجئ");
  assert.ok(html({ maTag: "avg" }).includes('class="mvt avg">ثابت<'), "علامة الثابت");
  assert.ok(html({ maTag: "both" }).includes('class="mvt both">ثابت + عالي'), "علامة الاتنين");
  assert.ok(html({ maTag: "avg", volume: null }).includes('<b dir="ltr">—</b>'), "حجم ناقص لازم يبان —");
});

await t("حجم الأكثر نشاطاً على خسارة 25$: الكارت بيقول الصفقة اتصغرت، والستوب البعيد أوي بيبان بدل الخطة", () => {
  const at = stop => payloadRow({ maPlan: { entry: 48, stop, target: 80, rr: 3, size: { shares: 10.4, risk: 99, capital: 500 } }, maWhy: null });
  const cut = ctx.maCard(at(43.2), 0);
  assert.ok(cut.includes("اتصغرت") && cut.includes("قيمة الصفقة $288.00، والخسارة الفعلية عند الستوب $28.80") && cut.includes('data-daylog="ma:0:paper"'), "سطر التصغير");
  assert.ok(ctx.maCard(at(47), 0).includes("قيمة الصفقة $528.00"), "ستوب قريب");
  const far = ctx.maCard(at(30), 0);
  assert.ok(far.includes("الستوب بعيد: أول دعم يومي $30.00") && !far.includes("data-daylog"), "الستوب البعيد");
  assert.ok(ctx.sharesWarn("ma", at(43.2), { entry: 48, stop: 43.2, shares: 9 }).includes("28.80"), "التحذير فوق الخسارة المقترحة");
  assert.strictEqual(ctx.sharesWarn("ma", at(43.2), { entry: 48, stop: 43.2, shares: 6 }), "", "العدد المقترح نفسه من غير تحذير");
  assert.strictEqual(ctx.sharesWarn("ma", at(43.2), { entry: 44, stop: 43.2, shares: 11 }), "", "دخول أقرب للستوب: السقف 500$ مش قيمة الصفقة المصغرة");
});

await t("سهم من غير خطة: الكارت بيقول مفيش خطة بسببه ومابيديش زرار صفقة", () => {
  const row = payloadRow({ plan: null, planWhy: "أقرب مقاومة يومي 49.39 بتدي 1:1.45 بس" });
  const html = ctx.maCard(row, 0);
  assert.ok(html.indexOf("مفيش خطة") >= 0, "مفيش سطر مفيش خطة");
  assert.ok(html.indexOf("أقرب مقاومة يومي 49.39") >= 0, "السبب مش مكتوب");
  assert.ok(html.indexOf(":paper") < 0 && html.indexOf(":real") < 0, "زرار صفقة من غير خطة");
});

await t("خطة الأكثر نشاطاً المنشورة لوحدها (الستوب عند أول دعم) بتغلب الخطة العامة، ولو مفيش بتقول السبب", () => {
  const html = ctx.maCard(payloadRow({ maPlan: { entry: 48.0, stop: 47.11, target: 50.5, rr: 2.81, maxDays: 20, riskBudget: 50, capital: 1000, size: { shares: 10.4, risk: 9.26, est_round_trip_cost: 1.7 } }, maWhy: null }), 0);
  assert.ok(html.includes("$47.11") && html.includes("$50.50") && !html.includes("$46.22"), "الكارت مش بيعرض ستوب الدعم");
  const ch = ctx.maChartRow(payloadRow({ maPlan: { entry: 48.0, stop: 47.11, target: 50.5, rr: 2.81 } })).x;
  assert.deepStrictEqual([ch.stop, ch.target], [47.11, 50.5], "الشارت بيرسم خطة غير اللي على الكارت");
  const none = ctx.maCard(payloadRow({ maPlan: null, maWhy: "مفيش دعم يومي تحت السعر نحط عنده الستوب" }), 0);
  assert.ok(none.includes("مفيش دعم يومي تحت السعر") && none.indexOf(":paper") < 0, "الخطة العامة رجعت بدل السبب");
});

await t("سهم من غير مستويات: «غير متاح» بدل ما القسم يختفي", () => {
  const html = ctx.maCard(payloadRow({ levels: { dS: [], dR: [], wS: [], wR: [] } }), 0);
  assert.ok(html.indexOf("غير متاح: البايلود المنشور مافيهوش مستويات") >= 0, "قسم المستويات اختفى");
  assert.ok(html.indexOf("أقرب دعم تحت السعر") >= 0, "سطر أقرب دعم اختفى");
});

await t("نتايج الشركة الجاية من تغذية الأحداث المنشورة على التلات كروت", async () => {
  ctx.fetch = () => Promise.resolve({ ok: true, json: async () => ({ stocks: { OHI: { earningsNext: "2027-02-04" } } }) });
  await ctx.__bhLoadEvents();
  for (const [name, html] of [["Most Active", ctx.maCard(payloadRow({ nextEarnings: null }), 0)],
                              ["Gainers", ctx.dayLongCard(scanRow(), 0, "long")],
                              ["Losers", ctx.fadeCard(fadeRow(), 0)]]) {
    assert.ok(html.indexOf("2027-02-04") >= 0, name + ": التاريخ من تغذية الأحداث مش ظاهر");
  }
  assert.ok(ctx.maCard(payloadRow({ nextEarnings: null }), 0).indexOf("غير متاح — التاريخ مش منشور") < 0,
    "لسه بيقول غير متاح مع إن التاريخ منشور في الأحداث");
});

await t("شارت الكارت: كل المستويات المنشورة مستطيلات + متوسط 20 يوم", () => {
  const bars = Array.from({ length: 40 }, (_, i) => ["d" + i, 50 + i * 0.1, 51 + i * 0.1, 49 + i * 0.1, 50.5 + i * 0.1, 1000]);
  const x = { atr: 1, levelsSrc: { dS: [[52, 3], [50, 2]], dR: [[56, 1]], wS: [], wR: [[300, 2]] }, sup: 52, res: 56 };
  const html = ctx.svgChart(bars, { t: "TST", price: 54.4, x });
  assert.strictEqual((html.match(/data-zone="sup"/g) || []).length, 2, "الدعوم");
  assert.strictEqual((html.match(/data-zone="res"/g) || []).length, 1, "المقاومات");
  assert.strictEqual((html.match(/<polyline/g) || []).length, 1, "متوسط السعر");
  assert.ok(html.indexOf("مقاومة أسبوعي 300.00") >= 0, "المستوى البعيد لازم يتكتب تحت الشارت");
  assert.ok(ctx.svgChart(bars, { t: "TST", price: 54.4, x: {} }).indexOf("مفيش مستويات دعم أو مقاومة منشورة") >= 0, "من غير مستويات لازم يتقال");
});

await t("لينك الـlayout: بيتقبل لينك layout بس، مش فكرة منشورة ولا رمز", () => {
  const f = v => vm.runInContext("tvLayoutId(" + JSON.stringify(v) + ")", ctx);
  let ok = true; try { f(""); } catch (e) { ok = false; }
  if (!ok) { const src = /const tvLayoutId = [\s\S]*?\n};/.exec(page)[0]; vm.runInContext(src.replace("const ", "var "), ctx); }
  const U = "https://www.tradingview.com/chart/kOJlAvEE/";
  for (const v of [U + "\u200b", "\u200e" + U, "\u2068" + U + "\u2069", U.replace("h", "H"), U + U, U + " " + U, "`" + U + "`", "اللينك: " + U, U.slice(0, -1), "om/chart/kOJlAvEE/", U + "?symbol=AAPL&interval=D", "kOJlAvEE"])
    assert.strictEqual(f(v), "kOJlAvEE", "لصق الموبايل: " + JSON.stringify(v));
  assert.strictEqual(f("https://www.tradingview.com/chart/MSFT2026/3jUkqZqY-idea/"), null);
  assert.strictEqual(f("https://www.tradingview.com/chart/3jUkqZqY/"), "3jUkqZqY");
  assert.strictEqual(f(" https://ar.tradingview.com/chart/3jUkqZqY/?symbol=EGX%3ACOMI "), "3jUkqZqY");
  assert.strictEqual(f("https://www.tradingview.com/chart/AAPL/3jUkqZqY-idea/"), null);
  assert.strictEqual(f("https://www.tradingview.com/chart/?symbol=AAPL"), null);
});

/* WM يوم 22 ديسمبر: كارت A بشرط مكان المدى والمصادر، وعليه «بيانات ناقصة · 81» */
const WM = { ticker: "WM", name: "Waste Management, Inc.", price: 237.75, changePct: 0.99, priceDate: "2026-12-22", chgDate: "2026-12-22",
  grade: "A", fin: 81, atr: 3.93, atrPct: 1.65, hi52: 0.9513, plan: null, planWhy: "أقرب مقاومة يومي 247.97 بعيدة 4.3% — مفيش خطة",
  dayHigh: 239.31, dayLow: 237, week52High: 249.92, week52Low: 194.11, pmHigh: 239, pmLow: 236.5,
  levels: { dS: [[232.05, 14]], dR: [[247.97, 6]], wS: [], wR: [] }, fundamentals: { profitMargin: 0.187 } };
const wmCard = (over, saved) => {
  const list = saved ? [saved] : [];
  ctx.applyPicks(list, { generated_at: "2026-12-22T15:38:00Z", dataSession: { market: "US", date: "2026-12-22" },
    stocks: [Object.assign({}, WM, over)], picks: [{ t: "WM", price: 237.75, chg: 0.99, grade: "A", fin: 81, planWhy: WM.planWhy }] });
  return ctx.cardHTML(list[0]);
};
await t("كارت لوحة الصقر: المدى والمستويات والمصدر من اللوحة المنشورة", () => {
  const html = wmCard();
  for (const v of ["239.31", "237.00", "249.92", "194.11", "236.50", "247.97", "232.05", "Yahoo Finance"]) assert.ok(html.includes(v), "مش ظاهر: " + v);
  assert.ok(html.includes("أقرب دعم 232.05 · أقرب مقاومة 247.97"), "ملخص المستويات");
  assert.ok(html.includes(WM.planWhy), "سبب عدم وجود خطة");
  assert.ok(html.includes('<div class="score"><span class="num">81</span>'), "الدرجة المالية المنشورة مش درجة تانية محسوبة في الصفحة");
  assert.ok(html.includes("كل الأسهم (السيرفر)"), "الترتيب من اللوحة كلها");
});
await t("كارت لوحة الصقر: تصنيف ناقص محفوظ من قبل ورقم جلسة قديمة ما بيفضلوش", () => {
  const html = wmCard({ dayHigh: null, dayLow: null, pmHigh: null, pmLow: null },
    { t: "WM", m: "US", st: "done", cat: "na", score: null, price: 200, priceDate: "2026-12-21", d: { dayHigh: 201.23, dayLow: 198.76 }, x: {} });
  assert.ok(!html.includes("بيانات ناقصة"), "درجة 81 وعليها بيانات ناقصة");
  assert.ok(!html.includes("201.23") && !html.includes("198.76"), "مدى جلسة فاتت");
  assert.ok(!html.includes("أعلى ما قبل الافتتاح"), "خانة فاضية");
});
await t("ملخص كل قسم تحت عنوانه", () => {
  const sum = [...wmCard().matchAll(/<small>([^<]*)(?:<span[^>]*>[^<]*<\/span>)?<\/small><em>([^<]*)<\/em>/g)].map(m => [m[1].trim(), m[2]]);
  const of = k => (sum.find(z => z[0].startsWith(k)) || [])[1] || "";
  assert.ok(of("القوة المالية").startsWith("الدرجة المالية 81"), of("القوة المالية"));
  assert.ok(of("الفحوصات الفنية").includes("ATR 3.93"), of("الفحوصات الفنية"));
  assert.ok(of("الأخبار").includes("خبر"), of("الأخبار"));
});

await t("لينك TradingView بيفتح على نفس فريم شارت الكارت", () => {
  assert.ok(ctx.maCard(payloadRow(), 0).includes("?symbol=OHI&interval=D"), "الأكثر نشاطاً يومي");
  assert.ok(ctx.dayLongCard(scanRow(), 0, "long").includes("&interval=5\""), "الجاينرز 5 دقايق");
});

/* ---------- الخطة ماشية مع حالة الكارت ---------- */
const VW = { status: "above", vwap: 47, distPct: 2, plan: { entry: 47, stop: 45.59 } };
const NOLIVE = { main: null, orb: {}, vw: { status: "late", vwap: 47, plan: VW.plan }, zone: { status: "noZone", best: null, plan: null, near: [{ tf: "D", kind: "res", lo: 54, hi: 55 }] } };
const RES = { zone: { status: "noZone", best: null, plan: null, near: [{ tf: "D", kind: "res", lo: 54, hi: 55 }] } };
const g15 = (o) => Object.assign({}, scanRow().g, o);
const noTrade = (h, m) => { assert.ok(!h.includes("data-daylog="), m + ": زرار صفقة"); assert.ok(!h.includes('class="keys"'), m + ": أرقام خطة"); };

await t("الفرصة خلصت (ما كسرش لحد 11): مفيش خطة ولا زرار حتى لو VWAP شغال", () => {
  for (const st of ["noBreak", "stopTooWide", "noShares", "buildingRange"]) {
    const r = scanRow(Object.assign({}, RES, { main: "vwap", vw: VW, g: g15({ status: st, plan: null }) }));
    const h = ctx.dayLongCard(r, 0, "long");
    noTrade(h, st);
    assert.ok(h.includes("مفيش خطة"), st + ": السبب مش مكتوب");
    assert.strictEqual(ctx.dayLongPlanParts(r, 48).plan, null, st + ": سعر مكتوب باليد ما يرجعش الخطة");
  }
});
/* EHGO يوم 28 ديسمبر: كسر 4.87، وصل 5.40، وبعدها نزل تحت الوقف 4.17 */
const brkRow = (st, bars, price, o) => scanRow(Object.assign({}, RES, { price, main: "orb", g: g15({ status: undefined, plan: null, why: ["noNews"] }),
  bars: bars.map((b, i) => [1766000100 + i * 300, ...b, 1000]), orb: { gapper: true, status: st, trigAt: st === "triggered" ? 1766000400000 : null, plan: { entry: 4.87, stop: 4.17, target: 7.67 } } }, o));
const B0 = [4.33, 4.86, 4.2, 4.82], B1 = [4.8, 5.06, 4.75, 5.06], brk = r => { const p = ctx.dayLongPlanParts(r).plan, s = ctx.dayBreakState(r, p); return s && s.k; };
await t("علامة الكسر: مستني، رجع تحته، ضرب الوقف، وصل الهدف", () => {
  assert.strictEqual(brk(brkRow("waiting", [B0], 4.5)), "wait");
  assert.strictEqual(brk(brkRow("triggered", [B0, B1], 5.06)), null, "فوق الدخول والصفقة شغالة: مفيش علامة");
  assert.strictEqual(brk(brkRow("triggered", [B0, B1, [5, 5, 4.4, 4.5]], 4.5)), "back");
  assert.strictEqual(brk(brkRow("triggered", [B0, B1, [5, 5, 3.75, 3.82]], 3.86)), "stop");
  assert.strictEqual(brk(brkRow("triggered", [B0, B1, [5, 5, 3.75, 3.82], [4, 5.2, 4, 5.1]], 5.1)), "stop", "ضرب الوقف ورجع فوق الدخول: برضه خلصت");
  assert.strictEqual(brk(brkRow("triggered", [B0, B1, [5, 9, 5, 8], [5, 5, 3.75, 3.82]], 3.86)), "target");
  const w = ctx.dayLongCard(brkRow("waiting", [B0], 4.5), 0, "long"), s = ctx.dayLongCard(brkRow("triggered", [B0, B1, [5, 5, 3.75, 3.82]], 3.86), 0, "long");
  assert.ok(w.includes("مستني الكسر فوق")); assert.ok(s.includes("وضرب الوقف") && !s.includes("مستني الكسر فوق"));
  assert.strictEqual(brk(scanRow(Object.assign({}, RES, { price: 47.5, g: g15({ status: "waitBreak", plan: { entry: 48.2, stop: 47.1, target: 50.4 } }) }))), "wait", "كسر أول 15 دقيقة");
});
await t("كسر أول 5 دقايق ما حصلش لحد 11: الصفقة اتلغت ومفيش خطة تانية مكانها", () => {
  const zone = { status: "ok", best: { bot: 4.3, top: 4.4, tfs: ["D"] }, plan: { entry: 4.4, stop: 4.2 }, near: [] };
  const r = brkRow("expired", [B0], 4.5, { main: null, zone }), h = ctx.dayLongCard(r, 0, "long");
  noTrade(h, "expired"); assert.ok(h.includes("الصفقة اتلغت")); assert.strictEqual(ctx.dayLongPlanParts(r).src, "nobreak");
  /* فحص قديم مفتوح: نفس اليوم قبل 11 الخطة مستنية، وبعد 11 اتلغت من غير فحص جديد */
  const real = Date.now, o = brkRow("waiting", [B0], 4.5), day = new Date(1766000100000).toISOString().slice(0, 10);
  try {
    Date.now = () => Date.parse(day + "T15:59:00Z"); assert.strictEqual(ctx.daySetup(o).k, "orb");
    Date.now = () => Date.parse(day + "T16:00:00Z"); assert.strictEqual(ctx.daySetup(o).k, "over");
  } finally { Date.now = real; }
});
await t("مفيش إشارة شغالة: السعر الحالي مش بيتحط دخول", () => {
  const h = ctx.dayLongCard(scanRow(Object.assign({}, NOLIVE, { g: g15({ status: undefined, plan: null, why: ["gapSmall"] }) })), 0, "long");
  noTrade(h, "no setup");
  assert.ok(!h.includes("أمر شراء محدد عند الـ VWAP"));
});
await t("كسر أول 15 دقيقة: الدخول والستوب من أول 15 دقيقة مش من VWAP ولا أول 5 دقايق", () => {
  for (const main of ["orb", "vwap", null]) for (const st of ["waitBreak", "triggered"]) {
    const r = scanRow(Object.assign({}, RES, { main, vw: VW, g: g15({ status: st, plan: { entry: 48.2, stop: 47.1, target: 50.4 } }) }));
    const p = ctx.dayLongPlanParts(r).plan, h = ctx.dayLongCard(r, 0, "long");
    assert.ok(p, main + "/" + st);
    assert.strictEqual(p.entry, 48.2); assert.strictEqual(p.stop, 47.1);
    assert.ok(h.includes("أول 15 دقيقة") && !h.includes("أمر شراء محدد عند الـ VWAP") && !h.includes("أمر شراء عند كسر قمة أول 5 دقايق"), "الكلام مش عن نفس الإشارة");
    assert.ok(h.includes("data-daylog="));
  }
});
await t("دخول الكارت مالوش خطة وسعر المستخدم ليه: زرار الصفقة بيظهر على سعره بس", () => {
  const r = scanRow(Object.assign({}, RES, { main: "vwap", vw: VW, g: g15({ status: "waitBreak", plan: { entry: 48.2, stop: 47.1, target: 50.4 } }) }));
  const res = ctx.dayLongPlanParts(r).plan.target, hi = +(res - 1).toFixed(2);
  const bad = Object.assign({}, r, { g: g15({ status: "waitBreak", plan: { entry: hi, stop: 47.1, target: 60 } }) });
  assert.strictEqual(ctx.dayLongPlanParts(bad).plan, null); assert.ok(ctx.dayLongPlanParts(bad, 48.2).plan);
  noTrade(ctx.dayLongCard(bad, 0, "long"), "من غير سعر مكتوب");
  ctx.__bhType("long", bad, 48.2);
  const h = ctx.dayLongCard(bad, 0, "long");
  assert.ok(h.includes('data-daylog="long:0:paper"') && h.includes('value="48.2"'), "الزرار أو السعر المكتوب ضاع");
  ctx.__bhType("long", bad, hi);
  const h2 = ctx.dayLongCard(bad, 0, "long");
  assert.ok(!h2.includes("data-daylog=") && h2.includes("مفيش صفقة على السعر ده"), "سعر من غير خطة لازم يقول السبب");
  ctx.__bhType("long", bad, null);
});
await t("Gainers بنفس قاعدة المكسب والخسارة: مقاومة من 50$ لـ100$، وإلا 50$، ومقاومة قبلها = مفيش خطة", () => {
  const near = lo => lo ? [{ tf: "D", kind: "res", lo, hi: lo + 0.2 }, { tf: "5m", kind: "res", lo: 9.3, hi: 9.4 }] : [];
  const at = lo => scanRow({ price: 9, atrF: { D: 0.4 }, zone: { status: "noZone", best: null, plan: null, near: near(lo) }, g: g15({ status: "waitBreak", orHigh: 9, orLow: 8.4, plan: { entry: 9, stop: 8.4, target: 10.2 } }) });
  /* ستوب 0.60: 25$ ÷ 0.60 = 41.7 -> 42 سهم، خسارة 25.20$، ومكسب 50$ محتاج 1.20 فوق الدخول (ضعف الخسارة) */
  const go = lo => { const x = ctx.dayLongPlanParts(at(lo)), p = x.plan; return p ? [x.src, p.shares, p.loss, p.target, p.profit] : [x.src, x.res, x.min]; };
  assert.deepStrictEqual(go(10.8), ["at", 42, 25.2, 10.8, 75.6]);
  assert.deepStrictEqual(go(null), ["gain", 42, 25.2, 10.2, 50.4]);
  assert.deepStrictEqual(go(12), ["gain", 42, 25.2, 10.2, 50.4], "مقاومة بعد الـ100$ مش هدف");
  assert.deepStrictEqual(go(9.8), ["res", 9.8, 10.2]);
  assert.deepStrictEqual(go(9.3), ["gain", 42, 25.2, 10.2, 50.4], "مستوى أقرب من 1 ATR يومي مش مقاومة، وفريم 5 دقايق للرسم بس");
  const h = ctx.dayLongCard(at(9.8), 0, "long"), ok = ctx.dayLongCard(at(null), 0, "long");
  noTrade(h, "مقاومة قبل الـ50$"); assert.ok(h.includes("مقاومة قبل الهدف: $9.80"), "السبب مش مكتوب");
  assert.ok(ok.includes("الهدف: مكسب 50$") && ok.includes("الخسارة الفعلية عند الستوب $25.20") && !ok.includes("1:2"), "الكلام مش عن القاعدة الجديدة");
  assert.strictEqual(ctx.sharesWarn("long", at(null), { entry: 9, stop: 8.4, shares: 42 }), "", "العدد المقترح نفسه من غير تحذير");
});
await t("سيولة Gainers: الأكبر من متوسط 20 يوم وتداول النهارده، والورقي التلقائي محتاج 10 مليون$", async () => {
  assert.strictEqual(ctx.dayDollar({ g: { dv20: 3e6 }, dolNow: 12e6 }), 12e6); assert.strictEqual(ctx.dayDollar({ g: { dv20: 15e6 }, dolNow: 2e6 }), 15e6);
  assert.strictEqual(ctx.dayDollar({ g: { dv20: 3e6 } }), 3e6); assert.strictEqual(ctx.dayDollar({ dolNow: 4e6 }), 4e6); assert.strictEqual(ctx.dayDollar({}), null);
  const at = (dv20, dolNow) => scanRow(Object.assign({}, RES, { dolNow, g: g15({ dv20, status: "triggered", trigger: { price: 48.2 }, plan: { entry: 48.2, stop: 47.1, target: 50.4 } }) }));
  for (const [r, k] of [[at(3e6, 8e6), 0], [at(3e6, 11e6), 1], [at(11e6, 1e6), 1]]) { ctx.__bhTrades([]); await ctx.gainersPaper([r]); assert.strictEqual(ctx.__bhTR().length, k); }
  ctx.__bhTrades([]);
});
await t("عدد الأسهم المكتوب: الخسارة والمكسب على العدد، والدخول والستوب والهدف زي ما هم، والكبير بيتحذّر منه", () => {
  const r = scanRow(Object.assign({}, RES, { main: "vwap", vw: VW, g: g15({ status: "waitBreak", plan: { entry: 48.2, stop: 47.1, target: 50.4 } }) }));
  const p = ctx.dayLongPlanParts(r).plan, q = ctx.planWithShares("long", p, 3);
  assert.strictEqual(q.shares, 3);
  for (const k of ["entry", "stop", "target"]) assert.strictEqual(q[k], p[k], k);
  assert.ok(Math.abs(q.loss - 3 * (p.entry - p.stop)) < 0.011, "الخسارة مش على العدد");
  assert.strictEqual(ctx.planWithShares("long", p, null), p, "الخانة الفاضية = المقترح");
  const m = payloadRow(), mp = ctx.maPlanFor(m), mq = ctx.planWithShares("ma", mp, 2);
  assert.strictEqual(mq.shares, 2); assert.strictEqual(mq.loss, 3.55); assert.strictEqual(mq.profit, 8.78);
  assert.ok(ctx.maCard(m, 0).includes('data-dayshares="ma:0"') && ctx.maCard(m, 0).includes('placeholder="11"'));
  const h0 = ctx.dayLongCard(r, 0, "long");
  assert.ok(h0.includes(`data-dayshares="long:0" value="" placeholder="${p.shares}"`));
  ctx.__bhShares("long", r, 3);
  const h = ctx.dayLongCard(r, 0, "long");
  assert.ok(h.includes('value="3"') && h.includes("· 3 سهم ·") && !h.includes("خلي بالك"), "العدد المكتوب ضاع مع الرسم");
  ctx.__bhShares("long", r, 500);
  assert.ok(ctx.dayLongCard(r, 0, "long").includes("خلي بالك"), "عدد كبير من غير تحذير");
  ctx.__bhShares("long", r, null);
});
await t("«احسب بأرقامي»: الستوب والهدف زي الخطة والمبالغ على سعر وعدد المستخدم، والسعر برا الخطة بيترفض", () => {
  const m = payloadRow(), p = ctx.maPlanFor(m), e = +((p.entry + p.stop) / 2).toFixed(2);
  assert.strictEqual(ctx.qCalc("ma", m).on, false);
  ctx.__bhShares("ma", m, 40); ctx.__bhType("ma", m, e);
  const c = ctx.qCalc("ma", m), h = ctx.qCalcHTML({ calc: c, ck: "x" });
  assert.strictEqual(c.q.stop, p.stop); assert.strictEqual(c.q.target, p.target); assert.strictEqual(c.q.shares, 40);
  assert.ok(Math.abs(c.q.loss - 40 * (e - p.stop)) < 0.011 && Math.abs(c.q.profit - 40 * (p.target - e)) < 0.011, "المبالغ مش على العدد");
  assert.ok(c.warn.includes("خلي بالك") && h.includes("أسهمك"), "التحذير أو العدد مش باين");
  assert.ok(ctx.maCard(m, 0).includes(`value="${e}"`), "السعر المكتوب ضاع من الكارت");
  for (const bad of [p.stop, p.target]) {
    ctx.__bhType("ma", m, bad);
    assert.ok(ctx.qCalc("ma", m).bad && !ctx.qCalc("ma", m).q && ctx.maPlanFor(m, bad) === null, "سعر برا الخطة اتقبل: " + bad);
  }
  ctx.__bhShares("ma", m, null); ctx.__bhType("ma", m, null);
  const r = scanRow(Object.assign({}, RES, { main: "vwap", vw: VW, g: g15({ status: "waitBreak", plan: { entry: 48.2, stop: 47.1, target: 50.4 } }) }));
  ctx.__bhShares("long", r, 60);
  const g = ctx.qCalc("long", r), b = ctx.dayLongPlanParts(r).plan;
  assert.strictEqual(g.q.shares, 60); assert.strictEqual(g.q.target, b.target); assert.strictEqual(g.q.stop, b.stop);
  ctx.__bhShares("long", r, null);
});
await t("المصري: عدد الأسهم صحيح على الصف، والسعر المكتوب بيعيد الستوب والهدف بقاعدة 2 ATR و1:2، والصفقة بتتسجل بنفس الأرقام", async () => {
  const s = { t: "NINH", m: "EGX", price: 13.67, x: { stop: 12.69, target: 15.77, atr: 0.49, book: 50000, levelsSrc: { dR: [14.2, 15.77, 17] } } };
  const c = ctx.qCalc("eg", s), h = ctx.qCalcHTML({ calc: c, ck: "x" });
  assert.strictEqual(c.q.shares, 1828); assert.ok(!c.on && !c.warn && h.includes("1828") && h.includes("24,989") && !h.includes("$"), h);
  ctx.__bhState.shares = { NINH: 100.7 }; assert.strictEqual(ctx.qCalc("eg", s).q.shares, 100);
  ctx.__bhType("eg", s, 13.9);
  const q = ctx.qCalc("eg", s).q;
  assert.deepStrictEqual([q.stop, q.target, q.shares], [12.92, 17, 100]);   /* 15.77 بقت أقل من 1:2 */
  ctx.__bhTrades([]); await ctx.paperOpen(s);
  const z = ctx.__bhTR()[0]; assert.deepStrictEqual([z.entry, z.stop, z.target, z.shares], [13.9, 12.92, 17, 100]);
  ctx.__bhType("eg", s, 16.9); ctx.__bhTrades([]); await ctx.paperOpen(s);
  assert.ok(ctx.qCalc("eg", s).bad && !ctx.__bhTR().length, "سعر من غير مقاومة 1:2 اتقبل");
  ctx.__bhType("eg", s, null); ctx.__bhState.shares = { NINH: 5000 }; assert.ok(ctx.qCalc("eg", s).warn.includes("خلي بالك"));
  ctx.__bhState.shares = {}; ctx.__bhTrades([]);
});
await t("28 ديسمبر: سهم مؤهل بأرقام جلسة قديمة بيختفي من الأكثر نشاطاً", () => {
  const R = Date, at = iso => { ctx.Date = class extends R { constructor(...a) { a.length ? super(...a) : super(iso); } static now() { return R.parse(iso); } }; };
  const row = (ticker, day, over) => payloadRow(Object.assign({ ticker, price: 48, changePct: 7.33, relVolume: 1.28, dollar20: 154e6, volume: 5e6, priceDate: day, chgDate: day }, over));
  const D24 = "2026-12-24", D28 = "2026-12-28", S = ctx.__bhState, keep = [S.boardStocks, S.boardSession];
  const draw = (rows, sess) => { S.boardStocks = rows; S.boardSession = sess; return ctx.punchHTML(); };
  try {
    at("2026-12-27T15:00:00Z");   /* الأحد: الخميس هو آخر جلسة، فالقايمة عادية */
    let h = draw([row("ASST", D24), row("USAR", D24)], D24);
    assert.ok(h.includes("ASST") && h.includes("USAR") && h.includes(":paper"), "يوم الإجازة القايمة تفضل زي ما هي");
    for (const iso of ["2026-12-28T13:00:00Z", "2026-12-28T14:40:00Z"]) {   /* قبل الفتح، وبعده قبل أول فحص */
      at(iso); h = draw([row("ASST", D24), row("USAR", D24)], D24);
      assert.ok(!h.includes("ASST") && !h.includes("USAR") && h.includes("لسه مفيش أرقام لجلسة النهارده") && h.includes("24 ديسمبر"), iso);
      assert.ok(ctx.dayStatusLine("short").includes("مفيش سهم"), "سطر الحالة بيعدّ القديم");
    }
    at("2026-12-28T15:00:00Z");   /* لوحة النهارده وفيها صف لسه بأرقام الخميس */
    h = draw([row("ASST", D24, { volume: 9e6 }), row("USAR", D28)], D28);
    assert.ok(!h.includes("ASST") && h.includes("USAR") && h.includes(":paper"));
    assert.deepStrictEqual([...S.dayma.rows.map(x => x.ticker)], ["USAR"]);
    assert.ok(draw([row("USAR", D28, { changePct: 1 })], D28).includes("مفيش سهم مطابق"), "قايمة فاضية بأرقام النهارده ليها رسالتها");
    for (const iso of ["2026-12-28T22:00:00Z", "2026-12-29T06:00:00Z"]) { at(iso); assert.ok(draw([row("USAR", D28)], D28).includes("USAR"), iso); }
  } finally { ctx.Date = R; [S.boardStocks, S.boardSession] = keep; }
});
await t("Gainers والمصري: سهم أرقامه من جلسة أقدم بيترمي، وسهم الجلسة الشغالة بيفضل", () => {
  const R = Date, at = iso => { ctx.Date = class extends R { constructor(...a) { a.length ? super(...a) : super(iso); } static now() { return R.parse(iso); } }; };
  const long = iso => ctx.dayRowOld({ lastAt: R.parse(iso) }, "long"), pre = iso => ctx.dayRowOld({ preTime: iso }, "pre");
  try {
    at("2026-12-28T14:32:00Z");   /* الاثنين 9:32 نيويورك، والجلسة اللي قبلها الخميس */
    assert.strictEqual(long("2026-12-24T17:55:00Z"), true); assert.strictEqual(long("2026-12-28T14:30:00Z"), false);
    assert.strictEqual(ctx.dayRowOld({ lastAt: null }, "long"), false);
    at("2026-12-28T10:00:00Z");   /* 5:00 نيويورك */
    assert.strictEqual(pre("2026-12-24T21:00:00.000Z"), true); assert.strictEqual(pre("2026-12-28T09:55:00.000Z"), false);
    at("2026-12-27T15:00:00Z"); assert.strictEqual(long("2026-12-24T17:55:00Z"), false, "يوم الإجازة آخر جلسة بتفضل");
    at("2026-12-28T23:00:00Z"); assert.strictEqual(pre("2026-12-28T22:00:00.000Z"), false, "بعد الإقفال نفس اليوم");
    /* المصري: الأحد 27 و الاثنين 28 جلسات */
    at("2026-12-28T08:10:00Z");   /* 10:10 القاهرة وأول فحص لسه ما نزلش */
    assert.strictEqual(ctx.egMovesOld({ stale: false, dataTime: "2026-12-27 14:25" }), true); assert.strictEqual(ctx.egMovesOld({ stale: false, dataTime: "2026-12-28 10:00" }), false);
    assert.strictEqual(ctx.egMovesOld({ stale: true, dataTime: "2026-12-28 10:00" }), true); assert.strictEqual(ctx.egMovesOld({ stale: false, dataTime: null }), true);
    at("2026-12-28T06:00:00Z"); assert.strictEqual(ctx.egMovesOld({ stale: false, dataTime: "2026-12-27 14:25" }), false, "قبل الفتح: آخر جلسة");
  } finally { ctx.Date = R; }
});
await t("كارت Long: الصفقة الورقية بتتسجل بالعدد اللي مكتوب على الكارت", async () => {
  const s = { t: "ABC", m: "US", price: 10, x: { stop: 9, target: 13, size: { shares: 25 } } };
  ctx.__bhTrades([]); ctx.__bhState.shares = { ABC: 7 };
  await ctx.paperOpen(s); assert.strictEqual(ctx.__bhTR()[0].shares, 7);
  ctx.__bhTrades([]); ctx.__bhState.shares = {};
  await ctx.paperOpen(s); assert.strictEqual(ctx.__bhTR()[0].shares, 25);
  ctx.__bhTrades([]);
});
await t("سعر الدخول المكتوب وقت فتح الصفقة: بيتسجل هو، والستوب والهدف المنشورين ثابتين، وبرا الخطة بيترفض", async () => {
  const s = { t: "ABC", m: "US", price: 10, x: { stop: 9, target: 13, size: { shares: 25 } } };
  ctx.__bhTrades([]); ctx.__bhAsk = 9.6; await ctx.paperOpen(s);
  const z = ctx.__bhTR()[0]; assert.deepStrictEqual([z.entry, z.stop, z.target, z.shares, z.last], [9.6, 9, 13, 25, 10]);
  for (const bad of [9, 13, 8]) { ctx.__bhTrades([]); ctx.__bhAsk = bad; assert.ok((await ctx.paperOpen(s)).why && !ctx.__bhTR().length, "سعر برا الخطة اتقبل: " + bad); }
  const e = { t: "NINH", m: "EGX", price: 13.67, x: { stop: 12.69, target: 15.77, atr: 0.49, book: 50000, levelsSrc: { dR: [14.2, 15.77, 17] } } };
  ctx.__bhTrades([]); ctx.__bhAsk = 13.9; await ctx.paperOpen(e);
  const y = ctx.__bhTR()[0]; assert.deepStrictEqual([y.entry, y.stop, y.target], [13.9, 12.92, 17]);
  ctx.__bhAsk = undefined; ctx.__bhTrades([]);
});
await t("VWAP والدعم المشترك: الجملة والأرقام من نفس الإشارة", () => {
  const none = g15({ status: undefined, plan: null, why: ["gapSmall"] });
  const v = scanRow(Object.assign({}, RES, { main: "vwap", vw: VW, g: none }));
  assert.strictEqual(ctx.dayLongPlanParts(v).plan.entry, 47);
  assert.ok(ctx.dayLongCard(v, 0, "long").includes("أمر شراء محدد عند الـ VWAP"));
  const z = scanRow({ main: null, vw: { status: "late" }, orb: {}, g: none, zone: { status: "ok", best: { bot: 46.5, top: 46.9, tfs: ["D", "1h", "30m"] }, plan: { entry: 46.9, stop: 46.2 }, near: RES.zone.near } });
  const h = ctx.dayLongCard(z, 0, "long");
  assert.strictEqual(ctx.dayLongPlanParts(z).plan.entry, 46.9);
  assert.ok(h.includes("أمر شراء محدد عند الدعم المشترك") && !h.includes("أمر شراء محدد عند الـ VWAP"));
});

/* ---------- رسم شمعة الجاب: للاسترشاد بس ---------- */
const GDAY = [];
for (let k = 0; k < 80; k++) { const day = new Date(Date.UTC(2026, 7, 3) + k * 864e5).toISOString().slice(0, 10); GDAY.push([day, 8, 8.2, 7.8, 8.05, 1e6]); }
GDAY[20] = [GDAY[20][0], 9.9, 10.1, 9.6, 9.95, 1e6].map((v, i) => i === 3 ? 7.0 : v);
GDAY[40] = [GDAY[40][0], 10.4, 11.2, 7.8, 10.6, 1e6];
const gapStock = (o) => { const t0 = Date.UTC(2026, 11, 22, 14, 30) / 1000, bars5m = [];
  for (let k = 0; k < 12; k++) bars5m.push([t0 + k * 300, 10 + k * .02, 10.8 + k * .02, 9.7 + k * .02, 10.2 + k * .02, 5000]);
  return Object.assign({ ticker: "GAPX", name: "Gap X", prevClose: 8, price: 10.4, open: 10, bars5m, daily: GDAY.slice(-60), dailyOld: GDAY, news: [{ title: "Gap X wins contract", time: null }], filings: [] }, o || {}); };
await t("شمعة الجاب: الرسم موجود والخطة والترتيب ما اتغيروش", () => {
  const row = ctx.dayLongRow(gapStock());
  assert.ok(row.gapz && row.gapz.res && row.gapz.res.date === GDAY[40][0] && row.gapz.res.cross, "مقاومة قديمة متقاطعة");
  const h = ctx.dayLongCard(row, 0, "long");
  assert.ok(h.includes("data-gapchart") && h.includes('data-gz="candle"') && h.includes('data-gz="res"') && h.includes("data-gapcandle"));
  assert.ok(h.includes("للاسترشاد بس"));
  const bare = Object.assign({}, row, { gapz: null }), h0 = ctx.dayLongCard(bare, 0, "long");
  assert.ok(!h0.includes("data-gapchart"));
  assert.strictEqual(JSON.stringify(ctx.dayLongPlanParts(row)), JSON.stringify(ctx.dayLongPlanParts(bare)), "الخطة اتغيرت");
  const keys = x => (x.match(/<div class="keys">[\s\S]*?<div class="dayform">/) || [""])[0];
  assert.strictEqual(keys(h), keys(h0));
  const noOld = ctx.dayLongRow(gapStock({ dailyOld: undefined }));
  for (const f of ["g", "zone", "orb", "vw", "main", "ok", "atrF"]) assert.strictEqual(JSON.stringify(noOld[f]), JSON.stringify(row[f]), f + " اتأثر بالسنة الزيادة");
});
await t("من غير جاب 10% أو من غير شمعة 9:30: مفيش رسم", () => {
  assert.strictEqual(ctx.dayLongRow(gapStock({ prevClose: 9.8 })).gapz, null);
  const s = gapStock(); s.bars5m = s.bars5m.slice(1);
  assert.strictEqual(ctx.dayLongRow(s).gapz, null);
});
await t("الصفقة الورقية بتسجل الدعم القديم من غير ما تغير الأرقام", () => {
  assert.strictEqual(ctx.oldSupOf({}).state, "unknown");
  assert.strictEqual(ctx.oldSupOf({ gapz: { sup: null } }).state, "none");
  assert.strictEqual(ctx.oldSupOf({ gapz: { sup: { cross: true, date: "2026-10-01", lo: 1, hi: 2 } } }).state, "cross");
});

const ZF = JSON.parse(fs.readFileSync(path.join(DIR, "zone_fixture.json"), "utf8"));
const zRow = c => ctx.dayLongRow({ ticker: c.t, name: c.t, prevClose: c.daily[c.daily.length - 1][4], price: c.price, bars5m: c.bars5m, daily: c.daily, news: [], filings: [] });
const J = x => JSON.stringify(x);
await t("مستطيلات الرسم والتثبيت ما بيغيروش أي خطة (90 سهم حقيقي)", async () => {
  let plans = 0;
  for (const c of ZF) {
    ctx.__bhTrades([]);
    const row = zRow(c), bare = Object.assign({}, row, { draw: undefined });
    const parts = r => J([ctx.daySetup(r), ctx.dayLongPlanParts(r), ctx.dayLongPlanParts(r, r.price)]), before = parts(row);
    assert.strictEqual(before, parts(bare), c.t + ": الرسم غيّر الخطة");
    if (ctx.dayLongPlanParts(row, row.price).plan) plans++;
    await ctx.trSave(ctx.withZones({ id: "d_x", type: "real", status: "open", t: c.t, m: "US", opened: "2026-12-22", entry: c.price, shares: 1 }, row));
    assert.strictEqual(before, parts(row), c.t + ": الصفقة غيّرت الخطة");
  }
  assert.ok(plans > 10, "العينة مافيهاش خطط كفاية: " + plans);
});
await t("الصفقة بتثبت مستطيلات الشارت لحد ما تتقفل", async () => {
  ctx.__bhTrades([]);
  const c = ZF.find(c => zRow(c).draw.length > 3), row = zRow(c), other = Object.assign({}, row, { draw: [{ tf: "5m", kind: "sup", lo: c.price * .9, hi: c.price * .91 }, { tf: "5m", kind: "res", lo: c.price * 1.1, hi: c.price * 1.11 }] });
  const live = J(ctx.dayZonesForChart(other)), shown = ctx.dayZonesForChart(row);
  const z = ctx.withZones({ id: "d_1", type: "paper", status: "open", t: c.t, m: "US", opened: "2026-12-22", entry: c.price, stop: 1, target: 9, shares: 1 }, Object.assign({}, row, { zone: Object.assign({}, row.zone, { best: null }) }));
  await ctx.trSave(z);
  assert.strictEqual(J(z.zones.map(q => [q.tf, q.kind, q.lo, q.hi])), J(shown.map(q => [q.tf, q.kind, q.lo, q.hi])), "المحفوظ غير المرسوم");
  assert.strictEqual(J(ctx.dayZonesForChart(other)), J(z.zones), "الرسم اتحرك والصفقة مفتوحة");
  assert.ok(ctx.dayLongCard(other, 0, "long").includes('data-frozen="d_1"'));
  assert.ok(ctx.tradeZonesHTML(z).includes("مثبتة"));
  assert.ok(new RegExp("^" + c.t + " \\d{4}-\\d\\d-\\d\\d \\d\\d:\\d\\d " + +c.price.toFixed(4) + " 1 9$").test(ctx.tvTradeLine(z)), ctx.tvTradeLine(z));
  await ctx.trSave(Object.assign({}, z, { status: "closed", exit: 5 }));
  assert.strictEqual(J(ctx.dayZonesForChart(other)), live, "ما رجعش يتحدث بعد الإقفال");
  assert.ok(ctx.__bhTR()[0].zones.length, "المستويات اتمسحت مع الإقفال");
});
await t("صفقة أوتوماتيك بتحفظ مستوياتها ومش بتثبت الكارت، والحقيقية قبل الورقية", async () => {
  ctx.__bhTrades([]);
  const row = zRow(ZF[0]), mk = (id, type, auto) => ctx.withZones({ id, type, status: "open", t: ZF[0].t, m: "US", opened: "2026-12-22", entry: 1, shares: 1 }, row, auto);
  await ctx.trSave(mk("a", "paper", true)); assert.ok(ctx.__bhTR()[0].zones.length); assert.strictEqual(ctx.frozenTrade(ZF[0].t, "US"), null);
  await ctx.trSave(mk("r", "real")); await ctx.trSave(mk("p", "paper"));
  assert.strictEqual(ctx.frozenTrade(ZF[0].t, "US").id, "r"); assert.strictEqual(ctx.frozenTrade(ZF[0].t, "EGX"), null);
  ctx.__bhTrades([]);
});
await t("تسجيل الصفقة بينسخ سطور TradingView لوحده، قبل الحفظ، ولو الـlayout محفوظ بس", async () => {
  const row = zRow(ZF[0]), log = [], nav = ctx.navigator;
  ctx.navigator = { userAgent: "node", language: "ar", clipboard: { writeText: async v => { log.push(v); } } };
  const mk = (id, t, o) => Object.assign({ id, type: "paper", status: "open", t, m: "US", opened: "2026-12-22", entry: 2, stop: 1, target: 4, shares: 1 }, o);
  ctx.__bhTrades([]); ctx.__bhLayout(""); await ctx.__bhLog(mk("1", "AAA"), row); assert.strictEqual(log.length, 0, "نسخ من غير layout");
  ctx.__bhLayout("kOJlAvEE"); const p = ctx.__bhLog(mk("2", "BBB"), row); assert.strictEqual(log.length, 1, "النسخ لازم يبدأ جوه الدوسة"); await p;
  assert.strictEqual(log[0].split("\n").map(x => x.split(" ")[0]).join(), "AAA,BBB");
  await ctx.trSave(mk("1", "AAA", { status: "closed", openedAt: 1 })); await ctx.__bhLog(mk("3", "CCC", { type: "real" }), row);
  assert.strictEqual(log[1].split("\n").map(x => x.split(" ")[0]).join(), "BBB,CCC", "المقفولة لسه في السطور");
  ctx.navigator = nav; ctx.__bhLayout(""); ctx.__bhTrades([]);
});
await t("شارت اللوحة بيتثبت على مستويات الصفقة", async () => {
  const s = { t: "TST", m: "US", price: 10, x: { atr: .2, levelsSrc: { dS: [9.5], dR: [10.8], wS: [], wR: [] } } };
  const z = ctx.withZones({ id: "b1", type: "real", status: "open", t: "TST", m: "US", opened: "2026-12-22", entry: 10, shares: 1 }, s);
  assert.strictEqual(z.zones.length, 2); await ctx.trSave(z);
  const moved = Object.assign({}, s, { x: { atr: .2, levelsSrc: { dS: [9.9], dR: [10.3], wS: [], wR: [] } } });
  assert.strictEqual(J(ctx.chartZones(moved).map(q => q.lo)), J(z.zones.map(q => q.lo)));
  ctx.__bhTrades([]); assert.notStrictEqual(J(ctx.chartZones(moved).map(q => q.lo)), J(z.zones.map(q => q.lo)));
});

console.log(n + " tests passed");
process.exit(0);
})().catch(e => { console.error(e); process.exit(1); });
