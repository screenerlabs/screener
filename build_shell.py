"""بينشر الصفحة على مسار بناء، والجذر صفحة صغيرة بتودّي على آخر بناء مكتمل.

  python3 build_shell.py SITE BUILD BASEPATH [KEEP ...]

اللفة اللي كانت بتحصل: الجذر متخزن في المتصفح 10 دقايق (max-age=600 من GitHub Pages) وبيودّي على بناء قديم،
والبناء القديم بقى تحويلة بترجّع للجذر المتخزن، فالاتنين يفضلوا يودّوا على بعض.

القواعد دلوقتي:
  - مفيش صفحة بترجّع للجذر. الكل بيسأل version.json (من غير كاش) ويروح على مسار البناء مباشرة.
  - التحويل على بناء جديد بس لو صفحته رجعت كاملة (علامة bh-build-complete في آخرها).
  - لو مش كاملة: الجذر يفتح البناء اللي نزل معاه، والصفحة القديمة تعرض لينك وتقف. مفيش محاولة لا نهائية.
  - KEEP: آخر بنائين بيفضلوا صفحات كاملة شغالة، مش تحويلات.
"""
import os
import re
import sys

from ci.build_info import marker

site, build, basepath = sys.argv[1], sys.argv[2], sys.argv[3]
keep = set(sys.argv[4:])

app = os.path.join(site, "index.html")
html = open(app, encoding="utf-8").read()
# <base> بيخلي كل المسارات النسبية (data/api، version.json، الأيقونات) ترجع لجذر الموقع
shell = html.replace("<head>", '<head>\n<base href="%s/">' % basepath, 1).rstrip() + "\n" + marker(build) + "\n"
os.makedirs(os.path.join(site, build), exist_ok=True)
with open(os.path.join(site, build, "index.html"), "w", encoding="utf-8") as f:
    f.write(shell)

with open(os.path.join(site, "build.txt"), "w", encoding="utf-8") as f:      # بيقراه ci/version_pointer.py
    f.write(build + "\n")

PAGE = """<!doctype html>
<html lang="ar" dir="rtl"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
@NOSCRIPT@<title>BessHawk</title>
<link rel="manifest" href="@UP@manifest.webmanifest">
<link rel="apple-touch-icon" href="@UP@icon-180.png">
<style>html,body{background:#120d0b;color:#f2e9e4;font-family:system-ui,sans-serif;margin:0}
.w{max-width:420px;margin:0 auto;padding:48px 20px;text-align:center}
a{color:#ff6b35;font-size:18px}</style>
</head><body><div class="w">
<p id="m">بنفتح آخر نسخة…</p>
<p><a id="l" href="@UP@@LINK@">افتح اللوحة</a></p>
<script>
(function () {
  var UP = "@UP@", MINE = "@MINE@";        /* MINE فاضي في صفحات البناء القديمة */
  var done = false;
  function go(id) { if (done) return; done = true; location.replace(UP + id + "/" + location.search + location.hash); }
  function get(u, how) {
    return new Promise(function (ok, no) {
      setTimeout(function () { no(new Error("timeout")); }, 8000);
      fetch(u, { cache: how }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.text(); }).then(ok, no);
    });
  }
  function fallback() {
    if (MINE) return go(MINE);
    document.getElementById("m").textContent = "النسخة الجديدة لسه بتتجهز. جرّب كمان دقيقة.";
    document.getElementById("l").href = UP;
  }
  get(UP + "version.json?t=" + Date.now(), "no-store").then(function (t) {
    var v = JSON.parse(t).v;
    if (!/^[0-9a-f]{7}$/.test(v || "")) throw new Error("version");
    if (v === MINE) return go(v);
    return get(UP + v + "/", "no-cache").then(function (h) {
      if (h.indexOf("bh-build-complete:" + v) < 0) throw new Error("incomplete");
      go(v);
    });
  }).catch(fallback);
})();
</script>
</div></body></html>
"""


def redirect(up, mine, noscript=""):
    return PAGE.replace("@NOSCRIPT@", noscript).replace("@UP@", up).replace("@LINK@", mine + "/" if mine else "").replace("@MINE@", mine)


with open(app, "w", encoding="utf-8") as f:
    f.write(redirect("./", build, '<noscript><meta http-equiv="refresh" content="0;url=./%s/"></noscript>\n' % build))

n_old = 0
for name in sorted(os.listdir(site)):
    d = os.path.join(site, name)
    if not os.path.isdir(d) or name == build or name in keep or not re.fullmatch(r"[0-9a-f]{7}", name):
        continue
    with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
        f.write(redirect("../", ""))
    n_old += 1
print("shell written: %s/index.html · kept as full pages: %s · old paths redirected: %d" % (build, " ".join(sorted(keep)) or "none", n_old))
