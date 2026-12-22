#!/usr/bin/env python3
"""بعد النشر: كل ملف الصفحة بتقراه لازم يرجع 200 بمحتوى مش فاضي من الموقع الحي.

القايمة بتتطلّع من كود الصفحة اللي اتبنت (site/index.html) عن طريق نفس دوال verify_page.py،
فمفيش مسار مكتوب بإيد هنا. بيتشغّل بعد خطوة النشر في screener.yml وegx.yml.

  python3 ci/verify_paths_live.py --site site --base https://screenerlabs.github.io/screener --market us
"""
import argparse
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import verify_page  # noqa: E402


def get(url):
    req = urllib.request.Request(url, headers={"Cache-Control": "no-cache", "User-Agent": "besshawk-paths"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.read()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default=os.environ.get("SITE_DIR", "site"))
    ap.add_argument("--base", default="https://screenerlabs.github.io/screener")
    ap.add_argument("--market", default=os.environ.get("MARKET", "us"), choices=["us", "egx"])
    a = ap.parse_args(argv)
    base = a.base.rstrip("/")
    lits, tmpl = verify_page.page_reads(a.site)
    try:
        session = json.load(open(os.path.join(a.site, "data/api/scan.json"), encoding="utf-8")).get("session") or ""
    except Exception:
        session = ""
    t = verify_page.first_ticker(a.site, a.market)
    paths = []
    for rel in lits:
        if rel == "data/api/verify.json":
            continue
        if rel.startswith("data/api/egx/") and a.market != "egx":
            print("SKIP %s — لوحة مصر مش من مسؤولية تشغيل الأمريكي" % rel)
            continue
        if rel.endswith("scan_preopen.json") and session != "premarket":
            print("SKIP %s — الجلسة %s مش ما قبل الافتتاح" % (rel, session or "?"))
            continue
        paths.append(rel)
    # تشغيل الأمريكي لازم يسيب شموع المصري زي ما هي (قاعدة التوارث في مسار النشر)
    egx_soft = False
    if a.market != "egx":
        et = verify_page.first_ticker(a.site, "egx")
        if et:
            if os.path.isdir(os.path.join(a.site, "data", "api", "egx", "tech")):
                paths.append("data/api/egx/tech/" + et + ".json")
            else:
                egx_soft = True
                print("WARN data/api/egx/tech — لوحة مصر منشورة من غير شموع (عطل عندها) — تحذير مش مانع")
    for pre in tmpl:
        is_egx_pre = pre.startswith("data/api/egx/")
        if is_egx_pre and a.market != "egx":
            print("SKIP %s<t>.json — لوحة مصر مش من مسؤولية تشغيل الأمريكي" % pre)
            continue
        if (not is_egx_pre) and a.market == "egx":
            print("SKIP %s<t>.json — لوحة أمريكا مش من مسؤولية تشغيل المصري" % pre)
            continue
        tt = verify_page.first_ticker(a.site, "egx" if is_egx_pre else "us")
        if tt:
            paths.append(pre + tt + ".json")
    bad = 0
    for rel in paths:
        url = "%s/%s?cb=%d" % (base, rel, int(time.time()))
        try:
            code, body = get(url)
            size = len(body or b"")
            ok = code == 200 and size > 2
            try:
                json.loads(body.decode("utf-8"))
            except Exception:
                ok = False
                why = "مش JSON"
            else:
                why = "%d بايت" % size
        except Exception as e:
            code, ok, why = getattr(e, "code", 0), False, str(e)
        print("%-5s %s -> %s (%s)" % ("OK" if ok else "FAIL", rel, code, why))
        if not ok:
            bad += 1
    print("مسارات الصفحة الحي: %d، فشل %d" % (len(paths), bad))
    if bad:
        print("::error::فيه %d ملف من ملفات الصفحة مش راجع 200 من الحي" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
