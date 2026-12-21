#!/usr/bin/env python3
"""حاجز الصحة: يتأكد إن كل رقم على الصفحة جه من الملف المنشور وماشي على قواعده.
بيتقرا من ملفات الموقع اللي اتبنت (مش من كود الصفحة)، وبيخرج بكود 1 لو أي فحص فشل،
وبيكتب النتيجة في site/data/api/verify.json عشان الصفحة تعرضها."""
import json, os, sys, datetime

SITE = os.environ.get("SITE_DIR", "site")
FILES = ["data/api/scan.json", "data/api/scan_preopen.json", "data/api/egx/scan.json"]
now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
fails = []      # مخالفة لقاعدة متأكدين منها: بتمنع النشر
warns = []      # حاجة لسه مش متأكدين من قاعدتها: بتتكتب في التقرير وبس


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def check(cond, card, field, why, soft=False):
    if not cond:
        (warns if soft else fails).append({"card": card, "field": field, "why": why})


def rows_of(path, j):
    """كل صف فيه خطة، بأي شكل في الملفات التلاتة."""
    out = []
    for key in ("stocks", "picks", "top5"):
        for r in (j.get(key) or []):
            if not isinstance(r, dict):
                continue
            plan = r.get("plan") or {}
            if key == "picks":
                plan = {"entry": r.get("entry") or r.get("price"), "stop": r.get("stop"), "target": r.get("target"),
                        "rr": r.get("rr"), "atr": r.get("atr"), "stopFloor": None}
            if not plan or num(plan.get("stop")) is None:
                continue
            out.append((key, r, plan))
    return out


report = {"at": now, "files": [], "checks": {}, "fails": fails, "warnings": warns}
for rel in FILES:
    p = os.path.join(SITE, rel)
    if not os.path.exists(p):
        continue
    try:
        j = json.load(open(p, encoding="utf-8"))
    except Exception as e:
        fails.append({"card": rel, "field": "-", "why": "ملف مش مقروء: %s" % e})
        continue
    rows = rows_of(rel, j)
    n_plan = 0
    for key, r, plan in rows:
        tk = r.get("ticker") or r.get("t") or "?"
        entry, stop, target = num(plan.get("entry")), num(plan.get("stop")), num(plan.get("target"))
        price = num(r.get("price")) or entry
        if entry is None:
            entry = price
        if not (entry and stop and target):
            continue
        n_plan += 1
        # قاعدة مانعة: مفيش درجة مالية = مفيش A ولا B
        if "egx" not in rel and str(r.get("grade") or "").upper() in ("A", "B"):
            fin = num(r.get("fin")) if key != "picks" else num(r.get("fin"))
            check(fin is not None, tk, "grade",
                  "درجة %s من غير درجة مالية منشورة (fin)" % r.get("grade"))
        # 1) هدف على مقاومة: فوق الدخول، وفي مدى معقول، والـrr منشور ومطابق للأرقام
        check(target > entry, tk, "target", "الهدف مش فوق الدخول (%s <= %s)" % (target, entry))
        rr_calc = (target - entry) / (entry - stop) if entry > stop else None
        check(entry > stop, tk, "stop", "الستوب مش تحت الدخول (%s >= %s)" % (stop, entry))
        if rr_calc is not None:
            check(rr_calc >= 1.95, tk, "rr", "rr محسوب %.2f أقل من 2" % rr_calc)
            if "egx" in rel and num(plan.get("rr")) is not None:
                check(num(plan.get("rr")) >= 1.95, tk, "rr", "rr المنشور %.2f أقل من 2" % num(plan.get("rr")), soft=True)
            rr_pub = num(plan.get("rr"))
            if rr_pub is not None and "egx" not in rel:
                # الـrr المنشور صافي بعد العمولات، فبيقصر عن الإجمالي بشوية — بنسمح بـ20% وبنرفض اللي بعيد عن كده
                check(rr_pub <= rr_calc + 0.05 and rr_pub >= rr_calc * 0.8, tk, "rr",
                      "rr المنشور %.2f بعيد عن الأرقام %.2f" % (rr_pub, rr_calc))
        # 2) الستوب = 2 ATR بأرضية 2% (لو الـATR موجود في الملف)
        atr = num(plan.get("atr")) or num(r.get("atr"))
        # قاعدة الستوب 2 ATR بأرضية 2% قاعدة السوق الأمريكي؛ المصري ليه ستوبه هو
        if atr and price and "egx" not in rel:
            want = max(2 * atr, 0.02 * price)
            check(abs((price - stop) - want) <= max(0.02, want * 0.05), tk, "stop",
                  "الستوب %.4f مش 2 ATR/2%% (المتوقع %.4f)" % (stop, want))
        # 3) الدعم تحت السعر والمقاومة فوقه
        lv = r.get("levels") or {}
        # المستوى اللي بيساوي السعر بالقرش مش «على الناحية الغلط» — بنسامح بفرق 0.01%
        for v in (lv.get("dS") or []):
            x = num(v[0] if isinstance(v, (list, tuple)) else v)
            if x:
                check(x <= price * 1.0001, tk, "levels.dS", "دعم %.2f فوق السعر %.2f" % (x, price))
        for v in (lv.get("dR") or []):
            x = num(v[0] if isinstance(v, (list, tuple)) else v)
            if x:
                check(x >= price * 0.9999, tk, "levels.dR", "مقاومة %.2f تحت السعر %.2f" % (x, price))
    report["files"].append({"file": rel, "rows": len(rows), "plans": n_plan})
    report["checks"][rel] = {"plans_checked": n_plan}

report["ok"] = not fails
report["blocking"] = len(fails)
report["warn_count"] = len(warns)
report["summary"] = ("كله عدّى: %d صف، %d خطة" % (sum(f["rows"] for f in report["files"]), sum(f["plans"] for f in report["files"]))) if not fails \
    else "%d مخالفة في %d صف" % (len(fails), len({f["card"] for f in fails}))
if warns:
    report["summary"] += " · %d تحذير" % len(warns)
out = os.path.join(SITE, "data", "api", "verify.json")
os.makedirs(os.path.dirname(out), exist_ok=True)
json.dump(report, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(("PASS " if report["ok"] else "FAIL ") + report["summary"])
for f in fails[:20]:
    print("  FAIL %s %s: %s" % (f["card"], f["field"], f["why"]))
for w in warns[:20]:
    print("  WARN %s %s: %s" % (w["card"], w["field"], w["why"]))
sys.exit(0 if report["ok"] else 1)
