"""أقوى نقطة دعم لأسهم مود Pre Market (قرار 1 يناير): خطة ما قبل الفتح بتدخل عندها.

  - الدعم = قاع سابق أو مقاومة قديمة اتكسرت، بنفس طريقة القمم والقيعان في bh-day.js (pivZones)، على 5 دقايق و30 دقيقة وساعة ويومي وأسبوعي.
  - الأقوى = أكتر فريمات متفقة على نفس المكان (الأسبوعي واليومي أوزنهم أعلى) ومعاها عدد اللمسات، ولحد 15% تحت السعر، وفريمين على الأقل.
  - بيتحسب من الشموع اللي قفلت بس، من 4:00 لحد 9:10 نيويورك. بعدها المستوى بيثبت لباقي اليوم.
  - الصفحة بتحسب منه الستوب والهدف والعدد (BHPre.plan)، ونتيجة الاختبار مكتوبة هناك في TEST.
"""
import datetime as dt

import bh_session as S
import bh_yahoo

ET = S.TZ["US"]
FROM, CALM, TO = S.PRE_FROM, 420, 550      # دقايق نيويورك: من أول ما قبل الفتح (قرار 1 يناير) لحد آخر وقت دخول 9:10
MIN_PRICE, MAX_PRICE, MIN_CHG = 2, 20, 5
EARLY_BARS, MIN_BARS = 5, 20     # أقل شموع قبل الفتح: قبل 7:00 وبعدها، زي الاختبار
NEAR, MIN_TF, GLUE = 0.15, 2, 0.003
WEIGHT = {"5m": 1, "30m": 2, "1h": 3, "D": 4, "W": 5}


def pivots(rows, k, tf):
    """rows = [(مفتاح, فتح, أعلى, أقل, قفل)]. كل قاع أو قمة محورية = منطقة (تحت، فوق، فريم)."""
    out = []
    for i in range(k, len(rows) - k):
        _, o, h, l, c = rows[i][:5]
        near = rows[i - k:i + k + 1]
        if all(r[3] >= l for r in near):
            out.append((l, max(l, min(o, c)), tf))
        if all(r[2] <= h for r in near):
            out.append((min(h, max(o, c)), h, tf))
    return out


def join(rows, key):
    return (key, rows[0][1], max(r[2] for r in rows), min(r[3] for r in rows), rows[-1][4])


def blocks(days, k):
    return [join(d[i:i + k], d[i][0]) for d in days for i in range(0, len(d), k)]


def weeks(daily):
    g = {}
    for r in daily:
        g.setdefault(dt.date.fromisoformat(r[0]).isocalendar()[:2], []).append(r)
    return [join(v, k) for k, v in g.items()]


def strongest(px, pre, prev, daily):
    """pre = شموع 5 دقايق قبل الفتح النهارده، prev = جلسات فاتت (كل واحدة قايمة شموع)، daily = يومي قبل النهارده."""
    prev, daily = prev[-10:], daily[-160:]
    every = pivots(blocks(prev, 6), 2, "30m") + pivots(blocks(prev, 12), 2, "1h") + pivots(daily, 2, "D") + pivots(weeks(daily), 1, "W") \
        + pivots([b for d in prev[-2:] for b in d] + pre, 2, "5m")
    zs = [z for z in every if z[1] < px * 0.999 and z[0] > px * (1 - NEAR)]
    best = None
    for a, b, _ in zs:
        near = [y for y in zs if y[0] <= b * (1 + GLUE) and y[1] >= a * (1 - GLUE)]
        tfs = {y[2] for y in near}
        if len(tfs) < MIN_TF:
            continue
        score = sum(WEIGHT[t] for t in tfs) + min(len(near), 8) * 0.25
        if best is None or (score, b) > (best["score"], best["top"]):
            best = {"top": b, "bot": min(y[0] for y in near), "tf": [t for t in WEIGHT if t in tfs], "score": score}
    return best


def rows_of(df, key):
    out = []
    for ts, o, h, l, c in zip(df.index, df["Open"], df["High"], df["Low"], df["Close"]):
        if all(v == v and v is not None for v in (o, h, l, c)):
            out.append((key(ts), float(o), float(h), float(l), float(c)))
    return out


def fetch(tickers):
    """{سهم: (شموع 5 دقايق بوقت نيويورك، يومي)}. Yahoo مش بيدي حجم قبل الفتح، بس الأسعار موجودة."""
    import yfinance as yf

    def get(**k):
        d = bh_yahoo.yf_retry(lambda: yf.download(tickers, group_by="ticker", auto_adjust=False, progress=False, threads=True, **k), what="premarket plan")
        have = set(d.columns.get_level_values(0)) if d is not None and len(d) else set()
        return {t: d[t] for t in tickers if t in have}
    m5, day = get(interval="5m", period="1mo", prepost=True), get(interval="1d", period="1y")
    return {t: (rows_of(m5[t], lambda x: x.to_pydatetime().astimezone(ET)), rows_of(day[t], lambda x: x.date().isoformat())) for t in tickers if t in m5 and t in day}


def level(bars, daily, now):
    """المستوى من الشموع اللي قفلت قبل now بس، أو None."""
    t = now.astimezone(ET)
    today, pre, days = t.date(), [], {}
    for b in bars:
        m, d = b[0].hour * 60 + b[0].minute, b[0].date()
        if d == today and S.PRE_FROM <= m < S.OPEN["US"] and b[0] + dt.timedelta(minutes=5) <= t:
            pre.append(b)
        elif d < today and S.OPEN["US"] <= m < S.close_min("US", d):
            days.setdefault(d, []).append(b)
    if len(pre) < (EARLY_BARS if t.hour * 60 + t.minute < CALM else MIN_BARS):
        return None
    z = strongest(pre[-1][4], pre, [days[d] for d in sorted(days)], [r for r in daily if r[0] < today.isoformat()])
    return z and {"top": round(z["top"], 4), "bot": round(z["bot"], 4), "tf": z["tf"], "at": S.iso(now)}


def add(stocks, old, now, get=fetch):
    """بيحط sup على الأسهم اللي ينفع ليها خطة. بره وقت الحساب، أو لو المصدر ما ردش، المستوى القديم بتاع نفس اليوم بيفضل."""
    t = now.astimezone(ET)
    same = S.session_of(old, "US") == t.date().isoformat() if old else False
    was = {s["t"]: s["sup"] for s in (old.get("stocks") or []) + (old.get("more") or []) if s.get("sup")} if same else {}
    for s in stocks:
        if s["t"] in was:
            s["sup"] = was[s["t"]]
    if not FROM <= t.hour * 60 + t.minute <= TO:
        return
    want = {s["t"].replace(".", "-"): s for s in stocks if MIN_PRICE <= s["price"] <= MAX_PRICE and s["chg"] >= MIN_CHG and not s.get("unread")}
    try:
        got = get(list(want)) if want else {}
    except Exception as e:
        print("::warning::premarket plan: الشموع ما وصلتش (%s)، المستويات القديمة زي ما هي" % str(e)[:120])
        return
    for k, (bars, daily) in got.items():
        z = level(bars, daily, now)
        want[k].pop("sup", None)
        if z:
            want[k]["sup"] = z
    print("premarket plan: %d سهم ينفع، %d عليهم دعم" % (len(want), sum(1 for s in want.values() if s.get("sup"))))
