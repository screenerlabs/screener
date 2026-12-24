#!/usr/bin/env python3
"""قاعدة واحدة: كل رقم يعرف هو من أنهي جلسة.

كل ملف بيانات بيتنشر بيحمل:
  "dataSession": {"market": "US", "date": "2026-12-22", "phase": "premarket|open|closed",
                  "priceTime": "آخر وقت سعر فعلي جوه الملف (ISO) أو null", "fetchedAt": "وقت الجلب (ISO)"}
وكل صف: priceDate (جلسة السعر) و chgDate (جلسة النسبة). النسبة ما بتتعرضش غير لو التاريخين واحد.

نفس القواعد بالحرف في bh-session.js (الصفحة، حاجز النشر، الـwatchdog).
tests/test_sessions.py بيشغّل النسختين على نفس الحالات وبيفشل لو اختلفوا.
"""
import datetime as dt
import re
from zoneinfo import ZoneInfo

import market_calendar as cal

UTC = dt.timezone.utc
TZ = {"US": ZoneInfo("America/New_York"), "EGX": ZoneInfo("Africa/Cairo")}
OPEN = {"US": 9 * 60 + 30, "EGX": 10 * 60}
PRE_FROM = 4 * 60               # ما قبل الفتح الأمريكي بيبدأ 04:00 نيويورك
COPY_RATIO = 0.95               # لو 95% من الصفوف = لوحة جلسة تانية بالظبط، يبقى الملف نسخة منها مش بيانات جديدة
COPY_MIN = 20


def iso(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_session(market, d):
    return cal.us_is_trading_day(d) if market == "US" else cal.egx_is_trading_day(d)


def close_min(market, d):
    return cal.us_close_hour_et(d) * 60 if market == "US" else 14 * 60 + 30


def prev_session(market, d):
    """آخر يوم تداول قبل d (مش d نفسه)."""
    d -= dt.timedelta(days=1)
    while not is_session(market, d):
        d -= dt.timedelta(days=1)
    return d


def ref_session(market, iso_date):
    """الجلسة اللي نسبة يوم iso_date محسوبة على إقفالها."""
    return prev_session(market, dt.date.fromisoformat(iso_date)).isoformat()


def current(market, now=None):
    """(تاريخ الجلسة اللي آخر سعر رسمي بتاعها، المرحلة). قبل الفتح = الجلسة اللي فاتت."""
    now = (now or dt.datetime.now(UTC)).astimezone(TZ[market])
    d, m = now.date(), now.hour * 60 + now.minute
    if not is_session(market, d) or m < OPEN[market]:
        pre = market == "US" and is_session(market, d) and m >= PRE_FROM
        return prev_session(market, d), ("premarket" if pre else "closed")
    return d, ("open" if m < close_min(market, d) else "closed")


def block(market, date, phase, price_time=None, fetched=None):
    return {"market": market, "date": date.isoformat() if hasattr(date, "isoformat") else date, "phase": phase,
            "priceTime": iso(price_time) if isinstance(price_time, dt.datetime) else price_time,
            "fetchedAt": iso(fetched or dt.datetime.now(UTC))}


def local_date(market, t):
    """تاريخ السوق لوقت سعر (ثواني يونكس أو datetime)."""
    if t is None or t != t:
        return None
    try:
        if not isinstance(t, dt.datetime):
            t = dt.datetime.fromtimestamp(float(t), UTC)
        return t.astimezone(TZ[market]).date().isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def session_of(data, market):
    """تاريخ جلسة الملف. ملف قديم من غير dataSession: بنستنتج من asOf، إلا ملف ما قبل الفتح (ده اللي كان بيكدب) = None."""
    s = (data or {}).get("dataSession")
    if isinstance(s, dict) and re.fullmatch(r"\d{4}-\d\d-\d\d", str(s.get("date") or "")):
        return s["date"]
    if (data or {}).get("session") == "premarket":
        return None
    m = re.search(r"(\d{4})-(\d\d)-(\d\d)", str((data or {}).get("asOf") or ""))
    if not m:
        return None
    try:
        d = dt.date(*map(int, m.groups()))
    except ValueError:
        return None
    return (d if is_session(market, d) else prev_session(market, d)).isoformat()


def is_copy(pre, board):
    """ملف ما قبل الفتح نسخة من لوحة جلسة تانية؟ (نفس السعر ونفس النسبة لكل الصفوف تقريباً)"""
    b = {r.get("ticker"): r for r in (board or {}).get("stocks") or [] if isinstance(r, dict)}
    seen = same = 0
    for r in (pre or {}).get("stocks") or []:
        o = b.get(r.get("ticker"))
        if not o or r.get("changePct") is None or o.get("changePct") is None:
            continue
        seen += 1
        same += r.get("price") == o.get("price") and r["changePct"] == o["changePct"]
    return seen >= COPY_MIN and same >= seen * COPY_RATIO


def yf_span(now=None, days=1):
    """مدى شموع ما قبل الفتح لـ yfinance. من 4:00 لـ 9:30 الصبح Yahoo ممكن يرجّع period=1d أو 5d من غير النهارده خالص
    (حصل 24 ديسمبر)، فبنطلبه بوقت بداية ونهاية. برّه الوقت ده period العادي."""
    now = (now or dt.datetime.now(UTC)).astimezone(TZ["US"])
    m = now.hour * 60 + now.minute
    if not (is_session("US", now.date()) and PRE_FROM <= m < OPEN["US"]):
        return {"period": "%dd" % days}
    first = now.date()
    for _ in range(days - 1):
        first = prev_session("US", first)
    return {"start": dt.datetime.combine(first, dt.time(4), TZ["US"]), "end": now + dt.timedelta(minutes=5)}


def preopen_problem(pre, board=None):
    """عيب في الملف نفسه (من غير مقارنة بالساعة)، أو None."""
    s = (pre or {}).get("dataSession")
    if not isinstance(s, dict) or s.get("phase") != "premarket" or not session_of(pre, "US"):
        return "nosession"
    if not s.get("priceTime"):
        return "noprice"
    if is_copy(pre, board) and session_of(board, "US") != s.get("date"):
        return "copy"
    return None


def row_ok(row, file_date):
    """النسبة والسعر من نفس الجلسة؟"""
    pd = row.get("priceDate") or file_date
    return row.get("changePct") is None or (row.get("chgDate") or file_date) == pd
