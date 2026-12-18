async function extTab() {
  const host = $("list");
  host.innerHTML = '<div class="empty"><span class="spin"></span> ' + L("بجيب حركة ما قبل/بعد السوق…", "Loading pre/post market movers…") + '</div>';
  let d = null;
  try { d = await fetch("data/api/extended.json?v=" + Date.now(), { cache: "no-store" }).then(r => r.ok ? r.json() : null); } catch (e) {}
  if (!d || !d.stocks || !d.stocks.length) {
    host.innerHTML = '<div class="empty"><b>' + L("البيانات مش متاحة دلوقتي", "Data is not available right now") + '</b>' + esc((d && d.note) || "") + '</div>';
    return;
  }
  const col = v => v === "green" ? "var(--up)" : v === "red" ? "var(--down)" : "#d99a00";
  const head = '<div class="small" style="margin-bottom:8px">' + esc(d.sessionLabel || "") + ' · ' + esc(d.asOf || "") + ' · ' + esc(d.source || "") + '</div>';
  const rows = d.stocks.map(function (z) {
    return '<div class="card" style="display:block">'
      + '<div class="top"><span class="tk">' + esc(z.t) + '</span> <span class="small">' + esc(z.name || "") + '</span>'
      + ' <span class="num">' + f2(z.price) + '</span> <span class="num ' + (z.chg >= 0 ? "up" : "down") + '">' + pct(z.chg) + '</span></div>'
      + '<div class="meta2"><span class="chip">' + esc(d.sessionLabel || "") + ' · ' + L("حجم قليل", "thin volume") + '</span>'
      + ' <span class="small">' + esc(d.source || "") + ' · ' + esc(d.asOf || "") + '</span>'
      + ' <span class="small">' + L("قيمة التداول", "traded value") + ' ' + f2((z.vol || 0) * (z.price || 0) / 1e6) + 'M</span></div>'
      + '<div style="margin:8px 0;padding:8px 10px;border-radius:10px;background:var(--soft);border-inline-start:4px solid ' + col(z.verdict) + '">' + esc(z.verdictWhy || "") + '</div>'
      + (z.legs || []).map(function (g) {
          return '<div class="small" style="margin:2px 0">' + esc(g.k) + ': ' + esc(String(g.value || "—"))
            + (g.status === "na" ? ' <span style="opacity:.7">(' + esc(g.reason || "") + ')</span>' : '') + '</div>';
        }).join("")
      + '<button type="button" class="btn2" data-extdetail="' + esc(z.t) + '">' + L("تحليل كامل بالدعوم", "Full analysis with supports") + '</button>'
      + '</div>';
  }).join("");
  host.innerHTML = head + rows;
}

document.addEventListener("click", function (e) {
  const b = e.target.closest("[data-extdetail]");
  if (!b) return;
  const t = b.getAttribute("data-extdetail");
  const inp = document.getElementById("one");
  if (inp) inp.value = t;
  try { analyzeOne(); } catch (er) {}
  setTimeout(function () { try { state.tab = "all"; state.focus = t; save(); render(); } catch (er) {} }, 400);
});
