#!/usr/bin/env python3
"""شموع الأسهم المصرية: أي ملف ناقص من فولدر النشر بيتجاب من الموقع الحي.

  python3 ci/carry_egx_charts.py --site site --live https://screenerlabs.github.io/screener/

ملفات data/api/egx/tech/<الرمز>.json بيكتبها تشغيل مصر بس، ومش في الـmanifest. تشغيل أمريكي بدأ
من غير نسخة الموقع السابقة كان بينشر اللوحة المصرية من غير شموعها، والشارت مش بيترسم لحد جلسة مصر الجاية.
الملف الموجود ما بيتلمسش، والملف اللي مش على الحي بيتقال عليه تحذير ومش بيوقف النشر.
"""
import argparse
import json
import os
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor


def tickers(egx):
    out = []
    for name in ("scan.json", "others.json"):
        try:
            with open(os.path.join(egx, name), encoding="utf-8") as f:
                rows = json.load(f).get("stocks") or []
        except (OSError, ValueError, AttributeError):
            continue
        out += [str(r.get("ticker") or "") for r in rows if isinstance(r, dict)]
    return sorted({t for t in out if t and "/" not in t and not t.startswith(".")})


def fetch(url):
    for last in (False, True):
        try:
            with urllib.request.urlopen(url, timeout=15) as r:
                return r.read()
        except OSError as e:
            if last or getattr(e, "code", None) == 404:
                raise


def carry(live, tech, ticker):
    try:
        raw = fetch(live.rstrip("/") + "/data/api/egx/tech/" + urllib.parse.quote(ticker) + ".json")
        if not json.loads(raw).get("bars"):
            return False
    except (OSError, ValueError, AttributeError):
        return False
    dst = os.path.join(tech, ticker + ".json")
    with open(dst + ".part", "wb") as f:
        f.write(raw)
    os.replace(dst + ".part", dst)
    return True


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="site")
    ap.add_argument("--live", required=True)
    a = ap.parse_args(argv)
    egx = os.path.join(a.site, "data", "api", "egx")
    tech = os.path.join(egx, "tech")
    names = tickers(egx)
    missing = [t for t in names if not os.path.exists(os.path.join(tech, t + ".json"))]
    if not missing:
        print("egx charts: all %d present" % len(names))
        return 0
    made = not os.path.isdir(tech)
    os.makedirs(tech, exist_ok=True)
    with ThreadPoolExecutor(12) as ex:
        got = sum(ex.map(lambda t: carry(a.live, tech, t), missing))
    if made and not got:
        os.rmdir(tech)      # البوابة بتفرّق بين «مفيش فولدر» (تحذير) و«الفولدر ناقص» (مانع)
    print("egx charts: %d of %d were missing, %d carried from the live site" % (len(missing), len(names), got))
    if got < len(missing):
        print("::warning::%d ملف شموع مصري ناقص ومش على الموقع الحي" % (len(missing) - got))
    return 0


if __name__ == "__main__":
    sys.exit(main())
