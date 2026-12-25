"""مواعيد البيانات الاقتصادية الأمريكية من تقويم Yahoo: بيانات اليوم وأسبوعين قدام، بالميعاد والنتيجة والرقم السابق.

عرض بس: مالهاش أي دخل في الاختيار أو الخطة أو حالة السوق. اللي مش في RELEASES (مخزون القمح مثلاً) مش بيتعرض.
Yahoo مش بينشر رقم «المتوقع» في التقويم ده، فمش بنكتبه ولا بنخترعه.
"""
import datetime as dt
import json
import os
import re
from zoneinfo import ZoneInfo

import bh_yahoo

ET = ZoneInfo("America/New_York")
DAYS = 14           # النهارده وأسبوعين قدام
REUSE_H = 6         # نفس الجدول بيتعاد استخدامه المدة دي، عشان الفحص كل 5 دقايق ما يضغطش على المصدر
RESULT_H = 3        # بندوّر على النتيجة لحد 3 ساعات بعد الميعاد
PAGE, MAX_PAGES = 100, 20

# مفتاح الخبر (الشرح والتأثير في bh-market.js) -> الأرقام اللي بتتعرض منه: (اسمها عند Yahoo، مفتاحها، الوحدة)
RELEASES = {
    "fomc": [("FOMC Decision Fed Funds Tgt Rate", "rate", "%")],
    "cpi": [("CPI YY, NSA", "yy", "%"), ("CPI MM, SA", "mm", "%"), ("Core CPI YY, NSA", "coreYy", "%")],
    "jobs": [("Non-Farm Payrolls", "payrolls", "K"), ("Unemployment Rate", "unemp", "%"), ("Average Earnings MM", "wages", "%")],
    "pce": [("PCE Price Index YY", "yy", "%"), ("Core PCE Price Index YY", "coreYy", "%")],
    "ppi": [("PPI Final Demand YY", "yy", "%"), ("PPI Final Demand MM", "mm", "%")],
    "gdp": [(r"GDP (?!Cons|Defl|Sales)\w+", "growth", "%")],
    "retail": [("Retail Sales MM", "mm", "%")],
    "claims": [("Initial Jobless Clm", "claims", "K")],
    "ismMfg": [("ISM Manufacturing PMI", "index", "")],
    "ismSvc": [("ISM N-Mfg PMI", "index", "")],
    "jolts": [(r"JOLTS\b.*", "openings", "M")],
    "adp": [("ADP National Employment", "payrolls", "K")],
    "umich": [(r"U Mich Sentiment \w+", "index", "")],
    "conf": [("Consumer Confidence", "index", "")],
    "durable": [("Durable Goods", "mm", "%")],
}
_RX = [(k, m, u, re.compile(r"%s\s*\*?" % p)) for k, ms in RELEASES.items() for p, m, u in ms]


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if v != v else round(v, 4)


def group(rows):
    """صفوف Yahoo -> خبر واحد لكل ميعاد، بأرقامه بترتيب RELEASES."""
    out = {}
    for r in rows:
        if r.get("region") != "US" or not r.get("at"):
            continue
        for k, m, u, rx in _RX:
            if rx.fullmatch(str(r.get("event") or "").strip()):
                at = r["at"].astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                e = out.setdefault((at, k), {"at": at, "key": k, "period": str(r.get("period") or "")[:8], "values": []})
                if not any(v["m"] == m for v in e["values"]):
                    e["values"].append({"m": m, "u": u, "actual": _num(r.get("actual")), "last": _num(r.get("last"))})
                break
    order = {k: [m for _, m, _ in ms] for k, ms in RELEASES.items()}
    for e in out.values():
        e["values"].sort(key=lambda v: order[e["key"]].index(v["m"]))
    return sorted(out.values(), key=lambda e: (e["at"], list(RELEASES).index(e["key"])))


def fetch(start, end):
    """كل صفوف التقويم من start لحد end (التاريخين داخلين). بيرمي خطأ لو صفحة ما رجعتش: جدول ناقص أسوأ من جدول قديم."""
    import yfinance as yf
    cal = yf.Calendars(start=start, end=end)
    rows = []
    for i in range(MAX_PAGES):
        d = bh_yahoo.yf_retry(lambda: cal.get_economic_events_calendar(limit=PAGE, offset=i * PAGE), what="مواعيد البيانات")
        if d is None:
            raise RuntimeError("Yahoo ما ردش على صفحة %d" % (i + 1))
        if not len(d):
            break
        for r in d.reset_index().to_dict("records"):
            t = r.get("Event Time")
            ok = t is not None and t == t
            period = r.get("For")
            rows.append({"event": r.get("Event"), "region": r.get("Region"), "at": t.to_pydatetime() if ok else None,
                         "period": period if isinstance(period, str) and period != "N/A" else "", "actual": r.get("Actual"), "last": r.get("Last")})
        if len(d) < PAGE:
            return rows
    if not rows:
        raise RuntimeError("empty calendar")
    return rows


def _ts(s):
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def _waiting(e, now):
    """ميعاده فات ولسه من غير نتيجة."""
    t = _ts(e.get("at"))
    return bool(t) and dt.timedelta(0) <= now - t <= dt.timedelta(hours=RESULT_H) and not any(v.get("actual") is not None for v in e.get("values") or [])


def refresh(prev=None, now=None, get=fetch, log=print):
    """الجدول المنشور: القديم زي ما هو لو لسه جديد، ويوم واحد بس لو مستنيين نتيجة، والأسبوعين كلهم غير كده.
    لو المصدر ما ردش بيرجع القديم بوقته، أو None لو مفيش قديم."""
    now = now or dt.datetime.now(dt.timezone.utc)
    today = now.astimezone(ET).date()
    keep = lambda evs: [e for e in evs if (_ts(e.get("at")) or now).astimezone(ET).date() >= today]
    prev = prev if isinstance(prev, dict) and isinstance(prev.get("events"), list) else None
    full = _ts(prev.get("fullAt")) if prev else None
    fresh = full is not None and full.astimezone(ET).date() == today and now - full < dt.timedelta(hours=REUSE_H)
    if fresh and not any(_waiting(e, now) for e in prev["events"]):
        return {**prev, "events": keep(prev["events"])}
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        if fresh:
            got = {(e["at"], e["key"]): e for e in group(get(today, today + dt.timedelta(days=1)))}
            evs = [got.get((e["at"], e["key"]), e) for e in prev["events"]]
            return {**prev, "at": stamp, "events": keep(evs)}
        return {"at": stamp, "fullAt": stamp, "to": (today + dt.timedelta(days=DAYS - 1)).isoformat(), "source": "Yahoo Finance",
                "events": keep(group(get(today, today + dt.timedelta(days=DAYS))))}
    except Exception as e:
        log(f"  مواعيد البيانات الاقتصادية مش متاحة دلوقتي: {str(e)[:120]}")
        return {**prev, "events": keep(prev["events"])} if prev else None


def from_site(site, now=None, get=fetch, log=print):
    """الأحدث من الملفين المنشورين (اللوحة وملف ما قبل الفتح)، متحدّث."""
    found = []
    for f in ("scan.json", "scan_preopen.json"):
        try:
            with open(os.path.join(site, "data", "api", f), encoding="utf-8") as fh:
                e = json.load(fh).get("econ")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(e, dict) and e.get("at"):
            found.append(e)
    return refresh(max(found, key=lambda e: e["at"], default=None), now, get, log)
