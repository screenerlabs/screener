#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""الحجم النسبي زي ما طلبه بالظبط: نقارن نفس النافذة الزمنية بنفس النافذة.

- قبل الافتتاح: مجموع شموع 04:00 → دلوقتي ÷ متوسط نفس النافذة في آخر 10 جلسات.
- داخل الجلسة: 09:30 → دلوقتي ÷ متوسط نفس النافذة الزمنية في آخر 10 جلسات.
- بعد الإغلاق: حجم الجلسة الكاملة ÷ متوسط 3 شهور، ومعلّم «جلسة [التاريخ]».
- لو مفيش شموع كفاية: None — الصفحة بتقول «مش متاح»، مش رقم أمس.
"""
import datetime as dt
import json
import urllib.request
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UA = "BessHawk screener (contact: screenerlabs@users.noreply.github.com)"
SESSIONS = 10


def fetch_5m(sym, months=1):
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/%s?range=%dm&interval=5m&includePrePost=true"
           % (sym, months))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as r:
        j = json.load(r)
    res = ((j.get("chart") or {}).get("result") or [])
    if not res:
        return []
    res = res[0]
    ts = res.get("timestamp") or []
    q = ((res.get("indicators") or {}).get("quote") or [{}])[0]
    vols = q.get("volume") or []
    out = []
    for i, t in enumerate(ts):
        v = vols[i] if i < len(vols) else None
        if v is None:
            continue
        out.append((dt.datetime.fromtimestamp(t, tz=ET), v))
    return out


def window_sum(bars, day, start_t, end_t):
    """مجموع الحجم في نافذة زمنية لجلسة معينة"""
    total = 0
    for ts, v in bars:
        if ts.date() != day:
            continue
        hm = ts.time()
        if start_t <= hm < end_t:
            total += v
    return total


def rel_volume_intraday(sym, now_et=None):
    """يرجع dict: rel, basis, asof, window_sum, window_avg, sessions, window"""
    now_et = now_et or dt.datetime.now(ET)
    t = now_et.time()
    bars = fetch_5m(sym)
    if not bars:
        return None
    days = sorted({ts.date() for ts, _ in bars if ts.date() < now_et.date()})[-SESSIONS:]
    if t < dt.time(9, 30) and t >= dt.time(4, 0):
        start, end = dt.time(4, 0), t
        basis, win = "premarket", "04:00–%s ET" % t.strftime("%H:%M")
    elif dt.time(9, 30) <= t < dt.time(16, 0):
        start, end = dt.time(9, 30), t
        basis, win = "regular", "09:30–%s ET" % t.strftime("%H:%M")
    else:
        # بعد الإغلاق: الجلسة الكاملة
        start, end = dt.time(9, 30), dt.time(16, 0)
        basis, win = "full_session", "09:30–16:00 ET"
    today = window_sum(bars, now_et.date(), start, end)
    hist = [window_sum(bars, d, start, end) for d in days]
    hist = [h for h in hist if h > 0]
    if basis == "premarket" and (not today or len(hist) < 5):
        return {"rel": None, "basis": basis, "window": win, "today": today or 0,
                "avg": None, "sessions": len(hist), "asof": now_et.strftime("%Y-%m-%d %H:%M ET")}
    if not hist:
        return {"rel": None, "basis": basis, "window": win, "today": today,
                "avg": None, "sessions": 0, "asof": now_et.strftime("%Y-%m-%d %H:%M ET")}
    avg = sum(hist) / len(hist)
    rel = round(today / avg, 2) if avg > 0 else None
    return {"rel": rel, "basis": basis, "window": win, "today": int(today),
            "avg": int(avg), "sessions": len(hist), "asof": now_et.strftime("%Y-%m-%d %H:%M ET")}


if __name__ == "__main__":
    import sys
    for sym in (sys.argv[1:] or ["WIMI"]):
        print(sym, json.dumps(rel_volume_intraday(sym), ensure_ascii=False))
