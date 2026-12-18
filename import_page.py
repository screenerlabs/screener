#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""يحوّل صفحته الجديدة (index-full) لصفحتنا: نفس الكود، بس بدل نداءات الذكاء الاصطناعي
وقاعدة بيانات Claude، بيقرا ملفاتنا المنشورة وبيخزّن على الجهاز."""
import os
import re

SRC = "/downloads/index-full-3f492dc5.html"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site_index.html")

html = open(SRC, encoding="utf-8").read()

# 1) نشيل سكربت Claude المساعد في آخر الصفحة
html = re.sub(r'<script type="module">const h=self\.claude\?\.hot.*?</script>', "", html, flags=re.S)

# 2) الهيد: مانيفست + أيقونة آيفون + لون الثيم
head_extra = (
    '<link rel="manifest" href="manifest.webmanifest">\n'
    '<link rel="apple-touch-icon" sizes="180x180" href="icon-180.png">\n'
    '<link rel="icon" type="image/png" sizes="192x192" href="icon-192.png">\n'
    '<meta name="theme-color" content="#0a090a">\n'
    '<meta name="apple-mobile-web-app-capable" content="yes">\n'
    '<meta name="mobile-web-app-capable" content="yes">\n'
    '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">\n'
    '<meta name="apple-mobile-web-app-title" content="BessHawk">\n'
)
if 'apple-touch-icon' not in html:
    html = html.replace('<meta name="viewport" content="width=device-width,initial-scale=1">',
                        '<meta name="viewport" content="width=device-width,initial-scale=1">\n' + head_extra, 1)

# 3) ask + قاعدة البيانات + sample
ASK_OLD = 'const ask = p => sample.json(p, { webSearch: true, modelTier: "default", cache: false });'
SHIM = r'''
/* ---------- طبقة البيانات: ملفاتنا المنشورة بدل نداءات الذكاء الاصطناعي ---------- */
const ask = async (p) => {
  const mk = /Egyptian Exchange|EGX|المصرية/.test(p) ? "EGX" : "US";
  const base = mk === "EGX" ? "data/api/egx/" : "data/api/";
  const tk = (p.match(/(?:stock|سهم)\s+([A-Z][A-Z0-9.\-]{0,9})/) || [])[1] || null;
  try {
    if (/"asOf"\s*:/.test(p) && /"stocks"/.test(p)) return await jget(base + "scan.json");
    if (/"priceA"/.test(p)) {
      if (!tk) throw { code: "no_data", message: "ticker not found" };
      const d = await jget(base + "fund/" + encodeURIComponent(tk) + ".json");
      d.fScore = (d.piotroski || {}).value ?? d.fScore ?? null;
      d.altmanZ = (d.altman || {}).value ?? d.altmanZ ?? null;
      d.insider = d.insider || d.insiders || null;
      return d;
    }
    if (/"bars"\s*:/.test(p)) {
      if (!tk) throw { code: "no_data", message: "ticker not found" };
      return await jget(base + "tech/" + encodeURIComponent(tk) + ".json");
    }
    if (/"level"\s*:/.test(p) || /regime/.test(p)) {
      const m = await jget("data/api/market_" + mk + ".json");
      const ix = m.index || {};
      return { level: n(ix.close), ma50: n(ix.ma50), ma200: n(ix.ma200), chg20: n(m.chg20),
        vix: n((m.vix || {}).level), index: ix.name || (mk === "EGX" ? "EGX30" : "S&P 500"), note: "" };
    }
    throw { code: "no_data", message: "no published file for this request" };
  } catch (e) {
    throw (e && e.code) ? e : { code: "http", message: String((e && e.message) || e) };
  }
};
async function jget(u) {
  const r = await fetch(u + (u.indexOf("?") < 0 ? "?v=" + Math.floor(Date.now() / 60000) : ""), { cache: "no-store" });
  if (!r.ok) throw { code: r.status === 404 ? "no_data" : "http", message: "HTTP " + r.status };
  return r.json();
}
/* قاعدة البيانات: نفس واجهة doc/collection اللي صفحته بتستخدمها، بس على الجهاز */
const DBK = "bh.db.";
const dbAll = c => { try { return JSON.parse(localStorage.getItem(DBK + c) || "{}"); } catch (e) { return {}; } };
const dbPut = (c, o) => { try { localStorage.setItem(DBK + c, JSON.stringify(o)); } catch (e) {} };
db = {
  doc: path => {
    const i = path.indexOf("/"), col = path.slice(0, i), id = path.slice(i + 1);
    return {
      get: async () => { const o = dbAll(col); return { exists: !!o[id], data: () => o[id] }; },
      set: async row => { const o = dbAll(col); o[id] = Object.assign({ id }, row); dbPut(col, o); return true; },
      delete: async () => { const o = dbAll(col); delete o[id]; dbPut(col, o); return true; }
    };
  },
  collection: col => ({ get: async () => ({ docs: Object.values(dbAll(col)).map(r => ({ data: () => r })) }) })
};
'''
assert ASK_OLD in html, "ask line not found"
html = html.replace(ASK_OLD, SHIM.strip(), 1)

# 4) التشغيل: بدل window.claude
INIT_OLD = '''(async () => {
  try { db = await window.claude?.use?.("db"); } catch (e) { db = null; }
  if (db) { loadLog(); loadWL(); loadTR(); } else { logLoaded = true; if (state.tab === "acc") render(); }
})();
(async () => {
  try { sample = await window.claude?.use?.("sample"); } catch (e) { sample = null; }
  if (!sample) { setStatus("<b>" + L("افتح التطبيق من داخل Claude حتى يعمل البحث.", "Open this app inside Claude for search to work.") + "</b>"); lock(); return; }
  let canSearch = false;
  try { canSearch = !!(await sample.limits())?.webSearch; } catch (e) {}
  if (!canSearch) { sample = null; setStatus("<b>" + L("البحث على الويب غير متاح في حسابك الآن، والتطبيق يحتاجه لجلب بيانات السوق الحية.", "Web search isn't available on your account right now, and the app needs it for live market data.") + "</b>"); lock(); return; }
  lock();
  setStatus(readyMsg());
})();'''
INIT_NEW = '''/* التشغيل: مفيش Claude — البيانات من ملفاتنا، والتخزين على الجهاز */
sample = { limits: async () => ({ webSearch: true }) };
loadLog(); loadWL(); loadTR();
lock();
setStatus(readyMsg());
/* بصمة النسخة */
setTimeout(() => {
  const f = document.getElementById("foot");
  if (f) f.insertAdjacentHTML("beforeend", '<div class="small" style="margin-top:10px;opacity:.75">' + L("النسخة: ", "Build: ") + "__BUILD__" + '</div>');
}, 300);'''
if INIT_OLD in html:
    html = html.replace(INIT_OLD, INIT_NEW, 1)
else:
    pat = re.compile(r'\(async \(\) => \{\s*try \{ db = await window\.claude\?\.use\?\.\("db"\).*?\}\)\(\);\s*\(async \(\) => \{\s*try \{ sample = await window\.claude\?\.use\?\.\("sample"\).*?\}\)\(\);', re.S)
    html, k = pat.subn(INIT_NEW, html, count=1)
    print("regex init replaced:", k)

# REPAIR_PLACEHOLDER
# REPAIR: الملف وصل بعد فك ترميز HTML، فبيرجّع الكيانات اللي كانت جوه السلاسل
_Q = chr(34) * 3
_old = 'const esc = v => String(v ?? "").replace(/[&<>' + chr(39) + ']/g, c => ({ "&": "&", "<": "<", ">": ">", ' + chr(39) + chr(34) + chr(39) + ': ' + _Q + ', "' + chr(39) + '": "' + chr(39) + '" }[c]));'
_new = 'const esc = v => String(v ?? "").replace(/[&<>' + chr(39) + ']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", ' + chr(39) + chr(34) + chr(39) + ': "&quot;", "' + chr(39) + '": "&#39;" }[c]));'
if _old in html:
    html = html.replace(_old, _new)
    print("repaired esc map")
else:
    print("esc map pattern not found")

open(OUT, "w", encoding="utf-8").write(html)
print("wrote", OUT, len(html), "bytes; claude refs left:", html.count("window.claude"))
