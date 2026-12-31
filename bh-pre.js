/* مود Pre Market: اختيار الأسهم من صفوف TradingView، ودمج تقديرات الأخبار (A/B) اللي السيرفر حسبها مع أسعار أحدث.
   select هنا نفس select في premarket.py، وtests/test_premarket.py بيقارن الاتنين على نفس الصفوف. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.BHPre = factory();
})(typeof self !== "undefined" ? self : this, function () {
  var ny = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" });
  var rnd = function (v, k) { var p = Math.pow(10, k); return Math.round(v * p) / p; };
  function select(rows, today, R) {
    var out = [];
    rows.forEach(function (r) {
      var px = r.premarket_close, vol = r.premarket_volume, avg = r.average_volume_10d_calc;
      if (!r.premarket_time || ny.format(new Date(r.premarket_time * 1000)) !== today || !px || !vol || r.premarket_change == null) return;
      if (r.type !== "dr" && (r.typespecs || []).indexOf("common") < 0) return;
      if (px < R.minPrice || px * vol < R.minDollar) return;
      out.push({ t: r.name, name: r.description || "", price: rnd(px, 4), chg: rnd(r.premarket_change, 2), vol: vol, dollar: Math.round(px * vol),
        rel: avg ? rnd(vol / avg, 3) : null, close: r.close, high: r.premarket_high, low: r.premarket_low });
    });
    out.sort(function (a, b) { return b.dollar - a.dollar; });
    var hot = out.filter(function (x) { return (x.rel || 0) >= R.hotRel; }).sort(function (a, b) { return b.rel - a.rel; }).slice(0, R.topRel), top = out.slice(0, R.topDollar);
    return top.concat(out.filter(function (x) { return hot.indexOf(x) >= 0 && top.indexOf(x) < 0; }));
  }
  var RANK = { A: 0, B: 2 }, rank = function (g) { return g in RANK ? RANK[g] : 1; };
  /* أسعار وسيولة أحدث + تقدير الأخبار من الملف. سهم دخل القايمة بعد آخر مراجعة، أو الملف من يوم تاني = unread من غير تقدير، مش B */
  function merge(file, fresh, today) {
    var same = file && file.dataSession && file.dataSession.date === today, was = {};
    (same ? file.stocks : []).forEach(function (s) { was[s.t] = s; });
    return fresh.map(function (x) {
      var o = was[x.t];
      return Object.assign({}, x, o ? { grade: o.grade, incomplete: o.incomplete, fresh: o.fresh, items: o.items, sec: o.sec } : { grade: null, unread: true, items: [], sec: [] });
    }).sort(function (a, b) { return rank(a.grade) - rank(b.grade) || b.dollar - a.dollar; });
  }
  return { select: select, merge: merge };
});
