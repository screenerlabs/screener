#!/usr/bin/env python3
"""مؤشر النسخة (version.json) لازم يشاور على البناء اللي في الأرتيفاكت فعلاً، ومكتمل.

المشكلة اللي بيحمي منها: الأيقونة على التليفون بتفتح صفحة تحويل بتقرا version.json وتودّي
على النسخة اللي المؤشر بيقولها. لو المؤشر اتكتب قبل ما مجلد النسخة يكتمل (أو فضل من بناء
قديم)، الصفحة تفضل تلفّ من غير بيانات. هنا بنتأكد قبل الرفع إن:
  1) build.txt (اللي build_shell.py بيكتبه) موجود والنسخة اللي فيه مجلدها فيه index.html كامل،
  2) version.json.v = نفس النسخة، ولو مش كده بنصلحه لصالح البناء اللي في الأرتيفاكت.

  python3 ci/version_pointer.py --site site
"""
import argparse
import json
import os
import sys

MIN_INDEX = 20000          # صفحة حقيقية؛ صفحة التحويل ~700 بايت


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default=os.environ.get("SITE_DIR", "site"))
    a = ap.parse_args(argv)
    site = a.site
    bt = os.path.join(site, "build.txt")
    if not os.path.exists(bt):
        print("::error::build.txt مش موجود — مش عارف البناء اللي في الأرتيفاكت")
        return 1
    build = open(bt, encoding="utf-8").read().strip()
    if not build:
        print("::error::build.txt فاضي")
        return 1
    idx = os.path.join(site, build, "index.html")
    if not os.path.exists(idx):
        print("::error::مجلد البناء %s مفيهوش index.html — المؤشر مش هيتكتب" % build)
        return 1
    size = os.path.getsize(idx)
    if size < MIN_INDEX:
        print("::error::index.html بتاع %s حجمه %d بايت (أقل من %d) — مش صفحة كاملة" % (build, size, MIN_INDEX))
        return 1
    vp = os.path.join(site, "version.json")
    cur = {}
    if os.path.exists(vp):
        try:
            cur = json.load(open(vp, encoding="utf-8"))
        except Exception:
            cur = {}
    if cur.get("v") != build:
        print("  مؤشر النسخة كان %r — بنصلحه لـ %s (البناء اللي في الأرتيفاكت)" % (cur.get("v"), build))
        cur["v"] = build
        with open(vp, "w", encoding="utf-8") as f:
            json.dump(cur, f, ensure_ascii=False)
    print("version pointer ok: %s · index %d بايت · stocks %s" % (build, size, cur.get("stocks")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
