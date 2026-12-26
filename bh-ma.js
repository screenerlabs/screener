/* Most Active: أعلى قيمة تداول مع حركة حقيقية — من البايلود المنشور، مش من قايمة الذكاء الاصطناعي.
   قايمة واحدة من ترتيبين: أعلى 12 بمتوسط 20 جلسة + أعلى 12 بقيمة الجلسة (السعر × حجمها)، وكل صف عليه maTag بيقول جه من أنهي.
   التقدير ما يمنعش الظهور: سهم C بيدخل لو الحركة والسيولة موجودين، والتقدير وسبب عدم الأهلية بيبانوا على الكارت.
   Gainers ما بيتأثرش: فضل A/B بس.

   الكارت نفسه هو كارت الجاينرز: نفس الأقسام بنفس الترتيب. كل رقم هنا مقروء من صف البايلود المنشور
   (price, atr, atrPct, hi52, sma50, dollar20, levels, plan, nextEarnings) — المكتبة دي مابتحسبش خطة
   ولا تقدير ولا ستوب ولا هدف: الخطة زي ما هي في الملف، واللي مالهوش بيانات بيرجع null عشان الكارت
   يكتب «غير متاح» بسببه بدل ما يخفيه. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.BHMA = factory();
})(typeof self !== "undefined" ? self : this, function () {
  var RULES = { minPrice: 2, minDollar20: 150e6, minRel: 1.0, minAbsChg: 3, topN: 12 };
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

  /* ---------- الخطة: مقروءة من plan في الصف، مفيش حساب جديد ---------- */
  function plan(s) {
    s = s || {};
    var p = "maPlan" in s ? s.maPlan : s.plan;   /* maPlan: الستوب عند أول دعم يومي. ملف أقدم منها = الخطة العامة */
    if (!p) return null;
    var entry = num(p.entry), stop = num(p.stop), target = num(p.target);
    if (entry == null || stop == null || target == null || !(entry > 0) || !(stop > 0) || !(target > 0)) return null;
    var sz = p.size || {}, shares = num(sz.shares), risk = num(sz.risk), cost = num(sz.est_round_trip_cost);
    return {
      entry: entry, stop: stop, target: target, rr: num(p.rr),
      shares: shares, risk: risk, cost: cost,
      capital: num(sz.capital), riskBudget: num(p.riskBudget),
      stopPct: r2(Math.abs((stop / entry - 1) * 100)), targetPct: r2((target / entry - 1) * 100),
      loss: risk != null ? r2(risk) : (shares != null ? r2((entry - stop) * shares) : null),
      profit: shares != null ? r2((target - entry) * shares) : null,
      maxDays: num(p.maxDays), frame: p.targetFrame || null
    };
  }
  /* نفس طريقة تحجيم البايلود (رأس المال وسقف المخاطرة اللي في الخطة) لو المستخدم كتب سعر دخول مختلف.
     الستوب والهدف ما بيتغيروش: هما بتوع الخطة المنشورة. */
  function sizeAt(s, entry) {
    var p = plan(s);
    if (!p) return null;
    var e = num(entry);
    if (e == null || !(e > 0) || e <= p.stop) return p;
    var byCap = p.capital != null ? p.capital / e : null;
    var byRisk = p.riskBudget != null ? p.riskBudget / (e - p.stop) : null;
    var sh = Math.min(byCap == null ? Infinity : byCap, byRisk == null ? Infinity : byRisk);
    if (!isFinite(sh) || sh <= 0) return p;
    sh = Math.floor(sh * 10000) / 10000;
    return Object.assign({}, p, {
      entry: e, shares: sh,
      risk: r2((e - p.stop) * sh), loss: r2((e - p.stop) * sh), profit: r2((p.target - e) * sh),
      stopPct: r2(Math.abs((p.stop / e - 1) * 100)), targetPct: r2((p.target / e - 1) * 100),
      cost: p.cost != null && p.shares ? r2(p.cost / p.shares * sh) : p.cost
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
    levels: levels, plan: plan, sizeAt: sizeAt, readings: readings, earnings: earnings
  };
});
