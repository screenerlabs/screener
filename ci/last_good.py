#!/usr/bin/env python3
"""آخر نسخة سليمة من ملفات اللوحة محفوظة في الريبو تحت data/last-good/.

  python3 ci/last_good.py --save --site site      # بعد الفحوص: يحدّث النسخة المحفوظة
  python3 ci/last_good.py --restore --site site   # قبل الفحوص: يكمّل أي ملف ناقص أو مكسور

الحفظ: ملف JSON سليم بس، ومش أقدم من المحفوظ. وبيتكتب مرة لكل جلسة، ومرة لما الجلسة تقفل، وكل 6 ساعات
(قبل كده كان 3 ميجا بتتكوميت مع كل تشغيل، وكل كوميت كان بيعمل نسخة جديدة من الصفحة).
الاسترجاع: الملف بيرجع ومكتوب جواه lastGood.staleSince، فالصفحة تقول «قديم من …» والحاجز ما يحسبهوش ملف جديد.
ملف ما قبل الفتح مش هنا عن قصد: نسخة أمس منه عمرها ما تنفع النهارده.
"""
import argparse
import datetime as dt
import json
import os
import sys

BOARD_FILES = [
    "data/api/scan.json", "data/api/verify.json",
    "data/api/news.json", "data/api/events.json", "data/api/egx/scan.json",
    "data/quick.json", "data/full.json", "data/perf.json",
]
STORE = os.path.join("data", "last-good")
RESAVE_HOURS = 6


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def when(j):
    try:
        return dt.datetime.fromisoformat(str((j or {}).get("generated_at")).replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def worth_saving(new, old):
    if not isinstance(new, dict) or "lastGood" in new:
        return False                       # نسخة مسترجعة مش نسخة جديدة
    if not isinstance(old, dict):
        return True
    a, b = when(new), when(old)
    if a and b and a < b:
        return False
    sa, sb = new.get("dataSession") or {}, old.get("dataSession") or {}
    if not (a and b) or sa.get("date") != sb.get("date"):
        return True
    return (sa.get("phase") == "closed" != sb.get("phase")) or a - b >= dt.timedelta(hours=RESAVE_HOURS)


def put(path, j):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump(j, f, ensure_ascii=False)
    os.replace(path + ".part", path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default=os.environ.get("SITE_DIR", "site"))
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--restore", action="store_true")
    a = ap.parse_args(argv)
    if a.save == a.restore:
        print("::error::choose exactly one of --save or --restore")
        return 2
    done = 0
    for rel in BOARD_FILES:
        src = os.path.join(a.site, rel)
        dst = os.path.join(STORE, os.path.basename(rel) if "/egx/" not in rel else "egx-" + os.path.basename(rel))
        site, kept = load(src), load(dst)
        if a.save:
            if worth_saving(site, kept):
                put(dst, site)
                done += 1
        elif site is None and isinstance(kept, dict):
            kept["lastGood"] = {"staleSince": kept.get("generated_at") or kept.get("asOf"),
                                "restoredAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
            put(src, kept)
            done += 1
            print("::warning::restored from the last good copy: %s (stale since %s)" % (rel, kept["lastGood"]["staleSince"]))
    print("last-good: %s %d of %d" % ("saved" if a.save else "restored", done, len(BOARD_FILES)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
