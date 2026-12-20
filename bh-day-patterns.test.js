// node bh-day-patterns.test.js — فحص أنماط الشموع والرسوم وتأكيدات الصعود على شموع مصنوعة
const D = require("./bh-day.js");
let ok = 0, bad = 0;
const is = (c, m) => (c ? ok++ : (bad++, console.log("FAIL", m)));
const near = (a, b, tol, m) => is(Math.abs(a - b) <= tol, `${m}: ${a} vs ${b}`);
const bar = (t, o, h, l, c, v) => ({ t, o, h, l, c, v });
const mk = (rows) => rows.map((r, i) => bar(1700000000000 + i * 300000, r[0], r[1], r[2], r[3], r[4]));

// 1) RSI: سلسلة صاعدة بالكامل = 100
const up = Array.from({ length: 20 }, (_, i) => 10 + i * 0.1);
is(D.rsi(up, 14).slice(-1)[0] === 100, "rsi all-up = 100");

// 2) hammer عند دعم: شمعة بجسم صغير وذيل سفلي طويل عند مستوى دعم
const flat = Array.from({ length: 12 }, (_, i) => [10, 10.05, 9.95, 10, 1000]);
const hammer = mk([...flat, [10.0, 10.02, 9.55, 10.015, 1500]]);
const p1 = D.patternSignals(hammer, {});
is(p1.some(x => x.name === "hammer"), "hammer detected");

// 3) ابتلاع صاعد
const eng = mk([...flat, [10.2, 10.25, 10.0, 10.05, 900], [10.0, 10.45, 9.95, 10.4, 2000]]);
is(D.patternSignals(eng, {}).some(x => x.name === "bullEngulfing"), "bullish engulfing detected");

// 4) نجمة الصباح
const ms = mk([...flat, [10.6, 10.65, 10.1, 10.15, 1800], [10.1, 10.15, 10.05, 10.1, 500], [10.12, 10.5, 10.1, 10.48, 1600]]);
is(D.patternSignals(ms, {}).some(x => x.name === "morningStar"), "morning star detected");

// 5) دوجي عند دعم
const dj = mk([...flat, [10.0, 10.06, 9.94, 10.005, 800]]);
is(D.patternSignals(dj, {}).some(x => x.name === "dojiAtSupport"), "doji at support detected");

// 6) قاع مزدوج مؤكد
const db = mk([
  [10, 10.2, 9.8, 10.0, 1000], [10, 10.1, 9.5, 9.7, 1200], [9.7, 10.1, 9.65, 10.0, 1400],
  [10, 10.3, 9.9, 10.2, 1100], [10.2, 10.35, 10.0, 10.1, 900], [10.1, 10.15, 9.55, 9.8, 1300],
  [9.8, 10.2, 9.75, 10.15, 1500], [10.15, 10.5, 10.1, 10.45, 1700]]);
const pdb = D.patternSignals(db, {});
const dbl = pdb.find(x => x.name === "doubleBottom");
is(!!dbl, "double bottom detected");
if (dbl) is(dbl.confirmed === true, "double bottom confirmed on the break");

// 7) تأكيدات الصعود الأربعة
const strongRows = [[10, 10.1, 9.9, 10, 800], [10, 10.2, 9.95, 10.1, 900], [10.1, 10.3, 10.05, 10.2, 1000],
  [10.2, 10.4, 10.15, 10.3, 1100], [10.3, 10.5, 10.25, 10.4, 1200], [10.4, 10.6, 10.35, 10.5, 1300],
  [10.5, 10.7, 10.45, 10.6, 1400], [10.6, 10.8, 10.55, 10.7, 1500], [10.7, 10.9, 10.65, 10.8, 1600],
  [10.8, 11.0, 10.75, 10.9, 1700], [10.9, 11.1, 10.85, 11.0, 1800], [11.0, 11.2, 10.95, 11.1, 1900],
  [11.1, 11.3, 11.05, 11.2, 2000], [11.2, 11.4, 11.15, 11.3, 2100], [11.3, 11.5, 11.25, 11.4, 2200],
  [11.4, 11.6, 11.35, 11.55, 5000]];
const strong = mk(strongRows);
const c1 = D.confirmUp(strong, 1000);
is(c1.items.length === 4, "four confirmations reported");
is(c1.items.find(i => i.k === "aboveVwap").ok, "above VWAP");
is(c1.items.find(i => i.k === "brokeHigh").ok, "broke the session high");
is(c1.items.find(i => i.k === "rsiUp").ok, "RSI above 50 and rising");
is(c1.items.find(i => i.k === "greenVol").ok, "green candle on above-average volume");
is(c1.ok === true, "all four pass together");
const weak = mk([...strongRows, [11.55, 11.56, 11.0, 11.05, 200]]);
const c2 = D.confirmUp(weak, 1000);
is(c2.ok === false && c2.passed < 4, "a weak candle fails the set");

// 8) الدخول المعلّق: أقرب مستوى تحت السعر (دعم أو VWAP)
const pe = D.pendingEntry(strong, {});
is(!!pe, "pending entry returned");
if (pe) { is(pe.level < 11.55, "entry below the price"); is(["support", "vwap"].includes(pe.kind), "entry kind is support or vwap"); }

// 9) أمر البيع المعلّق: مقاومة أو VWAP فوق السعر، الأقرب
const ps = D.pendingShortEntry(strong, {});
is(!!ps, "pending short entry returned");
if (ps) { is(ps.level > 11.55, "short entry above the price"); is(["resistance", "vwap"].includes(ps.kind), "short entry kind is resistance or vwap"); }

console.log(`${ok}/${ok + bad} pattern checks passed`);
process.exit(bad ? 1 : 0);
