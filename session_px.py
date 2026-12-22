"""جلسة السعر والتغيّر: كل رقم على الكارت لازم يقول هو تابع لأنهي جلسة.

المشكلة اللي بيحلها: سعر لحظي (أو سعر ما قبل الافتتاح) مع تغيّر محسوب على إقفال أقدم من آخر
جلسة مكتملة — يعني رقمين من جلستين مختلفتين على نفس السطر (CARS: 16.96 و+32.2%، والـ+32.2%
متحسوبة على إقفال 18 ديسمبر بدل 21 ديسمبر).

القواعد:
  * مرجع التغيّر هو إقفال آخر جلسة مكتملة قبل السعر.
  * لو السعر نفسه هو إقفال آخر جلسة مكتملة، فالتغيّر بتاعه مرجعه الجلسة اللي قبلها، والسعر تابع لآخر جلسة.
  * أي رقم بيتنشر معاه تاريخ الجلسة اللي يخصه: pxSession (جلسة السعر) و chgRef (جلسة مرجع التغيّر).
"""
import datetime as dt

ET = None
try:
    from zoneinfo import ZoneInfo
    ET = ZoneInfo("America/New_York")
except Exception:                                    # pragma: no cover
    ET = dt.timezone(dt.timedelta(hours=-5))

HOLIDAYS = {                                          # إجازات البورصة الأمريكية المعلنة
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25",
    "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31",
}


def is_session_day(d):
    return d.weekday() < 5 and d.isoformat() not in HOLIDAYS


def last_completed_session(now_et):
    """آخر جلسة تداول مكتملة: النهارده لو جلسة وعدّى 16:00، وإلا آخر جلسة قبل كده."""
    d = now_et.date()
    if is_session_day(d) and now_et.time() >= dt.time(16, 0):
        return d
    d -= dt.timedelta(days=1)
    while not is_session_day(d):
        d -= dt.timedelta(days=1)
    return d


def prev_session(d):
    d = d - dt.timedelta(days=1)
    while not is_session_day(d):
        d -= dt.timedelta(days=1)
    return d


def _bar_date(b):
    try:
        return dt.date.fromisoformat(str(b[0])[:10])
    except Exception:
        return None


def last_bar(bars):
    """(تاريخ, إقفال) آخر شمعة يومية، أو (None, None)."""
    if not bars:
        return None, None
    for b in reversed(list(bars)):
        d = _bar_date(b)
        if d and len(b) >= 5:
            try:
                return d, float(b[4])
            except (TypeError, ValueError):
                continue
    return None, None


def basis(price, bars, now_et):
    """يرجّع dict فيه pxSession و chgRef و chg، أو None لو مفيش شموع كفاية.

    price  : السعر اللي هيتعرض
    bars   : شموع يومية [[date, o, h, l, c, v], ...] آخرها آخر جلسة مكتملة (أو جلسة النهارده لو خلصت)
    """
    try:
        price = float(price)
    except (TypeError, ValueError):
        return None
    ld, lc = last_bar(bars)
    if not ld or not lc:
        return None
    lcs = last_completed_session(now_et)
    # الشمعة الأخيرة لو هي جلسة النهارده (لسه شغالة) بناخد اللي قبلها كمرجع
    if ld >= lcs and ld == now_et.date():
        # مرجع = إقفال آخر جلسة مكتملة، وهو مش موجود في الشموع
        return None
    if ld == lcs:
        if abs(price - lc) < 1e-9:                     # السعر هو إقفال آخر جلسة مكتملة
            return {"pxSession": ld.isoformat(), "chgRef": prev_session(ld).isoformat(),
                    "chg": None, "refClose": lc}
        return {"pxSession": now_et.date().isoformat(), "chgRef": ld.isoformat(),
                "chg": round((price / lc - 1) * 100, 4), "refClose": lc}
    # آخر شمعة أقدم من آخر جلسة مكتملة: البيانات نفسها متأخرة
    return {"pxSession": ld.isoformat(), "chgRef": prev_session(ld).isoformat(), "chg": None,
            "refClose": lc, "stale": True}


def violations(payload, now_et):
    """فحص بايلود: أي صف سعره من جلسة أحدث من آخر جلسة مكتملة وتغيّره متحسب على إقفال أقدم منها.

    ده بالظبط عطل CARS: السعر من جلسة النهارده والتغيّر على إقفال 18 ديسمبر بدل 21 ديسمبر.
    """
    lcs = last_completed_session(now_et)
    today = now_et.date()
    out = []
    for s in (payload.get("stocks") or []):
        t = s.get("ticker") or s.get("t") or "?"
        ref, px = s.get("chgRef"), s.get("pxSession")
        if not ref or not px:
            continue                                   # الصف من غير جلسات: بيتفحص بـ missing_sessions
        try:
            pxd = dt.date.fromisoformat(str(px)[:10])
            refd = dt.date.fromisoformat(str(ref)[:10])
        except Exception:
            out.append((t, "تاريخ جلسة مش مفهوم (%r / %r)" % (px, ref)))
            continue
        if pxd > today:
            out.append((t, "جلسة السعر %s في المستقبل" % px))
            continue
        if pxd < lcs and s.get("changePct") is None:
            continue                                   # سهم موقوف: سعره القديم بتاريخه، ومن غير نسبة
        if pxd < lcs:
            out.append((t, "السعر من جلسة %s أقدم من آخر جلسة مكتملة %s" % (px, lcs.isoformat())))
            continue
        if pxd > lcs and refd < lcs:
            out.append((t, "التغيّر متحسب على إقفال %s والسعر من جلسة %s (المرجع لازم %s)"
                        % (ref, px, lcs.isoformat())))
    return out


def missing_sessions(payload):
    """الصفوف اللي مابتقولش السعر والتغيّر تابعين لأنهي جلسة (مانع في ملف ما قبل الافتتاح بس)."""
    return [(s.get("ticker") or s.get("t") or "?", "مفيش جلسة مذكورة للسعر أو للتغيّر")
            for s in (payload.get("stocks") or []) if not (s.get("chgRef") and s.get("pxSession"))]
