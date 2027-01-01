"""الدعوم والمقاومات لأسهم مود Day Trade: أماكن اتفق عليها أكتر من فريم، بنفس قمم وقيعان خطة Pre Market (premarket_plan.py).

  - منطقة = قيعان وقمم محورية متلاصقة على 5 دقايق و30 دقيقة وساعة ويومي وأسبوعي. بتتعرض لو اتفق عليها فريمين، أو لو هي يومي أو أسبوعي.
  - من الشموع اللي قفلت بس. السعر اللي اتحسبت عنده (px) ووقتها (at) بيتنشروا، والصفحة بتعلّم اللي السعر عدّاه بعدها.
"""
import datetime as dt

import bh_session as S
import premarket_plan as P

NEAR, KEEP, GLUE, MAX_WIDE = 0.15, 3, 0.003, 0.03


def zones(px, today, prev, daily):
    """(دعوم، مقاومات)، الأقرب الأول. today = شموع 5 دقايق النهارده (قبل الفتح وبعده)، prev = جلسات فاتت، daily = يومي قبل النهارده."""
    prev, daily = prev[-10:], daily[-160:]
    every = P.pivots(P.blocks(prev, 6), 2, "30m") + P.pivots(P.blocks(prev, 12), 2, "1h") + P.pivots(daily, 2, "D") + P.pivots(P.weeks(daily), 1, "W") \
        + P.pivots([b for d in prev[-2:] for b in d] + today, 2, "5m")
    if today:                   # أعلى وأقل سعر النهارده مستويات بيبص عليها الكل حتى لو لسه ما بقوش قمة محورية
        every += [(min(b[3] for b in today),) * 2 + ("5m",), (max(b[2] for b in today),) * 2 + ("5m",)]
    return side([z for z in every if z[1] < px * 0.999 and z[0] > px * (1 - NEAR)], px), \
        side([z for z in every if z[0] > px * 1.001 and z[1] < px * (1 + NEAR)], px)


def side(zs, px):
    """بنجمّع من الأقوى للأضعف من غير تداخل، وبعدها الأقرب للسعر."""
    cand = []
    for a, b, _ in zs:
        near = [y for y in zs if y[0] <= b * (1 + GLUE) and y[1] >= a * (1 - GLUE) and max(b, y[1]) / min(a, y[0]) - 1 <= MAX_WIDE]
        tfs = {y[2] for y in near}
        if len(tfs) < 2 and not tfs & {"D", "W"}:
            continue
        cand.append({"bot": min(y[0] for y in near), "top": max(y[1] for y in near), "tf": [t for t in P.WEIGHT if t in tfs], "n": len(near),
                     "s": sum(P.WEIGHT[t] for t in tfs) + min(len(near), 8) * 0.25})
    out = []
    for z in sorted(cand, key=lambda z: (-z["s"], abs(z["top"] - px))):
        if all(z["bot"] > y["top"] or z["top"] < y["bot"] for y in out):
            out.append(z)
        if len(out) == KEEP:
            break
    return sorted(out, key=lambda z: abs((z["bot"] + z["top"]) / 2 - px))


def split(bars, daily, now):
    """شموع السهم لحد now: (النهارده، الجلسات اللي فاتت، اليومي قبل النهارده). شمعة لسه مفتوحة بتتساب."""
    t = now.astimezone(P.ET)
    day, today, days = t.date(), [], {}
    for b in bars:
        m, d = b[0].hour * 60 + b[0].minute, b[0].date()
        if d == day and S.PRE_FROM <= m < S.close_min("US", d) and b[0] + dt.timedelta(minutes=5) <= t:
            today.append(b)
        elif d < day and S.OPEN["US"] <= m < S.close_min("US", d):
            days.setdefault(d, []).append(b)
    return today, [days[d] for d in sorted(days)], [r for r in daily if r[0] < day.isoformat()]


def of(bars, daily, now):
    """{sup, res, px, at} أو None لو مفيش شموع."""
    today, prev, daily = split(bars, daily, now)
    last = today or (prev[-1] if prev else [])
    if not last or not daily:
        return None
    px = last[-1][4]
    sup, res = zones(px, today, prev, daily)
    cut = lambda z: {"bot": round(z["bot"], 4), "top": round(z["top"], 4), "tf": z["tf"], "n": z["n"]}
    return {"sup": [cut(z) for z in sup], "res": [cut(z) for z in res], "px": round(px, 4), "at": S.iso(now)}
