/* Most Active: أعلى قيمة تداول مع حركة حقيقية — من البايلود المنشور، مش من قايمة الذكاء الاصطناعي.
   التقدير ما يمنعش الظهور: سهم C بيدخل لو الحركة والسيولة موجودين، والتقدير وسبب عدم الأهلية بيبانوا على الكارت.
   Gainers ما بيتأثرش: فضل A/B بس. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.BHMA = factory();
})(typeof self !== "undefined" ? self : this, function () {
  var RULES = { minPrice: 2, minDollar20: 150e6, minRel: 1.0, minAbsChg: 3, topN: 12 };
  function num(v) {
    if (typeof v === "number") return isFinite(v) ? v : null;
    if (typeof v === "string" && v.trim() !== "" && isFinite(+v)) return +v;
    return null;
  }
  function gaps(s) {
    s = s || {};
    var out = [];
    var px = num(s.price), dv = num(s.dollar20), rel = num(s.relVolume), ch = Math.abs(num(s.changePct) == null ? 0 : num(s.changePct));
    if (px == null || px < RULES.minPrice) out.push("price");
    if (dv == null || dv < RULES.minDollar20) out.push("dollar");
    if (rel == null || rel < RULES.minRel) out.push("rel");
    if (ch < RULES.minAbsChg) out.push("move");
    return out;
  }
  function eligible(s) { return gaps(s).length === 0; }
  function rows(stocks, topN) {
    return (stocks || []).filter(eligible)
      .sort(function (a, b) { return (num(b.dollar20) || 0) - (num(a.dollar20) || 0); })
      .slice(0, topN || RULES.topN);
  }
  function inGainers(s) { return !!(s && (s.grade === "A" || s.grade === "B")); }
  return { RULES: RULES, gaps: gaps, eligible: eligible, rows: rows, inGainers: inGainers };
});
