#!/usr/bin/env python3
"""أي ملفات الـmanifest التشغيل ده مسؤول إنه يحدّثها؟

مصدر واحد للإجابة: bh-data-manifest.json. المفتاح متوقع لو:
  - الـworkflow بتاعه هو الـworkflow الحالي،
  - ووضع التشغيل بيكتب الملف ده (inputs.mode في الـmanifest، أو modes لو أكتر من وضع بيكتبه)،
  - ونافذته مفتوحة دلوقتي (نفس النافذة اللي الـwatchdog بيحكم بيها).
بنفس القاعدة، حاجز النشر (--strict) والبوابة والـwatchdog بيتفقوا على نفس التوقع.

  python ci/expect_keys.py --manifest bh-data-manifest.json --workflow screener.yml --mode full [--now ISO]
بيطبع المفاتيح مفصولة بفاصلة (ممكن تبقى فاضية).
"""
import argparse
import datetime as dt
import json
import sys
from zoneinfo import ZoneInfo


def in_window(w, now):
    if not w:
        return True
    t = now.astimezone(ZoneInfo(w.get("tz", "UTC")))
    day = (t.weekday() + 1) % 7          # 0 = الأحد، زي JS getDay
    if w.get("days") is not None and day not in w["days"]:
        return False
    if t.strftime("%Y-%m-%d") in (w.get("holidays") or []):
        return False
    hm = lambda s: int(s.split(":")[0]) * 60 + int(s.split(":")[1])
    m = t.hour * 60 + t.minute
    return hm(w.get("from", "00:00")) <= m < hm(w.get("to", "24:00"))


def expected(man, workflow, mode, now):
    out = []
    for f in man.get("files", []):
        if f.get("workflow") != workflow:
            continue
        want = f.get("modes") or [(f.get("inputs") or {}).get("mode")]
        if want[0] and mode and mode not in want:
            continue
        if in_window(f.get("window"), now):
            out.append(f.get("key") or f["file"])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default="bh-data-manifest.json")
    ap.add_argument("--workflow", required=True)
    ap.add_argument("--mode", default="")
    ap.add_argument("--now", default="")
    a = ap.parse_args(argv)
    man = json.load(open(a.manifest, encoding="utf-8"))
    now = dt.datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else dt.datetime.now(dt.timezone.utc)
    print(",".join(expected(man, a.workflow, a.mode, now)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
