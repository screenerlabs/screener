# -*- coding: utf-8 -*-
"""مود «تجميع»: السهم فضل يتحرك في نطاق ضيق 40 جلسة، والجلسة اللي ظهر فيها هي أول إقفال فوق قمة النطاق.

- الحساب كله على شموع يومية لآخر جلسة مكتملة بس. جلسة لسه شغالة ما بتدخلش، فالقايمة ما بتتغيّرش طول اليوم.
- الأمريكي: لازم السهم يبقى في أعلى 20% في القوة المالية، من غير طرح أسهم ولا طلعة جامدة قبلها.
- المصري: لازم حجم يوم الكسر 3 أضعاف متوسط 50 جلسة.
- طرق التجميع (tags) معلومة على الكارت بس: في الاختبار ما فرقتش في النتيجة، فمش شرط للظهور.
- الخطة في plan() تحت: الأمريكي ستوب 2 ATR بأرضية 2%، والمصري ستوب 10% وهدف مرة ونص الخسارة لحد 40 جلسة. نفس الحساب في bh-accum.js، والاختبارات بتقارن الاتنين.
- TEST = نتيجة نفس القواعد على 2021–2026، والكارت بيعرضها زي ما هي. أي تعديل في القواعد لازم يتبعه اختبار جديد.
- LIVE = الأسواق اللي المود شغال فيها. الأمريكي واقف لحد ما خطته تكسب في الاختبار: مفيش طريقة كسبت في 2021–2024 وفي 2025–2026 مع بعض.
"""
import math

import numpy as np
import pandas as pd

BASE = 40            # طول النطاق بالجلسات
MIN_BARS = 200       # أقل تاريخ: أعلى سنة وعصر الحركة محتاجينه
AGAIN_DAYS = 14      # كسر تاني خلال 14 يوم = نفس الحركة، مش بداية جديدة
LIVE = ("EGX",)
MARKET = {
    "US": {"value": 5e6, "price": 3.0, "rv": 0.0, "fin": 0.80},
    "EGX": {"value": 1e6, "price": 0.5, "rv": 3.0, "fin": None},
}
RULES = {"size": 500.0, "maxLoss": 25.0, "minPos": 100.0, "hardLoss": 50.0, "hardSize": 1000.0, "gain": 50.0,
         "atr": 2.0, "floor": 0.02, "maxDays": 20,
         "egSize": 25000.0, "egLoss": 2500.0, "egStop": 0.10, "egGain": 1.5, "egDays": 40}
# متوسط الصفقة بعد التكلفة ونسبة الكسبانة. early = 2021–2024، late = 2025–2026
# المصري: الشراء في الاختبار على إقفال الجلسة اللي بعد الكسر. خانة الفتح في Yahoo للمصري = إقفال امبارح في حوالي 97% من الأيام، فما ينفعش تبقى سعر دخول.
TEST = {"US": {"early": {"avg": 0.51, "win": 43, "n": 4446}, "late": {"avg": -1.32, "win": 40, "n": 1990}},
        "EGX": {"early": {"avg": 784, "win": 57, "n": 205}, "late": {"avg": 672, "win": 55, "n": 276}}}


def cut(bars, session):
    """شموع [تاريخ، فتح، أعلى، أقل، إقفال، حجم] لحد الجلسة المطلوبة. None لو آخر شمعة مش بتاعتها أو التاريخ قصير."""
    rows = [b for b in bars or [] if b[0] <= session and all(isinstance(v, (int, float)) and v == v and v > 0 for v in b[1:5])]
    if len(rows) < MIN_BARS or rows[-1][0] != session or not rows[-1][5]:
        return None
    return rows


def frame(rows):
    f = pd.DataFrame([list(b[:6]) for b in rows], columns=["d", "o", "h", "l", "c", "v"])
    f["v"] = pd.to_numeric(f["v"], errors="coerce").fillna(0.0)
    return f


def features(f, market, mret=None):
    """سطر لكل جلسة. النطاق والطرق متقاسين على الشمعة اللي قبل الكسر، ففيهمش أي حاجة من يوم الكسر نفسه."""
    H, L, C, V = f.h, f.l, f.c, f.v
    r, pc = C.pct_change(), C.shift()
    tr = pd.concat([H - L, (H - pc).abs(), (L - pc).abs()], axis=1).max(axis=1, skipna=False)
    trp = tr / C
    top, bot, sv = H.rolling(BASE).max(), L.rolling(BASE).min(), V.rolling(BASE).sum()
    clv = (((C - L) - (H - C)) / (H - L).replace(0, np.nan)).fillna(0)
    sg = np.sign(r).fillna(0) * V
    obv = sg.cumsum()
    # وايكوف: نزل تحت قاع النطاق ورجع قفل فوقه خلال 3 جلسات
    lvl, spring = bot.shift().values, np.zeros(len(f))
    low, close = L.values, C.values
    for i in np.where(low < lvl * 0.998)[0]:
        for k in range(i, min(i + 4, len(f))):
            if close[k] > lvl[i]:
                spring[k] = 1
                break
    bb = C.rolling(20).std() / C.rolling(20).mean()
    ix = pd.Series(f.d.map(mret or {}).values, dtype=float)
    dn = ix < 0
    red = (r - ix).where(dn, 0).rolling(BASE).sum() / dn.astype(float).rolling(BASE).sum()
    base = ((top / bot - 1 <= 0.25) & ((C / C.shift(BASE) - 1).abs() <= 0.10)
            & (r.abs().rolling(BASE).max() <= 0.15) & (trp.rolling(20).mean() >= 0.01))
    tags = {
        "obv": (sg.rolling(BASE).sum() / sv >= 0.10) & ((clv * V).rolling(BASE).sum() / sv >= 0.05),
        "dry": (V.rolling(10).mean() / V.rolling(50).mean() <= 0.85) & (trp.rolling(10).mean() / trp.rolling(BASE).mean() <= 0.9),
        "wyckoff": (pd.Series(spring).rolling(BASE).max() == 1) & (top <= 0.90 * H.rolling(252, min_periods=MIN_BARS - 1).max()),
        "squeeze": bb <= bb.rolling(126).quantile(0.10),
        "lead": (obv >= obv.rolling(126).max()) & (C < H.rolling(126).max() * 0.97),
        "red": red >= 0.003,
    }
    m = MARKET[market]
    x = pd.DataFrame({"d": f.d, "chg": r, "top": top.shift(), "bot": bot.shift(), "clv": clv, "value": C * V,
                      "rv": V / V.rolling(50).mean().shift(), "atr": tr.rolling(20).mean(),
                      "spike": (r >= 0.15) | (C.pct_change(5) >= 0.25)})
    for k, s in tags.items():
        x[k] = s.shift(fill_value=False)
    liquid = ((C * V).rolling(20).median().shift() >= m["value"]) & (C >= m["price"])
    x["brk"] = base.shift(fill_value=False) & (C > x.top) & (clv > 0) & (r >= 0.01) & liquid
    return x, list(tags)


def plan(market, entry, atr):
    """{stop, target, shares, ...} أو {why}: far = الستوب بعيد فالصفقة أصغر من 100$، big = سهم واحد بيعدي حد الخسارة أو الحجم.

    الأمريكي: خسارة 25$ وصفقة 500$ (متقربة لأعلى سهم)، ومكسب من 50$ لـ100$.
    المصري: صفقة لحد 25,000 ج.م وخسارة لحد 2,500 (متقربة لأقل سهم)، ستوب 10% والهدف 15%."""
    R = RULES
    eg = market == "EGX"
    dist = R["egStop"] * entry if eg else max(R["atr"] * atr, R["floor"] * entry)
    if not (entry > 0 and atr > 0 and dist < entry):
        return {"why": "far"}
    if eg:
        sh = math.floor(min(R["egSize"] / entry, R["egLoss"] / dist) + 1e-9)
        if sh < 1:
            return {"why": "big"}
        gain = R["egGain"] * dist
    else:
        if R["maxLoss"] / dist * entry < R["minPos"]:
            return {"why": "far"}
        sh = math.ceil(min(R["size"] / entry, R["maxLoss"] / dist) - 1e-6)
        if sh * dist > R["hardLoss"] or sh * entry > R["hardSize"]:
            return {"why": "big"}
        gain = max(R["gain"], 2 * sh * dist) / sh
    return {"entry": entry, "stop": entry - dist, "target": entry + gain, "shares": sh, "value": sh * entry,
            "loss": sh * dist, "profit": sh * gain, "maxDays": R["egDays"] if eg else R["maxDays"]}


def _round(p):
    return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in p.items()}


def recent(rows, market, session, n=10):
    """اللي ظهروا في آخر n جلسات قبل دي. الشرط صعب والقايمة ساعات بتبقى فاضية، فالصفحة بتكتبهم في سطر واحد من غير خطة."""
    days = sorted({b[0] for r in rows for b in (r.get("bars") or [])[-n - 1:] if b[0] < session})[-n:]
    return [{"t": s["t"], "session": d} for d in reversed(days) for s in build(rows, market, d, tags=False)["stocks"]]


def build(rows, market, session, tags=True):
    """rows: [{t, name, bars, fin, dilution}]. session = آخر جلسة مكتملة (YYYY-MM-DD).
    checked = كام سهم عنده شمعة الجلسة دي فعلاً، والصفحة بتقول لو العدد ناقص.
    tags=False: من غير وسيط السوق (علامة red بس)، أسرع لحساب الجلسات اللي فاتت."""
    m = MARKET[market]
    raw = {r["t"]: (r, b) for r in rows for b in [cut(r.get("bars"), session)] if b}
    # يوم نازل = وسيط حركة أسهم السوق نازل، فمش محتاجين شموع مؤشر
    mret = {}
    if tags and len(raw) >= 30:
        mret = pd.concat([pd.Series([b[4] for b in x], index=[b[0] for b in x], dtype=float).pct_change() for _, x in raw.values()],
                         axis=1).median(axis=1).dropna().to_dict()
    fin = pd.Series({r["t"]: r.get("fin") for r in rows if r.get("fin") is not None}, dtype=float).rank(pct=True)
    out = []
    for t, (r, x) in raw.items():
        # أرخص فحص الأول: من غير إقفال فوق قمة الـ40 جلسة مفيش كسر
        if not x[-1][4] > max(b[2] for b in x[-BASE - 1:-1]):
            continue
        if m["fin"] is not None and (not fin.get(t, 0) > m["fin"] or r.get("dilution")):
            continue
        f = frame(x)
        x, names = features(f, market, mret)
        z = x.iloc[-1]
        if not z.brk or not z.rv >= m["rv"] or (market == "US" and z.spike):
            continue
        age = (pd.Timestamp(session) - pd.to_datetime(x.d[x.brk].iloc[:-1])).dt.days
        if (age <= AGAIN_DAYS).any():
            continue
        c = float(f.c.iloc[-1])
        out.append({"t": t, "name": r.get("name") or "", "close": round(c, 4), "chg": round(float(z.chg) * 100, 2),
                    "top": round(float(z.top), 4), "bot": round(float(z.bot), 4), "rv": round(float(z.rv), 2),
                    "value": round(float(z.value)), "atr": round(float(z.atr), 5), "tags": [k for k in names if z[k]],
                    "fin": r.get("fin"), "closes": [round(float(v), 4) for v in f.c.iloc[-70:]],
                    "plan": _round(plan(market, c, float(z.atr)))})
    out.sort(key=lambda s: -s["value"])
    return {"session": session, "checked": len(raw), "total": len(rows), "base": BASE, "test": TEST[market], "stocks": out}


def last_done(market, now=None):
    """آخر جلسة قفلت خلاص."""
    import bh_session
    d, phase = bh_session.current(market, now)
    return (bh_session.prev_session(market, d) if phase == "open" else d).isoformat(), phase


def keep(new, old):
    """نفس الجلسة اتحسبت قبل كده على بيانات أكمل (شموع مصر اليومية بتتأخر يوم): القديمة بتفضل."""
    if isinstance(old, dict) and old.get("session") == new["session"] and (old.get("checked") or 0) > new["checked"]:
        return old
    return new
