/* NEW_GRADE: قاعدة التقدير الجديدة من باك تسته — متوسط ترتيب النسبة في 3 عوامل */
function pctRank(arr, val, higherBetter) {
  const n = arr.length;
  if (!n || val == null) return null;
  const v = arr.filter(x => x != null).sort((a, b) => a - b);
  if (!v.length) return null;
  let below = 0;
  v.forEach(x => { if (x < val) below++; });
  const p = below / Math.max(1, v.length - 1);
  return higherBetter ? p : 1 - p;
}

function computeNewGrades() {
  const mk = cfg().mkt;
  const list = state.stocks.filter(s => mOf(s) === mk && s.st === "done");
  if (!list.length) return;
  const fin = [], vol = [], prox = [];
  list.forEach(s => {
    const x = s.x || {};
    fin.push(n(s.score));
    const atr = n(x.atr), px = n(s.price);
    vol.push(atr != null && px ? atr / px : null);
    const hi = n(x.hi52w);
    prox.push(hi && px ? px / hi : null);
  });
  list.forEach(s => {
    const x = s.x || {};
    const atr = n(x.atr), px = n(s.price);
    const r1 = pctRank(fin, n(s.score), true);
    const r2 = pctRank(vol, atr != null && px ? atr / px : null, false);
    const r3 = pctRank(prox, n(x.hi52w) && px ? px / n(x.hi52w) : null, true);
    const parts = [r1, r2, r3].filter(v => v != null);
    s.newScore = parts.length ? parts.reduce((a, b) => a + b, 0) / parts.length : null;
    s.newParts = { fin: r1, vol: r2, prox: r3, n: parts.length };
  });
  const scored = list.filter(s => s.newScore != null).sort((a, b) => b.newScore - a.newScore);
  scored.forEach((s, i) => { s.newRank = scored.length > 1 ? 1 - i / (scored.length - 1) : 1; });
  scored.forEach(s => {
    const x = s.x || {};
    const px = n(s.price), atr = n(x.atr), sup = n(x.support);
    const nearSup = sup != null && atr != null && px != null && (px - sup) <= atr && !x.broke;
    const tooHot = (n(s.chg) != null && n(s.chg) >= 15) || (n(x.chg5) != null && n(x.chg5) >= 25);
    const blocked = !!(x.dilution || x.negNews || (x.sh && x.sh.block));
    let g = "C";
    if (s.newRank >= 0.90 && nearSup && !tooHot && !blocked) g = "A";
    else if (s.newRank >= 0.80 && nearSup && !tooHot && !blocked) g = "B";
    x.gradeNew = g;
    x.grade = g;
  });
}

function hotList() {
  const mk = cfg().mkt;
  return state.stocks.filter(s => mOf(s) === mk && ((n(s.chg) != null && n(s.chg) >= 15) || (n(s.x?.chg5) != null && n(s.x.chg5) >= 25)));
}
