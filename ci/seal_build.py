#!/usr/bin/env python3
"""آخر خطوة قبل الرفع: الموقع مكتمل؟ لو أيوه بيتكتب data/build.json بـcomplete:true، ولو لأ النشر بيقف.

الموقع بيتبني كله في فولدر على الرنر، وGitHub Pages بيبدّل الأرتيفاكت كله مرة واحدة. فالضمان المطلوب إن
الأرتيفاكت نفسه يكون كامل ومتسق، وده اللي بيتفحص هنا على الملفات النهائية بعد كل الخطوات اللي بتعدّلها:
  - صفحة البناء موجودة وعليها علامة الاكتمال، والجذر وversion.json بيشاوروا عليها هي
  - كل بناء قديم متساب كصفحة هو صفحة كاملة، ومفيش صفحة بترجّع للجذر لوحدها
  - كل JSON في data/ مقروء، ومفيش ملف نصه مكتوب (.part / .tmp)
  - اللوحات مكتوب جواها جلستها، وملف ما قبل الفتح (لو موجود) من شموع ما قبل الفتح

  python3 ci/seal_build.py --site site
"""
import argparse
import datetime as dt
import glob
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bh_session  # noqa: E402
from ci.build_info import is_complete  # noqa: E402


def text(p):
    try:
        return open(p, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError):
        return ""


def seal(site):
    errs, files = [], {}
    j = lambda rel: json.loads(text(os.path.join(site, rel)) or "null")
    try:
        ver, info = j("version.json") or {}, j("data/build.json") or {}
    except ValueError as e:
        return ["version.json / build.json: %s" % e], None
    b = ver.get("v")
    if not re.fullmatch(r"[0-9a-f]{7}", str(b or "")) or b != info.get("build"):
        errs.append("version.json بيشاور على %s والبناء اللي اتجهز %s" % (b, info.get("build")))
    elif not is_complete(os.path.join(site, b, "index.html"), b):
        errs.append("صفحة البناء %s مش كاملة" % b)
    if 'MINE = "%s"' % b not in text(os.path.join(site, "index.html")):
        errs.append("الجذر مش بيشاور على البناء %s" % b)
    for d in sorted(os.listdir(site)):
        page = text(os.path.join(site, d, "index.html")) if re.fullmatch(r"[0-9a-f]{7}", d) else ""
        if page and "location.replace(UP + id" not in page and not is_complete(os.path.join(site, d, "index.html"), d):
            errs.append("المسار %s لا صفحة كاملة ولا تحويلة سليمة" % d)
    for p in glob.glob(os.path.join(site, "data", "**", "*"), recursive=True):
        rel = os.path.relpath(p, site).replace(os.sep, "/")
        if p.endswith((".part", ".tmp")):
            errs.append("ملف نصه مكتوب: %s" % rel)
        if not p.endswith(".json") or rel == "data/build.json":
            continue
        raw = open(p, "rb").read()
        try:
            d = json.loads(raw)
        except ValueError:
            errs.append("مش JSON صالح: %s" % rel)
            continue
        if re.fullmatch(r"data/(api/)?(egx/)?[\w-]+\.json", rel) and isinstance(d, dict):
            files[rel] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                          "sessionDate": (d.get("dataSession") or {}).get("date"),
                          "fetchedAt": (d.get("dataSession") or {}).get("fetchedAt") or d.get("generated_at"),
                          "staleSince": (d.get("lastGood") or {}).get("staleSince")}
            if not files[rel]["sessionDate"]:
                print("::notice::%s لسه من نسخة قديمة، مش مكتوب جواه جلسته" % rel)
    for rel, mk in (("data/api/scan.json", "US"), ("data/api/egx/scan.json", "EGX")):
        if rel in files and not bh_session.session_of(j(rel), mk):
            errs.append("%s مش معروف من أنهي جلسة" % rel)
    if "data/api/scan_preopen.json" in files:
        why = bh_session.preopen_problem(j("data/api/scan_preopen.json"), j("data/api/scan.json"))
        if why:
            errs.append("scan_preopen.json مرفوض: %s" % why)
    return errs, {**info, "commit": ver.get("commit"), "complete": not errs,
                  "sealedAt": bh_session.iso(dt.datetime.now(dt.timezone.utc)), "files": files}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default=os.environ.get("SITE_DIR", "site"))
    a = ap.parse_args(argv)
    errs, out = seal(a.site)
    for e in errs:
        print("::error::البناء مش مكتمل: %s" % e)
    if errs:
        return 1
    with open(os.path.join(a.site, "data", "build.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("sealed: build %s, commit %s, %d data files" % (out["build"], out["commit"], len(out["files"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
