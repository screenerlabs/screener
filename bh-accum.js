/* خطة مود «تجميع». السيرفر بينشرها على إقفال الجلسة (accum.py)، والصفحة بتعيدها هنا لو المستخدم كتب سعر دخول تاني:
   مسافة الستوب ثابتة زي المنشورة، والعدد والهدف بيتحسبوا على السعر الجديد. نفس حساب plan() في accum.py، والاختبارات بتقارن الاتنين. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.BHAccum = factory();
})(typeof self !== "undefined" ? self : this, function () {
  var RULES = { size: 500, maxLoss: 25, minPos: 100, hardLoss: 50, hardSize: 1000, gain: 50, egSize: 25000, egLoss: 2500, egGain: 1.5, egDays: 40, maxDays: 20 };
  /* {entry, stop, target, shares, value, loss, profit, maxDays} أو {why: "far" | "big"} */
  function planAt(market, entry, dist) {
    var R = RULES, sh, gain;
    if (!(entry > 0) || !(dist > 0) || !(dist < entry)) return { why: "far" };
    if (market === "EGX") {
      sh = Math.floor(Math.min(R.egSize / entry, R.egLoss / dist) + 1e-9);
      if (sh < 1) return { why: "big" };
      gain = R.egGain * dist;
    } else {
      if (R.maxLoss / dist * entry < R.minPos) return { why: "far" };
      sh = Math.ceil(Math.min(R.size / entry, R.maxLoss / dist) - 1e-6);
      if (sh * dist > R.hardLoss || sh * entry > R.hardSize) return { why: "big" };
      gain = Math.max(R.gain, 2 * sh * dist) / sh;
    }
    return { entry: entry, stop: entry - dist, target: entry + gain, shares: sh, value: sh * entry, loss: sh * dist, profit: sh * gain, maxDays: market === "EGX" ? R.egDays : R.maxDays };
  }
  return { RULES: RULES, planAt: planAt };
});
