"""بينشر القشرة على مسار بيتغير مع كل بناء، والجذر صفحة صغيرة بتودّي على آخر نسخة.

السبب: GitHub Pages بيخلي المستند في الكاش 10 دقايق، فلازم كل بناء يكون على مسار جديد.
والجذر ما بيعتمدش على جافاسكريبت: التحويل مكتوب في الهيدر (meta refresh) وفي لينك حقيقي.
"""
import sys, os

site, build, basepath = sys.argv[1], sys.argv[2], sys.argv[3]

app = os.path.join(site, "index.html")
html = open(app, encoding="utf-8").read()
# <base> بيخلي كل المسارات النسبية (data/api، version.json، الأيقونات) ترجع لجذر الموقع
shell = html.replace("<head>", '<head>\n<base href="%s/">' % basepath, 1)
os.makedirs(os.path.join(site, build), exist_ok=True)
open(os.path.join(site, build, "index.html"), "w", encoding="utf-8").write(shell)
with open(os.path.join(site, "build.txt"), "w", encoding="utf-8") as fh:
    fh.write(build + "\n")

root = """<!doctype html>
<html lang="ar" dir="rtl"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="cache-control" content="no-store">
<meta http-equiv="refresh" content="0;url=./{b}/">
<title>BessHawk</title>
<link rel="manifest" href="manifest.webmanifest">
<link rel="apple-touch-icon" href="icon-180.png">
<style>html,body{{background:#120d0b;color:#f2e9e4;font-family:system-ui,sans-serif;margin:0}}
.w{{max-width:420px;margin:0 auto;padding:48px 20px;text-align:center}}
a{{color:#ff6b35;font-size:18px}}</style>
</head><body><div class="w">
<p>بنفتح آخر نسخة…</p>
<p><a href="./{b}/">افتح اللوحة — نسخة {b}</a></p>
<p style="font-size:11px;opacity:.6">{b}</p>
<script>
/* التحويل مكتوب فوق كـ meta refresh ولينك حقيقي، فالجافاسكريبت مش شرط.
   السكربت ده بس بيدوّر على نسخة أحدث من version.json لو النشر حصل بعد ما الصفحة دي اتخزنت.
   قواعد الأمان: (1) بنروح للنسخة اللي المؤشر بيشاور عليها بس لو مجلدها بيخدم صفحة كاملة
   (مش صفحة تحويل صغيرة) — عشان المؤشر لو اتأخر أو النسخة لسه مش مكتملة ما نلفّش في حلقة؛
   (2) تحويل واحد بالكتير في نفس التاب. */
(function () {{
  var KEY = "bh.ptr";
  try {{ if (sessionStorage.getItem(KEY)) return; }} catch (e) {{}}
  function realPage(url) {{
    return fetch(url, {{ method: "HEAD", cache: "no-store" }}).then(function (r) {{
      if (!r.ok) return false;
      var n = parseInt(r.headers.get("content-length") || "0", 10);
      if (n > 20000) return true;
      if (n > 0) return false;
      return fetch(url, {{ cache: "no-store" }}).then(function (r2) {{
        return r2.ok ? r2.text().then(function (t) {{ return t.length > 20000; }}) : false;
      }}).catch(function () {{ return false; }});
    }}).catch(function () {{ return false; }});
  }}
  try {{
    fetch("version.json?t=" + Date.now(), {{ cache: "no-store" }})
      .then(function (r) {{ return r.json(); }})
      .then(function (j) {{
        if (!j || !j.v || j.v === "{b}") return null;
        return realPage("./" + j.v + "/index.html").then(function (ok) {{
          if (!ok) return;                       // المؤشر بيشاور على نسخة مش مكتملة — نفضل على النسخة اللي في إيدينا
          try {{ sessionStorage.setItem(KEY, "1"); }} catch (e) {{}}
          location.replace("./" + j.v + "/" + location.search + location.hash);
        }});
      }})
      .catch(function () {{}});
  }} catch (e) {{}}
}})();
</script>
</div></body></html>
""".format(b=build)
open(app, "w", encoding="utf-8").write(root)

# أي مسار بناء قديم لسه موجود (أيقونة محفوظة على التليفون مثلاً) بيتحوّل للجذر،
# والجذر بيودّي على آخر نسخة. من غير جافاسكريبت ومن غير لفّة على نفسه.
import re
stub = """<!doctype html>
<html lang="ar" dir="rtl"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="cache-control" content="no-store">
<meta http-equiv="refresh" content="0;url=../">
<title>BessHawk</title>
<style>html,body{background:#120d0b;color:#f2e9e4;font-family:system-ui,sans-serif;margin:0}
.w{max-width:420px;margin:0 auto;padding:48px 20px;text-align:center}
a{color:#ff6b35;font-size:18px}</style>
</head><body><div class="w">
<p>النسخة دي قديمة — بنوديك على آخر نسخة…</p>
<p><a href="../">افتح آخر نسخة</a></p>
</div></body></html>
"""
n_old = 0
for name in sorted(os.listdir(site)):
    d = os.path.join(site, name)
    if not os.path.isdir(d) or name == build or not re.fullmatch(r"[0-9a-f]{7}", name):
        continue
    with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(stub)
    n_old += 1
print("shell written:", os.path.join(build, "index.html"), "root build:", build, "old build paths redirected:", n_old)
