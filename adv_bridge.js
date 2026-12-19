/* يشغّل bh-adv.js نفسه على الأسهم اللي بتبعتله من بايثون، ويرجّع إشارات آخر جلسة.
   الاستخدام: echo '{"stocks":[...]}' | node adv_bridge.js   */
const A = require("./bh-adv.js");
let raw = "";
process.stdin.on("data", d => raw += d);
process.stdin.on("end", () => {
  let out = { signals: [], stocks: 0, error: null };
  try {
    const inp = JSON.parse(raw || "{}");
    const stocks = inp.stocks || [];
    const sig = [];
    for (const s of stocks) {
      let diag = null;
      try { diag = A.diagnose(s); } catch (e) { continue; }
      if (diag && diag.sig) {
        const x = Object.assign({ name: s.name || "" }, diag.sig);
        sig.push(x);
      }
    }
    sig.sort((a, z) => (a.type === z.type ? 0 : a.type === "earn" ? -1 : 1) || (a.type === "earn" ? (z.r2 - a.r2) : 0) || (a.t < z.t ? -1 : a.t > z.t ? 1 : 0));
    out = { signals: sig, stocks: stocks.length, error: null };
  } catch (e) {
    out.error = String(e && e.message || e);
  }
  process.stdout.write(JSON.stringify(out));
});
