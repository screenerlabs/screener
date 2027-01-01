/* مود Pre Market: اختيار الأسهم من صفوف TradingView، ودمج تقديرات الأخبار (A/B) اللي السيرفر حسبها مع أسعار أحدث.
   select هنا نفس select في premarket.py، وtests/test_premarket.py بيقارن الاتنين على نفس الصفوف. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.BHPre = factory();
})(typeof self !== "undefined" ? self : this, function () {
  var ny = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" });
  var rnd = function (v, k) { var p = Math.pow(10, k); return Math.round(v * p) / p; };
  function pool(rows, today, R) {
    var out = [];
    rows.forEach(function (r) {
      var px = r.premarket_close, vol = r.premarket_volume, avg = r.average_volume_10d_calc;
      if (!r.premarket_time || ny.format(new Date(r.premarket_time * 1000)) !== today || !px || !vol || r.premarket_change == null) return;
      if (r.type !== "dr" && (r.typespecs || []).indexOf("common") < 0) return;
      if (px < R.minPrice || px * vol < R.minDollar) return;
      out.push({ t: r.name, name: r.description || "", price: rnd(px, 4), chg: rnd(r.premarket_change, 2), vol: vol, dollar: Math.round(px * vol),
        rel: avg ? rnd(vol / avg, 3) : null, close: r.close, high: r.premarket_high, low: r.premarket_low });
    });
    return out.sort(function (a, b) { return b.dollar - a.dollar; });
  }
  function pick(out, R) {
    var hot = out.filter(function (x) { return (x.rel || 0) >= R.hotRel; }).sort(function (a, b) { return b.rel - a.rel; }).slice(0, R.topRel), top = out.slice(0, R.topDollar);
    return top.concat(out.filter(function (x) { return hot.indexOf(x) >= 0 && top.indexOf(x) < 0; }));
  }
  function select(rows, today, R) { return pick(pool(rows, today, R), R); }
  var RANK = { A: 0, B: 2 }, rank = function (g) { return g in RANK ? RANK[g] : 1; };
  /* أسعار وسيولة أحدث + تقدير الأخبار من الملف. سهم دخل القايمة بعد آخر مراجعة، أو الملف من يوم تاني = unread من غير تقدير، مش B */
  function merge(file, fresh, today) {
    var same = file && file.dataSession && file.dataSession.date === today, was = {};
    (same ? file.stocks.concat(file.more || []) : []).forEach(function (s) { was[s.t] = s; });
    return fresh.map(function (x) {
      var o = was[x.t];
      return Object.assign({}, x, o ? { grade: o.grade, incomplete: o.incomplete, fresh: o.fresh, items: o.items, sec: o.sec, unread: !!o.unread, sup: o.sup } : { grade: null, unread: true, items: [], sec: [] });
    }).sort(function (a, b) { return rank(a.grade) - rank(b.grade) || b.dollar - a.dollar; });
  }
  /* فلتر الصفحة. سهم أخباره مش مؤكدة ما بيعديش على إنه A ولا B، وحجم مش معروف ما بيعديش حد الحجم */
  function pass(s, f) {
    var up = { up: [0, 1], up5: [5, 1], down: [0, -1], down5: [5, -1] }[f.chg], c = s.chg || 0;
    if (s.price < f.min || s.price > f.max || s.dollar < f.dollar) return false;
    if (f.rel > 0 && !(s.rel >= f.rel)) return false;
    if (f.news && (s.grade || "?") !== f.news) return false;
    if (up && !(c * up[1] > 0 && c * up[1] >= up[0])) return false;
    return f.chg !== "abs10" || Math.abs(c) >= 10;
  }
  /* القايمة المعروضة: الفلتر بيتطبق على كل اللي عدّى حد السيولة، وبعده بنختار الأعلى، فتضييق السعر بيملا القايمة من جوه الحدود مش بيفضّيها */
  function list(all, f, R) {
    return pick(all.filter(function (s) { return pass(s, f); }).sort(function (a, b) { return b.dollar - a.dollar; }), R)
      .sort(function (a, b) { return rank(a.grade) - rank(b.grade) || b.dollar - a.dollar; });
  }
  /* خطة قبل الفتح: شراء عند أقوى دعم (s.sup من premarket_plan.py)، وستوب تحت الدعم، وهدف ضعف المخاطرة، والصفقة ممكن تفضل لحد قفل السوق.
     للدراسة بس: TEST = نتيجة الاختبار، تعادل تقريباً بعد التكاليف.
     min = دقايق نيويورك دلوقتي، bad = خبر يمنع الخطة، D = BHDay (الحجم والعمولة). بترجع {plan, late, at} أو {why} */
  var PLAN = { minPrice: 2, maxPrice: 20, minChg: 5, from: 240, calm: 420, to: 550, minStop: 0.02, maxStop: 0.10, under: 0.995, rMult: 2 };
  var TEST = { days: 60, n: 249, win: 40, net: -0.1, stop: 50, target: 25, costPre: 0.5, costDay: 0.2, from: "2026-10-07", to: "2026-12-31",
    early: { n: 202, win: 30, net: -6.3 } };   /* الدخول قبل calm (7:00 نيويورك): خسارة واضحة، والكارت بيقولها */
  function plan(s, min, bad, D) {
    var R = PLAN, no = function (w) { return { why: w }; }, late = min > R.to, z = s.sup;
    if (late && !z) return no("late");
    if (!late) {
      if (min < R.from) return no("closed");
      if (!(s.price >= R.minPrice && s.price <= R.maxPrice)) return no("price");
      if (!(s.chg >= R.minChg)) return no("chg");
      if (bad) return no("news");
      if (!s.grade) return no("unsure");
      if (!z) return no("nosup");
    }
    var e = rnd(z.top, 2), stop = Math.floor(Math.min(z.bot * R.under, z.top * (1 - R.minStop)) * 100 + 1e-6) / 100;
    if ((e - stop) / e > R.maxStop) return no("wide");
    if (!late && s.price <= stop) return no("broken");
    var p = D.plan({ side: "long", entry: e, stop: stop, target: rnd(e + R.rMult * (e - stop), 2) });
    return p ? { plan: Object.assign(p, { away: rnd((1 - e / s.price) * 100, 1), tf: z.tf }), late: late, early: min < R.calm, at: !late && s.price <= e } : no("wide");
  }
  return { PLAN: PLAN, TEST: TEST, plan: plan, select: select, pool: pool, merge: merge, pass: pass, list: list };
});
