#!/usr/bin/env python3
"""آخر نسخة سليمة من ملفات اللوحة محفوظة في الريبو تحت data/last-good/.

الفكرة: أي رن فاشل أو نشر ناقص ما يضيّعش اللوحة. مع كل بناء بننسخ الملفات المحفوظة
لأي ملف ناقص، والصفحة بتعرض تاريخها («آخر تحديث … منذ X») بدل ما تطلع فاضي.

  python3 ci/last_good.py --save --site site      # بعد النشر: يحدّث النسخة المحفوظة
  python3 ci/last_good.py --restore --site site   # قبل النشر: يكمّل أي ملف ناقص

الملفات المحفوظة هي ملفات اللوحة (بالحجم الصغير): مش ملف لكل سهم — عشان الريبو ما يتضخمش
بالشكل اللي بيخلي كل بناء يضيف ميجابايتات.
"""
import argparse
import json
import os
import shutil
import sys

BOARD_FILES = [
    "data/api/scan.json", "data/api/scan_preopen.json", "data/api/verify.json",
    "data/api/news.json", "data/api/events.json", "data/api/egx/scan.json",
    "data/quick.json", "data/full.json", "data/perf.json",
]
STORE = os.path.join("data", "last-good")


def ok_json(p):
    try:
        with open(p, encoding="utf-8") as f:
            json.load(f)
        return True
    except Exception:
        return False


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default=os.environ.get("SITE_DIR", "site"))
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--restore", action="store_true")
    a = ap.parse_args(argv)
    if a.save == a.restore:
        print("::error::choose exactly one of --save or --restore")
        return 2
    saved = restored = skipped = 0
    for rel in BOARD_FILES:
        src = os.path.join(a.site, rel)
        dst = os.path.join(STORE, os.path.basename(rel) if "/egx/" not in rel else "egx-" + os.path.basename(rel))
        if a.save:
            if os.path.exists(src) and ok_json(src):
                os.makedirs(STORE, exist_ok=True)
                shutil.copy2(src, dst)
                saved += 1
            else:
                skipped += 1
        else:
            if not os.path.exists(dst) or not ok_json(dst):
                skipped += 1
                continue
            if os.path.exists(src) and ok_json(src):
                skipped += 1          # الملف الجديد سليم: مش بنستبدله بنسخة قديمة
                continue
            os.makedirs(os.path.dirname(src), exist_ok=True)
            shutil.copy2(dst, src)
            restored += 1
            print("restored from the last good copy: %s" % rel)
    print("last-good: %s %d · محفوظ موجود مسبقاً/متخطى %d" % ("saved" if a.save else "restored", saved or restored, skipped))
    return 0


if __name__ == "__main__":
    sys.exit(main())
