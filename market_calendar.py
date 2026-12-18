#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تقويم التداول: أيام الإجازة ونصف الأيام. مش أيام الأسبوع بس.

الولايات المتحدة: بورصة نيويورك (NYSE/Nasdaq) — عطل رسمية + إغلاق مبكر 13:00 ET.
مصر (EGX): الأحد إلى الخميس، والعطل الرسمية المعلنة.
"""
from datetime import date, datetime, time, timedelta, timezone

# إجازات NYSE — إغلاق كامل
US_HOLIDAYS = {
    # 2026
    date(2026, 1, 1), date(2026, 1, 19), date(2026, 2, 16), date(2026, 4, 3),
    date(2026, 5, 25), date(2026, 6, 19), date(2026, 7, 3), date(2026, 9, 7),
    date(2026, 11, 26), date(2026, 12, 25),
    # 2027
    date(2027, 1, 1), date(2027, 1, 18), date(2027, 2, 15), date(2027, 3, 26),
    date(2027, 5, 31), date(2027, 6, 18), date(2027, 7, 5), date(2027, 9, 6),
    date(2027, 11, 25), date(2027, 12, 24),
}
# إغلاق مبكر 13:00 ET
US_HALF_DAYS = {
    date(2026, 11, 27), date(2026, 12, 24),
    date(2027, 11, 26),
}
# عطل البورصة المصرية (تقريبية للعطل الرسمية الثابتة)
EGX_HOLIDAYS = {
    date(2026, 1, 7), date(2026, 1, 25), date(2026, 3, 20), date(2026, 4, 13),
    date(2026, 5, 1), date(2026, 6, 30), date(2026, 7, 23), date(2026, 10, 6),
    date(2027, 1, 7), date(2027, 1, 25), date(2027, 3, 20), date(2027, 5, 1),
    date(2027, 6, 30), date(2027, 7, 23), date(2027, 10, 6),
}


def us_is_trading_day(d: date) -> bool:
    if d.weekday() >= 5:
        return False
    return d not in US_HOLIDAYS


def us_close_hour_et(d: date) -> int:
    return 13 if d in US_HALF_DAYS else 16


def egx_is_trading_day(d: date) -> bool:
    # الأحد (6) إلى الخميس (3)
    if d.weekday() in (4, 5):
        return False
    return d not in EGX_HOLIDAYS


def egx_close_hour_cairo(d: date) -> int:
    return 14


def market_open_now(market: str, now: datetime = None) -> bool:
    """هل السوق مفتوح الآن؟ (تقريبي، بالدقيقة)"""
    now = now or datetime.now(timezone.utc)
    if market.upper() == "US":
        et = now - timedelta(hours=5)  # EST تقريباً
        d = et.date()
        if not us_is_trading_day(d):
            return False
        return time(9, 30) <= et.time() <= time(us_close_hour_et(d), 0)
    cairo = now + timedelta(hours=2)
    d = cairo.date()
    if not egx_is_trading_day(d):
        return False
    return time(10, 0) <= cairo.time() <= time(egx_close_hour_cairo(d), 30)


if __name__ == "__main__":
    import sys
    mk = (sys.argv[1] if len(sys.argv) > 1 else "US").upper()
    if mk == "US":
        ok = us_is_trading_day(date.today())
        print("US trading day:", ok, "| close ET hour:", us_close_hour_et(date.today()))
    else:
        ok = egx_is_trading_day(date.today())
        print("EGX trading day:", ok)
    sys.exit(0 if ok else 1)
