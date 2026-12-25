"""حالة السوق من مؤشره: نفس الحساب للأمريكي والمصري، ونفس قواعد fetchRegime في الصفحة."""


def state(level, ma50, ma200, chg1, chg5, vix=None):
    """up / down / side، أو None لو الأرقام مش كفاية."""
    parts = []
    if level is not None and ma50 is not None:
        parts.append(1 if level > ma50 else -1)
    if level is not None and ma200 is not None:
        parts.append(1 if level > ma200 else -1)
    if chg5 is not None:
        parts.append(1 if chg5 >= 1.5 else -1 if chg5 <= -1.5 else 0)
    if chg1 is not None:
        parts.append(2 if chg1 >= 1.5 else 1 if chg1 >= .5 else -2 if chg1 <= -1.5 else -1 if chg1 <= -.5 else 0)
    if len(parts) < 2:
        return None
    sc = sum(parts)
    st = "up" if sc >= 2 else "down" if sc <= -2 else "side"
    if chg1 is not None and chg5 is not None:
        if chg1 >= 1 and chg5 >= 1.5:
            st = "up"
        elif chg1 <= -1 and chg5 <= -1.5:
            st = "down"
    if vix is not None:
        if st == "up" and vix > 25:
            st = "side"
        if st == "side" and vix > 30:
            st = "down"
    return st


def from_closes(closes, vix=None, index="S&P 500", note=""):
    """closes: إقفالات يومية من الأقدم للأحدث، وآخر واحد هو سعر الجلسة الحالية."""
    c = [float(x) for x in closes if x is not None and x == x]
    if len(c) < 21:
        return None
    chg = lambda k: round((c[-1] / c[-1 - k] - 1) * 100, 2)
    ma = lambda k: round(sum(c[-k:]) / k, 2) if len(c) >= k else None
    out = {"index": index, "level": round(c[-1], 2), "ma50": ma(50), "ma200": ma(200),
           "chg1": chg(1), "chg5": chg(5), "chg20": chg(20), "vix": vix, "note": note}
    out["state"] = state(out["level"], out["ma50"], out["ma200"], out["chg1"], out["chg5"], vix)
    return out


def tile(name, closes, n=30, vix=None):
    """مؤشر لوحده: آخر إقفال، ونسبته عن اللي قبله، وآخر n إقفال للرسمة، واتجاهه بنفس قواعد state لو الإقفالات كفاية.
    None لو البيانات ناقصة."""
    c = [float(x) for x in closes if x is not None and x == x]
    if len(c) < 2 or not c[-2]:
        return None
    g = from_closes(c, vix) or {}
    return {"name": name, "close": round(c[-1], 2), "chg": round((c[-1] / c[-2] - 1) * 100, 2),
            "spark": [round(x, 2) for x in c[-n:]], **{k: g.get(k) for k in ("ma50", "ma200", "chg5", "chg20", "state")}}
