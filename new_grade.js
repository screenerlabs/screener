/* NEW_GRADE: تعريفه الحرفي — pctRank و newScore و newRank و A/B/C الجديدة */
function pctRank(vals, v) {
  const a = vals.filter(z => z != null);
  if (v == null || a.length < 5) return null;
  return a.filter(z => z < v).length / a.length + a.filter(z => z === v).length / (2 * a.length);
}

function computeNewGrades(listIn) {
  const mk = cfg().mkt;
  const L = (listIn && listIn.length ? listIn : state.stocks).filter(s => mOf(s) === mk && s.st === "done" && s.x);
  if (!L.length) return;
  const fin = L.map(s => s.score);
  const atrp = L.map(s => s.x.atrPct != null ? -s.x.atrPct : null);
  const hi = L.map(s => s.x.hi52 != null ? s.x.hi52 : null);
  L.forEach((s, i) => {
    const r = [pctRank(fin, fin[i]), pctRank(atrp, atrp[i]), pctRank(hi, hi[i])].filter(v => v != null);
    s.x.newScore = r.length === 3 ? Math.round(r.reduce((a, b) => a + b, 0) / 3 * 100) : null;
  });
  const ns = L.map(s => s.x.newScore);
  L.forEach(s => { s.x.newRank = pctRank(ns, s.x.newScore); });
  L.forEach(s => {
    const x = s.x || {};
    const spike = (n(s.chg) != null && n(s.chg) >= 15) || (n(x.ret5) != null && n(x.ret5) >= 25);
    const blocked = !!(x.dilution || x.negNews);
    const ok = x.newRank != null && x.near && !spike && !blocked && !x.broken;
    x.gradeNew = ok ? (x.newRank >= 0.90 ? "A" : x.newRank >= 0.80 ? "B" : "C") : "C";
    x.grade = x.gradeNew;
  });
}

function hotList() {
  const mk = cfg().mkt;
  return state.stocks.filter(s => mOf(s) === mk && s.st === "done" &&
    ((n(s.chg) != null && n(s.chg) >= 15) || (n(s.x?.ret5) != null && n(s.x.ret5) >= 25)));
}
