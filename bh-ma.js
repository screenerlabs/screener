/* Most Active: أعلى قيمة تداول مع حركة حقيقية — من البايلود المنشور، مش من قايمة الذكاء الاصطناعي.
   قايمة واحدة من ترتيبين: أعلى 12 بمتوسط 20 جلسة + أعلى 12 بقيمة الجلسة (السعر × حجمها)، وكل صف عليه maTag بيقول جه من أنهي.
   التقدير ما يمنعش الظهور: سهم C بيدخل لو الحركة والسيولة موجودين، والتقدير وسبب عدم الأهلية بيبانوا على الكارت.
   Gainers ما بيتأثرش: فضل A/B بس.

   الكارت نفسه هو كارت الجاينرز: نفس الأقسام بنفس الترتيب. كل رقم هنا مقروء من صف البايلود المنشور
   (price, atr, atrPct, hi52, sma50, dollar20, levels, plan, nextEarnings) — المكتبة دي مابتحسبش
   تقدير ولا ستوب ولا هدف: دول زي ما هم في الملف. اللي بيتحسب هنا هو حجم الصفقة بس (sizeOf)، واللي مالهوش بيانات بيرجع null عشان الكارت
   يكتب «غير متاح» بسببه بدل ما يخفيه. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.BHMA = factory();
})(typeof self !== "undefined" ? self : this, function () {
  var RULES = { minPrice: 2, minDollar20: 150e6, minRel: 1.0, minAbsChg: 3, topN: 12,
    /* حجم الصفقة: 25$ خسارة عند الستوب وبحد 500$، وعدد الأسهم بيتقرب لأعلى رقم صحيح
       فالخسارة الفعلية ممكن تعدي الـ25$ شوية وبتبان زي ما هي. لو التقريب وصّلها لأكتر من 50$ أو الصفقة لأكتر من 1000$ = مفيش خطة. أقل من 100$ (ستوب أبعد من 25%) = الستوب بعيد، مفيش خطة.
       نفس الأرقام في us_screener.py (MA_RULE)، والاختبارات بتقارن الاتنين */
    maxLoss: 25, size: 500, minPos: 100, hardLoss: 50, hardSize: 1000,
    /* الهدف بيتحسب على السيرفر: أقرب مقاومة معتبرة لو مكسبها بين 50$ و100$، وإلا 50$، ومفيش خطة لو مقاومة قبل الـ50$ */
    gain: 50, gainMax: 100, commMin: 0.35, commPerShare: 0.0035, slipPct: 0.001 };
  /* أقسام الكارت بترتيبها — نفس ترتيب كارت الجاينرز. الاختبار بيتأكد إن الكارتين فيهم نفس الأقسام بنفس الترتيب. */
  var SECTIONS = ["signal", "head", "grade", "news", "catalyst", "setup", "chart", "levels", "plan", "form"];
  function num(v) {
    if (typeof v === "number") return isFinite(v) ? v : null;
    if (typeof v === "string" && v.trim() !== "" && isFinite(+v)) return +v;
    return null;
  }
  function r2(v) { return v == null ? null : Math.round(v * 100) / 100; }
  /* قيمة تداول الجلسة نفسها. قبل الفتح الحجم بيتنشر null، فالقيمة null مش صفر */
  function dollarToday(s) {
    var px = num(s && s.price), v = num(s && s.volume);
    return px != null && v != null && v > 0 ? px * v : null;
  }
  /* الأكبر من القيمتين: السهم بيدخل لو أي واحدة فيهم عدّت الحد */
  function dollarMax(s) {
    var a = num(s && s.dollar20), d = dollarToday(s);
    return a == null ? d : d == null ? a : Math.max(a, d);
  }
  function gaps(s) {
    s = s || {};
    var out = [];
    var px = num(s.price), dv = dollarMax(s), rel = num(s.relVolume), ch = Math.abs(num(s.changePct) == null ? 0 : num(s.changePct));
    if (px == null || px < RULES.minPrice) out.push("price");
    if (dv == null || dv < RULES.minDollar20) out.push("dollar");
    if (rel == null || rel < RULES.minRel) out.push("rel");
    if (ch < RULES.minAbsChg) out.push("move");
    return out;
  }
  function eligible(s) { return gaps(s).length === 0; }
  function rows(stocks, topN) {
    var ok = (stocks || []).filter(eligible), N = topN || RULES.topN;
    var top = function (val) {
      return ok.filter(function (s) { return val(s) >= RULES.minDollar20; })
        .sort(function (a, b) { return val(b) - val(a); }).slice(0, N);
    };
    var avg = top(function (s) { return num(s.dollar20) || 0; }), day = top(function (s) { return dollarToday(s) || 0; });
    var by = function (s) { var d = dollarToday(s); return d == null ? num(s.dollar20) || 0 : d; };
    return ok.filter(function (s) { return avg.indexOf(s) >= 0 || day.indexOf(s) >= 0; })
      .sort(function (a, b) { return by(b) - by(a); })
      .map(function (s) {
        var a = avg.indexOf(s) >= 0, d = day.indexOf(s) >= 0;
        return Object.assign({}, s, { maTag: a && d ? "both" : a ? "avg" : "today" });
      });
  }
  function inGainers(s) { return !!(s && (s.grade === "A" || s.grade === "B")); }

  /* ---------- المستويات: نفس شكل البايلود levels {dS,dR,wS,wR} = [[سعر, عدد اللمسات], ...] ---------- */
  var TF_OF = { dS: "1d", dR: "1d", wS: "1w", wR: "1w" };
  function levels(s) {
    s = s || {};
    var L = s.levels || {}, px = num(s.price), sup = [], res = [];
    var take = function (key, kind) {
      var a = L[key];
      if (!Array.isArray(a)) return;
      for (var i = 0; i < a.length; i++) {
        var it = a[i], v = Array.isArray(it) ? num(it[0]) : num(it), t = Array.isArray(it) && it.length > 1 ? num(it[1]) : null;
        if (v == null || !(v > 0)) continue;
        (kind === "sup" ? sup : res).push({ v: v, tf: TF_OF[key] || "1d", kind: kind, touches: t, key: key });
      }
    };
    take("dS", "sup"); take("wS", "sup"); take("dR", "res"); take("wR", "res");
    var nearestSup = null, nearestRes = null;
    sup.forEach(function (x) { if (px != null && x.v < px && (!nearestSup || x.v > nearestSup.v)) nearestSup = x; });
    res.forEach(function (x) { if (px != null && x.v > px && (!nearestRes || x.v < nearestRes.v)) nearestRes = x; });
    sup.sort(function (a, b) { return b.v - a.v; });
    res.sort(function (a, b) { return a.v - b.v; });
    return { sup: sup, res: res, nearestSup: nearestSup, nearestRes: nearestRes, count: sup.length + res.length };
  }

  /* ---------- الحجم: 25$ ÷ مسافة الستوب، وبحد 500$، متقرب لأعلى رقم صحيح (مفيش كسور أسهم) ---------- */
  function sizeOf(entry, stop) {
    var sh = Math.ceil(Math.min(RULES.size / entry, RULES.maxLoss / (entry - stop)) - 1e-6), pos = sh * entry;
    return { shares: sh, risk: r2(sh * (entry - stop)), capital: r2(pos),
      cost: r2(2 * Math.max(RULES.commMin, RULES.commPerShare * sh) + 2 * RULES.slipPct * pos) };
  }
  function tooFar(entry, stop) { return RULES.maxLoss / (entry - stop) * entry < RULES.minPos - 1e-6; }
  /* سهم غالي: التقريب لسهم كامل بيعدي حد الخسارة أو حجم الصفقة بكتير */
  function tooBig(entry, stop) { var z = sizeOf(entry, stop); return z.risk > RULES.hardLoss + 1e-6 || z.capital > RULES.hardSize + 1e-6; }
  /* الستوب أبعد من 5%، فالصفقة أصغر من 500$ عشان الخسارة */
  function isCut(entry, stop, z) { return RULES.maxLoss / (entry - stop) < RULES.size / entry - 1e-6 && z.capital < RULES.size; }
  function rawPlan(s) { return "maPlan" in s ? s.maPlan : s.plan; }   /* maPlan: الستوب عند أول دعم يومي. ملف أقدم منها = الخطة العامة */
  /* مفيش حجم مناسب: الستوب بعيد (صفقة بخسارة 25$ تبقى أقل من 100$) أو السهم غالي: {why, stop, pct, loss, cost}، وإلا null */
  function noSize(s) {
    s = s || {};
    var p = rawPlan(s), e = num(p ? p.entry : s.price), st = p ? num(p.stop) : null;
    if (!p) (((s.levels || {}).dS) || []).forEach(function (z) {
      var v = num(Array.isArray(z) ? z[0] : z);
      if (v > 0 && v < e && (st == null || v > st)) st = v;
    });
    var why = !(e > 0 && st > 0 && st < e) ? null : tooFar(e, st) ? "far" : tooBig(e, st) ? "big" : null, z = why && sizeOf(e, st);
    return why ? { why: why, stop: st, pct: r2((1 - st / e) * 100), shares: z.shares, loss: z.risk, cost: z.capital } : null;
  }

  /* نفس قاعدة المكسب والخسارة على دخول وستوب جاهزين (Gainers، قرار 26 ديسمبر) — نفس حساب ma_plan في us_screener.py.
     res: المقاومات اليومي المعتبرة (أبعد من 1 ATR). بترجع {shares, target, atRes} أو {why: "far"|"big"|"res", ...} */
  function gainPlan(entry, stop, res) {
    if (!(stop > 0) || !(entry > stop)) return null;
    if (tooFar(entry, stop)) return { why: "far" };
    if (tooBig(entry, stop)) return { why: "big" };
    var z = sizeOf(entry, stop), min = Math.ceil((entry + Math.max(RULES.gain, 2 * z.shares * (entry - stop)) / z.shares) * 100 - 1e-6) / 100, first = null;
    (res || []).forEach(function (v) { if (v > entry && (first == null || v < first)) first = v; });
    first = r2(first);
    if (first != null && first < min) return { why: "res", res: first, min: min };
    var at = first != null && (first - entry) * z.shares <= RULES.gainMax + 0.005;
    return { shares: z.shares, target: at ? first : min, atRes: at };
  }

  /* أقرب مقاومة يومي معتبرة منشورة فوق السعر: هي سبب «مقاومة قبل الهدف» */
  function firstRes(s) {
    s = s || {};
    var px = num(s.price), out = null;
    (((s.levels || {}).dR) || []).forEach(function (z) { var v = num(Array.isArray(z) ? z[0] : z); if (v > px && (out == null || v < out)) out = v; });
    return out;
  }

  /* ---------- الخطة: الدخول والستوب والهدف من الصف، والحجم من sizeOf ---------- */
  function plan(s) {
    s = s || {};
    var p = rawPlan(s);
    if (!p) return null;
    var entry = num(p.entry), stop = num(p.stop), target = num(p.target);
    if (entry == null || stop == null || target == null || !(entry > 0) || !(stop > 0) || !(target > 0) || !(stop < entry)) return null;
    if (tooFar(entry, stop) || tooBig(entry, stop)) return null;
    var z = sizeOf(entry, stop);
    return {
      entry: entry, stop: stop, target: target, rr: num(p.rr),
      shares: z.shares, risk: z.risk, cost: z.cost,
      capital: z.capital, maxCapital: RULES.size, riskBudget: RULES.maxLoss, cut: isCut(entry, stop, z),
      stopPct: r2(Math.abs((stop / entry - 1) * 100)), targetPct: r2((target / entry - 1) * 100),
      loss: z.risk, profit: r2((target - entry) * z.shares),
      maxDays: num(p.maxDays), frame: p.targetFrame || null
    };
  }
  /* نفس قاعدة الحجم لو المستخدم كتب سعر دخول مختلف.
     الستوب والهدف ما بيتغيروش: هما بتوع الخطة المنشورة. */
  function sizeAt(s, entry) {
    var p = plan(s);
    if (!p) return null;
    var e = num(entry);
    if (e == null || !(e > 0) || e <= p.stop) return p;
    var z = sizeOf(e, p.stop);
    return Object.assign({}, p, {
      entry: e, shares: z.shares, capital: z.capital, cut: isCut(e, p.stop, z),
      risk: z.risk, loss: z.risk, profit: r2((p.target - e) * z.shares),
      stopPct: r2(Math.abs((p.stop / e - 1) * 100)), targetPct: r2((p.target / e - 1) * 100),
      cost: z.cost
    });
  }

  /* ---------- قراءات الكارت: من نفس الصف، وأي حقل ناقص بيرجع null ---------- */
  function readings(s) {
    s = s || {};
    var px = num(s.price), sma50 = num(s.sma50), hi52 = num(s.hi52);
    return {
      price: px, chg: num(s.changePct), relVolume: num(s.relVolume), dollar20: num(s.dollar20), dollarToday: dollarToday(s),
      atr: num(s.atr), atrPct: num(s.atrPct), sma50: sma50, hi52: hi52,
      vsSma50Pct: (px != null && sma50) ? r2((px / sma50 - 1) * 100) : null,
      off52HighPct: hi52 != null ? r2((1 - hi52) * 100) : null,
      volume: num(s.volume), avgVolume: num(s.avgVolume), fin: num(s.fin)
    };
  }

  /* ---------- نتايج الشركة الجاية: تاريخ منشور من السيرفر، وعدد الأيام محسوب منه ---------- */
  function earnings(s, today) {
    s = s || {};
    var iso = s.nextEarnings ? String(s.nextEarnings).slice(0, 10) : null;
    if (!iso) return { date: null, days: null };
    var t = Date.parse(iso + "T00:00:00Z");
    if (!isFinite(t)) return { date: null, days: null };
    var base = today != null ? Date.parse(String(today).slice(0, 10) + "T00:00:00Z") : Date.now();
    if (!isFinite(base)) base = Date.now();
    return { date: iso, days: Math.round((t - base) / 864e5) };
  }

  return {
    RULES: RULES, SECTIONS: SECTIONS,
    dollarToday: dollarToday, dollarMax: dollarMax, gaps: gaps, eligible: eligible, rows: rows, inGainers: inGainers,
    levels: levels, plan: plan, sizeAt: sizeAt, sizeOf: sizeOf, gainPlan: gainPlan, noSize: noSize, firstRes: firstRes, readings: readings, earnings: earnings
  };
});
