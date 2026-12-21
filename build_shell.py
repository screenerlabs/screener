"""بينشر القشرة على مسار بيتغير مع كل بناء، والجذر بيحوّل على آخر نسخة.

السبب: GitHub Pages بيخلي المستند في الكاش 10 دقايق، فلازم كل بناء يكون على مسار جديد.
"""
import sys, os

site, build, basepath = sys.argv[1], sys.argv[2], sys.argv[3]

app = os.path.join(site, "index.html")
html = open(app, encoding="utf-8").read()
# <base> بيخلي كل المسارات النسبية (data/api، version.json، الأيقونات) ترجع لجذر الموقع
shell = html.replace("<head>", '<head>\n<base href="%s/">' % basepath, 1)
os.makedirs(os.path.join(site, build), exist_ok=True)
open(os.path.join(site, build, "index.html"), "w", encoding="utf-8").write(shell)

root = """<!doctype html>
<html lang="ar" dir="rtl"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="cache-control" content="no-store">
<title>BessHawk</title>
<link rel="manifest" href="manifest.webmanifest">
<link rel="apple-touch-icon" href="icon-180.png">
<style>html,body{background:#120d0b;color:#f2e9e4;font-family:system-ui,sans-serif;margin:0}
.w{max-width:420px;margin:0 auto;padding:48px 20px;text-align:center}
a{color:#ff6b35}</style>
</head><body><div class="w">
<p id="st">بنفتح آخر نسخة…</p>
<p style="font-size:11px;opacity:.6">%(build)s</p>
<script>
(async function () {
  var m = (location.search.match(/[?&]v=([0-9a-f]{7})/) || [])[1];
  var b = null;
  try {
    var r = await fetch("version.json?t=" + Date.now(), { cache: "no-store" });
    b = (await r.json()).v;
  } catch (e) {}
  var target = b || m;
  if (target) { location.replace("./" + target + "/" + location.search + location.hash); return; }
  document.getElementById("st").innerHTML =
    'تعذر فتح النسخة. <a href="./' + (m || "") + '/">حاول تاني</a>';
})();
</script>
</div></body></html>
""" % {"build": build}
open(app, "w", encoding="utf-8").write(root)
print("shell written:", os.path.join(build, "index.html"), "root redirect build:", build)
# verify 113435
