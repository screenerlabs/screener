#!/usr/bin/env python3
"""مود «استعد» (Get Ready، أمريكي بس): 20 سهم احتمال يتحركوا جامد في الجلسة الجاية، بيتحسبوا بعد القفل.

  - القايمة للمتابعة مش للشراء. في الاختبار (TEST) السهم منها طلع 15% أو أكتر 23% من المرات، بس نزل 10% أو أكتر 42% منها،
    والشراء من الليلة اللي قبلها ما طلعش منه مكسب مؤكد. أي تعديل في القواعد لازم يتبعه اختبار جديد.
  - الترتيب: مدى الحركة اليومي في شهر وفي أسبوع، وحجم آخر جلسة مقارنة بمتوسط 10 جلسات، وإعلان نتايج قبل الفتح الجاي.
  - كله من طلب واحد لـ TradingView بعد القفل، فمفيهوش أي حاجة من الجلسة اللي بيتوقعها.
  - القايمة بتتحسب مرة واحدة للجلسة وبتثبت. ولما الجلسة تخلص، نتيجتها الفعلية بتتسجل في log والصفحة بتعرضها.
  - المصدر وقع أو صفوفه من جلسة قديمة = الملف المنشور بيفضل زي ما هو.

  python getready.py --site site
"""
import argparse
import datetime as dt
import json
import math
import os
import sys
import urllib.request

import bh_session as S

FILE = os.path.join("data", "api", "ready.json")
TV = "https://scanner.tradingview.com/america/scan"
AFTER = 20                      # دقايق بعد القفل: المصدر متأخر 15 دقيقة
RULES = {"n": 20, "minPrice": 2, "maxPrice": 20, "minDollar": 1e6, "minShares": 150000}
WEIGHT = {"month": 1.2, "week": 0.8, "vol": 0.45, "earn": 2.2}
# نفس القواعد على 220 جلسة من 2026-02-18 لـ 2026-12-31. big = أعلى سعر في الجلسة 15% أو أكتر فوق إقفال اللي قبلها، down = أقل سعر 10% أو أكتر تحته
# base = نفس النسبة لأي سهم في نفس حدود السعر والسيولة، caught = نصيب القايمة من كل اللي طلعوا كده
TEST = {"sessions": 220, "from": "2026-02-18", "to": "2026-12-31", "big": 23, "down": 42, "base": 1.8, "caught": 22}
KEEP = 60                       # جلسات في السجل
COLS = ["name", "description", "type", "typespecs", "close", "change", "high", "low", "time", "Volatility.M", "Volatility.W", "relative_volume_10d_calc",
        "average_volume_30d_calc", "average_volume_60d_calc", "float_shares_outstanding",
        "earnings_release_next_date", "earnings_release_next_time", "earnings_release_date", "earnings_release_time"]
QUERY = {"filter": [{"left": "exchange", "operation": "in_range", "right": ["NASDAQ", "NYSE", "AMEX"]},
                    {"left": "type", "operation": "in_range", "right": ["stock", "dr"]},
                    {"left": "average_volume_60d_calc", "operation": "greater", "right": RULES["minShares"] / 2}],
         "options": {"lang": "en"}, "columns": COLS, "sort": {"sortBy": "name", "sortOrder": "asc"}, "range": [0, 6000]}


def scan():
    req = urllib.request.Request(TV, data=json.dumps(QUERY).encode(), headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return [dict(zip(COLS, x["d"])) for x in json.load(r).get("data") or []]


def next_session(d):
    d += dt.timedelta(days=1)
    while not S.is_session("US", d):
        d += dt.timedelta(days=1)
    return d


def target(now):
    """(آخر جلسة قفلت، الجلسة الجاية)، أو None والسوق شغال أو لسه قافل دلوقتي."""
    t = now.astimezone(S.TZ["US"])
    d, phase = S.current("US", now)
    if phase == "open" or d == t.date() and t.hour * 60 + t.minute < S.close_min("US", d) + AFTER:
        return None
    return d, next_session(d)


def earnings(r, last, nxt):
    """إعلان نتايج بين قفل last وفتح nxt: "before" قبل الفتح، "after" بعد القفل، "day" يوم nxt ووقته مش معلن. None لو مفيش."""
    for k in ("earnings_release_next", "earnings_release"):
        d, when = S.local_date("US", r.get(k + "_date")), r.get(k + "_time")
        if not d:
            continue
        if d == last.isoformat() and when == 1:
            return "after"
        if d == nxt.isoformat() and when != 1:
            return "before" if when == -1 else "day"
        if last.isoformat() < d < nxt.isoformat():
            return "after"
    return None


def select(rows, last, nxt):
    out = []
    for r in rows:
        px, m, w, rv, avg = (r.get(k) for k in ("close", "Volatility.M", "Volatility.W", "relative_volume_10d_calc", "average_volume_30d_calc"))
        if S.local_date("US", r.get("time")) != last.isoformat() or not px or not m or not w or not rv or not avg:
            continue
        if r.get("type") != "dr" and "common" not in (r.get("typespecs") or []):
            continue
        if not RULES["minPrice"] <= px <= RULES["maxPrice"] or px * avg < RULES["minDollar"] or (r.get("average_volume_60d_calc") or 0) < RULES["minShares"]:
            continue
        e = earnings(r, last, nxt)
        score = WEIGHT["month"] * math.log(max(m, .5)) + WEIGHT["week"] * math.log(max(w, .5)) + WEIGHT["vol"] * math.log(min(max(rv, .2), 20)) + (WEIGHT["earn"] if e else 0)
        out.append({"t": r["name"], "name": r.get("description") or "", "close": round(px, 4), "chg": round(r.get("change") or 0, 2), "high": r.get("high"),
                    "range": round(m, 1), "rel": round(rv, 2), "dollar": round(px * avg), "float": round(r["float_shares_outstanding"]) if r.get("float_shares_outstanding") else None,
                    "earn": e, "score": round(score, 3)})
    return sorted(out, key=lambda x: (-x["score"], x["t"]))[:RULES["n"]]


def result(old, rows, last):
    """اللي حصل فعلاً لقايمة جلسة last بعد ما قفلت. سهم من غير أرقام بيفضل معدود في n ومش في الباقي."""
    if old.get("for") != last.isoformat() or not old.get("stocks"):
        return None
    now = {r["name"]: r for r in rows if S.local_date("US", r.get("time")) == last.isoformat()}
    out = {"d": last.isoformat(), "n": len(old["stocks"]), "seen": 0, "big": [], "down": 0}
    for s in old["stocks"]:
        r = now.get(s["t"])
        if not r or not r.get("high") or not r.get("low") or not s["close"]:
            continue
        out["seen"] += 1
        up, dn = r["high"] / s["close"] - 1, r["low"] / s["close"] - 1
        if up >= .15 and up < 4:        # أكتر من كده = تقسيم أسهم مش حركة
            out["big"].append({"t": s["t"], "up": round(up * 100, 1)})
        if -.75 < dn <= -.10:
            out["down"] += 1
    return out


def build(rows, old, now):
    t = target(now)
    if not t or old.get("for") == t[1].isoformat():
        return None
    last, nxt = t
    got = select(rows, last, nxt)
    if len(got) < RULES["n"]:
        return None
    res = result(old, rows, last)
    log = [x for x in old.get("log") or [] if x["d"] != last.isoformat()] + ([res] if res else [])
    return {"generated_at": S.iso(now), "asOf": now.astimezone(S.TZ["US"]).strftime("%Y-%m-%d %H:%M") + " ET", "dataSession": S.block("US", last, "closed", None, now),
            "for": nxt.isoformat(), "rules": RULES, "test": TEST, "stocks": got, "log": log[-KEEP:]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="site")
    path = os.path.join(ap.parse_args(argv).site, FILE)
    try:
        with open(path, encoding="utf-8") as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = {}
    now = dt.datetime.now(S.UTC)
    t = target(now)
    if not t or old.get("for") == t[1].isoformat():
        print("getready: مش وقته أو القايمة محسوبة خلاص، الملف زي ما هو")
        return 0
    try:
        out = build(scan(), old, now)
    except Exception as e:
        print("::warning::getready: المصدر ما ردش (%s)، الملف المنشور زي ما هو" % str(e)[:120])
        return 0
    if not out:
        print("::warning::getready: المصدر لسه مفيهوش بيانات كاملة لجلسة %s، الملف المنشور زي ما هو" % t[0])
        return 0
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, allow_nan=False)
    os.replace(path + ".tmp", path)
    print("getready: %d سهم لجلسة %s · نتايج %d" % (len(out["stocks"]), out["for"], sum(1 for s in out["stocks"] if s["earn"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
