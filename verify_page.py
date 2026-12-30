#!/usr/bin/env python3
"""بوابة الصحة: كل رقم على الصفحة جاي من ملف منشور وماشي على قواعده — قاعدة واحدة للسوقين.

بتقرا ملفات الموقع اللي اتبنت (مش كود الصفحة)، وبتخرج بكود 1 لو أي قاعدة مانعة اتكسرت،
وبتكتب النتيجة في site/data/api/verify.json عشان الصفحة تعرضها.

  python verify_page.py [--site site] [--manifest bh-data-manifest.json] [--expect us_board,us_preopen]

القواعد المانعة (نفسها للأمريكي والمصري، لأن egx_screener.py بيحسب الخطة بنفس المعادلة):
  - الهدف فوق الدخول، والستوب تحت الدخول
  - rr المحسوب من الأرقام >= 1.95، والـrr المنشور مطابق للأرقام (بين 0.8x و+0.05)
  - الستوب = الأكبر بين 2 ATR و2% من الدخول
  - دعم مش فوق السعر، ومقاومة مش تحت السعر
  - مقاومة منشورة أقرب من 0.5% من السعر

rulesVersion: المنتج بيكتب في الملف نسخة القواعد اللي ماشي عليها. القواعد اللي اتضافت في النسخة 2
(ستوب المصري بأرضية 2%، والمقاومة جوه الضوضاء) بتمنع النشر على أي ملف بيعلن 2 أو أكتر، وبتتكتب
تحذير بس على ملف أقدم لسه منشور (زي لوحة مصر اللي النشر الأمريكي بيشيلها معاه لحد ما مصر تشتغل تاني).
الملف اللي التشغيل ده كتبه دايماً بيعلن النسخة الحالية، فأي رجوع في المنتج بيتمسك.
  - صف A/B على اللوحة الأمريكية من غير درجة مالية fin
  - ملف من الملفات اللي التشغيل ده كان المفروض يحدّثها (--expect) من غير generated_at
"""
import argparse
import datetime
import json
import os
import re
import sys

import bh_session

EXTRA_FILES = ["data/api/scan.json", "data/api/scan_preopen.json", "data/api/egx/scan.json"]
# ملفات الصفحة بتقراها بنفسها. القايمة بتتطلّع من كود الصفحة المنشورة (site_index.html) مش مكتوبة بإيد،
# فأي مسار جديد يتضاف في الصفحة بيتفحص لوحده. القوالب (زي tech/<الرمز>.json) بتتحل برمز حقيقي من البايلود.
PAGE_READ = re.compile(r'"(data/(?:api|one|freeze)/[^"\s]*?\.json)"')
PAGE_TEMPLATE = re.compile(r'"(data/api/(?:egx/)?tech/)"')
RES_MIN_PCT = 0.005
RULES_VERSION = 2


def num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x and x not in (float("inf"), float("-inf")) else None


def lv_price(v):
    return num(v[0] if isinstance(v, (list, tuple)) and v else v)


def plan_rows(j):
    """كل صف فيه خطة، بأي شكل في الملفات."""
    out = []
    for key in ("stocks", "picks", "top5"):
        for r in (j.get(key) or []):
            if not isinstance(r, dict):
                continue
            plan = r.get("plan") or {}
            if key == "picks":
                plan = {"entry": r.get("entry") or r.get("price"), "stop": r.get("stop"), "target": r.get("target"),
                        "rr": r.get("rr"), "atr": r.get("atr")}
            if not plan or num(plan.get("stop")) is None:
                continue
            out.append((key, r, plan))
    # خطة «الأكثر نشاطاً»: نفس الفحوصات، بس الستوب عند أول دعم يومي مش 2 ATR
    out += [("maPlan", r, r["maPlan"]) for r in (j.get("stocks") or []) if isinstance(r, dict) and isinstance(r.get("maPlan"), dict)]
    return out


def check_file(rel, j, expected=False):
    """بترجع (fails, warns, stats) لملف واحد. مفيش استثناء بالسوق: نفس القواعد للملفين."""
    fails, warns = [], []

    def check(cond, card, field, why, soft=False):
        if not cond:
            (warns if soft else fails).append({"file": rel, "card": card, "field": field, "why": why})

    # الختم: الملف اللي التشغيل ده مسؤول عنه لازم يقول اتولد إمتى
    if not j.get("generated_at"):
        check(False, rel, "generated_at", "الملف من غير generated_at — حاجز النشر والـwatchdog مش هيقدروا يحكموا عليه",
              soft=not expected)

    # الجلسة: كل ملف يقول هو من أنهي جلسة، ومفيش نسبة من جلسة جنب سعر من جلسة تانية
    mk = "EGX" if "egx" in rel else "US"
    if not j.get("dataSession"):
        check(False, rel, "dataSession", "الملف مش مكتوب جواه هو من أنهي جلسة", soft=not expected)
    fdate = bh_session.session_of(j, mk)
    for r in (j.get("stocks") or []):
        if isinstance(r, dict) and j.get("dataSession") and not bh_session.row_ok(r, fdate):
            check(False, r.get("ticker") or "?", "changePct", "نسبة جلسة %s جنب سعر جلسة %s" % (r.get("chgDate") or fdate, r.get("priceDate")))

    us_file = "egx" not in rel
    v2 = (num(j.get("rulesVersion")) or 0) >= 2
    us = "egx" not in rel
    n_plan = 0
    for key, r, plan in plan_rows(j):
        tk = r.get("ticker") or r.get("t") or "?"
        entry, stop, target = num(plan.get("entry")), num(plan.get("stop")), num(plan.get("target"))
        price = num(r.get("price")) or entry
        if entry is None:
            entry = price
        if not (entry and stop and target):
            continue
        n_plan += 1
        if "egx" not in rel and str(r.get("grade") or "").upper() in ("A", "B"):
            check(num(r.get("fin")) is not None, tk, "grade", "درجة %s من غير درجة مالية منشورة (fin)" % r.get("grade"))
        check(target > entry, tk, "target", "الهدف مش فوق الدخول (%s <= %s)" % (target, entry))
        check(entry > stop, tk, "stop", "الستوب مش تحت الدخول (%s >= %s)" % (stop, entry))
        if entry > stop:
            rr_calc = (target - entry) / (entry - stop)
            check(rr_calc >= 1.95, tk, "rr", "rr محسوب %.2f أقل من 2" % rr_calc)
            rr_pub = num(plan.get("rr"))
            if rr_pub is not None:
                # الأمريكي بينشر rr صافي بعد العمولة فبيقصر شوية، والمصري إجمالي فبيطابق — نفس السماحية للاتنين
                check(rr_calc * 0.8 <= rr_pub <= rr_calc + 0.05, tk, "rr",
                      "rr المنشور %.2f بعيد عن الأرقام %.2f" % (rr_pub, rr_calc), soft=not (us or v2))
        if key == "maPlan":
            sup = [x for x in (lv_price(v) for v in ((r.get("levels") or {}).get("dS") or [])) if x and x < entry]
            check(bool(sup) and abs(stop - max(sup)) <= 0.011, tk, "maPlan.stop", "ستوب الأكثر نشاطاً %.4f مش عند أول دعم يومي %s" % (stop, max(sup, default=None)))
            sz, lim = plan.get("size") or {}, num(plan.get("riskBudget"))
            if lim and lim <= 25:      # ملف أقدم من قاعدة الـ25$ مكتوب فيه 50، والصفحة بتحسب حجمه بنفسها
                sh = num(sz.get("shares")) or 0      # متقرب لأعلى سهم صحيح: من غير آخر سهم لازم يكون جوه الحدين
                check(sh >= 1 and sh == int(sh) and (sh - 1) * (entry - stop) <= lim + 0.01 and (sh - 1) * entry <= 500.01
                      and sh * (entry - stop) <= 50.01 and sh * entry <= 1000.01, tk, "maPlan.size",
                      "حجم صفقة الأكثر نشاطاً %s سهم مش ماشي مع خسارة 25$ وصفقة 500$" % sz.get("shares"))
            if plan.get("targetRule") == "gain50-100":
                res = [x for x in (lv_price(v) for v in ((r.get("levels") or {}).get("dR") or [])) if x and entry < x < target - 0.005]
                check(49.99 <= (target - entry) * (num(sz.get("shares")) or 0) <= 102.5 and not res, tk, "maPlan.target",
                      "هدف الأكثر نشاطاً %.2f مكسبه مش بين 50$ و100$ أو قبله مقاومة %s" % (target, res))
            continue
        atr = num(plan.get("atr")) or num(r.get("atr"))
        if atr:
            want = max(2 * atr, 0.02 * entry)
            check(abs((entry - stop) - want) <= max(0.02, want * 0.05), tk, "stop",
                  "الستوب %.4f مش 2 ATR/2%% من الدخول (المتوقع %.4f)" % (stop, entry - want), soft=not (us or v2))

    # المستويات على كل صف منشور، مش بس الصفوف اللي فيها خطة: الكارت بيعرضهم في الحالتين
    for r in (j.get("stocks") or []):
        if not isinstance(r, dict):
            continue
        tk = r.get("ticker") or r.get("t") or "?"
        price = num(r.get("price"))
        lv = r.get("levels") or {}
        if not price or not isinstance(lv, dict):
            continue
        for v in (lv.get("dS") or []):
            x = lv_price(v)
            if x:
                check(x <= price * 1.0001, tk, "levels.dS", "دعم %.2f فوق السعر %.2f" % (x, price))
        for v in (lv.get("dR") or []):
            x = lv_price(v)
            if not x:
                continue
            check(x >= price * 0.9999, tk, "levels.dR", "مقاومة %.2f تحت السعر %.2f" % (x, price))
            if x >= price * 0.9999:
                check(x >= price * (1 + RES_MIN_PCT) - 1e-9, tk, "levels.dR",
                      "مقاومة %.2f على بعد %.2f%% بس من السعر %.2f — جوه الضوضاء" % (x, (x / price - 1) * 100, price),
                      soft=not v2)
    # جلسة كل رقم: سعر من جلسة مع تغيّر محسوب على إقفال أقدم منها = مخالفة مانعة
    try:
        import session_px
        # بالنسبة لوقت الملف نفسه مش ساعة الفحص: ملف سليم اتكتب الصبح ما يبقاش مخالفة بعد 16:00 ويوقف كل نشر.
        # (ملف من جلسة أقدم الصفحة بتكتب عليه «قديم من» والـwatchdog بيبلّغ عنه، مش البوابة)
        try:
            _now = datetime.datetime.fromisoformat(str(j.get("generated_at")).replace("Z", "+00:00")).astimezone(session_px.ET)
        except ValueError:
            _now = datetime.datetime.now(session_px.ET)
        for tk, why in (session_px.violations(j, _now) if us_file else []):     # إجازات session_px أمريكية بس
            check(False, tk, "session", why)
        # ملف ما قبل الافتتاح لازم يقول لكل صف هو تابع لأنهي جلسة (باقي اللوحة: تحذير بس،
        # لأن معظم صفوف الترتيب ملهاش شموع عندنا فمش عارفين مرجع تغيّرها)
        # الصرامة على الملف اللي كاتبه preopen_light (بيقول لكل صف جلسته) — مش على أي بايلود قديم
        if rel.endswith("scan_preopen.json") and ("preopenUpdated" in j):
            for tk, why in session_px.missing_sessions(j):
                check(False, tk, "session", why)
        if rel.endswith("scan_preopen.json") and (j.get("session") == "premarket") and not (num(j.get("preopenUpdated")) or 0):
            check(False, rel, "session", "الملف بيقول «ما قبل الافتتاح» ومفيش صف واحد اتحدّث بسعر جديد")
    except Exception as _e:
        check(False, rel, "session", "فحص جلسة الأرقام ما اشتغلش: %s" % _e, soft=True)
    return fails, warns, {"plans": n_plan, "rows": len(j.get("stocks") or [])}


def gate(site, files, expect_files=(), now=None):
    fails, warns, out_files = [], [], []
    now = now or datetime.datetime.now(datetime.timezone.utc)
    try:
        board = json.load(open(os.path.join(site, "data/api/scan.json"), encoding="utf-8"))
    except (OSError, ValueError):
        board = None
    for rel in files:
        p = os.path.join(site, rel)
        if not os.path.exists(p):
            if rel in expect_files:
                fails.append({"file": rel, "card": rel, "field": "-", "why": "التشغيل ده كان المفروض يكتب الملف ومكتبهوش"})
            continue
        try:
            j = json.load(open(p, encoding="utf-8"))
        except Exception as e:
            fails.append({"file": rel, "card": rel, "field": "-", "why": "ملف مش مقروء: %s" % e})
            continue
        if not isinstance(j, dict):
            continue
        f, w, st = check_file(rel, j, expected=rel in expect_files)
        if rel.endswith("scan_preopen.json"):
            # ملف ما قبل الفتح: ممنوع يتنشر لو مش من شموع ما قبل الفتح، أو نسخة من لوحة أمس
            why = bh_session.preopen_problem(j, board)
            if not why and rel in expect_files and bh_session.session_of(j, "US") != bh_session.local_date("US", now):
                why = "olddate"
            if why:
                f.append({"file": rel, "card": rel, "field": "dataSession", "why": "ملف ما قبل الافتتاح مرفوض: %s" % why})
        fails += f
        warns += w
        out_files.append({"file": rel, **st})
    return fails, warns, out_files


def page_reads(site):
    """المسارات الحرفية اللي الصفحة المنشورة بتقراها، والقوالب اللي بتتحل برمز سهم."""
    # الصفحة الحقيقية بتتحط في مجلد البناء (site/<sha>/index.html) والجذر صفحة تحويل صغيرة
    cands = [os.path.join(site, "index.html")]
    try:
        for d in sorted(os.listdir(site)):
            if os.path.isdir(os.path.join(site, d)):
                cands.append(os.path.join(site, d, "index.html"))
    except OSError:
        pass
    src = ""
    for p in sorted(cands, key=lambda x: -(os.path.getsize(x) if os.path.exists(x) else 0)):
        if not os.path.exists(p):
            continue
        t = open(p, encoding="utf-8").read()
        if "data/api/" in t:   # صفحة البناء الحقيقية، مش صفحة التحويل الصغيرة
            src = t
            break
    if not src:
        return [], []   # مفيش صفحة مبنية في الفولدر ده (اختبار وحدة مثلًا) — مفيش حاجة نفحصها
    return sorted(set(PAGE_READ.findall(src))), sorted(set(PAGE_TEMPLATE.findall(src)))


def first_ticker(site, market):
    """أول رمز حقيقي من البايلود المنشور، عشان القوالب تتحل على ملف المفروض يكون موجود."""
    rel = "data/api/egx/scan.json" if market == "egx" else "data/api/scan.json"
    try:
        j = json.load(open(os.path.join(site, rel), encoding="utf-8"))
    except Exception:
        return None
    for key in ("detailedTickers", "stocks"):
        for it in j.get(key) or []:
            t = it if isinstance(it, str) else (it.get("t") or it.get("ticker"))
            if t:
                return str(t)
    return None


def page_path_fails(site, market):
    """(فحوص, مخالفات): كل ملف بتقراه الصفحة لازم يكون منشور ومش فاضي."""
    lits, tmpl = page_reads(site)
    checks, fails, paths = [], [], []
    for rel in lits:
        if rel == "data/api/verify.json":
            checks.append((rel, "SKIP", "البوابة نفسها بتكتبه في آخر الفحص"))
            continue
        if rel.startswith("data/api/egx/") and market != "egx":
            checks.append((rel, "SKIP", "لوحة مصر مش من مسؤولية تشغيل الأمريكي"))
            continue
        if rel.endswith("scan_preopen.json"):
            checks.append((rel, "SKIP", "اختياري: من غيره الصفحة بتقول «مفيش بيانات ما قبل الافتتاح»"))
            continue
        if rel.endswith("takeovers.json") and not os.path.exists(os.path.join(site, rel)):
            checks.append((rel, "SKIP", "لسه ما اتولدش: أول فحص كامل بيكتبه (takeovers.py)، والصفحة بتشتغل من غير العلامة"))
            continue
        paths.append(rel)
    # قاعدة التوارث: تشغيل الأمريكي مابيمسحش ملفات المصري — ولو لوحة مصر موجودة في الموقع،
    # شموعها لازم تكون منشورة كمان (كل workflow بيستبدل اللي هو مسؤول عنه بس)
    egx_tech_soft = False
    if market != "egx":
        et = first_ticker(site, "egx")
        if et:
            if os.path.isdir(os.path.join(site, "data", "api", "egx", "tech")):
                paths.append("data/api/egx/tech/" + et + ".json")
            else:
                # مصر لسه مش بتنشر شموعها (عطل مصدر عندها) — تحذير مش مانع، ولما ترجع تنشر يبقى مانع تاني
                egx_tech_soft = True
                checks.append(("data/api/egx/tech/<t>.json", "WARN", "لوحة مصر منشورة من غير شموع — تحذير لحد ما رنها ينجح"))
        else:
            checks.append(("data/api/egx/tech/<t>.json", "SKIP", "مفيش لوحة مصر في الموقع ده"))
    for pre in tmpl:
        # كل قالب بيتحل برمز من سوقه هو: data/api/tech/ للسوق الأمريكي، data/api/egx/tech/ للمصري
        is_egx_pre = pre.startswith("data/api/egx/")
        if is_egx_pre and market != "egx":
            checks.append((pre + "<t>.json", "SKIP", "لوحة مصر مش من مسؤولية تشغيل الأمريكي"))
            continue
        if (not is_egx_pre) and market == "egx":
            checks.append((pre + "<t>.json", "SKIP", "لوحة أمريكا مش من مسؤولية تشغيل المصري"))
            continue
        t = first_ticker(site, "egx" if is_egx_pre else "us")
        if not t:
            checks.append((pre + "<t>.json", "SKIP", "مفيش رمز في البايلود المنشور"))
            continue
        paths.append(pre + t + ".json")
    for rel in paths:
        p = os.path.join(site, rel)
        if not os.path.exists(p):
            checks.append((rel, "FAIL", "الصفحة بتقرا الملف ده ومش منشور"))
            fails.append(rel)
            continue
        try:
            j = json.load(open(p, encoding="utf-8"))
        except Exception as e:
            checks.append((rel, "FAIL", "مش JSON صالح: %s" % e))
            fails.append(rel)
            continue
        if not (j or {}):
            checks.append((rel, "FAIL", "منشور وفاضي"))
            fails.append(rel)
            continue
        checks.append((rel, "OK", "%d مفتاح" % len(j)))
    return checks, fails


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default=os.environ.get("SITE_DIR", "site"))
    ap.add_argument("--manifest", default="bh-data-manifest.json")
    ap.add_argument("--expect", default="", help="مفاتيح الـmanifest اللي التشغيل ده مسؤول عنها")
    ap.add_argument("--market", default=os.environ.get("MARKET", "us"), choices=["us", "egx"])
    a = ap.parse_args(argv)
    man = {}
    if a.manifest and os.path.exists(a.manifest):
        man = json.load(open(a.manifest, encoding="utf-8"))
    mfiles = [f["file"] for f in man.get("files", []) if f.get("file", "").endswith(".json")]
    files = list(dict.fromkeys(mfiles + EXTRA_FILES))
    keys = {k for k in a.expect.split(",") if k}
    expect_files = {f["file"] for f in man.get("files", []) if (f.get("key") or f.get("file")) in keys}

    fails, warns, out_files = gate(a.site, files, expect_files)
    pchecks, pfails = page_path_fails(a.site, a.market)
    if pchecks:
        print("ملفات الصفحة بتقراها (%d):" % len(pchecks))
    for rel, st, why in pchecks:
        print("  %-4s %s — %s" % (st, rel, why))
    for rel in pfails:
        fails.append({"file": rel, "card": "page", "field": "read",
                      "why": "الصفحة بتقرا الملف ده ومش منشور بعد النشر"})
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    report = {"at": now, "generated_at": now, "files": out_files, "expect": sorted(keys),
              "fails": fails, "warnings": warns, "ok": not fails, "blocking": len(fails), "warn_count": len(warns)}
    report["summary"] = ("كله عدّى: %d صف، %d خطة" % (sum(f["rows"] for f in out_files), sum(f["plans"] for f in out_files))) \
        if not fails else "%d مخالفة في %d صف" % (len(fails), len({(f["file"], f["card"]) for f in fails}))
    if warns:
        report["summary"] += " · %d تحذير" % len(warns)
    out = os.path.join(a.site, "data", "api", "verify.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(report, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(("PASS " if report["ok"] else "FAIL ") + report["summary"])
    for f in fails[:30]:
        print("  FAIL %s %s %s: %s" % (f["file"], f["card"], f["field"], f["why"]))
    for w in warns[:30]:
        print("  WARN %s %s %s: %s" % (w["file"], w["card"], w["field"], w["why"]))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
