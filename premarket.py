#!/usr/bin/env python3
"""مود Pre Market (أمريكي بس): الأسهم اللي عليها أعلى سيولة قبل الفتح، A للي عليه خبر وB للي مفيش عليه.

  - السيولة = قيمة تداول ما قبل الفتح بتاعة النهارده (الحجم × آخر سعر) من TradingView، متأخرة 15 دقيقة.
  - الخبر = عنوان مسمّي الشركة ومش مقال رأي، أو إفصاح SEC له معنى، من أول يوم الجلسة اللي فاتت لحد دلوقتي.
  - مصدر ما ردش ومفيش خبر من الباقي = من غير تقدير (grade: null). عمرها ما بتبقى B.
  - A معناها إن فيه خبر بس، حتى لو سلبي. مش حكم على السهم.
  - المصدر وقع أو لسه مفيش تداول النهارده = الملف المنشور بيفضل زي ما هو.

  python premarket.py --site site
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import urllib.request

import bh_session as S
import news_feed as N
import news_ratings
import premarket_plan

ET = S.TZ["US"]
FILE = os.path.join("data", "api", "premarket.json")
TV = "https://scanner.tradingview.com/america/scan"
DELAY = 15                      # دقايق تأخير المصدر
# أعلى topDollar بالقيمة، ومعاهم أعلى topRel بالنسبة لحجمهم العادي: من غير التانية القايمة كلها بتبقى الشركات العملاقة كل يوم
RULES = {"minPrice": 1, "minDollar": 2e6, "topDollar": 20, "topRel": 20, "hotRel": 0.05}
# الصفحة بتفتح على DEFAULT (قرار 1 يناير)، واللي بيغيّر حدود السعر بيشوف أعلى سيولة جوه حدوده: أخبار أعلى BAND_TOP في كل شريحة بتتراجع كمان
DEFAULT, BANDS, BAND_TOP = (2, 20), ((1, 5), (20, 50), (50, float("inf"))), 15
INSIDER_MIN = 1e6               # بيع أو شراء من الإدارة أقل من كده مش خبر لوحده
# مواقع تحليل وترشيحات: عناوينها عن السهم مش خبر حصل
ANALYSIS = re.compile(r"tikr|simply wall|motley fool|trefis|zacks|insider monkey|investorplace|24/7 wall", re.I)
CHATTER = re.compile(r"^opinion\b|\bstocks? to (buy|watch|own)|better buys?\b|bull case|\b(stock market today|wall street wrap|analyst blog)\b|\bstocks? moving\b", re.I)
COLS = ["name", "description", "type", "typespecs", "close", "premarket_close", "premarket_change", "premarket_volume",
        "premarket_high", "premarket_low", "average_volume_10d_calc", "premarket_time"]
# الصفحة بتبعت نفس الطلب ده بالحرف عشان تحدّث الأسعار بين النشرات، فالشروط مكتوبة هنا بس
QUERY = {"filter": [{"left": "exchange", "operation": "in_range", "right": ["NASDAQ", "NYSE", "AMEX"]},
                    {"left": "type", "operation": "in_range", "right": ["stock", "dr"]},
                    {"left": "premarket_close", "operation": "egreater", "right": RULES["minPrice"]},
                    {"left": "premarket_volume", "operation": "greater", "right": 1000}],
         "options": {"lang": "en"}, "columns": COLS,
         "sort": {"sortBy": "premarket_volume", "sortOrder": "desc"}, "range": [0, 1500]}


def scan():
    req = urllib.request.Request(TV, data=json.dumps(QUERY).encode(), headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return [dict(zip(COLS, x["d"])) for x in json.load(r).get("data") or []]


def pool(rows, today):
    """كل اللي عدّى حد السيولة قبل الفتح النهارده، الأعلى قيمة الأول. صف من يوم تاني، أو سهم ممتاز أو وحدة، بيتساب."""
    out = []
    for r in rows:
        px, vol, avg = r.get("premarket_close"), r.get("premarket_volume"), r.get("average_volume_10d_calc")
        if S.local_date("US", r.get("premarket_time")) != today or not px or not vol or r.get("premarket_change") is None:
            continue
        if r.get("type") != "dr" and "common" not in (r.get("typespecs") or []):
            continue
        if px < RULES["minPrice"] or px * vol < RULES["minDollar"]:
            continue
        out.append({"t": r["name"], "name": r.get("description") or "", "price": round(px, 4), "chg": round(r["premarket_change"], 2),
                    "vol": int(vol), "dollar": round(px * vol), "rel": round(vol / avg, 3) if avg else None,
                    "close": r.get("close"), "high": r.get("premarket_high"), "low": r.get("premarket_low")})
    return sorted(out, key=lambda x: -x["dollar"])


def pick(out):
    """القايمة: الأعلى قيمة، ومعاهم الأعلى بالنسبة لحجمهم العادي."""
    hot = sorted((x for x in out if (x["rel"] or 0) >= RULES["hotRel"]), key=lambda x: -x["rel"])[:RULES["topRel"]]
    top = out[:RULES["topDollar"]]
    return top + [x for x in out if x in hot and x not in top]


def select(rows, today):
    return pick(pool(rows, today))


def since(today):
    """أول وقت الخبر بيتحسب منه: أول يوم الجلسة اللي فاتت، عشان خبر نزل قبل فتحها بساعتين يتحسب."""
    return dt.datetime.combine(S.prev_session("US", dt.date.fromisoformat(today)), dt.time(0), ET)


def is_news(p, x, start):
    at = news_ratings.when(x.get("at"))
    h = x["headline"]
    return bool(at and at >= start and N.names_it(h, p["t"], p["name"])
                and not N.OPINION.search(h) and not CHATTER.search(h) and not ANALYSIS.search(x.get("source") or ""))


def is_filing(x, start):
    """إفصاح جديد له معنى. نموذج 144 نية بيع بس، وتعاملات الإدارة الصغيرة روتين."""
    form = str(x.get("form") or "").replace("/A", "")
    if form == "144" or (form == "4" and (x.get("usd") or 0) < INSIDER_MIN):
        return False
    at = news_ratings.when(x.get("at"))
    return at >= start if at else str(x.get("filed") or "") >= start.date().isoformat()


def grade(p, rec, start):
    """{grade, items, sec, incomplete}: العناوين اللي خلّته A الأول، وبعدها الباقي."""
    items, sec = rec.get("items") or [], rec.get("sec") or []
    good, hot = [x for x in items if is_news(p, x, start)], [x for x in sec if is_filing(x, start)]
    bad = bool(rec.get("failed") or rec.get("secFailed"))
    return {"grade": "A" if good or hot else None if bad else "B", "incomplete": bad, "fresh": len(good),
            "items": (good + [x for x in items if x not in good and N.names_it(x["headline"], p["t"], p["name"])])[:3],
            "sec": hot[:3]}


def share(ps, recs, start):
    """خبر جه مع سهم ومكتوب فيه تيكر سهم تاني في القايمة (أو نفس الشركة بتيكر تاني زي GOOG وGOOGL) بيتحسب للتاني كمان."""
    every = {x["headline"]: x for r in recs.values() for x in r["items"]}
    for p in ps:
        rec = recs[p["t"]]
        if any(is_news(p, x, start) for x in rec["items"]):
            continue
        twin = {x["headline"] for q in ps if q is not p and q["name"] == p["name"] for x in recs[q["t"]]["items"]}
        have = {x["headline"] for x in rec["items"]}
        rec["items"] = [x for h, x in every.items() if h not in have and is_news(p, x, start)
                        and (h in twin or len(p["t"]) > 2 and re.search(rf"(?<!\w){re.escape(p['t'])}(?!\w)", h))] + rec["items"]


def news_of(ps, start, delay=2.1):
    """Yahoo الأول، وinstnews بس للي لسه مفيش عليه خبر: كده الفحص بياخد نص الوقت."""
    recs = {}
    for p in ps:
        q = {"t": p["t"].replace(".", "-"), "name": p["name"]}
        rec = N.one_gainer(q, 20)
        if not any(is_news(p, x, start) for x in rec["items"]):
            b = N.one(q["t"], delay, 5)
            rec = {"items": N.pick_active(q, rec["items"] + b["items"]), "failed": bool(rec.get("failed") or b.get("failed"))}
        recs[p["t"]] = rec
    share(ps, recs, start)
    N.add_sec(recs, list(recs))
    return recs


def build(rows, now, news=news_of):
    today = now.astimezone(ET).date().isoformat()
    every = pool(rows, today)
    ps = pick([p for p in every if DEFAULT[0] <= p["price"] <= DEFAULT[1]])
    if not every:
        return None
    start = since(today)
    extra = []
    for group in [pick(every)] + [[x for x in every if a <= x["price"] < b][:BAND_TOP] for a, b in BANDS]:
        extra += [p for p in group if p not in ps and p not in extra]
    recs = news(ps + extra, start)
    # باقي اللي عدّى الحد: أخباره ما اتراجعتش، فمن غير تقدير خالص مش B
    rest = [{**p, "grade": None, "unread": True, "items": [], "sec": []} for p in every if p not in ps and p not in extra]
    for p in ps + extra:
        p.update(grade(p, recs[p["t"]], start))
    ps.sort(key=lambda p: ({"A": 0, None: 1, "B": 2}[p["grade"]], -p["dollar"]))
    t = now.astimezone(ET)
    # بعد الفتح بربع ساعة أرقام ما قبل الفتح بتبقى كاملة ومش بتتغير
    return {"generated_at": S.iso(now), "asOf": t.strftime("%Y-%m-%d %H:%M") + " ET", "dataSession": S.block("US", today, "premarket", now - dt.timedelta(minutes=DELAY), now),
            "final": t.hour * 60 + t.minute >= S.OPEN["US"] + DELAY, "delayMin": DELAY, "newsSince": S.iso(start), "newsAt": S.iso(dt.datetime.now(S.UTC)),
            "rules": RULES, "live": {"url": TV, "body": QUERY}, "stocks": ps, "more": extra + rest}


def due(old, now):
    """النهارده جلسة، من 4:00 لحد القفل، والنسخة النهائية لسه ما اتكتبتش."""
    t = now.astimezone(ET)
    m = t.hour * 60 + t.minute
    if not S.is_session("US", t.date()) or not S.PRE_FROM <= m < S.close_min("US", t.date()):
        return False
    return not (old.get("final") and S.session_of(old, "US") == t.date().isoformat())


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
    if not due(old, now):
        print("premarket: مش وقته، الملف زي ما هو")
        return 0
    try:
        out = build(scan(), now)
    except Exception as e:
        print("::warning::premarket: المصدر ما ردش (%s)، الملف المنشور زي ما هو" % str(e)[:120])
        return 0
    if not out:
        print("::notice::premarket: لسه مفيش سهم عدّى حد السيولة النهارده")
        return 0
    try:
        premarket_plan.add(out["stocks"] + out["more"], old, dt.datetime.now(S.UTC))
    except Exception as e:          # الخطة إضافة: غلطة فيها ما توقفش القايمة والأخبار
        print("::warning::premarket plan: %s" % str(e)[:120])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, allow_nan=False)
    os.replace(path + ".tmp", path)
    g = [p["grade"] for p in out["stocks"]]
    print("premarket: %d سهم · A %d · B %d · أخباره ما اتأكدتش %d · %s" % (len(g), g.count("A"), g.count("B"), g.count(None), out["asOf"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
