#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""سجل التجميد: صورة يومية من البايلود المنشور، append-only.

- ملف لكل يوم في data/freeze/YYYY-MM-DD.NN.json — إعادة نفس اليوم تعمل NN جديد، مفيش overwrite
  (الملف بيتفتح بـ"x" فلو موجود الكتابة بترفض من نظام الملفات نفسه).
- كل صف: وقت UTC والقاهرة، الجلسة، الرمز، التقدير، الدرجة المالية، السعر وقت التسجيل، ومرجع البايلود.
"""
import datetime as dt
import json
import os

try:
    from zoneinfo import ZoneInfo
    CAIRO = ZoneInfo("Africa/Cairo")
except Exception:                                    # احتياطي لو zoneinfo مش متاح
    CAIRO = dt.timezone(dt.timedelta(hours=2), "Cairo")


def _iso(when):
    return when.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _cairo(when):
    return when.astimezone(CAIRO).strftime("%Y-%m-%dT%H:%M:%S%z")


def snapshot(payload, build, when=None):
    """الصفوف اللي بتتكتب في ملف اليوم."""
    when = when or dt.datetime.now(dt.timezone.utc)
    rows = []
    for s in (payload or {}).get("stocks") or []:
        t = s.get("ticker")
        if not t:
            continue
        rows.append({
            "t": t, "grade": s.get("grade"), "fin": s.get("fin"), "price": s.get("price"),
            "at_utc": _iso(when), "at_cairo": _cairo(when), "session": (payload or {}).get("session"),
            "build": build, "generated_at": (payload or {}).get("generated_at"),
        })
    return {"day": when.astimezone(CAIRO).strftime("%Y-%m-%d"), "written_at": _iso(when),
            "build": build, "generated_at": (payload or {}).get("generated_at"),
            "session": (payload or {}).get("session"), "rows": rows}


def write(site, payload, build, when=None):
    """يكتب ملف اليوم ويرجّع مساره. ممنوع يكتب فوق ملف موجود — بيروح لـseq جديد."""
    when = when or dt.datetime.now(dt.timezone.utc)
    snap = snapshot(payload, build, when)
    folder = os.path.join(site, "data", "freeze")
    os.makedirs(folder, exist_ok=True)
    seq = 1
    while True:
        path = os.path.join(folder, "%s.%02d.json" % (snap["day"], seq))
        try:
            with open(path, "x", encoding="utf-8") as f:      # x = ممنوع الكتابة على موجود
                json.dump(snap, f, ensure_ascii=False)
            return path
        except FileExistsError:
            seq += 1


def load_all(site):
    folder = os.path.join(site, "data", "freeze")
    out = []
    if not os.path.isdir(folder):
        return out
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                out.append(json.load(f))
        except Exception:
            continue
    return out


def first_per_day(snaps):
    """أول تسجيل لكل يوم لكل سهم — عشان العينة ما تتحسبش مرتين."""
    seen, rows = set(), []
    for sn in sorted(snaps, key=lambda z: z.get("written_at") or ""):
        for r in sn.get("rows") or []:
            key = (sn.get("day"), r.get("t"))
            if key in seen:
                continue
            seen.add(key)
            rows.append(dict(r, day=sn.get("day")))
    return rows


def performance(snaps, price_after, spy_after, min_samples=10):
    """مقارنة بعد N جلسة: متوسط العائد لكل تقدير من نفس سعر التسجيل، ونتيجة الخطة، ومقارنة SPY.

    price_after(ticker, day) -> السعر بعد 20 جلسة أو None.
    spy_after(day) -> عائد SPY في نفس الفترة أو None.
    """
    rows = first_per_day(snaps)
    out = {}
    for grade in ("A", "B", "C"):
        g = [r for r in rows if str(r.get("grade") or "").upper() == grade]
        got = []
        for r in g:
            p0, p1 = r.get("price"), price_after(r.get("t"), r.get("day"))
            if p0 and p1:
                got.append((p1 / p0 - 1, r))
        if len(got) < min_samples:
            out[grade] = {"n": len(got), "avg": None, "vs_spy": None,
                          "why": "مش متاح: العينة %d أقل من %d" % (len(got), min_samples)}
            continue
        avg = sum(x[0] for x in got) / len(got)
        spy = [spy_after(r.get("day")) for _ret, r in got]
        spy = [v for v in spy if v is not None]
        out[grade] = {"n": len(got), "avg": avg, "vs_spy": (avg - sum(spy) / len(spy)) if spy else None,
                      "why": ""}
    return out


def plan_outcome(rows, price_after):
    """نتيجة الخطة: هدف ولا ستوب الأول (من بايلود التسجيل نفسه)."""
    hit, miss, none = 0, 0, 0
    for r in rows:
        plan = r.get("plan") or {}
        p1 = price_after(r.get("t"), r.get("day"))
        if not plan or p1 is None:
            none += 1
            continue
        if p1 >= (plan.get("target") or 1e18):
            hit += 1
        elif p1 <= (plan.get("stop") or -1e18):
            miss += 1
        else:
            none += 1
    return {"target": hit, "stop": miss, "open_or_none": none}
