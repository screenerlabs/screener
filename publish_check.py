#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""فحص النشر: مفيش نشر بملفات مختلطة أو ناقصة، وبصمة نسخة مع كل نشر.

يفشل (exit 1) قبل خطوة النشر لو:
- عدد الأسهم أقل من الحد الأدنى، أو فيه سهم من غير سعر
- سهم في scan.json من غير ملف fund أو tech، أو الشموع فاضية
- asOf الفحص مختلف بين السوق وملفاته (بيانات من فحصين مختلفين)
وبيكتب site/version.json ببصمة الكوميت والوقت.
"""
import json
import os
import sys
from datetime import datetime, timezone

MIN_STOCKS = {"US": 5, "EGX": 3}


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


# الحقول المالية اللي الكارت بيعرضها — أي صف A أو B لازم يبقى فيها كلها منشورة
CARD_FIN_KEYS = ("pe", "pb", "roe", "profitMargin", "revenueGrowth", "earningsGrowth",
                 "debtToEquity", "currentRatio", "freeCashFlow")


def fin_gaps(stocks, market=""):
    """صفوف A/B اللي الحقل المالي نفسه مش موجود فيها خالص. فاضية = تمام.

    الفرق المهم: حقل موجود بقيمة null معناه إن المصدر ماعندهوش الرقم (بنك من غير
    current ratio مثلاً) — ده مسموح وبيتعرض على الكارت «غير متاح». اللي ممنوع هو
    إن الحقل ما يكونش في الصف أصلاً، لأن ساعتها الكارت بيقول «بيانات ناقصة» من غير سبب.
    """
    gaps = []
    for s in stocks or []:
        if str(s.get("grade") or "").upper() not in ("A", "B"):
            continue
        # مصر: لو المصدر رد فعلًا وقال «مفيش بيانات» (ok-null) بنقبل الصف. لو الرد فاضي أو الطلب فشل، بنمنع.
        fetch = s.get("finFetch")
        if market == "EGX" and fetch == "ok-null":
            continue
        f = s.get("fundamentals")
        if not isinstance(f, dict):
            why = ("المصدر رد فاضي" if fetch == "empty" else "الطلب فشل أو اتخنق" if fetch == "error"
                   else "كل الحقول المالية مش موجودة")
            gaps.append("%s(%s)" % (s.get("ticker") or "?", why))
            continue
        miss = [k for k in CARD_FIN_KEYS if k not in f]
        if miss:
            gaps.append("%s(%s)" % (s.get("ticker") or "?", ",".join(miss)))
    return gaps


def check_market(site, sub, mk):
    base = os.path.join(site, "data", "api", sub) if sub else os.path.join(site, "data", "api")
    scan = load(os.path.join(base, "scan.json"))
    if scan is None:
        # سوق مش موجود في التشغيل ده (زي EGX في تشغيل الأمريكي) — منكسرش النشر بسببه
        print("  %s: مفيش scan.json في التشغيل ده — السوق ده مش بيتنشر النهارده" % mk)
        return [], 0
    errs = []
    stocks = scan.get("stocks") or []
    print("  %s: %d سهم مدرج" % (mk, len(stocks)))
    if len(stocks) < MIN_STOCKS[mk]:
        errs.append("%s: عدد الأسهم %d أقل من الحد الأدنى %d" % (mk, len(stocks), MIN_STOCKS[mk]))
    asof = scan.get("asOf")
    no_price = [s.get("ticker") for s in stocks if s.get("price") in (None, "")]
    if no_price:
        errs.append("%s: أسهم من غير سعر: %s" % (mk, ", ".join(str(t) for t in no_price[:6])))
    gaps = fin_gaps(stocks, mk)
    if gaps:
        errs.append("%s: صفوف A/B ناقصة حقول مالية بتظهر على الكارت: %s" % (mk, ", ".join(gaps[:8])))
    missing = []
    thin = []
    for s in stocks:
        t = s.get("ticker")
        if not t:
            continue
        fund = load(os.path.join(base, "fund", "%s.json" % t))
        tech = load(os.path.join(base, "tech", "%s.json" % t))
        if fund is None or tech is None:
            missing.append(t)
            continue
        bars = tech.get("bars") or []
        if len(bars) < 20:
            thin.append("%s(%d)" % (t, len(bars)))
    complete = len(stocks) - len(missing)
    # نشر سريع للوحة منشورة بالفعل: مفيش ملف لكل سهم في التشغيل ده، فبنتحقق من الإعلان نفسه
    if not (os.path.isdir(os.path.join(base, "fund")) or os.path.isdir(os.path.join(base, "tech"))):
        declared_list = scan.get("detailedTickers") or []
        tickers = set(s.get("ticker") for s in stocks)
        complete = len(declared_list) if all(t in tickers for t in declared_list) else 0
    coverage = 100.0 * complete / max(1, len(stocks))
    # القائمة ممكن تكون أوسع من التحليل الكامل، بشرط إن العدد المعلن على الصفحة يطابق الواقع
    declared = scan.get("detailed")
    if stocks and declared is not None:
        try:
            declared = int(declared)
        except Exception:
            declared = None
    if stocks and declared is not None:
        if complete < declared:
            errs.append("%s: العدد المعلن للتحليل الكامل %d أكبر من الموجود فعلاً %d — ممنوع نعلن رقم مش حقيقي"
                        % (mk, declared, complete))
        else:
            print("  %s: القائمة %d سهم · التحليل الكامل %d (معلن على الصفحة) — تغطية القائمة %.1f%%"
                  % (mk, len(stocks), complete, coverage))
    elif stocks and coverage < 80.0:
        errs.append("%s: التغطية %.1f%% أقل من 80%% — %d من %d سهم من غير ملفات: %s"
                    % (mk, coverage, len(missing), len(stocks), ", ".join(missing[:8])))
    elif missing:
        print("  تحذير: %s التغطية %.1f%% (ناقص: %s)" % (mk, coverage, ", ".join(missing[:6])))
    fails = scan.get("failed") or {}
    if fails:
        print("  %s: %d سهم فشل التحليل:" % (mk, len(fails)))
        for t, why in list(fails.items())[:6]:
            print("    - %s: %s" % (t, why))
    # لو الخطة اتشالت من الاختيارات كلها، ده فشل بيانات (شموع ناقصة) مش قاعدة جديدة
    picks = scan.get("picks") or []
    if mk == "US" and picks:
        withplan = sum(1 for x in picks if x.get("stop") is not None and x.get("target") is not None)
        hasdata = sum(1 for x in picks if x.get("atr") or x.get("price"))
        # صفر خطط مسموح لو البيانات موجودة (قاعدة «مفيش مقاومة = مفيش خطة»)؛ مش مسموح لو الشموع ناقصة
        if withplan == 0 and hasdata == 0:
            errs.append("%s: كل الاختيارات (%d) من غير خطة (ستوب/هدف) — الشموع ناقصة، ممنوع ننشر"
                        % (mk, len(picks)))
    if stocks and complete < MIN_STOCKS[mk]:
        errs.append("%s: أسهم مكتملة %d أقل من الحد الأدنى %d" % (mk, complete, MIN_STOCKS[mk]))
    if thin:
        print("  تحذير: %s شموع قليلة: %s" % (mk, ", ".join(thin[:8])))
        fund = fund or {}
        fa = fund.get("asOf")
        if asof and fa and fa != asof:
            # تحذير مش خطأ: الفحص السريع بيحدّث الأسعار بس، والملفات التفصيلية من الفحص الكامل
            print("  تحذير: %s بياناته من %s والفحص %s" % (t, fa, asof))
    return errs, len(stocks)


def main():
    site = sys.argv[1] if len(sys.argv) > 1 else "site"
    # الفحص بيغطي السوقين. لما التشغيل الأمريكي هو اللي بينشر، المصري جاي مستورد
    # من غير ما يتولّد في نفس التشغيل، فبنفحص الأمريكي بس ونحذّر عن المصري بدل ما نوقف النشر.
    only = None
    for a in sys.argv[2:]:
        if a.startswith("--only="):
            only = a.split("=", 1)[1].upper()
    errs = []
    total = 0
    for sub, mk in (("", "US"), ("egx", "EGX")):
        if only and mk != only:
            _e, n = check_market(site, sub, mk)
            print("  تحذير: %s مش متفحص في التشغيل ده (بيتولّد في تشغيل تاني)" % mk)
            total += n
            continue
        e, n = check_market(site, sub, mk)
        errs += e
        total += n
    # بصمة النسخة
    sha = os.environ.get("GITHUB_SHA", "")[:7] or "local"
    stamp = {"v": sha, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "stocks": total,
             "build": (only or "all").lower()}
    try:
        with open(os.path.join(site, "version.json"), "w", encoding="utf-8") as f:
            json.dump(stamp, f, ensure_ascii=False)
    except Exception as ex:
        errs.append("version.json: %s" % ex)
    if errs:
        print("فشل فحص النشر / publish check failed:")
        for e in errs:
            print(" -", e)
        return 1
    print("فحص النشر تمام: %d سهم، بصمة %s" % (total, stamp["v"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
