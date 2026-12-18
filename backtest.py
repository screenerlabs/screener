#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبار خلفي صادق على سنتين من شموع Yahoo.

بنسأل سؤال واحد: هل التصنيف A/B/C بيشتغل فعلاً؟

الطريقة:
- كون ثابت من الأسهم (قايمة تحت)، سنتين شموع يومية من Yahoo.
- كل يوم تداول من أول 260 يوم، بنحسب المؤشرات من البيانات *اللي كانت موجودة لحد اليوم ده* بس.
- التصنيف تقني فقط: الاتجاه (MA50/MA200)، القوة النسبية مقابل SPY، القرب من دعم حقيقي، RSI.
  البيانات المالية مش متاحة تاريخياً، فمش داخلة في الاختبار — وده مكتوب في التقرير.
- النتيجة: عائد 20 يوم تداول بعد التصنيف ناقص عائد SPY في نفس الفترة (excess).
- بنطبع عدد الحالات لكل درجة، ومتوسط الفرق، ونسبة المرات اللي السهم غلب المؤشر.

اللي بيطلع هو اللي بيتكتب، حتى لو النتيجة إن الدرجات مش بتفرّق.
"""
import json
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

UA = "BessHawk backtest (contact: screenerlabs@users.noreply.github.com)"

UNIVERSE = [
    "AAPL", "MSFT", "NVDA", "AMZN", "META", "GOOGL", "TSLA", "AMD", "NFLX", "CRM",
    "UBER", "PLTR", "SOFI", "RIVN", "COIN", "MARA", "INTC", "PYPL", "SNAP", "SHOP",
    "WIMI", "BNKK", "VBIO", "OCC", "HOLO", "XPON", "IHS", "AMIX", "F", "BAC",
]
INDEX = "SPY"
HORIZON = 20
WARMUP = 260


def fetch_bars(sym, years=2):
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/%s?range=%dy&interval=1d&includePrePost=false" % (sym, years))
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        j = json.load(r)
    res = ((j.get("chart") or {}).get("result") or [])
    if not res:
        return []
    res = res[0]
    ts = res.get("timestamp") or []
    q = ((res.get("indicators") or {}).get("quote") or [{}])[0]
    out = []
    for i, t in enumerate(ts):
        c = (q.get("close") or [None] * len(ts))[i]
        h = (q.get("high") or [None] * len(ts))[i]
        l = (q.get("low") or [None] * len(ts))[i]
        if c is None or h is None or l is None:
            continue
        out.append({"d": datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%d"), "c": c, "h": h, "l": l})
    return out


def sma(vals, n, i):
    if i + 1 < n:
        return None
    return sum(vals[i - n + 1:i + 1]) / n


def rsi(vals, i, n=14):
    if i < n:
        return None
    gain = loss = 0.0
    for k in range(i - n + 1, i + 1):
        d = vals[k] - vals[k - 1]
        if d > 0:
            gain += d
        else:
            loss -= d
    if gain + loss == 0:
        return 50.0
    rs = (gain / n) / ((loss / n) or 1e-9)
    return 100 - 100 / (1 + rs)


def swings(bars, i, look=90):
    """أقرب دعم حقيقي تحت السعر من قمم/قيعان محلية في آخر look يوم"""
    lo = max(0, i - look)
    sup = None
    px = bars[i]["c"]
    for k in range(lo + 3, i - 2):
        seg = bars[k - 3:k + 4]
        if all(x["l"] >= bars[k]["l"] for x in seg) and bars[k]["l"] < px:
            if sup is None or bars[k]["l"] > sup:
                sup = bars[k]["l"]
    return sup


def grade_of(bars, i, spy_ret20):
    px = bars[i]["c"]
    closes = [b["c"] for b in bars[: i + 1]]
    m50, m200 = sma(closes, 50, i), sma(closes, 200, i)
    r = rsi(closes, i)
    ret20 = px / closes[i - 20] - 1 if i >= 20 else None
    rs = (ret20 is not None and spy_ret20 is not None and ret20 > spy_ret20)
    up = (m50 is not None and m200 is not None and px > m50 and px > m200)
    down = (m50 is not None and m200 is not None and px < m50 and px < m200)
    sup = swings(bars, i)
    near = (sup is not None and abs(px - sup) / px <= 0.03)
    pos = sum([bool(up), bool(rs), bool(near)])
    neg = sum([bool(down), bool(r is not None and r > 70), bool(r is not None and r < 30)])
    if pos >= 2 and neg == 0:
        return "A"
    if pos >= 1 and neg <= 1:
        return "B"
    return "C"


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else ""
    spy = fetch_bars(INDEX)
    if len(spy) < WARMUP + HORIZON:
        print("SPY bars too few:", len(spy))
        return 1
    spy_by_day = {b["d"]: b["c"] for b in spy}
    spy_days = [b["d"] for b in spy]
    buckets = {g: [] for g in ("A", "B", "C")}
    skipped = 0
    for sym in UNIVERSE:
        try:
            bars = fetch_bars(sym)
        except Exception as e:
            print("skip", sym, e)
            skipped += 1
            continue
        if len(bars) < WARMUP + HORIZON:
            skipped += 1
            continue
        closes = [b["c"] for b in bars]
        for i in range(WARMUP, len(bars) - HORIZON):
            d0 = bars[i]["d"]
            d1 = bars[i + HORIZON]["d"]
            if d0 not in spy_by_day or d1 not in spy_by_day:
                continue
            # SPY 20 يوم لحد اليوم ده (من غير ما نبص قدام)
            j = spy_days.index(d0) if d0 in spy_days else None
            if j is None or j < 20:
                continue
            spy_ret20 = spy_by_day[d0] / spy_by_day[spy_days[j - 20]] - 1
            g = grade_of(bars, i, spy_ret20)
            fwd = closes[i + HORIZON] / closes[i] - 1
            spy_fwd = spy_by_day[d1] / spy_by_day[d0] - 1
            buckets[g].append(fwd - spy_fwd)
    print("اختبار خلفي — %d سهم، %d يوم أفق، من %s" % (len(UNIVERSE) - skipped, HORIZON, spy[0]["d"]))
    print("البيانات المالية مش متاحة تاريخياً: التصنيف هنا تقني فقط (اتجاه + قوة نسبية + قرب دعم + RSI).\n")
    result = {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "horizon": HORIZON,
              "universe": len(UNIVERSE) - skipped, "grades": {}}
    for g in ("A", "B", "C"):
        xs = buckets[g]
        if not xs:
            print("%s: مفيش حالات" % g)
            result["grades"][g] = {"n": 0}
            continue
        mean = sum(xs) / len(xs)
        hit = sum(1 for x in xs if x > 0) / len(xs)
        sd = (sum((x - mean) ** 2 for x in xs) / len(xs)) ** 0.5
        se = sd / (len(xs) ** 0.5)
        print("%s: n=%d · متوسط الفرق عن المؤشر %+.2f%% · غلب المؤشر %d%% · خطأ معياري %.2f%%"
              % (g, len(xs), mean * 100, round(hit * 100), se * 100))
        result["grades"][g] = {"n": len(xs), "excess": round(mean * 100, 3), "hit": round(hit * 100, 1), "se": round(se * 100, 3)}
    a, c = buckets["A"], buckets["C"]
    if a and c:
        diff = (sum(a) / len(a)) - (sum(c) / len(c))
        print("\nA ناقص C: %+.2f%% لكل 20 يوم تداول" % (diff * 100))
        result["a_minus_c"] = round(diff * 100, 3)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
        print("wrote", out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
