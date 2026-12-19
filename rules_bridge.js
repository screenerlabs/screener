/* يشغّل bh-rules.js نفسه للترتيب والتقدير — نفس الملف اللي الصفحة بتحمّله */
const R = require("./bh-rules.js");
let raw = "";
process.stdin.on("data", d => raw += d);
process.stdin.on("end", () => {
  try {
    const inp = JSON.parse(raw);
    const st = (inp.stocks || []).map(s => Object.assign({}, s));
    R.scoreUniverse(st, { spy20d: inp.spy20d });
    const top = R.pickTop(st, inp.top || 12).map(s => s.t);
    const out = st.map(s => ({
      t: s.t, newScore: s.x.newScore, newRank: s.x.newRank, grade: s.x.grade,
      gradeWhy: s.x.gradeWhy || [], fin: s.x.fin, atrPct: s.x.atrPct, hi52: s.x.hi52,
      univ: s.x.univ !== false, spike: !!s.x.spike, near: !!s.x.near, sup: s.x.sup, atr: s.x.atr,
      plan: s.x.plan || null
    }));
    process.stdout.write(JSON.stringify({ stocks: out, top: top }));
  } catch (e) {
    process.stderr.write("bridge error: " + (e && e.message));
    process.exit(1);
  }
});
