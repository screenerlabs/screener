#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""يحوّل صفحته لصفحتنا: نفس الشكل ونفس الحسابات، مع طبقة بيانات خارجية
(BH_ASK / BH_DB) بدل نداءات Claude. مفيش أي تعديل على التخطيط أو الـ SVG."""
import os
import re

SRC = "/downloads/index-full2-3a0f6944.html"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "site_index.html")

html = open(SRC, encoding="utf-8").read()

# 1) سكربت Claude المساعد في آخر الصفحة: يتشال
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
if "apple-touch-icon" not in html:
    html = html.replace(
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n' + head_extra, 1)

# 3) طبقة البيانات: سكربت منفصل قبل كود التطبيق
html = html.replace('<script>\n', '<script src="bh_data.js"></script>\n<script>\n', 1)

# 4) ask يروح لـ BH_ASK
ASK_OLD = 'const ask = p => sample.json(p, { webSearch: true, modelTier: "default", cache: false });'
ASK_NEW = ('const ask = p => window.BH_ASK(p);\n'
           '/* كل النداءات بقت من الملفات المنشورة — مفيش مفتاح API في المتصفح */')
assert ASK_OLD in html, "ask line not found"
html = html.replace(ASK_OLD, ASK_NEW, 1)

# 5) التشغيل: BH_DB بدل قاعدة بيانات Claude
INIT_NEW = '''/* التشغيل: BH_DB على الجهاز، والبيانات من BH_ASK */
sample = Object.assign(function (p) { return window.BH_ASK(p); }, {
  json: function (p) { return window.BH_ASK(p); },
  limits: async function () { return { webSearch: true }; }
});
db = window.BH_DB;
loadLog(); loadWL(); loadTR();
lock();
setStatus(readyMsg());
setTimeout(function () {
  var f = document.getElementById("foot");
  if (f) f.insertAdjacentHTML("beforeend", '<div class="small" style="margin-top:10px;opacity:.75">' + L("النسخة: ", "Build: ") + "__BUILD__" + '</div>');
}, 300);'''

pat = re.compile(r'\(async \(\) => \{\s*try \{ db = await window\.claude\?\.use\?\.\("db"\).*?\}\)\(\);\s*'
                 r'\(async \(\) => \{\s*try \{ sample = await window\.claude\?\.use\?\.\("sample"\).*?\}\)\(\);', re.S)
html, n = pat.subn(INIT_NEW, html, count=1)
print("init replaced:", n)

# 6) esc: الملف بيوصل بعد فك ترميز HTML
CORRECT = ('const esc = v => String(v ?? "").replace(/[&<>"\']/g, c => ({ "&": "&amp;", "<": "&lt;", '
           '">": "&gt;", \'"\': "&quot;", "\'": "&#39;" }[c]));')
html, k = re.subn(r'const esc = v => String\(v \?\? ""\)\.replace\([^\n]*', CORRECT, html, count=1)
print("esc repaired:", k)

open(OUT, "w", encoding="utf-8").write(html)
print("wrote", OUT, len(html), "bytes; window.claude refs:", html.count("window.claude"))
