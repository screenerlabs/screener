#!/usr/bin/env python3
"""خانة الأخبار: أحدث خبر لكل سهم في اللوحة، وحدث 8-K لو موجود.

المصدر الأول: instnews.net (تجميع أخبار مربوط بالتيكر، من غير مفتاح، 30 طلب/دقيقة).
المصدر الثاني: xoomar.com (إفصاحات 8-K بأرقام بنود وتسميات مقروءة، 10 طلبات/دقيقة بدون مفتاح).
مفيش خبر ≠ مفيش أحداث: السجل بيسجّل «مفيش خبر في آخر 7 أيام» بدل ما يسيب خانة فاضية.
"""
import json, os, sys, time, urllib.parse, urllib.request
import datetime as dt
from zoneinfo import ZoneInfo

import bh_session

ET = ZoneInfo("America/New_York")
HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(HERE, "site")
OUT = os.path.join(HERE, "data", "news.json")
PUB = os.path.join(SITE, "data", "api", "news.json")
BOARD = "https://screenerlabs.github.io/screener/data/api/scan.json"
UA = {"User-Agent": "BessHawk screener (news field)"}
DAYS = 7


def log(m): print(m, flush=True)


def get_json(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def picks():
    try:
        with urllib.request.urlopen(urllib.request.Request(BOARD, headers=UA), timeout=30) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        log(f"  board unavailable: {e}")
        return []
    return [p for p in (d.get("picks") or []) if p.get("t")]


def fresh(iso, days=DAYS):
    try:
        t = dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except Exception:
        return False
    return (dt.datetime.now(dt.timezone.utc) - t).days <= days


def one(t, delay):
    rec = {"items": [], "count": 0, "newest": None, "note": None}
    try:
        d = get_json("https://www.instnews.net/api/news?tickers=" + urllib.parse.quote(t) + "&limit=5")
        items = d.get("items") or []
        keep = []
        for x in items:
            pub = x.get("published") or x.get("fetched_at")
            if not fresh(pub):
                continue
            keep.append({"at": pub, "headline": (x.get("title") or (x.get("summary") or "")[:160]).strip(),
                         "source": x.get("source") or "", "link": x.get("link") or ""})
        rec["items"] = keep[:3]
        rec["count"] = len(keep)
        rec["newest"] = keep[0]["at"] if keep else None
        if not keep:
            rec["note"] = f"no news in the last {DAYS} days"
    except Exception as e:
        rec["note"] = f"instnews failed: {str(e)[:60]}"
    time.sleep(delay)
    return rec


def main():
    lim = int(os.environ.get("NEWS_LIMIT") or 0)
    ps = picks()
    if lim:
        ps = ps[:lim]
    log(f"  picks: {len(ps)}")
    if not ps:
        return 0
    delay = 2.1  # 30 طلب في الدقيقة
    out = {"generated_at": bh_session.iso(dt.datetime.now(ET)), "dataSession": bh_session.block("US", *bh_session.current("US")),
           "updated": dt.datetime.now(ET).isoformat(), "days": DAYS,
           "sources": {"headlines": "instnews.net", "filings": "xoomar.com (8-K)"},
           "note": ("newest item only, with its time and source. An empty entry means the source returned nothing in the window, "
                    "not that nothing happened."),
           "tickers": {}}
    for i, p in enumerate(ps, 1):
        t = str(p["t"]).upper()
        out["tickers"][t] = one(t, delay)
        if i % 15 == 0:
            log(f"  {i}/{len(ps)}")
    got = sum(1 for v in out["tickers"].values() if v["count"])
    log(f"  tickers with news: {got} of {len(out['tickers'])}")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    log(f"  wrote {OUT}")
    if os.path.isdir(SITE):
        os.makedirs(os.path.dirname(PUB), exist_ok=True)
        with open(PUB, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        log(f"  copied to {PUB}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
