#!/usr/bin/env python3
"""مود «استعد» (Get Ready، أمريكي بس): 20 سهم احتمال يتحركوا جامد في الجلسة الجاية، بيتحسبوا بعد القفل.

  - القايمة للمتابعة مش للشراء. في الاختبار (TEST) السهم منها طلع 15% أو أكتر 23% من المرات، بس نزل 10% أو أكتر 42% منها،
    والشراء من الليلة اللي قبلها ما طلعش منه مكسب مؤكد. أي تعديل في القواعد لازم يتبعه اختبار جديد.
  - الترتيب: مدى الحركة اليومي في شهر وفي أسبوع، وحجم آخر جلسة مقارنة بمتوسط 10 جلسات، وإعلان نتايج قبل الفتح الجاي.
  - كله من طلب واحد لـ TradingView بعد القفل، فمفيهوش أي حاجة من الجلسة اللي بيتوقعها.
  - القايمة بتتحسب مرة واحدة للجلسة وبتثبت. ولما الجلسة تخلص، نتيجتها الفعلية بتتسجل في log والصفحة بتعرضها.
  - علامة «قوي من بدري» (mark): يوم الجلسة بعد 7:15 نيويورك، من شموع قفلت لحد 7:00 بس، على أول 50 في الترتيب. بتتحسب مرة واحدة وبتثبت.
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
# «قوي من بدري»: لحد 7:00 نيويورك طالع 5%+، واتداول في 12 شمعة 5 دقايق أو أكتر، وماسك 70%+ من أعلى طلوعه
EARLY = {"n": 50, "by": 420, "from": 435, "until": 570, "gain": .05, "candles": 12, "hold": .7}
# 59 جلسة لحد 2026-12-31: شراء 7:30، ستوب 7%، هدف ضعف المخاطرة، الخروج في نفس اليوم، بعد تكاليف متقدّرة. العدد قليل والنتيجة مش مؤكدة إحصائياً
EARLY_TEST = {"n": 72, "sessions": 59, "win": 49, "net": 1.15, "up10": 53}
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


def select(rows, last, nxt, n=RULES["n"]):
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
    return sorted(out, key=lambda x: (-x["score"], x["t"]))[:n]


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
    if old.get("early"):                # من سعر العلامة: أعلى سعر في الجلسة والإقفال
        out["strong"] = [{"t": e["t"], "up": round((r["high"] / e["px"] - 1) * 100, 1), "end": round((r["close"] / e["px"] - 1) * 100, 1)}
                         for e in old["early"]["names"] for r in [now.get(e["t"])] if r and r.get("high") and r.get("close")]
    return out


def stamp(now):
    return now.astimezone(S.TZ["US"]).strftime("%Y-%m-%d %H:%M") + " ET"


def mark_due(old, now):
    t = now.astimezone(S.TZ["US"])
    return old.get("for") == t.date().isoformat() and not old.get("early") and EARLY["from"] <= t.hour * 60 + t.minute < EARLY["until"]


def bars_of(names, day):
    """{سهم: [(دقيقة نيويورك، أعلى، أقل، إقفال)]} لشموع يوم day. السهم اللي ياهو رد عليه ومااتداولش النهارده = قايمة فاضية."""
    import yfinance as yf
    d = yf.download(names, period="5d", interval="5m", prepost=True, auto_adjust=False, group_by="ticker", threads=True, progress=False)
    out = {}
    for t in names:
        x = d[t].dropna(how="all") if t in d.columns.get_level_values(0) else []
        if len(x):
            x = x.set_axis(x.index.tz_convert(S.TZ["US"]))
            out[t] = [(i.hour * 60 + i.minute, float(r.High), float(r.Low), float(r.Close)) for i, r in x.iterrows() if i.date() == day and r.Close == r.Close]
    return out


def strength(s, bars):
    """أرقام السهم لحد 7:00 لو قوي من بدري، أو None."""
    b = [x for x in bars if x[0] + 5 <= EARLY["by"]]
    if len(b) < EARLY["candles"] or not s["close"]:
        return None
    px, top = b[-1][3], max([x[1] for x in b] + [s["close"]])
    gain = px / s["close"] - 1
    if not EARLY["gain"] <= gain <= 1.5 or (px - s["close"]) / (top - s["close"]) < EARLY["hold"]:     # فوق 150% = تقسيم أسهم غالباً
        return None
    return {"t": s["t"], "px": round(px, 4), "gain": round(gain * 100, 1), "hold": round((px - s["close"]) / (top - s["close"]) * 100), "candles": len(b)}


def mark(old, bars, now):
    """الملف بعد العلامة، أو None لو المصدر ناقص أو لسه ما وصلش لـ7:00."""
    pool = old["stocks"] + (old.get("more") or [])
    if len(bars) < .8 * len(pool) or max([x[0] for b in bars.values() for x in b], default=0) < EARLY["by"] - 5:
        return None
    names = [x for x in (strength(s, bars.get(s["t"]) or []) for s in pool) if x]
    return {**old, "generated_at": S.iso(now), "asOf": stamp(now), "early": {"at": S.iso(now), "rules": EARLY, "test": EARLY_TEST, "checked": len(bars), "names": sorted(names, key=lambda x: -x["gain"])}}


def frozen(old, t):
    """قايمة الجلسة دي محسوبة. ملف من قبل ما more يتضاف بيتكمّل مرة واحدة، والعشرين المعروضين ما بيتغيروش."""
    return old.get("for") == t[1].isoformat() and "more" in old


def build(rows, old, now):
    t = target(now)
    if not t or frozen(old, t):
        return None
    last, nxt = t
    got = select(rows, last, nxt, EARLY["n"])
    if len(got) < RULES["n"]:
        return None
    if old.get("for") == nxt.isoformat():
        seen = {s["t"] for s in old["stocks"]}
        got = old["stocks"] + [s for s in got if s["t"] not in seen][:EARLY["n"] - len(seen)]
    res = result(old, rows, last)
    log = [x for x in old.get("log") or [] if x["d"] != last.isoformat()] + ([res] if res else [])
    return {"generated_at": S.iso(now), "asOf": stamp(now), "dataSession": S.block("US", last, "closed", None, now),
            "for": nxt.isoformat(), "rules": RULES, "test": TEST, "stocks": got[:RULES["n"]], "more": got[RULES["n"]:], "log": log[-KEEP:]}


def save(path, out):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, allow_nan=False)
    os.replace(path + ".tmp", path)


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
    if mark_due(old, now):
        try:
            out = mark(old, bars_of([s["t"] for s in old["stocks"] + (old.get("more") or [])], now.astimezone(S.TZ["US"]).date()), now)
        except Exception as e:
            print("::warning::getready: شموع ما قبل الفتح ما وصلتش (%s)" % str(e)[:120])
            return 0
        if out:
            save(path, out)
            print("getready: قوي من بدري %d سهم من %d" % (len(out["early"]["names"]), out["early"]["checked"]))
        else:
            print("::notice::getready: شموع ما قبل الفتح لسه ناقصة")
        return 0
    t = target(now)
    if not t or frozen(old, t):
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
    save(path, out)
    print("getready: %d سهم لجلسة %s · نتايج %d" % (len(out["stocks"]), out["for"], sum(1 for s in out["stocks"] if s["earn"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
